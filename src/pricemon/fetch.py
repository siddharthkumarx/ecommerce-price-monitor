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
import re
import time
import traceback
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal
from email.utils import parsedate_to_datetime
from typing import Any, Literal
from urllib.parse import quote

import httpx

from pricemon.addons import shop_products
from pricemon.moved import site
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
    shopify_currency_rate,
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
# "quarantined": not read this run, the store is read once a week (D-073).
FetchStatus = Literal["ok", "failed", "mismatch", "excluded", "resting", "held", "quarantined"]

# A change signal (D-060): this share of a store's matched variants (at least
# SHIFT_MIN) changed price since the live snapshot, the way a currency switch would
# look. A sitewide sale can trip it too; the cost is one product-page read. A store with
# fewer matched variants trips it when every one of them changed price (INC-026).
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
    # The live snapshot's "was" prices of this store (variant id -> cents), for the
    # check that tells a sale from a price list in another money (INC-034).
    prev_was: Mapping[int, int] | None = None
    # The date (YYYY-MM-DD) of the store's latest .js cross-check when it matched in
    # the last 7 days (D-070): it stands in when today's .js is refused.
    js_checked: str | None = None
    # The page that gave the stored proof showed the catalog's prices (INC-019).
    page_matched: bool = False


def price_moves(products: list[dict[str, Any]], prev: Mapping[int, int]) -> tuple[int, int]:
    """(variants whose price changed, variants matched) against the live snapshot."""
    moved = matched = 0
    for p in products:
        for v in p.get("variants") or []:
            old = prev.get(v["id"]) if _plain_id(v.get("id")) else None
            if old is None:
                continue
            matched += 1
            if price_to_cents(v.get("price")) != old:
                moved += 1
    return moved, matched


def prices_shifted(moved: int, matched: int) -> bool:
    """Whether a store's prices moved together since the live snapshot (D-060)."""
    if matched >= SHIFT_MIN:
        return moved >= SHIFT_SHARE * matched
    return matched > 0 and moved == matched


@dataclass
class WitnessResult:
    product_id: int
    handle: str
    js: str = "missing"  # match | mismatch | missing
    js_compared: int = 0
    js_price_diffs: int = 0
    js_stock_diffs: int = 0
    # Shared variants whose "was" price differs between the .js and /products.json: a
    # mismatch like a price difference (D-079, switched on with INC-035).
    js_compare_at_diffs: int = 0
    jsonld: str = "missing"  # match | mismatch | no_offers | missing
    jsonld_compared: int = 0
    jsonld_price_diffs: int = 0
    jsonld_stock_diffs: int = 0
    first_diff: str | None = None
    currencies: list[str] = field(default_factory=list)
    theme_currency: str | None = None
    # The theme's Shopify.currency rate: not "1.0" when the page shows prices converted
    # from the shop's own currency (battle of 10 Dec 2026, INC-017).
    theme_rate: str | None = None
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
    # Today's .js was refused and the store's .js match of this date (YYYY-MM-DD, the
    # last 7 days) stands in (D-070); None when the .js was read today or not needed.
    js_memory: str | None = None
    # The oldest ``Age`` header of the catalog's answers, in seconds; None when no answer
    # carried one (INC-028).
    catalog_age_s: int | None = None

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
            "js_memory": self.js_memory,
            "catalog_age_s": self.catalog_age_s,
        }


def sample_products(
    products: list[dict[str, Any]], store_id: str, day: date, n: int = SAMPLE_PER_STORE
) -> list[dict[str, Any]]:
    """Stable daily sample: rotates every day, reproducible for a given day."""

    def key(p: dict[str, Any]) -> str:
        return hashlib.sha256(f"{day.isoformat()}|{store_id}|{p['id']}".encode()).hexdigest()

    return sorted((p for p in products if _sampleable(p)), key=key)[:n]


# A catalog that rose by more than this share over the live data (from this many rows)
# points its daily .js check at a new product (D-084): the same as the guard's
# ``STORE_ROWS_RISE`` and ``STORE_ROWS_MIN`` (kept here: guard imports nothing of fetch).
RISE_SHARE = 0.20
RISE_MIN = 20


