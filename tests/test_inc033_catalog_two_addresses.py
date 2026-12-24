"""INC-033 (storm-1223, found by its reviewer): one page of a catalog from another shop.

A store's catalog has three pages. The second is redirected to another shop, the first
and the third are the store's own. The move rule needs every catalog answer to come from
the other address (D-082), so nothing was seen: the other shop's 250 options were
published under the store's name, between the store's own.

Now the pages of one catalog come from one address, or the catalog is not read that day.
On the recorded runs up to 23 Dec 2026 that stops nobody: 4,571 catalog reads, none
answered from more than one address."""

from __future__ import annotations

import asyncio
from datetime import date

import httpx

from pricemon.battle.fakeshop import FakeShops, ShopSpec, VirtualClock
from pricemon.fetch import HOST_OUTSIDE_CONFIG, MIXED_ADDRESSES, StoreFetch, fetch_store
from pricemon.moved import detect
from pricemon.polite import PoliteConfig, StoreSession
from pricemon.stores import Store

HOST = "shop.example"
OTHER = "other-shop.example"
DAY = date(2026, 12, 23)
STORE = Store(id="apparel-store", name="Apparel", category="apparel", host=HOST, terms="no_ban")


def _read(redirected_pages: set[str], to: str = OTHER) -> StoreFetch:
    """One read of a shop with three catalog pages; the pages named are redirected."""
    shops = FakeShops([ShopSpec(host=h, products=510) for h in (HOST, OTHER, f"www.{HOST}")])

    def handler(request: httpx.Request) -> httpx.Response:
        page = request.url.params.get("page") or "1"
        if (
            request.url.host == HOST
            and request.url.path == "/products.json"
            and page in redirected_pages
        ):
            return httpx.Response(301, headers={"Location": str(request.url.copy_with(host=to))})
        return shops(request)

    clock = VirtualClock()
    session = StoreSession(
        client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
        base_url=f"https://{HOST}",
        config=PoliteConfig(delay_s=4.0, jitter_s=0.0),
        sleep=clock.sleep,
        clock=clock.clock,
    )
    return asyncio.run(clock.drive(fetch_store(session, STORE, DAY)))


def _moved(out: StoreFetch) -> str | None:
    return detect(out, HOST, set(), outside_config=HOST_OUTSIDE_CONFIG)


def test_one_page_from_another_shop_and_the_catalog_is_not_read() -> None:
    out = _read({"2"})
    assert out.status == "failed"
    assert out.reason == f"{MIXED_ADDRESSES} ({OTHER}, {HOST})"
    assert out.pages == 2  # the third page is not asked for
    assert _moved(out) is None  # not every answer came from there: no move is declared


def test_the_last_page_alone_from_another_shop_is_the_same() -> None:
    out = _read({"3"})
    assert out.status == "failed"
    assert (out.reason or "").startswith(MIXED_ADDRESSES)


def test_the_first_page_alone_from_another_shop_is_the_same() -> None:
    out = _read({"1"})
    assert out.status == "failed"
    assert (out.reason or "").startswith(MIXED_ADDRESSES)
    assert out.pages == 2


def test_every_page_from_the_other_address_is_a_moved_store_as_before() -> None:
    out = _read({"1", "2", "3"})
    assert not (out.reason or "").startswith(MIXED_ADDRESSES)
    assert _moved(out) == f"its catalog redirect to {OTHER}"


def test_a_store_answering_as_www_on_some_pages_is_one_address() -> None:
    out = _read({"2"}, to=f"www.{HOST}")
    assert out.status == "ok"
    assert out.pages == 3


def test_a_catalog_from_its_own_address_is_read() -> None:
    out = _read(set())
    assert out.status == "ok"
    assert out.pages == 3
    assert len(out.products) == 510
