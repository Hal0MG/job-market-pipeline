"""Export the marts and a slim star schema for Power BI, and build the Excel summary workbook.

Reads data/warehouse.duckdb read-only (it is attached READ_ONLY into an in-memory DuckDB, so the
export never locks or changes the warehouse). Writes:

  exports/bi/<table>.csv and .parquet        star schema: fact_posting, dim_company, dim_skill,
                                              bridge_posting_skill, dim_date
  exports/bi/marts/<mart>.csv and .parquet   the seven dbt marts, unchanged
  exports/job_market_summary.xlsx            README, Skill demand, Companies, Lifetime, Postings,
                                              Headline checks (live formulas)

CSV files are UTF-8 with a byte order mark so Excel and Power BI detect the encoding.
Flags (is_remote, is_closed, has_description) are 0/1 integers so they sum and count cleanly.
Surrogate keys (posting_key, company_key, skill_key) are rebuilt on every run: use them for joins
inside one export, not as IDs that stay stable across runs. posting_id is the stable natural key.

Run from the project root:  .venv\\Scripts\\python analysis\\export_bi.py
"""

from __future__ import annotations

import codecs
import sys
from pathlib import Path

import duckdb
from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo

ROOT = Path(__file__).resolve().parents[1]
WAREHOUSE = ROOT / "data" / "warehouse.duckdb"
BI_DIR = ROOT / "exports" / "bi"
MART_DIR = BI_DIR / "marts"
XLSX = ROOT / "exports" / "job_market_summary.xlsx"

ENTRY_LEVELS = ("Entry level", "Intern")  # same definition as mart_company_demand.entry_level_postings
NO_NAME = "(no company name)"

STAR_SQL = {
    # One row per company with at least one data-role posting. Keyed by name, like mart_company_demand.
    "dim_company": f"""
        select
            cast(row_number() over (order by m.company) as integer) as company_key,
            coalesce(nullif(m.company, ''), '{NO_NAME}')           as company,
            m.company                                               as company_raw,
            a.ats,
            m.main_role_family
        from wh.marts.mart_company_demand m
        left join (
            select company, mode(ats) as ats
            from wh.intermediate.int_postings
            where is_data_role
            group by company
        ) a using (company)
    """,
    "dim_skill": """
        select
            cast(row_number() over (order by category, skill) as integer) as skill_key,
            skill,
            category
        from wh.seeds.skills
    """,
    # One row per data-role posting, as of its latest snapshot.
    "fact_posting": """
        with p as (
            select
                p.*,
                d.posting_id is not null       as has_description,
                cast(p.first_seen_at as date)  as first_seen_date,
                cast(p.last_seen_at as date)   as last_seen_date
            from wh.intermediate.int_postings p
            left join wh.staging.stg_descriptions d using (posting_id)
            where p.is_data_role
        )
        select
            cast(row_number() over (order by p.posting_id) as integer) as posting_key,
            p.posting_id,
            c.company_key,
            p.title,
            p.role_family,
            p.seniority,
            cast(case p.seniority
                when 'Intern' then 1
                when 'Entry level' then 2
                when 'Mid / unspecified' then 3
                when 'Senior' then 4
            end as integer)                     as seniority_order,
            cast(p.is_remote as integer)        as is_remote,
            cast(p.is_closed as integer)        as is_closed,
            cast(p.has_description as integer)  as has_description,
            p.posted_on,
            p.first_seen_date,
            p.last_seen_date,
            -- Same rule as mart_posting_lifetime: closed, has a posted date, and dates in order.
            cast(case
                when p.is_closed and p.posted_on is not null and p.posted_on <= p.last_seen_date
                then date_diff('day', p.posted_on, p.last_seen_date)
            end as integer)                     as days_open
        from p
        join dim_company c on c.company_raw = p.company
        order by posting_key
    """,
    "bridge_posting_skill": """
        select f.posting_key, s.skill_key
        from wh.intermediate.int_posting_skills k
        join fact_posting f using (posting_id)
        join dim_skill s using (skill)
        order by f.posting_key, s.skill_key
    """,
    # Whole calendar years covering every date in the fact table.
    "dim_date": """
        with bounds as (
            select
                make_date(year(min(d)), 1, 1)   as lo,
                make_date(year(max(d)), 12, 31) as hi
            from (
                select posted_on as d from fact_posting
                union all select first_seen_date from fact_posting
                union all select last_seen_date from fact_posting
            )
        ),
        days as (
            select cast(unnest(generate_series(cast(lo as timestamp), cast(hi as timestamp), interval 1 day)) as date) as date
            from bounds
        )
        select
            date,
            cast(strftime(date, '%Y%m%d') as integer)       as date_key,
            cast(year(date) as integer)                     as year,
            cast(quarter(date) as integer)                  as quarter_num,
            'Q' || quarter(date)                            as quarter,
            cast(month(date) as integer)                    as month_num,
            strftime(date, '%b')                            as month_name,
            strftime(date, '%Y-%m')                         as year_month,
            cast(year(date) * 100 + month(date) as integer) as year_month_num,
            cast(date_trunc('week', date) as date)          as week_start,
            cast(isodow(date) as integer)                   as day_of_week_num,
            strftime(date, '%a')                            as day_name,
            cast(isodow(date) >= 6 as integer)              as is_weekend
        from days
        order by date
    """,
}

