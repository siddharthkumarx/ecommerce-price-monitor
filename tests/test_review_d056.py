"""Regression tests for the review of D-056: dashboard store states, the late pass
and blocks, a streak that must be in a row, run-wide throttling, retire/withdraw of
resting stores, and the alert for many resting stores."""

from __future__ import annotations

import json
import re
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx

from pricemon.alert import needs_alert
from pricemon.pace import PaceState, load_pace, update_pace
from pricemon.polite import EdgeGuard
from pricemon.retire import hide_store, leftovers, restore_store, withdraw_store
from pricemon.run import RunConfig, process
from pricemon.site import build
from tests.test_fetch import shop
from tests.test_late_retry import STORES, read
from tests.test_resting import blocked, limited, ok

DAY0 = datetime(2026, 12, 1, 6, 17, tzinfo=UTC)


def day(n: int) -> datetime:
    return DAY0 + timedelta(days=n)


def _stores(tmp_path: Path) -> Path:
    path = tmp_path / "stores.yml"
    path.write_text(
        "stores:\n"
        "  - {id: gir, name: GIR, category: home, host: gir.example, terms: no_ban}\n"
        "  - {id: takeya, name: Takeya, category: home, host: takeya.example, terms: no_ban}\n"
    )
    return path


def test_the_dashboard_tags_a_store_not_updated_in_the_last_run(tmp_path: Path) -> None:
    stores = _stores(tmp_path)
    cfg = RunConfig(stores=stores, data=tmp_path / "data")
    process(cfg, [ok("gir", day(0)), ok("takeya", day(0))], day(0), time.monotonic())
    process(cfg, [ok("gir", day(1)), limited("takeya", day(1))], day(1), time.monotonic())
    page = build(cfg.data, stores, tmp_path / "site", now=day(1) + timedelta(hours=1)).read_text()
    # Its shown prices are those of its last published read (D-061).
    assert 'aria-hidden="true"></span>not updated · prices of 1 Dec</span>' in page
    assert "failed" not in re.sub(r"<style>.*?</style>", "", page)  # a buyer's word (D-095)
    assert page.count('aria-hidden="true"></span>updated</span>') == 1
    status = json.loads((cfg.data / "status.json").read_text())
    assert [s["store_id"] for s in status["last_run"]["stores_not_updated"]] == ["takeya"]


def test_after_a_crash_the_dashboard_shows_the_last_published_states(tmp_path: Path) -> None:
    stores = _stores(tmp_path)
    cfg = RunConfig(stores=stores, data=tmp_path / "data")
    process(cfg, [ok("gir", day(0)), limited("takeya", day(0))], day(0), time.monotonic())
    with (cfg.data / "runs.jsonl").open("a") as fh:
        fh.write(
            json.dumps({"run_id": "x", "started_at": "2026-12-02T06:17:00Z", "status": "crashed"})
            + "\n"
        )
    page = build(cfg.data, stores, tmp_path / "site", now=day(1) + timedelta(hours=1)).read_text()
    # takeya was never read: it is not "updated", and it is new (D-102)
    assert 'aria-hidden="true"></span>new on the list · waits for its first read</span>' in page


def _blocked_late(times: int = 4) -> object:
    """Five stores fail with 503 four times, then answer 403 in the late pass."""
    base = shop()
    seen: dict[str, int] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        host = request.url.host
        if host != "gir.example" and request.url.path == "/products.json":
            seen[host] = seen.get(host, 0) + 1
            return httpx.Response(503 if seen[host] <= times else 403)
        return base(request)

    return handler


def test_the_late_pass_stops_at_a_block_and_never_halts_the_run(monkeypatch: object) -> None:
    import tests.test_late_retry as lr
    from pricemon.stores import Store

    many = [Store(f"s{i}", f"S{i}", "home", f"s{i}.example", "no_ban") for i in range(5)]
    old = list(lr.STORES)
    lr.STORES[:] = [*many, STORES[1]]
    try:
        out, _, edge, _ = read(_blocked_late())  # type: ignore[arg-type]
    finally:
        lr.STORES[:] = old
    assert edge.halted_reason is None
    tried = [f for f in out.values() if f.late_retry and not f.late_retry.startswith("skipped")]
    assert len(tried) == 1
    assert tried[0].reason == "blocked: http 403"  # the latest answer is kept
    skipped = [f for f in out.values() if (f.late_retry or "").startswith("skipped")]
    assert {f.late_retry for f in skipped} == {"skipped: a store blocked the late pass"}


