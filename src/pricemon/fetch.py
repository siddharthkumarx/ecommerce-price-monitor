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

The daily run passes a :class:`CurrencyPlan` per store (INC-015, D-060): the ``.js``
cross-check runs every day, the product page only when the store's US-dollar proof is
due (never proven, weekly, expired) or a change signal says the stored proof cannot be
used (the store moved to another host, or most of its prices moved at once). Without a
plan (recon-style callers, live checks) every sampled product page is read and must
show the currency, as before.
"""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any, Literal

import httpx

from pricemon.normalize import slim_product
from pricemon.polite import (
    RobotsDisallowed,
    StoreSession,
    StoreStopped,
    WitnessDeferred,
    WitnessThrottled,
)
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
# "held": read, but a check stops its rows this run (its currency is not proven, or a
# per-store guard hold); it keeps its last good rows (INC-015, D-060).
FetchStatus = Literal["ok", "failed", "mismatch", "excluded", "resting", "held"]

# A change signal (D-060): this share of a store's matched variants (at least
# SHIFT_MIN) changed price since the live snapshot, the way a currency switch would
# look. A sitewide sale can trip it too; the cost is one product-page read.
SHIFT_SHARE = 0.5
SHIFT_MIN = 10


@dataclass(frozen=True)
class CurrencyPlan:
    """How this run proves a store's US-dollar prices (D-060)."""

    # Why the product page is read this run; None: the stored proof is used.
    due: str | None = None
    # The date (YYYY-MM-DD) of a stored USD proof that is still valid for this run.
    proof: str | None = None
    # The host the stored proof was read on: another host today is a change signal.
    proof_host: str | None = None
    # The live snapshot's prices of this store (variant id -> cents), for the
    # price-level change signal.
    prev_prices: Mapping[int, int] | None = None
    # The date (YYYY-MM-DD) of the store's latest .js cross-check when it matched in
    # the last 7 days (D-070): it stands in when today's .js is refused.
    js_checked: str | None = None


def price_moves(products: list[dict[str, Any]], prev: Mapping[int, int]) -> tuple[int, int]:
    """(variants whose price changed, variants matched) against the live snapshot."""
    moved = matched = 0
    for p in products:
        for v in p.get("variants") or []:
            old = prev.get(v.get("id")) if isinstance(v.get("id"), int) else None
            if old is None:
                continue
            matched += 1
            if price_to_cents(v.get("price")) != old:
                moved += 1
    return moved, matched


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
    # The product page this run: "read", "http <code>", "rate-limited" or "not due"
    # (the store's currency proof is not due, D-060).
    page: str = "not read"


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
    # The host the store answered on (after the robots.txt redirect).
    served_host: str = ""
    # How the store's US-dollar prices are proven this run (D-060): "proven today",
    # "proven YYYY-MM-DD", or with why a due re-proof did not happen.
    currency_check: str | None = None
    # A change signal that makes the stored proof unusable this run (D-060).
    currency_signal: str | None = None
    # 429s this store got while several stores were refused for the same request
    # class: the runner's limit, not the store's (INC-015).
    class_wide_429s: int = 0
    # Today's catalog was read, screened and served from the configured host; only its
    # second-source check (product .js or page) was refused with 429. The catalog is
    # kept for the retry runner and the .js memory (INC-017, D-073, D-074); it is never
    # published by itself.
    catalog_kept: bool = False
    # The runner this store was read on was refused (D-064, INC-017): "catalog" or
    # "second source". The runner's limit, not the store's: its pace and rest count
    # do not change in this run.
    refused_runner: str | None = None
    # The retry runner (D-073): None (not planned), "recovered", "refused again: ...",
    # "failed: ..." or "not tried: ...".
    retry: str | None = None
    # What the retry runner was to do: "store" (a refused shard's unread store, read
    # whole) or "second source" (the .js check of a catalog already read).
    retry_kind: str | None = None
    # The date (YYYY-MM-DD) of the earlier .js match that stood in for today's refused
    # check (D-074), and the run it was read in.
    js_memory: str | None = None
    js_memory_run: str | None = None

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
            "currency_check": self.currency_check,
            "currency_signal": self.currency_signal,
            "class_wide_429s": self.class_wide_429s,
            "catalog_kept": self.catalog_kept,
            "refused_runner": self.refused_runner,
            "retry": self.retry,
            "retry_kind": self.retry_kind,
            "js_memory": self.js_memory,
            "js_memory_run": self.js_memory_run,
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
        w.page = f"http {resp.status_code}"
        return
    w.page = "read"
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