def new_variant_ids(products: list[dict[str, Any]], prev: Mapping[int, int]) -> set[int]:
    """The variant ids of the shop products (trade-only, D-083, and add-ons, D-091, left
    out) not in the live data."""
    return {
        int(v["id"])
        for p in shop_products(products)
        for v in p.get("variants") or []
        if isinstance(v, dict) and _plain_id(v.get("id")) and int(v["id"]) not in prev
    }


def witness_order(
    products: list[dict[str, Any]],
    store_id: str,
    day: date,
    n: int,
    prev: Mapping[int, int] | None = None,
) -> list[dict[str, Any]]:
    """The products tried for the day's ``.js`` check, in order. When the catalog rose
    by more than ``RISE_SHARE`` over the live data, its new products come first (in the
    day's order), so the one check of the day backs the rise (D-084): no extra request.
    Otherwise the day's sample, unchanged."""
    ordered = sample_products(products, store_id, day, len(products))
    if prev and len(prev) >= RISE_MIN:
        shop = shop_products(products)
        rows = sum(
            1
            for p in shop
            for v in p.get("variants") or []
            if isinstance(v, dict) and _plain_id(v.get("id"))
        )
        if rows > len(prev) * (1 + RISE_SHARE):
            shop_ids = {id(p) for p in shop}
            new = new_variant_ids(products, prev)

            def is_new(p: dict[str, Any]) -> bool:
                return id(p) in shop_ids and any(
                    isinstance(v, dict) and v.get("id") in new for v in p.get("variants") or []
                )

            ordered = [p for p in ordered if is_new(p)] + [p for p in ordered if not is_new(p)]
    return ordered[:n]