MART_SQL = {
    "mart_skill_demand": "select * from wh.marts.mart_skill_demand order by role_family, seniority, share_of_postings desc, skill",
    "mart_company_demand": "select * from wh.marts.mart_company_demand order by data_postings desc, company",
    "mart_posting_lifetime": "select * from wh.marts.mart_posting_lifetime order by role_family, seniority",
    "mart_daily_open_postings": "select * from wh.marts.mart_daily_open_postings order by snapshot_date, role_family, seniority",
    "mart_weekly_skill_share": "select * from wh.marts.mart_weekly_skill_share order by week_start, role_family, seniority, skill",
    "mart_posting_survival": "select * from wh.marts.mart_posting_survival order by role_family, t_days",
    "mart_posting_survival_summary": "select * from wh.marts.mart_posting_survival_summary order by role_family",
}


def add_bom(path: Path) -> None:
    data = path.read_bytes()
    if not data.startswith(codecs.BOM_UTF8):
        path.write_bytes(codecs.BOM_UTF8 + data)


def export_table(con: duckdb.DuckDBPyConnection, name: str, out_dir: Path) -> int:
    csv_path = out_dir / f"{name}.csv"
    pq_path = out_dir / f"{name}.parquet"
    con.execute(f"copy {name} to '{csv_path.as_posix()}' (format csv, header true, delimiter ',')")
    add_bom(csv_path)
    con.execute(f"copy {name} to '{pq_path.as_posix()}' (format parquet)")
    return con.execute(f"select count(*) from {name}").fetchone()[0]


# ---------------------------------------------------------------- Excel workbook

HEADER_FONT = Font(bold=True, size=14)
NOTE_FONT = Font(italic=True, color="595959")
INPUT_FILL = PatternFill("solid", fgColor="FFF2CC")


def clean(value):
    if isinstance(value, str):
        return ILLEGAL_CHARACTERS_RE.sub("", value)
    return value


def write_table(ws, name: str, columns: list[str], rows: list[tuple], formats: dict[str, str],
                widths: dict[str, float] | None = None, style: str = "TableStyleMedium2") -> None:
    """Write rows starting at A1 and wrap them in an Excel Table (header filters, banding)."""
    ws.append(columns)
    for row in rows:
        ws.append([clean(v) for v in row])
    n_rows = len(rows) + 1
    # openpyxl treats any string starting with "=" as a formula. Data never should be one.
    for row in ws.iter_rows(min_row=2, max_row=n_rows):
        for cell in row:
            if cell.data_type == "f":
                cell.data_type = "s"
    last_col = get_column_letter(len(columns))
    table = Table(displayName=name, ref=f"A1:{last_col}{n_rows}")
    table.tableStyleInfo = TableStyleInfo(name=style, showRowStripes=True)
    ws.add_table(table)
    for i, col in enumerate(columns, start=1):
        letter = get_column_letter(i)
        if col in formats:
            for (cell,) in ws.iter_rows(min_row=2, max_row=n_rows, min_col=i, max_col=i):
                cell.number_format = formats[col]
        width = (widths or {}).get(col, max(10, min(40, len(col) + 4)))
        ws.column_dimensions[letter].width = width
    ws.freeze_panes = "A2"


