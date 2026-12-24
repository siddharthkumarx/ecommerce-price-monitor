"""INC-031 (storm-1223, found by its reviewer): what the size limits let through.

Every check of a store's catalog began at 20 rows, and the check of its prices needed
more than half of them under 10 rows. So a store with 15 options went out with no rows
when its catalog answered ``{"products": []}`` (15 "removed", then 15 "new" the day
after), another shop's 13 options were published under a small store's name, and three
of seven prices times 100 were published as three price rises.

Now, at any size: an empty catalog is held and never accepted; a catalog with not one
option of the last good one is held, and accepted when the next run reads the same new
catalog (the rule of D-067; from 20 rows on that store is a moved store, D-082); two or
more prices that moved by such a factor hold the store when they are over a fifth of its
prices. On the recorded runs up to 23 Dec 2026 none of the
three holds a store: no store under 20 rows (45 store-days) lost every row or every id,
and no store under 10 rows had two such prices on one day."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from pricemon.guard import PrevVersion, check_batch
from pricemon.models import VariantRow

T0 = datetime(2027, 1, 22, 6, 17, tzinfo=UTC)


def _row(vid: int, price: int = 1500, store: str = "small") -> VariantRow:
    return VariantRow.model_validate(
        {
            "store_id": store,
            "product_id": vid,
            "variant_id": vid,
            "handle": f"p{vid}",
            "product_title": f"Product {vid}",
            "variant_title": "Default",
            "price_cents": price,
            "compare_at_cents": None,
            "availability": "in_stock",
            "observed_at": T0,
        }
    )


# A steady larger store next to the small one, so that the run as a whole is an
# ordinary run and only the small store's own checks speak.
STEADY = range(5000, 5300)


def _prev(ids: range | list[int]) -> dict[str, dict[int, PrevVersion]]:
    return {
        "small": {v: PrevVersion(1500) for v in ids},
        "steady": {v: PrevVersion(1500) for v in STEADY},
    }


def _held(now: list[VariantRow], before: range | list[int], *, again: bool = False) -> list[str]:
    """The holds that stop the store; with ``again``, on the second day of the same read."""
    current = {"small": now, "steady": [_row(v, store="steady") for v in STEADY]}
    first = check_batch(current, _prev(before), {}, {})
    if not again:
        return [h.key for h in first.holds if h not in first.accepted]
    second = check_batch(current, _prev(before), {}, {}, [h.to_json() for h in first.holds])
    return [h.key for h in second.holds if h not in second.accepted]


@pytest.mark.parametrize("size", [1, 7, 15, 19])
def test_an_empty_catalog_of_a_small_store_is_held_and_never_accepted(size: int) -> None:
    before = range(1, size + 1)
    assert _held([], before) == ["rows_drop:small"]
    assert _held([], before, again=True) == ["rows_drop:small"]


def test_a_small_store_that_only_shrank_publishes_as_before() -> None:
    # 15 options, 4 left: a few products are a large share of a small catalog.
    assert _held([_row(v) for v in range(1, 5)], range(1, 16)) == []
    assert _held([_row(1)], range(1, 16)) == []


@pytest.mark.parametrize("size", [1, 13, 19])
def test_another_catalog_at_a_small_stores_address_is_held_for_the_day(size: int) -> None:
    before = range(1, size + 1)
    other = [_row(v) for v in range(900, 913)]
    assert _held(other, before) == ["identity:small"]
    # The same new catalog at the next run is the store's catalog now (D-067): a small
    # shop that made all its options anew publishes one day late.
    assert _held(other, before, again=True) == []


def test_a_third_catalog_the_day_after_is_held_again() -> None:
    before = range(1, 14)
    first = check_batch({"small": [_row(v) for v in range(900, 913)]}, _prev(before), {}, {})
    second = check_batch(
        {"small": [_row(v) for v in range(700, 713)]},
        _prev(before),
        {},
        {},
        [h.to_json() for h in first.holds],
    )
    assert [h.key for h in second.holds if h not in second.accepted] == ["identity:small"]


def test_a_small_store_that_keeps_one_option_is_the_same_store() -> None:
    # Twelve of thirteen options are new: a small catalog changes like that.
    now = [_row(13), *[_row(v) for v in range(900, 912)]]
    assert _held(now, range(1, 14)) == []


def test_a_larger_store_with_a_new_catalog_is_accepted_at_the_repeat_as_before() -> None:
    # D-067 as it was: 30 options, 5 kept, the same new catalog read twice.
    now = [_row(v) for v in [*range(1, 6), *range(900, 925)]]
    assert _held(now, range(1, 31)) == ["identity:small"]
    assert _held(now, range(1, 31), again=True) == []


def _prices(before: list[int], now: list[int]) -> list[str]:
    prev = {"small": {v: PrevVersion(p) for v, p in enumerate(before, 1)}}
    current = {"small": [_row(v, p) for v, p in enumerate(now, 1)]}
    return [h.message for h in check_batch(current, prev, {}, {}).holds]


@pytest.mark.parametrize(("wild", "of"), [(3, 7), (3, 6), (4, 8), (4, 9), (2, 9), (2, 4)])
def test_two_or_more_wild_prices_hold_a_small_store(wild: int, of: int) -> None:
    before = [1000] * of
    now = [100000] * wild + [1000] * (of - wild)
    assert _prices(before, now) == [f"small: {wild} of {of} prices moved below 0.2x or above 5.0x"]


def test_one_wild_price_of_several_publishes() -> None:
    assert _prices([1000] * 7, [100000, *[1000] * 6]) == []
    assert _prices([1000] * 2, [100000, 1000]) == []
    # A real clearance next to it: half off is no such factor.
    assert _prices([1000] * 4, [100000, 500, 500, 1000]) == []
