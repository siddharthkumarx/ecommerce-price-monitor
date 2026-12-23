"""INC-026 (storm-1223): all prices of a small store times 100 were published.

The price-factor check (a price moved to under 0.2 or over 5 times the last good one)
held a store when over 20 % of at least 10 matched prices did so, and the change signal
that sends the reader to the product page needed 10 matched variants as well. A store
with 6 options had neither: its 6 prices times 100 went out as six price rises.

Now a store with under 10 matched prices is held when more than half of them moved by
such a factor, and it trips the change signal when every one of its prices moved. On the
recorded runs up to 23 Dec 2026 that holds nobody: the one store with under 10 options
(20 store-days) never had such a move, and the 10 store-days that had one were single
rows of larger stores."""

from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime, timedelta

import httpx
import pytest

from pricemon.battle.fakeshop import FakeShops, ShopSpec, VirtualClock
from pricemon.currency import CurrencyState, update_currency
from pricemon.fetch import StoreFetch, fetch_store, prices_shifted
from pricemon.guard import PrevVersion, check_batch
from pricemon.models import VariantRow
from pricemon.polite import PoliteConfig, StoreSession
from pricemon.stores import Store
from pricemon.witness import price_to_cents

T0 = datetime(2027, 1, 22, 6, 17, tzinfo=UTC)
DAY = date(2027, 1, 22)


def _row(vid: int, price: int) -> VariantRow:
    return VariantRow.model_validate(
        {
            "store_id": "small",
            "product_id": vid,
            "variant_id": vid,
            "handle": f"p{vid}",
            "product_title": f"Product {vid}",
            "variant_title": "Default",
            "price_cents": price,
            "compare_at_cents": None,
            "availability": "in_stock",
            "observed_at": T0,
        }
    )


def _check(before: list[int], now: list[int]) -> list[str]:
    prev = {"small": {v: PrevVersion(p) for v, p in enumerate(before, 1)}}
    current = {"small": [_row(v, p) for v, p in enumerate(now, 1)]}
    return [h.message for h in check_batch(current, prev, {}, {}).holds]


@pytest.mark.parametrize("factor", [100, 0.01, 6, 0.1])
def test_a_small_store_whose_prices_all_moved_by_a_wild_factor_is_held(factor: float) -> None:
    before = [1449, 1699, 4599, 4599, 7299, 3399]
    now = [round(p * factor) for p in before]
    assert _check(before, now) == ["small: 6 of 6 prices moved below 0.2x or above 5.0x"]


def test_one_price_of_one_is_held_and_half_of_them_are_not() -> None:
    assert _check([1999], [199900]) == ["small: 1 of 1 prices moved below 0.2x or above 5.0x"]
    # Half is not more than half: one wild row of two, or three of six, publish as before.
    assert _check([1999, 2999], [199900, 2999]) == []
    assert _check([1000] * 6, [100000, 100000, 100000, 1000, 1000, 1000]) == []
    assert _check([1000] * 6, [100000, 100000, 100000, 100000, 1000, 1000]) == [
        "small: 4 of 6 prices moved below 0.2x or above 5.0x"
    ]


def test_a_real_sale_on_a_small_store_publishes() -> None:
    # 30 % off everything, and one clearance row at exactly a fifth of its price.
    assert _check([1000, 2000, 3000, 4000], [700, 1400, 2100, 800]) == []


def test_ten_matched_prices_follow_the_rule_they_had() -> None:
    before = [1000] * 10
    assert _check(before, [100000, 100000, *before[2:]]) == []  # 20 % is not over 20 %
    assert _check(before, [100000, 100000, 100000, *before[3:]]) == [
        "small: 3 of 10 prices moved below 0.2x or above 5.0x"
    ]


def test_the_change_signal_counts_a_small_store_when_every_price_moved() -> None:
    assert prices_shifted(6, 6)
    assert prices_shifted(1, 1)
    assert not prices_shifted(5, 6)
    assert not prices_shifted(0, 0)
    assert prices_shifted(5, 10)  # as before: half of at least 10
    assert not prices_shifted(4, 10)


def _read(spec: ShopSpec, state: CurrencyState, day: date, prev: dict[int, int]) -> StoreFetch:
    clock = VirtualClock()
    session = StoreSession(
        client=httpx.AsyncClient(transport=httpx.MockTransport(FakeShops([spec]))),
        base_url=f"https://{spec.host}",
        config=PoliteConfig(delay_s=4.0, jitter_s=0.0),
        sleep=clock.sleep,
        clock=clock.clock,
    )
    store = Store(id="s", name="s", category="other", host=spec.host, terms="no_ban")
    fetch = asyncio.run(clock.drive(fetch_store(session, store, day, state.plan("s", day, prev))))
    update_currency(state, [fetch], datetime(day.year, day.month, day.day, 6, 17, tzinfo=UTC))
    return fetch


def test_a_small_store_in_another_price_list_is_sent_to_its_page_and_held() -> None:
    """With the signal, the hold of INC-019 reaches a store with 4 options too."""
    state = CurrencyState()
    first = _read(ShopSpec(host="tiny.example", products=4), state, DAY, {})
    assert first.status == "ok"
    live = {
        int(v["id"]): int(price_to_cents(v["price"]) or 0)
        for p in first.products
        for v in p["variants"]
    }
    assert 0 < len(live) < 10
    away = ShopSpec(host="tiny.example", products=4, catalog_factor=0.92, page_factor=1 / 0.92)
    second = _read(away, state, DAY + timedelta(days=1), live)
    assert second.currency_signal == f"prices moved on {len(live)} of {len(live)} variants"
    assert second.status == "held"
