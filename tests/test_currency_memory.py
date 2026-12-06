"""D-060: the US-dollar proof memory. A store's product page is read when its proof is
due (never proven, weekly on its own weekday, expired after 7 days) or a change signal
says the stored proof cannot be used (another host, most prices moved at once). Never
weaker than before: a store without a valid proof is held, a page in another currency
holds it, and every page read updates the memory."""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx
import pytest

import pricemon.fetch as fetch_mod
from pricemon.currency import (
    PROOF_DAYS,
    CurrencyState,
    Proof,
    last_slot_day,
    load_currency,
    load_prev_prices,
    save_currency,
    seed_from_runs,
    slot_weekday,
    update_currency,
)
from pricemon.fetch import CurrencyPlan, StoreFetch, fetch_store, price_moves
from pricemon.polite import EdgeGuard, PoliteConfig
from pricemon.run import RunConfig, process
from tests.fakes import FakeTime, session_for
from tests.test_fetch import DAY, STORE, shop
from tests.test_outputs import catalog, fetched

PROVEN = Proof(proven_at="2026-11-02T06:17:00Z", currencies=["USD"], host="shop.example")


def run(
    handler: httpx.MockTransport | object,
    plan: CurrencyPlan | None,
    *,
    scoped: bool = False,
) -> tuple[StoreFetch, list[str]]:
    session, fake, seen = session_for(
        handler,  # type: ignore[arg-type]
        base_url=STORE.base_url,
        config=PoliteConfig(delay_s=1, jitter_s=0, max_attempts=2),
    )
    if scoped:  # the daily run's rules: a page 429 is this store's, retried in place
        session.edge = EdgeGuard(
            interval_s=0.0, jitter_s=0.0, store_scoped=True, sleep=fake.sleep, clock=fake.clock
        )
        session.defer_witness = False
    out = asyncio.run(fetch_store(session, STORE, DAY, plan))
    return out, [r.url.path for r in seen]


def no_currency(path: str, body: str) -> str:
    if path.startswith("/products/") and not path.endswith(".js"):
        return body.replace('"priceCurrency"', '"x"').replace("Shopify.currency", "x")
    return body


def page_429(inner: Callable[[httpx.Request], httpx.Response]) -> object:
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.startswith("/products/") and not path.endswith(".js"):
            return httpx.Response(429, headers={"Retry-After": "60"})
        return inner(request)

    return handler


# -- the plan in fetch_store ---------------------------------------------------------
def test_a_valid_proof_needs_no_product_page() -> None:
    out, paths = run(shop(), CurrencyPlan(due=None, proof="2026-11-02", proof_host="shop.example"))
    assert out.status == "ok", out.reason
    assert out.currency_check == "proven 2026-11-02"
    assert [w.page for w in out.witnesses] == ["not due"]
    assert not any(p.startswith("/products/") and not p.endswith(".js") for p in paths)
    assert sum(p.endswith(".js") for p in paths) == 1  # the .js cross-check stays daily


def test_a_due_proof_reads_the_page_and_proves_today() -> None:
    out, paths = run(shop(), CurrencyPlan(due="weekly re-proof", proof="2026-11-02"))
    assert out.status == "ok", out.reason
    assert out.currency_check == "proven today"
    assert out.currencies == {"USD"}
    assert any(p.startswith("/products/") and not p.endswith(".js") for p in paths)


def test_a_refused_re_proof_keeps_a_valid_proof_and_says_so() -> None:
    plan = CurrencyPlan(due="weekly re-proof", proof="2026-11-02", proof_host="shop.example")
    out, _ = run(page_429(shop()), plan, scoped=True)
    assert out.status == "ok", out.reason
    assert out.currency_check == (
        "proven 2026-11-02; re-proof due (weekly re-proof) not done: product page rate-limited"
    )
    assert out.witnesses[0].page == "rate-limited"


def test_never_proven_and_refused_publishes_nothing() -> None:
    out, _ = run(page_429(shop()), CurrencyPlan(due="never proven"), scoped=True)
    assert out.status == "failed"
    assert out.reason is not None
    assert out.reason.startswith("no second-source check: product pages rate-limited")
    # The catalog stays with the result, unpublished, for the retry runner (D-073); the
    # process step drops it when the store is not published.
    assert not out.complete
    assert out.catalog_kept


