"""INC-034 (storm-1223, found by its reviewer): a converted catalog and a page that
shows no price.

A shop's /products.json and product .js answered with prices in another money (times
1.35) while its product page still said US dollars. INC-019 holds such a store when its
page showed the catalog's prices before and shows none of them now. This shop's page
carries no price a program can compare (no JSON-LD offer), so that rule never spoke: the
page said USD, the store was "proven today" and every row went out times 1.35. The same
on a shop whose page never shows the catalog's prices (a discount app).

What tells a sale from a price list in another money is the "was" price: a sale moves
the price and leaves the "was" price, a conversion moves both by one factor. On the
recorded runs up to 23 Dec 2026, 13 store-days had a store-wide price move; 1,679 of
their moved options had a "was" price before and after, and not one of those moved.

Now: prices moved together, at least 3 "was" prices (and four in five of those that can
be compared) moved by the factor of their price, and no product page of today shows the
catalog's prices: the store's dollars are not proven and it keeps its last good rows.

Not covered, and said in the review: a shop whose page shows no price and whose catalog
has under 3 "was" prices (4 of the 13 listed stores without a comparable page)."""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta

import httpx

from pricemon.battle.fakeshop import FakeShops, ShopSpec, VirtualClock
from pricemon.currency import CurrencyState, load_prev_prices, update_currency
from pricemon.fetch import MOVED_AWAY, RESCALED, StoreFetch, fetch_store, was_moved_along
from pricemon.polite import PoliteConfig, StoreSession
from pricemon.stores import Store
from pricemon.witness import price_to_cents

DAY = date(2027, 1, 4)
HOST = "plain.example"
_LD = re.compile(r'<script type="application/ld\+json">.*?</script>', re.DOTALL)
Handler = Callable[[httpx.Request], httpx.Response]


def _money(cents: int) -> str:
    return f"{cents // 100}.{cents % 100:02d}"


def _shop(
    price: float = 1.0,
    was: float | None = 1.0,
    *,
    offers: bool = False,
    page_factor: float = 1.0,
    sale_share: float = 0.5,
) -> Handler:
    """A shop of 20 products, each with a "was" price. Its catalog and .js answer
    with every price times ``price`` and every "was" price times ``was`` (None: no "was"
    price at all). Its product page says US dollars; without ``offers`` it carries no
    price a program can read."""
    inner = FakeShops(
        [ShopSpec(host=HOST, products=20, sale_share=sale_share, page_factor=page_factor)]
    )

    def scale(amount: object, by: float | None, cents: bool) -> object:
        if amount is None or by is None:
            return None
        value = amount if cents else price_to_cents(str(amount))
        assert isinstance(value, int)
        scaled = round(value * by)
        return scaled if cents else _money(scaled)

    def handler(request: httpx.Request) -> httpx.Response:
        resp = inner(request)
        path = request.url.path
        if resp.status_code != 200:
            return resp
        if path == "/products.json" or path.endswith(".js"):
            data = json.loads(resp.content)
            cents = path.endswith(".js")
            for p in data["products"] if path == "/products.json" else [data]:
                for v in p["variants"]:
                    v["price"] = scale(v["price"], price, cents)
                    v["compare_at_price"] = scale(v["compare_at_price"], was, cents)
            return httpx.Response(200, json=data, request=request)
        if path.startswith("/products/"):
            html = resp.text
            if offers:
                # The page shows what the catalog shows (times the spec's page factor).
                def offer(m: re.Match[str]) -> str:
                    return f'"price": "{scale(m.group(1), price, False)}"'

                html = re.sub(r'"price": "([0-9.]+)"', offer, html)
            else:
                html = _LD.sub("", html)
            return httpx.Response(200, text=html, request=request)
        return resp

    return handler


def _read(
    handler: Handler, state: CurrencyState, day: date, live: tuple[dict[int, int], dict[int, int]]
) -> StoreFetch:
    clock = VirtualClock()
    session = StoreSession(
        client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
        base_url=f"https://{HOST}",
        config=PoliteConfig(delay_s=4.0, jitter_s=0.0),
        sleep=clock.sleep,
        clock=clock.clock,
    )
    store = Store(id="s", name="s", category="other", host=HOST, terms="no_ban")
    plan = state.plan("s", day, live[0] or None, live[1] or None)
    fetch = asyncio.run(clock.drive(fetch_store(session, store, day, plan)))
    update_currency(state, [fetch], datetime(day.year, day.month, day.day, 6, 17, tzinfo=UTC))
    return fetch


