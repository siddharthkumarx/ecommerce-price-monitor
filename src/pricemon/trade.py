"""Products sold only to trade or wholesale customers never enter the public data (D-083).

A shopper cannot buy them at the price the catalog shows, so a public price or stock
value for them is wrong data. A product is trade-only when:

* one of its tags is a trade-only tag (``wholesale-only``, ``trade only``, ...);
* its title or its handle names it a wholesale product (the word ``wholesale``, or
  ``trade only``/``trade-only``, never ``fair trade``);
* its description, which the product page shows, says it is sold only to approved
  (or registered) trade or wholesale customers.

A tag that only says ``wholesale`` is not enough: stores also use it on retail products
they sell to cafes as well (owner question in D-083).

The description is read once, while the catalog page is parsed
(:func:`pricemon.normalize.slim_product`), and only the yes/no answer is kept: no
description text is stored.
"""

from __future__ import annotations

import html
import re
from collections.abc import Iterable, Mapping
from typing import Any

# The key :func:`pricemon.normalize.slim_product` keeps for the description's answer.
TEXT_KEY = "trade_only_text"

TAGS = frozenset(
    {
        "wholesale-only",
        "wholesale only",
        "wholesale_only",
        "wholesaleonly",
        "trade-only",
        "trade only",
        "trade_only",
        "tradeonly",
    }
)
# "wholesale" as a word of a title or a handle ("(Wholesale)", "WHOLESALE - ...",
# "...-wholesale"); "wholesaler" or "wholesalers" too.
_WHOLESALE_WORD = re.compile(r"(?<![a-z])wholesal(?:e|er|ers)(?![a-z])", re.IGNORECASE)
# "trade only" / "trade-only", never "fair trade only".
_TRADE_ONLY = re.compile(r"(?<!fair[ -])(?<![a-z])trade[ _-]only(?![a-z])", re.IGNORECASE)
_WHO = r"(?:trade|wholesale)"
_WHOM = r"(?:customers?|accounts?|account holders?|partners?|buyers?|clients?|resellers?)"
_GATE = r"(?:approved|registered|verified|licensed|authori[sz]ed|qualified)"
_PAGE_SAYS = [
    # "for approved wholesale customers only", "approved trade accounts only"
    rf"\b(?:{_GATE}\s+)?{_WHO}\s+{_WHOM}\s+only\b",
    # "sold only to approved trade customers", "available only to registered wholesale
    # accounts", "only available to wholesale partners"
    rf"\b(?:sold|available|offered|open|reserved)\s+(?:only|exclusively)\s+(?:to|for)\s+"
    rf"(?:our\s+)?(?:{_GATE}\s+)?{_WHO}\s+{_WHOM}\b",
    rf"\bonly\s+(?:sold|available|offered)\s+(?:to|for)\s+(?:our\s+)?(?:{_GATE}\s+)?"
    rf"{_WHO}\s+{_WHOM}\b",
    # "wholesale only", "trade-only product"
    r"(?<!fair[ -])\b(?:wholesale|trade)[ -]only\b",
    # "requires an approved wholesale account", "log in to your wholesale account to buy"
    rf"\b(?:requires?|need)\s+(?:an?\s+)?(?:{_GATE}\s+)?(?:trade|wholesale)\s+account\b",
]
_PAGE_RE = re.compile("|".join(f"(?:{p})" for p in _PAGE_SAYS), re.IGNORECASE)
_TAG = re.compile(r"<[^>]*>")
_SPACE = re.compile(r"\s+")


def page_says_trade_only(body_html: object) -> bool:
    """Whether a product description says the product is sold only to trade or
    wholesale customers (tags and entities removed, spaces folded)."""
    if not isinstance(body_html, str) or not body_html:
        return False
    text = _SPACE.sub(" ", html.unescape(_TAG.sub(" ", body_html)))
    return bool(_PAGE_RE.search(text))


def _text_says(text: object) -> bool:
    if not isinstance(text, str):
        return False
    # Spaces folded, so "fair  trade only" stays a fair-trade product.
    text = _SPACE.sub(" ", html.unescape(text))
    return bool(_WHOLESALE_WORD.search(text) or _TRADE_ONLY.search(text))


def row_reason(handle: object, title: object) -> str | None:
    """Why a row is trade-only from its handle and title alone (the snapshot's
    columns), or None."""
    if _text_says(title):
        return "title says wholesale or trade only"
    if _text_says(handle):
        return "handle says wholesale or trade only"
    return None


def _tags(product: Mapping[str, Any]) -> list[str]:
    tags = product.get("tags")
    if isinstance(tags, str):  # some catalogs give one comma-separated string
        tags = tags.split(",")
    if not isinstance(tags, list):
        return []
    return [_SPACE.sub(" ", t.strip().lower()) for t in tags if isinstance(t, str)]


def product_reason(product: Mapping[str, Any]) -> str | None:
    """Why a catalog product (as :func:`pricemon.normalize.slim_product` keeps it) is
    trade-only, or None."""
    if any(t in TAGS for t in _tags(product)):
        return "tagged trade or wholesale only"
    reason = row_reason(product.get("handle"), product.get("title"))
    if reason:
        return reason
    if product.get(TEXT_KEY) is True:
        return "page says approved trade or wholesale customers only"
    return None


def split(
    products: Iterable[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """(products for the public data, trade-only products left out)."""
    kept: list[dict[str, Any]] = []
    left: list[dict[str, Any]] = []
    for p in products:
        (left if product_reason(p) else kept).append(p)
    return kept, left


def variant_count(products: Iterable[Mapping[str, Any]]) -> int:
    return sum(len(p.get("variants") or []) for p in products)
