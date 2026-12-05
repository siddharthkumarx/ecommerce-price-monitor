"""A store's catalog really shrank (the pebblebee case, D-056): a rows-drop hold that
repeats on the next run with the same lower count becomes the new baseline, with a
plain note in the run record; a one-off drop keeps being held. Since D-062 the hold
holds that store only: the other stores publish and the run is partial."""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from pricemon.guard import Hold, same_shrink, shrink_note
from pricemon.run import EXIT_OK, EXIT_PARTIAL, RunConfig, process
from tests.test_outputs import catalog, fetched

DAY0 = datetime(2026, 11, 30, 6, 17, tzinfo=UTC)


def go(cfg: RunConfig, n: int, pebblebee_rows: int) -> tuple[int, dict[str, Any]]:
    at = DAY0 + timedelta(days=n)
    fetches = [fetched("pebblebee", catalog(pebblebee_rows), at), fetched("x", catalog(300), at)]
    return process(cfg, fetches, at, time.monotonic())


def held_alone(code: int, rec: dict[str, Any]) -> bool:
    """pebblebee is held by its rows drop; the other store published (D-062)."""
    return (
        code == EXIT_PARTIAL
        and rec["status"] == "partial"
        and rec["guard"]["held_stores"] == ["pebblebee"]
        and [s["status"] for s in rec["stores"]] == ["held", "ok"]
    )


def test_the_pebblebee_case_61_then_12_then_11_becomes_the_new_baseline(tmp_path: Path) -> None:
    cfg = RunConfig(stores=tmp_path / "stores.yml", data=tmp_path / "data")
    go(cfg, 0, 61)
    code, rec = go(cfg, 1, 12)
    assert held_alone(code, rec)
    assert rec["rows_live"] == 361  # pebblebee keeps its 61 rows, x publishes
    assert rec["stores_not_updated"][0]["last_ok_at"] == "2026-11-30T06:17:00Z"
    assert rec["guard"]["holds"] == [
        {
            "key": "rows_drop:pebblebee",
            "message": "pebblebee: rows fell from 61 to 12",
            "rows_before": 61,
            "rows_now": 12,
        }
    ]
    assert rec["notes"] == []
    code, rec = go(cfg, 2, 11)
    assert (code, rec["status"]) == (EXIT_OK, "ok")
    assert rec["guard"]["accepted_after_repeat"] is True
    assert rec["notes"] == ["pebblebee: catalog shrank from 61 to 11"]
    assert rec["rows_live"] == 311
    # The new baseline: the next run at 11 rows is quiet.
    code, rec = go(cfg, 3, 11)
    assert (code, rec["guard"]["holds"], rec["notes"]) == (EXIT_OK, [], [])


def test_a_one_off_drop_is_held_every_time(tmp_path: Path) -> None:
    cfg = RunConfig(stores=tmp_path / "stores.yml", data=tmp_path / "data")
    go(cfg, 0, 61)
    assert held_alone(*go(cfg, 1, 12))
    code, rec = go(cfg, 2, 61)  # back to normal: the drop was a glitch
    assert (code, rec["notes"]) == (EXIT_OK, [])
    assert held_alone(*go(cfg, 3, 12))  # a new one-off drop is held again


def test_a_repeat_with_a_different_lower_count_is_held_again(tmp_path: Path) -> None:
    cfg = RunConfig(stores=tmp_path / "stores.yml", data=tmp_path / "data")
    go(cfg, 0, 61)
    assert held_alone(*go(cfg, 1, 12))
    code, rec = go(cfg, 2, 25)  # still a drop, but not the same count
    assert held_alone(code, rec)
    assert rec["guard"]["accepted_after_repeat"] is False
    code, rec = go(cfg, 3, 25)  # now it repeats with the same count
    assert code == EXIT_OK
    assert rec["notes"] == ["pebblebee: catalog shrank from 61 to 25"]


def test_same_shrink_rules() -> None:
    held = [Hold("rows_drop:p", "p: rows fell from 61 to 12", 61, 12)]
    prev_new = [{"key": "rows_drop:p", "message": "p: rows fell from 61 to 12", "rows_now": 12}]
    # Older records have only the message: the count is read from it.
    prev_old = [{"key": "rows_drop:p", "message": "p: rows fell from 61 to 12"}]
    assert same_shrink(held, prev_new)
    assert same_shrink(held, prev_old)
    assert same_shrink([Hold("rows_drop:p", "p", 61, 11)], prev_old)  # 11 is 12 within 10 %
    assert not same_shrink([Hold("rows_drop:p", "p", 61, 25)], prev_old)
    assert not same_shrink([Hold("rows_drop:p", "p", 61, 12)], [])
    big = [{"key": "rows_drop:run", "message": "run rows fell from 1000 to 700"}]
    assert same_shrink([Hold("rows_drop:run", "r", 1000, 680)], big)
    assert not same_shrink([Hold("rows_drop:run", "r", 1000, 600)], big)
    assert shrink_note(Hold("rows_drop:p", "p", 61, 11)) == "p: catalog shrank from 61 to 11"
    assert shrink_note(Hold("rows_drop:run", "r", 1000, 700)) == (
        "run: catalogs shrank from 1000 to 700 rows"
    )
