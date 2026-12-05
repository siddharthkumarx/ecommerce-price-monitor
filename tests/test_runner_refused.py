"""R-01 of the 5 Dec 2026 review, D-064: a runner refused for the catalog only.

The INC-005 pattern: robots.txt answers 200 everywhere while ``/products.json``
answers 429 everywhere. Each store's robots.txt success used to clear the catalog
streak before the next store's 429 could add to it, so the shard knocked for its whole
38 minutes and every store was blamed (a slower pace, a rate-limited run). Now robots.txt
is no catalog success, ``RUNNER_REFUSED_HOSTS`` stores in a row refused on the catalog
stop the shard, its unread stores are "not read: the runner was refused" and no store's
pace or rest count changes; the next shard (a new runner) reads its stores."""

from __future__ import annotations

import asyncio
import json
import time
from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
import yaml

import pricemon.run as run_mod
from pricemon.alert import needs_alert, render
from pricemon.feed import stale
from pricemon.fetch import RUNNER_REFUSED, StoreFetch
from pricemon.pace import PaceState, StorePace, load_pace, save_pace
from pricemon.polite import (
    CATALOG,
    RUNNER_REFUSED_HALT,
    RUNNER_REFUSED_HOSTS,
    EdgeGuard,
    PoliteConfig,
)
from pricemon.run import RunConfig, carried_edge, fetch_all, process, run
from pricemon.stores import Store
from tests.fakes import ROBOTS_SHOPIFY, FakeTime, VirtualClock
from tests.test_fetch import DAY, shop
from tests.test_outputs import catalog, fetched

Handler = Callable[[httpx.Request], httpx.Response]
RUN_AT = datetime(2026, 12, 6, 6, 17, 30, tzinfo=UTC)
STORES60 = [Store(f"s{i:02d}", f"S{i}", "home", f"s{i:02d}.example", "no_ban") for i in range(60)]


def refused_runner() -> tuple[Handler, list[tuple[str, str]]]:
    """robots.txt 200, /products.json 429 (Retry-After 60) on every store."""
    seen: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.url.host, request.url.path))
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text=ROBOTS_SHOPIFY)
        return httpx.Response(429, headers={"Retry-After": "60"})

    return handler, seen


def read(
    handler: Handler, stores: list[Store], delays: dict[str, float] | None = None
) -> tuple[dict[str, StoreFetch], EdgeGuard, RunConfig]:
    fake = FakeTime()
    edge = EdgeGuard(
        interval_s=0.5,
        jitter_s=0.0,
        deadline=fake.now + 38 * 60,
        sleep=fake.sleep,
        clock=fake.clock,
    )
    cfg = RunConfig(
        stores=Path("x"),
        data=Path("x"),
        polite=PoliteConfig(delay_s=1, jitter_s=0),
        store_delays=delays or {},
    )

    async def go() -> list[StoreFetch]:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await fetch_all(stores, cfg, DAY, edge, client=client)

    return {f.store_id: f for f in asyncio.run(go())}, edge, cfg


def test_a_refused_runner_stops_the_shard_after_five_stores() -> None:
    """Stores read one after another (FakeTime: the worst case for interleaving): each
    of the first stores uses its own retries, then the fifth store stops the shard."""
    handler, seen = refused_runner()
    out, edge, _ = read(handler, STORES60)
    catalog_hosts = {h for h, path in seen if path == "/products.json"}
    assert len(catalog_hosts) <= RUNNER_REFUSED_HOSTS
    # No store past the refused ones sent anything, not even robots.txt.
    assert len({h for h, _ in seen}) <= RUNNER_REFUSED_HOSTS
    attempts = PoliteConfig().max_attempts
    assert sum(1 for _, path in seen if path == "/products.json") <= (
        RUNNER_REFUSED_HOSTS * attempts
    )
    assert edge.runner_refused
    assert edge.halted_reason is not None
    assert edge.halted_reason.startswith(RUNNER_REFUSED_HALT)
    for f in out.values():
        assert f.status == "failed"
        assert f.reason is not None
        assert f.reason.startswith(RUNNER_REFUSED), f.reason
        assert f.products == []