def build_workbook(con: duckdb.DuckDBPyConnection, path: Path) -> dict:
    wb = Workbook()
    snapshot = con.execute("select max(snapshot_date) from wh.marts.mart_daily_open_postings").fetchone()[0]

    # Headline numbers computed in SQL. The Headline checks sheet recomputes them with formulas.
    h = con.execute(f"""
        select
            count(*)                                                        as postings,
            count(*) filter (where seniority in {ENTRY_LEVELS})             as entry_postings,
            count(*) filter (where seniority in {ENTRY_LEVELS}) / count(*)  as entry_share,
            avg(is_remote)                                                  as remote_share,
            median(days_open)                                               as median_days_open,
            count(days_open)                                                as closed_with_days,
            sum(has_description)                                            as described,
            count(distinct company_key)                                     as companies
        from fact_posting
    """).fetchone()
    headline = dict(zip(
        ["postings", "entry_postings", "entry_share", "remote_share", "median_days_open",
         "closed_with_days", "described", "companies"], h))
    top_company, top_company_postings, top_company_entry = con.execute("""
        select c.company, m.data_postings, m.entry_level_postings
        from wh.marts.mart_company_demand m join dim_company c on c.company_raw = m.company
        order by m.data_postings desc, c.company limit 1
    """).fetchone()
    skill_check = ("Analytics", "Entry level", "SQL")
    sql_share = con.execute("""
        select share_of_postings from wh.marts.mart_skill_demand
        where role_family = ? and seniority = ? and skill = ?
    """, list(skill_check)).fetchone()[0]

    # README
    ws = wb.active
    ws.title = "README"
    lines = [
        ("Job market summary", HEADER_FONT),
        (f"Snapshot date: {snapshot}. Built by analysis/export_bi.py from data/warehouse.duckdb (dbt marts).", None),
        ("", None),
        ("What is in this workbook", Font(bold=True)),
        (f"{headline['postings']:,} data-role postings from {headline['companies']:,} companies, "
         f"{headline['described']:,} of them with a full description.", None),
        ("", None),
        ("Sheets", Font(bold=True)),
        ("Skill demand: share of described data-role postings that mention each skill, by role family and seniority (table tblSkillDemand).", None),
        ("Companies: data roles per company, entry-level roles, open roles and remote share (table tblCompanies).", None),
        ("Lifetime: median days a closed posting stayed up, by role family and seniority (table tblLifetime).", None),
        ("Postings: one row per data-role posting, ready for a PivotTable (table tblPostings).", None),
        ("Headline checks: live COUNTIFS, MEDIAN, SUMIFS and XLOOKUP formulas over the tables above, next to the warehouse value.", None),
        ("", None),
        ("Definitions", Font(bold=True)),
        ("Data role: the title passed the data-role filter. Role family and seniority come from the title (int_postings).", None),
        ("Entry level: seniority is 'Entry level' or 'Intern'. Same rule as the Power BI measure and mart_company_demand.", None),
        ("Skill share: postings that mention the skill divided by postings in the same group that have a description.", None),
        ("Days open: posted date to the last day the posting was seen, for closed postings only. Tracking began 2026-11-18.", None),
        ("Flags is_remote, is_closed and has_description are 1 for yes and 0 for no.", None),
        ("", None),
        ("Limits", Font(bold=True)),
        ("Coverage is the companies the collector tracks, not the whole market. Skills are found by regular expressions (about 95% precision in the audit).", None),
        ("", None),
        ("Refresh", Font(bold=True)),
        ("Run .venv\\Scripts\\python analysis\\export_bi.py. It rewrites this file, so keep your own pivots in a separate copy.", None),
    ]
    for text, font in lines:
        ws.append([text])
        if font:
            ws.cell(row=ws.max_row, column=1).font = font
    ws.column_dimensions["A"].width = 130

    # Skill demand
    ws = wb.create_sheet("Skill demand")
    rows = con.execute("""
        select role_family, seniority, category, skill, postings_with_skill, postings, share_of_postings
        from wh.marts.mart_skill_demand
        order by role_family, seniority, share_of_postings desc, skill
    """).fetchall()
    write_table(ws, "tblSkillDemand",
                ["role_family", "seniority", "category", "skill", "postings_with_skill", "postings", "share_of_postings"],
                rows, {"share_of_postings": "0.0%", "postings_with_skill": "#,##0", "postings": "#,##0"},
                widths={"role_family": 18, "seniority": 18, "category": 16, "skill": 20})

    # Companies
    ws = wb.create_sheet("Companies")
    rows = con.execute("""
        select c.company_key, c.company, c.ats, m.main_role_family, m.data_postings, m.entry_level_postings,
               m.senior_postings, m.open_postings, m.remote_share
        from wh.marts.mart_company_demand m join dim_company c on c.company_raw = m.company
        order by m.data_postings desc, c.company
    """).fetchall()
    write_table(ws, "tblCompanies",
                ["company_key", "company", "ats", "main_role_family", "data_postings", "entry_level_postings",
                 "senior_postings", "open_postings", "remote_share"],
                rows, {"remote_share": "0.0%"}, widths={"company": 36, "main_role_family": 20})

    # Lifetime
    ws = wb.create_sheet("Lifetime")
    rows = con.execute("""
        select role_family, seniority, closed_postings, median_days_open, p25_days_open, p75_days_open
        from wh.marts.mart_posting_lifetime order by role_family, seniority
    """).fetchall()
    write_table(ws, "tblLifetime",
                ["role_family", "seniority", "closed_postings", "median_days_open", "p25_days_open", "p75_days_open"],
                rows, {"median_days_open": "0.0", "p25_days_open": "0.0", "p75_days_open": "0.0"},
                widths={"role_family": 18, "seniority": 18})

    # Postings
    ws = wb.create_sheet("Postings")
    rows = con.execute("""
        select f.posting_key, f.posting_id, c.company, f.title, f.role_family, f.seniority,
               f.is_remote, f.is_closed, f.has_description, f.posted_on, f.first_seen_date, f.last_seen_date, f.days_open
        from fact_posting f join dim_company c using (company_key)
        order by f.posting_key
    """).fetchall()
    date_fmt = "yyyy-mm-dd"
    write_table(ws, "tblPostings",
                ["posting_key", "posting_id", "company", "title", "role_family", "seniority", "is_remote",
                 "is_closed", "has_description", "posted_on", "first_seen_date", "last_seen_date", "days_open"],
                rows, {"posted_on": date_fmt, "first_seen_date": date_fmt, "last_seen_date": date_fmt},
                widths={"posting_id": 30, "company": 30, "title": 50, "role_family": 18, "seniority": 18,
                        "posted_on": 12, "first_seen_date": 15, "last_seen_date": 15})

    # Headline checks: formulas that rebuild the headline numbers from the tables.
    ws = wb.create_sheet("Headline checks")
    ws["A1"] = "Headline checks"
    ws["A1"].font = HEADER_FONT
    ws["A2"] = ("Column B is a live formula over the tables in this workbook. Column C is the number to check it "
                "against. Column D says OK when they agree. Change a yellow cell to try another company or skill.")
    ws["A2"].font = NOTE_FONT
    ws.append([])
    ws.append(["Measure", "Formula result", "Check value", "Match", "Formula in column B"])
    for c in "ABCDE":
        ws[f"{c}4"].font = Font(bold=True)

    def check_row(r: int, label: str, formula: str, check, fmt: str) -> None:
        ws[f"A{r}"] = label
        ws[f"B{r}"] = formula
        ws[f"C{r}"] = check
        ws[f"D{r}"] = f'=IF(ROUND(B{r},4)=ROUND(C{r},4),"OK","CHECK")'
        ws[f"E{r}"] = f"=_xlfn.FORMULATEXT(B{r})"
        ws[f"B{r}"].number_format = fmt
        ws[f"C{r}"].number_format = fmt

    ws["A3"] = "Rows 5 to 10: check value is the number the warehouse gave at export time."
    ws["A3"].font = NOTE_FONT
    check_row(5, "Data-role postings", "=ROWS(tblPostings[posting_id])", headline["postings"], "#,##0")
    check_row(6, "Entry-level postings (Entry level + Intern)",
              '=SUM(COUNTIFS(tblPostings[seniority],{"Entry level","Intern"}))', headline["entry_postings"], "#,##0")
    check_row(7, "Entry-level share", "=B6/B5", headline["entry_share"], "0.0%")
    check_row(8, "Remote share", "=COUNTIFS(tblPostings[is_remote],1)/B5", headline["remote_share"], "0.0%")
    check_row(9, "Median days open (closed postings with a posted date)", "=MEDIAN(tblPostings[days_open])",
              headline["median_days_open"], "0.0")
    check_row(10, "Postings with a description", "=COUNTIFS(tblPostings[has_description],1)",
              headline["described"], "#,##0")

    ws["A12"] = "Company lookup. Check value recounts the company's rows in tblPostings with COUNTIFS."
    ws["A12"].font = Font(bold=True)
    ws["A13"] = "Company (type any name from the Companies sheet)"
    ws["B13"] = top_company
    ws["B13"].fill = INPUT_FILL
    recount = "=COUNTIFS(tblPostings[company],B13)"
    recount_entry = '=SUM(COUNTIFS(tblPostings[company],B13,tblPostings[seniority],{"Entry level","Intern"}))'
    check_row(14, "Data postings, XLOOKUP on tblCompanies",
              '=_xlfn.XLOOKUP(B13,tblCompanies[company],tblCompanies[data_postings],"not found")', recount, "#,##0")
    check_row(15, "Data postings, INDEX/MATCH (works in Excel 2016 too)",
              "=INDEX(tblCompanies[data_postings],MATCH(B13,tblCompanies[company],0))", recount, "#,##0")
    check_row(16, "Entry-level postings, XLOOKUP on tblCompanies",
              '=_xlfn.XLOOKUP(B13,tblCompanies[company],tblCompanies[entry_level_postings],"not found")',
              recount_entry, "#,##0")

    ws["A18"] = "Skill share lookup. Check value is the share stored in the mart."
    ws["A18"].font = Font(bold=True)
    for r, label, val in zip((19, 20, 21), ("Role family", "Seniority", "Skill"), skill_check):
        ws[f"A{r}"] = label
        ws[f"B{r}"] = val
        ws[f"B{r}"].fill = INPUT_FILL
    crit = "tblSkillDemand[role_family],B19,tblSkillDemand[seniority],B20,tblSkillDemand[skill],B21"
    check_row(22, "Skill share = postings with skill / described postings (SUMIFS)",
              f"=SUMIFS(tblSkillDemand[postings_with_skill],{crit})/SUMIFS(tblSkillDemand[postings],{crit})",
              f"=SUMIFS(tblSkillDemand[share_of_postings],{crit})", "0.0%")
    ws.column_dimensions["A"].width = 62
    ws.column_dimensions["B"].width = 18
    ws.column_dimensions["C"].width = 18
    ws.column_dimensions["D"].width = 9
    ws.column_dimensions["E"].width = 110

    wb.calculation.fullCalcOnLoad = True  # openpyxl stores no cached values; Excel computes on open
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        wb.save(path)
    except PermissionError:
        sys.exit(f"Cannot write {path}. Close it in Excel and run again.")
    return {
        **headline,
        "top_company": top_company,
        "top_company_postings": top_company_postings,
        "top_company_entry": top_company_entry,
        "sql_share_analytics_entry": sql_share,
    }


