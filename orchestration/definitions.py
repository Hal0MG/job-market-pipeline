"""Dagster orchestration: the snapshot, every dbt model and test, and the BI exports as one asset graph.

    dagster dev -m orchestration.definitions                          # UI at http://localhost:3000
    dagster job execute -m orchestration.definitions -j daily_refresh  # one run, no UI (what run.ps1 does)

The dbt sources raw.postings and raw.descriptions are produced by the snapshot asset, so Dagster runs it first
and draws the whole lineage: snapshot -> staging -> intermediate -> marts -> BI exports. dbt tests run as asset checks.
Set JOB_MARKET_TARGET=bigquery to also load the snapshot into BigQuery and run dbt there (docs/BIGQUERY.md).
The findings report is its own job (refresh_findings): its text is a dated write-up, so it is not refreshed every day.
"""
import os
import subprocess
import sys
from pathlib import Path

from dagster import (
    AssetExecutionContext,
    AssetKey,
    AssetSelection,
    AssetSpec,
    Definitions,
    MaterializeResult,
    ScheduleDefinition,
    asset,
    define_asset_job,
    multi_asset,
)
from dagster_dbt import DbtCliResource, DbtProject, dbt_assets, get_asset_key_for_model

ROOT = Path(__file__).resolve().parents[1]
PYTHON = sys.executable
dbt_project = DbtProject(project_dir=ROOT / "dbt", profiles_dir=ROOT / "dbt")
dbt_project.prepare_if_dev()  # parses dbt when run under `dagster dev`; run.ps1 runs `dbt parse` itself

TARGET = os.environ.get("JOB_MARKET_TARGET", "dev")  # dbt target: dev (DuckDB) or bigquery
MARTS = ["mart_skill_demand", "mart_company_demand", "mart_posting_lifetime", "mart_daily_open_postings",
         "mart_weekly_skill_share", "mart_posting_survival", "mart_posting_survival_summary"]


def _run(context: AssetExecutionContext, *args: str) -> str:
    """Run one of the repo's scripts with this venv's Python, log its output, fail the asset if it fails."""
    proc = subprocess.run([PYTHON, *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    for line in (proc.stdout + proc.stderr).splitlines():
        context.log.info(line)
    if proc.returncode:
        raise RuntimeError(f"{' '.join(args)} exited {proc.returncode}")
    return proc.stdout


@multi_asset(
    specs=[
        AssetSpec(AssetKey(["raw", "postings"]), description="Daily Parquet snapshot of every posting (read-only from ds-scout)."),
        AssetSpec(AssetKey(["raw", "descriptions"]), description="Description text for data-role postings, appended once each."),
    ],
    group_name="ingest",
)
def raw_snapshot(context: AssetExecutionContext):
    out = _run(context, "extract/snapshot.py")
    if TARGET == "bigquery":
        out += _run(context, "extract/load_bigquery.py")
    summary = out.strip().splitlines()[-1] if out.strip() else ""
    yield MaterializeResult(asset_key=AssetKey(["raw", "postings"]), metadata={"summary": summary})
    yield MaterializeResult(asset_key=AssetKey(["raw", "descriptions"]), metadata={"summary": summary})


@dbt_assets(manifest=dbt_project.manifest_path)
def warehouse(context: AssetExecutionContext, dbt: DbtCliResource):
    """dbt build: seeds, models and their tests (tests become Dagster asset checks)."""
    yield from dbt.cli(["build", "--target", TARGET], context=context).stream()


def _dbt_keys(*models: str) -> list[AssetKey]:
    """The asset keys Dagster gave these dbt models (schema/model), so downstream assets wire to the real ones."""
    return [get_asset_key_for_model([warehouse], m) for m in models]


@asset(deps=_dbt_keys(*MARTS), group_name="bi", description="Star schema and marts as CSV/Parquet, plus the Excel workbook.")
def bi_exports(context: AssetExecutionContext) -> MaterializeResult:
    out = _run(context, "analysis/export_bi.py")
    return MaterializeResult(metadata={"output": out[-2000:]})


@asset(deps=_dbt_keys(*MARTS, "int_posting_skills"), group_name="report",
       description="Numbers and charts behind docs/FINDINGS.md. Run on demand; the report text is dated.")
def findings_report(context: AssetExecutionContext) -> MaterializeResult:
    out = _run(context, "analysis/findings.py")
    return MaterializeResult(metadata={"output": out[-2000:]})


daily_refresh = define_asset_job(
    "daily_refresh",
    selection=AssetSelection.all() - AssetSelection.assets(findings_report),
    description="Snapshot, dbt build with tests, BI exports.",
)
findings_job = define_asset_job("refresh_findings", selection=AssetSelection.assets(findings_report))

defs = Definitions(
    assets=[raw_snapshot, warehouse, bi_exports, findings_report],
    jobs=[daily_refresh, findings_job],
    # Active whenever the Dagster daemon runs (`dagster dev`). Without it, Windows Task Scheduler calls run.ps1,
    # which executes the same job once.
    schedules=[ScheduleDefinition(job=daily_refresh, cron_schedule="0 21 * * *", execution_timezone="America/Chicago")],
    # The venv is not activated under Task Scheduler, so point at its dbt directly.
    resources={"dbt": DbtCliResource(project_dir=dbt_project, dbt_executable=str(Path(PYTHON).with_name("dbt")))},
)
