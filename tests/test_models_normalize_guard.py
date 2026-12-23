from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from pricemon.guard import PrevVersion, accept_repeat, check_batch
from pricemon.models import VariantRow
from pricemon.normalize import normalize_products, slim_product

T0 = datetime(2026, 11, 4, 6, 17, tzinfo=UTC)


def _row(variant_id: int, price: int, store: str = "s", **kw: object) -> VariantRow:
    data: dict[str, object] = {
        "store_id": store,
        "product_id": 1,
        "variant_id": variant_id,
        "handle": "tee",
        "product_title": "Tee",
        "variant_title": "S",
        "price_cents": price,
        "compare_at_cents": None,
        "availability": "in_stock",
        "observed_at": T0,
    }
    data.update(kw)
    return VariantRow.model_validate(data)


# -- model ----------------------------------------------------------------------
def test_model_rules() -> None:
    assert _row(1, 2800, compare_at_cents=3500).discounted
    assert not _row(1, 2800, compare_at_cents=2800).discounted
    with pytest.raises(ValidationError, match="compare_at_cents must be >= price_cents"):
        _row(1, 2800, compare_at_cents=2000)
    with pytest.raises(ValidationError):
        _row(1, 0)
    with pytest.raises(ValidationError):
        _row(1, 2800, availability="preorder")
    with pytest.raises(ValidationError, match="UTC"):
        _row(1, 2800, observed_at=T0.astimezone(timezone(timedelta(hours=-5))))
    with pytest.raises(ValidationError):
        _row(1, 2800, observed_at=datetime(2026, 11, 4, 6, 17))  # naive
    with pytest.raises(ValidationError):
        _row(1, 28.00)  # type: ignore[arg-type]  # strict: no floats


# -- normalize --------------------------------------------------------------------
def test_slim_product_drops_descriptions_and_images() -> None:
    raw = {
        "id": 1,
        "handle": "tee",
        "title": "Tee",
        "body_html": "<p>long description</p>",
        "images": [{"src": "https://cdn.example/x.jpg"}],
        "product_type": "Shirt",
        "tags": ["cotton"],
        "variants": [{"id": 9, "title": "S", "price": "28.00", "featured_image": {"src": "x"}}],
    }
    slim = slim_product(raw)
    assert "body_html" not in slim
    assert "images" not in slim
    assert "featured_image" not in slim["variants"][0]


def test_normalize_cents_compare_at_and_rejects() -> None:
    products = [
        {
            "id": 1,
            "handle": "tee",
            "title": " Tee ",
            "variants": [
                {
                    "id": 11,
                    "title": "S",
                    "price": "28.00",
                    "compare_at_price": "35.00",
                    "available": True,
                },
                {
                    "id": 12,
                    "title": "M",
                    "price": "28.00",
                    "compare_at_price": "20.00",
                    "available": False,
                },
                {
                    "id": 13,
                    "title": "L",
                    "price": "0.00",
                    "compare_at_price": None,
                    "available": True,
                },
                {
                    "id": 14,
                    "title": "XL",
                    "price": "28.00",
                    "compare_at_price": "",
                    "available": None,
                },
                {
                    "id": 11,
                    "title": "dup",
                    "price": "28.00",
                    "compare_at_price": None,
                    "available": True,
                },
            ],
        }
    ]
    rows, stats = normalize_products("s", products, T0)
    assert [(r.variant_id, r.price_cents, r.compare_at_cents, r.availability) for r in rows] == [
        (11, 2800, 3500, "in_stock"),
        (12, 2800, None, "out_of_stock"),
    ]
    assert rows[0].product_title == "Tee"
    assert stats.compare_at_ignored == 1
    assert stats.free == 1  # the $0.00 variant: out of scope, not an error
    # The duplicate keeps its first copy and is not a reject (D-037).
    assert stats.rejected == 1
    assert stats.duplicates == 1
    assert not any("duplicate" in e for e in stats.examples)


