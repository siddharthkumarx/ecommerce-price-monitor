"""The owner's answers of 6 Dec 2026 to the lifetime review: the retry runner (D-073) and
the .js memory (D-074), for INC-017.

Run #67 (5 Dec, shard 2: 16 of 58 stores published, 42 checks deferred, 0 recovered) and
the run of 6 Dec (shard 2: 2 of 57, 55 deferred, 0 recovered) were refused the product
``.js`` on one runner while the other runner read every store. Now:

* a runner refused the second source for most of its stores, or refused the catalog
  (D-064), hands those stores to ONE retry runner after the last shard: one try per store
  per run, never a third runner, never a faster pace;
* a check refused again may stand on a ``.js`` match of the last 7 days, only when the
  catalog was read today, the US-dollar proof is valid and every check passes; every
  surface says which stores and rows used it, with the match's date;
* the refused stores are not blamed: their pace does not change.
"""

from __future__ import annotations

import asyncio
import json
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest

import pricemon.run as run_mod
from pricemon.alert import needs_alert, render
from pricemon.currency import (
    JS_MEMORY_DAYS,
    CurrencyState,
    JsCheck,
    Proof,
    load_currency,
    save_currency,
    update_currency,
)
from pricemon.feed import build_feed
from pricemon.fetch import RUNNER_REFUSED, WITNESS_THROTTLED, StoreFetch
from pricemon.normalize import slim_product
from pricemon.outputs import build_status, iso, read_runs
from pricemon.pace import load_pace
from pricemon.polite import (
    CLASS_WIDE_HOSTS,
    RUNNER_REFUSED_HOSTS,
    EdgeGuard,
    PoliteConfig,
)
from pricemon.readme import ROOT, context
from pricemon.readme import render as render_md
from pricemon.report import Facts
from pricemon.run import (
    WITNESS_ATTEMPTS,
    RetryPlan,
    RunConfig,
    plan_retry,
    retry_all,
    run,
    runner_refused_second_source,
    second_source_counts,
)
from pricemon.site import _memory_tag, build
from pricemon.stores import Store
from tests.fakes import ROBOTS_SHOPIFY, FakeTime
from tests.test_fetch import SHOP, shop
from tests.test_outputs import catalog, fetched
from tests.test_runner_refused import _stores_yml

DAY1 = datetime(2026, 12, 6, 6, 17, 16, tzinfo=UTC)
RUN_AT = datetime(2026, 12, 7, 6, 17, 30, tzinfo=UTC)
STORES = [Store(f"s{i}", f"S{i}", "home", f"s{i}.example", "no_ban") for i in range(8)]
REFUSED = f"{WITNESS_THROTTLED} (still rate-limited after the deferred passes)"


def kept(store_id: str, products: list[dict[str, Any]] | None = None) -> StoreFetch:
    """A store whose catalog was read and whose second source stayed refused."""
    f = StoreFetch(store_id=store_id, host=f"{store_id}.example", observed_at=RUN_AT)
    f.reason = REFUSED
    f.products = catalog(30) if products is None else products
    f.catalog_kept = True
    f.witness_deferred = f"failed: {REFUSED}"
    f.retry_causes = ["http 429"]
    f.requests = 3
    return f


def js_refused(request: httpx.Request) -> httpx.Response:
    if request.url.path.endswith(".js"):
        return httpx.Response(429, headers={"Retry-After": "60"})
    return shop()(request)


def shop_products() -> list[dict[str, Any]]:
    raw = json.loads((SHOP / "products_page1.json").read_text())["products"]
    return [slim_product(p) for p in raw]


def shard_file(
    path: Path,
    fetches: list[StoreFetch],
    k: int = 1,
    n: int = 1,
    edge: dict[str, Any] | None = None,
) -> Path:
    payload = {
        "run_at": iso(RUN_AT),
        "shard": [k, n],
        "stores": [f.store_id for f in fetches],
        "duration_s": 600.0,
        "edge": {
            "runner_refused": False,
            "throttle_events": 0,
            "witness_pauses": 0,
            "class_throttles": {"catalog": 0, "witness": 0},
            "cooldown_s": 0.0,
            "final_interval_s": 3.0,
            "halted_reason": None,
            **(edge or {}),
        },
        "fetches": [f.to_json() for f in fetches],
    }
    path.write_text(json.dumps(payload))
    return path


