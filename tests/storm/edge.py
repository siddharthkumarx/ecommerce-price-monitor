"""The fake edge of the storm: every made-up store answers from here, nothing leaves the
machine. An ``httpx.MockTransport`` handler that serves ``robots.txt``, the catalog in
pages of 250, the product ``.js`` and the product page of each shop of the
:class:`~tests.storm.world.World`, bent by the troubles the shop is in today.

An answer takes storm time (a short wait on the storm clock), so a run's length in the
storm is the sum of the reader's own pace and the stores' answer times.
"""

from __future__ import annotations

import asyncio
import json
from collections import Counter
from collections.abc import Callable
from datetime import date
from typing import Any
from urllib.parse import unquote, urlsplit

import httpx

from tests.storm.clock import StormClock
from tests.storm.world import Product, Shop, Variant, World

ROBOTS = "User-agent: *\nDisallow: /admin\nDisallow: /cart\nDisallow: /checkout\n"
CHALLENGE = (
    "<html><head><title>Just a moment...</title></head><body>"
    "<script>window._cf_chl_opt={}</script></body></html>"
)
CLOSED = (
    "<!doctype html><html><head><title>Store closed</title></head><body>"
    "<h1>This store is closed</h1><p>Sorry, this shop is currently unavailable.</p>"
    "</body></html>"
)
PLAIN_HTML = "<!doctype html><html><head><title>Shop</title></head><body><div id=root></div></body>"
PAGE = 250


class ShardKilled(BaseException):
    """The runner of a shard died (or its step ran out of time): the process is gone."""


def money(cents: int) -> str:
    return f"{cents // 100}.{cents % 100:02d}"


def _comma(cents: int) -> str:
    whole, part = divmod(cents, 100)
    return f"{whole:,}.{part:02d}" if whole >= 1000 else f"{whole},{part:02d}"


GHOST = 700_000_000_000_000  # added to the ids of a listing that is no product
CLIENT_TIMEOUT_S = 30.0  # the reader's own limit for one answer (pricemon.polite)