def test_rate_limited_runs_must_be_in_a_row() -> None:
    state = PaceState()
    plan = [limited, blocked, limited, blocked, limited]
    for n, make in enumerate(plan):
        assert update_pace(state, [make("takeya", day(n))], day(n)) == []
    assert state.resting_ids(day(5)) == set()


def test_rate_limits_in_a_run_the_edge_halted_never_count_towards_rest() -> None:
    state = PaceState()
    for n in range(4):
        started = update_pace(state, [limited("takeya", day(n))], day(n), run_wide_throttle=True)
        assert started == []
    assert state.resting_ids(day(4)) == set()
    assert state.delay_for("takeya") > 4.0  # it still reads the store more slowly


def test_process_knows_a_run_wide_throttle(tmp_path: Path) -> None:
    cfg = RunConfig(stores=tmp_path / "stores.yml", data=tmp_path / "data")
    edge = EdgeGuard()
    edge.halted_reason = "shard 2: run halted: edge throttling persisted (8 429s in a row)"
    for n in range(3):
        _, rec = process(cfg, [limited("takeya", day(n))], day(n), time.monotonic(), edge)
    assert rec["status"] == "partial"
    assert rec["stores_resting"] == []
    assert load_pace(cfg.data).stores["takeya"].rate_limited_runs == 0


def test_an_alert_when_many_stores_are_not_read_resting_included() -> None:
    resting = [{"store_id": f"s{i}", "until": "x", "new": False} for i in range(3)]
    run = {"status": "ok", "stores_total": 10}
    assert needs_alert(0, {**run, "stores_ok": 7, "stores_resting": resting})
    # 9 of 10 published: not under 90 % (D-061).
    assert not needs_alert(0, {**run, "stores_ok": 9, "stores_resting": resting[:1]})
    started = [{**r, "new": True} for r in resting[:2]]
    run = {"status": "ok", "stores_total": 100, "stores_ok": 98}
    assert needs_alert(0, {**run, "stores_resting": started})


def _resting_data(tmp_path: Path) -> tuple[Path, Path]:
    stores = tmp_path / "stores.yml"
    stores.write_text(
        "stores:\n"
        "  - {id: alphacorp, name: Alphacorp, category: home, host: alphacorp.example, "
        "terms: no_ban}\n"
    )
    cfg = RunConfig(stores=stores, data=tmp_path / "data")
    for n in range(3):
        process(cfg, [limited("alphacorp", day(n))], day(n), time.monotonic())
    rec = json.loads((cfg.data / "runs.jsonl").read_text().splitlines()[-1])
    assert rec["stores_resting"][0]["store_id"] == "alphacorp"
    with (cfg.data / "runs.jsonl").open("a") as fh:
        note = {
            "run_id": "n",
            "started_at": "2026-12-04T06:17:00Z",
            "status": "ok",
            # A real run record always has it; without it the status render fails on
            # the day the record is dated (2026-12-04).
            "rows_observed": 11,
            "notes": ["alphacorp: catalog shrank from 61 to 11"],
        }
        fh.write(json.dumps(note) + "\n")
    return cfg.data, stores


def test_hide_name_leaves_no_name_in_resting_entries_notes_or_pace(tmp_path: Path) -> None:
    data, _ = _resting_data(tmp_path)
    hide_store(data, "alphacorp", "store-309", {"alphacorp"})
    assert leftovers(data, {"alphacorp"}) == []
    assert "store-309" in (data / "runs.jsonl").read_text()


def test_withdraw_and_restore_cover_resting_entries_notes_and_pace(tmp_path: Path) -> None:
    data, _ = _resting_data(tmp_path)
    withdraw_store(data, "alphacorp")
    text = (data / "runs.jsonl").read_text()
    assert "alphacorp" not in text
    assert "alphacorp" not in (data / "pace.json").read_text()

    (tmp_path / "b").mkdir()
    data2, _ = _resting_data(tmp_path / "b")
    hide_store(data2, "alphacorp", "store-309", {"alphacorp"})
    restore_store(data2, "store-309", "alphacorp")
    text = (data2 / "runs.jsonl").read_text()
    assert "store-309" not in text
    assert '"store_id":"alphacorp"' in text
    assert "alphacorp: catalog shrank" in text
