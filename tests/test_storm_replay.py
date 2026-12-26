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
    # The last day is held whole, and rightly: no shop showed its whole catalog.
    assert played.report["rightly_held_days"] == ["2027-01-06"]
    assert played.report["day_old"]["values"] == 0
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
    assert statuses["crashed"] >= 1  # no shard started on 3 January (D-033)
    # The shard that read the store cleared the evening before died, and the retry of
    # that day read it (INC-016, INC-025).
    tuesday = played.timeline[5]["runs"]
    assert "runner died" in tuesday[0]["shards"].values()
    assert len([r for r in played.runs_of(5) if r["status"] in ("ok", "partial")]) == 2
    # Monday: the shard that reads three stores dies in the first run. The second run
    # sees two of them in another currency and is held whole (D-087, INC-024), and it is
    # the run that marks the third as moved: no run publishes before it is cleared
    # (INC-025).
    assert [r["status"] for r in played.runs_of(4)] == ["partial", "held"]
    # The day every catalog was priced for a visitor from abroad, read twice: only the two
    # stores that joined the list that day, and were not part of it, are public.
    abroad = played.runs_of(6)
    assert [r["status"] for r in abroad] == ["partial", "partial"]
    listed = {f"storm-{no:03d}" for no in range(1, plans.REPLAY_STORES + 1)}
    for run in abroad:
        assert len(run["published"]) == 2
        assert not set(run["published"]) & listed
    # A part of the prices of many stores times 100: the run-wide check holds exactly the
    # stores it points to, and the others are published (D-087).
    some = {f"storm-{no:03d}" for no in plans.REPLAY_SOME_TIMES_100}
    (jan2,) = played.runs_of(9)
    assert jan2["status"] == "partial"
    assert not some & set(jan2["published"])
    assert any(
        "run-wide check suspicious:run" in note and f"the {len(some)} stores it points to" in note
        for note in jan2["notes"]
    ), jan2["notes"]
    # The last day: every catalog ends early for our reader. So many stores are held at
    # once that the whole run is (store_holds:run), and nothing of the day is public.
    last_day = played.runs_of(13)
    assert [r["status"] for r in last_day] == ["crashed", "held"]
    assert "store_holds:run" in [h["key"] for h in last_day[-1]["guard"]["holds"]]
    # Three stores in another currency with the same numbers: the first run is held, the
    # second publishes without the three.
    same = {f"storm-{no:03d}" for no in plans.REPLAY_SAME_NUMBERS}
    assert [r["status"] for r in played.runs_of(12)] == ["held", "partial"]
    assert not same & set(played.runs_of(12)[-1]["published"])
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
        *(f"currency:storm-{no:03d}" for no in plans.REPLAY_TURNED),  # another currency
        "currency:run",  # two at once: the run is held whole (D-087, INC-024)
        "suspicious:run",  # a part of many stores' prices times 100
        "rejects:storm-021",  # prices as text
        "rows_drop:storm-019",  # the catalog halves
        "rows_rise:storm-020",  # the catalog doubles
        "currency:storm-043",  # another currency at the same numbers, on its page day
        "currency:storm-044",
        "currency:storm-047",  # the third: held with the run, then by its own page
        "rows_drop:storm-045",  # a catalog that ends early
    ):
        assert key in holds, key
    day_old = f"storm-{plans.REPLAY_DAY_OLD:03d}"
    # A catalog a day old on the day every price changed: behind a cache that says so in
    # its Age header it is not read (INC-028); without one, the product's own .js
    # disagrees (D-019).
    assert any("its catalog answer is 24 hours old" in w for w in played.not_updated("storm-024"))
    assert any(".js mismatch" in w for w in played.not_updated(day_old)), played.not_updated(
        day_old
    )
    # A catalog that lists every product twice, the second time under ids that are no
    # product on the storefront: the product checked is a new one, and it is not there.
    copies = f"storm-{plans.REPLAY_COPIES:03d}"
    assert any("no second-source check" in w for w in played.not_updated(copies)), (
        played.not_updated(copies)
    )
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
        "storm-034: moved, none of the",  # D-082: another shop at the store's address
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