def test_an_expired_proof_and_a_page_without_currency_hold_the_store() -> None:
    out, _ = run(shop(no_currency), CurrencyPlan(due="proof of 2026-10-20 expired"))
    assert out.status == "held"
    assert out.reason == (
        "currency not proven: proof of 2026-10-20 expired; the product page shows no currency"
    )
    assert out.currency_check == "not proven"
    assert out.products == []


def test_a_new_host_is_a_change_signal_that_reads_the_page() -> None:
    plan = CurrencyPlan(due=None, proof="2026-11-02", proof_host="old-shop.example")
    out, paths = run(shop(), plan)
    assert out.currency_signal == "host changed from old-shop.example to shop.example"
    assert out.currency_check == "proven today"
    assert any(p.startswith("/products/") and not p.endswith(".js") for p in paths)
    # A signal and no currency on the page: the old proof is not used (never weaker).
    out, _ = run(shop(no_currency), plan)
    assert out.status == "held"
    assert out.reason is not None
    assert out.reason.startswith(
        "currency not proven: host changed from old-shop.example to shop.example"
    )


def test_most_prices_moving_at_once_is_a_change_signal(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fetch_mod, "SHIFT_MIN", 3)
    prev = {70000000000: 2800, 70000000001: 2800, 70000000010: 999, 70000000020: 9999}
    plan = CurrencyPlan(due=None, proof="2026-11-02", proof_host="shop.example", prev_prices=prev)
    out, _ = run(shop(), plan)
    assert out.currency_signal == "prices moved on 2 of 4 variants"
    assert out.currency_check == "proven today"
    # One price moved of four: no signal, the stored proof stands.
    prev[70000000010] = 1800
    out, _ = run(shop(), plan)
    assert out.currency_signal is None
    assert out.currency_check == "proven 2026-11-02"


def test_price_moves_counts_only_matched_variants() -> None:
    products = [{"variants": [{"id": 1, "price": "10.00"}, {"id": 2, "price": "5.00"}]}]
    assert price_moves(products, {1: 1000, 3: 50}) == (0, 1)
    assert price_moves(products, {1: 900, 2: 500}) == (1, 2)


# -- the memory ------------------------------------------------------------------------
def test_every_store_has_one_stable_weekday() -> None:
    ids = [f"store-{i}" for i in range(140)]
    days = [slot_weekday(i) for i in ids]
    assert days == [slot_weekday(i) for i in ids]
    assert set(days) == set(range(7))
    assert max(days.count(d) for d in range(7)) < 2 * len(ids) / 7  # spread over the week
    d = date(2026, 12, 7)
    for i in ids[:20]:
        slot = last_slot_day(i, d)
        assert 0 <= (d - slot).days < 7
        assert slot.weekday() == slot_weekday(i)


def test_due_valid_and_expired() -> None:
    sid = "a"
    state = CurrencyState()
    day = date(2026, 12, 7)
    assert state.due(sid, day) == "never proven"
    assert state.plan(sid, day).proof is None
    slot = last_slot_day(sid, day)
    state.stores[sid] = Proof(proven_at=f"{slot.isoformat()}T06:17:00Z", currencies=["USD"])
    assert state.due(sid, slot) is None
    assert state.due(sid, slot + timedelta(days=6)) is None
    assert state.due(sid, slot + timedelta(days=7)) == "weekly re-proof"
    assert state.valid(sid, slot + timedelta(days=PROOF_DAYS)) is not None
    later = slot + timedelta(days=PROOF_DAYS + 1)
    assert state.valid(sid, later) is None
    assert state.due(sid, later) == f"proof of {slot.isoformat()} expired"
    state.stores[sid] = Proof(proven_at=f"{slot.isoformat()}T06:17:00Z", currencies=["CAD"])
    assert state.valid(sid, slot) is None
    assert state.due(sid, slot) == "last page showed CAD"


def test_page_readings_update_the_memory_and_nothing_else_does() -> None:
    state = CurrencyState({"b": PROVEN, "c": PROVEN})
    at = datetime(2026, 12, 7, 6, 17, tzinfo=UTC)
    read = fetched("a", catalog(2), at)  # its page showed USD
    cad = fetched("b", catalog(2), at, currency="CAD")
    not_read = fetched("c", catalog(2), at)
    not_read.witnesses[0].currencies = []  # proof not due: no page
    update_currency(state, [read, cad, not_read], at)
    assert state.stores["a"].currencies == ["USD"]
    assert state.stores["a"].proven_at == "2026-12-07T06:17:00Z"
    assert state.stores["b"].currencies == ["CAD"]  # due again on the next run
    assert state.stores["c"] == PROVEN


