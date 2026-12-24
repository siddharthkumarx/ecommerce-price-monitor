"""The storm's plan holds every pair of two troubles at least once, from a fixed seed."""

from __future__ import annotations

import json
import os
import subprocess
import sys

from tests.storm import plan as plans
from tests.storm.machine import MACHINE_FAMILIES, MACHINE_TROUBLES
from tests.storm.world import DAYS, STORE_FAMILIES, TROUBLES


def test_every_pair_of_two_troubles_is_played() -> None:
    plan = plans.build(1223)
    got = plans.coverage(plan)
    stores, machine = len(TROUBLES), len(MACHINE_TROUBLES)
    assert (stores, len(STORE_FAMILIES), machine, len(MACHINE_FAMILIES)) == (35, 12, 14, 10)
    assert got["alone"] == sorted(TROUBLES)
    assert got["store_pairs"] == stores * (stores - 1) // 2
    assert got["store_pairs_missing"] == []
    assert got["machine_pairs_missing"] == []
    assert got["machine_pairs"] == machine * (machine - 1) // 2 - len(plans.CANNOT_MEET)
    assert got["cross"] == stores * machine
    assert got["cross_missing"] == []


def test_the_plan_is_the_same_every_time_and_fits_the_calendar() -> None:
    first, second = plans.build(1223), plans.build(1223)
    assert [(e.day, e.sid, e.troubles) for e in first.episodes] == [
        (e.day, e.sid, e.troubles) for e in second.episodes
    ]
    assert first.machine == second.machine
    assert all(0 < e.day < DAYS for e in first.episodes), "day 0 is the calm first day"
    assert all(0 < day < DAYS for day in first.machine)
    assert "midnight" in first.machine[plans.YEAR_END], "the run of 31 Dec crosses the year"
    assert plans.build(7).machine != first.machine


def test_the_plan_does_not_depend_on_the_process() -> None:
    """Another process, with another hash seed, builds the same plan."""
    code = (
        "import json; from tests.storm import plan; p = plan.build(1223); "
        "print(json.dumps([sorted(p.machine.items()), "
        "[(e.day, e.sid, e.troubles, e.params) for e in p.episodes]]))"
    )
    mine = plans.build(1223)
    here = json.loads(
        json.dumps(
            [
                sorted(mine.machine.items()),
                [(e.day, e.sid, e.troubles, e.params) for e in mine.episodes],
            ]
        )
    )
    for seed in ("1", "77"):
        out = subprocess.run(
            [sys.executable, "-c", code],
            env=os.environ | {"PYTHONHASHSEED": seed},
            capture_output=True,
            text=True,
            check=True,
        )
        assert json.loads(out.stdout) == here
