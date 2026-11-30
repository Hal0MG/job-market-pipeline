# Entry-level data job market pipeline

What do data jobs actually ask for, and how does that change? This pipeline takes a daily snapshot of
job postings collected from public company job boards (Greenhouse, Lever, Ashby, SmartRecruiters, Workday),
models them in a warehouse with dbt, tests them, and produces tables for skill demand, hiring by company,
and how long postings stay open.

First snapshot (2026-11-22): **221,476 postings from 2,308 companies**, of which 13,539 are data roles with full descriptions.

## Architecture

```
public job boards ──► ds-scout (collector, separate private tool, SQLite)
                              │  read-only, daily
                              ▼
                    extract/snapshot.py ──► data/raw/postings/snapshot_date=YYYY-MM-DD/*.parquet
                                            data/raw/descriptions/added=YYYY-MM-DD.parquet
                              │
                              ▼
          Dagster job daily_refresh (orchestration/definitions.py), 9 pm via Task Scheduler
                              │
                    dbt  ──  DuckDB locally (dev), BigQuery (--target bigquery, extract/load_bigquery.py)
                      staging       stg_postings, stg_descriptions
                      intermediate  int_postings (role family, seniority), int_posting_skills (seed dictionary)
                      marts         mart_skill_demand, mart_company_demand,
                                    mart_posting_lifetime, mart_daily_open_postings,
                                    mart_weekly_skill_share, mart_posting_survival(_summary)
                              │
                              ▼
                    bi_exports: star schema CSV/Parquet + Excel workbook ──► Power BI (powerbi/BUILD_GUIDE.md)
```

The snapshot step opens the collector's database with `mode=ro` (it runs in WAL mode, so reads never
block it) and copies only market fields (listed in extract/snapshot.py).

## Run

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.\run.ps1                       # one Dagster run: snapshot, dbt build (11 models, 37 tests), BI exports
```

- **Dagster UI:** `$env:DAGSTER_HOME="$PWD\.dagster"; .venv\Scripts\dagster dev -m orchestration.definitions`, then
  http://localhost:3000 shows the asset graph from snapshot to BI exports, every run, and the dbt tests as asset checks.
  While `dagster dev` runs, its own 9 pm schedule fires; otherwise Task Scheduler runs `run.ps1`.
- **BigQuery:** the same models run there with `dbt build --target bigquery`. See [docs/BIGQUERY.md](docs/BIGQUERY.md).
- **Step by step:** `python extract\snapshot.py`, then `cd dbt` and `..\.venv\Scripts\dbt build`.
  `dbt docs generate` and `dbt docs serve` show the lineage graph.
- **Tests:** `.venv\Scripts\python -m pytest` checks the Dagster wiring (run `dbt parse` in dbt\ first) and checks the
  Kaplan-Meier SQL against a plain numpy product-limit calculation on synthetic data.

## Models

| Model | Grain | What it answers |
|---|---|---|
| `int_postings` | posting | Role family (Analytics, Data science, ML / AI, Data engineering) and seniority from the title |
| `int_posting_skills` | posting × skill | Which of 44 skills (`seeds/skills.csv`, regex per skill) a description mentions |
| `mart_skill_demand` | role family × seniority × skill | Share of postings asking for each skill |
| `mart_company_demand` | company | Data roles, entry-level roles, open roles, remote share |
| `mart_posting_lifetime` | role family × seniority | Median days a closed posting stayed up |
| `mart_daily_open_postings` | day × role family × seniority | Open postings over time, one point per snapshot |
| `mart_weekly_skill_share` | ISO week × role family × seniority × skill | Share of open, described postings asking for each skill, week by week |
| `mart_posting_survival` | role family × day | Kaplan-Meier survival from the day a posting was first seen; open postings are right-censored |
| `mart_posting_survival_summary` | role family | Median survival days (null until S(t) reaches 0.5), S(7), follow-up length |

## Power BI report

[powerbi/job_market.pbip](powerbi/job_market.pbip) is a Power BI Project (TMDL model, PBIR report) over the star-schema
exports: fact_posting, dim_company, dim_skill, dim_date and a posting × skill bridge table, with single-direction filters,
RANKX top-N, and USERELATIONSHIP for the inactive first-seen and last-seen dates. Open it in Power BI Desktop and
refresh. [powerbi/BUILD_GUIDE.md](powerbi/BUILD_GUIDE.md) explains every design choice and lists the numbers to check.

![Overview page](docs/figures/powerbi_overview.jpg)

![Skills page](docs/figures/powerbi_skills.jpg)

## Known limits

- Coverage is the companies the collector tracks, not the whole market. It leans toward tech and companies using these job boards.
- Skills are found by regular expressions. An audit with LLM-made labels ([docs/SKILL_AUDIT.md](docs/SKILL_AUDIT.md)) puts
  precision at about 95% on 615 judged matches and recall at about 95% on 54 labeled postings (in-sample, so optimistic).
  Both counts leave out labeled postings that are now AI-training gigs, which the mart no longer counts as data roles.
  Company "about us" text that names a tool still counts as a mention. Rerun with `python scripts\skill_audit.py`.
- Lifetime and trend tables only become meaningful after a few weeks of daily snapshots (tracking began 2026-11-18).
- Survival counts days from when the collector first saw a posting. Postings already up on 2026-11-18 start the clock
  that day, so their times are remaining time, not age (left truncation; see the model description in `schema.yml`).

## Next

- [x] Schedule `run.ps1` daily (Windows Task Scheduler, 9 pm, catches up if the PC was off; logs in `logs`)
- [x] Orchestrate with Dagster: one asset graph from snapshot to BI exports, dbt tests as asset checks
- [x] BigQuery target: cross-database macros, loader, offline compile check ([docs/BIGQUERY.md](docs/BIGQUERY.md))
- [x] Run it on a real BigQuery sandbox project: `dbt build --target bigquery` passes all 49 nodes, and every mart's row count matches DuckDB
- [x] Power BI pack: star-schema exports, DAX measures and build guide ([powerbi/BUILD_GUIDE.md](powerbi/BUILD_GUIDE.md)); Excel workbook with formulas ([excel/PIVOT_STEPS.md](excel/PIVOT_STEPS.md))
- [x] Power BI report as a PBIP project (two pages, checked against the marts), and a PivotTable with a remote slicer and a 100% stacked PivotChart ([excel/PIVOT_STEPS.md](excel/PIVOT_STEPS.md))
- [x] Audit skill extraction: precision 86% to 95%, recall 78% to 95% ([docs/SKILL_AUDIT.md](docs/SKILL_AUDIT.md), LLM labels)
- [ ] Human-label a fresh sample of postings to confirm the audit numbers out of sample
- [x] First findings write-up ([docs/FINDINGS.md](docs/FINDINGS.md)), reproducible with `python analysis\findings.py`
- [x] Weekly skill-share trend (`mart_weekly_skill_share`); two weeks so far, so it needs more weeks before reading a trend
- [x] Posting survival with right-censoring (`mart_posting_survival`), checked against a numpy product-limit calculation
- [ ] Move aggregator removal and duplicate collapsing from analysis/findings.py into dbt
