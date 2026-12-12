"""INC-017: a shop in another currency passed the US-dollar proof. Found by the F1 battle
of 10 Dec 2026: two shops (a GBP and a EUR /meta.json) whose product pages show US
dollars converted from the shop's own prices, while /products.json kept the shop's
amounts. The page's JSON-LD prices differed from the catalog's, which was recorded only,
so the store was "proven today" and would have been published in the wrong currency.

Now a page whose theme rate says its prices were converted (not 1) and whose offers differ
from the catalog proves nothing: the store is held, keeps its last good rows, and the
page stays due. A US shop's page (rate 1) with a discount shown on the page publishes as
before; a converted page whose prices equal the catalog's (the recorded EUR shop of the
daily list) publishes as before."""

from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime

import httpx

from pricemon.battle import outcomes
from pricemon.battle.fakeshop import FakeShops, ShopSpec, VirtualClock
from pricemon.currency import CurrencyState, update_currency
from pricemon.fetch import CONVERTED, StoreFetch, converted_mismatch, fetch_store
from pricemon.polite import PoliteConfig, StoreSession
from pricemon.stores import Store
from pricemon.witness import shopify_currency_rate

DAY = date(2026, 12, 10)


def _read(spec: ShopSpec) -> StoreFetch:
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
    plan = CurrencyState().plan("s", DAY)  # first day: the page is due
    return asyncio.run(clock.drive(fetch_store(session, store, DAY, plan)))


def test_the_theme_rate_is_read_from_the_page() -> None:
    page = '<script>Shopify.currency = {"active":"USD","rate":"1.2736"};</script>'
    assert shopify_currency_rate(page) == "1.2736"
    assert shopify_currency_rate('Shopify.currency = {"active":"USD","rate":"1.0"};') == "1.0"
    assert shopify_currency_rate("<html>no theme object</html>") is None


def test_a_converted_page_with_other_prices_proves_nothing_and_holds_the_store() -> None:
    gbp = ShopSpec(
        host="gbp.example",
        products=20,
        meta_currency="GBP",
        catalog_factor=0.79,
        page_currency="USD",
        page_factor=1.27,
        page_rate="1.27",
    )
    f = _read(gbp)
    assert f.status == "held"
    assert f.reason == f"currency not proven: {CONVERTED}"
    assert f.currency_check == "not proven"
    assert f.products == []  # its last good rows stay; nothing of today's is published
    assert converted_mismatch(f.witnesses[0])
    assert outcomes.classify(f)[0] == "wrong_currency"
    # The page is no US-dollar proof: the next run reads it again (as after a CAD page).
    state = CurrencyState()
    update_currency(state, [f], datetime(2026, 12, 10, 6, 17, tzinfo=UTC))
    assert state.stores["s"].currencies == ["USD (converted)"]
    assert not state.stores["s"].usd
    assert state.due("s", date(2026, 12, 11)) == "last page showed USD (converted)"


def test_a_us_shop_s_page_with_a_discount_shown_still_publishes() -> None:
    """Recorded on the daily list: a US shop (rate 1) whose page shows 80 % of the
    catalog price on every offer (a discount app). Recorded only, as before."""
    usd = ShopSpec(host="usd.example", products=20, page_factor=0.8, page_rate="1.0")
    f = _read(usd)
    assert f.status == "ok"
    assert f.currency_check == "proven today"
    assert f.jsonld_disagrees


def test_a_converted_page_that_equals_the_catalog_still_publishes() -> None:
    """Recorded on the daily list: a EUR shop whose US-dollar page prices equal the
    catalog's on 10 runs: /products.json?country=US follows the US prices there."""
    eur = ShopSpec(host="eur.example", products=20, meta_currency="EUR", page_rate="1.08")
    f = _read(eur)
    assert f.status == "ok"
    assert f.currency_check == "proven today"
    assert not f.jsonld_disagrees
    assert f.witnesses[0].theme_rate == "1.08"