async def fetch_store(
    session: StoreSession, store: Store, day: date, plan: CurrencyPlan | None = None
) -> StoreFetch:
    """Fetch one store completely or report why not. Never raises for store problems."""
    started = time.monotonic()
    out = StoreFetch(store_id=store.id, host=store.host, observed_at=datetime.now(UTC))
    try:
        await _fetch(session, store, day, out, plan)
    except WitnessDeferred:
        _defer(out)
    except WitnessThrottled as exc:
        out.status, out.reason = "failed", f"{WITNESS_THROTTLED} ({exc.kind}, http 429)"
        out.catalog_kept = bool(out.products)
    except StoreStopped as exc:
        out.status, out.reason = "failed", exc.reason
    except RobotsDisallowed as exc:
        out.status, out.reason = "failed", f"robots.txt disallows {exc}"
    except httpx.HTTPError as exc:  # pragma: no cover - transport errors become StoreStopped
        out.status, out.reason = "failed", f"http error: {type(exc).__name__}"
    _account(session, out, started)
    return out


def _defer(out: StoreFetch) -> None:
    """The witness check waits for the end of the shard; the catalog is kept for it,
    and so is a ``.js`` cross-check already done (only the page is left then)."""
    out.status, out.reason = "failed", "witness deferred: product pages rate-limited"
    out.witness_pending = True
    if not any(w.js == "match" for w in out.witnesses):
        out.witnesses = []


def _account(session: StoreSession, out: StoreFetch, started: float) -> None:
    out.requests = session.requests_made
    out.retries = session.retries_made
    out.retry_causes = list(session.retry_causes)
    out.retry_details = list(session.retry_details)
    out.request_log = list(session.request_log)
    out.class_wide_429s = session.class_wide_429s
    out.served_host = session.host
    out.elapsed_s = round(out.elapsed_s + time.monotonic() - started, 1)
    if out.status in ("failed", "held") and not out.witness_pending and not out.catalog_kept:
        out.products = []


# A store whose second source (product .js or page) stayed rate-limited: not proven
# this run, its last good rows stay (INC-014, INC-015). Never counts towards a rest.
WITNESS_THROTTLED = "no second-source check: product pages rate-limited"
# A store not read because the shard's runner was refused for the catalog (R-01,
# D-064): the runner's limit, not the store's. Its pace and rest count never change.
RUNNER_REFUSED = "not read: the runner was refused"
# A store served from a host other than its configured one (robots.txt redirected to
# another domain): perhaps another shop. Not read; its last good prices stay, and the
# owner sets the new host in config/stores.yml after checking it (D-067).
HOST_OUTSIDE_CONFIG = "not read: host outside config"


def give_up_witness(out: StoreFetch, why: str = WITNESS_THROTTLED) -> None:
    """A deferred witness check that cannot run: the store fails honestly and nothing
    unproven is published (D-006). Its screened catalog is kept, unpublished, for the
    retry runner and the .js memory (INC-017, D-073, D-074)."""
    out.witness_pending = False
    out.status, out.reason = "failed", why
    out.witness_deferred = f"failed: {why}"
    out.witnesses = []
    out.catalog_kept = bool(out.products)


async def resume_witness(
    session: StoreSession,
    store: Store,
    day: date,
    out: StoreFetch,
    plan: CurrencyPlan | None = None,
    *,
    final: bool = True,
) -> None:
    """Run a deferred witness check on the store's own session (INC-014): retried in
    place now; a 429 that persists fails only this store (INC-015). Unless ``final``,
    a store still refused stays deferred for a later round, its catalog kept."""
    started = time.monotonic()
    out.witness_pending = False
    out.status, out.reason = "failed", None
    session.defer_witness = False
    try:
        await _witness_phase(session, store, day, out, plan)
    except WitnessDeferred:
        _defer(out)
    except WitnessThrottled as exc:
        if final:
            give_up_witness(out, f"{WITNESS_THROTTLED} ({exc.kind}, http 429)")
        else:
            _defer(out)
    except StoreStopped as exc:
        out.status, out.reason = "failed", exc.reason
    except RobotsDisallowed as exc:
        out.status, out.reason = "failed", f"robots.txt disallows {exc}"
    except httpx.HTTPError as exc:  # pragma: no cover - transport errors become StoreStopped
        out.status, out.reason = "failed", f"http error: {type(exc).__name__}"
    if out.witness_pending:
        if final:
            give_up_witness(out)
    elif out.complete:
        out.witness_deferred = "recovered"
    else:
        out.witness_deferred = f"failed: {out.reason}"
    _account(session, out, started)