# -- guard ------------------------------------------------------------------------
def _prev(prices: dict[int, int]) -> dict[int, PrevVersion]:
    return {vid: PrevVersion(price_cents=p) for vid, p in prices.items()}


def test_black_friday_sale_passes() -> None:
    prev = {"s": _prev(dict.fromkeys(range(1, 101), 5000))}
    cur = {
        "s": [_row(i, 3500, compare_at_cents=5000) for i in range(1, 81)]
        + [_row(i, 5000) for i in range(81, 101)]
    }
    result = check_batch(cur, prev, {}, {})
    assert not result.held
    assert result.price_changed == 80


def test_unit_error_holds() -> None:
    prev = {"s": _prev(dict.fromkeys(range(1, 251), 5000))}
    cur = {"s": [_row(i, 50) for i in range(1, 251)]}  # dollars read as cents
    result = check_batch(cur, prev, {}, {})
    # Held by its own check, the store is left out of the run-wide checks (D-062).
    assert result.keys == ["suspicious:s"]
    assert result.held_stores == {"s": [result.holds[0].message]}
    assert result.run_holds == []


def test_run_wide_checks_look_at_the_stores_that_would_publish() -> None:
    """Small moves in many stores, none over its own threshold, still hold the run."""
    prev = {f"s{k}": _prev(dict.fromkeys(range(1, 61), 5000)) for k in range(5)}
    # 10 of 60 rows per store at 0.01x: under the store's 20 %, over the run's 5 %.
    cur = {
        f"s{k}": [_row(i, 50 if i <= 10 else 5000, store=f"s{k}") for i in range(1, 61)]
        for k in range(5)
    }
    result = check_batch(cur, prev, {}, {})
    assert result.held_stores == {}
    assert [h.key for h in result.run_holds] == ["suspicious:run"]


def test_store_holds_on_many_stores_hold_the_run() -> None:
    prev = {f"s{k}": _prev(dict.fromkeys(range(1, 21), 5000)) for k in range(4)}
    cur = {f"s{k}": [_row(i, 50, store=f"s{k}") for i in range(1, 21)] for k in range(3)}
    cur["s3"] = [_row(i, 5000, store="s3") for i in range(1, 21)]
    result = check_batch(cur, prev, {}, {})
    assert sorted(result.held_stores) == ["s0", "s1", "s2"]
    assert "store_holds:run" in [h.key for h in result.run_holds]


def test_a_repeated_store_shrink_is_accepted_for_that_store_only() -> None:
    prev = {"a": _prev(dict.fromkeys(range(1, 41), 1000)), "b": _prev({1: 1000})}
    cur = {"a": [_row(i, 1000, store="a") for i in range(1, 11)], "b": [_row(1, 1000, store="b")]}
    before = [{"key": "rows_drop:a", "message": "a: rows fell from 40 to 10", "rows_now": 10}]
    result = check_batch(cur, prev, {}, {"b": ["CAD"]}, before)
    assert [h.key for h in result.accepted] == ["rows_drop:a"]
    assert list(result.held_stores) == ["b"]  # a currency hold is never accepted (D-041)


def test_sitewide_sale_with_compare_at_is_not_a_mass_change() -> None:
    prev = {"s": _prev(dict.fromkeys(range(1, 251), 5000))}
    cur = {"s": [_row(i, 3000, compare_at_cents=5000) for i in range(1, 251)]}
    result = check_batch(cur, prev, {}, {})
    assert result.price_changed == 250
    assert result.unexplained == 0
    assert not result.held


