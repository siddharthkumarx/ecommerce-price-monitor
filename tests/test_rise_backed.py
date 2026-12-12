"""D-084 (Part A2, 12 Dec 2026): a rows rise that never ended.

saint-frank-coffee rose from 95 to 120 rows on 12 Dec 2026 and was held. A rise over
``STORE_ROWS_RISE`` still holds on its first day; it publishes when it is backed: the
next run reads the same new variant ids again (the held run keeps a sample of them, ids
only) and its second-source check (product ``.js``) matched a product holding one of the
new ids, with US dollars proven. A rise the second source does not back keeps holding.
Drops keep holding exactly as before.
"""

from __future__ import annotations

import time
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from pricemon.fetch import sample_products, witness_order
from pricemon.guard import RISE_SAMPLE, Hold, rise_backed
from pricemon.models import VariantRow
from pricemon.run import EXIT_OK, EXIT_PARTIAL, RunConfig, process
from tests.test_outputs import catalog, fetched, product

DAY0 = datetime(2026, 12, 1, 6, 17, tzinfo=UTC)


def _fetch(store: str, products: list[dict[str, Any]], at: datetime, **kw: Any) -> Any:
    f = fetched(store, products, at)
    f.currency_check = kw.get("currency_check", "proven today")
    f.witnesses[0].product_id = kw.get("witness", 1)
    f.js_memory = kw.get("js_memory")
    return f


def _day(cfg: RunConfig, n: int, a: list[dict[str, Any]], **kw: Any) -> tuple[int, Any]:
    at = DAY0 + timedelta(days=n)
    return process(
        cfg, [_fetch("a", a, at, **kw), _fetch("b", catalog(300), at)], at, time.monotonic()
    )


def _held_once(tmp_path: Path, rows: int = 150) -> RunConfig:
    cfg = RunConfig(stores=tmp_path / "stores.yml", data=tmp_path / "data")
    _day(cfg, 0, catalog(30))
    code, rec = _day(cfg, 1, catalog(rows))
    assert (code, rec["guard"]["held_stores"]) == (EXIT_PARTIAL, ["a"])
    return cfg


def test_the_first_day_of_a_rise_holds_and_keeps_its_new_ids(tmp_path: Path) -> None:
    cfg = RunConfig(stores=tmp_path / "stores.yml", data=tmp_path / "data")
    _day(cfg, 0, catalog(30))
    # Even a second-source match on a new product does not publish a rise on its first day.
    code, rec = _day(cfg, 1, catalog(150), witness=100)
    assert code == EXIT_PARTIAL
    (hold,) = rec["guard"]["holds"]
    assert hold["key"] == "rows_rise:a"
    # Catalog ids are product id * 10: the new ones are 310..1500.
    assert hold["new_ids"] == [i * 10 for i in range(31, 31 + RISE_SAMPLE)]
    assert hold["new_count"] == 120
    assert "rows_rise_confirmed" not in rec


def test_a_backed_rise_publishes_and_is_recorded(tmp_path: Path) -> None:
    cfg = _held_once(tmp_path)
    code, rec = _day(cfg, 2, catalog(150), witness=100)
    assert (code, rec["status"]) == (EXIT_OK, "ok")
    assert rec["published"] == ["a", "b"]
    assert rec["rows_rise_confirmed"] == [
        {
            "store_id": "a",
            "rows_before": 30,
            "rows_now": 150,
            "new_ids_seen_again": RISE_SAMPLE,
            "second_source_product": 100,
        }
    ]
    assert rec["events"]["new"] == 120


def test_a_store_still_growing_is_backed_by_the_same_new_ids(tmp_path: Path) -> None:
    """saint-frank-coffee: the count need not repeat; the held run's new ids must."""
    cfg = _held_once(tmp_path)
    code, rec = _day(cfg, 2, catalog(170), witness=160)
    assert (code, rec["status"]) == (EXIT_OK, "ok")
    assert rec["rows_rise_confirmed"][0]["rows_now"] == 170


