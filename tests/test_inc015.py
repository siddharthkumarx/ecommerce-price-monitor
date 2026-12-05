"""INC-015: half-store runs on 3 and 5 Dec 2026. Every 429 was treated as the whole
run's: one store's /products.json 429s slowed every store to 12 s a request and ran
the shard out of time, 8 witness 429s in a row halted the run, and a plain 403 counted
towards the breaker. Now a 429 is one store's answer, the breaker counts challenge
pages only, a cooldown set while a request waits its run-wide turn is honoured, and
every surface says which stores were not updated and since when."""

from __future__ import annotations

import asyncio
import json
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest

from pricemon.alert import needs_alert, render
from pricemon.feed import build_feed, stale
from pricemon.outputs import build_status, last_ok_times
from pricemon.polite import EdgeGuard, StoreStopped, is_challenge
from pricemon.run import RunConfig, process
from tests.fakes import FakeTime, session_for
from tests.test_outputs import catalog, fetched
from tests.test_polite import robots_then

DAY0 = datetime(2026, 12, 1, 6, 17, tzinfo=UTC)


def run(coro: object) -> object:
    return asyncio.run(coro)  # type: ignore[arg-type]


def test_a_429_at_one_store_does_not_pause_the_others() -> None:
    """The 5 Dec case: dagne-dover's catalog answered 429 four times while every other
    host answered 200; the other stores keep the normal pace."""
    calls = {"a": 0}

    def a_handler(request: httpx.Request) -> httpx.Response:
        calls["a"] += 1
        if calls["a"] == 1:
            return httpx.Response(429, headers={"Retry-After": "60"})
        return httpx.Response(200, json={})

    def b_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={})

    a, fake, _ = session_for(robots_then(a_handler), base_url="https://a.example")
    b, _, _ = session_for(robots_then(b_handler), base_url="https://b.example")
    b.clock, b.sleep = fake.clock, fake.sleep
    edge = EdgeGuard(
        interval_s=2.0, jitter_s=0.0, sleep=fake.sleep, clock=fake.clock, store_scoped=True
    )
    a.edge = b.edge = edge
    run(a.load_robots())
    run(b.load_robots())

    async def b_first_then_a() -> float:
        resp = await a.get("/products.json")  # 429 once: only a waits its Retry-After
        assert resp.status_code == 200
        return fake.now

    t0 = fake.now
    run(b.get("/products.json"))
    assert fake.now - t0 < 10  # b did not wait for anyone's cooldown
    run(b_first_then_a())
    assert edge.throttle_events == 1
    assert edge.cooldown_s == 0.0
    assert edge.current_interval_s == 2.0  # the run-wide pace is unchanged
    assert edge.halted_reason is None


def test_only_challenge_pages_count_towards_the_breaker() -> None:
    def forbidden(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, text="Forbidden")

    edge = EdgeGuard(interval_s=0.0, jitter_s=0.0, trip_after=3, store_scoped=True)
    for host in ("a", "b", "c", "d", "e"):
        s, _, _ = session_for(forbidden, base_url=f"https://{host}.example")
        s.edge = edge
        run(s.load_robots())
        s.robots.status = "missing-4xx"  # robots answered 403: no rules, as RFC 9309
        with pytest.raises(StoreStopped, match="blocked: http 403"):
            run(s.get("/products.json"))
    assert edge.recent_blocks == 0
    assert edge.halted_reason is None  # five plain 403s stop five stores, not the run
    assert is_challenge("blocked: cloudflare challenge (http 429)")
    assert not is_challenge("blocked: http 403")
    assert not is_challenge("blocked: storefront password page")


def test_a_cooldown_set_while_a_request_waits_its_turn_is_honoured() -> None:
    """wait_turn computed its wait, slept, then overwrote a cooldown set meanwhile: the
    run record counted pauses (cooldown_s 1492.8 s on 3 Dec) that never happened."""

    async def scenario() -> tuple[float, float]:
        fake = FakeTime()

        async def yielding_sleep(seconds: float) -> None:
            await asyncio.sleep(0)  # let another request run, as a real sleep does
            fake.sleeps.append(seconds)
            fake.now += seconds

        edge = EdgeGuard(interval_s=2.0, jitter_s=0.0, sleep=yielding_sleep, clock=fake.clock)
        await edge.wait_turn()
        t0 = fake.now

        async def second() -> float:
            await edge.wait_turn()
            return fake.now

        task = asyncio.create_task(second())
        await asyncio.sleep(0)  # the second request is now waiting for its turn
        edge.throttled(60.0, kind="products.json", host="a.example")  # run-wide pause
        return t0, await task

    t0, sent = asyncio.run(scenario())
    assert sent >= t0 + 60.0


