"""Golden two-run scenario for the SCD2 merge, snapshot CSV, events and Parquet.

Set UPDATE_GOLDEN=1 to rewrite the expected files after an intended change, then
review the diff by hand.
"""

from __future__ import annotations

import csv
import json
import os
from datetime import UTC, datetime
from pathlib import Path

from pricemon.history import (
    connect,
    load_snapshot,
    merge,
    write_snapshot,
)
from pricemon.models import VariantRow

GOLDEN = Path(__file__).parent / "fixtures" / "golden"
RUN1 = datetime(2026, 11, 4, 6, 17, tzinfo=UTC)
RUN2 = datetime(2026, 11, 5, 6, 17, tzinfo=UTC)
NOV = datetime(2026, 11, 1, tzinfo=UTC)


def row(
    store: str,
    vid: int,
    price: int,
    at: datetime,
    compare: int | None = None,
    avail: bool = True,
    title: str = "Tee",
) -> VariantRow:
    return VariantRow.model_validate(
        {
            "store_id": store,
            "product_id": 100 + vid // 10,
            "variant_id": vid,
            "handle": "tee",
            "product_title": title,
            "variant_title": f"V{vid}",
            "price_cents": price,
            "compare_at_cents": compare,
            "availability": "in_stock" if avail else "out_of_stock",
            "observed_at": at,
        }
    )


def golden(name: str, actual: str) -> None:
    path = GOLDEN / name
    if os.environ.get("UPDATE_GOLDEN"):
        path.write_text(actual)
    assert actual == path.read_text(), f"{name} differs from golden file"


def test_two_runs(tmp_path: Path) -> None:
    snap = tmp_path / "snapshot.csv"

    # Run 1: both stores fetched completely; everything is new.
    con = connect()
    load_snapshot(con, snap)
    run1 = [
        row("a", 1, 2800, RUN1),
        row("a", 2, 2800, RUN1, avail=False),
        row("a", 3, 5000, RUN1, compare=6000),
        row("b", 10, 1000, RUN1),
    ]
    r1 = merge(con, run1, {"a", "b"}, RUN1)
    assert [e.event for e in r1.events] == ["new"] * 4
    write_snapshot(con, r1.open_versions, snap)
    assert len(r1.open_versions) == 4

    # Run 2: store a changes, store b fails (not complete) and is carried over.
    con = connect()
    load_snapshot(con, snap)
    run2 = [
        row("a", 1, 2240, RUN2, compare=2800, title="Tee (organic)"),
        row("a", 2, 2800, RUN2),
        row("a", 4, 1500, RUN2),
    ]
    r2 = merge(con, run2, {"a"}, RUN2)
    write_snapshot(con, r2.open_versions, snap)

    golden("snapshot_after_run2.csv", snap.read_text())
    events = "\n".join(json.dumps(e.to_row(), sort_keys=True) for e in r2.events) + "\n"
    golden("events_run2.jsonl", events)

    # 4 open (a1, a2, a4 new versions; b10 carried) + 3 closed (a1, a2, a3 old versions).
    assert len(r2.open_versions) == 4
    closed = sorted(r2.closed_versions, key=lambda v: v.variant_id)
    assert [(v.store_id, v.variant_id) for v in closed] == [("a", 1), ("a", 2), ("a", 3)]
    assert all(v.valid_to == RUN2 for v in closed)

    with snap.open() as fh:
        rows = {(r["store_id"], r["variant_id"]): r for r in csv.DictReader(fh)}
    assert rows[("b", "10")]["valid_from"] == "2026-11-04T06:17:00Z"  # carried, untouched
    assert rows[("a", "1")]["product_title"] == "Tee (organic)"


def test_unchanged_variant_keeps_valid_from_and_refreshes_title(tmp_path: Path) -> None:
    snap = tmp_path / "snapshot.csv"
    con = connect()
    load_snapshot(con, snap)
    write_snapshot(con, merge(con, [row("a", 1, 2800, RUN1)], {"a"}, RUN1).open_versions, snap)
    con = connect()
    load_snapshot(con, snap)
    result = merge(con, [row("a", 1, 2800, RUN2, title="Renamed")], {"a"}, RUN2)
    assert result.events == []
    assert result.closed_versions == []
    (only,) = result.open_versions
    assert only.valid_from == RUN1
    assert only.product_title == "Renamed"