def test_a_rise_the_second_source_does_not_back_keeps_holding(tmp_path: Path) -> None:
    cfg = _held_once(tmp_path)
    # The .js check matched an old product only.
    code, rec = _day(cfg, 2, catalog(150), witness=1)
    assert (code, rec["guard"]["held_stores"]) == (EXIT_PARTIAL, ["a"])
    # A .js memory stands in for no new product.
    code, rec = _day(cfg, 3, catalog(150), witness=100, js_memory="2026-12-01")
    assert rec["guard"]["held_stores"] == ["a"]
    # No US-dollar proof for this run.
    code, rec = _day(cfg, 4, catalog(150), witness=100, currency_check=None)
    assert rec["guard"]["held_stores"] == ["a"]
    assert "rows_rise_confirmed" not in rec


def test_other_new_ids_are_a_new_rise_not_a_backed_one(tmp_path: Path) -> None:
    cfg = _held_once(tmp_path)
    others = catalog(30) + [
        product(9000 + i, [(90000 + i, "50.00", None, True)]) for i in range(120)
    ]
    code, rec = _day(cfg, 2, others, witness=9001)
    assert rec["guard"]["held_stores"] == ["a"]
    # The new ids of this run are kept; the next run that reads them again is backed.
    code, rec = _day(cfg, 3, others, witness=9001)
    assert (code, rec["published"]) == (EXIT_OK, ["a", "b"])


def test_a_held_record_without_new_ids_holds_once_more(tmp_path: Path) -> None:
    """The 12 Dec record kept no ids: the next run holds and keeps them, the one after
    publishes when backed."""
    hold = Hold("rows_rise:a", "a: rows rose from 30 to 150", 30, 150)
    old = [{"key": hold.key, "message": hold.message, "rows_before": 30, "rows_now": 150}]
    rows = [
        VariantRow(
            store_id="a",
            product_id=i,
            variant_id=i * 10,
            handle=f"p{i}",
            product_title="P",
            variant_title="Default",
            price_cents=5000,
            availability="in_stock",
            observed_at=DAY0,
        )
        for i in range(1, 151)
    ]
    prev = {i * 10: object() for i in range(1, 31)}
    assert rise_backed(hold, old, rows, prev, {100}) is None
    kept = [{**old[0], "new_ids": [310, 320]}]
    assert rise_backed(hold, kept, rows, prev, {100}) is not None
    assert rise_backed(Hold(hold.key, hold.message, 30, 0), kept, rows, prev, {100}) is None


def test_drops_hold_and_are_accepted_exactly_as_before(tmp_path: Path) -> None:
    cfg = RunConfig(stores=tmp_path / "stores.yml", data=tmp_path / "data")
    _day(cfg, 0, catalog(30))
    code, rec = _day(cfg, 1, catalog(20))
    assert [h["key"] for h in rec["guard"]["holds"]] == ["rows_drop:a"]
    assert "new_ids" not in rec["guard"]["holds"][0]
    code, rec = _day(cfg, 2, catalog(20), witness=1)
    assert (code, rec["notes"]) == (EXIT_OK, ["a: catalog shrank from 30 to 20"])


# -- the day's .js check points at a new product when the catalog rose ---------------
def _cat(n: int) -> list[dict[str, Any]]:
    return catalog(n)


def test_a_rising_catalog_checks_a_new_product_first() -> None:
    prev = {i * 10: 5000 for i in range(1, 31)}
    order = witness_order(_cat(150), "a", date(2026, 12, 13), 3, prev)
    assert all(int(p["id"]) > 30 for p in order)


def test_a_catalog_that_did_not_rise_keeps_the_days_sample() -> None:
    prev = {i * 10: 5000 for i in range(1, 31)}
    day = date(2026, 12, 13)
    assert witness_order(_cat(33), "a", day, 3, prev) == sample_products(_cat(33), "a", day, 3)
    assert witness_order(_cat(150), "a", day, 3, None) == sample_products(_cat(150), "a", day, 3)


def test_a_new_trade_only_product_is_not_the_check_of_a_rise() -> None:
    prev = {i * 10: 5000 for i in range(1, 31)}
    shop = _cat(40)  # 10 new shop products: a rise of a third
    trade = [
        {**product(50 + i, [(500 + i, "50.00", None, True)]), "handle": f"bag-{i}-wholesale"}
        for i in range(30)
    ]
    order = witness_order(shop + trade, "a", date(2026, 12, 13), 10, prev)
    assert {int(p["id"]) for p in order} == set(range(31, 41))
