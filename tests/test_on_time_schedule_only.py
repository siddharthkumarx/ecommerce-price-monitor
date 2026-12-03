"""On time is about the schedule only (owner, 3 Dec 2026): a run that started within
the window counts as on time even when the guard held its data. Delivered stays
honest: a held run published nothing."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pricemon.outputs import TEAL, build_status, write_status
from pricemon.schedule import active_crons


def _run(day: int, status: str, minute: int = 18) -> dict[str, Any]:
    return {
        "run_id": f"r{day}",
        "started_at": f"2026-11-{day}T06:{minute}:00Z",
        "status": status,
        "trigger": "workflow_dispatch",
        "dispatch": {"slot": f"2026-11-{day}T06:17:00Z", "by": "trigger"},
        "rows_observed": 1,
    }


def test_a_held_run_on_time_counts_as_on_time_but_not_as_delivered(tmp_path: Path) -> None:
    runs = [_run(22, "ok"), _run(23, "held"), _run(24, "partial")]
    status = build_status(runs, datetime(2026, 11, 24, 9, tzinfo=UTC), active_crons())
    sched = status["schedule"]
    assert sched["since"]["on_time"] == 3
    assert sched["since"]["slots"] == 3
    assert sched["on_time_pct"] == 100.0
    assert sched["delivered"] == 2
    assert sched["held"] == 1
    write_status(tmp_path, status)
    badge = json.loads((tmp_path / "badges" / "on-time-runs.json").read_text())
    assert (badge["message"], badge["color"]) == ("3 of 3", TEAL)


def test_a_held_run_that_started_late_is_not_on_time() -> None:
    runs = [_run(22, "ok"), {**_run(23, "held"), "started_at": "2026-11-23T10:00:00Z"}]
    status = build_status(runs, datetime(2026, 11, 23, 12, tzinfo=UTC), active_crons())
    assert status["schedule"]["since"]["on_time"] == 1


def test_a_held_slot_repaired_later_the_same_day_stays_on_time() -> None:
    repaired = {**_run(23, "ok"), "run_id": "r23b", "started_at": "2026-11-23T12:00:00Z"}
    runs = [_run(22, "ok"), _run(23, "held"), repaired]
    status = build_status(runs, datetime(2026, 11, 23, 13, tzinfo=UTC), active_crons())
    sched = status["schedule"]
    assert sched["since"]["on_time"] == 2
    assert sched["delivered"] == 2
