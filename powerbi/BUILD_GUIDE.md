# Power BI build guide

There are two ways to get the report.

**Open the project.** `powerbi/job_market.pbip` is a Power BI Project (developer mode) that already holds
the model and the report described below. The semantic model is in `job_market.SemanticModel/definition/`
as TMDL text files, and the report is in `job_market.Report/definition/` as PBIR JSON files.

1. Run the export (section 0, step 1) so `exports/bi/` has the five CSVs.
2. Open `powerbi/job_market.pbip` in Power BI Desktop. The project is saved without data, so the visuals
   are empty at first. Click Home > **Refresh** once.
3. The CSV folder comes from the text parameter `ExportFolder`, set to the
   absolute path of `exports\bi\` on the machine that built the project. Power BI needs an absolute path,
   so after cloning or moving the repo, change it in Home > Transform data > **Edit parameters**, or edit the path in
   `job_market.SemanticModel/definition/expressions.tmdl`. Keep the trailing backslash.
4. Save with File > Save. Power BI writes `.pbi/cache.abf` and `.pbi/localSettings.json`, which are
   ignored by git. The first save also writes files such as `.pbi/editorSettings.json` and
   `diagramLayout.json`, may add a culture file under `definition/cultures/`, and may reformat some TMDL
   and JSON files. Those belong in git, so commit them once after the first save.

**Build it by hand.** The rest of this guide is the step-by-step build, and it also explains each part of
the project: why the bridge table, why single-direction filters, what each measure does. If you build by
hand, plan on 60 to 90 minutes in Power BI Desktop (Microsoft Store version).

The data comes from `exports/bi/`, which `analysis/export_bi.py` writes from the dbt warehouse.
All DAX is also in [measures.dax](measures.dax), with comments.

Numbers below are from the 2026-11-30 export. After a new export they will change. The Headline checks
sheet in `exports/job_market_summary.xlsx` is rebuilt by the same export, so use it for the current values.

## 0. Before you start

1. Run the export from the project root:
   ```powershell
   .venv\Scripts\python analysis\export_bi.py
   ```
   It prints row counts. On 2026-11-30 they were `fact_posting 32,528`,
   `bridge_posting_skill 111,694`, `dim_company 2,567`, `dim_skill 44`, `dim_date 5,479`.
2. Open Power BI Desktop and start a blank report. Save it as `powerbi\job_market.pbix`
   (the `.pbix` holds data, so keep it out of git or add `*.pbix` to `.gitignore`).
3. File > Options and settings > Options > **Current file** > Data load:
   - Untick **Autodetect new relationships after data is loaded**. You will build them yourself.
   - Under Time intelligence, untick **Auto date/time**. You have a real date table, and auto date/time
     adds a hidden date table for every date column.

## 1. The model

| Table | Grain | Rows | Key |
|---|---|---|---|
| `fact_posting` | one data-role posting | 32,528 | `posting_key` |
| `dim_company` | one company | 2,567 | `company_key` |
| `dim_skill` | one skill from the dictionary | 44 | `skill_key` |
| `bridge_posting_skill` | one posting and one skill it mentions | 111,694 | `posting_key` + `skill_key` |
| `dim_date` | one calendar day, 2012-01-01 to 2026-12-31 | 5,479 | `date` |

`fact_posting` columns: `posting_key`, `posting_id`, `company_key`, `title`, `role_family`, `seniority`,
`seniority_order`, `is_remote`, `is_closed`, `has_description`, `posted_on`, `first_seen_date`,
`last_seen_date`, `days_open`.
The flags are 1 for yes and 0 for no. `days_open` is blank unless the posting closed and has a posted date.
Only 21,200 of the 32,528 postings have a description, and only those can mention a skill.

The seven marts are also exported to `exports/bi/marts/` so you can cross-check numbers. You do not need
to load them.

## 2. Get data

Do this five times, once per file in `exports\bi\`: `fact_posting.csv`, `dim_company.csv`,
`dim_skill.csv`, `bridge_posting_skill.csv`, `dim_date.csv`.

1. Home > Get data > **Text/CSV** > pick the file > Open.
2. In the preview, check: File Origin **65001: Unicode (UTF-8)**, Delimiter **Comma**.
   Company names with accents should look right. If they do not, the origin is wrong.
3. Click **Transform Data**, not Load. You fix the types in Power Query first.

Tip: after the first file is in Power Query, use Home > New Source > Text/CSV for the other four,
then click Close & Apply once at the end.

Optional: Get data > **Parquet** reads the `.parquet` files next to the CSVs and keeps the types.
The CSV route is what most job descriptions mean by "import and clean data", so it is the one used here.

## 3. Set data types in Power Query

Click the type icon left of each column name and pick the type. Do not trust the automatic
"Changed Type" step. It looks at the first 200 rows only, and two columns trip it up:
`days_open` is blank in the first rows, and `year_month` ("2026-11") gets read as a date.

| Table | Whole Number | Text | Date |
|---|---|---|---|
| fact_posting | posting_key, company_key, seniority_order, is_remote, is_closed, has_description, days_open | posting_id, title, role_family, seniority | posted_on, first_seen_date, last_seen_date |
| dim_company | company_key | company, ats, main_role_family | |
| dim_skill | skill_key | skill, category | |
| bridge_posting_skill | posting_key, skill_key | | |
| dim_date | date_key, year, quarter_num, month_num, year_month_num, day_of_week_num, is_weekend | quarter, month_name, year_month, day_name | date, week_start |

If Power BI asks "Replace current" or "Add new step", pick **Replace current**.
Then Home > **Close & Apply**. Check the row counts in the Data pane (Table view, bottom left).

## 4. Relationships

Go to Model view. Home > Manage relationships > New. Build these six. For each one set
Cardinality and Cross filter direction exactly as shown.

| # | From (one side) | To (many side) | Cardinality | Cross filter | Active |
|---|---|---|---|---|---|
| 1 | dim_company[company_key] | fact_posting[company_key] | One to many | Single | Yes |
| 2 | fact_posting[posting_key] | bridge_posting_skill[posting_key] | One to many | Single | Yes |
| 3 | dim_skill[skill_key] | bridge_posting_skill[skill_key] | One to many | Single | Yes |
| 4 | dim_date[date] | fact_posting[posted_on] | One to many | Single | Yes |
| 5 | dim_date[date] | fact_posting[first_seen_date] | One to many | Single | **No** |
| 6 | dim_date[date] | fact_posting[last_seen_date] | One to many | Single | **No** |

Power BI allows only one active path between two tables, so 5 and 6 must be inactive (dotted line).
The measures `Postings by First Seen` and `Postings by Last Seen` turn them on with `USERELATIONSHIP`.

### Why a bridge table

A posting asks for many skills and a skill appears in many postings. That is many-to-many.
Putting skills in the fact table would repeat each posting once per skill (111,694 rows instead of 32,528),
and every count would be wrong unless you remembered to distinct-count. The bridge keeps the fact table
at one row per posting. Skill filters reach postings only through the bridge, and only in the measures
that ask for it.

### Why single direction

Filters flow from the one side to the many side: dim_skill filters the bridge, fact_posting filters the
bridge, and nothing flows back up into fact_posting on its own. Three reasons:

1. **Correct denominators.** `Skill Share of Postings` divides postings with the skill by all described
   postings. With single direction, a skill filter does not touch fact_posting, so the denominator stays
   "all described postings". With both directions, picking SQL would also filter fact_posting to SQL
   postings, and every skill share would show 100%.
2. **No ambiguity.** Bidirectional filters across a bridge can create more than one path between tables.
   Power BI then refuses the relationship or picks a path you did not intend.
3. **Speed and predictability.** Each measure says exactly when it goes through the bridge
   (`CALCULATE ( [Postings], bridge_posting_skill )`). That is easier to read and to debug.

### Tidy the model

- Right-click and **Hide in report view**: the whole `bridge_posting_skill` table, `posting_key`,
  `company_key` (both tables), `skill_key` (both tables), `seniority_order`, `date_key`, `year_month_num`.
  Hidden columns still work in relationships and DAX.
- Sort by column (Table view, select the column, Column tools > Sort by column):
  `fact_posting[seniority]` by `seniority_order`, `dim_date[month_name]` by `month_num`,
  `dim_date[day_name]` by `day_of_week_num`. Now seniority shows Intern, Entry level,
  Mid / unspecified, Senior in order.

## 5. Mark dim_date as the date table

Table view > select `dim_date` > Table tools > **Mark as date table** > Date column: `date` > OK.
Power BI checks that `date` is a Date column with unique, non-blank, contiguous values. The export makes
whole calendar years, so the check passes. Time intelligence functions such as `DATESYTD` and
`SAMEPERIODLASTYEAR` now work against `dim_date`.

## 6. A calculated column

Table view > fact_posting > Table tools > **New column**:

```dax
Work Mode = IF ( fact_posting[is_remote] = 1, "Remote", "Not remote" )
```

This is a calculated column, not a measure. It is computed once per row at refresh and stored, so you
can put it in a slicer. Measures are computed at query time for whatever filters are on the visual.
Use columns for things you slice by, measures for things you add up.

## 7. Measures

1. Home > **Enter data** > name the table `_Measures` > Load. This is a home for the measures.
2. Select `_Measures`, then Modeling > **New measure** for each block below. After the first measure
   exists you can delete the empty `Column1`, and the table gets a calculator icon.
3. Set the format in Measure tools after each one.

| Measure | DAX | Format |
|---|---|---|
| Postings | `DISTINCTCOUNT ( fact_posting[posting_key] )` | Whole number, thousands separator |
| Described Postings | `CALCULATE ( [Postings], fact_posting[has_description] = 1 )` | Whole number, thousands separator |
| Entry-level Postings | `CALCULATE ( [Postings], fact_posting[seniority] IN { "Entry level", "Intern" } )` | Whole number, thousands separator |
| Entry-level Share | `DIVIDE ( [Entry-level Postings], [Postings] )` | Percentage, 1 decimal |
| Remote Postings | `CALCULATE ( [Postings], fact_posting[is_remote] = 1 )` | Whole number, thousands separator |
| Remote Share | `DIVIDE ( [Remote Postings], [Postings] )` | Percentage, 1 decimal |
| Open Postings | `CALCULATE ( [Postings], fact_posting[is_closed] = 0 )` | Whole number, thousands separator |
| Closed Postings With Days | `COUNT ( fact_posting[days_open] )` | Whole number, thousands separator |
| Postings with Skill | `CALCULATE ( [Postings], bridge_posting_skill )` | Whole number, thousands separator |
| Skill Share of Postings | `DIVIDE ( [Postings with Skill], [Described Postings] )` | Percentage, 1 decimal |
| Skill Share Entry | `CALCULATE ( [Skill Share of Postings], fact_posting[seniority] IN { "Entry level", "Intern" } )` | Percentage, 1 decimal |
| Skill Share Senior | `CALCULATE ( [Skill Share of Postings], fact_posting[seniority] = "Senior" )` | Percentage, 1 decimal |

The longer ones:

```dax
Median Days Open =
VAR ClosedWithDays =
    FILTER ( fact_posting, NOT ISBLANK ( fact_posting[days_open] ) )
