# Running the warehouse on BigQuery

The same dbt models run on DuckDB (local, the default) and BigQuery. The few SQL differences live in
`dbt/macros/cross_db.sql`. Every model and test compiles to SQL that parses as BigQuery, checked offline with sqlglot.
It has not been run against a real BigQuery project yet. The steps below do that once.

## One-time setup (about 15 minutes, free, no card)

1. Go to https://console.cloud.google.com/bigquery and sign in with a Google account. Accept the BigQuery sandbox
   when offered. The sandbox is free: 10 GB storage and 1 TB of queries a month. This project uses about 30 MB.
2. Create a project (top bar > project picker > New project). Note its **project ID**, for example `job-market-4821`.
3. Install the Google Cloud CLI: https://cloud.google.com/sdk/docs/install (Windows installer).
4. In a new PowerShell window, sign in for local tools:
   ```powershell
   gcloud auth application-default login
   gcloud config set project YOUR_PROJECT_ID
   ```

## Load and build

```powershell
cd job-market-pipeline                                 # the repo root
$env:GCP_PROJECT = "YOUR_PROJECT_ID"
.venv\Scripts\python extract\load_bigquery.py          # raw.postings and raw.descriptions, about 25 MB
cd dbt
..\.venv\Scripts\dbt build --target bigquery          # seeds, 11 models, 37 tests
```

Datasets created: `raw`, `seeds`, `staging`, `intermediate`, `marts`. In the BigQuery console, compare
`marts.mart_skill_demand` with the DuckDB table; row counts should match.

To run the whole Dagster job against BigQuery instead of DuckDB:

```powershell
$env:JOB_MARKET_TARGET = "bigquery"
$env:DAGSTER_HOME = "$PWD\.dagster"
.venv\Scripts\dagster job execute -m orchestration.definitions -j daily_refresh
```

## Notes

- Sandbox tables expire after 60 days unless you add billing. Rerun the load and build to refresh them.
- One known difference: `cast(last_seen_at as date)` uses UTC on BigQuery and the local time zone on DuckDB, so a
  posting last seen near midnight can land on a neighbouring day in `mart_posting_lifetime`.
  `mart_posting_survival` and `mart_weekly_skill_share` use the `utc_date` macro instead, so they give the same days on
  both targets.
- `analysis/findings.py` and `analysis/export_bi.py` read the DuckDB file only.
