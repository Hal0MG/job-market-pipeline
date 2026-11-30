"""Load the Parquet snapshots into BigQuery's raw dataset, so `dbt build --target bigquery` has its sources.

    set GCP_PROJECT=your-project-id
    python extract/load_bigquery.py            # replaces raw.postings and raw.descriptions
    python extract/load_bigquery.py --dry-run  # shows what would be loaded, touches nothing

Works on the free BigQuery sandbox: load jobs only, no DML. Each run replaces both tables with every snapshot
on disk, so the cloud copy always matches data/raw. Auth is Application Default Credentials
(`gcloud auth application-default login`). See docs/BIGQUERY.md.
"""
import argparse
import io
import os
import sys
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"

# Every snapshot day in one table, snapshot_date taken from the folder name (as DuckDB's hive_partitioning does).
POSTINGS_SQL = f"""
select cast(snapshot_date as date) as snapshot_date, * exclude (snapshot_date)
from read_parquet('{(RAW / "postings" / "*" / "*.parquet").as_posix()}', hive_partitioning = true)
"""
DESCRIPTIONS_SQL = f"select * from read_parquet('{(RAW / 'descriptions' / '*.parquet').as_posix()}')"


def to_parquet_bytes(sql: str) -> tuple[bytes, int]:
    con = duckdb.connect()
    table = con.sql(sql).to_arrow_table()
    n = table.num_rows
    con.close()
    import pyarrow.parquet as pq

    buf = io.BytesIO()
    pq.write_table(table, buf, compression="zstd")
    return buf.getvalue(), n


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--project", default=os.environ.get("GCP_PROJECT"), help="GCP project id (default: $GCP_PROJECT)")
    ap.add_argument("--dataset", default="raw")
    ap.add_argument("--location", default="US")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    tables = {"postings": POSTINGS_SQL, "descriptions": DESCRIPTIONS_SQL}
    payloads = {name: to_parquet_bytes(sql) for name, sql in tables.items()}
    for name, (data, n) in payloads.items():
        print(f"{args.dataset}.{name}: {n:,} rows, {len(data) / 1e6:.1f} MB")
    if args.dry_run:
        return 0
    if not args.project:
        sys.exit("set GCP_PROJECT or pass --project")

    from google.cloud import bigquery

    client = bigquery.Client(project=args.project, location=args.location)
    client.create_dataset(bigquery.Dataset(f"{args.project}.{args.dataset}"), exists_ok=True)
    config = bigquery.LoadJobConfig(source_format=bigquery.SourceFormat.PARQUET,
                                    write_disposition=bigquery.WriteDisposition.WRITE_TRUNCATE)
    for name, (data, n) in payloads.items():
        job = client.load_table_from_file(io.BytesIO(data), f"{args.project}.{args.dataset}.{name}", job_config=config)
        job.result()
        loaded = client.get_table(job.destination).num_rows
        print(f"loaded {args.dataset}.{name}: {loaded:,} rows")
        if loaded != n:
            sys.exit(f"row count mismatch for {name}: {loaded} in BigQuery, {n} on disk")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