def _plain_id(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _sampleable(product: dict[str, Any]) -> bool:
    """A product the witness can re-read: an integer id, a text handle and variants
    (a catalog is input from outside; anything else is left to row validation)."""
    handle = product.get("handle")
    return bool(
        product.get("variants")
        and _plain_id(product.get("id"))
        and isinstance(handle, str)
        and handle.strip()
    )


def product_path(handle: str) -> str:
    """``/products/<handle>`` with the handle percent-encoded: a handle is the store's
    text, and no "/" or ".." in it may point the request at another path than the one
    robots.txt was asked about."""
    return f"/products/{quote(handle, safe='-_.~')}"


def _json(resp: httpx.Response) -> Any:
    try:
        return json.loads(resp.content)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None


# A catalog answer whose own ``Age`` header says a cache has held it this long is not a
# read of today: the run before came 24 hours ago, so the answer is the catalog that run
# read, or an older one. Publishing it would date yesterday's prices today (INC-028).
STALE_ANSWER_S = 20 * 3600
OLD_ANSWER = "not read today: its catalog answer is"


_AGE = re.compile(r"\+?([0-9]+)(?:\.[0-9]*)?")


def answer_age_s(resp: httpx.Response) -> int | None:
    """The seconds a cache held the answer, from its ``Age`` header; None without one.
    Two caches on the way can each add a value ("86400, 17"): the largest counts, and a
    value written "86400.0" or "+86400" is still that number (INC-032)."""
    ages = [
        int(found.group(1))
        for part in resp.headers.get("Age", "").split(",")
        if (found := _AGE.fullmatch(part.strip()))
    ]
    return max(ages) if ages else None


def answer_made_s(resp: httpx.Response, now: datetime) -> int | None:
    """The seconds since the answer was made, by its own ``Date`` header; None when it
    carries none that can be read. A cache that adds no ``Age`` still passes on the day
    its answer was made (INC-032)."""
    try:
        made = parsedate_to_datetime(resp.headers.get("Date", ""))
    except (TypeError, ValueError):
        return None
    if made.tzinfo is None:
        made = made.replace(tzinfo=UTC)
    return max(0, int((now - made).total_seconds()))


# The pages of one catalog come from one address. When one page of several is answered
# by another address (a redirect of that page alone), the rows read are two shops' rows
# under one store's name (INC-033). Every page from another address is a moved store,
# which ``pricemon.moved`` decides (D-082).
MIXED_ADDRESSES = "/products.json: its pages were answered from more than one address"


async def _catalog(session: StoreSession, out: StoreFetch) -> bool:
    served: set[str] = set()
    for page in range(1, MAX_PAGES + 1):
        resp = await session.get("/products.json", {"limit": PAGE_LIMIT, "page": page})
        out.pages = page
        data = _json(resp)
        if resp.status_code != 200 or not is_products_payload(data):
            out.reason = f"/products.json page {page}: http {resp.status_code}, not a catalog"
            return False
        served.add(site(resp.url.host))
        if len(served) > 1:
            out.reason = f"{MIXED_ADDRESSES} ({', '.join(sorted(served))})"
            return False
        age = answer_age_s(resp)
        if age is not None:
            out.catalog_age_s = max(out.catalog_age_s or 0, age)
        if age is not None and age >= STALE_ANSWER_S:
            out.reason = f"{OLD_ANSWER} {age // 3600} hours old (its Age header)"
            return False
        made = answer_made_s(resp, out.observed_at)
        if made is not None and made >= STALE_ANSWER_S:
            out.reason = f"{OLD_ANSWER} {made // 3600} hours old (its Date header)"
            return False
        batch = data["products"]
        out.products.extend(slim_product(p) for p in batch if isinstance(p, dict))
        if len(batch) < PAGE_LIMIT:
            return True
    out.reason = f"/products.json has more than {MAX_PAGES} pages"
    return False


def _was_cents(value: object) -> int | None:
    """The .js "was" price: integer cents, or None for none (null or 0)."""
    return value if isinstance(value, int) and not isinstance(value, bool) and value else None


def _variant_map(product: dict[str, Any]) -> dict[int, dict[str, Any]]:
    return {int(v["id"]): v for v in product["variants"] if _plain_id(v.get("id"))}


async def _witness_js(session: StoreSession, product: dict[str, Any], w: WitnessResult) -> int:
    """Compare the product's .js with the catalog; returns the HTTP status."""
    resp = await session.get(f"{product_path(w.handle)}.js")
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
        if _was_cents(v.get("compare_at_price")) != (
            price_to_cents(catalog[vid].get("compare_at_price")) or None
        ):
            w.js_compare_at_diffs += 1
    # A "was" price difference is a mismatch like a price difference (the switch-on rule
    # of D-079, switched on with INC-035: 15 published runs carried the count, 2,262
    # checks, none differed).
    if not w.js_compared or w.js_price_diffs or w.js_stock_diffs or w.js_compare_at_diffs:
        w.js = "mismatch"
    else:
        w.js = "match"
    return resp.status_code


async def _witness_page(session: StoreSession, product: dict[str, Any], w: WitnessResult) -> None:
    resp = await session.get(product_path(w.handle), expect="html")
    if resp.status_code != 200:
        w.jsonld = "missing"
        w.page = f"http {resp.status_code}"
        return
    w.page = "read"
    html = resp.text
    w.currencies = sorted(jsonld_currencies(html))
    w.theme_currency = shopify_active_currency(html)
    w.theme_rate = shopify_currency_rate(html)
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
    except StoreStopped as exc:
        out.status, out.reason = "failed", exc.reason
    except RobotsDisallowed as exc:
        out.status, out.reason = "failed", f"robots.txt disallows {exc}"
    except httpx.HTTPError as exc:  # pragma: no cover - transport errors become StoreStopped
        out.status, out.reason = "failed", f"http error: {type(exc).__name__}"
    except Exception as exc:
        _unexpected(out, exc)
    _account(session, out, started)
    return out


def unexpected_reason(exc: BaseException, doing: str = "") -> str:
    """ "unexpected error: TypeError at fetch.py:512": the error type and the place in
    this package, never the exception's text (it can quote the store's own content)."""
    where = ""
    for frame in reversed(traceback.extract_tb(exc.__traceback__)):
        if "pricemon" in frame.filename:
            where = f" at {frame.filename.rsplit('/', 1)[-1]}:{frame.lineno}"
            break
    return f"{UNEXPECTED}{' ' + doing if doing else ''}: {type(exc).__name__}{where}"


def _unexpected(out: StoreFetch, exc: Exception) -> None:
    """Anything no rule expects fails this store only; the trace goes to the job log."""
    traceback.print_exc()
    out.status, out.reason = "failed", unexpected_reason(exc)
    out.witness_pending = False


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
    if out.status in ("failed", "held") and not out.witness_pending:
        out.products = []


# A store whose second source (product .js or page) stayed rate-limited: not proven
# this run, its last good rows stay (INC-014, INC-015). Never counts towards a rest.
WITNESS_THROTTLED = "no second-source check: product pages rate-limited"
# A store not read because the shard's runner was refused for the catalog (R-01,
# D-064): the runner's limit, not the store's. Its pace and rest count never change.
RUNNER_REFUSED = "not read: the runner was refused"
# Reading or validating one store raised something no rule expects (a value of an
# unexpected type in its catalog, a bug): that store fails alone, with the error type
# and place in its reason, and the alert names it (grade review G-01).
UNEXPECTED = "unexpected error"
# A store served from a host other than its configured one (robots.txt redirected to
# another domain): perhaps another shop. Not read; its last good prices stay, and the
# owner sets the new host in config/stores.yml after checking it (D-067).
HOST_OUTSIDE_CONFIG = "not read: host outside config"


def give_up_witness(out: StoreFetch, why: str = WITNESS_THROTTLED) -> None:
    """A deferred witness check that cannot run: the store fails honestly and nothing
    unproven is published (D-006)."""
    out.witness_pending = False
    out.status, out.reason = "failed", why
    out.witness_deferred = f"failed: {why}"
    out.products, out.witnesses = [], []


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
    except Exception as exc:
        _unexpected(out, exc)
    if out.witness_pending:
        if final:
            give_up_witness(out)
    elif out.complete:
        out.witness_deferred = "recovered"
    else:
        out.witness_deferred = f"failed: {out.reason}"
    _account(session, out, started)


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
        if prices_shifted(moved, matched):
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
    prev: Mapping[int, int] | None = None,
) -> bool:
    """The ``.js`` cross-check of the day's sample. False when no sampled product is on
    the storefront (the store fails). When the ``.js`` answers 429 and ``remembered``
    (the date of a recent match, D-070) is given, that match stands in: nothing more
    is asked of the store's product pages today."""
    # The day's sample, then the next products of the same order when a sampled
    # product is listed in /products.json but not on the storefront (INC-013).
    # A catalog that rose checks a new product first (D-084).
    candidates = witness_order(
        out.products, store.id, day, SAMPLE_PER_STORE + WITNESS_TRIES - 1, prev
    )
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
        prev = plan.prev_prices if plan is not None else None
        if not await _witness_js_phase(session, store, day, out, remembered, prev):
            return
    products = {int(p["id"]): p for p in out.products if _plain_id(p.get("id"))}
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


