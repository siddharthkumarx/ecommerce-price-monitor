"""Fixture stores for the battle's dry run and its tests (docs/battle.md, "Fixtures").

A fixture store is a short spec of recorded features (a product count, variants per
product, a share on sale, a currency, how robots.txt, the catalog, the product ``.js``
and the product page answer), never a page body of a real store. :class:`FakeShops`
turns the specs into an ``httpx.MockTransport`` handler that answers like a Shopify
storefront would: generated products ("Product 1", ...), the catalog in pages of 250,
``.js`` in cents, a product page with JSON-LD offers. Hosts end in ``.example``.

    specs = load_specs(Path("tests/fixtures/battle/stores.yml"))
    client = httpx.AsyncClient(transport=httpx.MockTransport(FakeShops(specs)))
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Coroutine
from dataclasses import dataclass, field, fields, replace
from pathlib import Path
from typing import Any, TypeVar
from urllib.parse import parse_qs, urlsplit

import httpx
import yaml

ROBOTS = "User-agent: *\nDisallow: /admin\nDisallow: /cart\nDisallow: /checkout\n"
TERMS_NO_BAN = (
    '<div class="shopify-policy__body"><p>These terms govern orders placed in this store. '
    + "Prices are shown in the currency of your market. " * 8
    + "</p></div>"
)
# The sentence most Shopify Terms keep (D-068): F1's classifier reads it as a ban.
TERMS_BAN = TERMS_NO_BAN.replace(
    "</p></div>",
    " You may not use any robot, spider or scraper to access the site.</p></div>",
)


@dataclass
class ShopSpec:
    host: str
    tier: str = "T1"
    category: str = "other"
    # What recorded evidence the spec models (kept in the fixture, shown nowhere public).
    models: str = ""
    products: int = 20
    variants_per_product: int = 1
    sale_share: float = 0.0
    base_cents: int = 2500
    # Catalog and .js amounts are base amounts x this factor (a store's own currency).
    catalog_factor: float = 1.0
    # The product page: its currency and its JSON-LD prices as catalog x this factor.
    page_currency: str | None = "USD"
    page_factor: float = 1.0
    # The theme's Shopify.currency rate: not 1 when the page converts the shop's prices.
    page_rate: str = "1.0"
    meta_country: str = "US"
    meta_currency: str = "USD"
    # robots.txt: ok | 404 | password | 402 | challenge | other-host | loop | 503 | 429
    robots: str = "ok"
    # the catalog: ok | 404 | html | 429 | 429-from:<page> | bad-json:<page> | odd-values
    catalog: str = "ok"
    retry_after: int | None = 60
    # product .js: ok | 404 | 429 | mismatch;  product page: ok | 404 | 429 | no-currency
    js: str = "ok"
    page: str = "ok"
    crawl_delay: float | None = None
    # The Terms page: no_ban | ban | 404
    terms: str = "no_ban"
    # A word every product title carries (the content screen reads titles, D-039).
    title_word: str = ""
    requests: list[str] = field(default_factory=list)


def load_specs(path: Path) -> list[ShopSpec]:
    raw = yaml.safe_load(path.read_text("utf-8")) or {}
    known = {f.name for f in fields(ShopSpec)}
    out = []
    for entry in raw.get("stores") or []:
        unknown = set(entry) - known
        if unknown:
            raise ValueError(f"{path}: unknown fixture fields {sorted(unknown)}")
        out.append(ShopSpec(**entry))
    return out


def _money(cents: int) -> str:
    return f"{cents // 100}.{cents % 100:02d}"


def product(spec: ShopSpec, i: int) -> dict[str, Any]:
    """Product ``i`` (1-based) of a fixture store, as /products.json lists it."""
    on_sale = spec.sale_share > 0 and (i % 100) < spec.sale_share * 100
    variants = []
    for j in range(spec.variants_per_product):
        cents = round((spec.base_cents + i * 7 + j * 100) * spec.catalog_factor)
        variants.append(
            {
                "id": 40_000_000_000 + i * 100 + j,
                "title": "Default Title" if spec.variants_per_product == 1 else f"Size {j + 1}",
                "price": _money(cents),
                "compare_at_price": _money(cents + 1000) if on_sale else None,
                "available": (i + j) % 5 != 0,
            }
        )
    return {
        "id": 7_000_000_000 + i,
        "handle": f"product-{i}",
        "title": f"Product {i} {spec.title_word}".strip(),
        "product_type": spec.category.replace("_", " ").title(),
        "tags": [],
        "variants": variants,
    }


class FakeShops:
    """An ``httpx.MockTransport`` handler serving every fixture store by host."""

    def __init__(self, specs: list[ShopSpec]) -> None:
        self.specs = {s.host: s for s in specs}
        # A store that moved answers on its new host too (robots: other-host).
        for s in specs:
            if s.robots == "other-host":
                self.specs["moved-" + s.host] = replace(s, robots="ok", requests=s.requests)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        url = urlsplit(str(request.url))
        spec = self.specs.get(url.hostname or "")
        if spec is None:
            raise httpx.ConnectError("no such host", request=request)
        spec.requests.append(url.path)
        try:
            return self._answer(spec, url.path, parse_qs(url.query), request)
        except KeyError:
            return httpx.Response(404, text="Not Found", request=request)

    def _limited(self, spec: ShopSpec, request: httpx.Request) -> httpx.Response:
        headers = {} if spec.retry_after is None else {"Retry-After": str(spec.retry_after)}
        return httpx.Response(429, headers=headers, text="Too Many Requests", request=request)

    def _answer(
        self, spec: ShopSpec, path: str, query: dict[str, list[str]], request: httpx.Request
    ) -> httpx.Response:
        if path == "/password":
            return httpx.Response(200, text="<html>Opening soon</html>", request=request)
        if spec.robots == "402":
            # A frozen store answers 402 on every path.
            return httpx.Response(402, text="This store is unavailable", request=request)
        if path == "/robots.txt":
            return self._robots(spec, request)
        if path == "/products.json":
            return self._catalog(spec, int(query.get("page", ["1"])[0]), request)
        if path == "/meta.json":
            body = {"country": spec.meta_country, "currency": spec.meta_currency}
            return httpx.Response(200, json=body, request=request)
        if path.startswith("/policies/"):
            if spec.terms == "404":
                raise KeyError(path)
            text = TERMS_BAN if spec.terms == "ban" else TERMS_NO_BAN
            return httpx.Response(200, text=text, request=request)
        if path.startswith("/products/"):
            handle = path.removeprefix("/products/")
            if handle.endswith(".js"):
                return self._js(spec, handle.removesuffix(".js"), request)
            return self._page(spec, handle, request)
        raise KeyError(path)

    def _robots(self, spec: ShopSpec, request: httpx.Request) -> httpx.Response:
        mode = spec.robots
        if mode == "404":
            return httpx.Response(404, text="Not Found", request=request)
        if mode == "password":
            location = f"https://{spec.host}/password"
            return httpx.Response(302, headers={"Location": location}, request=request)
        if mode == "challenge":
            body = "<html><title>Just a moment...</title><script>window._cf_chl_opt={}</script>"
            return httpx.Response(403, text=body, request=request)
        if mode == "other-host":
            other = "https://moved-" + spec.host + "/robots.txt"
            return httpx.Response(301, headers={"Location": other}, request=request)
        if mode == "loop":
            return httpx.Response(302, headers={"Location": str(request.url)}, request=request)
        if mode == "503":
            return httpx.Response(503, text="Service Unavailable", request=request)
        if mode == "429":
            return self._limited(spec, request)
        text = ROBOTS + (f"Crawl-delay: {spec.crawl_delay:g}\n" if spec.crawl_delay else "")
        return httpx.Response(200, text=text, request=request)

    def _catalog(self, spec: ShopSpec, page: int, request: httpx.Request) -> httpx.Response:
        mode, _, arg = spec.catalog.partition(":")
        if mode == "404":
            return httpx.Response(404, text="<html>Not Found</html>", request=request)
        if mode == "html":
            return httpx.Response(200, text="<!doctype html><div id=root></div>", request=request)
        if mode == "429" or (mode == "429-from" and page >= int(arg)):
            return self._limited(spec, request)
        if mode == "bad-json" and page >= int(arg):
            return httpx.Response(200, text='{"products": [{"id": 1,', request=request)
        start = (page - 1) * 250
        items = [product(spec, i) for i in range(start + 1, min(spec.products, start + 250) + 1)]
        if mode == "odd-values" and items:
            # Values of an unexpected shape, as the grade review recorded them (G-01).
            items[0]["variants"][0]["price"] = "Infinity"
            items[0]["id"] = str(items[0]["id"])
        return httpx.Response(200, json={"products": items}, request=request)

    def _find(self, spec: ShopSpec, handle: str) -> dict[str, Any]:
        i = int(handle.removeprefix("product-"))
        if not 1 <= i <= spec.products:
            raise KeyError(handle)
        return product(spec, i)

    def _js(self, spec: ShopSpec, handle: str, request: httpx.Request) -> httpx.Response:
        if spec.js == "404":
            return httpx.Response(404, text="Not Found", request=request)
        if spec.js == "429":
            return self._limited(spec, request)
        p = self._find(spec, handle)
        bump = 100 if spec.js == "mismatch" else 0
        variants = [
            {
                "id": v["id"],
                "price": round(float(v["price"]) * 100) + bump,
                "available": v["available"],
                "compare_at_price": round(float(v["compare_at_price"]) * 100)
                if v["compare_at_price"]
                else None,
            }
            for v in p["variants"]
        ]
        body = json.dumps({"id": p["id"], "handle": p["handle"], "variants": variants})
        return httpx.Response(
            200, text=body, headers={"content-type": "application/javascript"}, request=request
        )

    def _page(self, spec: ShopSpec, handle: str, request: httpx.Request) -> httpx.Response:
        if spec.page == "404":
            return httpx.Response(404, text="Not Found", request=request)
        if spec.page == "429":
            return self._limited(spec, request)
        p = self._find(spec, handle)
        offers = []
        for v in p["variants"]:
            offer: dict[str, Any] = {
                "@type": "Offer",
                "url": f"https://{spec.host}/products/{handle}?variant={v['id']}",
                "price": _money(round(float(v["price"]) * 100 * spec.page_factor)),
                "availability": "https://schema.org/"
                + ("InStock" if v["available"] else "OutOfStock"),
            }
            if spec.page != "no-currency" and spec.page_currency:
                offer["priceCurrency"] = spec.page_currency
            offers.append(offer)
        ld = json.dumps({"@context": "https://schema.org", "@type": "Product", "offers": offers})
        theme = (
            f'<script>Shopify.currency = {{"active":"{spec.page_currency}",'
            f'"rate":"{spec.page_rate}"}};</script>'
            if spec.page != "no-currency" and spec.page_currency
            else ""
        )
        html = (
            f'<html><head><script type="application/ld+json">{ld}</script>{theme}</head>'
            f"<body><h1>{p['title']}</h1></body></html>"
        )
        return httpx.Response(200, text=html, request=request)


T = TypeVar("T")


class VirtualClock:
    """Virtual time for the dry run: sleeping tasks wake in the order of their wake time,
    as on a real event loop, and no wall time passes. ``drive`` runs a coroutine on it."""

    def __init__(self, now: float = 1000.0) -> None:
        self.now = now
        self._waiters: list[tuple[float, int, asyncio.Future[None]]] = []
        self._seq = 0

    def clock(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        fut: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        self._seq += 1
        self._waiters.append((self.now + max(0.0, seconds), self._seq, fut))
        await fut

    async def drive(self, main: Coroutine[Any, Any, T]) -> T:
        task = asyncio.ensure_future(main)
        while not task.done():
            for _ in range(50):
                await asyncio.sleep(0)
            if self._waiters and not task.done():
                self._waiters.sort(key=lambda w: (w[0], w[1]))
                at, _, fut = self._waiters.pop(0)
                self.now = max(self.now, at)
                fut.set_result(None)
        return task.result()
