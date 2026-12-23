"""Add-ons, fees and test listings never enter the public data (D-091).

A Shopify catalog lists more than products. Apps put their own items in it (a shipping
protection with one option per cart value, an extended warranty with one per price
band), and stores leave test listings, fees, donations and gifts that come free with an
order. None of them is a product a shopper compares, and their prices ("49,999.00" for a
protection plan, "0.01" for a round-up) are not shop prices. On 23 Dec 2026 they were
about 2,000 of the 109,845 live rows.

An item is left out when:

* its title names a cart add-on: shipping, order or package protection or insurance, a
  protection plan, an extended warranty, a repair plan sold by price band;
* its title names a fee, a shipping charge, a price difference, a donation or a carbon
  offset;
* its title says it is a test listing, is for internal use only or is a free gift;
* its product type is one of :data:`TYPES`.

A repair service, a gift card, a gift box, a sample a shopper can order, a "test kit" and
a product that comes with a warranty stay: they are bought at the price shown.
"""

from __future__ import annotations

import html
import re
from collections.abc import Iterable, Mapping
from typing import Any

from pricemon import trade

_SPACE = re.compile(r"\s+")

# What may follow the words of a rule: nothing, a mark, a number, or a word that goes on
# about the add-on ("by Route", "with Accident Coverage"). Another noun makes it a product:
# "Protection Plan Journal", "Package Protection Bag", "Donation Tote".
_TAIL = r"(?=\s*(?:$|[-\u2013:,(|]|(?:with|by|for|from|to|under|via|plans?)\b|\$?\d))"

_ADD_ON = [
    # "Shipping Protection", "Route Package Protection", "ShipInsure Package Protection"
    r"\b(?:shipping|shipment|order|package|parcel|delivery|checkout)\s+(?:protection|insurance)\b",
    r"\bshipinsure\b",
    # "Extend Protection Plan", "Mulberry Protection"
    r"\bprotection\s+plans?\b",
    r"\bmulberry\s+protection\b",
    r"\bworry[- ]free\s+(?:purchase|delivery|shipping)\b",
    r"\bextended\s+warrant(?:y|ies)\b",
    r"^warranty\s+(?:claim|plan|extension|upgrade)s?\b",
    # "2 Year Product Repair under $1,000.00 (ACC + PREPAID)", "... Upsell Under $250.00"
    r"^\d+\s+year\s+product\s+repair(?:\s+upsell)?\b",
]
_CHARGE = [
    r"\bshipping\s?charges?\b",
    r"^price\s+(?:difference|adjustment)s?\b",
    # "$25 Repair Fee", "Upgrade Fee", "Minimum Denim Service Fee": the title ends there
    r"(?<!\bno )\bfee(?=\s*(?:\([^)]*\))?$)",
    r"^donat(?:ion|e)\b",
    r"^(?:carbon|climate)[- ]neutral\s+(?:order|shipping|shipment|delivery)\b",
]
_NOT_FOR_SALE = [
    r"^m?test(?:ing)?(?:\s+(?:item|product|listing|assortment|only))?(?:\s+\d+)?$",
    r"^\d+\s+test$",
    r"\btest\s+(?:product|listing)\b",
    r"^bundles?\s+test\b",
    r"\binternal\s+use(?:\s+only)?\b",
    r"\bdo\s+not\s+(?:buy|purchase|order)\b",
    r"^free\s+gift\b",
    r"[-\u2013(]\s*free\s+gift\)?$",
]


def _rule(words: list[str]) -> re.Pattern[str]:
    return re.compile(f"(?:{'|'.join(words)}){_TAIL}", re.IGNORECASE)


CART_ADD_ON = "cart add-on"
_RULES = (
    (CART_ADD_ON, _rule(_ADD_ON)),
    ("fee, charge or donation", _rule(_CHARGE)),
    ("test, internal or free-gift listing", _rule(_NOT_FOR_SALE)),
)
# "Solar Panel with Extended Warranty": a product that brings one along, not the add-on.
_COMES_WITH = re.compile(
    r"(?:\b(?:with|incl(?:udes|uding|\.)?|plus|and)\b|[+&])[^:]*$", re.IGNORECASE
)
# Product types the add-on apps write; whole values only.
TYPES = frozenset(
    {
        "insurance",
        "order protection",
        "package protection",
        "protection plan",
        "protection plans",
        "shipping insurance",
        "shipping protection",
        "warranty",
        "warranties",
    }
)


def title_reason(title: object) -> str | None:
    """Why an item is no product a shopper buys at its price, from its title alone (the
    snapshot's column), or None."""
    if not isinstance(title, str):
        return None
    text = _SPACE.sub(" ", html.unescape(title)).strip()
    for why, pattern in _RULES:
        found = pattern.search(text)
        if found and not (why == CART_ADD_ON and _COMES_WITH.search(text[: found.start()])):
            return why
    return None


def product_reason(product: Mapping[str, Any]) -> str | None:
    """The same for a catalog product (:func:`pricemon.normalize.slim_product`)."""
    kind = product.get("product_type")
    if isinstance(kind, str) and _SPACE.sub(" ", kind.strip().lower()) in TYPES:
        return CART_ADD_ON
    return title_reason(product.get("title"))


def split(
    products: Iterable[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """(products for the public data, trade-only products (D-083), add-ons and the like).
    A trade-only product is counted there, whatever its title says."""
    kept: list[dict[str, Any]] = []
    trade_only: list[dict[str, Any]] = []
    others: list[dict[str, Any]] = []
    for p in products:
        if trade.product_reason(p):
            trade_only.append(p)
        elif product_reason(p):
            others.append(p)
        else:
            kept.append(p)
    return kept, trade_only, others


def shop_products(products: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """The products of a catalog that enter the public data."""
    return split(products)[0]