RETURN
    MEDIANX ( ClosedWithDays, fact_posting[days_open] )
```
Format: Decimal number, 1 decimal.

```dax
Skill Share Entry minus Senior =
VAR EntryDen =
    CALCULATE ( [Described Postings], fact_posting[seniority] IN { "Entry level", "Intern" } )
VAR SeniorDen =
    CALCULATE ( [Described Postings], fact_posting[seniority] = "Senior" )
VAR EntryShare = [Skill Share Entry]
VAR SeniorShare = [Skill Share Senior]
RETURN
    IF (
        EntryDen > 0 && SeniorDen > 0
            && NOT ( ISBLANK ( EntryShare ) && ISBLANK ( SeniorShare ) ),
        COALESCE ( EntryShare, 0 ) - COALESCE ( SeniorShare, 0 )
    )
```
Format: Percentage, 1 decimal. Read it as percentage points. Positive means entry-level postings ask for
the skill more often than senior ones.

Why it tests the denominators and not the shares: when no posting in a group mentions a skill,
`[Postings with Skill]` is blank, so the share is blank. The true share is 0. If the measure only
checked that both shares exist, those bars would vanish. With the role_family slicer on page 2 that
hides 8 skill and role family pairs. One example is Analytics, Computer vision: entry 0.0%, senior
0.4%, so the gap is -0.4 points. The measure is blank only when a group has no described postings
or when neither group mentions the skill.

### Top N skills with RANKX

First the parameter table: Modeling > **New table**:

```dax
TopN = GENERATESERIES ( 5, 25, 5 )
```

It has one column, `'TopN'[Value]`, with 5, 10, 15, 20, 25. Quote the table name in DAX: TOPN is also a DAX function, so an unquoted `TopN[Value]` gives "The syntax for '[Value]' is incorrect". (Modeling > New parameter > Numeric range
builds the same thing through a dialog.) Then three measures:

```dax
Top N Value =
SELECTEDVALUE ( 'TopN'[Value], 10 )
```

```dax
Skill Rank =
IF (
    ISINSCOPE ( dim_skill[skill] ),
    RANKX (
        ALLSELECTED ( dim_skill[skill] ),
        [Skill Share of Postings],
        ,
        DESC,
        DENSE
    )
)
```

```dax
Top N Skill Share =
VAR N = [Top N Value]
RETURN
    IF (
        ISINSCOPE ( dim_skill[skill] ) && [Skill Rank] <= N,
        [Skill Share of Postings]
    )