def retry_file(path: Path, fetches: list[StoreFetch]) -> Path:
    path.write_text(
        json.dumps(
            {
                "run_at": iso(RUN_AT),
                "retry": True,
                "planned": {},
                "why": None,
                "duration_s": 300.0,
                "edge": {"runner_refused": False, "throttle_events": 3, "cooldown_s": 0.0},
                "fetches": [f.to_json() for f in fetches],
            }
        )
    )
    return path


# -- when is a runner refused the second source -------------------------------------


def test_a_runner_refused_the_second_source_for_most_of_its_stores() -> None:
    ok = [fetched(f"o{i}", catalog(2), RUN_AT) for i in range(60)]
    refused = [kept(f"k{i}") for i in range(60)]
    # Run #67, shard 2: 16 published, 42 deferred and never recovered.
    assert second_source_counts(ok[:16] + refused[:42]) == (42, 58)
    assert runner_refused_second_source(ok[:16] + refused[:42])
    # 6 Dec, shard 2: 2 published, 55 refused.
    assert runner_refused_second_source(ok[:2] + refused[:55])
    # A few stores refusing their own .js: their answer, not the runner's.
    assert not runner_refused_second_source(ok[:55] + refused[:3])
    assert not runner_refused_second_source(ok[:29] + refused[:29])  # half is not most
    # Never fewer than CLASS_WIDE_HOSTS stores.
    assert not runner_refused_second_source(refused[: CLASS_WIDE_HOSTS - 1])