# The product page shows prices converted from the shop's own currency, and they differ
# from the catalog's: the page's currency says nothing about the catalog's (INC-017).
CONVERTED = "the page shows converted prices that differ from the catalog"


def converted_mismatch(w: WitnessResult) -> bool:
    """The page's prices were converted (a theme rate other than 1) and its offers differ
    from the catalog: the catalog is in the shop's own currency, not the page's."""
    if w.jsonld != "mismatch" or w.theme_rate is None:
        return False
    try:
        return Decimal(w.theme_rate) != 1
    except ArithmeticError:
        return False


# The catalog's prices moved together, and the product page, which showed the catalog's
# prices when it was last read, shows none of them today: the catalog is not the price
# list a US shopper sees (a catalog converted for this visitor, say), so the page's
# dollars say nothing about it (INC-019).
MOVED_AWAY = "the catalog's prices moved and the product page shows none of them"
PRICES_MOVED = "prices moved on "


def page_shows_none(w: WitnessResult) -> bool:
    """Every price the page's offers gave differs from the catalog's."""
    return (
        w.jsonld == "mismatch"
        and w.jsonld_compared > 0
        and w.jsonld_price_diffs >= w.jsonld_compared
    )


# The catalog's prices moved together and its "was" prices moved by the same factor. A
# sale moves the price and leaves the "was" price where it is (on every recorded day of a
# store-wide price move up to 23 Dec 2026 not one "was" price moved along); a price list
# in another money moves both. A product page that shows the catalog's prices today
# settles it: the US shopper sees them. Without one (a page with no price to compare, or
# one that never shows the catalog's prices), the page's dollars say nothing about this
# catalog (INC-034).
RESCALED = (
    'the catalog\'s prices and "was" prices moved by one factor and no product page '
    "shows the catalog's prices"
)
WAS_ALONG_MIN = 3
WAS_ALONG_SHARE = 0.8
# Converted prices are rounded one by one (to .00 or .99), so the two factors of one
# option differ a little, more on a cheap one.
WAS_ALONG_TOLERANCE = 0.05