def test_a_retired_store_is_closed_without_events_and_leaves_the_snapshot(
    tmp_path: Path,
) -> None:
    con = connect()
    load_snapshot(con, None)
    first = merge(con, [row("a", 1, 1000, RUN1), row("gone", 2, 500, RUN1)], {"a", "gone"}, RUN1)
    snap = tmp_path / "snapshot.csv"
    write_snapshot(con, first.open_versions, snap)

    con = connect()
    load_snapshot(con, snap)
    second = merge(con, [row("a", 1, 1000, RUN2)], {"a"}, RUN2, retired={"gone"})
    assert [v.store_id for v in second.open_versions] == ["a"]
    assert [(v.store_id, v.valid_to) for v in second.closed_versions] == [("gone", RUN2)]
    assert second.retired_closed == 1
    assert second.events == []

    # Without the retirement the store is carried over unchanged, as before.
    con = connect()
    load_snapshot(con, snap)
    kept = merge(con, [row("a", 1, 1000, RUN2)], {"a"}, RUN2)
    assert sorted(v.store_id for v in kept.open_versions) == ["a", "gone"]
    assert kept.closed_versions == []


def _named(vid: int, price: int, at: datetime, product: int, handle: str, title: str) -> VariantRow:
    return VariantRow.model_validate(
        {
            "store_id": "a",
            "product_id": product,
            "variant_id": vid,
            "handle": handle,
            "product_title": title,
            "variant_title": "One",
            "price_cents": price,
            "compare_at_cents": None,
            "availability": "in_stock",
            "observed_at": at,
        }
    )


def test_a_variant_id_used_again_for_another_product_is_removed_and_new(tmp_path: Path) -> None:
    """INC-020 (storm-1223): the id of a 28.00 tee named a 190.00 lamp the next day, and
    the lamp was published as a price rise of the tee."""
    snap = tmp_path / "snapshot.csv"
    con = connect()
    load_snapshot(con, snap)
    first = merge(con, [_named(1, 2800, RUN1, 100, "tee", "Tee")], {"a"}, RUN1)
    write_snapshot(con, first.open_versions, snap)
    con = connect()
    load_snapshot(con, snap)
    result = merge(con, [_named(1, 19000, RUN2, 200, "lamp", "Lamp")], {"a"}, RUN2)
    assert [(e.event, e.handle, e.old_price_cents, e.new_price_cents) for e in result.events] == [
        ("removed", "tee", 2800, None),
        ("new", "lamp", None, 19000),
    ]
    (closed,) = result.closed_versions
    assert (closed.handle, closed.valid_to) == ("tee", RUN2)
    (now,) = result.open_versions
    assert (now.handle, now.price_cents, now.valid_from) == ("lamp", 19000, RUN2)


def test_a_product_renamed_moved_or_listed_twice_is_still_the_same_product(tmp_path: Path) -> None:
    snap = tmp_path / "snapshot.csv"
    for product, handle, title in (
        (100, "tee-2027", "Tee 2027"),  # renamed, the same product id
        (900, "tee", "Tee"),  # a new product id, the same handle and name
        (900, "tee-copy", "Tee"),  # the same product under a second handle
        (900, "tee", "Tee, new look"),  # a new id and a new name under its handle
    ):
        con = connect()
        load_snapshot(con, None)
        first = merge(con, [_named(1, 2800, RUN1, 100, "tee", "Tee")], {"a"}, RUN1)
        write_snapshot(con, first.open_versions, snap)
        con = connect()
        load_snapshot(con, snap)
        result = merge(con, [_named(1, 2500, RUN2, product, handle, title)], {"a"}, RUN2)
        assert [e.event for e in result.events] == ["price_down"], (product, handle, title)
