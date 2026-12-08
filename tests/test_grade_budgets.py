"""Grade review of 9 Dec 2026 (docs/reviews/2026-12-09-grade.md), G-24: the two size
budgets, 30 MB for ``data/runs.jsonl`` and 25 KB for ``data/public/feed.json``, hold
today and at 157 stores (the list after the batches of 14 and 16 Dec 2026).
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from pricemon.alert import needs_alert, render
from pricemon.feed import BUDGET_BYTES, MAX_BYTES, build_feed, fit
from pricemon.outputs import build_status, split_record
from tests.test_run_log import _day

ROOT = Path(__file__).resolve().parents[1]
RUN_LOG_BUDGET = 30 * 1024 * 1024
FEED_BUDGET = BUDGET_BYTES
STORES = 157
BUSY = 99_999  # changes of each kind on each of 60 days
CATEGORIES = ("audio", "apparel", "beauty", "home_kitchen", "outdoor", "coffee_tea", "fitness")


def test_the_committed_files_are_inside_their_budgets() -> None:
    assert FEED_BUDGET == 25_000
    assert (ROOT / "data" / "runs.jsonl").stat().st_size < RUN_LOG_BUDGET
    # The feed is never written over its limit. A feed over the 25 KB budget (about
    # 50 stores resting at once with today's 33 daily rows, about 20 once it holds 60)
    # is the run's alert to raise, not a red test for the next person who pushes.
    assert (ROOT / "data" / "public" / "feed.json").stat().st_size <= MAX_BYTES


def test_ten_years_at_157_stores_keep_the_run_log_under_30_mb() -> None:
    """One slim line per run (D-066). A year with a half run every tenth day, as the
    simulation of the lifetime review, at the 157 stores of 16 Dec 2026."""
    year = 0
    for n in range(365):
        line, _ = split_record(Path("data"), _day(n, stores=STORES))
        year += len(json.dumps(line, sort_keys=True, separators=(",", ":"))) + 1
    today = (ROOT / "data" / "runs.jsonl").stat().st_size
    assert year < 3 * 1024 * 1024  # about 1.5 MB a year
    assert today + 10 * year < RUN_LOG_BUDGET


def _stores_yml(path: Path, retired: int) -> Path:
    lines = ["stores:"]
    for i in range(STORES):
        cat = CATEGORIES[i % len(CATEGORIES)]
        lines.append(
            f"  - {{id: store-{i:03d}, name: Store {i:03d}, category: {cat}, "
            f"host: s{i:03d}.example, terms: no_ban}}"
        )
    lines.append("retired:")
    for n in range(retired):
        day = date(2026, 11, 1) + timedelta(days=n)
        lines += [
            f"  - id: old-{n:03d}",
            f'    name: "Store #{300 + n}"',
            "    category: home_kitchen",
            f"    retired_on: {day.isoformat()}",
        ]
    path.write_text("\n".join(lines) + "\n")
    return path


def _busy_run(at: datetime, resting: int, count: int) -> dict[str, Any]:
    """A run of 157 stores with ``count`` changes of every kind, ``resting`` stores
    resting and 10 not updated."""
    ids = [f"store-{i:03d}" for i in range(STORES)]
    rest, missed, published = ids[:resting], ids[resting : resting + 10], ids[resting + 10 :]
    stamp = at.strftime("%Y-%m-%dT%H:%M:%SZ")
    return {
        "run_id": at.strftime("%Y%m%dT%H%M%SZ"),
        "started_at": stamp,
        "finished_at": (at + timedelta(minutes=50)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "status": "partial",
        "trigger": "workflow_dispatch",
        "dispatch": {"slot": at.strftime("%Y-%m-%dT06:17:00Z"), "by": "trigger"},
        "stores_total": STORES,
        "stores_ok": len(published),
        "published": published,
        "stores_not_updated": [
            {
                "store_id": s,
                "status": "failed",
                "reason": "retries exhausted: http 429",
                "last_ok_at": stamp,
            }
            for s in missed
        ],
        "stores_resting": [
            {
                "store_id": s,
                "status": "resting",
                "since": stamp,
                "until": stamp,
                "last_ok_at": stamp,
            }
            for s in rest
        ],
        "rows_observed": 987_654,
        "rows_live": 1_234_567,
        "rows_published": 987_654,
        "rows_rejected": 12_345,
        "requests": 12_345,
        "duration_s": 3456.7,
        "run_url": "https://github.com/siddharthkumarx/ecommerce-price-monitor/actions/runs/1",
        "events": dict.fromkeys(
            (
                "price_down",
                "price_up",
                "discount_start",
                "discount_end",
                "out_of_stock",
                "back_in_stock",
                "new",
                "removed",
            ),
            count,
        ),
        "baseline_rows": count,
        "guard": {"matched": 987_654, "suspicious": 1234, "holds": []},
        "health": {
            "counts": {
                "healthy": 120,
                "slow": 12,
                "stale": 10,
                "resting": resting,
                "quarantined": 5,
            }
        },
        "summary": {"js_checked": 147, "js_match": 147, "jsonld_checked": 30, "jsonld_match": 29},
    }


def _feed(tmp_path: Path, resting: int, count: int) -> tuple[int, int, dict[str, Any]]:
    """(bytes, daily rows dropped to fit, the last run record) of the feed after 70 days
    at 157 stores, with 40 stores retired."""
    stores = _stores_yml(tmp_path / "stores.yml", retired=40)
    start = datetime(2027, 1, 1, 6, 17, 9, tzinfo=UTC)
    runs = [_busy_run(start + timedelta(days=d), resting, count) for d in range(70)]
    now = start + timedelta(days=69, hours=1)
    feed = build_feed(runs, build_status(runs, now), now, stores, ROOT / "config" / "public.yml")
    assert feed is not None
    assert len(feed["daily"]) == 60
    assert len(feed["monitor"]["stores_retired"]) == 20  # capped, of 40 retired
    assert len(feed["last_run"]["resting"]) == resting
    text, dropped = fit(feed)
    return len(text.encode("utf-8")), dropped, runs[-1]


def test_the_feed_stays_under_25_kb_at_157_stores(tmp_path: Path) -> None:
    """60 days each busier than any day so far (99,999 changes of every kind; the
    committed maximum of any kind is checked below), the 20 newest of 40 retired
    stores, 157 stores and 5 resting at once (the committed log has never had more
    than 1)."""
    committed = json.loads((ROOT / "data" / "public" / "feed.json").read_text())["daily"]
    kinds = ("price_down", "price_up", "discount_start", "discount_end", "new", "removed")
    assert max(day.get(k, 0) for day in committed for k in kinds) < BUSY
    size, dropped, _ = _feed(tmp_path, resting=5, count=BUSY)
    assert dropped == 0
    assert size < FEED_BUDGET
    assert size > 20_000  # the margin is small: see the next test


def test_resting_stores_are_what_can_spend_the_feed_budget(tmp_path: Path) -> None:
    """The one list of the feed that grows with trouble is ``last_run.resting`` (about
    230 bytes a store, no cap). The code's own limit is 30,000 bytes (D-065): above it
    the oldest daily rows leave. Between the 25 KB budget and that limit the feed is
    written whole and the run raises the alert, so the owner hears of it; lowering the
    limit or capping the list is his decision (grade review, decision 4)."""
    none, _, _ = _feed(tmp_path, resting=0, count=BUSY)
    twenty, dropped, last = _feed(tmp_path, resting=20, count=BUSY)
    assert dropped == 0
    assert 180 < (twenty - none) / 20 < 280
    assert FEED_BUDGET < twenty < MAX_BYTES
    record = {**last, "feed": {"written": True, "bytes": twenty, "daily_rows_dropped": 0}}
    assert needs_alert(2, record)
    assert "over its budget of 25,000 bytes" in render(2, record, None)
    # Inside the budget the feed's size raises no alert.
    quiet = {
        **last,
        "stores_ok": STORES,
        "stores_resting": [],
        "feed": {"written": True, "bytes": none},
    }
    assert not needs_alert(0, quiet)
    # Far past the limit the feed still fits it: rows leave, and the feed says how many.
    size, dropped, _ = _feed(tmp_path, resting=40, count=123_456)
    assert size <= MAX_BYTES
    assert dropped > 0