def test_a_short_catalog_in_most_stores_is_held_at_the_first_and_the_second_read() -> None:
    """Six stores in ten serve three rows in five, the others 17 in 20, which no check of
    one store minds. The first read is held because so many stores are held at once; at
    the second read each store's shrink is a repeat and accepted, and the run's own row
    count holds it (storm-1223: the day of ``store_holds:run`` and ``rows_drop:run``)."""
    stores = [f"s{k}" for k in range(10)]
    prev = {s: _prev(dict.fromkeys(range(1, 101), 1000)) for s in stores}
    cur = {
        s: [_row(i, 1000, store=s) for i in range(1, 61 if k < 6 else 86)]
        for k, s in enumerate(stores)
    }
    first = check_batch(cur, prev, {}, {})
    assert sorted(first.held_stores) == stores[:6]
    assert [h.key for h in first.faults] == ["store_holds:run"]
    assert first.held
    before = [{"key": h.key, "message": h.message, "rows_now": h.rows_now} for h in first.holds]
    second = check_batch(cur, prev, {}, {}, before)
    assert [h.key for h in second.accepted] == [f"rows_drop:{s}" for s in stores[:6]]
    assert [h.key for h in second.faults] == ["rows_drop:run"]
    assert second.held


def test_a_sale_does_not_explain_a_price_whose_was_price_moved_too() -> None:
    """Every amount of a catalog times 1.35, as when it is priced for a visitor from
    abroad: the rows on sale move with their "was" price, and no sale explains that."""
    prev = {"s": {i: PrevVersion(price_cents=3000, compare_at_cents=5000) for i in range(1, 251)}}
    cur = {"s": [_row(i, 4050, compare_at_cents=6750) for i in range(1, 251)]}
    result = check_batch(cur, prev, {}, {})
    assert result.price_changed == 250
    assert result.unexplained == 250
    assert [h.key for h in result.run_holds] == ["mass_change:run"]


def test_a_sale_that_deepens_or_ends_is_still_explained() -> None:
    prev = {"s": {i: PrevVersion(price_cents=3000, compare_at_cents=5000) for i in range(1, 251)}}
    deeper = {"s": [_row(i, 2500, compare_at_cents=5000) for i in range(1, 251)]}
    ended = {"s": [_row(i, 5000) for i in range(1, 251)]}
    for cur in (deeper, ended):
        result = check_batch(cur, prev, {}, {})
        assert result.price_changed == 250
        assert result.unexplained == 0
        assert not result.held


def test_run_wide_shares_need_a_minimum_sample() -> None:
    prev = {"s": _prev(dict.fromkeys(range(1, 6), 5000))}
    cur = {"s": [_row(i, 4000) for i in range(1, 6)]}
    assert check_batch(cur, prev, {}, {}).keys == []


def test_row_drop_currency_and_rejects_hold() -> None:
    prev = {"a": _prev(dict.fromkeys(range(1, 41), 1000)), "b": _prev({1: 1000})}
    cur = {"a": [_row(i, 1000, store="a") for i in range(1, 11)], "b": [_row(1, 1000, store="b")]}
    result = check_batch(cur, prev, {"b": 1}, {"b": ["CAD"]})
    # Store holds only: both stores are held, the run-wide checks see no store (D-062).
    assert result.keys == ["currency:b", "rejects:b", "rows_drop:a"]
    assert sorted(result.held_stores) == ["a", "b"]


def test_small_store_drop_is_not_a_hold() -> None:
    prev = {"s": _prev(dict.fromkeys(range(1, 11), 1000))}
    cur = {"s": [_row(1, 1000)]}
    keys = check_batch(cur, prev, {}, {}).keys
    assert "rows_drop:s" not in keys


def test_repeat_acceptance() -> None:
    assert accept_repeat(["rows_drop:a"], "held", ["rows_drop:a", "currency:b"])
    assert not accept_repeat(["rows_drop:a"], "ok", [])
    assert not accept_repeat(["rows_drop:a", "rows_drop:c"], "held", ["rows_drop:a"])
    assert not accept_repeat([], "held", ["rows_drop:a"])
    # Only rows-drop holds repeat into acceptance (D-041).
    for key in ("currency:a", "suspicious:a", "rejects:a", "suspicious:run", "mass_change:run"):
        assert not accept_repeat([key], "held", [key])
        assert not accept_repeat(["rows_drop:a", key], "held", ["rows_drop:a", key])
