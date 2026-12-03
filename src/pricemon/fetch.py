"""Fetch one store: the full catalog plus the daily witness sample.

Witnesses (docs/architecture.md, "Fetch and witnesses"):

1. ``/products.json`` pages: every row.
2. ``/products/<handle>.js`` for the sample: integer-cent prices and availability
   must equal ``/products.json`` for every shared variant.
3. The product page's JSON-LD offers for the sample: prices must equal
   ``/products.json``; ``priceCurrency`` (or the theme's ``Shopify.currency``) is
   the currency proof.

Raw bodies are parsed and dropped; only slim product dicts survive
(:func:`pricemon.normalize.slim_product`).
"""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any, Literal

import httpx

from pricemon.normalize import slim_product
from pricemon.polite import RobotsDisallowed, StoreSession, StoreStopped, WitnessDeferred
from pricemon.screen import screen_content
from pricemon.stores import Store
from pricemon.witness import (
    is_products_payload,
    jsonld_currencies,
    jsonld_offers,
    offer_availability,
    offer_variant_id,
    price_to_cents,
    shopify_active_currency,
)

PAGE_LIMIT = 250
MAX_PAGES = 40
SAMPLE_PER_STORE = 1
# Products tried for the sample when the sampled one is not on the storefront (its
# .js answers 404): still one witness per store, never more (INC-013).
WITNESS_TRIES = 3
_NOT_ON_STOREFRONT = (404, 410)

# "resting": not read this run, the store rests after repeated rate limits (D-056).
FetchStatus = Literal["ok", "failed", "mismatch", "excluded", "resting"]


@dataclass
class WitnessResult:
    product_id: int
    handle: str
    js: str = "missing"  # match | mismatch | missing
    js_compared: int = 0
    js_price_diffs: int = 0
    js_stock_diffs: int = 0
    jsonld: str = "missing"  # match | mismatch | no_offers | missing
    jsonld_compared: int = 0
    jsonld_price_diffs: int = 0
    jsonld_stock_diffs: int = 0
    first_diff: str | None = None
    currencies: list[str] = field(default_factory=list)
    theme_currency: str | None = None


@dataclass
class StoreFetch:
    store_id: str
    host: str
    observed_at: datetime
    status: FetchStatus = "failed"
    reason: str | None = None
    products: list[dict[str, Any]] = field(default_factory=list)
    pages: int = 0
    requests: int = 0
    retries: int = 0
    retry_causes: list[str] = field(default_factory=list)
    retry_details: list[str] = field(default_factory=list)
    request_log: list[tuple[float, str, str]] = field(default_factory=list)
    elapsed_s: float = 0.0
    witnesses: list[WitnessResult] = field(default_factory=list)
    content_flags: dict[str, list[str]] = field(default_factory=dict)
    jsonld_disagrees: list[str] = field(default_factory=list)
    # The late retry pass (D-056): None (not tried), "recovered", "failed again: ...",
    # or "skipped: ...".
    late_retry: str | None = None
    # Sampled products skipped because they are not on the storefront (INC-013).
    witness_skipped: list[str] = field(default_factory=list)
    # The witness check waits for the end of the shard: witness requests were paused
    # because product pages answered 429 (INC-014). Never true in a finished result.
    witness_pending: bool = False
    # The deferred witness check (INC-014): None (not deferred), "recovered" or
    # "failed: ...".
    witness_deferred: str | None = None

    @property
    def complete(self) -> bool:
        return self.status == "ok"

    @property
    def currencies(self) -> set[str]:
        seen: set[str] = set()
        for w in self.witnesses:
            seen.update(w.currencies)
            if w.theme_currency:
                seen.add(w.theme_currency)
        return seen

    def to_json(self) -> dict[str, Any]:
        """Everything a later process step needs (a shard's output, D-031)."""
        data = {k: v for k, v in self.__dict__.items() if k != "witnesses"}
        data["observed_at"] = self.observed_at.astimezone(UTC).isoformat()
        data["request_log"] = [list(e) for e in self.request_log]
        data["witnesses"] = [w.__dict__ for w in self.witnesses]
        return data

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> StoreFetch:
        raw = dict(data)
        raw["observed_at"] = datetime.fromisoformat(raw["observed_at"])
        raw["request_log"] = [tuple(e) for e in raw.get("request_log") or []]
        raw["witnesses"] = [WitnessResult(**w) for w in raw.get("witnesses") or []]
        return cls(**raw)

    def report(self) -> dict[str, Any]:
        """Summary for runs.jsonl (no catalog content)."""
        return {
            "store_id": self.store_id,
            "host": self.host,
            "status": self.status,
            "reason": self.reason,
            "products": len(self.products),
            "variants": sum(len(p["variants"]) for p in self.products),
            "pages": self.pages,
            "requests": self.requests,
            "retries": self.retries,
            "retry_causes": self.retry_causes,
            "retry_details": self.retry_details,
            "request_log": [list(entry) for entry in self.request_log],
            "elapsed_s": self.elapsed_s,
            "currencies": sorted(self.currencies),
            "witnesses": [w.__dict__ for w in self.witnesses],
            "content_flags": self.content_flags,
            "jsonld_disagrees": self.jsonld_disagrees,
            "late_retry": self.late_retry,
            "witness_skipped": self.witness_skipped,
            "witness_deferred": self.witness_deferred,
        }


