"""saint-frank-coffee on 13 Dec 2026 (D-085), retired the same day as uncertain (D-086).

The run of 13 Dec (20261213T061709Z) held saint-frank-coffee once more, "rows rose from
95 to 120", although Part A (D-084) publishes a backed rise. The run's own record says
why: the hold it compared with, the one of 12 Dec (20261212T061712Z, written by the code
of cb8e161, before Part A), kept no new variant ids, so nothing could be "read again".
The second half of the rule was met: the day's ``.js`` check matched product
9852728443127, which has no row in the live data (a new product), with dollars proven.
So the hold is right by the rule; it is not a bug. Each shape below is copied from those
two run records.
"""

from __future__ import annotations

import itertools
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import yaml

from pricemon import lineup
from pricemon.guard import Hold, rise_backed
from pricemon.models import VariantRow
from tests import frozen_list

ROOT = Path(__file__).resolve().parents[1]
SID = "saint-frank-coffee"
KEY = f"rows_rise:{SID}"
MESSAGE = f"{SID}: rows rose from 95 to 120"
# The 25 new ids the 13 Dec hold kept (guard.holds[0].new_ids of 20261213T061709Z).
NEW_IDS_13 = [
    49286357319927, 49286357352695, 49286357385463, 49286636863735, 49742731444471,
    50298166968567, 50298167001335, 50298167034103, 50298167066871, 50298175291639,
    50298175324407, 50298175357175, 50298175389943, 50298179682551, 50298179715319,
    50298179748087, 50298179780855, 50298186301687, 50298186334455, 50298186367223,
    50298186399991, 50298247676151, 50298247708919, 50298247741687, 50298247774455,
]  # fmt: skip
NEW_PRODUCT = 9852728443127  # matched by the 13 Dec .js check, no row in the live data
HOLD_12 = {"key": KEY, "message": MESSAGE, "rows_before": 95, "rows_now": 120}
HOLD_13 = HOLD_12 | {"new_ids": NEW_IDS_13, "new_count": 25}
AT = datetime(2026, 12, 13, 6, 17, 9, tzinfo=UTC)


def _row(pid: int, vid: int) -> VariantRow:
    return VariantRow(
        store_id=SID,
        product_id=pid,
        variant_id=vid,
        handle=f"p{pid}",
        product_title="P",
        variant_title="Default",
        price_cents=2000,
        availability="in_stock",
        observed_at=AT,
    )


def _catalog() -> tuple[list[VariantRow], dict[int, object]]:
    """95 live rows, then 25 new ones (the kept ids, the first on the new product)."""
    old = [_row(1000 + i, 40000000000000 + i) for i in range(95)]
    new = [_row(NEW_PRODUCT if i == 0 else 2000 + i, v) for i, v in enumerate(NEW_IDS_13)]
    return old + new, {r.variant_id: object() for r in old}


def test_13_dec_held_because_the_12_dec_hold_kept_no_ids() -> None:
    rows, prev = _catalog()
    hold = Hold(KEY, MESSAGE, 95, 120)
    # 13 Dec: the second source backed a new product, but there were no ids to see again.
    assert rise_backed(hold, [HOLD_12], rows, prev, {NEW_PRODUCT}) is None


def test_14_dec_publishes_it_when_the_kept_ids_are_read_again_and_backed() -> None:
    rows, prev = _catalog()
    hold = Hold(KEY, MESSAGE, 95, 120)
    got = rise_backed(hold, [HOLD_13], rows, prev, {NEW_PRODUCT})
    assert got == {
        "store_id": SID,
        "rows_before": 95,
        "rows_now": 120,
        "new_ids_seen_again": 25,
        "second_source_product": NEW_PRODUCT,
    }
    # One kept id missing, or a match on an old product only: still held.
    assert rise_backed(hold, [HOLD_13], rows[:-1], prev, {NEW_PRODUCT}) is None
    assert rise_backed(hold, [HOLD_13], rows, prev, {1000}) is None


