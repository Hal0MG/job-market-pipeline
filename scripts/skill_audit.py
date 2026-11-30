"""Measure the skill dictionary (dbt/seeds/skills.csv) against the labeled audit sets.

Inputs (all in audit/):
  precision_samples.json     15 regex matches per skill, plus the pattern in force when they were
                             sampled ("old"). Each sample gives the posting ID and the offset and length
                             of a ~300-character window around the match, not the text itself.
  precision_labels.json      judge verdicts per skill: which sampled postings were false positives.
  recall_labels.json         80 data-role postings with every skill they really ask for.
  description_hashes.json    SHA-1 of each labeled posting's lowercased description, to detect drift.

Description text is not redistributed. The script rebuilds it locally from the raw snapshot
(data/raw/descriptions/*.parquet, read with DuckDB) and caches it in audit/local/ (gitignored). It
keeps the longest description per posting, as stg_descriptions does. Precision windows are cut from
the lowercased description with newlines turned into spaces. Pass --rebuild to refresh the cache.

"New" patterns are read from dbt/seeds/skills.csv.

Labels were made by LLM reviewers (9 independent agents), not by a human. Treat every number here as
an estimate.

Scope: the labeled postings were drawn when the mart counted 17,625 data-role postings. The current
int_postings.sql also drops AI-training, rater and annotation gigs, so some labeled postings are no
longer data roles. The headline numbers and the per-skill table use only the postings that are still
data roles (is_data_role in data/warehouse.duckdb, opened read-only). The same numbers on every labeled
posting are printed too, for comparison. Without the warehouse, every labeled posting counts as in scope.

Matching uses Python re with re.ASCII on the lowercased text. That matches DuckDB's RE2 semantics for
\\b and \\w. The audit confirmed identical match counts for all 44 patterns on the data-role postings.

Usage:
  python scripts/skill_audit.py               per-skill table and overall numbers
  python scripts/skill_audit.py --markdown    the same table as Markdown
  python scripts/skill_audit.py --json        also write audit/skill_audit_results.json
  python scripts/skill_audit.py --corpus      also count old vs new matches in data/warehouse.duckdb
  python scripts/skill_audit.py --rebuild     rebuild audit/local/ from the raw snapshot first
"""
import argparse
import csv
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AUDIT = ROOT / "audit"
LOCAL = AUDIT / "local"  # gitignored: description text rebuilt from the raw snapshot
LOCAL_TEXTS = LOCAL / "descriptions.json"
RAW_DESCRIPTIONS = ROOT / "data" / "raw" / "descriptions"
SEED = ROOT / "dbt" / "seeds" / "skills.csv"
WAREHOUSE = ROOT / "data" / "warehouse.duckdb"

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


def load(name):
    return json.loads((AUDIT / name).read_text(encoding="utf-8"))


def text_hash(text):
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


def rebuild_texts(posting_ids):
    """Read the labeled postings' descriptions from the raw snapshot and cache them, lowercased."""
    import duckdb

    if not any(RAW_DESCRIPTIONS.glob("*.parquet")):
        sys.exit(f"No raw descriptions in {RAW_DESCRIPTIONS.relative_to(ROOT)}. Run the extract first: "
                 "the audit needs the description text, which is not in the repo.")
    con = duckdb.connect()
    rows = con.execute(
        "select id, description from read_parquet(?, union_by_name = true) "
        "where id in (select unnest(?)) "
        "qualify row_number() over (partition by id order by length(description) desc) = 1",
        [str(RAW_DESCRIPTIONS / "*.parquet"), sorted(posting_ids)],
    ).fetchall()
    con.close()
    texts = {pid: desc.lower() for pid, desc in rows}
    LOCAL.mkdir(parents=True, exist_ok=True)
    LOCAL_TEXTS.write_text(json.dumps(texts, ensure_ascii=False), encoding="utf-8")
    print(f"rebuilt {LOCAL_TEXTS.relative_to(ROOT)} from the raw snapshot ({len(texts)} postings)")
    return texts


def load_texts(posting_ids, rebuild):
    """Lowercased description per labeled posting, from audit/local/ or rebuilt from the raw snapshot."""
    texts = None
    if LOCAL_TEXTS.exists() and not rebuild:
        texts = json.loads(LOCAL_TEXTS.read_text(encoding="utf-8"))
        if not posting_ids <= set(texts):
            texts = None
    if texts is None:
        texts = rebuild_texts(posting_ids)
    missing = posting_ids - set(texts)
    if missing:
        sys.exit(f"{len(missing)} labeled postings are not in the raw snapshot, e.g. {sorted(missing)[0]}")
    hashes = load("description_hashes.json")
    drifted = [p for p in posting_ids if text_hash(texts[p]) != hashes[p]]
    if drifted:
        print(f"WARNING: {len(drifted)} labeled descriptions differ from the audited text "
              f"(e.g. {drifted[0]}). Numbers may not match docs/SKILL_AUDIT.md.")
    return texts


def matches(pattern, text):
    return re.search(pattern, text, re.ASCII) is not None