def sample_products(
    products: list[dict[str, Any]], store_id: str, day: date, n: int = SAMPLE_PER_STORE
) -> list[dict[str, Any]]:
    """Stable daily sample: rotates every day, reproducible for a given day."""

    def key(p: dict[str, Any]) -> str:
        return hashlib.sha256(f"{day.isoformat()}|{store_id}|{p['id']}".encode()).hexdigest()

    eligible = [p for p in products if p.get("variants") and p.get("handle") and p.get("id")]
    return sorted(eligible, key=key)[:n]


def _json(resp: httpx.Response) -> Any:
    try:
        return json.loads(resp.content)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None


async def _catalog(session: StoreSession, out: StoreFetch) -> bool:
    for page in range(1, MAX_PAGES + 1):
        resp = await session.get("/products.json", {"limit": PAGE_LIMIT, "page": page})
        out.pages = page
        data = _json(resp)
        if resp.status_code != 200 or not is_products_payload(data):
            out.reason = f"/products.json page {page}: http {resp.status_code}, not a catalog"
            return False
        batch = data["products"]
        out.products.extend(slim_product(p) for p in batch if isinstance(p, dict))
        if len(batch) < PAGE_LIMIT:
            return True
    out.reason = f"/products.json has more than {MAX_PAGES} pages"
    return False


def _variant_map(product: dict[str, Any]) -> dict[int, dict[str, Any]]:
    return {int(v["id"]): v for v in product["variants"] if isinstance(v.get("id"), int)}


async def _witness_js(session: StoreSession, product: dict[str, Any], w: WitnessResult) -> int:
    """Compare the product's .js with the catalog; returns the HTTP status."""
    resp = await session.get(f"/products/{w.handle}.js")
    data = _json(resp)
    if resp.status_code != 200 or not isinstance(data, dict):
        w.js = "missing"
        return resp.status_code
    catalog = _variant_map(product)
    for v in data.get("variants") or []:
        vid = v.get("id")
        if not isinstance(vid, int) or vid not in catalog:
            continue
        w.js_compared += 1
        if v.get("price") != price_to_cents(catalog[vid].get("price")):
            w.js_price_diffs += 1
        if v.get("available") is not catalog[vid].get("available"):
            w.js_stock_diffs += 1
    if not w.js_compared or w.js_price_diffs or w.js_stock_diffs:
        w.js = "mismatch"
    else:
        w.js = "match"
    return resp.status_code


async def _witness_page(session: StoreSession, product: dict[str, Any], w: WitnessResult) -> None:
    resp = await session.get(f"/products/{w.handle}", expect="html")
    if resp.status_code != 200:
        w.jsonld = "missing"
        return
    html = resp.text
    w.currencies = sorted(jsonld_currencies(html))
    w.theme_currency = shopify_active_currency(html)
    offers = jsonld_offers(html)
    catalog = _variant_map(product)
    catalog_prices = {price_to_cents(v.get("price")) for v in catalog.values()}
    for offer in offers:
        price = price_to_cents(offer.get("price"))
        if price is None:
            low, high = (
                price_to_cents(offer.get("lowPrice")),
                price_to_cents(offer.get("highPrice")),
            )
            if low is not None and high is not None:
                w.jsonld_compared += 1
                if low not in catalog_prices or high not in catalog_prices:
                    w.jsonld_price_diffs += 1
            continue
        vid = offer_variant_id(offer)
        w.jsonld_compared += 1
        if vid is not None and vid in catalog:
            expected_price = price_to_cents(catalog[vid].get("price"))
            if price != expected_price:
                w.jsonld_price_diffs += 1
                w.first_diff = w.first_diff or (
                    f"variant {vid}: JSON-LD {price} vs catalog {expected_price} cents"
                )
            stock = offer_availability(offer)
            expected = "in_stock" if catalog[vid].get("available") else "out_of_stock"
            if stock is not None and stock != expected:
                # Some themes cache availability in JSON-LD; counted, not a mismatch.
                w.jsonld_stock_diffs += 1
        elif price not in catalog_prices:
            w.jsonld_price_diffs += 1
            w.first_diff = w.first_diff or (
                f"offer {vid or 'without variant id'}: JSON-LD {price} cents not in catalog prices"
            )
    if not offers:
        w.jsonld = "no_offers"
    elif w.jsonld_price_diffs:
        w.jsonld = "mismatch"
    else:
        w.jsonld = "match"


