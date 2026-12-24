"""INC-021 (storm-1223): an option listed with no price that can be read was published as
"removed", and as "new" when its price came back.

A store that lists an option at "0.00", with no price or with text in place of one gives
no row for it that day (a $0 item is out of scope, anything else is rejected; under the
2 % limit the store still publishes). The option's last good row then left the data with a
"removed" line, though the store still lists it. Now such a row stays as it was, with no
event, for at most 7 days; the run record counts it and names the day it was first kept."""

from __future__ import annotations

import csv
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from pricemon.normalize import normalize_products
from pricemon.run import EXIT_OK, KEEP_DAYS, RunConfig, process
from tests.test_outputs import fetched, product

DAY0 = datetime(2027, 1, 4, 6, 17, tzinfo=UTC)
ODD = 990  # the option whose price goes missing


def _catalog(odd: str | None, listed: bool = True) -> list[dict[str, Any]]:
    items = [product(i, [(i * 10, "50.00", None, True)]) for i in range(1, 61)]
    if listed:
        items.append(product(99, [(ODD, odd, None, True)]))  # type: ignore[list-item]
    return items


def _go(cfg: RunConfig, n: int, odd: str | None, listed: bool = True) -> dict[str, Any]:
    at = DAY0 + timedelta(days=n)
    code, rec = process(cfg, [fetched("a", _catalog(odd, listed), at)], at, time.monotonic())
    assert code == EXIT_OK
    return rec


def _events(rec: dict[str, Any]) -> dict[str, int]:
    return {name: n for name, n in rec["events"].items() if n}


def _live(cfg: RunConfig) -> dict[int, int]:
    with (cfg.data / "latest" / "snapshot.csv").open(encoding="utf-8", newline="") as fh:
        return {int(r["variant_id"]): int(r["price_cents"]) for r in csv.DictReader(fh)}


def test_the_normalizer_names_the_listed_options_it_gave_no_row_for() -> None:
    at = DAY0
    items = [
        product(1, [(10, "50.00", None, True), (11, "0.00", None, True)]),
        product(2, [(20, "abc", None, True), (21, None, None, True)]),  # type: ignore[list-item]
    ]
    rows, stats = normalize_products("a", items, at)
    assert [r.variant_id for r in rows] == [10]
    assert stats.left_out == {11, 20, 21}
    assert (stats.free, stats.rejected) == (1, 2)


def test_a_zero_null_or_text_price_keeps_the_last_good_row(tmp_path: Path) -> None:
    cfg = RunConfig(stores=tmp_path / "stores.yml", data=tmp_path / "data")
    _go(cfg, 0, "70.00")
    for n, bad in enumerate(("0.00", None, "call us"), start=1):
        rec = _go(cfg, n, bad)
        assert _events(rec) == {}, bad
        assert rec["rows_kept"] == 1
        assert rec["rows_live"] == 61
        assert _live(cfg)[ODD] == 7000
        (store,) = rec["stores"]
        assert store["rows_kept"] == {str(ODD): "2027-01-05"}  # the first day, every day
        assert any(note.startswith("kept: 1 options of 1 stores") for note in rec["notes"])
    # The price is back, lower: one price change against the last good price.
    rec = _go(cfg, 4, "65.00")
    assert _events(rec) == {"price_down": 1}
    assert rec["rows_kept"] == 0
    assert _live(cfg)[ODD] == 6500


def test_a_row_is_kept_for_a_week_and_then_leaves_with_its_event(tmp_path: Path) -> None:
    cfg = RunConfig(stores=tmp_path / "stores.yml", data=tmp_path / "data")
    _go(cfg, 0, "70.00")
    for n in range(1, KEEP_DAYS + 1):
        rec = _go(cfg, n, "0.00")
        assert (rec["rows_kept"], _events(rec)) == (1, {}), n
    rec = _go(cfg, KEEP_DAYS + 1, "0.00")
    assert rec["rows_kept"] == 0
    assert _events(rec) == {"removed": 1}
    assert ODD not in _live(cfg)


def test_an_option_that_is_no_longer_listed_is_removed_as_before(tmp_path: Path) -> None:
    cfg = RunConfig(stores=tmp_path / "stores.yml", data=tmp_path / "data")
    _go(cfg, 0, "70.00")
    rec = _go(cfg, 1, None, listed=False)
    assert _events(rec) == {"removed": 1}
    assert rec["rows_kept"] == 0


def test_an_option_that_was_never_priced_gets_no_row(tmp_path: Path) -> None:
    cfg = RunConfig(stores=tmp_path / "stores.yml", data=tmp_path / "data")
    rec = _go(cfg, 0, "0.00")
    assert rec["rows_kept"] == 0
    assert rec["rows_live"] == 60
    assert rec["free_variants"] == 1