```

How it works: for each skill on the axis, RANKX loops over all skills still allowed by the slicers
(`ALLSELECTED`), computes each one's share, and returns this skill's position. `ISINSCOPE` stops it from
ranking the total row. Skills ranked below N return blank, and Power BI hides rows where every measure is
blank. With DENSE, two skills tied at rank 10 both show.

### Inactive relationships

```dax
Postings by First Seen =
CALCULATE ( [Postings], USERELATIONSHIP ( fact_posting[first_seen_date], dim_date[date] ) )
```

```dax
Postings by Last Seen =
CALCULATE ( [Postings], USERELATIONSHIP ( fact_posting[last_seen_date], dim_date[date] ) )
```

## 8. Report layout

Set the canvas to 16:9 (Format pane with nothing selected > Canvas settings).

### Page 1: Overview

| Visual | Fields |
|---|---|
| Slicer (dropdown) | fact_posting[role_family] |
| Slicer (dropdown) | fact_posting[seniority] |
| Slicer (tiles) | fact_posting[Work Mode] |
| Slicer (dropdown) | dim_company[ats] |
| 4 cards (or one new Card visual with 4 values) | [Postings], [Entry-level Share], [Remote Share], [Median Days Open] |
| Stacked bar chart | Y-axis: fact_posting[role_family]. X-axis: [Postings]. Legend: fact_posting[seniority] |
| Clustered column chart | X-axis: fact_posting[role_family]. Y-axis: [Entry-level Share] |
| Table | dim_company[company], [Postings], [Entry-level Postings], [Entry-level Share], [Remote Share]. Filters pane: company, Filter type **Top N**, Show items Top 15, By value [Postings] |
| Column chart | X-axis: dim_date[year_month]. Y-axis: [Postings]. Filters pane on this visual: dim_date[year] is 2026. Title: "Postings by posted month" |

Optional: a small table with dim_date[date] and [Postings by First Seen] shows how many postings the
collector first saw each day (tracking began 2026-11-17).

### Page 2: Skills

| Visual | Fields |
|---|---|
| Slicer (dropdown) | fact_posting[role_family] |
| Slicer (dropdown) | dim_skill[category] |
| Slicer (single select, tiles) | TopN[Value]. Format > Slicer settings > Selection > Single select on |
| Card | [Described Postings], titled "Postings with a description (the denominator)" |
| Bar chart | Y-axis: dim_skill[skill]. X-axis: [Top N Skill Share]. Sort by Top N Skill Share, descending. Title: "Top skills by share of postings" |
| Matrix | Rows: dim_skill[skill]. Columns: fact_posting[seniority]. Values: [Skill Share of Postings]. Format > Cell elements > Background color on (gradient) |
| Bar chart | Y-axis: dim_skill[skill]. X-axis: [Skill Share Entry minus Senior]. Sort descending. Format > Bars > Colors > fx: rules, green if value > 0, red if value < 0. Title: "Entry-level minus senior, percentage points" |

Do not put a seniority slicer on this page. The gap measure overrides seniority on purpose, and the matrix
already splits by it.

## 9. Check your numbers

With no slicers selected you should see:

| Where | Expected |
|---|---|
| Postings | 32,528 |
| Described Postings | 21,200 |
| Entry-level Postings | 2,887 |
| Entry-level Share | 8.9% |
| Remote Share | 16.2% (5,273 postings) |
| Median Days Open | 14.0 (over 2,760 closed postings) |
| Postings by role family | Other data 13,998, ML / AI 8,809, Analytics 4,649, Data science 3,030, Data engineering 2,042 |
| Top company by Postings | Jobgether, 1,337 |
| Top 5 skills, all roles | Python 46.3%, Stakeholders 46.1%, Machine learning 36.7%, LLMs / GenAI 32.5%, SQL 29.9% |
| Top 5 skills, role family Analytics | Stakeholders 65.2%, SQL 58.6%, Dashboards 44.3%, Python 41.6%, Statistics 35.1% |
| Matrix cell Analytics, Entry level, SQL (slicer role family = Analytics) | 45.2% |
| Entry minus Senior, largest | Statistics +11.9, Python +11.8 |
| Skill Share of Postings in a card (no skill in context) | 94.8%, the share of described postings that mention at least one skill |
| Entry minus Senior, smallest | Stakeholders -25.8, Model deployment -14.4 |
| Entry minus Senior, Computer vision (slicer role family = Analytics) | -0.4. If this bar is missing, the measure still tests the shares instead of the denominators |

These match `mart_skill_demand`, `mart_company_demand` and `mart_posting_lifetime` and the Headline checks
sheet in `exports/job_market_summary.xlsx`. If skill shares all read 100%, a relationship is set to Both.
If they are too low, check that `Described Postings` uses `has_description = 1`.

## 10. Design notes

- **Grain first.** The fact table is one row per data-role posting. Every measure depends on that, so it
  was fixed before anything else.
- **Star schema.** Postings sit in the middle, with company, skill and date around them. Integer surrogate
  keys compress well in VertiPaq and make relationships cheap. The text ID stays as an attribute.
- **Many-to-many through a bridge.** A posting has many skills. The fact table stays at one row per
  posting, and posting-skill pairs live in a bridge. Skill measures go through the bridge with
  `CALCULATE ( [Postings], bridge_posting_skill )`, which uses the bridge as a filter on the fact table.
- **Single-direction filters.** With bidirectional filters a skill slicer would also filter the
  denominator, and every share would be 100%. Single direction keeps the denominator as all described
  postings, avoids ambiguous paths, and is faster.
- **The right denominator.** Only 21,200 of 32,528 postings have a description. Skill share divides by
  those, not by all postings; otherwise every skill would be understated by about a third.
- **Measures over calculated columns.** Shares are measures because they have to respond to filters.
  The only calculated column is Work Mode, which a slicer needs.
- **DIVIDE and CALCULATE.** DIVIDE handles divide-by-zero without IFERROR. CALCULATE changes the filter
  context, for example `seniority IN { "Entry level", "Intern" }` for the entry-level measures.
- **Role-playing date.** One date table, three date columns. posted_on is the active relationship;
  first seen and last seen are inactive and turned on with USERELATIONSHIP. The date table is marked so
  time intelligence works.
- **RANKX with ALLSELECTED.** The top-N measure ranks within the current selection, so a category
  slicer gives top skills within that category.
- **Reconciliation.** Every number in the report matches the dbt marts. The export script and the
  Excel checks sheet confirm it, and row counts in the CSVs match the warehouse exactly.
- **Limits.** Coverage is the companies the collector tracks, not the whole market. Skills come from
  regular expressions, about 95% precision in the audit (`docs/SKILL_AUDIT.md`). Days open only covers
  postings that closed after tracking began on 2026-11-18, so it is a small, early sample.

## Refreshing

Run the export again, then Home > Refresh in Power BI. The file paths stay the same. The surrogate keys
are rebuilt on each export, which is fine because all five tables refresh together.
