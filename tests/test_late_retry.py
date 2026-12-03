"""The late retry pass (D-056): at the end of a shard, a store that failed only with
429 or 503 is read once more after a cooldown, inside the run's time budget."""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import httpx

from pricemon.fetch import StoreFetch
from pricemon.pace import late_retry_eligible
from pricemon.polite import EdgeGuard, PoliteConfig
from pricemon.run import LATE_COOLDOWN_S, RunConfig, fetch_all, process
from pricemon.stores import Store
from tests.fakes import FakeTime
from tests.test_fetch import DAY, shop
from tests.test_outputs import catalog, fetched

STORES = [
    Store("takeya", "Takeya", "home", "takeya.example", "no_ban"),
    Store("gir", "GIR", "home", "gir.example", "no_ban"),
]
Handler = Callable[[httpx.Request], httpx.Response]


def limited(times: int, status: int = 429, host: str = "takeya.example") -> Handler:
    """A shop whose catalog answers ``status`` the first ``times`` times on ``host``."""
    base = shop()
    left = {"n": times}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == host and request.url.path == "/products.json" and left["n"] > 0:
            left["n"] -= 1
            return httpx.Response(status)
        return base(request)

    return handler


def read(
    handler: Handler, budget_s: float = 38 * 60, halted: str | None = None
) -> tuple[dict[str, StoreFetch], FakeTime, EdgeGuard, list[tuple[float, str]]]:
    fake = FakeTime()
    log: list[tuple[float, str]] = []

    def record(request: httpx.Request) -> httpx.Response:
        log.append((fake.now, request.url.host))
        return handler(request)

    edge = EdgeGuard(
        interval_s=0.5,
        jitter_s=0.0,
        deadline=fake.now + budget_s,
        sleep=fake.sleep,
        clock=fake.clock,
    )
    edge.halted_reason = halted
    cfg = RunConfig(stores=Path("x"), data=Path("x"), polite=PoliteConfig(delay_s=1, jitter_s=0))

    async def go() -> list[StoreFetch]:
        async with httpx.AsyncClient(transport=httpx.MockTransport(record)) as client:
            return await fetch_all(STORES, cfg, DAY, edge, client=client)

    out = asyncio.run(go())
    return {f.store_id: f for f in out}, fake, edge, log


def test_a_store_that_failed_only_with_429_is_read_again_after_a_cooldown() -> None:
    out, fake, edge, log = read(limited(4))
    takeya = out["takeya"]
    assert takeya.status == "ok", takeya.reason
    assert takeya.late_retry == "recovered"
    assert len(takeya.products) == 3
    # The first pass's requests and retries stay counted.
    assert takeya.retry_causes.count("http 429") == 3
    assert takeya.requests == sum(1 for _, h in log if h == "takeya.example")
    assert LATE_COOLDOWN_S in fake.sleeps
    # Every late request comes after the last request of the first pass.
    first_pass_end = max(t for t, h in log if h == "gir.example")
    late = [t for t, h in log if h == "takeya.example"][-4:]
    assert min(late) >= first_pass_end + LATE_COOLDOWN_S
    assert out["gir"].late_retry is None
    assert edge.halted_reason is None


def test_a_503_counts_as_a_rate_limit_for_the_late_pass() -> None:
    out, _, _, _ = read(limited(4, status=503))
    assert out["takeya"].status == "ok"
    assert out["takeya"].late_retry == "recovered"


def test_a_store_still_rate_limited_fails_again_and_the_run_does_not_halt() -> None:
    out, _, edge, log = read(limited(100))
    takeya = out["takeya"]
    assert takeya.status == "failed"
    assert takeya.reason == "retries exhausted: http 429"
    assert takeya.late_retry == "failed again: retries exhausted: http 429"
    # The late pass knocks at most twice on the catalog.
    catalog_hits = [t for t, h in log if h == "takeya.example"]
    assert len(catalog_hits) == 1 + 4 + 1 + 2  # robots, 4 tries, robots, 2 late tries
    assert edge.halted_reason is None


def test_no_late_pass_without_enough_time_left() -> None:
    out, fake, _, _ = read(limited(4), budget_s=LATE_COOLDOWN_S)
    takeya = out["takeya"]
    assert takeya.status == "failed"
    assert takeya.late_retry == "skipped: not enough time left in the run budget"
    assert LATE_COOLDOWN_S not in fake.sleeps


def test_no_late_pass_after_a_halt() -> None:
    out, _, _, log = read(limited(4), halted="run halted: edge throttling persisted")
    assert log == []
    assert out["takeya"].late_retry is None  # not read at all: nothing to retry


def test_other_failures_are_not_retried_late() -> None:
    blocked = fetched("a", [], datetime(2026, 12, 1, tzinfo=UTC), status="failed")
    assert not late_retry_eligible(blocked)  # blocked: http 403
    net = StoreFetch(store_id="a", host="a.example", observed_at=blocked.observed_at)
    net.reason = "retries exhausted: network error: ConnectError"
    net.retry_causes = ["network error: ConnectError"]
    assert not late_retry_eligible(net)
    mixed = StoreFetch(store_id="a", host="a.example", observed_at=blocked.observed_at)
    mixed.reason = "retries exhausted: http 429"
    mixed.retry_causes = ["network error: ConnectError", "http 429"]
    assert not late_retry_eligible(mixed)
    robots = StoreFetch(store_id="a", host="a.example", observed_at=blocked.observed_at)
    robots.reason = "robots.txt unreachable: retries exhausted: http 429"
    robots.retry_causes = ["http 429"] * 3
    assert late_retry_eligible(robots)


def test_the_late_retry_outcome_reaches_the_run_record(tmp_path: Path) -> None:
    at = datetime(2026, 12, 1, 6, 17, tzinfo=UTC)
    a = fetched("takeya", catalog(3), at)
    a.late_retry = "recovered"
    b = StoreFetch(store_id="darc-sport", host="darc.example", observed_at=at)
    b.reason, b.late_retry = "retries exhausted: http 429", "failed again: retries exhausted"
    back = StoreFetch.from_json(json.loads(json.dumps(a.to_json())))
    assert back.late_retry == "recovered"
    cfg = RunConfig(stores=tmp_path / "stores.yml", data=tmp_path / "data")
    _, rec = process(cfg, [a, b], at, time.monotonic())
    assert rec["late_retries"] == {"tried": 2, "recovered": 1}
    by_id = {s["store_id"]: s for s in rec["stores"]}
    assert by_id["takeya"]["late_retry"] == "recovered"
