"""Grade review of 9 Dec 2026 (docs/reviews/2026-12-09-grade.md), G-24: the two size
budgets, 30 MB for ``data/runs.jsonl`` and 25 KB for ``data/public/feed.json``, hold
today and at 154 stores (the list from 11 Dec 2026, D-080: the 40 new stores of D-068,
three stores retired). The time budget (D-020: no new store request after 38 minutes)
holds at that list too: its heaviest shard is lighter than the heaviest shard read now.
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import yaml

from pricemon.alert import needs_alert, render
from pricemon.feed import MAX_BYTES, RESTING_SHOWN, _resting, build_feed, fit
from pricemon.lineup import lineup_path, load_lineup
from pricemon.outputs import build_status, split_record
from pricemon.run import shard_stores
from pricemon.schedule import shard_plan
from pricemon.stores import load_stores
from tests import frozen_list
from tests.test_run_log import _day

ROOT = Path(__file__).resolve().parents[1]
RUN_LOG_BUDGET = 30 * 1024 * 1024
FEED_BUDGET = MAX_BYTES
STORES = 160  # the most the list may hold (lineup.MAX_LISTED, D-086); 154 under D-080
BUSY = 99_999  # changes of each kind on each of 60 days
CATEGORIES = ("audio", "apparel", "beauty", "home_kitchen", "outdoor", "coffee_tea", "fitness")


def test_the_committed_files_are_inside_their_budgets() -> None:
    assert FEED_BUDGET == 25_000
    assert (ROOT / "data" / "runs.jsonl").stat().st_size < RUN_LOG_BUDGET
    # The feed is never written over its limit: above it the oldest daily rows leave
    # and the run raises the alert (D-079).
    assert (ROOT / "data" / "public" / "feed.json").stat().st_size <= MAX_BYTES


def test_ten_years_at_the_final_list_keep_the_run_log_under_30_mb() -> None:
    """One slim line per run (D-066). A year with a half run every tenth day, as the
    simulation of the lifetime review, at the 154 stores of 11 Dec 2026."""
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
    """A run of the final 154 stores with ``count`` changes of every kind, ``resting`` stores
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
    at the final 154 stores, with 40 stores retired."""
    stores = _stores_yml(tmp_path / "stores.yml", retired=40)
    start = datetime(2027, 1, 1, 6, 17, 9, tzinfo=UTC)
    runs = [_busy_run(start + timedelta(days=d), resting, count) for d in range(70)]
    now = start + timedelta(days=69, hours=1)
    feed = build_feed(runs, build_status(runs, now), now, stores, ROOT / "config" / "public.yml")
    assert feed is not None
    assert len(feed["daily"]) == 60
    assert len(feed["monitor"]["stores_retired"]) == 20  # capped, of 40 retired
    assert len(feed["last_run"]["resting"]) == min(resting, RESTING_SHOWN)
    assert feed["last_run"]["stores_resting"] == resting
    text, dropped = fit(feed)
    return len(text.encode("utf-8")), dropped, runs[-1]


def test_the_feed_stays_under_25_kb_at_the_final_list(tmp_path: Path) -> None:
    """60 days each busier than any day so far (99,999 changes of every kind; the
    committed maximum of any kind is checked below), the 20 newest of 40 retired
    stores, the final 154 stores and 5 resting at once (the committed log has never had more
    than 1)."""
    committed = json.loads((ROOT / "data" / "public" / "feed.json").read_text())["daily"]
    kinds = ("price_down", "price_up", "discount_start", "discount_end", "new", "removed")
    assert max(day.get(k, 0) for day in committed for k in kinds) < BUSY
    size, dropped, _ = _feed(tmp_path, resting=5, count=BUSY)
    assert dropped == 0
    assert size < FEED_BUDGET
    assert size > 20_000  # the margin is small: see the next test


def test_the_resting_list_is_capped_at_the_20_longest_resting() -> None:
    """Owner, 9 Dec 2026 (decision 4, D-079): ``last_run.resting`` lists the 20 stores
    that have rested longest; ``last_run.stores_resting`` counts them all."""
    run = {
        "stores_resting": [
            {"store_id": f"s{n:02d}", "since": f"2027-01-{30 - n:02d}T06:17:09Z"} for n in range(25)
        ]
    }
    shown = _resting(run, {})
    assert RESTING_SHOWN == 20
    assert len(shown) == 20
    # Earliest "since" first: s24 rests since 6 Jan, s05 since 25 Jan; s00 to s04 left out.
    assert shown[0]["since"] == "2027-01-06T06:17:09Z"
    assert shown[-1]["since"] == "2027-01-25T06:17:09Z"
    assert all("store_id" not in r for r in shown)  # never named


def test_resting_stores_cannot_push_the_feed_past_its_limit(tmp_path: Path) -> None:
    """The one list of the feed that grew with trouble was ``last_run.resting`` (about
    230 bytes a store). Capped at 20, 40 stores resting cost what 20 cost; the feed's
    one limit is 25,000 bytes (D-079): over it the oldest daily rows leave, the feed
    says how many, and the run raises the alert."""
    none, _, _ = _feed(tmp_path, resting=0, count=BUSY)
    twenty, dropped20, last = _feed(tmp_path, resting=20, count=BUSY)
    forty, dropped40, _ = _feed(tmp_path, resting=40, count=BUSY)
    assert twenty <= MAX_BYTES
    assert forty <= MAX_BYTES
    assert dropped40 == dropped20  # the cap: 40 resting take no more room than 20
    assert none < MAX_BYTES
    # A feed that had to leave out daily rows raises the alert and says so.
    record = {**last, "feed": {"written": True, "bytes": twenty, "daily_rows_dropped": 3}}
    assert needs_alert(2, record)
    assert "3 oldest daily rows were left out to stay within 25,000 bytes" in render(
        2, record, None
    )
    # A feed that fits whole raises no alert, whatever its size.
    quiet = {
        **last,
        "stores_ok": STORES,
        "stores_resting": [],
        "feed": {"written": True, "bytes": MAX_BYTES, "daily_rows_dropped": 0},
    }
    assert not needs_alert(0, quiet)
    # Far past the limit the feed still fits it: rows leave, and the feed says how many.
    size, dropped, _ = _feed(tmp_path, resting=40, count=123_456)
    assert size <= MAX_BYTES
    assert dropped > 0


def _catalog_pages(config: Path) -> dict[str, int]:
    """Requests a store needs on a plain day, from its recon product count: robots.txt,
    the catalog pages (250 products a page, the last one short or empty), one ``.js``
    check and one product page (the US-dollar proof, due on a store's first day and
    once a week, D-060: counted every day, the heavier case)."""
    raw = yaml.safe_load(config.read_text(encoding="utf-8"))
    # The stores that joined through data/lineup.json carry their counts there (D-086).
    lineup = load_lineup(lineup_path(config))
    every = list(raw["stores"]) + list(lineup.get("joined") or [])
    return {str(s["id"]): 1 + int(s["recon_products"]) // 250 + 1 + 2 for s in every}


def _heaviest_shard(config: Path, on: date, days: int) -> tuple[int, int]:
    """(stores, requests): the most stores and the most requests of one shard over
    ``days`` daily orders from ``on``."""
    need = _catalog_pages(config)
    most, load = 0, 0
    for n in range(days):
        day = on + timedelta(days=n)
        listed = load_stores(config, day)
        shards = len(shard_plan(len(load_stores(config, date.max))))
        for k in range(1, shards + 1):
            part = shard_stores(listed, day, k, shards)
            most = max(most, len(part))
            load = max(load, sum(need[s.id] for s in part))
    return most, load


def test_the_final_list_is_the_one_the_budgets_are_pinned_at(tmp_path: Path) -> None:
    """D-080: 154 stores from 11 Dec 2026 (40 new, three retired). D-084: three more
    retired on 12 Dec 2026, 151 listed. D-086: four uncertain stores retired and eleven
    joined on 13 Dec 2026, 158 listed; the budgets above use 160, the most the list may
    hold."""
    from pricemon.lineup import MAX_LISTED

    assert len(load_stores(frozen_list.config(tmp_path), date(2026, 12, 13))) == 158
    assert STORES == MAX_LISTED >= 158


def test_the_heaviest_shard_at_the_final_list_is_lighter_than_today(tmp_path: Path) -> None:
    """Time budget (D-020, D-033, D-093): one shard per 40 stores, read one after another; no
    new store request after 38 minutes. The 2-shard runs of 7 to 9 Dec 2026 (58 or 59
    stores a shard, about 200 requests) took 12 to 22 minutes. The final list reads in 4
    shards; over the next 30 daily orders, its heaviest shard (from 10 Dec, group 1 in,
    and from 11 Dec, the whole list) has fewer stores and needs fewer requests than the
    heaviest of today's 2-shard list on the same model."""
    config = frozen_list.config(tmp_path)
    stores_now, load_now = 0, 0
    need = _catalog_pages(config)
    base = load_stores(config, date(2026, 12, 9))
    for n in range(30):
        day = date(2026, 12, 9) + timedelta(days=n)
        for k in (1, 2):
            part = shard_stores(base, day, k, 2)
            stores_now = max(stores_now, len(part))
            load_now = max(load_now, sum(need[s.id] for s in part))
    assert len(shard_plan(len(load_stores(config, date.max)))) == 4
    for on in (date(2026, 12, 10), date(2026, 12, 11), date(2026, 12, 13)):
        stores, load = _heaviest_shard(config, on, 30)
        assert stores < stores_now
        assert load < load_now
    # D-086: at most 160 stores, in 4 shards of at most 40 (D-093: on 26 Dec 2026, a day of
    # many 429s, 53 stores a shard took up to 37.5 of the 38 minutes).
    assert shard_plan(STORES) == [1, 2, 3, 4]
    assert -(-STORES // 4) <= 40 < stores_now


def test_the_living_list_fits_the_time_budget_of_a_shard() -> None:
    """The list of today, whoever joined since: 4 shards of at most 40 stores, and no
    shard above 300 requests in the next 30 daily orders. The slowest 2-shard run of 7 to
    9 Dec 2026 read about 200 requests in 22 minutes, so 300 end inside the 38 minutes."""
    config = ROOT / "config" / "stores.yml"
    joined = [str(j["joined_on"]) for j in load_lineup(lineup_path(config))["joined"]]
    stores, load = _heaviest_shard(config, date.fromisoformat(max(joined)), 30)
    assert stores <= 40
    assert load <= 300
