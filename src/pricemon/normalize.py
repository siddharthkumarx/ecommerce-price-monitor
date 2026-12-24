"""Turn raw Shopify catalog JSON into validated :class:`VariantRow` objects.

* Prices: decimal strings to integer cents (no floats anywhere).
* Times: one UTC ``observed_at`` per store fetch.
* ``compare_at_price`` below the price is a stale merchant value: it is dropped
  and counted (docs/decisions.md, D-007).
* $0 variants (free gifts, samples, add-ons) are out of scope (price > 0) and
  counted as ``free``, not as rejects (D-018).
* Rows that still fail validation are rejected and counted, never repaired.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from pydantic import ValidationError

from pricemon.models import VariantRow
from pricemon.trade import TEXT_KEY as TRADE_TEXT_KEY
from pricemon.trade import page_says_trade_only
from pricemon.witness import price_to_cents

MAX_EXAMPLES = 5

# Fields kept from /products.json. Everything else (body_html, images, options,
# vendor, timestamps) is discarded as soon as the page is parsed.
PRODUCT_FIELDS = ("id", "handle", "title", "product_type", "tags")
VARIANT_FIELDS = ("id", "title", "price", "compare_at_price", "available")


def slim_product(raw: dict[str, Any]) -> dict[str, Any]:
    """Keep only the fields the pipeline uses (no descriptions, no images). Of the
    description only one answer is kept: whether it says the product is sold only to
    trade or wholesale customers (D-083)."""
    product = {k: raw.get(k) for k in PRODUCT_FIELDS}
    product[TRADE_TEXT_KEY] = page_says_trade_only(raw.get("body_html"))
    variants = raw.get("variants")
    product["variants"] = [
        {k: v.get(k) for k in VARIANT_FIELDS}
        for v in (variants if isinstance(variants, list) else [])
        if isinstance(v, dict)
    ]
    return product


@dataclass
class NormalizeStats:
    rows: int = 0
    free: int = 0
    rejected: int = 0
    compare_at_ignored: int = 0
    # A variant listed again (under a second product, or on a later page): its first
    # copy is kept, so it is counted apart from rejects and the guard's reject share
    # does not see it (D-037).
    duplicates: int = 0
    # The variant ids listed today that gave no row: a $0 price or a rejected row. A row
    # the data already holds for one of them is not "removed": the store still lists it
    # (INC-021).
    left_out: set[int] = field(default_factory=set)
    examples: list[str] = field(default_factory=list)

    def reject(self, message: str) -> None:
        self.rejected += 1
        if len(self.examples) < MAX_EXAMPLES:
            self.examples.append(message[:200])


_AVAILABILITY: dict[bool, str] = {True: "in_stock", False: "out_of_stock"}


def _variant_id(value: Any) -> int | None:
    """A variant id as the rows hold it; None for anything that is no whole number."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.isascii() and value.isdigit():
        return int(value)
    return None


def _title(value: Any) -> str:
    return value.strip()[:255] if isinstance(value, str) else ""


def normalize_products(
    store_id: str, products: list[dict[str, Any]], observed_at: datetime
) -> tuple[list[VariantRow], NormalizeStats]:
    stats = NormalizeStats()
    rows: list[VariantRow] = []
    seen: set[int] = set()
    listed: set[object] = set()
    for product in products:
        variants = product.get("variants")
        for variant in variants if isinstance(variants, list) else []:
            if not isinstance(variant, dict):
                stats.reject("variant: not an object")
                continue
            # A variant listed again keeps its first copy, whatever that copy was (D-037).
            # Only a plain id can be listed twice; any other value is rejected below.
            raw_id = variant.get("id")
            plain_id = isinstance(raw_id, int | str)
            if plain_id and raw_id in listed:
                stats.duplicates += 1
                continue
            if plain_id:
                listed.add(raw_id)
            price = price_to_cents(variant.get("price"))
            listed_id = _variant_id(raw_id)
            if price == 0:
                # Free gifts, samples and add-ons: out of scope (price > 0), not an error.
                stats.free += 1
                if listed_id is not None:
                    stats.left_out.add(listed_id)
                continue
            raw_compare = variant.get("compare_at_price")
            compare_at = price_to_cents(raw_compare)
            if compare_at is None and raw_compare not in (None, ""):
                # A "was" price that is no amount: dropped and counted like a stale one,
                # so the row and its price stay (D-007).
                stats.compare_at_ignored += 1
            if compare_at is not None and price is not None and compare_at < price:
                compare_at = None
                stats.compare_at_ignored += 1
            if compare_at == 0:
                compare_at = None
            available = variant.get("available")
            if isinstance(available, bool):
                available = _AVAILABILITY[available]
            try:
                row = VariantRow.model_validate(
                    {
                        "store_id": store_id,
                        "product_id": product.get("id"),
                        "variant_id": variant.get("id"),
                        "handle": product.get("handle"),
                        "product_title": _title(product.get("title")),
                        "variant_title": _title(variant.get("title")),
                        "price_cents": price,
                        "compare_at_cents": compare_at,
                        "availability": available,
                        "observed_at": observed_at,
                    }
                )
            except ValidationError as exc:
                first = exc.errors()[0]
                where = ".".join(str(p) for p in first["loc"]) or "row"
                stats.reject(f"variant {variant.get('id')}: {where}: {first['msg']}")
                if listed_id is not None:
                    stats.left_out.add(listed_id)
                continue
            if row.variant_id in seen:
                stats.duplicates += 1
                continue
            seen.add(row.variant_id)
            rows.append(row)
    stats.rows = len(rows)
    return rows, stats
