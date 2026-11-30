"""Regenerate every number and chart in docs/FINDINGS.md from the warehouse.

Run from the project folder:
    .venv\\Scripts\\python analysis\\findings.py

It opens data/warehouse.duckdb read-only. The role family and seniority rules are taken from
dbt/models/intermediate/int_postings.sql at run time (rendered against staging.stg_postings), so the
numbers follow the repo's current classification even if dbt has not been rebuilt since that file changed.
The "before" side of the classification fix comes from analysis/int_postings_v1.sql, a frozen copy of the
first rules, so those numbers stay the same after dbt is rebuilt.
Skill matches come from intermediate.int_posting_skills.

Outputs:
    analysis/findings_numbers.json   every number the report quotes
    docs/figures/*.png               the charts
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import duckdb
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.ticker import PercentFormatter  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
WAREHOUSE = ROOT / "data" / "warehouse.duckdb"
MODEL_SQL = ROOT / "dbt" / "models" / "intermediate" / "int_postings.sql"
OLD_MODEL_SQL = ROOT / "analysis" / "int_postings_v1.sql"   # the first rules, frozen
FIG_DIR = ROOT / "docs" / "figures"
NUMBERS_JSON = ROOT / "analysis" / "findings_numbers.json"

FAMILIES = ["Analytics", "Data science", "ML / AI", "Data engineering"]
ENTRY = ("Entry level", "Intern")
MIN_N_RATIO = 30          # a skill needs this many entry-level AND this many senior postings for question 2
MIN_SUPPORT_PAIR = 100    # a skill pair needs this many postings to count in the strongest-pairs list
TOP_K = 10
# Boards that repost other employers' jobs. They are not employers and their copies expire fast.
AGGREGATORS = ["Jobgether", "Jobs for Humanity", "LinkedIn Job Wrapping", "Hire Hangar"]

# Chart palette (dataviz reference palette, light mode).
SURFACE = "#fcfcfb"
INK = "#0b0b0b"
INK_2 = "#52514e"
MUTED = "#898781"
GRID = "#e1e0d9"
AXIS = "#c3c2b7"
BLUE = "#2a78d6"
ORANGE = "#eb6834"
AQUA = "#1baf7a"
RED = "#e34948"

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


# --------------------------------------------------------------------------- data

def connect() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(str(WAREHOUSE), read_only=True)
    # Dates from timestamps depend on the session time zone. Pin it so results do not depend on the machine.
    con.execute("set TimeZone = 'America/Chicago'")
    return con


def render_model_sql(path: Path = MODEL_SQL) -> str:
    sql = path.read_text(encoding="utf-8")
    refs = {"stg_postings": "staging.stg_postings"}
    sql = re.sub(r"\{\{\s*ref\('(\w+)'\)\s*\}\}", lambda m: refs[m.group(1)], sql)
    # {% call regex_match('expr') %}pattern{% endcall %} -> regexp_matches(expr, 'pattern'), as the macro in
    # dbt/macros/cross_db.sql renders it on DuckDB.
    call = re.compile(r"""\{%\s*call\s+regex_match\((['"])(.*?)\1\)\s*%\}(.*?)\{%\s*endcall\s*%\}""", re.S)
    sql = call.sub(lambda m: f"regexp_matches({m.group(2)}, '{m.group(3).strip()}')", sql)
    if "{%" in sql or "{{" in sql:
        raise ValueError(f"unrendered Jinja left in {path}")
    return sql


def build_base(con: duckdb.DuckDBPyConnection) -> dict:
    con.execute(f"create or replace temp table cls as {render_model_sql()}")
    con.execute(f"create or replace temp table cls_old as\n{render_model_sql(OLD_MODEL_SQL)}")
    stale = con.sql("""
        select count(*) from cls c join intermediate.int_postings w using (posting_id)
        where c.is_data_role is distinct from w.is_data_role
           or c.role_family is distinct from w.role_family
           or c.seniority   is distinct from w.seniority
    """).fetchall()[0][0]

    fam_list = ", ".join(f"'{f}'" for f in FAMILIES)
    agg_list = ", ".join(f"'{a}'" for a in AGGREGATORS)
    # Four-family data roles, without job aggregators, and with copies of one job collapsed to one posting.
    # A copy is the same company and the same description text (for example one role listed in 200 cities),
    # or, without a description, the same company and title. The open copy is kept when there is one.
    con.execute(f"""
        create or replace temp table fam as
        select c.*, d.description_lower,
               case when c.seniority in ('Entry level', 'Intern') then 'Entry / intern'
                    when c.seniority = 'Senior' then 'Senior'
                    else 'Mid / unspecified' end as level
        from cls c left join staging.stg_descriptions d using (posting_id)
        where c.is_data_role and c.role_family in ({fam_list})
    """)
    con.execute(f"""
        create or replace temp table posts as
        select * exclude (description_lower) from fam
        where company is null or company not in ({agg_list})
        qualify row_number() over (
            partition by company, coalesce(md5(description_lower), 't:' || lower(title))
            order by is_closed, posting_id) = 1
    """)
    con.execute("""
        create or replace temp table described as
        select p.* from posts p join staging.stg_descriptions d using (posting_id)
    """)
    # int_posting_skills only covers postings that were data roles when dbt last ran. The repo rules only
    # remove postings from that set, so every described posting must be covered. Check it.
    uncovered = con.sql("""
        select count(*) from described d join intermediate.int_postings w using (posting_id)
        where not w.is_data_role
    """).fetchall()[0][0]
    if uncovered:
        raise SystemExit(f"{uncovered} described postings are not in int_posting_skills. Rebuild dbt first.")
    con.execute("""
        create or replace temp table sk as
        select k.posting_id, k.skill, d.role_family, d.seniority, d.level
        from intermediate.int_posting_skills k join described d using (posting_id)
    """)

    q = con.sql
    run_results = ROOT / "dbt" / "target" / "run_results.json"
    dbt_last_build = None
    if run_results.exists():
        rr = json.loads(run_results.read_text(encoding="utf-8"))
        kinds = [r["unique_id"].split(".")[0] for r in rr["results"]]
        dbt_last_build = {
            "generated_at": rr["metadata"]["generated_at"],
            "models": kinds.count("model"), "seeds": kinds.count("seed"), "tests": kinds.count("test"),
            "tests_passed": sum(1 for r, k in zip(rr["results"], kinds) if k == "test" and r["status"] == "pass"),
        }
    out = {
        "dbt_last_build": dbt_last_build,
        "skills_in_dictionary": q("select count(*) from seeds.skills").fetchall()[0][0],
        "warehouse_rows_differing_from_repo_rules": stale,
        "snapshot_postings": q("select count(*) from staging.stg_postings").fetchall()[0][0],
        "snapshot_companies": q("select count(distinct company) from staging.stg_postings").fetchall()[0][0],
        "data_roles_repo_rules": q("select count(*) from cls where is_data_role").fetchall()[0][0],
        # Before vs after the classification fix: old rules (frozen file) against the repo rules.
        "data_roles_old_rules": q("select count(*) from cls_old where is_data_role").fetchall()[0][0],
        "ai_training_gigs_removed": q("""
            select count(*) from cls c join cls_old w using (posting_id)
            where w.is_data_role and not c.is_data_role""").fetchall()[0][0],
        "four_family_before_cleanup": q("select count(*) from fam").fetchall()[0][0],
        "aggregator_postings_removed": q(f"select count(*) from fam where company in ({agg_list})").fetchall()[0][0],
        "four_family_postings": q("select count(*) from posts").fetchall()[0][0],
        "duplicate_copies_collapsed": q(f"""
            select (select count(*) from fam where company is null or company not in ({agg_list}))
                 - (select count(*) from posts)""").fetchall()[0][0],
        "four_family_described": q("select count(*) from described").fetchall()[0][0],
        "family_counts": {
            f"{r[0]} | {r[1]}": {"postings": r[2], "described": r[3]}
            for r in q("""
                select p.role_family, p.level, count(*), count(d.posting_id)
                from posts p left join described d using (posting_id)
                group by all order by 1, 2""").fetchall()
        },
        "other_data_roles": q("select count(*) from cls where is_data_role and role_family = 'Other data'").fetchall()[0][0],
        # How the old rules' classification maps to the repo rules.
        "old_to_new_family": {
            f"{r[0]} -> {r[1]}": r[2] for r in q("""
                select w.role_family, case when c.is_data_role then c.role_family else 'removed (AI-training gig)' end,
                       count(*)
                from cls_old w join cls c using (posting_id)
                where w.is_data_role group by all order by 1, 3 desc""").fetchall()
        },
        # [postings, of them removed as AI-training gigs]. "Entry level" only, internships not counted.
        "old_ml_entry_level": q("""
            select count(*), count(*) filter (where not c.is_data_role)
            from cls_old w join cls c using (posting_id)
            where w.is_data_role and w.role_family = 'ML / AI' and w.seniority = 'Entry level'""").fetchall()[0],
        # Same, on the report's own entry definition: entry level plus intern.
        "old_ml_entry_or_intern": q("""
            select count(*), count(*) filter (where not c.is_data_role)
            from cls_old w join cls c using (posting_id)
            where w.is_data_role and w.role_family = 'ML / AI'
              and w.seniority in ('Entry level', 'Intern')""").fetchall()[0],
    }
    return out


# --------------------------------------------------------------------------- questions

def q1_entry_skills(con) -> dict:
    rows = con.sql(f"""
        with n as (select role_family, count(*) n from described where level = 'Entry / intern' group by 1),
        h as (select role_family, skill, count(*) hits from sk where level = 'Entry / intern' group by all)
        select h.role_family, n.n, h.skill, h.hits, h.hits / n.n as share
        from h join n using (role_family)
        qualify row_number() over (partition by h.role_family order by h.hits desc, h.skill) <= {TOP_K}
        order by 1, 4 desc
    """).fetchall()
    out = {}
    for fam, n, skill, hits, share in rows:
        out.setdefault(fam, {"n": n, "top": []})["top"].append(
            {"skill": skill, "postings": hits, "share": round(share, 4)})
    pooled_n = con.sql("select count(*) from described where level = 'Entry / intern'").fetchall()[0][0]
    pooled = con.sql(f"""
        select skill, count(*) hits, count(*) / {pooled_n} share from sk where level = 'Entry / intern'
        group by 1 order by 2 desc, 1 limit {TOP_K}""").fetchall()
    out["_all four families"] = {"n": pooled_n, "top": [
        {"skill": s, "postings": h, "share": round(sh, 4)} for s, h, sh in pooled]}

    # Data science entry roles are split between data scientist titles and quant trading or research titles.
    ds_where = "level = 'Entry / intern' and role_family = 'Data science'"
    quant = "regexp_matches(lower(title), 'quant')"
    n_ds, n_quant = con.sql(f"""
        select count(*), count(*) filter (where {quant}) from described where {ds_where}""").fetchall()[0]
    n_non = n_ds - n_quant
    non_quant = con.sql(f"""
        select k.skill, count(*) hits, count(*) / {n_non} share
        from sk k join described d using (posting_id)
        where d.level = 'Entry / intern' and d.role_family = 'Data science'
          and not {quant.replace('title', 'd.title')}
        group by 1 order by 2 desc, 1 limit {TOP_K}""").fetchall()
    quant_finance = con.sql(f"""
        select count(*) from sk k join described d using (posting_id)
        where k.skill = 'Finance' and d.level = 'Entry / intern' and d.role_family = 'Data science'
          and {quant.replace('title', 'd.title')}""").fetchall()[0][0]
    out["_data science split"] = {
        "n": n_ds, "quant_titles": n_quant, "quant_share": round(n_quant / n_ds, 4),
        "quant_with_finance": quant_finance,
        "non_quant_n": n_non,
        "non_quant_top": [{"skill": s, "postings": h, "share": round(sh, 4)} for s, h, sh in non_quant]}
    return out


def q2_entry_vs_senior(con) -> dict:
    # Entry share pooled over the four families, against the senior share re-weighted to the entry family mix,
    # so a skill does not look "entry-level" just because entry roles lean toward one family.
    rows = con.sql(f"""
        with n as (
            select role_family, level, count(*) n from described
            where level in ('Entry / intern', 'Senior') group by all),
        w as (
            select role_family, n / sum(n) over () as w from n where level = 'Entry / intern'),
        h as (
            select role_family, level, skill, count(*) hits from sk
            where level in ('Entry / intern', 'Senior') group by all),
        fam as (
            select s.skill, f.role_family,
                   coalesce(he.hits, 0) as e_hits, ne.n as e_n,
                   coalesce(hs.hits, 0) as s_hits, ns.n as s_n
            from (select distinct skill from sk) s
            cross join (select unnest({FAMILIES}) as role_family) f
            join n ne on ne.role_family = f.role_family and ne.level = 'Entry / intern'
            join n ns on ns.role_family = f.role_family and ns.level = 'Senior'
            left join h he on he.skill = s.skill and he.role_family = f.role_family and he.level = 'Entry / intern'
            left join h hs on hs.skill = s.skill and hs.role_family = f.role_family and hs.level = 'Senior')
        select skill,
               sum(e_hits) as entry_hits, sum(e_n) as entry_n,
               sum(s_hits) as senior_hits, sum(s_n) as senior_n,
               sum(e_hits) / sum(e_n) as entry_share,
               sum(s_hits) / sum(s_n) as senior_share_raw,
               sum(w.w * s_hits / s_n) as senior_share_std
        from fam join w using (role_family)
        group by skill
    """).fetchall()
    items = []
    for skill, eh, en, sh, sn, es, ssr, sss in rows:
        items.append({
            "skill": skill, "entry_postings": int(eh), "entry_n": int(en),
            "senior_postings": int(sh), "senior_n": int(sn),
            "entry_share": round(es, 4), "senior_share_raw": round(ssr, 4),
            "senior_share_family_adjusted": round(sss, 4),
            "ratio": round(es / sss, 3) if sss else None,
            "ratio_raw": round(es / ssr, 3) if ssr else None,
            "eligible": eh >= MIN_N_RATIO and sh >= MIN_N_RATIO,
        })
    elig = sorted([i for i in items if i["eligible"]], key=lambda i: i["ratio"], reverse=True)
    return {"min_n": MIN_N_RATIO, "eligible_skills": len(elig), "all_skills": len(items),
            "entry_n": elig[0]["entry_n"] if elig else None,
            "senior_n": elig[0]["senior_n"] if elig else None,
            "ranked": elig, "excluded": [i["skill"] for i in items if not i["eligible"]]}


def q3_cooccurrence(con) -> dict:
    n_all = con.sql("select count(*) from described").fetchall()[0][0]
    con.execute("create or replace temp table ps as select distinct posting_id, skill from sk")
    base = dict(con.sql("select skill, count(*) from ps group by 1").fetchall())

    def profile(where: str) -> tuple[int, dict]:
        ids = f"select posting_id from ps group by 1 having {where}"
        n = con.sql(f"select count(*) from ({ids})").fetchall()[0][0]
        prof = dict(con.sql(f"select skill, count(*) from ps where posting_id in ({ids}) group by 1").fetchall())
        return n, prof

    n_sql, sql_prof = profile("bool_or(skill = 'SQL')")
    n_se, se_prof = profile("bool_or(skill = 'SQL') and bool_or(skill = 'Excel') and not bool_or(skill = 'dbt')")
    n_sd, sd_prof = profile("bool_or(skill = 'SQL') and bool_or(skill = 'dbt') and not bool_or(skill = 'Excel')")
    n_both, _ = profile("bool_or(skill = 'Excel') and bool_or(skill = 'dbt')")

    with_sql = []
    for s, c in sql_prof.items():
        if s == "SQL":
            continue
        p_given = c / n_sql
        p = base[s] / n_all
        with_sql.append({"skill": s, "postings": c, "share_of_sql_postings": round(p_given, 4),
                         "share_of_all_postings": round(p, 4), "lift": round(p_given / p, 3)})
    with_sql.sort(key=lambda r: r["share_of_sql_postings"], reverse=True)

    compare = []
    for s in set(se_prof) | set(sd_prof):
        if s in ("SQL", "Excel", "dbt"):
            continue
        a = se_prof.get(s, 0) / n_se
        b = sd_prof.get(s, 0) / n_sd
        compare.append({"skill": s, "sql_excel_share": round(a, 4), "sql_dbt_share": round(b, 4),
                        "diff": round(a - b, 4)})
    compare.sort(key=lambda r: r["diff"])

    pairs = con.sql(f"""
        select a.skill a, b.skill b, count(*) n
        from ps a join ps b on a.posting_id = b.posting_id and a.skill < b.skill
        group by all having count(*) >= {MIN_SUPPORT_PAIR}
    """).fetchall()
    lifted = []
    for a, b, n in pairs:
        lift = (n / n_all) / ((base[a] / n_all) * (base[b] / n_all))
        lifted.append({"a": a, "b": b, "postings": n, "lift": round(lift, 2)})
    lifted.sort(key=lambda r: r["lift"], reverse=True)

    return {
        "n_described": n_all, "n_sql": n_sql, "sql_share": round(n_sql / n_all, 4),
        "excel_given_sql": round(sql_prof.get("Excel", 0) / n_sql, 4),
        "dbt_given_sql": round(sql_prof.get("dbt", 0) / n_sql, 4),
        "excel_postings": base.get("Excel", 0), "dbt_postings": base.get("dbt", 0),
        "n_sql_excel_no_dbt": n_se, "n_sql_dbt_no_excel": n_sd, "n_excel_and_dbt": n_both,
        "with_sql": with_sql, "excel_vs_dbt": compare,
        "min_pair_support": MIN_SUPPORT_PAIR, "strongest_pairs": lifted[:12],
    }


def q4_companies(con) -> dict:
    total_open_entry = con.sql(
        "select count(*) from posts where level = 'Entry / intern' and not is_closed").fetchall()[0][0]
    rows = con.sql("""
        with f as (
            select company, role_family, count(*) k from posts
            where level = 'Entry / intern' and not is_closed group by all)
        select p.company, count(*) n,
               count(*) filter (where p.seniority = 'Intern') interns,
               count(*) filter (where p.seniority = 'Entry level') entry,
               any_value(m.main_family) main_family
        from posts p
        join (select company, first(role_family order by k desc, role_family) main_family
              from f group by 1) m using (company)
        where p.level = 'Entry / intern' and not p.is_closed
        group by 1 order by 2 desc, 1 limit 15
    """).fetchall()
    companies_with_any = con.sql("""
        select count(distinct company) from posts where level = 'Entry / intern' and not is_closed
    """).fetchall()[0][0]
    top = [{"company": c, "open_entry_intern": n, "interns": i, "entry": e, "main_family": f}
           for c, n, i, e, f in rows]
    return {"open_entry_intern_total": total_open_entry, "companies_with_any": companies_with_any,
            "top": top, "top10_share": round(sum(t["open_entry_intern"] for t in top[:10]) / total_open_entry, 4)}


def q5_lifetime(con) -> dict:
    con.execute("""
        create or replace temp table closed as
        select level, ats, date_diff('day', posted_on, cast(last_seen_at as date)) as days_open
        from posts
        where is_closed and posted_on is not null and posted_on <= cast(last_seen_at as date)
    """)
    q = con.sql
    n, med, p25, p75, w7, w14, w30, o90, o180 = q("""
        select count(*), median(days_open), quantile_cont(days_open, 0.25), quantile_cont(days_open, 0.75),
               avg((days_open <= 7)::int), avg((days_open <= 14)::int), avg((days_open <= 30)::int),
               avg((days_open > 90)::int), avg((days_open > 180)::int)
        from closed""").fetchall()[0]
    by_level = {r[0]: {"n": r[1], "median": r[2], "share_within_30": round(r[3], 4)} for r in q("""
        select level, count(*), median(days_open), avg((days_open <= 30)::int) from closed group by 1 order by 1""").fetchall()}
    by_ats = {r[0]: {"n": r[1], "median": r[2]} for r in q("""
        select ats, count(*), median(days_open) from closed group by 1 order by 2 desc""").fetchall()}
    last_seen = q("""
        select min(cast(last_seen_at as date)), max(cast(last_seen_at as date)) from posts where is_closed
    """).fetchall()[0]
    open_n, open_med = q("""
        select count(*), median(date_diff('day', posted_on, last_snapshot_date))
        from posts where not is_closed and posted_on is not null and posted_on <= last_snapshot_date""").fetchall()[0]
    days = [r[0] for r in q("select days_open from closed order by 1").fetchall()]
    # Context for reading the numbers above. They describe the age of postings at closing, among the few that
    # closed. They are not the chance that a posting closes, because most postings are still open (censored).
    with_date, with_date_closed, with_date_closed_14 = q("""
        select count(*), count(*) filter (where is_closed),
               count(*) filter (where is_closed and date_diff('day', posted_on, cast(last_seen_at as date)) <= 14)
        from posts where posted_on is not null and posted_on <= cast(last_seen_at as date)""").fetchall()[0]
    # Collector runs (UTC hours) in which the closed postings were last seen, and the first run after them.
    closed_last_seen_runs_utc = [r[0] for r in q("""
        select distinct strftime(timezone('UTC', last_seen_at), '%Y-%m-%d %H:00') from posts
        where is_closed order by 1""").fetchall()]
    next_run_utc = q("""
        select strftime(timezone('UTC', min(last_seen_at)), '%Y-%m-%d %H:00') from posts
        where not is_closed
          and last_seen_at > (select max(last_seen_at) from posts where is_closed)""").fetchall()[0][0]
    return {"n": n, "median": med, "p25": p25, "p75": p75,
            "postings_with_posted_date": with_date,
            "closed_share_of_postings_with_date": round(with_date_closed / with_date, 4),
            "closed_within_14_share_of_postings_with_date": round(with_date_closed_14 / with_date, 4),
            "closed_last_seen_runs_utc": closed_last_seen_runs_utc,
            "next_run_after_closures_utc": next_run_utc,
            "share_within_7": round(w7, 4), "share_within_14": round(w14, 4), "share_within_30": round(w30, 4),
            "share_over_90": round(o90, 4), "share_over_180": round(o180, 4),
            "closed_postings_all": q("select count(*) from posts where is_closed").fetchall()[0][0],
            "last_seen_range": [str(last_seen[0]), str(last_seen[1])],
            "by_level": by_level, "by_ats": by_ats,
            "open_n": open_n, "open_median_age": open_med, "_days": days}


def q6_remote(con) -> dict:
    q = con.sql
    n, share = q("select count(*), avg(is_remote::int) from posts").fetchall()[0]
    by_family = {r[0]: {"n": r[1], "share": round(r[2], 4)} for r in q("""
        select role_family, count(*), avg(is_remote::int) from posts group by 1""").fetchall()}
    by_level = {r[0]: {"n": r[1], "share": round(r[2], 4)} for r in q("""
        select level, count(*), avg(is_remote::int) from posts group by 1""").fetchall()}
    grid = {f"{r[0]} | {r[1]}": {"n": r[2], "share": round(r[3], 4)} for r in q("""
        select role_family, level, count(*), avg(is_remote::int) from posts group by all""").fetchall()}
    all_data_n, all_data_share = q("select count(*), avg(is_remote::int) from cls where is_data_role").fetchall()[0]
    return {"n": n, "share": round(share, 4), "by_family": by_family, "by_level": by_level, "grid": grid,
            "all_data_roles_n": all_data_n, "all_data_roles_share": round(all_data_share, 4)}


SAMPLE_CSV = ROOT / "analysis" / "classification_sample.csv"
LABELS_CSV = ROOT / "analysis" / "classification_labels.csv"


def classification_check(con) -> dict:
    """Draw a fixed sample of titles (60 entry or intern, 60 other) and score them against hand labels.

    The sample order is md5(posting_id), so the same postings come back on every run. Labels live in
    analysis/classification_labels.csv: posting_id, family_ok (1/0), seniority_ok (1/0), note.
    """
    import csv
    rows = con.sql("""
        (select posting_id, title, company, role_family, seniority, 'entry' as stratum from fam
         where level = 'Entry / intern' order by md5(posting_id) limit 60)
        union all
        (select posting_id, title, company, role_family, seniority, 'other' as stratum from fam
         where level <> 'Entry / intern' order by md5(posting_id) limit 60)
    """).fetchall()
    with SAMPLE_CSV.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["posting_id", "title", "company", "role_family", "seniority", "stratum"])
        w.writerows(rows)
    if not LABELS_CSV.exists():
        return {"sample": len(rows), "labelled": 0}
    with LABELS_CSV.open(encoding="utf-8") as f:
        labels = {r["posting_id"]: r for r in csv.DictReader(f)}
    out = {"sample": len(rows),
           # The sample is drawn only from postings already in the four families, so it measures precision of
           # those labels. It cannot see data roles the rules put in Other data or Non-data (recall).
           "measures": "precision of four-family labels (no recall)",
           "labels_from": "LLM reviewers, not a human",
           "aggregator_rows_in_sample": sum(1 for r in rows if r[2] in AGGREGATORS)}
    for stratum in ("entry", "other"):
        got = [labels[r[0]] for r in rows if r[5] == stratum and r[0] in labels]
        out[stratum] = {
            "labelled": len(got),
            "family_ok": sum(int(g["family_ok"]) for g in got),
            "seniority_ok": sum(int(g["seniority_ok"]) for g in got),
        }
    # The strata are 60/60, but entry or intern is a small part of the sampling frame. Weight each stratum's
    # rate by its share of the frame to get a population estimate.
    frame_n, frame_entry = con.sql(
        "select count(*), count(*) filter (where level = 'Entry / intern') from fam").fetchall()[0]
    out["frame_postings"] = frame_n
    out["frame_entry_share"] = round(frame_entry / frame_n, 4)
    e, o = out["entry"], out["other"]
    if e["labelled"] and o["labelled"]:
        w = frame_entry / frame_n
        for key in ("family_ok", "seniority_ok"):
            out[f"{key}_weighted"] = round(w * e[key] / e["labelled"] + (1 - w) * o[key] / o["labelled"], 4)
    return out


# --------------------------------------------------------------------------- charts

def style(ax, grid_axis="x"):
    ax.set_facecolor(SURFACE)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(AXIS)
    ax.tick_params(colors=INK_2, labelsize=9)
    ax.grid(axis=grid_axis, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)


def new_fig(w, h):
    fig = plt.figure(figsize=(w, h), dpi=150, facecolor=SURFACE)
    return fig


def save(fig, name):
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    path = FIG_DIR / name
    fig.savefig(path, facecolor=SURFACE, bbox_inches="tight")
    plt.close(fig)
    return str(path.relative_to(ROOT)).replace("\\", "/")


def pct(x, digits=0):
    return f"{100 * x:.{digits}f}%"


def chart_q1(r1):
    fig = new_fig(11, 7.5)
    axes = fig.subplots(2, 2)
    for ax, fam in zip(axes.flat, FAMILIES):
        d = r1[fam]
        top = d["top"][::-1]
        ax.barh([t["skill"] for t in top], [t["share"] for t in top], color=BLUE, height=0.62)
        for i, t in enumerate(top):
            ax.text(t["share"] + 0.01, i, pct(t["share"]), va="center", fontsize=8.5, color=INK_2)
        style(ax)
        ax.set_xlim(0, 1.0)
        ax.xaxis.set_major_formatter(PercentFormatter(1.0))
        lead = d["top"][0]
        note = ""
        if fam == "Data science":
            split = r1["_data science split"]
            note = "\n" + f"{pct(split['quant_share'])} of these are quant trading or research titles"
        ax.set_title(f"{fam} (n={d['n']}): {lead['skill']} in {pct(lead['share'])}{note}",
                     loc="left", fontsize=10.5, color=INK)
    fig.suptitle("What entry-level and intern data postings ask for, by role family",
                 x=0.01, ha="left", fontsize=13, color=INK)
    fig.text(0.01, -0.01, "Share of entry-level and intern postings with a description that mention each skill. "
             "Job aggregators and duplicate copies removed. Snapshot 2026-11-22.", fontsize=8.5, color=MUTED)
    fig.tight_layout()
    return save(fig, "fig1_entry_skills_by_family.png")


def chart_q2(r2, k=8):
    ranked = r2["ranked"]
    top = ranked[:k]
    bottom = ranked[-k:]
    picked = {i["skill"]: i for i in top + bottom}
    rows = sorted(picked.values(), key=lambda i: i["ratio"])  # most senior-leaning at the bottom
    import math
    vals = [math.log2(i["ratio"]) for i in rows]
    fig = new_fig(9, 6.5)
    ax = fig.subplots()
    ax.barh([i["skill"] for i in rows], vals, color=[BLUE if v > 0 else RED for v in vals], height=0.62)
    for y, (i, v) in enumerate(zip(rows, vals)):
        label = f"{i['ratio']:.2f}x  ({pct(i['entry_share'])} vs {pct(i['senior_share_family_adjusted'])})"
        ax.text(v + (0.05 if v > 0 else -0.05), y, label, va="center", ha="left" if v > 0 else "right",
                fontsize=8, color=INK_2)
    style(ax)
    ax.axvline(0, color=AXIS, linewidth=1)
    lim = max(abs(v) for v in vals) + 1.6
    ax.set_xlim(-lim, lim)
    ticks = [t for t in (-3, -2, -1, 0, 1, 2, 3) if abs(t) < lim]
    ax.set_xticks(ticks)
    ax.set_xticklabels([f"{2 ** t:g}x" if t >= 0 else f"1/{2 ** -t:g}x" for t in ticks])
    ax.set_xlabel("Entry-level share divided by senior share (log scale)", color=INK_2, fontsize=9)
    first, last = ranked[0], ranked[-1]
    ax.set_title(f"{first['skill']} leans most toward entry-level postings, {last['skill']} most toward senior",
                 loc="left", fontsize=12, color=INK)
    fig.text(0.01, -0.02, f"Entry and intern n={r2['entry_n']}, senior n={r2['senior_n']} described postings. "
             f"Senior shares re-weighted to the entry-level family mix. Skills with at least {r2['min_n']} "
             "postings on each side. Blue: more common in entry-level. Red: more common in senior.",
             fontsize=8, color=MUTED, wrap=True)
    fig.tight_layout()
    return save(fig, "fig2_entry_vs_senior_skills.png")


def chart_q3(r3, k=7):
    comp = r3["excel_vs_dbt"]
    rows = comp[:k] + comp[-k:]
    rows = sorted(rows, key=lambda r: r["diff"])
    fig = new_fig(9.5, 6.5)
    ax = fig.subplots()
    y = range(len(rows))
    h = 0.38
    ax.barh([i + h / 2 for i in y], [r["sql_excel_share"] for r in rows], height=h - 0.03, color=ORANGE,
            label=f"SQL + Excel, no dbt (n={r3['n_sql_excel_no_dbt']})")
    ax.barh([i - h / 2 for i in y], [r["sql_dbt_share"] for r in rows], height=h - 0.03, color=BLUE,
            label=f"SQL + dbt, no Excel (n={r3['n_sql_dbt_no_excel']})")
    ax.set_yticks(list(y))
    ax.set_yticklabels([r["skill"] for r in rows])
    style(ax)
    ax.xaxis.set_major_formatter(PercentFormatter(1.0))
    ax.legend(loc="lower right", frameon=False, fontsize=9, labelcolor=INK_2)
    ax.set_title("SQL with Excel and SQL with dbt are two different jobs", loc="left", fontsize=12, color=INK)
    fig.text(0.01, -0.02, "Share of postings in each group that also mention the skill. Skills with the largest gap "
             "between the groups. All four role families and levels, described postings.", fontsize=8, color=MUTED)
    fig.tight_layout()
    return save(fig, "fig3_sql_excel_vs_dbt.png")


def chart_q4(r4):
    top = r4["top"][::-1]
    fig = new_fig(9, 6.5)
    ax = fig.subplots()
    names = [(t["company"][:38] + "...") if len(t["company"]) > 40 else t["company"] for t in top]
    ax.barh(names, [t["interns"] for t in top], color=BLUE, height=0.62, label="Intern")
    ax.barh(names, [t["entry"] for t in top], left=[t["interns"] for t in top], color=ORANGE, height=0.62,
            label="Entry level", edgecolor=SURFACE, linewidth=1)
    ax.legend(loc="lower right", frameon=False, fontsize=9, labelcolor=INK_2)
    for i, t in enumerate(top):
        ax.text(t["open_entry_intern"] + 0.3, i, f"{t['open_entry_intern']}  ({t['main_family']})",
                va="center", fontsize=8.5, color=INK_2)
    style(ax)
    ax.set_xlim(0, top[-1]["open_entry_intern"] * 1.45)
    lead = r4["top"][0]
    ax.set_title(f"{lead['company']} has the most open entry-level and intern data roles ({lead['open_entry_intern']})",
                 loc="left", fontsize=12, color=INK)
    fig.text(0.01, -0.02, f"Open entry-level and intern postings in the four role families: {r4['open_entry_intern_total']} "
             f"across {r4['companies_with_any']} companies. Label shows the company's most common role family.",
             fontsize=8, color=MUTED)
    fig.tight_layout()
    return save(fig, "fig4_top_companies_entry.png")


def chart_q5(r5, cap=180):
    days = r5["_days"]
    n = len(days)
    xs = list(range(0, cap + 1))
    import bisect
    ys = [bisect.bisect_right(days, x) / n for x in xs]
    fig = new_fig(9, 5.5)
    ax = fig.subplots()
    ax.step(xs, ys, where="post", color=BLUE, linewidth=2)
    for d, key in ((7, "share_within_7"), (30, "share_within_30")):
        ax.plot([d], [r5[key]], "o", color=BLUE, markersize=8, markeredgecolor=SURFACE, markeredgewidth=2)
        ax.annotate(f"{pct(r5[key])} of them up {d} days or less", (d, r5[key]), xytext=(12, -18),
                    textcoords="offset points", fontsize=9, color=INK)
    ax.axvline(r5["median"], color=MUTED, linewidth=1, linestyle="--")
    ax.text(r5["median"] + 2, 0.94, f"median {r5['median']:.0f} days", fontsize=9, color=INK_2)
    style(ax, grid_axis="both")
    ax.set_xlim(0, cap)
    ax.set_ylim(0, 1)
    ax.yaxis.set_major_formatter(PercentFormatter(1.0, decimals=0))
    ax.set_xlabel("Days from the board's posted date to the last day the posting was seen", color=INK_2, fontsize=9)
    ax.set_ylabel("Share of closed postings", color=INK_2, fontsize=9)
    ax.set_title(f"Age at closing of the {r5['n']} postings that closed between two collector runs "
                 f"(median {r5['median']:.0f} days)", loc="left", fontsize=12, color=INK)
    first_run, last_run = r5["closed_last_seen_runs_utc"][0], r5["closed_last_seen_runs_utc"][-1]
    fig.text(0.01, -0.03, f"All {r5['n']} were last seen in runs from {first_run} to {last_run} UTC and were missing from "
             f"the {r5['next_run_after_closures_utc']} UTC run. They are {pct(r5['closed_share_of_postings_with_date'], 1)} "
             f"of the {r5['postings_with_posted_date']:,} postings with a posted date,\n"
             f"so this is not the chance that a posting closes. Job aggregators and duplicate copies removed. Axis cut at {cap} days; "
             f"{pct(r5['share_over_180'])} of the closed postings had been up longer.",
             fontsize=8, color=MUTED)
    fig.tight_layout()
    return save(fig, "fig5_posting_lifetime.png")


def chart_q6(r6):
    levels = ["Entry / intern", "Mid / unspecified", "Senior"]
    colors = [BLUE, ORANGE, AQUA]
    fams = sorted(FAMILIES, key=lambda f: r6["by_family"][f]["share"], reverse=True)
    fig = new_fig(9.5, 5.5)
    ax = fig.subplots()
    w = 0.26
    for j, (lvl, c) in enumerate(zip(levels, colors)):
        vals = [r6["grid"].get(f"{f} | {lvl}", {"share": 0})["share"] for f in fams]
        xs = [i + (j - 1) * w for i in range(len(fams))]
        ax.bar(xs, vals, width=w - 0.02, color=c, label=lvl)
        for x, v in zip(xs, vals):
            ax.text(x, v + 0.01, pct(v), ha="center", fontsize=8, color=INK_2)
    ax.set_xticks(range(len(fams)))
    ax.set_xticklabels([f"{f}\n(n={r6['by_family'][f]['n']}, {pct(r6['by_family'][f]['share'])} remote)" for f in fams],
                       fontsize=9)
    style(ax, grid_axis="y")
    ax.yaxis.set_major_formatter(PercentFormatter(1.0, decimals=0))
    ax.set_ylim(0, max(v["share"] for v in r6["grid"].values()) * 1.25)
    ax.legend(frameon=False, fontsize=9, labelcolor=INK_2, ncol=3, loc="upper right")
    el = r6["by_level"]["Entry / intern"]["share"]
    sr = r6["by_level"]["Senior"]["share"]
    ax.set_title(f"{pct(r6['share'])} of data postings are remote, but only {pct(el)} of entry-level ones "
                 f"(senior: {pct(sr)})", loc="left", fontsize=12, color=INK)
    fig.text(0.01, -0.03, "Remote as flagged by each job board. All postings in the 2026-11-22 snapshot, four role families.",
             fontsize=8, color=MUTED)
    fig.tight_layout()
    return save(fig, "fig6_remote_share.png")


# --------------------------------------------------------------------------- main

def main():
    con = connect()
    base = build_base(con)
    r1 = q1_entry_skills(con)
    r2 = q2_entry_vs_senior(con)
    r3 = q3_cooccurrence(con)
    r4 = q4_companies(con)
    r5 = q5_lifetime(con)
    r6 = q6_remote(con)
    check = classification_check(con)

    figures = [chart_q1(r1), chart_q2(r2), chart_q3(r3), chart_q4(r4), chart_q5(r5), chart_q6(r6)]

    r5_out = {k: v for k, v in r5.items() if not k.startswith("_")}

    # Ratios the report quotes in prose.
    by_skill = {i["skill"]: i for i in r2["ranked"]}
    derived = {
        "gig_share_of_old_data_roles": round(base["ai_training_gigs_removed"] / base["data_roles_old_rules"], 4),
        # "Entry level" titles only, internships not counted.
        "old_ml_entry_gig_share": round(base["old_ml_entry_level"][1] / base["old_ml_entry_level"][0], 4),
        # Entry level plus intern, the report's own definition of entry level.
        "old_ml_entry_or_intern_gig_share": round(
            base["old_ml_entry_or_intern"][1] / base["old_ml_entry_or_intern"][0], 4),
        "entry_share_of_postings": round(r6["by_level"]["Entry / intern"]["n"] / r6["n"], 4),
        "stakeholders_senior_over_entry": round(
            by_skill["Stakeholders"]["senior_share_family_adjusted"] / by_skill["Stakeholders"]["entry_share"], 2),
        "remote_senior_over_entry": round(
            r6["by_level"]["Senior"]["share"] / r6["by_level"]["Entry / intern"]["share"], 2),
        "quant_finance_share": round(r1["_data science split"]["quant_with_finance"]
                                     / r1["_data science split"]["quant_titles"], 4),
    }
    if check.get("entry") and check.get("other"):
        e, o = check["entry"], check["other"]
        # Raw rates over the 60/60 sample. Not weighted to the real mix, and precision only.
        derived["classification_family_precision_balanced_sample"] = round(
            (e["family_ok"] + o["family_ok"]) / (e["labelled"] + o["labelled"]), 4)
        derived["classification_seniority_precision_balanced_sample"] = round(
            (e["seniority_ok"] + o["seniority_ok"]) / (e["labelled"] + o["labelled"]), 4)
        # Weighted to the share of entry or intern postings in the sampling frame. Quote these.
        derived["classification_family_precision_weighted"] = check.get("family_ok_weighted")
        derived["classification_seniority_precision_weighted"] = check.get("seniority_ok_weighted")

    numbers = {"base": base, "q1_entry_skills": r1, "q2_entry_vs_senior": r2, "q3_cooccurrence": r3,
               "q4_companies": r4, "q5_lifetime": r5_out, "q6_remote": r6,
               "classification_check": check, "derived": derived, "figures": figures}
    NUMBERS_JSON.write_text(json.dumps(numbers, indent=2, default=str), encoding="utf-8")

    # A readable summary of what the report quotes.
    print("BASE", json.dumps(base, indent=1, default=str))
    print("\nQ1 entry/intern top skills")
    for fam, d in r1.items():
        if "top" not in d:
            print(f"  {fam}: {json.dumps(d)}")
            continue
        print(f"  {fam} (n={d['n']}): " + ", ".join(f"{t['skill']} {pct(t['share'], 1)} ({t['postings']})" for t in d["top"]))
    print(f"\nQ2 entry vs senior (min n {r2['min_n']}, {r2['eligible_skills']} of {r2['all_skills']} skills, "
          f"entry n={r2['entry_n']}, senior n={r2['senior_n']})")
    for i in r2["ranked"]:
        print(f"  {i['skill']:<22} ratio {i['ratio']:.2f} (raw {i['ratio_raw']:.2f})  entry {pct(i['entry_share'], 1)} "
              f"({i['entry_postings']})  senior adj {pct(i['senior_share_family_adjusted'], 1)} raw "
              f"{pct(i['senior_share_raw'], 1)} ({i['senior_postings']})")
    print("  excluded:", r2["excluded"])
    print(f"\nQ3 described n={r3['n_described']}, SQL n={r3['n_sql']} ({pct(r3['sql_share'], 1)}); "
          f"Excel|SQL {pct(r3['excel_given_sql'], 1)}, dbt|SQL {pct(r3['dbt_given_sql'], 1)}; "
          f"SQL+Excel no dbt {r3['n_sql_excel_no_dbt']}, SQL+dbt no Excel {r3['n_sql_dbt_no_excel']}, "
          f"Excel and dbt {r3['n_excel_and_dbt']} (Excel {r3['excel_postings']}, dbt {r3['dbt_postings']})")
    for r in r3["with_sql"][:15]:
        print(f"  with SQL: {r['skill']:<20} {pct(r['share_of_sql_postings'], 1)} vs {pct(r['share_of_all_postings'], 1)} "
              f"overall, lift {r['lift']}")
    for r in r3["excel_vs_dbt"][:8] + r3["excel_vs_dbt"][-8:]:
        print(f"  excel vs dbt: {r['skill']:<20} {pct(r['sql_excel_share'], 1)} vs {pct(r['sql_dbt_share'], 1)}")
    for r in r3["strongest_pairs"]:
        print(f"  pair: {r['a']} + {r['b']}: {r['postings']} postings, lift {r['lift']}")
    print(f"\nQ4 open entry/intern {r4['open_entry_intern_total']} at {r4['companies_with_any']} companies, "
          f"top 10 share {pct(r4['top10_share'], 1)}")
    for t in r4["top"]:
        print(f"  {t['company']}: {t['open_entry_intern']} (intern {t['interns']}, entry {t['entry']}, {t['main_family']})")
    print("\nQ5", json.dumps(r5_out, indent=1, default=str))
    print("\nQ6", json.dumps(r6, indent=1, default=str))
    print("\nclassification check", json.dumps(check))
    print("\nderived", json.dumps(derived))
    print("\nfigures:", figures)


if __name__ == "__main__":
    main()