def test_seed_takes_the_latest_published_usd_page_per_store() -> None:
    def store(sid: str, status: str, cur: list[str]) -> dict[str, object]:
        return {
            "store_id": sid,
            "host": f"{sid}.example",
            "status": status,
            "currencies": cur,
            "witnesses": [{"handle": "h", "currencies": cur}],
        }

    runs = [
        {"run_id": "1", "started_at": "2026-12-01T06:17:00Z", "status": "ok",
         "stores": [store("a", "ok", ["USD"]), store("b", "ok", ["USD"])]},
        {"run_id": "2", "started_at": "2026-12-02T06:17:00Z", "status": "held",
         "stores": [store("a", "ok", ["USD"])]},
        {"run_id": "3", "started_at": "2026-12-03T06:17:00Z", "status": "partial",
         "stores": [store("a", "failed", []), store("b", "ok", ["EUR"])]},
    ]  # fmt: skip
    state = seed_from_runs(runs)
    assert state.stores["a"].proven_at == "2026-12-01T06:17:00Z"  # not the held run
    assert state.stores["b"].proven_at == "2026-12-01T06:17:00Z"  # never a non-USD page
    assert state.stores["a"].host == "a.example"


def test_memory_and_snapshot_files_round_trip(tmp_path: Path) -> None:
    state = CurrencyState({"a": PROVEN})
    save_currency(tmp_path, state, datetime(2026, 12, 7, tzinfo=UTC))
    assert load_currency(tmp_path) == state
    (tmp_path / "currency.json").write_text("not json")
    assert load_currency(tmp_path) == CurrencyState()  # every page is read then
    snap = tmp_path / "snapshot.csv"
    snap.write_text("store_id,variant_id,price_cents\na,1,500\na,x,1\nb,2,700\n")
    assert load_prev_prices(snap) == {"a": {1: 500}, "b": {2: 700}}
    assert load_prev_prices(tmp_path / "missing.csv") == {}


def test_process_writes_the_memory_for_the_next_run(tmp_path: Path) -> None:
    cfg = RunConfig(stores=tmp_path / "stores.yml", data=tmp_path / "data")
    at = datetime(2026, 12, 7, 6, 17, tzinfo=UTC)
    f = fetched("a", catalog(3), at)
    f.currency_check = "proven today"
    _, rec = process(cfg, [f], at, time.monotonic())
    saved = json.loads((cfg.data / "currency.json").read_text())
    assert saved["stores"]["a"]["currencies"] == ["USD"]
    assert rec["currency"] == {"proven_today": 1, "proof_reused": 0, "not_proven": 0, "signals": 0}
    plan = load_currency(cfg.data).plan("a", at.date() + timedelta(days=1))
    assert (plan.due, plan.proof) == (None, "2026-12-07")


def test_the_daily_fetch_uses_the_memory(tmp_path: Path) -> None:
    """fetch_all with a memory: a proven store reads no product page."""
    from pricemon.run import currency_plans, fetch_all

    proven = CurrencyState(
        {STORE.id: Proof(f"{DAY.isoformat()}T06:17:00Z", ["USD"], "shop.example")}
    )
    cfg = RunConfig(stores=Path("x"), data=Path("x"), polite=PoliteConfig(delay_s=1, jitter_s=0))
    cfg.currency = proven
    assert currency_plans(cfg, [STORE], DAY)[STORE.id].due is None
    fake = FakeTime()
    edge = EdgeGuard(interval_s=0.0, jitter_s=0.0, sleep=fake.sleep, clock=fake.clock)
    seen: list[str] = []
    base = shop()

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path)
        return base(request)

    async def go() -> list[StoreFetch]:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await fetch_all([STORE], cfg, DAY, edge, client=client)

    (out,) = asyncio.run(go())
    assert out.status == "ok", out.reason
    assert out.currency_check == f"proven {DAY.isoformat()}"
    assert [p for p in seen if p.startswith("/products/")] == [
        f"/products/{out.witnesses[0].handle}.js"
    ]
