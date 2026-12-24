"""Play the storm.

    uv run python -m tests.storm --days 60 --out /tmp/storm

Writes the temporary remote, the truth of every day, the owner's signals and the
timeline under ``--out``; ``tests/storm/judge.py`` reads them from there.
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
import time
from pathlib import Path

from tests.storm import plan as plans
from tests.storm.machine import Machine
from tests.storm.world import DAYS, World


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("--days", type=int, default=DAYS)
    p.add_argument("--scale", type=float, default=1.0, help="stores at 1/scale of their size")
    p.add_argument("--seed", type=int, default=1223)
    p.add_argument("--calm", action="store_true", help="no troubles at all")
    p.add_argument(
        "--replay",
        action="store_true",
        help="the 14 days of the test suite: every trouble that was ever published wrong",
    )
    p.add_argument(
        "--no-survey",
        action="store_true",
        help="nobody reads the Terms of the stores on the trial again",
    )
    p.add_argument(
        "--slow", type=float, default=1.0, help="every answer takes this many times longer"
    )
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args(argv)
    if argv is None and os.environ.get("PYTHONHASHSEED") != "0":
        # One storm, one result: the order of every set is fixed too.
        os.execve(
            sys.executable,
            [sys.executable, "-m", "tests.storm", *sys.argv[1:]],
            os.environ | {"PYTHONHASHSEED": "0"},
        )
    if a.out.exists():
        shutil.rmtree(a.out)
    a.out.mkdir(parents=True)
    started = time.perf_counter()
    import pricemon

    print(f"code: {Path(pricemon.__file__).resolve().parents[2]}", flush=True)
    if a.replay:
        plan, a.days = plans.replay(), plans.REPLAY_DAYS
        world = World(
            seed=a.seed,
            scale=a.scale,
            episodes=plan.episodes,
            stores=plans.REPLAY_STORES,
            pool=plans.REPLAY_POOL,
            days=a.days,
            shape_of=plans.REPLAY_SHAPE,
            follow_readers=False,
        )
    else:
        plan = plans.Plan() if a.calm else plans.build(a.seed)
        world = World(seed=a.seed, scale=a.scale, episodes=plan.episodes, days=a.days)
    machine = Machine(a.out, world, seed=a.seed, troubles=plan.machine, survey=not a.no_survey)
    machine.edge.slow = a.slow
    machine.setup()
    machine.play(a.days)
    print(
        f"{a.days} days in {time.perf_counter() - started:.0f} s; signals: {len(machine.signals)}"
    )
    if a.slow != 1.0:
        print(f"answers slower than the reader's 30 seconds: {machine.edge.timed_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