def test_a_shard_refused_the_second_source_says_so_and_blames_no_store(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stores = STORES[:6]
    stores_path = tmp_path / "stores.yml"
    _stores_yml(stores_path, stores)

    async def fake(
        to_read: list[Store], cfg: RunConfig, day: Any, edge: EdgeGuard | None = None
    ) -> list[StoreFetch]:
        out = [fetched(s.id, catalog(30), RUN_AT) for s in to_read[:2]]
        return out + [kept(s.id) for s in to_read[2:]]

    monkeypatch.setattr(run_mod, "fetch_all", fake)
    shard = tmp_path / "fetch-1.json"
    data = tmp_path / "data"
    cfg = RunConfig(stores=stores_path, data=data, shard=(1, 1), fetch_out=shard, run_at=RUN_AT)
    assert run(cfg) == 0
    payload = json.loads(shard.read_text())
    assert payload["second_source"] == {"refused": True, "stores": 4, "read": 6}
    by_id = {f["store_id"]: f for f in payload["fetches"]}
    for sid in ("s2", "s3", "s4", "s5"):
        assert by_id[sid]["refused_runner"] == "second source"
        assert by_id[sid]["catalog_kept"]  # kept for the retry runner
        assert by_id[sid]["products"]
    assert by_id["s0"]["refused_runner"] is None

    # The retry runner did not finish (no retry file): nothing is published on the
    # memory, the kept catalogs leave the record, and no store's pace changes.
    cfg = RunConfig(stores=stores_path, data=data, fetch_in=[shard], run_at=RUN_AT)
    assert run(cfg) == run_mod.EXIT_PARTIAL
    rec = read_runs(data, detail=True)[-1]
    assert rec["published"] == ["s0", "s1"]
    assert rec["shards"][0]["second_source_refused"] is True
    assert rec["retry_runner"]["planned"] == {"second_source": 4, "stores": 0}
    assert rec["retry_runner"]["not_tried"] == 4
    assert rec["js_memory"] == {"stores": [], "rows": 0}
    reports = {s["store_id"]: s for s in rec["stores"]}
    assert reports["s2"]["retry"] == "not tried: the retry runner did not finish"
    assert reports["s2"]["variants"] == 0  # the kept catalog is never in the record
    assert load_pace(data).stores == {}  # their .js 429s were the runner's (INC-017)
    assert needs_alert(run_mod.EXIT_PARTIAL, rec)
    assert "refused the second source (.js) for most of its stores" in render(2, rec, None)


# -- what the retry runner is given -------------------------------------------------


def test_the_retry_plan_takes_only_what_a_refused_runner_left(tmp_path: Path) -> None:
    unread = []
    for sid in ("a1", "a2"):
        f = StoreFetch(store_id=sid, host=f"{sid}.example", observed_at=RUN_AT)
        f.reason = f"{RUNNER_REFUSED} (5 stores in a row answered 429)"
        unread.append(f)
    refused_catalog = shard_file(
        tmp_path / "fetch-1.json",
        [*unread, fetched("a3", catalog(2), RUN_AT)],
        1,
        3,
        {"runner_refused": True, "halted_reason": "run halted: the runner was refused"},
    )
    refused_js = shard_file(
        tmp_path / "fetch-2.json",
        [kept("b1"), kept("b2"), kept("b3"), fetched("b4", catalog(2), RUN_AT)],
        2,
        3,
    )
    # A store refusing its own .js on a clean runner: no retry, no memory (D-074).
    clean = shard_file(
        tmp_path / "fetch-3.json",
        [kept("c1"), *(fetched(f"c{i}", catalog(2), RUN_AT) for i in range(2, 9))],
        3,
        3,
    )
    payloads = [json.loads(p.read_text()) for p in (clean, refused_js, refused_catalog)]
    plan = plan_retry(payloads)
    assert plan.stores == ["a1", "a2"]
    assert plan.second_source == ["b1", "b2", "b3"]


# -- the retry runner ---------------------------------------------------------------


def _retry(
    handler: Any, plan: RetryPlan, firsts: dict[str, StoreFetch], stores: list[Store]
) -> tuple[dict[str, StoreFetch], EdgeGuard, list[tuple[str, str]]]:
    seen: list[tuple[str, str]] = []

    def record(request: httpx.Request) -> httpx.Response:
        seen.append((request.url.host, request.url.path))
        response: httpx.Response = handler(request)
        return response

    fake = FakeTime()
    edge = EdgeGuard(
        interval_s=3.0, jitter_s=0.0, deadline=fake.now + 38 * 60, sleep=fake.sleep,
        clock=fake.clock,
    )  # fmt: skip
    cfg = RunConfig(stores=Path("x"), data=Path("x"), polite=PoliteConfig(delay_s=4, jitter_s=0))

    async def go() -> list[StoreFetch]:
        async with httpx.AsyncClient(transport=httpx.MockTransport(record)) as client:
            return await retry_all(
                plan, firsts, {s.id: s for s in stores}, cfg, RUN_AT, edge, client=client
            )

    return {f.store_id: f for f in asyncio.run(go())}, edge, seen


def test_a_fresh_runner_recovers_the_second_source_without_rereading_the_catalog() -> None:
    stores = STORES[:4]
    firsts = {s.id: kept(s.id, shop_products()) for s in stores}
    out, edge, seen = _retry(
        shop(), RetryPlan(second_source=[s.id for s in stores]), firsts, stores
    )
    assert not edge.halted_reason
    for s in stores:
        f = out[s.id]
        assert f.status == "ok", f.reason
        assert f.retry == "recovered"
        assert f.retry_kind == "second source"
        assert [w.js for w in f.witnesses] == ["match"]
    paths = [p for _, p in seen]
    assert "/products.json" not in paths  # the catalog read earlier in the run is used
    assert paths.count("/robots.txt") == len(stores)  # robots.txt is respected anew
    assert sum(p.endswith(".js") for p in paths) == len(stores)  # one try each


def test_refused_again_the_retry_runner_stops_knocking_after_three_stores() -> None:
    stores = STORES[:8]
    firsts = {s.id: kept(s.id, shop_products()) for s in stores}
    out, _, seen = _retry(
        js_refused, RetryPlan(second_source=[s.id for s in stores]), firsts, stores
    )
    js = [h for h, p in seen if p.endswith(".js")]
    assert len(set(js)) == CLASS_WIDE_HOSTS  # then no more knocking
    assert len(js) <= CLASS_WIDE_HOSTS * WITNESS_ATTEMPTS  # retried in place, bounded
    for sid in sorted({h.split(".")[0] for h in js}):
        assert (out[sid].retry or "").startswith("refused again: no second-source check")
        assert out[sid].catalog_kept
    untried = [f for f in out.values() if not f.requests]
    assert len(untried) == len(stores) - CLASS_WIDE_HOSTS
    assert {f.retry for f in untried} == {
        "refused again: the retry runner's second source was refused too (3 stores in a row)"
    }


def test_a_refused_shard_s_stores_are_read_whole_once_on_the_retry_runner() -> None:
    stores = STORES[:3]
    out, _, seen = _retry(shop(), RetryPlan(stores=[s.id for s in stores]), {}, stores)
    assert all(f.status == "ok" and f.retry == "recovered" for f in out.values())
    assert all(f.retry_kind == "store" for f in out.values())
    # One read per store: its catalog page once, no late pass, no second round.
    assert [p for _, p in seen].count("/products.json") == len(stores)


def test_a_retry_runner_refused_for_the_catalog_blames_no_store() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text=ROBOTS_SHOPIFY)
        return httpx.Response(429, headers={"Retry-After": "60"})

    stores = STORES[:8]
    out, edge, seen = _retry(handler, RetryPlan(stores=[s.id for s in stores]), {}, stores)
    assert edge.runner_refused
    assert len({h for h, p in seen if p == "/products.json"}) <= RUNNER_REFUSED_HOSTS
    for f in out.values():
        assert (f.retry or "").startswith("refused again: ")
        assert f.refused_runner == "catalog"
        assert not f.catalog_kept  # no catalog read today: never the .js memory