def test_last_ok_times_count_published_reads_only() -> None:
    runs = [
        {"started_at": "2026-12-01T06:17:00Z", "status": "ok",
         "stores": [{"store_id": "a", "status": "ok"}, {"store_id": "b", "status": "ok"}]},
        {"started_at": "2026-12-02T06:17:00Z", "status": "held",
         "stores": [{"store_id": "a", "status": "ok"}]},
        {"started_at": "2026-12-03T06:17:00Z", "status": "partial",
         "stores": [{"store_id": "a", "status": "failed"}, {"store_id": "b", "status": "held"}]},
    ]  # fmt: skip
    assert last_ok_times(runs) == {"a": "2026-12-01T06:17:00Z", "b": "2026-12-01T06:17:00Z"}


def _half_run(tmp_path: Path) -> tuple[RunConfig, dict[str, object]]:
    cfg = RunConfig(stores=tmp_path / "stores.yml", data=tmp_path / "data")
    ids = [f"s{i}" for i in range(10)]
    process(cfg, [fetched(i, catalog(3), DAY0) for i in ids], DAY0, time.monotonic())
    day2 = DAY0 + timedelta(days=2)
    fetches = [fetched(i, catalog(3), day2) for i in ids[:6]] + [
        fetched(i, [], day2, status="failed") for i in ids[6:]
    ]
    _, rec = process(cfg, fetches, day2, time.monotonic())
    return cfg, rec


def test_status_and_feed_say_which_stores_are_stale_and_since_when(tmp_path: Path) -> None:
    cfg, rec = _half_run(tmp_path)
    not_updated: list[dict[str, str]] = rec["stores_not_updated"]  # type: ignore[assignment]
    assert {s["last_ok_at"] for s in not_updated} == {"2026-12-01T06:17:00Z"}
    status = json.loads((cfg.data / "status.json").read_text())
    last = status["last_run"]
    assert (last["stores_published"], last["stores_stale"], last["stores_ok_share"]) == (6, 4, 0.6)
    feed = json.loads((cfg.data / "public" / "feed.json").read_text())
    assert feed["last_run"]["stores_published"] == 6
    assert feed["last_run"]["stores_stale"] == 4
    assert feed["last_run"]["stale"] == {
        "stores": 4,
        "by_reason": {"blocked": 4},
        "last_published": {"1 day": 0, "2 to 7 days": 4, "over 7 days": 0, "never": 0},
        "oldest_last_ok_at": "2026-12-01T06:17:00Z",
    }
    text = (cfg.data / "public" / "feed.json").read_text()
    assert not any(f'"s{i}"' in text for i in range(10))  # the feed never names a store
    badge = json.loads((cfg.data / "badges" / "stores-updated.json").read_text())
    assert badge["message"] == "6 of 10"


def test_an_alert_under_90_percent_names_the_stale_stores(tmp_path: Path) -> None:
    _, rec = _half_run(tmp_path)
    assert needs_alert(2, rec)
    text = render(2, rec, None)
    assert (
        "- not updated `s6` (failed): blocked: http 403; last published 2026-12-01T06:17:00Z"
        in (text)
    )


def test_stale_reasons_are_plain_words() -> None:
    run_rec = {
        "started_at": "2026-12-05T06:17:00Z",
        "stores_not_updated": [
            {"status": "held", "reason": "currency not proven: never proven; page http 404"},
            {"status": "failed", "reason": "no second-source check: product pages rate-limited"},
            {"status": "failed", "reason": "retries exhausted: http 429", "last_ok_at": None},
            {"status": "failed", "reason": "run halted: time budget reached",
             "last_ok_at": "2026-11-20T06:17:00Z"},
            {"status": "mismatch", "reason": "camp-mug: .js mismatch",
             "last_ok_at": "2026-12-04T06:17:00Z"},
        ],
        "stores_resting": [{"store_id": "t", "last_ok_at": "2026-12-01T06:17:00Z"}],
    }  # fmt: skip
    out = stale(run_rec)
    assert out["by_reason"] == {
        "currency not proven": 1,
        "not reached in the time budget": 1,
        "rate-limited": 1,
        "resting (rate-limited)": 1,
        "second source disagreed": 1,
        "second source not checked": 1,
    }
    assert out["last_published"] == {"1 day": 1, "2 to 7 days": 1, "over 7 days": 1, "never": 3}
    assert out["oldest_last_ok_at"] == "2026-11-20T06:17:00Z"


def test_a_feed_without_stale_stores_says_zero() -> None:
    rec = {
        "run_id": "r",
        "started_at": "2026-12-05T06:17:00Z",
        "status": "ok",
        "stores_ok": 2,
        "stores_total": 2,
        "rows_observed": 5,
        "stores": [],
    }
    now = datetime(2026, 12, 5, 7, tzinfo=UTC)
    feed = build_feed([rec], build_status([rec], now), now)
    assert feed is not None
    assert feed["last_run"]["stores_stale"] == 0
    assert feed["last_run"]["stale"]["stores"] == 0
    assert feed["last_run"]["stores_ok_share"] == 1.0