def was_moved_along(
    products: list[dict[str, Any]], prev_prices: Mapping[int, int], prev_was: Mapping[int, int]
) -> tuple[int, int]:
    """(options whose "was" price moved by the factor of their price, options whose price
    moved and that had a "was" price before and have one now)."""
    along = both = 0
    for p in products:
        for v in p.get("variants") or []:
            if not _plain_id(v.get("id")):
                continue
            old, old_was = prev_prices.get(v["id"]), prev_was.get(v["id"])
            now, now_was = (
                price_to_cents(v.get("price")),
                price_to_cents(v.get("compare_at_price")),
            )
            if not old or not old_was or not now or not now_was or now == old:
                continue
            both += 1
            if (
                now_was != old_was
                and abs((now_was / old_was) / (now / old) - 1) <= WAS_ALONG_TOLERANCE
            ):
                along += 1
    return along, both


def rescaled(out: StoreFetch, plan: CurrencyPlan | None) -> bool:
    """The catalog's prices moved since the live snapshot, the "was" prices moved by the
    same factor, and no product page of today shows the catalog's prices (INC-034)."""
    if plan is None or not plan.prev_prices or not plan.prev_was:
        return False
    if not (out.currency_signal or "").startswith(PRICES_MOVED):
        return False
    if any(w.jsonld == "match" for w in out.witnesses):
        return False
    along, both = was_moved_along(out.products, plan.prev_prices, plan.prev_was)
    return along >= WAS_ALONG_MIN and along >= WAS_ALONG_SHARE * both


def moved_away(out: StoreFetch, plan: CurrencyPlan | None) -> bool:
    """The catalog's prices moved since the live snapshot and a page that agreed with the
    catalog before agrees with none of them now (INC-019). A store whose page never
    shows the catalog's prices (a discount app) is not meant: its page proves dollars as
    before."""
    return (
        plan is not None
        and plan.page_matched
        and (out.currency_signal or "").startswith(PRICES_MOVED)
        and any(page_shows_none(w) for w in out.witnesses)
    )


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
    if any(converted_mismatch(w) for w in out.witnesses):
        # No proof: the page's currency is not the catalog's (INC-017). The store keeps its
        # last good rows, and the stored proof does not stand in (currency.py).
        out.status, out.reason = "held", f"currency not proven: {CONVERTED}"
        out.currency_check = "not proven"
        return False
    if moved_away(out, plan):
        # No proof either: the page and the catalog show two price lists (INC-019).
        out.status, out.reason = "held", f"currency not proven: {MOVED_AWAY}"
        out.currency_check = "not proven"
        return False
    if rescaled(out, plan):
        # Nor here: the whole price list was multiplied, and no page shows it (INC-034).
        out.status, out.reason = "held", f"currency not proven: {RESCALED}"
        out.currency_check = "not proven"
        return False
    if out.currencies:
        # USD proves it; any other currency is read today too, and the batch guard
        # holds the store (D-006). The label says which (review R-17).
        read = sorted(out.currencies)
        out.currency_check = "proven today" if read == ["USD"] else f"read today: {', '.join(read)}"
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