class Edge:
    def __init__(
        self,
        world: World,
        clock: StormClock,
        on_midnight: Callable[[date], None] | None = None,
    ) -> None:
        self.world = world
        self.clock = clock
        self.on_midnight = on_midnight
        self.slow = 1.0  # every answer takes this many times longer
        self.timed_out = 0  # slowed answers that passed the reader's 30 seconds
        self.kill_at: float | None = None  # storm-monotonic time the runner dies at
        self.requests = 0
        self.by_kind: Counter[str] = Counter()
        self.reads: dict[str, str] = {}  # store id -> the day whose catalog it was served
        self._tries: Counter[tuple[str, int, str]] = Counter()
        self._cache: dict[tuple[str, str], tuple[int, Any]] = {}

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            transport=httpx.MockTransport(self),
            headers={"User-Agent": "storm"},
            follow_redirects=True,
            max_redirects=5,
        )

    # -- one request -------------------------------------------------------------------
    async def __call__(self, request: httpx.Request) -> httpx.Response:
        if self.kill_at is not None and self.clock.monotonic() >= self.kill_at:
            raise ShardKilled
        today = self.clock.now().date()
        if today > self.world.day and self.on_midnight is not None:
            self.on_midnight(today)
        url = urlsplit(str(request.url))
        host = url.hostname or ""
        shop = self.world.by_host.get(host)
        if shop is None:
            raise httpx.ConnectError("no such host", request=request)
        self.requests += 1
        path = unquote(url.path)
        if path == "/robots.txt" and host == shop.listed_host:
            self.reads.setdefault(shop.sid, self.world.day.isoformat())
        kind = _kind(path)
        self.by_kind[kind] += 1
        wait, answer = self._answer(shop, host, path, url.query, kind, request)
        if not isinstance(answer, BaseException) and wait * self.slow >= CLIENT_TIMEOUT_S:
            # The reader gives an answer 30 seconds (``fetch`` builds its client so): a
            # slower one never arrives.
            self.timed_out += 1
            wait, answer = CLIENT_TIMEOUT_S, httpx.ReadTimeout("no answer in time", request=request)
        else:
            wait *= self.slow
        await asyncio.sleep(wait)
        if isinstance(answer, BaseException):
            raise answer
        return answer

    def _answer(
        self, shop: Shop, host: str, path: str, query: str, kind: str, request: httpx.Request
    ) -> tuple[float, httpx.Response | BaseException]:
        def text(status: int, body: str, **headers: str) -> tuple[float, httpx.Response]:
            return 0.3, httpx.Response(status, text=body, headers=headers, request=request)

        def to(location: str) -> tuple[float, httpx.Response]:
            return 0.15, httpx.Response(301, headers={"Location": location}, request=request)

        tail = path + (f"?{query}" if query else "")
        on = shop.active
        if host != shop.live_host:
            return to(f"https://{shop.live_host}{tail}")  # an address it left
        if shop.redirect_to:
            return to(f"https://{shop.redirect_to}{tail}")
        if "password" in on:
            if path == "/password":
                return text(200, "<html><body>Opening soon</body></html>")
            return 0.15, httpx.Response(
                302, headers={"Location": f"https://{host}/password"}, request=request
            )
        if "closed" in on:
            if on["closed"].params.get("shape") == "402":
                return text(402, "This store is unavailable")
            return text(200, CLOSED)
        if "challenge200" in on:
            return text(200, CHALLENGE)
        for name, status in (("h429", 429), ("h503", 503)):
            if name in on and on[name].params.get("on") == _short(kind):
                tries = self._count(shop, name)
                if not (on[name].params.get("passing") and tries > 2):
                    headers = {"Retry-After": "3"} if status == 429 else {}
                    return text(status, "try later", **headers)
        if path == "/robots.txt":
            return text(200, ROBOTS)
        source = shop.impostor if shop.impostor is not None else shop
        if shop.gone and shop.impostor is None:
            return text(404, "Not Found")
        if kind == "products.json":
            return self._catalog(shop, source, query, request)
        if kind in ("product .js", "product page"):
            handle = path.removeprefix("/products/").removesuffix(".js")
            found = self._by_handle(shop, source).get(handle)
            stale = on.get("stale_feed")
            if stale is not None and stale.params.get("js") and shop.yesterday is not None:
                # The cache that holds the catalog a day old holds the products too.
                found = next((p for p in shop.yesterday if p.handle == handle), None)
            if found is None:
                return text(404, "Not Found")
            if kind == "product .js":
                body = json.dumps(self._js(shop, found))
                return text(200, body, **{"content-type": "application/javascript"})
            return 0.6, httpx.Response(200, text=self._page(shop, host, found), request=request)
        return text(404, "Not Found")

    def _count(self, shop: Shop, name: str) -> int:
        key = (shop.sid, self.world.day_index, name)
        self._tries[key] += 1
        return self._tries[key]

    # -- the catalog --------------------------------------------------------------------
    def _catalog(
        self, shop: Shop, source: Shop, query: str, request: httpx.Request
    ) -> tuple[float, httpx.Response | BaseException]:
        on = shop.active
        page = 1
        for part in query.split("&"):
            if part.startswith("page="):
                page = int(part[5:] or 1)
        if "slow60" in on and not (
            on["slow60"].params.get("passing") and self._count(shop, "slow60") > 1
        ):
            return 30.0, httpx.ReadTimeout("no answer in time", request=request)
        if "html_json" in on:
            return 0.4, httpx.Response(200, text=PLAIN_HTML, request=request)
        listed = self._listed(shop, source)
        if (
            "cut_json" in on
            and on["cut_json"].params.get("where") == "short"
            and self.clock.now().hour < int(on["cut_json"].params.get("until", 24))
        ):
            # The answer is whole JSON, but the list ends early: three products in five
            # (or the share ``keep``), until an hour of the day. A catalog short at two
            # reads is the shop's own statement, and the monitor takes it as one (D-041).
            keep = float(on["cut_json"].params.get("keep", 0.6))
            listed = listed[: max(1, int(len(listed) * keep))]
        items = listed[(page - 1) * PAGE : page * PAGE]
        wait = 0.35 + 0.0012 * sum(len(p["variants"]) for p in items)
        body = json.dumps({"products": items}, separators=(",", ":"))
        if "cut_json" in on and on["cut_json"].params.get("where") != "short":
            last = max(1, -(-len(listed) // PAGE))
            if page == (1 if on["cut_json"].params.get("where") == "first" else last):
                return wait, httpx.Response(
                    200, text=body[: max(20, len(body) * 3 // 5)], request=request
                )
        headers = {"content-type": "application/json; charset=utf-8"}
        stale = on.get("stale_feed")
        if stale is not None and stale.params.get("headers") and shop.yesterday is not None:
            headers["Age"] = "86400"
        if page == 1:
            day = self.world.day
            if stale is not None and shop.yesterday is not None:
                day = date.fromordinal(day.toordinal() - 1)
            self.reads[shop.sid] = day.isoformat()
        return wait, httpx.Response(200, text=body, headers=headers, request=request)

    def _listed(self, shop: Shop, source: Shop) -> list[dict[str, Any]]:
        """What ``/products.json`` lists today, troubles applied."""
        cached = self._cache.get((shop.sid, "catalog"))
        if cached is not None and cached[0] == shop.version:
            listed: list[dict[str, Any]] = cached[1]
            return listed
        on = shop.active
        products = source.products
        if "stale_feed" in on and shop.yesterday is not None and source is shop:
            products = shop.yesterday
        below = set(on["was_below"].params.get("keys") or []) if "was_below" in on else set()
        twice = set(on["two_handles"].params.get("keys") or []) if "two_handles" in on else set()
        odd: dict[int, str] = {}
        for name in ("price_text", "price_comma", "price_zero", "price_null"):
            if name in on:
                odd |= dict.fromkeys(on[name].params.get("vids") or [], name)
        listed = []
        for p in products:
            variants = []
            for v in p.variants:
                factor = self._factor(shop, "catalog", v)
                price = _times(v.price, factor)
                was = _times(v.was, factor) if v.was else None
                if p.key in below and was is None:
                    # An old price below the new one; a sale that started since is shown.
                    was = max(1, price * 4 // 5)
                shown: str | None = money(price)
                shape = odd.get(v.vid)
                if shape == "price_text":
                    shown = "Call for price"
                elif shape == "price_comma":
                    shown = _comma(price)
                elif shape == "price_zero":
                    shown = "0.00"
                elif shape == "price_null":
                    shown = None
                variants.append(
                    {
                        "id": v.vid,
                        "title": v.title,
                        "price": shown,
                        "compare_at_price": money(was) if was else None,
                        "available": v.available,
                        "sku": f"SKU-{v.sku}",
                    }
                )
            entry = {
                "id": p.pid,
                "handle": p.handle,
                "title": p.title,
                "product_type": p.product_type,
                "tags": list(p.tags),
                "body_html": p.body_html or f"<p>{p.title}</p>",
                "vendor": shop.name,
                "variants": variants,
            }
            if p.key in twice:
                copy = entry | {"id": p.pid + 500_000_000, "handle": f"{p.handle}-copy"}
                listed.extend([copy, entry] if p.key % 2 == 0 else [entry, copy])
            else:
                listed.append(entry)
        if "doubles" in on and on["doubles"].params.get("shape") == "copies":
            # Every product once more under ids of its own: listings that are no products.
            listed += [
                entry
                | {
                    "id": int(entry["id"]) + GHOST,
                    "handle": f"{entry['handle']}-2",
                    "variants": [v | {"id": int(v["id"]) + GHOST} for v in entry["variants"]],
                }
                for entry in list(listed)
            ]
        self._cache[(shop.sid, "catalog")] = (shop.version, listed)
        return listed

    def _factor(self, shop: Shop, where: str, v: Variant) -> float:
        """What a true US-dollar amount of this option is multiplied by in ``where``
        (catalog, js, page)."""
        on = shop.active
        factor = 1.0
        if "currency_all" in on:
            factor *= float(on["currency_all"].params["rate"])
        geo = on.get("currency_geo")
        if geo is not None:
            shape = str(geo.params.get("shape"))
            converted = {"all": True, "page": where == "page", "catalog": where != "page"}[shape]
            if converted:
                factor *= float(geo.params["rate"])
        for name, by in (("x100", 100.0), ("div100", 0.01)):
            if name not in on:
                continue
            # ``share``: only that part of the shop's options shows the wrong amounts.
            hit = (v.vid * 37) % 100 < float(on[name].params.get("share", 1.0)) * 100
            if hit and (on[name].params.get("shape", "all") == "all" or where == "catalog"):
                factor *= by
        return factor

    def _by_handle(self, shop: Shop, source: Shop) -> dict[str, Product]:
        cached = self._cache.get((shop.sid, "handles"))
        if cached is not None and cached[0] == shop.version:
            found: dict[str, Product] = cached[1]
            return found
        found = {p.handle: p for p in source.products}
        if "two_handles" in shop.active:
            twice = set(shop.active["two_handles"].params.get("keys") or [])
            found |= {f"{p.handle}-copy": p for p in source.products if p.key in twice}
        self._cache[(shop.sid, "handles")] = (shop.version, found)
        return found

    def _js(self, shop: Shop, p: Product) -> dict[str, Any]:
        on = shop.active
        # The shop's two answers come from one backend: an old price below the new one is
        # in the product .js as it is in the catalog.
        below = "was_below" in on and p.key in set(on["was_below"].params.get("keys") or [])
        variants = []
        for v in p.variants:
            factor = self._factor(shop, "js", v)
            price = _times(v.price, factor)
            was = _times(v.was, factor) if v.was else None
            if below and was is None:
                was = max(1, _times(v.price, self._factor(shop, "catalog", v)) * 4 // 5)
            variants.append(
                {"id": v.vid, "price": price, "available": v.available, "compare_at_price": was}
            )
        return {"id": p.pid, "handle": p.handle, "title": p.title, "variants": variants}

    def _page(self, shop: Shop, host: str, p: Product) -> str:
        on = shop.active
        code, rate = "USD", "1.0"
        if "currency_all" in on:
            code = str(on["currency_all"].params["currency"])
        geo = on.get("currency_geo")
        if geo is not None and geo.params.get("shape") in ("all", "page"):
            code, rate = str(geo.params["currency"]), str(geo.params["rate"])
        offers = [_offer(host, p, v, self._factor(shop, "page", v), code) for v in p.variants]
        ld = json.dumps({"@context": "https://schema.org", "@type": "Product", "offers": offers})
        return (
            f'<html><head><script type="application/ld+json">{ld}</script>'
            f'<script>Shopify.currency = {{"active":"{code}","rate":"{rate}"}};</script></head>'
            f"<body><h1>{p.title}</h1></body></html>"
        )


def _offer(host: str, p: Product, v: Variant, factor: float, code: str) -> dict[str, Any]:
    return {
        "@type": "Offer",
        "url": f"https://{host}/products/{p.handle}?variant={v.vid}",
        "price": money(_times(v.price, factor)),
        "priceCurrency": code,
        "availability": "https://schema.org/" + ("InStock" if v.available else "OutOfStock"),
    }


def _times(cents: int | None, factor: float) -> int:
    return max(1, round((cents or 0) * factor))


def _kind(path: str) -> str:
    if path == "/robots.txt":
        return "robots.txt"
    if path == "/products.json":
        return "products.json"
    if path.startswith("/products/"):
        return "product .js" if path.endswith(".js") else "product page"
    return "other"


def _short(kind: str) -> str:
    return {"robots.txt": "robots", "products.json": "catalog", "product .js": "js"}.get(kind, kind)
