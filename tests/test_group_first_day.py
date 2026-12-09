"""D-080 (owner, 9 Dec 2026: 150+ stores from 10 Dec): the fallback of a new store
group's first day. When the run on the day a group starts (``config/store-start.yml``)
reads under 95 % of its stores that are not resting or quarantined, the group rests for
7 days from the next run, and the run says so: the run record, its note, the alert, the
pace memory and every resting surface ("resting (new store group)", never
"rate-limited"). No retry storm on new stores."""

from __future__ import annotations

import json
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from pricemon.alert import needs_alert, render
from pricemon.feed import _resting, _stale_reason
from pricemon.fetch import StoreFetch
from pricemon.pace import GROUP_REST, PaceState, StorePace, load_pace, rest_group, update_pace
from pricemon.run import RunConfig, process, split_resting
from pricemon.stores import load_stores
from tests.test_outputs import catalog, fetched
from tests.test_resting import blocked, limited

FIRST = datetime(2026, 12, 10, 6, 17, 9, tzinfo=UTC)
OLD = [f"old{n:02d}" for n in range(20)]
NEW = ["new1", "new2"]


def _config(tmp_path: Path, start: str = "2026-12-10") -> RunConfig:
    stores = tmp_path / "stores.yml"
    lines = ["stores:"]
    for sid in [*OLD, *NEW]:
        lines.append(
            f"  - {{id: {sid}, name: {sid.title()}, category: home, host: {sid}.example, "
            "terms: no_ban}"
        )
    stores.write_text("\n".join(lines) + "\n")
    (tmp_path / "store-start.yml").write_text(f"start_on:\n  {start}:\n    - new1\n    - new2\n")
    return RunConfig(stores=stores, data=tmp_path / "data")


def _run(cfg: RunConfig, fetches: list[StoreFetch], at: datetime) -> dict[str, Any]:
    _, rec = process(cfg, fetches, at, time.monotonic())
    return rec


def _old_ok(at: datetime, failing: int = 0) -> list[StoreFetch]:
    return [
        blocked(sid, at) if n < failing else fetched(sid, catalog(25), at)
        for n, sid in enumerate(OLD)
    ]


def test_a_weak_first_day_rests_the_new_group_and_the_run_says_so(tmp_path: Path) -> None:
    cfg = _config(tmp_path)
    assert len(load_stores(cfg.stores, FIRST.date() - timedelta(days=1))) == 20
    assert len(load_stores(cfg.stores, FIRST.date())) == 22
    # 20 of 22 read: 90.9 %, under 95 %. Both new stores failed on their first day.
    rec = _run(cfg, [*_old_ok(FIRST), blocked("new1", FIRST), limited("new2", FIRST)], FIRST)
    group = rec["group_first_day"]
    assert group["first_day"] == "2026-12-10"
    assert group["stores"] == NEW
    assert (group["read"], group["counted"]) == (20, 22)
    assert group["rested"] == NEW
    assert "under 95%" in group["note"]
    assert "rest for 7 days" in group["note"]
    assert group["note"] in rec["notes"]
    # The alert names it.
    assert needs_alert(2, rec)
    text = render(2, rec, None)
    assert "- new store group: 20 of 22 stores read on its first day (90.9%" in text
    assert "`new1`, `new2`" in text
    # The pace memory holds the rest, with its reason; the next run does not read them.
    pace = load_pace(cfg.data)
    for sid in NEW:
        entry = pace.stores[sid]
        assert entry.rest_reason == GROUP_REST
        assert entry.resting_until == "2026-12-17T06:17:09Z"
    raw = json.loads((cfg.data / "pace.json").read_text())
    assert raw["stores"]["new1"]["rest_reason"] == GROUP_REST
    nxt = FIRST + timedelta(days=1)
    stores = load_stores(cfg.stores, nxt.date())
    to_read, skipped = split_resting(stores, pace, nxt)
    assert {s.id for s in to_read} == set(OLD)
    assert skipped["new1"].reason == "resting (new store group) until 17 Dec 2026"
    # The next run: shown as resting with its group, never as rate-limited.
    rec2 = _run(cfg, [*_old_ok(nxt), *skipped.values()], nxt)
    assert rec2["status"] == "ok"
    assert "group_first_day" not in rec2
    assert {r["store_id"] for r in rec2["stores_resting"]} == set(NEW)
    assert all(r["reason"].startswith(GROUP_REST) for r in rec2["stores_resting"])
    assert [r["reason"] for r in _resting(rec2, {})] == ["new store group"] * 2
    assert _stale_reason(rec2["stores_resting"][0]) == "resting (new store group)"


def test_a_first_day_at_95_percent_or_more_rests_nothing(tmp_path: Path) -> None:
    cfg = _config(tmp_path)
    # 21 of 22 read: 95.5 %.
    rec = _run(
        cfg, [*_old_ok(FIRST), fetched("new1", catalog(5), FIRST), blocked("new2", FIRST)], FIRST
    )
    group = rec["group_first_day"]
    assert (group["read"], group["counted"], group["rested"]) == (21, 22, [])
    assert group["note"] == ""
    assert not any("new store group" in n for n in rec["notes"])
    assert "new store group" not in render(2, rec, None)
    assert "new1" not in load_pace(cfg.data).stores


def test_old_stores_failing_rest_the_new_group_too(tmp_path: Path) -> None:
    """The floor is the run's, not the group's: a first day that reads under 95 % of the
    stores rests the newest group, the one change of that day, whatever failed."""
    cfg = _config(tmp_path)
    news = [fetched(sid, catalog(5), FIRST) for sid in NEW]
    rec = _run(cfg, [*_old_ok(FIRST, failing=2), *news], FIRST)
    assert rec["group_first_day"]["rested"] == NEW


def test_resting_and_quarantined_stores_are_not_counted(tmp_path: Path) -> None:
    cfg = _config(tmp_path)
    fetches = _old_ok(FIRST)
    for f in fetches[:3]:
        f.status, f.reason, f.products = "resting", "resting (rate-limited) until 12 Dec 2026", []
    fetches[3].status, fetches[3].reason, fetches[3].products = "quarantined", "quarantined", []
    news = [fetched(sid, catalog(5), FIRST) for sid in NEW]
    rec = _run(cfg, [*fetches, *news], FIRST)
    group = rec["group_first_day"]
    assert (group["read"], group["counted"], group["rested"]) == (18, 18, [])


def test_no_other_day_carries_it(tmp_path: Path) -> None:
    cfg = _config(tmp_path, start="2026-12-09")
    day = FIRST  # the group started the day before
    rec = _run(cfg, [*_old_ok(day), blocked("new1", day), blocked("new2", day)], day)
    assert "group_first_day" not in rec
    assert "new1" not in load_pace(cfg.data).stores


def test_a_clean_read_after_the_rest_ends_it() -> None:
    state = PaceState({"new1": StorePace(delay_s=8.0)})
    assert rest_group(state, ["new2", "new1"], FIRST) == ["new1", "new2"]
    assert state.stores["new1"].delay_s == 8.0  # a slower pace is kept
    assert state.rest_label("new1") == GROUP_REST
    assert state.rest_label("other") == "resting (rate-limited)"
    after = FIRST + timedelta(days=8)
    assert state.resting_ids(after) == set()
    update_pace(state, [fetched("new2", catalog(5), after)], after)
    assert "new2" not in state.stores  # read clean: nothing left to remember