async def retry_second_source(
    session: StoreSession,
    store: Store,
    day: date,
    first: StoreFetch,
    plan: CurrencyPlan | None = None,
) -> StoreFetch:
    """The second-source check of a store whose catalog was read on a runner refused
    for it, tried once more on the retry runner (INC-017, D-073): robots.txt and the
    configured host as for any read, then the day's sampled product's ``.js`` (and its
    page when the US-dollar proof is due), compared with the catalog read earlier in the
    run. Retried in place, never deferred. Returns this attempt only; the caller adds it
    to the store's first result."""
    started = time.monotonic()
    out = StoreFetch(store_id=store.id, host=store.host, observed_at=first.observed_at)
    out.products = first.products
    out.pages = first.pages
    out.witness_skipped = list(first.witness_skipped)
    out.currency_signal = first.currency_signal
    session.defer_witness = False
    try:
        await session.load_robots()
        if session.stopped_reason:
            out.status, out.reason = "failed", session.stopped_reason
        elif session.host.lower() != store.host.lower():
            out.status = "failed"
            out.reason = (
                f"{HOST_OUTSIDE_CONFIG} (served from {session.host}, configured {store.host})"
            )
        else:
            await _witness_phase(session, store, day, out, plan)
    except (WitnessThrottled, WitnessDeferred) as exc:
        kind = getattr(exc, "kind", None) or (exc.args[0] if exc.args else "product .js")
        out.status, out.reason = "failed", f"{WITNESS_THROTTLED} ({kind}, http 429)"
        out.catalog_kept = True
    except StoreStopped as exc:
        out.status, out.reason = "failed", exc.reason
    except RobotsDisallowed as exc:
        out.status, out.reason = "failed", f"robots.txt disallows {exc}"
    except httpx.HTTPError as exc:  # pragma: no cover - transport errors become StoreStopped
        out.status, out.reason = "failed", f"http error: {type(exc).__name__}"
    _account(session, out, started)
    return out


async def _fetch(
    session: StoreSession, store: Store, day: date, out: StoreFetch, plan: CurrencyPlan | None
) -> None:
    await session.load_robots()
    if session.stopped_reason:
        out.status, out.reason = "failed", session.stopped_reason
        return
    if session.host.lower() != store.host.lower():
        out.status = "failed"
        out.reason = f"{HOST_OUTSIDE_CONFIG} (served from {session.host}, configured {store.host})"
        return
    if plan is not None and plan.proof and plan.proof_host and session.host != plan.proof_host:
        out.currency_signal = f"host changed from {plan.proof_host} to {session.host}"
    if not await _catalog(session, out):
        out.status = "failed"
        return
    out.content_flags = screen_content(out.products, reviewed_titles=store.screen_reviewed)
    if out.content_flags:
        out.status = "excluded"
        out.reason = "excluded category: " + ", ".join(sorted(out.content_flags))
        return
    if plan is not None and plan.prev_prices and out.currency_signal is None:
        moved, matched = price_moves(out.products, plan.prev_prices)
        if matched >= SHIFT_MIN and moved >= SHIFT_SHARE * matched:
            out.currency_signal = f"prices moved on {moved} of {matched} variants"
    await _witness_phase(session, store, day, out, plan)


def _skipped_handles(out: StoreFetch) -> set[str]:
    return {entry.split(":", 1)[0] for entry in out.witness_skipped}


