"""D-070 (review R-07): the .js memory. When today's product .js answers 429, the
store's exact .js match of the last 7 days stands in, named with its date; only with a
valid US-dollar proof and no change signal, so never weaker than the page rule. A
mismatch replaces a match; a store with no recent match fails as before."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx

from pricemon.currency import (
    JS_KEY,
    JS_MEMORY_DAYS,
    CurrencyState,
    JsCheck,
    Proof,
    load_currency,
    save_currency,
    update_currency,
)
from pricemon.fetch import WITNESS_THROTTLED, CurrencyPlan, StoreFetch, fetch_store
from pricemon.outputs import store_summary
from pricemon.polite import EdgeGuard, PoliteConfig
from pricemon.retire import _drop_pace
from tests.fakes import session_for
from tests.test_fetch import DAY, STORE, shop
from tests.test_outputs import catalog, fetched

PROOF = "2026-11-02"


def js_429(inner: Callable[[httpx.Request], httpx.Response]) -> object:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith(".js"):
            return httpx.Response(429, headers={"Retry-After": "60"})
        return inner(request)

    return handler


def run(
    handler: object, plan: CurrencyPlan | None, *, defer: bool = False
) -> tuple[StoreFetch, list[str]]:
    session, fake, seen = session_for(
        handler,  # type: ignore[arg-type]
        base_url=STORE.base_url,
        config=PoliteConfig(delay_s=1, jitter_s=0, max_attempts=2),
    )
    # The daily run's rules: a 429 is this store's answer.
    session.edge = EdgeGuard(
        interval_s=0.0, jitter_s=0.0, store_scoped=True, sleep=fake.sleep, clock=fake.clock
    )
    session.defer_witness = defer
    out = asyncio.run(fetch_store(session, STORE, DAY, plan))
    return out, [r.url.path for r in seen]


def pages(paths: list[str]) -> int:
    return sum(p.startswith("/products/") and not p.endswith(".js") for p in paths)


# -- in fetch_store -----------------------------------------------------------------
def test_a_refused_js_uses_a_recent_match_and_asks_nothing_more() -> None:
    plan = CurrencyPlan(proof=PROOF, proof_host="shop.example", js_checked="2026-11-03")
    out, paths = run(js_429(shop()), plan)
    assert out.status == "ok", out.reason
    assert out.js_memory == "2026-11-03"
    assert out.witnesses == []  # nothing compared today
    assert out.currency_check == f"proven {PROOF}"
    assert pages(paths) == 0
    assert out.report()["js_memory"] == "2026-11-03"
    assert out.products  # the catalog read today is published


def test_a_deferred_js_uses_the_memory_at_once_with_one_request() -> None:
    plan = CurrencyPlan(proof=PROOF, proof_host="shop.example", js_checked="2026-11-03")
    out, paths = run(js_429(shop()), plan, defer=True)
    assert out.status == "ok", out.reason
    assert not out.witness_pending
    assert sum(p.endswith(".js") for p in paths) == 1  # no retry, no deferral


def test_a_due_re_proof_is_not_asked_when_the_js_was_refused() -> None:
    plan = CurrencyPlan(
        due="weekly re-proof", proof=PROOF, proof_host="shop.example", js_checked="2026-11-03"
    )
    out, paths = run(js_429(shop()), plan)
    assert out.status == "ok", out.reason
    assert out.currency_check == (
        f"proven {PROOF}; re-proof due (weekly re-proof) not done: product .js rate-limited"
    )
    assert pages(paths) == 0


def test_no_recent_match_fails_as_before() -> None:
    out, _ = run(js_429(shop()), CurrencyPlan(proof=PROOF, proof_host="shop.example"))
    assert out.status == "failed"
    assert out.reason is not None
    assert out.reason.startswith(WITNESS_THROTTLED)
    assert out.js_memory is None
    assert out.products == []


def test_no_valid_currency_proof_means_no_memory() -> None:
    out, _ = run(js_429(shop()), CurrencyPlan(due="never proven", js_checked="2026-11-03"))
    assert out.status == "failed"
    assert out.js_memory is None
    assert out.products == []


def test_a_change_signal_means_no_memory() -> None:
    plan = CurrencyPlan(proof=PROOF, proof_host="old-shop.example", js_checked="2026-11-03")
    out, _ = run(js_429(shop()), plan)
    assert out.currency_signal == "host changed from old-shop.example to shop.example"
    assert out.status == "failed"
    assert out.js_memory is None


def test_a_js_read_today_never_uses_the_memory() -> None:
    plan = CurrencyPlan(proof=PROOF, proof_host="shop.example", js_checked="2026-11-03")
    out, _ = run(shop(), plan)
    assert out.status == "ok", out.reason
    assert out.js_memory is None
    assert [w.js for w in out.witnesses] == ["match"]


def test_recon_style_callers_without_a_plan_never_use_it() -> None:
    out, _ = run(js_429(shop()), None)
    assert out.status == "failed"
    assert out.js_memory is None


# -- the memory -------------------------------------------------------------------------
def _check(day: date, result: str = "match") -> JsCheck:
    return JsCheck(checked_at=f"{day.isoformat()}T06:17:00Z", result=result, handle="h")


def test_a_match_is_valid_for_seven_days_and_a_mismatch_never() -> None:
    d = date(2026, 12, 7)
    state = CurrencyState(js={"a": _check(d)})
    assert state.js_valid("a", d) == "2026-12-07"
    assert state.js_valid("a", d + timedelta(days=JS_MEMORY_DAYS)) == "2026-12-07"
    assert state.js_valid("a", d + timedelta(days=JS_MEMORY_DAYS + 1)) is None
    assert state.js_valid("a", d - timedelta(days=1)) is None  # from the future: unusable
    assert state.js_valid("b", d) is None
    state.js["a"] = _check(d, "mismatch")
    assert state.js_valid("a", d) is None
    state.js["a"] = _check(d)
    assert state.plan("a", d).js_checked == "2026-12-07"


def test_each_run_records_its_js_results_and_keeps_the_rest() -> None:
    at = datetime(2026, 12, 7, 6, 17, tzinfo=UTC)
    old = _check(date(2026, 12, 5))
    state = CurrencyState(js={"c": old, "d": old})
    match = fetched("a", catalog(2), at)
    bad = fetched("b", catalog(2), at)
    bad.witnesses[0].js = "mismatch"
    refused = fetched("c", catalog(2), at)
    refused.witnesses = []
    refused.js_memory = "2026-12-05"
    update_currency(state, [match, bad, refused], at)
    assert state.js["a"].result == "match"
    assert state.js["a"].checked_at == "2026-12-07T06:17:00Z"
    assert state.js["b"].result == "mismatch"
    assert state.js["c"] == old  # refused today: the last check stays
    assert state.js["d"] == old


def test_the_memory_round_trips_and_seeds_once_from_the_run_log(tmp_path: Path) -> None:
    at = datetime(2026, 12, 7, 6, 17, tzinfo=UTC)
    proof = Proof(proven_at="2026-12-01T06:17:00Z", currencies=["USD"], host="a.example")
    state = CurrencyState({"a": proof}, {"a": _check(date(2026, 12, 6))})
    save_currency(tmp_path, state, at)
    assert load_currency(tmp_path) == state
    # A file from before D-070: the .js memory comes from the run log.
    raw = json.loads((tmp_path / "currency.json").read_text())
    del raw[JS_KEY]
    (tmp_path / "currency.json").write_text(json.dumps(raw))
    reports = [
        {"store_id": "a", "witnesses": [{"js": "match", "handle": "x"}]},
        {"store_id": "b", "witnesses": [{"js": "missing", "handle": "y"}]},
    ]
    later = [
        {"store_id": "a", "witnesses": [{"js": "mismatch", "handle": "z"}]},
        {"store_id": "c", "witnesses": [{"js": "match", "handle": "w"}]},
    ]
    runs = [
        {"run_id": "r1", "started_at": "2026-12-05T06:17:00Z", "status": "ok", "stores": reports},
        {"run_id": "r2", "started_at": "2026-12-06T06:17:00Z", "status": "held", "stores": later},
    ]
    (tmp_path / "runs.jsonl").write_text("".join(json.dumps(r) + "\n" for r in runs))
    seeded = load_currency(tmp_path)
    assert seeded.stores == {"a": proof}
    assert seeded.js["a"].result == "mismatch"  # the latest check wins
    assert seeded.js["c"].checked_at == "2026-12-06T06:17:00Z"
    assert "b" not in seeded.js  # no .js compared
    # Once the key is written, an empty memory stays empty (no re-seed).
    save_currency(tmp_path, CurrencyState({"a": proof}), at)
    assert load_currency(tmp_path).js == {}


def test_the_run_summary_counts_stores_published_on_the_memory() -> None:
    run_record = {
        "stores": [
            {"store_id": "a", "status": "ok", "js_memory": "2026-12-05", "witnesses": []},
            {"store_id": "b", "status": "ok", "js_memory": None, "witnesses": [{"js": "match"}]},
            {"store_id": "c", "status": "failed", "js_memory": "2026-12-05", "witnesses": []},
        ]
    }
    summary = store_summary(run_record)
    assert summary["js_reused"] == 1
    assert (summary["js_checked"], summary["js_match"]) == (1, 1)


def test_retiring_a_store_drops_its_js_memory(tmp_path: Path) -> None:
    at = datetime(2026, 12, 7, 6, 17, tzinfo=UTC)
    save_currency(tmp_path, CurrencyState(js={"a": _check(date(2026, 12, 6))}), at)
    assert _drop_pace(tmp_path, "a", "currency.json") == tmp_path / "currency.json"
    assert load_currency(tmp_path).js == {}
    assert _drop_pace(tmp_path, "a", "currency.json") is None


def test_a_run_records_the_count_and_writes_the_memory(tmp_path: Path) -> None:
    import time

    from pricemon.run import RunConfig, process

    at = datetime(2026, 12, 7, 6, 17, tzinfo=UTC)
    cfg = RunConfig(stores=tmp_path / "stores.yml", data=tmp_path / "data")
    remembered = fetched("b", catalog(3), at)
    remembered.witnesses = []
    remembered.js_memory = "2026-12-05"
    _, rec = process(cfg, [fetched("a", catalog(3), at), remembered], at, time.monotonic())
    assert rec["js_memory"] == 1
    assert store_summary(rec)["js_reused"] == 1
    saved = load_currency(cfg.data)
    assert saved.js["a"].result == "match"
    assert "b" not in saved.js  # refused today: no new check