def main() -> None:
    if not WAREHOUSE.exists():
        sys.exit(f"Warehouse not found: {WAREHOUSE}. Run dbt build first.")
    BI_DIR.mkdir(parents=True, exist_ok=True)
    MART_DIR.mkdir(parents=True, exist_ok=True)

    con = duckdb.connect()  # in-memory; the warehouse is attached read-only
    con.execute(f"attach '{WAREHOUSE.as_posix()}' as wh (read_only)")

    counts = {}
    for name, sql in STAR_SQL.items():
        con.execute(f"create or replace temp table {name} as {sql}")
    for name in ["fact_posting", "dim_company", "dim_skill", "bridge_posting_skill", "dim_date"]:
        if name == "dim_company":
            # company_raw is only for joins inside this script.
            con.execute("create or replace temp view dim_company_out as select * exclude (company_raw) from dim_company")
            con.execute(f"copy dim_company_out to '{(BI_DIR / 'dim_company.csv').as_posix()}' (format csv, header true)")
            add_bom(BI_DIR / "dim_company.csv")
            con.execute(f"copy dim_company_out to '{(BI_DIR / 'dim_company.parquet').as_posix()}' (format parquet)")
            counts[name] = con.execute("select count(*) from dim_company").fetchone()[0]
        else:
            counts[name] = export_table(con, name, BI_DIR)
    for name, sql in MART_SQL.items():
        con.execute(f"create or replace temp table {name} as {sql}")
        counts[name] = export_table(con, name, MART_DIR)

    numbers = build_workbook(con, XLSX)

    print(f"Exported to {BI_DIR.relative_to(ROOT)} (CSV with BOM + Parquet):")
    for name, n in counts.items():
        print(f"  {name:30} {n:>8,} rows")
    print(f"Workbook: {XLSX.relative_to(ROOT)}")
    print(f"  postings {numbers['postings']:,}, entry-level {numbers['entry_postings']:,} "
          f"({numbers['entry_share']:.1%}), remote {numbers['remote_share']:.1%}, "
          f"median days open {numbers['median_days_open']} over {numbers['closed_with_days']:,} closed postings")


if __name__ == "__main__":
    main()