def pct(num, den):
    return None if den == 0 else num / den


def fmt(x):
    return "n/a" if x is None else f"{x:.0%}"


def data_role_ids(posting_ids):
    """The IDs in posting_ids that are data roles in the current warehouse, or None without one."""
    if not WAREHOUSE.exists():
        return None
    import duckdb

    con = duckdb.connect(str(WAREHOUSE), read_only=True)
    rows = con.execute(
        "select posting_id from intermediate.int_postings "
        "where is_data_role and posting_id in (select unnest(?))",
        [sorted(posting_ids)],
    ).fetchall()
    con.close()
    return {r[0] for r in rows}


def evaluate(old, new, samples, plabels, rlabels, texts, keep):
    """Per-skill rows and overall numbers on the samples and recall postings whose ID passes keep()."""
    recall_set = [d for d in rlabels if keep(d["posting_id"])]
    rows = []
    tot = dict.fromkeys(
        ["judged", "old_tp", "new_matched", "new_tp", "labeled", "old_found", "new_found",
         "old_extra", "new_extra"], 0)
    for skill in new:
        fps = set(plabels[skill]["false_positive_posting_ids"])
        judged = [s for s in samples[skill]["samples"] if keep(s["posting_id"])]
        old_tp = sum(s["posting_id"] not in fps for s in judged)
        kept = [s for s in judged if matches(new[skill], s["context"])]
        new_tp = sum(s["posting_id"] not in fps for s in kept)

        labeled = [d["posting_id"] for d in recall_set if skill in d["true_skills"]]
        unlabeled = [d["posting_id"] for d in recall_set if skill not in d["true_skills"]]
        old_found = sum(matches(old[skill], texts[p]) for p in labeled)
        new_found = sum(matches(new[skill], texts[p]) for p in labeled)
        old_extra = sum(matches(old[skill], texts[p]) for p in unlabeled)
        new_extra = sum(matches(new[skill], texts[p]) for p in unlabeled)

        row = dict(
            skill=skill,
            changed=old[skill] != new[skill],
            judged=len(judged),
            old_tp=old_tp,
            new_matched=len(kept),
            new_tp=new_tp,
            tp_lost=old_tp - new_tp,
            fp_dropped=(len(judged) - old_tp) - (len(kept) - new_tp),
            old_precision=pct(old_tp, len(judged)),
            new_precision=pct(new_tp, len(kept)),
            labeled=len(labeled),
            old_found=old_found,
            new_found=new_found,
            old_recall=pct(old_found, len(labeled)),
            new_recall=pct(new_found, len(labeled)),
            old_extra=old_extra,
            new_extra=new_extra,
        )
        rows.append(row)
        for k in tot:
            tot[k] += row[k]

    overall = dict(
        recall_postings=len(recall_set),
        judged_postings=len({s["posting_id"] for v in samples.values() for s in v["samples"]
                             if keep(s["posting_id"])}),
        judged=tot["judged"],
        old_tp=tot["old_tp"],
        old_precision=pct(tot["old_tp"], tot["judged"]),
        new_tp=tot["new_tp"],
        new_matched=tot["new_matched"],
        new_precision=pct(tot["new_tp"], tot["new_matched"]),
        labeled_pairs=tot["labeled"],
        old_found=tot["old_found"],
        new_found=tot["new_found"],
        old_recall=pct(tot["old_found"], tot["labeled"]),
        new_recall=pct(tot["new_found"], tot["labeled"]),
        old_posting_precision=pct(tot["old_found"], tot["old_found"] + tot["old_extra"]),
        new_posting_precision=pct(tot["new_found"], tot["new_found"] + tot["new_extra"]),
        old_extra=tot["old_extra"],
        new_extra=tot["new_extra"],
    )
    return rows, overall


def print_summary(label, o):
    print(f"{label}:")
    print(f"  Precision on judged samples: old {o['old_precision']:.1%} ({o['old_tp']}/{o['judged']}), "
          f"new {o['new_precision']:.1%} ({o['new_tp']}/{o['new_matched']} samples still matched)")
    print(f"  Recall on {o['recall_postings']} labeled postings: old {o['old_recall']:.1%} "
          f"({o['old_found']}/{o['labeled_pairs']}), new {o['new_recall']:.1%} "
          f"({o['new_found']}/{o['labeled_pairs']})")
    print(f"  Posting-level precision on the same {o['recall_postings']}: "
          f"old {o['old_posting_precision']:.1%}, new {o['new_posting_precision']:.1%} "
          f"(matches not in the labels: {o['old_extra']} old, {o['new_extra']} new)")