def _live(fetch: StoreFetch) -> tuple[dict[int, int], dict[int, int]]:
    """The prices and the "was" prices a published read leaves in the snapshot."""
    prices, was = {}, {}
    for p in fetch.products:
        for v in p["variants"]:
            prices[int(v["id"])] = int(price_to_cents(v["price"]) or 0)
            if v.get("compare_at_price"):
                was[int(v["id"])] = int(price_to_cents(v["compare_at_price"]) or 0)
    return prices, was


def _first(state: CurrencyState, **shop: object) -> tuple[dict[int, int], dict[int, int]]:
    first = _read(_shop(**shop), state, DAY, ({}, {}))  # type: ignore[arg-type]
    assert first.status == "ok", first.reason
    return _live(first)


def test_a_converted_catalog_with_a_page_that_shows_no_price_is_held() -> None:
    state = CurrencyState()
    live = _first(state)
    assert len(live[1]) == 20
    assert state.stores["s"].page is None  # the page gave nothing to compare

    second = _read(_shop(1.35, 1.35), state, DAY + timedelta(days=1), live)
    assert second.currency_signal == "prices moved on 20 of 20 variants"
    assert second.witnesses[0].jsonld == "no_offers"
    assert second.status == "held"
    assert second.reason == f"currency not proven: {RESCALED}"
    assert second.currency_check == "not proven"
    assert second.products == []  # nothing of today's is published
    assert not state.stores["s"].usd
    assert state.due("s", DAY + timedelta(days=2)) is not None

    # A second day of it is held as well: nothing is accepted because it repeats.
    third = _read(_shop(1.35, 1.35), state, DAY + timedelta(days=2), live)
    assert third.status == "held"
    assert third.reason == f"currency not proven: {RESCALED}"

    # Back to its own prices: proven and published again.
    back = _read(_shop(), state, DAY + timedelta(days=3), live)
    assert back.status == "ok"
    assert back.currency_check == "proven today"
    assert state.stores["s"].usd


