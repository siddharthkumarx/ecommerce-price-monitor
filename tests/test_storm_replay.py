"""Fourteen days of the daily run against every trouble that was ever published wrong.

The storm of ``tests/storm/`` plays the real daily path (the lineup step, the shards, the
process step, the commit step as ``daily.yml`` writes it, the pages, the after-run check,
the retry looks, the watchdog, the trial and the monthly dataset) against 64 made-up stores,
from 24 Dec 2026 to 6 Jan 2027, with a known truth. The plan is ``tests.storm.plan.replay``:
each store trouble once, on a store of its own, and every machine trouble on a day of its
own. A second program, ``tests/storm/judge.py``, compares what the public saw with the
truth after every day.

On the code of 23 Dec (dd6307b) the same 14 days gave 31 store-days with a wrong number,
3 days held whole and no monthly dataset (``docs/reviews/storm-1223.md``).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

import pytest

from tests.storm import plan as plans
from tests.storm.machine import MACHINE_TROUBLES, outside
from tests.storm.world import TROUBLES

REPO = Path(__file__).resolve().parents[1]
BUDGET_S = 60


class Played:
    def __init__(self, out: Path, seconds: float, before: str) -> None:
        self.out = out
        self.seconds = seconds
        self.untouched = before == outside()
        self.report: dict[str, Any] = json.loads((out / "report.json").read_text("utf-8"))
        self.timeline: list[dict[str, Any]] = json.loads((out / "timeline.json").read_text())
        log = subprocess.run(
            ["git", "--git-dir", str(out / "remote.git"), "show", "main:data/runs.jsonl"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        self.runs: list[dict[str, Any]] = [json.loads(x) for x in log.splitlines() if x.strip()]

    def day(self, index: int) -> str:
        return str(self.timeline[index]["date"])

    def runs_of(self, index: int) -> list[dict[str, Any]]:
        return [r for r in self.runs if str(r["started_at"])[:10] == self.day(index)]

    def holds(self) -> set[str]:
        return {str(h["key"]) for r in self.runs for h in (r.get("guard") or {}).get("holds") or []}

    def notes(self) -> list[str]:
        return [str(n) for r in self.runs for n in r.get("notes") or []]

    def not_updated(self, sid: str) -> list[str]:
        return [
            str(s.get("reason") or "")
            for r in self.runs
            for s in r.get("stores_not_updated") or []
            if s.get("store_id") == sid
        ]


@pytest.fixture(scope="module")
def played(tmp_path_factory: pytest.TempPathFactory) -> Played:
    out = tmp_path_factory.mktemp("storm") / "replay"
    env = os.environ | {"PYTHONHASHSEED": "0"}
    before = outside()
    started = time.perf_counter()
    subprocess.run(
        [sys.executable, "-m", "tests.storm", "--replay", "--scale", "40", "--out", str(out)],
        cwd=REPO,
        env=env,
        check=True,
        capture_output=True,
        timeout=600,
    )
    seconds = time.perf_counter() - started
    subprocess.run(
        [
            sys.executable,
            str(REPO / "tests" / "storm" / "judge.py"),
            "--storm",
            str(out),
            "--json",
            str(out / "report.json"),
            "--md",
            str(out / "report.md"),
            "--title",
            "The 14 days of the test suite",
        ],
        cwd=REPO,
        env=env,
        check=True,
        capture_output=True,
        timeout=300,
    )
    return Played(out, seconds, before)


def test_no_wrong_number_is_public(played: Played) -> None:
    wrong = played.report["wrong"]
    assert wrong["examples"] == []
    assert wrong["totals_examples"] == []
    assert (wrong["store_days"], wrong["numbers"], wrong["rows_missing"], wrong["totals"]) == (
        0,
        0,
        0,
        0,
    )
    assert played.report["dataset"]["wrong"] == []


def test_no_day_is_lost_and_nothing_is_silent(played: Played) -> None:
    assert played.report["days"] == plans.REPLAY_DAYS
    assert played.report["lost_days"] == []
    assert played.report["silent"]["examples"] == []
    # The month ended inside the 14 days: its dataset was asked for once, and built.
    assert played.report["dataset"]["asked"] == 1
    assert played.report["dataset"]["not_built"] == []


def test_every_trouble_was_played_on_a_store_the_monitor_read(played: Played) -> None:
    met = played.report["met"]
    assert met["store_troubles"] == sorted(TROUBLES)
    assert met["machine_troubles"] == sorted(MACHINE_TROUBLES)
    assert met["episodes_played_on_another_store"] == 0
    assert met["episodes_not_played"] == 0


def test_the_machine_troubles_did_bite(played: Played) -> None:
    statuses = Counter(str(r["status"]) for r in played.runs)
    assert statuses["crashed"] >= 1  # the disk was full (INC-018)
    # The shard that read the store cleared the evening before died, and the retry of
    # that day read it (INC-016, INC-025).
    tuesday = played.timeline[5]["runs"]
    assert "runner died" in tuesday[0]["shards"].values()
    assert len([r for r in played.runs_of(5) if r["status"] in ("ok", "partial")]) == 2
    # Two stores in another currency on one day: the first run is held, the retry
    # publishes (D-087, INC-024).
    assert [r["status"] for r in played.runs_of(6)] == ["held", "partial"]
    # The run of 31 Dec started at 23:46 and ended in 2027.
    year_end = played.runs_of(7)[-1]
    assert str(year_end["started_at"]).startswith("2026-12-31T23:")
    assert str(year_end["finished_at"]).startswith("2027-01-01T00:")


def test_every_check_did_its_work(played: Played) -> None:
    holds = played.holds()
    small = f"storm-{plans.REPLAY_SMALL:03d}"
    for key in (
        f"suspicious:{small}",  # INC-026: all prices of a 6-row store times 100
        "suspicious:storm-017",  # times 100
        "suspicious:storm-018",  # divided by 100
        "currency:storm-015",  # another currency
        "currency:storm-016",
        "currency:run",  # two at once: contained to the two (D-087, INC-024)
        "rejects:storm-021",  # prices as text
        "rows_drop:storm-019",  # the catalog halves
        "rows_rise:storm-020",  # the catalog doubles
    ):
        assert key in holds, key
    # A catalog priced for another visitor than the product page (INC-019), and a product
    # page converted to another currency (INC-017): held, with the reason said.
    assert any("the product page shows none of them" in w for w in played.not_updated("storm-013"))
    assert any("the page shows converted prices" in w for w in played.not_updated("storm-041"))
    notes = "\n".join(played.notes())
    for said in (
        "kept: ",  # INC-021: an option listed without a price keeps its last good row
        "trade-only: ",  # D-083
        "add-ons: ",  # D-091
        "storm-012: moved, none of the",  # D-082: every id is new
        "storm-012: back at its address",  # cleared by hand
        "storm-037: moved, its address answers from",  # D-082: the shop moved
        "every store's page was due in this run",  # INC-024
    ):
        assert said in notes, said
    assert played.report["kept_rows"] > 0


def test_a_store_taken_off_the_list_comes_back(played: Played) -> None:
    # INC-022: the two-miss rule takes stores off in the first days; the trial reads
    # them, and with a Terms reading in date they are on the list again.
    lineup = json.loads(
        subprocess.run(
            ["git", "--git-dir", str(played.out / "remote.git"), "show", "main:data/lineup.json"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    )
    journal = [(j.get("id"), j.get("action")) for j in lineup["journal"]]
    benched = [sid for sid, action in journal if action == "benched"]
    back = [
        sid
        for i, (sid, action) in enumerate(journal)
        if action == "joined" and (sid, "benched") in journal[:i]
    ]
    assert benched
    assert back


def test_the_storm_leaves_this_repository_as_it_found_it(played: Played) -> None:
    assert played.untouched


def test_the_storm_takes_under_a_minute(played: Played) -> None:
    assert played.seconds < BUDGET_S, f"{played.seconds:.0f} s"