async def fetch_store(session: StoreSession, store: Store, day: date) -> StoreFetch:
    """Fetch one store completely or report why not. Never raises for store problems."""
    started = time.monotonic()
    out = StoreFetch(store_id=store.id, host=store.host, observed_at=datetime.now(UTC))
    try:
        await _fetch(session, store, day, out)
    except WitnessDeferred:
        _defer(out)
    except StoreStopped as exc:
        out.status, out.reason = "failed", exc.reason
    except RobotsDisallowed as exc:
        out.status, out.reason = "failed", f"robots.txt disallows {exc}"
    except httpx.HTTPError as exc:  # pragma: no cover - transport errors become StoreStopped
        out.status, out.reason = "failed", f"http error: {type(exc).__name__}"
    _account(session, out, started)
    return out


def _defer(out: StoreFetch) -> None:
    """The witness check waits for the end of the shard; the catalog is kept for it."""
    out.status, out.reason = "failed", "witness deferred: product pages rate-limited"
    out.witness_pending = True
    out.witnesses, out.witness_skipped = [], []


def _account(session: StoreSession, out: StoreFetch, started: float) -> None:
    out.requests = session.requests_made
    out.retries = session.retries_made
    out.retry_causes = list(session.retry_causes)
    out.retry_details = list(session.retry_details)
    out.request_log = list(session.request_log)
    out.elapsed_s = round(out.elapsed_s + time.monotonic() - started, 1)
    if out.status == "failed" and not out.witness_pending:
        out.products = []


WITNESS_THROTTLED = "no currency proof: product pages rate-limited for this run"


def give_up_witness(out: StoreFetch, why: str = WITNESS_THROTTLED) -> None:
    """A deferred witness check that cannot run: the store fails honestly and nothing
    unproven is published (D-006)."""
    out.witness_pending = False
    out.status, out.reason = "failed", why
    out.witness_deferred = f"failed: {why}"
    out.products, out.witnesses = [], []


async def resume_witness(session: StoreSession, store: Store, day: date, out: StoreFetch) -> None:
    """Run a deferred witness check on the store's own session (INC-014)."""
    started = time.monotonic()
    out.witness_pending = False
    out.status, out.reason = "failed", None
    try:
        await _witness_phase(session, store, day, out)
    except WitnessDeferred:
        _defer(out)
    except StoreStopped as exc:
        out.status, out.reason = "failed", exc.reason
    except RobotsDisallowed as exc:
        out.status, out.reason = "failed", f"robots.txt disallows {exc}"
    except httpx.HTTPError as exc:  # pragma: no cover - transport errors become StoreStopped
        out.status, out.reason = "failed", f"http error: {type(exc).__name__}"
    if out.witness_pending:
        give_up_witness(out)
    elif out.complete:
        out.witness_deferred = "recovered"
    else:
        out.witness_deferred = f"failed: {out.reason}"
    _account(session, out, started)


async def _fetch(session: StoreSession, store: Store, day: date, out: StoreFetch) -> None:
    await session.load_robots()
    if session.stopped_reason:
        out.status, out.reason = "failed", session.stopped_reason
        return
    if not await _catalog(session, out):
        out.status = "failed"
        return
    out.content_flags = screen_content(out.products, reviewed_titles=store.screen_reviewed)
    if out.content_flags:
        out.status = "excluded"
        out.reason = "excluded category: " + ", ".join(sorted(out.content_flags))
        return
    await _witness_phase(session, store, day, out)


async def _witness_phase(session: StoreSession, store: Store, day: date, out: StoreFetch) -> None:
    # The day's sample, then the next products of the same order when a sampled
    # product is listed in /products.json but not on the storefront (INC-013).
    gone: set[int] = set()
    candidates = sample_products(out.products, store.id, day, SAMPLE_PER_STORE + WITNESS_TRIES - 1)
    for product in candidates:
        if len(out.witnesses) >= SAMPLE_PER_STORE:
            break
        w = WitnessResult(product_id=int(product["id"]), handle=str(product["handle"]))
        code = await _witness_js(session, product, w)
        if code in _NOT_ON_STOREFRONT:
            gone.add(code)
            out.witness_skipped.append(f"{w.handle}: not on the storefront (http {code})")
            continue
        out.witnesses.append(w)
        await _witness_page(session, product, w)
    if not out.witnesses and out.witness_skipped:
        out.status = "failed"
        codes = "/".join(str(c) for c in sorted(gone))
        out.reason = (
            f"no currency proof: the sampled products are not on the storefront (http {codes})"
        )
        return
    if not out.currencies:
        out.status, out.reason = "failed", "no currency proof on sampled product pages"
        return
    # products.json and .js come from the same backend: if they agree, a JSON-LD
    # price difference is a theme fault, recorded but not blocking (D-019).
    bad = [f"{w.handle}: .js {w.js}" for w in out.witnesses if w.js != "match"]
    if bad:
        out.status, out.reason = "mismatch", "; ".join(bad)
        return
    out.jsonld_disagrees = [
        f"{w.handle}: {w.first_diff}" for w in out.witnesses if w.jsonld == "mismatch"
    ]
    out.status = "ok"
