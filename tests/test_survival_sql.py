"""The Kaplan-Meier SQL in mart_posting_survival matches a plain numpy product-limit computation.

The model and summary files are rendered with the project's own macros (dbt/macros/cross_db.sql, DuckDB branch)
and run in an in-memory DuckDB against small synthetic int_postings tables. No warehouse or dbt run needed.
"""
from datetime import datetime, timedelta, timezone
from pathlib import Path

import duckdb
import jinja2
import numpy as np
import pytest

DBT = Path(__file__).resolve().parents[1] / "dbt"
START = datetime(2026, 11, 18, 12, tzinfo=timezone.utc)


def render(model: str, refs: dict[str, str]) -> str:
    """Render a model with the DuckDB branch of the cross-db macros and ref() pointing at test tables."""
    env = jinja2.Environment()
    target = {"type": "duckdb"}
    macros = env.from_string((DBT / "macros" / "cross_db.sql").read_text()).make_module({"target": target})
    context = {"target": target, "ref": lambda name: refs[name],
               **{name: getattr(macros, name) for name in ("days_between", "week_start", "utc_date")}}
    return env.from_string((DBT / "models" / "marts" / f"{model}.sql").read_text()).render(context)


def run_km(rows: list[tuple[str, int, bool]], session_tz: str = "UTC", spans=None):
    """rows: (role_family, days from first seen to last seen, closed). Returns (survival rows, summary rows).

    spans, if given, replaces the generated (first_seen_at, last_seen_at) pair for each row."""
    con = duckdb.connect()
    con.execute(f"set TimeZone = '{session_tz}'")
    con.execute("""create table int_postings (role_family varchar, is_data_role boolean, is_closed boolean,
                   first_seen_at timestamptz, last_seen_at timestamptz)""")
    spans = spans or [(START, START + timedelta(days=t)) for _, t, _ in rows]
    con.executemany("insert into int_postings values (?, true, ?, ?, ?)",
                    [(fam, closed, first, last) for (fam, _, closed), (first, last) in zip(rows, spans)])
    # A non-data posting must be ignored.
    con.execute("insert into int_postings values ('Non-data', false, true, ?, ?)", [START, START])
    con.execute("create table survival as " + render("mart_posting_survival", {"int_postings": "int_postings"}))
    surv = con.execute("select role_family, t_days, at_risk, events, censored, survival from survival "
                       "order by role_family, t_days").fetchall()
    summary = con.execute(render("mart_posting_survival_summary", {"mart_posting_survival": "survival"})).fetchall()
    return surv, {r[0]: r for r in summary}


def numpy_km(durations, closed):
    """Textbook product-limit estimate: for each distinct time, (t, at risk, events, censored, S(t))."""
    durations, closed = np.asarray(durations), np.asarray(closed, dtype=bool)
    out, s = [], 1.0
    for t in np.unique(durations):
        n = int((durations >= t).sum())
        d = int(((durations == t) & closed).sum())
        c = int(((durations == t) & ~closed).sum())
        s *= 1 - d / n
        out.append((int(t), n, d, c, s))
    return out


def numpy_median(km):
    return next((t for t, _, _, _, s in km if s <= 0.5), None)


def test_matches_a_hand_worked_example():
    # 6 postings: closed at days 1, 3, 3, 6; open (censored) at days 2 and 6.
    # S(1) = 5/6, S(2) = 5/6, S(3) = 5/6 * (1 - 2/4) = 5/12, S(6) = 5/12 * (1 - 1/2) = 5/24. Median: day 3.
    rows = [("A", 1, True), ("A", 2, False), ("A", 3, True), ("A", 3, True), ("A", 6, True), ("A", 6, False)]
    surv, summary = run_km(rows)
    a = [r for r in surv if r[0] == "A"]
    assert [(r[1], r[2], r[3], r[4]) for r in a] == [(1, 6, 1, 0), (2, 5, 0, 1), (3, 4, 2, 0), (6, 2, 1, 1)]
    assert [r[5] for r in a] == pytest.approx([5 / 6, 5 / 6, 5 / 12, 5 / 24], abs=1e-6)
    assert summary["A"][5] == 3            # median_survival_days
    assert summary["A"][6] is None         # survival_at_7_days: follow-up is only 6 days
    assert summary["A"][1:5] == (6, 4, 2, 6)  # postings, closed, censored, max follow-up
    # The all-roles rows equal role family A here, since A is the only family.
    assert [r[1:] for r in surv if r[0] == "All data roles"] == [r[1:] for r in a]


def test_everyone_at_risk_closing_gives_zero_not_a_log_error():
    rows = [("A", 0, False), ("A", 2, True), ("A", 2, True), ("A", 4, True)]
    surv, _ = run_km(rows)
    a = {r[1]: r[5] for r in surv if r[0] == "A"}
    assert a[2] == pytest.approx(1 / 3, abs=1e-6)   # 3 at risk, 2 close
    assert a[4] == 0                                 # 1 at risk, 1 closes: d = n


def test_median_is_null_when_survival_stays_above_half():
    rows = [("A", 1, True), ("A", 5, True)] + [("A", 9, False)] * 8
    _, summary = run_km(rows)
    assert summary["A"][5] is None
    assert summary["A"][6] == pytest.approx(0.9 * (1 - 1 / 9), abs=1e-6)  # S(7) = S(5), follow-up runs to day 9


@pytest.mark.parametrize("seed", [0, 1, 2])
def test_matches_numpy_on_random_data(seed):
    rng = np.random.default_rng(seed)
    rows = []
    for fam in ["Analytics", "ML / AI", "Data science"]:
        n = int(rng.integers(30, 200))
        t = rng.integers(0, 15, size=n)                # many ties, like whole-day data
        closed = rng.random(n) < rng.uniform(0.2, 0.8)
        rows += [(fam, int(ti), bool(ci)) for ti, ci in zip(t, closed)]
    surv, summary = run_km(rows)

    groups = {fam: [(t, c) for f, t, c in rows if f == fam] for fam in {r[0] for r in rows}}
    groups["All data roles"] = [(t, c) for _, t, c in rows]
    assert {r[0] for r in surv} == set(groups)
    for fam, data in groups.items():
        expected = numpy_km([t for t, _ in data], [c for _, c in data])
        got = [r[1:] for r in surv if r[0] == fam]
        assert [g[:4] for g in got] == [e[:4] for e in expected], fam
        assert [g[4] for g in got] == pytest.approx([e[4] for e in expected], abs=1e-6), fam
        assert summary[fam][5] == numpy_median(expected), fam


def test_days_are_utc_dates_whatever_the_session_time_zone():
    # First seen 01:45 UTC on 2026-11-18 (still 2026-11-17 in Chicago), last seen 22:00 UTC the same day: day 0.
    # Second posting: last seen 23:30 UTC on 2026-11-19 (still 2026-11-19 in Chicago, 2026-11-20 in Tokyo): day 1.
    first = datetime(2026, 11, 18, 1, 45, tzinfo=timezone.utc)
    spans = [(first, datetime(2026, 11, 18, 22, 0, tzinfo=timezone.utc)),
             (first, datetime(2026, 11, 19, 23, 30, tzinfo=timezone.utc))]
    rows = [("A", 0, True), ("A", 1, False)]
    for tz in ["UTC", "America/Chicago", "Asia/Tokyo"]:
        surv, _ = run_km(rows, session_tz=tz, spans=spans)
        assert [(r[1], r[3], r[4]) for r in surv if r[0] == "A"] == [(0, 1, 0), (1, 0, 1)], tz
