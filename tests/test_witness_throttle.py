"""INC-014 and INC-015: product pages (.js and page) answered 429 while robots.txt
and /products.json answered 200. On 3 Dec 2026 shard 2 halted after 8 witness 429s
in a row; on 5 Dec the witness pause of INC-014 lasted to the end of the shard and 49
deferred checks ran out of time. Now a witness 429 defers only that store's check:
catalogs keep being read at the normal pace, the deferred checks are retried in place
at the end of the shard, a store still refused fails alone, and no 429 halts the
daily run (catalog or witness), except a runner refused for the catalog by 5 stores
in a row (D-064), which stops only its shard."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from pathlib import Path

import httpx

from pricemon.fetch import RUNNER_REFUSED, WITNESS_THROTTLED, StoreFetch
from pricemon.polite import (
    CATALOG,
    CLASS_WIDE_HOSTS,
    RUNNER_REFUSED_HALT,
    RUNNER_REFUSED_HOSTS,
    WITNESS,
    EdgeGuard,
    PoliteConfig,
)
from pricemon.run import (
    WITNESS_ATTEMPTS,
    WITNESS_COOLDOWN_S,
    WITNESS_ROUNDS,
    RunConfig,
    fetch_all,
)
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
    seen = {"witness": 0, "witness_429": 0, "catalog": 0, "catalog_429": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/products.json":
            seen["catalog"] += 1
        if catalog_429 and path in ("/products.json", "/robots.txt"):
            seen["catalog_429"] += 1
            return httpx.Response(429, headers={"Retry-After": "5"})
        if path.startswith("/products/"):
            seen["witness"] += 1
            if first is None or seen["witness"] <= first:
                seen["witness_429"] += 1
                return httpx.Response(429, headers={"Retry-After": "60"})
        return base(request)

    return handler, seen


def read(
    handler: Handler, stores: list[Store] | None = None
) -> tuple[dict[str, StoreFetch], EdgeGuard, FakeTime]:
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
            return await fetch_all(stores or STORES, cfg, DAY, edge, client=client)

    return {f.store_id: f for f in asyncio.run(go())}, edge, fake


def test_a_witness_throttle_never_halts_the_run_and_every_catalog_is_read() -> None:
    handler, seen = witness_throttled(first=None)
    out, edge, _ = read(handler)
    assert edge.halted_reason is None
    assert seen["catalog"] == len(STORES)  # every store's catalog was read
    for f in out.values():
        assert f.status == "failed"
        assert f.reason is not None
        assert f.reason.startswith(WITNESS_THROTTLED)
        # Nothing unproven is published: the catalog is kept, unpublished, for the
        # retry runner (D-073), and the process step drops it (tests/test_retry_runner.py).
        assert not f.complete
        assert f.catalog_kept
        assert not f.witness_pending
    # Bounded knocking: one try per store in the shard (none while the class cools
    # down), then in each deferred round at most CLASS_WIDE_HOSTS stores before the
    # round stops.
    assert seen["witness_429"] <= len(STORES) + WITNESS_ROUNDS * CLASS_WIDE_HOSTS * (
        WITNESS_ATTEMPTS
    )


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


def test_one_store_refusing_its_product_page_fails_alone() -> None:
    """INC-015: a 429 is one store's answer: the other stores keep their pace and
    publish; that store's check is retried at the end and fails only that store."""
    base = shop()

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "s3.example" and request.url.path.startswith("/products/"):
            return httpx.Response(429, headers={"Retry-After": "60"})
        return base(request)

    out, edge, _ = read(handler)
    assert edge.halted_reason is None
    assert edge.class_throttles == {CATALOG: 0, WITNESS: 0}
    assert edge.current_interval_s == edge.interval_s  # nobody else slowed down
    assert out["s3"].status == "failed"
    assert out["s3"].reason == f"{WITNESS_THROTTLED} (product .js, http 429)"
    assert all(f.status == "ok" for k, f in out.items() if k != "s3")


def test_persistent_catalog_throttling_stops_the_shard_as_a_refused_runner() -> None:
    """INC-015 took the 429 halt away; D-064 (review R-01) brings one back for the
    catalog only: 5 stores in a row refused on their catalog are the runner's limit.
    The shard stops knocking, and no store is blamed."""
    handler, seen = witness_throttled(first=0, catalog_429=True)
    out, edge, _ = read(handler)
    assert edge.runner_refused
    assert edge.halted_reason is not None
    assert edge.halted_reason.startswith(RUNNER_REFUSED_HALT)
    assert all(f.status == "failed" for f in out.values())
    assert all((f.reason or "").startswith(RUNNER_REFUSED) for f in out.values())
    # Several stores refused in a row: the class was throttled for this runner first,
    # and the run-wide pace slowed down (INC-004).
    assert edge.class_throttles[CATALOG] >= 1
    assert edge.current_interval_s > edge.interval_s
    assert seen["catalog_429"] <= RUNNER_REFUSED_HOSTS * PoliteConfig().max_attempts
    assert {f.late_retry for f in out.values()} <= {None, "skipped: the run halted"}


def test_store_scoped_429s_are_one_store_s_answer_until_several_stores_refuse() -> None:
    fake = FakeTime()
    edge = EdgeGuard(store_scoped=True, sleep=fake.sleep, clock=fake.clock)
    for _ in range(20):  # one store answering 429 over and over
        assert not edge.throttled(60.0, kind="products.json", host="a.example")
    assert edge.halted_reason is None
    assert edge.cooldown_s == 0.0
    assert edge.current_interval_s == edge.interval_s
    edge.throttled(60.0, kind="product .js", host="b.example")
    edge.throttled(60.0, kind="product .js", host="c.example")
    assert not edge.class_wide(WITNESS)
    assert edge.throttled(60.0, kind="product page", host="d.example")  # third store
    assert edge.class_wide(WITNESS)
    assert edge.witness_cooling() == 60.0
    assert not edge.class_wide(CATALOG)  # catalogs go on
    edge.succeeded("product .js")
    assert not edge.class_wide(WITNESS)
    assert edge.halted_reason is None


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
    assert rec["edge"]["witness_pauses"] >= 1
    assert rec["edge"]["class_throttles"]["witness"] == rec["edge"]["witness_pauses"]
    assert rec["status"] == "ok"