def test_the_retry_runner_never_goes_faster_and_never_runs_twice(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stores_path = tmp_path / "stores.yml"
    _stores_yml(stores_path, STORES[:5])
    seen: list[float] = []
    planned: list[RetryPlan] = []

    async def fake(
        plan: RetryPlan,
        firsts: dict[str, StoreFetch],
        stores: dict[str, Store],
        cfg: RunConfig,
        run_at: datetime,
        edge: EdgeGuard,
        client: Any = None,
    ) -> list[StoreFetch]:
        seen.append(edge.current_interval_s)
        planned.append(plan)
        return []

    monkeypatch.setattr(run_mod, "retry_all", fake)
    shard = shard_file(
        tmp_path / "fetch-1.json",
        [kept(f"s{i}") for i in range(4)] + [fetched("s4", catalog(2), RUN_AT)],
        edge={"final_interval_s": 4.5},
    )
    earlier = retry_file(tmp_path / "fetch-retry-old.json", [kept("s0")])
    out = tmp_path / "fetch-retry.json"

    def go(*files: Path) -> dict[str, Any]:
        cfg = RunConfig(
            stores=stores_path, data=tmp_path / "data", retry=True, fetch_in=list(files),
            fetch_out=out, run_at=RUN_AT,
        )  # fmt: skip
        assert run(cfg) == 0
        payload: dict[str, Any] = json.loads(out.read_text())
        return payload

    payload = go(shard, earlier)
    # The shards' run-wide pace (4.5 s) carries over: never faster than they went.
    assert seen == [4.5]
    # A retry file is never planned from: one try per store per run, no third runner.
    assert planned[0].second_source == ["s0", "s1", "s2", "s3"]
    assert payload["retry"] is True
    assert payload["planned"]["second_source"] == ["s0", "s1", "s2", "s3"]

    # Nothing to retry: no request at all.
    clean = shard_file(tmp_path / "fetch-2.json", [fetched("s4", catalog(2), RUN_AT)])
    assert go(clean)["why"] == "nothing to retry"
    # The breaker tripped in a shard: it holds for the retry runner too (D-033).
    tripped = shard_file(
        tmp_path / "fetch-3.json",
        [kept(f"s{i}") for i in range(4)],
        edge={"halted_reason": "run halted: 4 stores answered challenge pages within 120s"},
    )
    payload = go(tripped)
    assert len(seen) == 1  # retry_all was not called again
    assert payload["why"].startswith("not tried: halted in an earlier shard")
    assert all(f["requests"] == 0 for f in payload["fetches"])


# -- the .js memory -----------------------------------------------------------------


def _history(data: Path, stores_path: Path, ids: list[str]) -> None:
    """Day 1 (6 Dec): every store published with its .js match, which the run keeps in
    data/currency.json (js_checks, D-070); US-dollar proofs of 4 Dec."""
    cfg = RunConfig(stores=stores_path, data=data)
    run_mod.process(cfg, [fetched(i, catalog(30), DAY1) for i in ids], DAY1, time.monotonic())
    state = load_currency(data)
    assert set(state.js) == set(ids)  # written by the run, not by hand
    state.stores = {
        i: Proof(proven_at="2026-12-04T06:17:15Z", currencies=["USD"], host=f"{i}.example")
        for i in ids
        if i != "s5"  # s5 has no US-dollar proof
    }
    save_currency(data, state, DAY1)


def _refused_again(store_id: str, sent: bool) -> StoreFetch:
    """The retry runner's answer for a refused second source."""
    if sent:
        f = kept(store_id)
        f.reason = f"{WITNESS_THROTTLED} (product .js, http 429)"
        f.retry = f"refused again: {f.reason}"
        f.witness_deferred = None
        return f
    f = StoreFetch(store_id=store_id, host=f"{store_id}.example", observed_at=RUN_AT)
    f.retry = "refused again: the retry runner's second source was refused too (3 stores in a row)"
    return f


def test_refused_twice_a_store_stands_on_its_js_match_of_the_last_7_days(
    tmp_path: Path,
) -> None:
    stores = STORES[:7]
    stores_path = tmp_path / "stores.yml"
    _stores_yml(stores_path, stores)
    data = tmp_path / "data"
    _history(data, stores_path, ["s0", "s1", "s2", "s3", "s4", "s5"])  # s6: never matched
    firsts = [fetched("s0", catalog(30), RUN_AT)] + [kept(f"s{i}") for i in range(1, 7)]
    firsts[4].currency_signal = "prices moved on 30 of 30 variants"  # s4
    for f in firsts[1:]:
        f.refused_runner = "second source"
    shard = shard_file(tmp_path / "fetch-1.json", firsts)
    recovered = fetched("s1", catalog(30), RUN_AT)
    recovered.retry, recovered.requests = "recovered", 3
    answers = [
        recovered,
        _refused_again("s2", sent=True),
        _refused_again("s3", sent=False),
        _refused_again("s4", sent=False),
        _refused_again("s5", sent=False),
        _refused_again("s6", sent=False),
    ]
    retry = retry_file(tmp_path / "fetch-retry.json", answers)
    cfg = RunConfig(stores=stores_path, data=data, fetch_in=[shard, retry], run_at=RUN_AT)
    assert run(cfg) == run_mod.EXIT_PARTIAL
    rec = read_runs(data, detail=True)[-1]

    # s2 and s3: refused on both runners, a .js match of 6 Dec, the catalog read today,
    # a valid proof: published, said with the date of the match.
    assert rec["published"] == ["s0", "s1", "s2", "s3"]
    day1 = DAY1.strftime("%Y%m%dT%H%M%SZ")
    assert rec["js_memory"] == {
        "stores": [
            {"store_id": "s2", "js_match_on": "2026-12-06", "run_id": day1, "rows": 30,
             "published": True},
            {"store_id": "s3", "js_match_on": "2026-12-06", "run_id": day1, "rows": 30,
             "published": True},
        ],
        "rows": 60,
    }  # fmt: skip
    reports = {s["store_id"]: s for s in rec["stores"]}
    assert reports["s2"]["js_memory"] == "2026-12-06"
    assert reports["s2"]["currency_check"].startswith("proven 2026-12-04")
    assert reports["s2"]["witnesses"] == []  # no .js match of its own today
    assert reports["s1"]["js_memory"] is None  # recovered on the retry runner
    # s4 (a change signal), s5 (no proof) and s6 (no match): not updated, as today.
    not_updated = {s["store_id"]: s for s in rec["stores_not_updated"]}
    assert set(not_updated) == {"s4", "s5", "s6"}
    assert not_updated["s4"]["last_ok_at"] == iso(DAY1)
    assert not_updated["s6"]["last_ok_at"] is None
    assert rec["retry_runner"]["planned"] == {"second_source": 6, "stores": 0}
    assert rec["retry_runner"]["recovered"] == 1
    assert rec["retry_runner"]["refused_again"] == 5
    # The retry runner's own requests only (s1 and s2 sent 3 each), the first runner's
    # stay with the shard; both are in the run's total.
    assert rec["retry_runner"]["requests"] == 6
    assert rec["retry_runner"]["ran"] is True
    assert reports["s2"]["requests"] == 6
    # Their pace did not change: the refusals were the runners'.
    assert load_pace(data).stores == {}

    # Every surface says which stores and rows used it.
    status = build_status(read_runs(data), RUN_AT)
    assert status["last_run"]["js_memory"] == {
        "stores": [
            {"store_id": "s2", "js_match_on": "2026-12-06", "rows": 30},
            {"store_id": "s3", "js_match_on": "2026-12-06", "rows": 30},
        ],
        "rows": 60,
    }
    assert status["last_run"]["retry_runner"]["recovered"] == 1
    feed = build_feed(read_runs(data), status, RUN_AT, stores_path)
    assert feed is not None
    assert feed["last_run"]["js_memory"] == {
        "stores": 2,
        "rows": 60,
        "match_dates": {"2026-12-06": 2},
    }
    assert "s2" not in json.dumps(feed["last_run"])  # the feed never names a store
    text = render_md(
        ROOT / "templates" / "README.md.j2",
        context(data, stores_path, ROOT / "config" / "public.yml", RUN_AT),
    )
    assert "The `.js` check of S2 (match of 6 Dec 2026), S3 (match of 6 Dec 2026)" in text
    assert "(60 rows)" in text
    assert "60 of them from 2 stores checked against an earlier .js match" in text
    site = build(data, stores_path, tmp_path / "site", RUN_AT).read_text()
    assert "updated · .js match of 6 Dec" in site
    assert "60 on an earlier .js match" in site
    alert = render(run_mod.EXIT_PARTIAL, rec, None)
    assert "- `.js` memory `s2`: published on its `.js` match of 2026-12-06" in alert


def test_the_memory_never_skips_the_retry_and_never_skips_the_checks(tmp_path: Path) -> None:
    stores = STORES[:3]
    stores_path = tmp_path / "stores.yml"
    _stores_yml(stores_path, stores)
    data = tmp_path / "data"
    _history(data, stores_path, ["s0", "s1", "s2"])
    # s0 and s1 refused their second source; s1's catalog fell from 30 to 10 rows.
    s0 = kept("s0")
    s1 = kept("s1", catalog(10))
    shard = shard_file(tmp_path / "fetch-1.json", [s0, s1, fetched("s2", catalog(30), RUN_AT)])
    payload = json.loads(shard.read_text())
    # A runner not refused for most of its stores: each refusal is that store's answer,
    # nothing goes to the retry runner, and a stray answer for it is not used either.
    payload["second_source"] = {"refused": False, "stores": 2, "read": 3}
    shard.write_text(json.dumps(payload))
    assert not plan_retry([payload])
    retry = retry_file(tmp_path / "fetch-retry.json", [_refused_again("s1", sent=False)])
    cfg = RunConfig(stores=stores_path, data=data, fetch_in=[shard, retry], run_at=RUN_AT)
    run(cfg)
    rec = read_runs(data, detail=True)[-1]
    assert rec["js_memory"]["stores"] == []  # no retry happened: no memory (D-074)
    assert rec["published"] == ["s2"]
    assert rec["retry_runner"]["planned"] == {"second_source": 0, "stores": 0}

    # Given to the retry runner and refused again: the memory may stand in, and the
    # store check still runs on today's catalog: a 30 to 10 drop holds s1.
    payload["second_source"] = {"refused": True, "stores": 2, "read": 3}
    shard.write_text(json.dumps(payload))
    assert plan_retry([payload]).second_source == ["s0", "s1"]
    data2 = tmp_path / "data2"
    _history(data2, stores_path, ["s0", "s1", "s2"])
    retry = retry_file(
        tmp_path / "fetch-retry.json",
        [_refused_again("s0", sent=False), _refused_again("s1", sent=False)],
    )
    cfg = RunConfig(stores=stores_path, data=data2, fetch_in=[shard, retry], run_at=RUN_AT)
    run(cfg)
    rec = read_runs(data2, detail=True)[-1]
    by_id = {m["store_id"]: m for m in rec["js_memory"]["stores"]}
    assert by_id["s1"]["published"] is False
    assert by_id["s1"]["rows"] == 0
    assert "s1" in rec["guard"]["held_stores"]
    assert by_id["s0"]["published"] is True
    assert rec["js_memory"]["rows"] == 30
    status = build_status(read_runs(data2), RUN_AT)
    assert [m["store_id"] for m in status["last_run"]["js_memory"]["stores"]] == ["s0"]


def test_a_match_counts_for_7_days_and_never_renews_itself() -> None:
    old = JsCheck(checked_at="2026-11-30T06:17:00Z", result="match", handle="h", run_id="r")
    state = CurrencyState(js={"a": old})
    # 30 Nov is 7 days before 7 Dec: still in.
    assert JS_MEMORY_DAYS == 7
    assert state.js_valid("a", RUN_AT.date()) == "2026-11-30"
    # A store published on the memory compared no .js of its own: its check stays the
    # one of 30 Nov, so the memory ends on 8 Dec.
    memory = fetched("a", catalog(3), DAY1)
    memory.witnesses, memory.js_memory = [], "2026-11-30"
    update_currency(state, [memory], DAY1)
    assert state.js["a"] == old
    assert state.js_valid("a", datetime(2026, 12, 8, tzinfo=UTC).date()) is None


def test_the_words_come_from_the_fields() -> None:
    facts = Facts(
        now=RUN_AT,
        stores=[],
        status={},
        run={"started_at": iso(RUN_AT)},
        snapshot_rows=1000,
        stores_published=110,
        stores_covered=116,
        rows_published=900,
        rows_carried=100,
        memory_rows=250,
        memory_stores=5,
    )
    assert facts.live_text == (
        "1,000 prices live; 900 of them read by the run of 7 December 2026 from 110 of 116 "
        "stores (250 of them from 5 stores checked against an earlier .js match), 100 kept "
        "from earlier runs"
    )
    assert _memory_tag({"js_match_on": "2026-12-05"}) == "updated · .js match of 5 Dec"


def test_refused_at_robots_txt_the_retry_keeps_the_day_s_catalog(tmp_path: Path) -> None:
    """A second-source retry refused before its .js (robots.txt answered 429) is refused
    again like any other: the catalog read earlier in the run stays for the memory."""
    first = kept("s1")
    second = StoreFetch(store_id="s1", host="s1.example", observed_at=RUN_AT)
    second.reason = "robots.txt unreachable: retries exhausted: http 429"
    second.requests, second.retry = 2, f"refused again: {second.reason}"
    out = run_mod.with_retry(first, second, "second source")
    assert out.catalog_kept
    assert out.products == first.products
    assert out.requests == first.requests + 2  # both runners' requests stay counted
    blocked = StoreFetch(store_id="s1", host="s1.example", observed_at=RUN_AT)
    blocked.reason, blocked.requests = "blocked: http 403", 1
    blocked.retry = f"failed: {blocked.reason}"
    out = run_mod.with_retry(kept("s1"), blocked, "second source")
    assert not out.catalog_kept  # a block is no refusal: never the memory


def test_a_retry_file_never_counts_as_an_earlier_shard(tmp_path: Path) -> None:
    """A re-run shard job downloads every fetch-* file of the run, the retry's too."""
    shard = shard_file(tmp_path / "fetch-1.json", [], edge={"final_interval_s": 4.5})
    retry = retry_file(tmp_path / "fetch-retry.json", [])
    payload = json.loads(retry.read_text())
    payload["edge"]["halted_reason"] = "run halted: the runner was refused (5 stores)"
    retry.write_text(json.dumps(payload))
    assert run_mod.carried_edge([shard, retry], RUN_AT) == (4.5, None)


def test_a_record_of_f1_jsmem_counts_is_read_without_a_store(tmp_path: Path) -> None:
    # F1-JSMEM (D-070) wrote js_memory as a count. Should a run of it be on main before
    # this branch, its record names no store: every surface reads it as no memory.
    from pricemon.outputs import js_memory_of, js_memory_stores

    record = {
        "run_id": "20261207T061730Z",
        "started_at": iso(RUN_AT),
        "status": "partial",
        "js_memory": 3,
        "stores": [],
    }
    assert js_memory_stores(record) == []
    assert js_memory_of(record) == {"stores": [], "rows": 0}
    assert "`.js` memory" not in render(run_mod.EXIT_PARTIAL, record, None)
