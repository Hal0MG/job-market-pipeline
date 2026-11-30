"""The Dagster definitions load, and the asset graph is wired the way run.ps1 expects.

Needs a dbt manifest: run `dbt parse` in dbt/ first (run.ps1 does).
"""
from dagster import AssetKey
from dagster_dbt import get_asset_key_for_model

from orchestration.definitions import defs, warehouse


def dbt_key(model):
    return get_asset_key_for_model([warehouse], model)


def test_jobs_and_schedule_resolve():
    jobs = {j.name for j in defs.resolve_all_job_defs()}
    assert {"daily_refresh", "refresh_findings"} <= jobs
    assert [s.cron_schedule for s in defs.schedules] == ["0 21 * * *"]


def test_dbt_sources_come_from_the_snapshot_asset():
    graph = defs.resolve_asset_graph()
    keys = set(graph.get_all_asset_keys())
    for k in (AssetKey(["raw", "postings"]), AssetKey(["raw", "descriptions"]), dbt_key("stg_postings"),
              dbt_key("int_posting_skills"), dbt_key("mart_skill_demand"), AssetKey("bi_exports")):
        assert k in keys
    assert AssetKey(["raw", "postings"]) in graph.get(dbt_key("stg_postings")).parent_keys


def test_downstream_assets_hang_off_the_real_dbt_marts():
    graph = defs.resolve_asset_graph()
    for mart in ("mart_skill_demand", "mart_weekly_skill_share", "mart_posting_survival", "mart_posting_survival_summary"):
        assert dbt_key(mart) in graph.get(AssetKey("bi_exports")).parent_keys
    assert dbt_key("mart_posting_survival") in graph.get(dbt_key("mart_posting_survival_summary")).parent_keys
    assert dbt_key("int_posting_skills") in graph.get(AssetKey("findings_report")).parent_keys
    # No stray keys: every asset is either the snapshot, a dbt node, or one of the two Python assets.
    stray = [k for k in graph.get_all_asset_keys() if len(k.path) == 1 and k.path[0] not in ("bi_exports", "findings_report")]
    assert stray == []


def test_daily_job_leaves_out_the_dated_findings_report():
    job = defs.resolve_job_def("daily_refresh")
    selected = job.asset_layer.selected_asset_keys
    assert AssetKey("findings_report") not in selected
    assert AssetKey("bi_exports") in selected