def corpus_counts(patterns_old, patterns_new):
    import duckdb  # only needed for --corpus

    con = duckdb.connect(str(WAREHOUSE), read_only=True)
    con.execute(
        """create temp table t as
           select d.description_lower from intermediate.int_postings p
           join staging.stg_descriptions d using (posting_id)
           where p.is_data_role"""
    )
    total = con.execute("select count(*) from t").fetchone()[0]
    q = "select count(*) from t where regexp_matches(description_lower, ?)"
    out = {}
    for skill in patterns_new:
        out[skill] = (
            con.execute(q, [patterns_old[skill]]).fetchone()[0],
            con.execute(q, [patterns_new[skill]]).fetchone()[0],
        )
    con.close()
    return total, out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--markdown", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--corpus", action="store_true")
    ap.add_argument("--rebuild", action="store_true")
    args = ap.parse_args()

    samples = load("precision_samples.json")
    plabels = {d["skill"]: d for d in load("precision_labels.json")}
    rlabels = load("recall_labels.json")
    texts = load_texts({d["posting_id"] for d in rlabels}
                       | {s["posting_id"] for v in samples.values() for s in v["samples"]}, args.rebuild)
    # Precision windows: cut from the lowercased description with newlines as spaces (same length).
    for v in samples.values():
        for s in v["samples"]:
            body = texts[s["posting_id"]].replace("\n", " ")
            s["context"] = body[s["start"]:s["start"] + s["length"]]
    with SEED.open(encoding="utf-8") as f:
        seed = list(csv.DictReader(f))

    old = {s: v["pattern"] for s, v in samples.items()}
    new = {r["skill"]: r["pattern"] for r in seed}
    assert set(old) == set(new), "skill names changed between the audit and the seed"

    labeled_ids = {d["posting_id"] for d in rlabels} | {
        s["posting_id"] for v in samples.values() for s in v["samples"]}
    in_scope = data_role_ids(labeled_ids)
    rows_all, overall_all = evaluate(old, new, samples, plabels, rlabels, texts, lambda p: True)
    if in_scope is None:
        print("data/warehouse.duckdb not found: every labeled posting counts as in scope.")
        rows, overall = rows_all, dict(overall_all)
    else:
        rows, overall = evaluate(old, new, samples, plabels, rlabels, texts, lambda p: p in in_scope)

    counts = None
    if args.corpus:
        total, counts = corpus_counts(old, new)
        overall["corpus_postings"] = total
        overall["corpus_pairs_old"] = sum(c[0] for c in counts.values())
        overall["corpus_pairs_new"] = sum(c[1] for c in counts.values())
        for r in rows:
            r["corpus_old"], r["corpus_new"] = counts[r["skill"]]

    if args.markdown:
        head = "| Skill | Changed | Precision old | Precision new | Judged TPs lost | Recall old | Recall new |"
        sep = "|---|---|---|---|---|---|---|"
        if counts:
            head += " Postings old | Postings new |"
            sep += "---|---|"
        print(head)
        print(sep)
        for r in rows:
            line = (f"| {r['skill']} | {'yes' if r['changed'] else ''} "
                    f"| {fmt(r['old_precision'])} ({r['old_tp']}/{r['judged']}) "
                    f"| {fmt(r['new_precision'])} ({r['new_tp']}/{r['new_matched']}) "
                    f"| {r['tp_lost']} "
                    f"| {fmt(r['old_recall'])} ({r['old_found']}/{r['labeled']}) "
                    f"| {fmt(r['new_recall'])} ({r['new_found']}/{r['labeled']}) |")
            if counts:
                line += f" {r['corpus_old']:,} | {r['corpus_new']:,} |"
            print(line)
    else:
        print(f"{'skill':22s} {'prec old':>9s} {'prec new':>9s} {'TP lost':>7s} {'rec old':>8s} {'rec new':>8s}"
              + ("  postings old -> new" if counts else ""))
        for r in rows:
            line = (f"{('*' if r['changed'] else ' ') + r['skill']:22s} {fmt(r['old_precision']):>9s} "
                    f"{fmt(r['new_precision']):>9s} {r['tp_lost']:>7d} {fmt(r['old_recall']):>8s} "
                    f"{fmt(r['new_recall']):>8s}")
            if counts:
                line += f"  {r['corpus_old']:>6,} -> {r['corpus_new']:,}"
            print(line)
        print("* = pattern changed")

    print()
    print_summary(
        f"Labeled postings that are still data roles ({overall['recall_postings']} of "
        f"{overall_all['recall_postings']} recall postings, {overall['judged_postings']} of "
        f"{overall_all['judged_postings']} precision-sample postings)", overall)
    print_summary("Every labeled posting, including ones the mart no longer counts", overall_all)
    if counts:
        print(f"Corpus: {overall['corpus_postings']:,} data-role postings. Posting and skill pairs: "
              f"{overall['corpus_pairs_old']:,} old, {overall['corpus_pairs_new']:,} new.")
    print("Labels come from LLM reviewers, not a human. The new recall is in-sample: patterns were widened")
    print("using the misses in these same 80 postings, so it overstates recall on unseen postings.")

    if args.json:
        out = AUDIT / "skill_audit_results.json"
        out.write_text(json.dumps(
            {"overall": overall, "overall_all_labeled": overall_all, "skills": rows}, indent=1),
            encoding="utf-8")
        print(f"wrote {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
