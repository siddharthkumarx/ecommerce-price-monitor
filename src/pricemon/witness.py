"""Parsers for the three price witnesses a Shopify storefront exposes.

* ``/products.json`` - the catalog (prices as decimal strings).
* ``/products/<handle>.js`` - one product (prices as integer cents).
* JSON-LD ``Product`` / ``ProductGroup`` on the product page (``priceCurrency``).

Only prices, availability and identifiers are read. Descriptions and images are
never kept.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from decimal import Decimal
from typing import Any

_LD_JSON = re.compile(
    r"<script[^>]*type\s*=\s*[\"']application/ld\+json[\"'][^>]*>(.*?)</script>",
    re.IGNORECASE | re.DOTALL,
)
_SHOPIFY_CURRENCY = re.compile(r"Shopify\.currency\s*=\s*\{[^}]*\"active\"\s*:\s*\"([A-Z]{3})\"")
_SHOPIFY_RATE = re.compile(
    r"Shopify\.currency\s*=\s*\{[^}]*\"rate\"\s*:\s*\"?([0-9]+(?:\.[0-9]+)?)\"?"
)


# Prices and ids are stored as 64-bit integers (DuckDB BIGINT, Parquet int64).
MAX_INT64 = 2**63 - 1


def price_to_cents(value: str | int | float | None) -> int | None:
    """Convert a Shopify decimal price string ("19.99") to integer cents; None for
    anything that is not a finite amount of whole cents that fits 64 bits (a catalog
    is input from outside: "Infinity", 1e400 or an object must not stop a run)."""
    if value is None or isinstance(value, bool) or not isinstance(value, str | int | float):
        return None
    try:
        dec = Decimal(str(value))
        if not dec.is_finite() or abs(dec) * 100 > MAX_INT64:
            return None
        cents = dec * 100
        # Not a whole number of cents, or so small that the product rounds to zero
        # (1e-999999999): no price, never "free".
        if cents != cents.to_integral_value() or (cents == 0 and dec != 0):
            return None
    except ArithmeticError:  # not a number, or an exponent the arithmetic cannot hold
        return None
    return int(cents)


def _walk(node: Any) -> Iterator[dict[str, Any]]:
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from _walk(value)
    elif isinstance(node, list):
        for item in node:
            yield from _walk(item)


def _types(node: dict[str, Any]) -> set[str]:
    raw = node.get("@type")
    if isinstance(raw, str):
        return {raw}
    if isinstance(raw, list):
        return {t for t in raw if isinstance(t, str)}
    return set()


def jsonld_blocks(html: str) -> list[Any]:
    """Return every parseable JSON-LD block in ``html``."""
    blocks: list[Any] = []
    for raw in _LD_JSON.findall(html):
        try:
            blocks.append(json.loads(raw, strict=False))
        except json.JSONDecodeError:
            continue
    return blocks


def jsonld_offers(html: str) -> list[dict[str, Any]]:
    """Return every ``Offer`` / ``AggregateOffer`` reachable from a Product node."""
    offers: list[dict[str, Any]] = []
    for block in jsonld_blocks(html):
        for node in _walk(block):
            if _types(node) & {"Offer", "AggregateOffer"}:
                offers.append(node)
    return offers


def jsonld_currencies(html: str) -> set[str]:
    """Currencies declared by JSON-LD offers on the page."""
    currencies: set[str] = set()
    for offer in jsonld_offers(html):
        cur = offer.get("priceCurrency")
        if isinstance(cur, str) and len(cur.strip()) == 3:
            currencies.add(cur.strip().upper())
    return currencies


def shopify_active_currency(html: str) -> str | None:
    """The presentment currency from the theme's ``Shopify.currency`` object."""
    match = _SHOPIFY_CURRENCY.search(html)
    return match.group(1) if match else None


def shopify_currency_rate(html: str) -> str | None:
    """The theme's ``Shopify.currency`` rate: how the page's prices were converted from the
    shop's own currency ("1.0" when the shop prices in the currency shown)."""
    match = _SHOPIFY_RATE.search(html)
    return match.group(1) if match else None


def is_products_payload(data: Any) -> bool:
    return isinstance(data, dict) and isinstance(data.get("products"), list)


_VARIANT_IN_URL = re.compile(r"[?&]variant=(\d+)")
JSONLD_AVAILABILITY = {
    "instock": "in_stock",
    "limitedavailability": "in_stock",
    "onlineonly": "in_stock",
    "outofstock": "out_of_stock",
    "soldout": "out_of_stock",
    "discontinued": "out_of_stock",
}


def offer_variant_id(offer: dict[str, Any]) -> int | None:
    """Shopify themes put ``?variant=<id>`` in each offer's ``url``."""
    url = offer.get("url")
    if isinstance(url, str):
        match = _VARIANT_IN_URL.search(url)
        if match:
            return int(match.group(1))
    return None


def offer_availability(offer: dict[str, Any]) -> str | None:
    """Map a schema.org availability URI to our fixed values; None when not comparable."""
    raw = offer.get("availability")
    if not isinstance(raw, str):
        return None
    return JSONLD_AVAILABILITY.get(raw.rstrip("/").rsplit("/", 1)[-1].lower())
