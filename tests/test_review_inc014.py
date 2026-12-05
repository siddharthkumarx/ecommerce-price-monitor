"""Regression tests for the review of INC-013/INC-014, kept under the store-scoped rules
of INC-015: robots in the deferred pass, no late catalog re-read while this runner's
product pages are throttled, the resting streak after a witness give-up, recon keeps
its own 429 rules, and the dataset card's on-time."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import httpx

from pricemon.fetch import WITNESS_THROTTLED, StoreFetch, fetch_store
from pricemon.pace import PaceState, update_pace
from pricemon.polite import EdgeGuard, PoliteConfig, StoreSession
from pricemon.readme import ROOT
from pricemon.run import RunConfig, fetch_all
from pricemon.stores import Store
from tests.fakes import ROBOTS_SHOPIFY, FakeTime
from tests.test_fetch import DAY, STORE, shop
from tests.test_resting import limited
from tests.test_witness_throttle import STORES, witness_throttled

AT = datetime(2026, 12, 3, 6, 17, tzinfo=UTC)


def _read(
    stores: list[Store], handler: Callable[[httpx.Request], httpx.Response]
) -> tuple[dict[str, StoreFetch], EdgeGuard, dict[str, int]]:
    fake = FakeTime()
    edge = EdgeGuard(
        interval_s=0.5,
        jitter_s=0.0,
        deadline=fake.now + 38 * 60,
        sleep=fake.sleep,
        clock=fake.clock,
    )
    cfg = RunConfig(stores=Path("x"), data=Path("x"), polite=PoliteConfig(delay_s=1, jitter_s=0))
    counts: dict[str, int] = {}

    def record(request: httpx.Request) -> httpx.Response:
        key = f"{request.url.host}{request.url.path}"
        counts[key] = counts.get(key, 0) + 1
        return handler(request)

    async def go() -> list[StoreFetch]:
        async with httpx.AsyncClient(transport=httpx.MockTransport(record)) as client:
            return await fetch_all(stores, cfg, DAY, edge, client=client)

    return {f.store_id: f for f in asyncio.run(go())}, edge, counts


def test_robots_disallowing_a_later_candidate_in_the_deferred_pass_fails_one_store() -> None:
    base = shop()
    js = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/robots.txt":
            return httpx.Response(
                200,
                text=ROBOTS_SHOPIFY.replace(
                    "Disallow: /admin", "Disallow: /admin\nDisallow: /products/day-pack-20l"
                ),
            )
        if path == "/products/camp-mug.js":
            js["n"] += 1
            if js["n"] <= 1:
                return httpx.Response(429, headers={"Retry-After": "60"})
            return httpx.Response(404)
        return base(request)

    out, edge, _ = _read([STORE], handler)
    f = out[STORE.id]
    assert edge.halted_reason is None
    assert f.status == "failed"
    assert f.reason is not None
    assert f.reason.startswith("robots.txt disallows")
    assert f.products == []
    assert not f.witness_pending


def test_no_late_catalog_reread_while_product_pages_stay_throttled() -> None:
    page_429, _ = witness_throttled(first=None)
    catalog = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "s0.example" and request.url.path == "/products.json":
            catalog["n"] += 1
            if catalog["n"] <= 4:
                return httpx.Response(429, headers={"Retry-After": "5"})
        return page_429(request)

    out, edge, counts = _read(STORES, handler)
    assert edge.halted_reason is None
    assert out["s0"].reason == "retries exhausted: http 429"
    assert out["s0"].late_retry == "skipped: product pages still rate-limited"
    assert counts["s0.example/products.json"] == 4  # no late re-read


def test_a_witness_give_up_neither_counts_nor_breaks_the_resting_streak() -> None:
    state = PaceState()
    update_pace(state, [limited("takeya", AT)], AT)
    gave_up = limited("takeya", AT)
    gave_up.reason, gave_up.retry_causes = WITNESS_THROTTLED, []
    update_pace(state, [gave_up], AT)
    assert state.stores["takeya"].rate_limited_runs == 1


def test_outside_the_daily_run_witness_429s_keep_the_old_rules() -> None:
    edge = EdgeGuard()
    assert not edge.store_scoped  # recon and checks keep their rules
    for _ in range(edge.max_consecutive_429):
        edge.throttled(1.0, kind="product .js", host="a.example")
    assert edge.halted_reason is not None
    assert edge.class_throttles == {"catalog": 0, "witness": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith(".js"):
            return httpx.Response(429, headers={"Retry-After": "1"})
        return shop()(request)

    fake = FakeTime()
    session = StoreSession(
        client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
        base_url=STORE.base_url,
        config=PoliteConfig(delay_s=1, jitter_s=0),
        edge=EdgeGuard(sleep=fake.sleep, clock=fake.clock, jitter_s=0.0),
        sleep=fake.sleep,
        clock=fake.clock,
    )
    out = asyncio.run(fetch_store(session, STORE, DAY))
    assert out.reason == "retries exhausted: http 429"
    assert not out.witness_pending


def test_the_dataset_card_says_held_runs_can_be_on_time() -> None:
    card = (ROOT / "templates" / "DATASET_CARD.md.j2").read_text()
    assert "whose first run (good or held) started within `on_time_window_h` hours" in card