async def _witness_js_phase(
    session: StoreSession,
    store: Store,
    day: date,
    out: StoreFetch,
    remembered: str | None = None,
) -> bool:
    """The ``.js`` cross-check of the day's sample. False when no sampled product is on
    the storefront (the store fails). When the ``.js`` answers 429 and ``remembered``
    (the date of a recent match, D-070) is given, that match stands in: nothing more
    is asked of the store's product pages today."""
    # The day's sample, then the next products of the same order when a sampled
    # product is listed in /products.json but not on the storefront (INC-013).
    candidates = sample_products(out.products, store.id, day, SAMPLE_PER_STORE + WITNESS_TRIES - 1)
    skipped = _skipped_handles(out)
    for product in candidates:
        if len(out.witnesses) >= SAMPLE_PER_STORE:
            break
        if str(product["handle"]) in skipped:
            continue  # tried before a deferral: not on the storefront
        w = WitnessResult(product_id=int(product["id"]), handle=str(product["handle"]))
        try:
            code = await _witness_js(session, product, w)
        except (WitnessDeferred, WitnessThrottled):
            if remembered is None:
                raise  # nothing to fall back on: the store waits or fails
            out.js_memory = remembered
            out.witnesses = []
            return True
        if code in _NOT_ON_STOREFRONT:
            out.witness_skipped.append(f"{w.handle}: not on the storefront (http {code})")
            continue
        out.witnesses.append(w)
    if not out.witnesses and out.witness_skipped:
        codes = sorted({e.rsplit("(http ", 1)[-1].rstrip(")") for e in out.witness_skipped})
        out.status = "failed"
        out.reason = (
            "no second-source check: the sampled products are not on the storefront "
            f"(http {'/'.join(codes)})"
        )
        return False
    return True


async def _witness_phase(
    session: StoreSession,
    store: Store,
    day: date,
    out: StoreFetch,
    plan: CurrencyPlan | None = None,
) -> None:
    # The stored proof can stand in for today's page only without a change signal.
    usable = plan.proof if plan is not None and out.currency_signal is None else None
    # A recent .js match stands in for a refused .js only where the stored proof does
    # (D-070): with a valid US-dollar proof and no change signal.
    remembered = plan.js_checked if plan is not None and usable else None
    if not any(w.js == "match" for w in out.witnesses):
        out.witnesses = []
        out.js_memory = None
        if not await _witness_js_phase(session, store, day, out, remembered):
            return
    products = {int(p["id"]): p for p in out.products if p.get("id")}
    # products.json and .js come from the same backend: a .js that disagrees blocks the
    # store (D-019); its page is not needed then.
    bad = [f"{w.handle}: .js {w.js}" for w in out.witnesses if w.js != "match"]
    if bad:
        out.status, out.reason = "mismatch", "; ".join(bad)
        return
    due = None if plan is None else (out.currency_signal or plan.due)
    # Today's .js was refused: the page, the same refused class, is not asked either.
    page_refused = out.js_memory is not None and bool(due)
    if plan is None or due:
        for w in out.witnesses:
            if w.page != "not read":
                continue  # read before a deferral
            try:
                await _witness_page(session, products[w.product_id], w)
            except (WitnessDeferred, WitnessThrottled):
                if usable is None:
                    raise  # nothing proven to fall back on: the store waits or fails
                # The stored proof is still valid: the re-proof waits for a later run.
                w.page = "rate-limited"
                page_refused = True
    else:
        for w in out.witnesses:
            w.page = "not due"
    if not _currency_decided(out, plan, usable, due, page_refused):
        return
    out.jsonld_disagrees = [
        f"{w.handle}: {w.first_diff}" for w in out.witnesses if w.jsonld == "mismatch"
    ]
    out.status = "ok"


def _currency_decided(
    out: StoreFetch,
    plan: CurrencyPlan | None,
    usable: str | None,
    due: str | None,
    page_refused: bool,
) -> bool:
    """Whether the store's US-dollar prices are proven for this run (D-006, D-060). A
    non-USD page still holds the store in the batch guard; this only decides whether
    there is a proof at all."""
    if out.currencies:
        out.currency_check = "proven today"
        return True
    if plan is None:
        out.status, out.reason = "failed", "no currency proof on sampled product pages"
        return False
    if usable is not None:
        if not due:
            out.currency_check = f"proven {usable}"
        else:
            why = "product page rate-limited" if page_refused else "no currency on the page"
            if out.js_memory is not None:
                why = "product .js rate-limited"
            out.currency_check = f"proven {usable}; re-proof due ({due}) not done: {why}"
        return True
    page = next((w.page for w in out.witnesses), "not read")
    shown = "product page rate-limited" if page == "rate-limited" else f"product page {page}"
    if page == "read":
        shown = "the product page shows no currency"
    out.status, out.reason = "held", f"currency not proven: {due or 'no proof'}; {shown}"
    out.currency_check = "not proven"
    return False