def test_rounded_converted_prices_are_seen_too() -> None:
    """A shop rounds each converted price up to .99: the two factors of one option differ
    a little, and it is still one price list in another money."""
    state = CurrencyState()
    live = _first(state)
    inner = _shop(1.35, 1.35)

    def rounded(request: httpx.Request) -> httpx.Response:
        resp = inner(request)
        path = request.url.path
        if path != "/products.json" and not path.endswith(".js"):
            return resp
        data = json.loads(resp.content)
        cents = path.endswith(".js")
        for p in data["products"] if path == "/products.json" else [data]:
            for v in p["variants"]:
                for key in ("price", "compare_at_price"):
                    if v[key] is None:
                        continue
                    value = v[key] if cents else int(price_to_cents(v[key]) or 0)
                    value = (value // 100) * 100 + 99
                    v[key] = value if cents else _money(value)
        return httpx.Response(200, json=data, request=request)

    second = _read(rounded, state, DAY + timedelta(days=1), live)
    assert second.status == "held"
    assert second.reason == f"currency not proven: {RESCALED}"


def test_a_sale_on_everything_publishes_whatever_the_page_shows() -> None:
    """Every price 20 % down, the "was" prices where they were: a sale."""
    state = CurrencyState()
    live = _first(state)
    second = _read(_shop(0.8, 1.0), state, DAY + timedelta(days=1), live)
    assert second.currency_signal == "prices moved on 20 of 20 variants"
    assert second.status == "ok"
    assert second.currency_check == "proven today"
    assert len(second.products) == 20


def test_a_sale_that_ends_and_takes_its_was_prices_away_publishes() -> None:
    state = CurrencyState()
    live = _first(state)
    second = _read(_shop(1.25, None), state, DAY + timedelta(days=1), live)
    assert second.currency_signal is not None
    assert second.status == "ok"


def test_a_sale_that_starts_and_brings_was_prices_publishes() -> None:
    state = CurrencyState()
    live = _first(state, was=None)
    assert live[1] == {}
    second = _read(_shop(0.7, 1.0), state, DAY + timedelta(days=1), live)
    assert second.currency_signal is not None
    assert second.status == "ok"


def test_prices_and_was_prices_raised_together_publish_when_the_page_shows_them() -> None:
    """A shop that raises everything by 8 %, "was" prices too, and whose page shows the
    new prices to a US shopper: that is its price list."""
    state = CurrencyState()
    live = _first(state, offers=True)
    assert state.stores["s"].page == "match"
    second = _read(_shop(1.08, 1.08, offers=True), state, DAY + timedelta(days=1), live)
    assert second.currency_signal is not None
    assert second.witnesses[0].jsonld == "match"
    assert second.status == "ok"
    assert second.currency_check == "proven today"


def test_a_page_that_never_shows_the_catalogs_prices_does_not_settle_it() -> None:
    """The discount app of INC-017: its page shows 80 % of every catalog price on every
    day. A sale publishes as before (INC-019); a converted price list is held."""
    state = CurrencyState()
    live = _first(state, offers=True, page_factor=0.8)
    assert state.stores["s"].page == "mismatch"
    sale = _read(
        _shop(0.9, 1.0, offers=True, page_factor=0.8), state, DAY + timedelta(days=1), live
    )
    assert sale.status == "ok"
    other = _read(
        _shop(1.35, 1.35, offers=True, page_factor=0.8), state, DAY + timedelta(days=2), live
    )
    assert other.status == "held"
    assert other.reason == f"currency not proven: {RESCALED}"


def test_a_page_that_showed_the_catalogs_prices_is_held_by_the_older_rule() -> None:
    state = CurrencyState()
    live = _first(state, offers=True)
    inner = _shop(1.35, 1.35)  # the page keeps its dollar offers: see below

    def page_in_dollars(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.startswith("/products/") and not path.endswith(".js"):
            return _shop(offers=True)(request)
        return inner(request)

    second = _read(page_in_dollars, state, DAY + timedelta(days=1), live)
    assert second.status == "held"
    assert second.reason == f"currency not proven: {MOVED_AWAY}"


def test_under_three_was_prices_decide_nothing() -> None:
    """The limit of the rule, said in the review: two "was" prices are no price list."""
    state = CurrencyState()
    live = _first(state, sale_share=0.03)  # products 1 and 2 only
    assert len(live[1]) == 2
    second = _read(_shop(1.35, 1.35, sale_share=0.03), state, DAY + timedelta(days=1), live)
    assert second.status == "ok"  # published times 1.35: not covered


def test_the_count_of_was_prices_that_moved_along() -> None:
    def variant(vid: int, price: str, was: str | None) -> dict[str, object]:
        return {"id": vid, "price": price, "compare_at_price": was}

    prev = {1: 1000, 2: 2000, 3: 3000, 4: 4000, 5: 5000}
    prev_was = {1: 1500, 2: 2500, 3: 3500, 5: 6000}
    products = [
        {
            "variants": [
                variant(1, "13.50", "20.25"),  # both times 1.35
                variant(2, "27.00", "25.00"),  # the price moved, the "was" price stayed
                variant(3, "30.00", "47.25"),  # the price stayed: not compared
                variant(4, "54.00", "60.00"),  # no "was" price before: not compared
                variant(5, "67.99", "80.99"),  # rounded to .99: still the factor
                variant(9, "9.00", "12.00"),  # a new option
            ]
        }
    ]
    assert was_moved_along(products, prev, prev_was) == (2, 3)


def test_the_was_prices_are_read_from_the_snapshot(tmp_path) -> None:  # type: ignore[no-untyped-def]
    snapshot = tmp_path / "snapshot.csv"
    snapshot.write_text(
        "store_id,variant_id,price_cents,compare_at_cents\na,1,1000,1500\na,2,2000,\nb,3,500,900\n",
        encoding="utf-8",
    )
    assert load_prev_prices(snapshot) == {"a": {1: 1000, 2: 2000}, "b": {3: 500}}
    assert load_prev_prices(snapshot, "compare_at_cents") == {"a": {1: 1500}, "b": {3: 900}}
    assert load_prev_prices(tmp_path / "none.csv", "compare_at_cents") == {}
