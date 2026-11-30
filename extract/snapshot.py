"""Take a daily snapshot of ds-scout's postings into Parquet, read-only.

ds-scout's database is opened with mode=ro, and it runs in WAL mode, so this never blocks or changes
the app while it is in use. Only the market columns in POSTING_COLS are copied; nothing personal.

    python extract/snapshot.py                      # today's snapshot
    python extract/snapshot.py --source PATH --date 2026-11-22

Writes:
    data/raw/postings/snapshot_date=YYYY-MM-DD/postings.parquet   every posting, no description (re-written if run twice a day)
    data/raw/descriptions/added=YYYY-MM-DD.parquet                descriptions for data-role postings not seen before
"""
from __future__ import annotations

import argparse
import datetime as dt
import sqlite3
import sys
from pathlib import Path

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SOURCE = ROOT.parent / "ds-scout" / "data" / "scout.db"
RAW = ROOT / "data" / "raw"
BATCH = 20_000

POSTING_COLS = ["id", "company_id", "company", "title", "ats", "locations", "remote", "posted_at",
                "first_seen", "last_seen", "status", "filter_reason"]
POSTING_SCHEMA = pa.schema([("id", pa.string()), ("company_id", pa.int64()), ("company", pa.string()),
                            ("title", pa.string()), ("ats", pa.string()), ("locations", pa.string()),
                            ("remote", pa.int64()), ("posted_at", pa.string()), ("first_seen", pa.string()),
                            ("last_seen", pa.string()), ("status", pa.string()), ("filter_reason", pa.string())])
DESC_SCHEMA = pa.schema([("id", pa.string()), ("description", pa.string())])

# Descriptions are large, so only postings ds-scout's title filter treats as data roles keep theirs
# (entry level and senior both, so the two can be compared). Everything else is counted, not read.
DATA_ROLE = "description is not null and (filter_reason is null or filter_reason not like 'title: not a data%')"


def connect_ro(path: Path) -> sqlite3.Connection:
    if not path.exists():
        sys.exit(f"source not found: {path}")
    con = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True, timeout=30)
    con.execute("PRAGMA query_only = 1")
    return con


def write_batches(cur: sqlite3.Cursor, schema: pa.Schema, out: Path, skip: set[str] | None = None) -> int:
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    n = 0
    with pq.ParquetWriter(tmp, schema, compression="zstd") as w:
        while rows := cur.fetchmany(BATCH):
            if skip:
                rows = [r for r in rows if str(r[0]) not in skip]
            if not rows:
                continue
            cols = list(zip(*rows))
            arrays = [pa.array([None if v is None else (str(v) if f.type == pa.string() else v) for v in c], f.type)
                      for c, f in zip(cols, schema)]
            w.write_table(pa.Table.from_arrays(arrays, schema=schema))
            n += len(rows)
    if n:
        tmp.replace(out)
    else:
        tmp.unlink()
    return n


def known_description_ids() -> set[str]:
    files = list((RAW / "descriptions").glob("*.parquet"))
    if not files:
        return set()
    glob = (RAW / "descriptions" / "*.parquet").as_posix()
    return {r[0] for r in duckdb.sql(f"select id from read_parquet('{glob}')").fetchall()}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", type=Path, default=DEFAULT_SOURCE, help="ds-scout's scout.db (opened read-only)")
    ap.add_argument("--date", default=dt.date.today().isoformat(), help="snapshot date, YYYY-MM-DD")
    args = ap.parse_args()

    con = connect_ro(args.source)
    cur = con.cursor()

    cur.execute(f"select {', '.join(POSTING_COLS)} from jobs")
    out = RAW / "postings" / f"snapshot_date={args.date}" / "postings.parquet"
    n_post = write_batches(cur, POSTING_SCHEMA, out)

    known = known_description_ids()
    cur.execute(f"select id, description from jobs where {DATA_ROLE}")
    n_desc = write_batches(cur, DESC_SCHEMA, RAW / "descriptions" / f"added={args.date}.parquet", skip=known)
    con.close()

    print(f"snapshot {args.date}: {n_post:,} postings, {n_desc:,} new descriptions ({len(known):,} already held)")


if __name__ == "__main__":
    main()