# -- Part B on 14 Dec: the lineup job runs before the read --------------------------


def _run(run_id: str, not_updated: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "run_id": run_id,
        "started_at": f"{run_id[:4]}-{run_id[4:6]}-{run_id[6:8]}T06:17:12Z",
        "status": "partial",
        "stores_not_updated": not_updated,
        "stores_resting": [],
        "edge": {
            "class_throttles": {"catalog": 0, "witness": 0},
            "halted_reason": None,
            "runner_refused": False,
        },
        "shards": [{"runner_refused": False, "shard": [k, 3]} for k in (1, 2, 3)],
    }


HELD = {
    "last_ok_at": "2026-12-11T06:17:17Z",
    "reason": f"held by a check: {MESSAGE}",
    "status": "held",
    "store_id": SID,
}
RUNS = [
    _run(
        "20261212T061712Z",
        [
            {
                "last_ok_at": None,
                "reason": "retries exhausted: http 429",
                "status": "failed",
                "store_id": "advanced-elements",  # retired on 12 Dec, no longer listed
            },
            HELD,
        ],
    ),
    _run("20261213T061709Z", [HELD]),
]


def _raw() -> list[dict[str, Any]]:
    raw = yaml.safe_load((ROOT / "config" / "stores.yml").read_text(encoding="utf-8"))
    return list(raw["stores"])


def _lineup() -> dict[str, Any]:
    return lineup.empty() | frozen_list.lineup()


def _grad(i: int, category: str) -> dict[str, Any]:
    return {
        "id": f"grad-{i}",
        "name": f"Graduate {i}",
        "category": category,
        "host": f"grad-{i}.example",
        "terms": "no_ban",
        "terms_checked": "2026-12-12",
        "clean_reads": 5,
        "streak": 5,
    }


def test_after_d086_the_14_dec_lineup_benches_nobody_and_lists_158() -> None:
    """D-086 retired saint-frank-coffee on 13 Dec (an uncertain store, not after Part B's
    two misses), so the first lineup after the merge has no one to bench: the 147 stores
    of config/stores.yml and the 11 that joined after two clean battle reads."""
    raw, lu = _raw(), _lineup()
    assert SID not in {s["id"] for s in raw}
    assert len(lineup.merged_stores(raw, lu)) == 158
    today = lineup.decide(date(2026, 12, 14), raw, lu, RUNS, [])["today"]
    assert today["benched"] == []
    assert today["joined"] == []
    assert today["listed"] == 158
    assert "alert" not in today
    # A graduate fills a free place up to 160, the buffer of D-086, and no further.
    grads = [_grad(i, "fitness") for i in range(4)]
    today = lineup.decide(date(2026, 12, 14), raw, lu, RUNS, grads)["today"]
    assert today["listed"] == lineup.MAX_LISTED == 160


def test_the_list_is_never_under_150_while_a_graduate_waits() -> None:
    """Every mix of benched stores (0 to 5) and graduates (0 to 6) on the real list."""
    raw, lu = _raw(), _lineup()
    listed = lineup.merged_stores(raw, lu)
    n = len(listed)
    day = date(2026, 12, 14)
    cats = sorted({str(s["category"]) for s in listed})
    for n_bench, n_grad in itertools.product(range(6), range(7)):
        misses = [
            {"store_id": s["id"], "status": "failed", "reason": "retries exhausted: http 429"}
            for s in listed[:n_bench]
        ]
        runs = [_run("20261212T061712Z", misses), _run("20261213T061709Z", misses)]
        grads = [_grad(i, cats[i % len(cats)]) for i in range(n_grad)]
        today = lineup.decide(day, raw, lu, runs, grads)["today"]
        assert len(today["benched"]) == n_bench
        assert today["listed"] == min(n - n_bench + n_grad, max(lineup.MAX_LISTED, n - n_bench))
        assert today["listed"] >= lineup.MIN_LISTED  # 158 less 5 benched is still 153
