"""INC-028: a catalog answer that says it is a day old is not a read of today.

A cache in front of a shop served the catalog of the day before, and said so in the
``Age`` header of its answer. The monitor published it as today's read: yesterday's
prices under today's date, and no price change on the day it happened.
"""

from __future__ import annotations

import asyncio
from datetime import date

import httpx

from pricemon import feed, lineup
from pricemon.battle.fakeshop import FakeShops, ShopSpec, VirtualClock
from pricemon.fetch import OLD_ANSWER, STALE_ANSWER_S, StoreFetch, answer_age_s, fetch_store
from pricemon.polite import PoliteConfig, StoreSession
from pricemon.stores import Store

HOST = "shop.example"
DAY = date(2026, 12, 23)
STORE = Store(id="apparel-store", name="Apparel", category="apparel", host=HOST, terms="no_ban")


def _read(age: str | None, second_page_age: str | None = None) -> tuple[StoreFetch, list[str]]:
    """One read of a shop whose catalog answers carry ``age`` in their Age header (the
    second page its own, when given: the shop then has two pages)."""
    products = 20 if second_page_age is None else 260
    shops = FakeShops([ShopSpec(host=HOST, products=products)])
    asked: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        asked.append(request.url.path)
        resp = shops(request)
        if request.url.path == "/products.json":
            now = second_page_age if request.url.params.get("page") == "2" else age
            if now is not None:
                resp.headers["Age"] = now
        return resp

    clock = VirtualClock()
    session = StoreSession(
        client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
        base_url=f"https://{HOST}",
        config=PoliteConfig(delay_s=4.0, jitter_s=0.0),
        sleep=clock.sleep,
        clock=clock.clock,
    )
    return asyncio.run(clock.drive(fetch_store(session, STORE, DAY))), asked


def test_an_answer_a_day_old_is_not_read_today() -> None:
    out, asked = _read("86400")
    assert out.status == "failed"
    assert out.reason == f"{OLD_ANSWER} 24 hours old (its Age header)"
    assert out.catalog_age_s == 86400
    # Nothing more is asked of the store once its catalog is known to be old.
    assert not [p for p in asked if p.startswith("/products/")]


def test_an_old_second_page_counts_as_much_as_the_first() -> None:
    out, _ = _read("12", second_page_age=str(STALE_ANSWER_S))
    assert out.status == "failed"
    assert (out.reason or "").startswith(OLD_ANSWER)
    assert out.catalog_age_s == STALE_ANSWER_S


def test_an_answer_a_few_hours_old_is_read_and_its_age_recorded() -> None:
    out, _ = _read(str(STALE_ANSWER_S - 1))
    assert (out.status, out.reason) == ("ok", None)
    assert out.catalog_age_s == STALE_ANSWER_S - 1
    assert out.report()["catalog_age_s"] == STALE_ANSWER_S - 1


def test_an_answer_without_the_header_is_read_as_before() -> None:
    out, _ = _read(None)
    assert out.status == "ok"
    assert out.catalog_age_s is None


def test_a_header_that_is_no_number_decides_nothing() -> None:
    for raw in ("", "soon", "-5", "1e9", "86400, 86400"):
        assert answer_age_s(httpx.Response(200, headers={"Age": raw})) is None
    assert answer_age_s(httpx.Response(200, headers={"Age": " 90000 "})) == 90000
    out, _ = _read("yesterday")
    assert out.status == "ok"


def test_the_shard_file_carries_the_age() -> None:
    out, _ = _read("3600")
    assert StoreFetch.from_json(out.to_json()).catalog_age_s == 3600


def test_the_store_is_shown_as_not_updated_for_this_reason_and_the_miss_is_its_own() -> None:
    out, _ = _read("90000")
    entry = {"store_id": STORE.id, "status": out.status, "reason": out.reason}
    run = {
        "started_at": "2026-12-23T06:17:00Z",
        "stores_total": 1,
        "stores_not_updated": [entry],
    }
    assert feed.stale(run)["by_reason"] == {"catalog answer a day old": 1}
    # Two such days in a row take the store off the daily list, like any other miss of
    # its own (D-084): its data is not read every day.
    assert lineup.own_reason(entry) == "failed"