def test_interleaved_stores_send_one_catalog_request_each_and_none_after_the_halt() -> None:
    """Five stores in flight, as in the daily run: one catalog request per store, then
    the halt; a request already waiting its run-wide turn is not sent either."""
    clock = VirtualClock()
    log: list[tuple[float, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        log.append((clock.now, request.url.path))
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text=ROBOTS_SHOPIFY)
        return httpx.Response(429, headers={"Retry-After": "60"})

    edge = EdgeGuard(
        interval_s=3.0, jitter_s=0.0, deadline=clock.now + 38 * 60,
        sleep=clock.sleep, clock=clock.clock,
    )  # fmt: skip
    cfg = RunConfig(stores=Path("x"), data=Path("x"), polite=PoliteConfig(delay_s=4, jitter_s=0))

    async def go() -> list[StoreFetch]:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await fetch_all(STORES60, cfg, DAY, edge, client=client)

    out = asyncio.run(clock.drive(go()))
    assert [p for _, p in log].count("/products.json") == RUNNER_REFUSED_HOSTS
    assert [p for _, p in log].count("/robots.txt") == RUNNER_REFUSED_HOSTS
    assert edge.runner_refused
    assert log[-1][0] - log[0][0] < 5 * 60  # minutes, not the 38-minute budget
    assert all((f.reason or "").startswith(RUNNER_REFUSED) for f in out)


def test_robots_txt_answering_is_no_catalog_success() -> None:
    fake = FakeTime()
    edge = EdgeGuard(store_scoped=True, sleep=fake.sleep, clock=fake.clock)
    for i in range(RUNNER_REFUSED_HOSTS - 1):
        edge.succeeded("robots.txt")
        edge.throttled(60.0, kind="products.json", host=f"h{i}.example")
        assert edge.halted_reason is None
    edge.succeeded("robots.txt")
    edge.throttled(60.0, kind="products.json", host="last.example")
    assert edge.runner_refused
    assert edge.halted_reason is not None


def test_a_catalog_success_between_refusals_clears_the_streak() -> None:
    fake = FakeTime()
    edge = EdgeGuard(store_scoped=True, sleep=fake.sleep, clock=fake.clock)
    for i in range(3 * RUNNER_REFUSED_HOSTS):
        edge.throttled(60.0, kind="products.json", host=f"h{i}.example")
        if i % 2:
            edge.succeeded("products.json")  # another store's catalog answered
    assert not edge.runner_refused
    assert edge.halted_reason is None


def test_a_slowed_store_s_own_429s_never_count_towards_a_refused_runner() -> None:
    fake = FakeTime()
    edge = EdgeGuard(store_scoped=True, sleep=fake.sleep, clock=fake.clock)
    for i in range(RUNNER_REFUSED_HOSTS + 2):
        edge.throttled(60.0, kind="products.json", host=f"h{i}.example", own_limit=True)
    assert not edge.runner_refused
    assert edge.halted_reason is None
    assert edge.class_wide(CATALOG)  # the class-wide slow-down still applies (INC-004)


def _stores_yml(path: Path, stores: list[Store]) -> None:
    path.write_text(
        yaml.safe_dump(
            {
                "stores": [
                    {
                        "id": s.id,
                        "name": s.name,
                        "category": s.category,
                        "host": s.host,
                        "terms": s.terms,
                    }
                    for s in stores
                ]
            }
        )
    )


def test_after_a_refused_shard_no_store_s_pace_or_rest_count_changed(tmp_path: Path) -> None:
    stores_path = tmp_path / "stores.yml"
    _stores_yml(stores_path, STORES60)
    data = tmp_path / "data"
    before = PaceState(
        {
            "s03": StorePace(delay_s=8.0, rate_limited_runs=2, last_rate_limited="x"),
            "s40": StorePace(delay_s=16.0, clean_runs=1),
        }
    )
    save_pace(data, before, RUN_AT)
    handler, _ = refused_runner()
    out, edge, _ = read(handler, STORES60, delays=before.delays())
    cfg = RunConfig(stores=stores_path, data=data)
    code, rec = process(cfg, list(out.values()), RUN_AT, time.monotonic(), edge)
    after = load_pace(data)
    assert after.stores == before.stores  # nobody slower, nobody closer to a rest
    assert rec["stores_resting"] == []
    assert rec["edge"]["runner_refused"] is True
    assert {s["reason"][: len(RUNNER_REFUSED)] for s in rec["stores_not_updated"]} == {
        RUNNER_REFUSED
    }
    assert code == run_mod.EXIT_PARTIAL
    assert needs_alert(code, rec)
    assert stale(rec)["by_reason"] == {"runner refused": 60}


def test_one_store_refusing_its_catalog_between_healthy_stores_changes_nothing_else() -> None:
    """INC-015 stays fixed: one store's catalog 429s are that store's answer."""
    base = shop()
    stores = STORES60[:8]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "s03.example" and request.url.path == "/products.json":
            return httpx.Response(429, headers={"Retry-After": "5"})
        return base(request)

    out, edge, _ = read(handler, stores)
    assert not edge.runner_refused
    assert edge.halted_reason is None
    assert edge.current_interval_s == edge.interval_s
    assert out["s03"].status == "failed"
    assert out["s03"].reason == "retries exhausted: http 429"
    assert all(f.status == "ok" for k, f in out.items() if k != "s03")


def _shard_file(path: Path, k: int, n: int, edge: dict[str, Any]) -> Path:
    path.write_text(
        json.dumps(
            {
                "run_at": "2026-12-06T06:17:30Z",
                "shard": [k, n],
                "stores": [],
                "duration_s": 120.0,
                "edge": {
                    "throttle_events": 9,
                    "witness_pauses": 0,
                    "cooldown_s": 60.0,
                    **edge,
                },
                "fetches": [],
            }
        )
    )
    return path


def test_a_refused_runner_s_halt_and_pace_do_not_carry_to_the_next_shard(tmp_path: Path) -> None:
    refused = _shard_file(
        tmp_path / "fetch-1.json",
        1,
        3,
        {
            "runner_refused": True,
            "final_interval_s": 12.0,
            "halted_reason": f"{RUNNER_REFUSED_HALT} (5 stores in a row answered 429)",
        },
    )
    assert carried_edge([refused], RUN_AT) == (0.0, None)
    challenged = _shard_file(
        tmp_path / "fetch-2.json",
        2,
        3,
        {
            "final_interval_s": 4.5,
            "halted_reason": "run halted: 4 stores answered challenge pages within 120s",
        },
    )
    interval, halt = carried_edge([refused, challenged], RUN_AT)
    assert interval == 4.5
    assert halt is not None
    assert "challenge" in halt  # the breaker still holds for later shards (D-033)


def test_the_next_shard_starts_and_reads_its_stores(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stores = STORES60[:9]
    stores_path = tmp_path / "stores.yml"
    _stores_yml(stores_path, stores)
    called: list[list[str]] = []

    async def fake(
        to_read: list[Store], cfg: RunConfig, day: Any, edge: EdgeGuard | None = None
    ) -> list[StoreFetch]:
        assert edge is not None
        called.append([s.id for s in to_read])
        if len(called) == 1:  # shard 1: its runner is refused
            edge.runner_refused = True
            edge.current_interval_s = 12.0
            edge.halted_reason = f"{RUNNER_REFUSED_HALT} (5 stores in a row answered 429)"
            out = []
            for s in to_read:
                f = StoreFetch(store_id=s.id, host=s.host, observed_at=RUN_AT)
                f.reason = f"{RUNNER_REFUSED} (5 stores in a row answered 429)"
                out.append(f)
            return out
        assert edge.halted_reason is None  # a new runner: nothing carried
        assert edge.current_interval_s == cfg.edge_interval_s
        return [fetched(s.id, catalog(2), RUN_AT) for s in to_read]

    monkeypatch.setattr(run_mod, "fetch_all", fake)
    files: list[Path] = []
    for k in (1, 2, 3):
        out = tmp_path / f"fetch-{k}.json"
        cfg = RunConfig(
            stores=stores_path,
            data=tmp_path / "data",
            shard=(k, 3),
            fetch_out=out,
            run_at=RUN_AT,
            edge_from=list(files),
        )
        assert run(cfg) == 0
        files.append(out)
    assert len(called) == 3  # shards 2 and 3 sent their requests
    cfg = RunConfig(stores=stores_path, data=tmp_path / "data", fetch_in=files, run_at=RUN_AT)
    assert run(cfg) == run_mod.EXIT_PARTIAL
    rec = json.loads((tmp_path / "data" / "runs.jsonl").read_text().splitlines()[-1])
    assert [s["runner_refused"] for s in rec["shards"]] == [True, False, False]
    assert rec["stores_ok"] == len(called[1]) + len(called[2])
    reasons = Counter(s["reason"].split(" (")[0] for s in rec["stores_not_updated"])
    assert reasons == {RUNNER_REFUSED: len(called[0])}
    text = render(2, rec, None)
    assert "- shard 1 of 3: the runner was refused for the catalog" in text
