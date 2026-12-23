"""INC-019 (storm-1223): a catalog priced for another visitor was published as dollars.

In the storm a shop's /products.json and product .js answered this visitor with converted
prices for a day, while its product page still showed its US-dollar prices at rate 1. The
page said USD, so the store was "proven today" and all its rows were published with the
converted amounts, with a price change on every row.

Now the page proves nothing on such a day: when the catalog's prices moved together and a
page that showed the catalog's prices at its last reading shows none of them, the store is
held and keeps its last good rows. A shop whose page never shows the catalog's prices (a
discount app, recorded on the daily list) and a real sale that the page shows too publish
as before."""

from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime, timedelta

import httpx

from pricemon.battle.fakeshop import FakeShops, ShopSpec, VirtualClock
from pricemon.currency import CurrencyState, update_currency
from pricemon.fetch import MOVED_AWAY, StoreFetch, fetch_store, page_shows_none
from pricemon.polite import PoliteConfig, StoreSession
from pricemon.stores import Store
from pricemon.witness import price_to_cents

DAY = date(2027, 1, 4)


def _read(spec: ShopSpec, state: CurrencyState, day: date, prev: dict[int, int]) -> StoreFetch:
    clock = VirtualClock()
    client = httpx.AsyncClient(transport=httpx.MockTransport(FakeShops([spec])))
    session = StoreSession(
        client=client,
        base_url=f"https://{spec.host}",
        config=PoliteConfig(delay_s=4.0, jitter_s=0.0),
        sleep=clock.sleep,
        clock=clock.clock,
    )
    store = Store(id="s", name="s", category="other", host=spec.host, terms="no_ban")
    plan = state.plan("s", day, prev or None)
    fetch = asyncio.run(clock.drive(fetch_store(session, store, day, plan)))
    update_currency(state, [fetch], datetime(day.year, day.month, day.day, 6, 17, tzinfo=UTC))
    return fetch


def _prices(fetch: StoreFetch) -> dict[int, int]:
    return {
        int(v["id"]): int(price_to_cents(v["price"]) or 0)
        for p in fetch.products
        for v in p["variants"]
    }


def test_a_catalog_that_moved_away_from_its_page_is_held_until_they_agree_again() -> None:
    state = CurrencyState()
    first = _read(ShopSpec(host="geo.example", products=20), state, DAY, {})
    assert first.status == "ok"
    assert state.stores["s"].page == "match"
    live = _prices(first)

    # The next day this visitor gets the catalog in another price list; the page does not.
    away = ShopSpec(host="geo.example", products=20, catalog_factor=0.92, page_factor=1 / 0.92)
    second = _read(away, state, DAY + timedelta(days=1), live)
    assert second.currency_signal is not None
    assert second.currency_signal.startswith("prices moved on ")
    assert page_shows_none(second.witnesses[0])
    assert second.status == "held"
    assert second.reason == f"currency not proven: {MOVED_AWAY}"
    assert second.currency_check == "not proven"
    assert second.products == []  # nothing of today's is published
    assert not state.stores["s"].usd
    assert state.due("s", DAY + timedelta(days=2)) is not None

    # A second day of it is held as well: nothing is accepted because it repeats.
    third = _read(away, state, DAY + timedelta(days=2), live)
    assert third.status == "held"
    assert third.reason == f"currency not proven: {MOVED_AWAY}"

    # Back to its own prices: proven and published again.
    back = _read(ShopSpec(host="geo.example", products=20), state, DAY + timedelta(days=3), live)
    assert back.status == "ok"
    assert back.currency_check == "proven today"
    assert state.stores["s"].usd


def test_a_sale_the_page_shows_too_publishes() -> None:
    state = CurrencyState()
    first = _read(ShopSpec(host="sale.example", products=20), state, DAY, {})
    live = _prices(first)
    sale = ShopSpec(host="sale.example", products=20, catalog_factor=0.8)
    second = _read(sale, state, DAY + timedelta(days=1), live)
    assert second.currency_signal is not None  # the prices moved: the page was read
    assert second.status == "ok"
    assert second.currency_check == "proven today"
    assert state.stores["s"].page == "match"


def test_a_page_that_never_shows_the_catalog_s_prices_still_proves_dollars() -> None:
    """The discount app of tests/test_inc017.py: its page shows 80 % of every catalog
    price on every day, so a move of the catalog says nothing new."""
    state = CurrencyState()
    app = ShopSpec(host="app.example", products=20, page_factor=0.8)
    first = _read(app, state, DAY, {})
    assert first.status == "ok"
    assert state.stores["s"].page == "mismatch"
    live = _prices(first)
    moved = ShopSpec(host="app.example", products=20, page_factor=0.8, catalog_factor=0.9)
    second = _read(moved, state, DAY + timedelta(days=1), live)
    assert second.currency_signal is not None
    assert second.status == "ok"
    assert second.currency_check == "proven today"


def test_a_proof_stored_before_the_fix_holds_nobody() -> None:
    """currency.json written before INC-019 has no page result: no store is held for it."""
    state = CurrencyState()
    first = _read(ShopSpec(host="old.example", products=20), state, DAY, {})
    state.stores["s"].page = None
    away = ShopSpec(host="old.example", products=20, catalog_factor=0.92, page_factor=1 / 0.92)
    second = _read(away, state, DAY + timedelta(days=1), _prices(first))
    assert second.status == "ok"
