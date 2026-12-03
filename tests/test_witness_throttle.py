"""INC-014: on 3 Dec 2026 shard 2 halted and 53 of its 58 stores sent no request.
From its first minute every witness request (product .js, product page) answered
429 (Retry-After 60) while robots.txt and /products.json answered 200; 8 witness
429s in a row tripped the run-wide halt. Now witness throttling pauses only the
witness requests: catalogs keep being read, the deferred witness checks run once at
the end of the shard after a cooldown, and only catalog/robots 429s can halt."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from pathlib import Path

import httpx

from pricemon.fetch import StoreFetch
from pricemon.polite import WITNESS_PAUSE_AFTER, EdgeGuard, PoliteConfig
from pricemon.run import WITNESS_COOLDOWN_S, RunConfig, fetch_all
from pricemon.stores import Store
from tests.fakes import FakeTime
from tests.test_fetch import DAY, shop

Handler = Callable[[httpx.Request], httpx.Response]
STORES = [Store(f"s{i}", f"S{i}", "home", f"s{i}.example", "no_ban") for i in range(8)]


def witness_throttled(
    first: int | None, catalog_429: bool = False
) -> tuple[Handler, dict[str, int]]:
    """Witness pages answer 429 for the first ``first`` witness requests (None: always);
    with ``catalog_429`` robots.txt and /products.json always answer 429."""
    base = shop()
    seen = {"witness": 0, "witness_429": 0, "catalog": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/products.json":
            seen["catalog"] += 1
        if catalog_429 and path in ("/products.json", "/robots.txt"):
            return httpx.Response(429, headers={"Retry-After": "5"})
        if path.startswith("/products/"):
            seen["witness"] += 1
            if first is None or seen["witness"] <= first:
                seen["witness_429"] += 1
                return httpx.Response(429, headers={"Retry-After": "60"})
        return base(request)

    return handler, seen


def read(handler: Handler) -> tuple[dict[str, StoreFetch], EdgeGuard, FakeTime]:
    fake = FakeTime()
    edge = EdgeGuard(
        interval_s=0.5,
        jitter_s=0.0,
        deadline=fake.now + 38 * 60,
        sleep=fake.sleep,
        clock=fake.clock,
    )
    cfg = RunConfig(stores=Path("x"), data=Path("x"), polite=PoliteConfig(delay_s=1, jitter_s=0))

    async def go() -> list[StoreFetch]:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await fetch_all(STORES, cfg, DAY, edge, client=client)

    return {f.store_id: f for f in asyncio.run(go())}, edge, fake


def test_a_witness_throttle_never_halts_the_run_and_every_catalog_is_read() -> None:
    handler, seen = witness_throttled(first=None)
    out, edge, _ = read(handler)
    assert edge.halted_reason is None
    assert seen["catalog"] == len(STORES)  # every store's catalog was read
    for f in out.values():
        assert f.status == "failed"
        assert f.reason == "no currency proof: product pages rate-limited for this run"
        assert f.products == []  # nothing unproven is published
    # Witness requests stay bounded: the pause, then one more pause in the late check.
    assert seen["witness_429"] <= 2 * WITNESS_PAUSE_AFTER + len(STORES)


def test_a_witness_throttle_that_clears_is_recovered_at_the_end_of_the_shard() -> None:
    handler, _ = witness_throttled(first=6)
    out, edge, fake = read(handler)
    assert edge.halted_reason is None
    assert all(f.status == "ok" for f in out.values()), {k: f.reason for k, f in out.items()}
    assert all(f.currencies == {"USD"} for f in out.values())
    deferred = [f for f in out.values() if f.witness_deferred]
    assert deferred
    assert {f.witness_deferred for f in deferred} == {"recovered"}
    assert WITNESS_COOLDOWN_S in fake.sleeps


def test_persistent_catalog_throttling_still_halts_the_run() -> None:
    handler, _ = witness_throttled(first=0, catalog_429=True)
    _, edge, _ = read(handler)
    assert edge.halted_reason is not None
    assert "edge throttling persisted" in edge.halted_reason


def test_witness_429s_do_not_count_towards_the_halt() -> None:
    edge = EdgeGuard(witness_pause=True)  # the daily run's guard
    for _ in range(20):
        edge.throttled(1.0, kind="product .js")
    assert edge.halted_reason is None
    assert edge.witness_paused
    for _ in range(edge.max_consecutive_429):
        edge.throttled(1.0, kind="products.json")
    assert edge.halted_reason is not None


def test_the_run_record_counts_deferred_witness_checks(tmp_path: Path) -> None:
    import time
    from datetime import UTC, datetime

    from pricemon.run import process

    handler, _ = witness_throttled(first=6)
    out, edge, _ = read(handler)
    stores = tmp_path / "stores.yml"
    stores.write_text(
        "stores:\n"
        + "".join(
            f"  - {{id: {s.id}, name: {s.name}, category: home, host: {s.host}, terms: no_ban}}\n"
            for s in STORES
        )
    )
    cfg = RunConfig(stores=stores, data=tmp_path / "data")
    at = datetime(2026, 12, 3, 6, 17, tzinfo=UTC)
    _, rec = process(cfg, list(out.values()), at, time.monotonic(), edge)
    deferred = sum(1 for f in out.values() if f.witness_deferred)
    assert rec["witness_deferred"] == {"deferred": deferred, "recovered": deferred}
    assert rec["edge"]["witness_pauses"] == 1
    assert rec["status"] == "ok"
