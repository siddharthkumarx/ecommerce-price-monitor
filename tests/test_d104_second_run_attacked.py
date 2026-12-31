"""The second run of a day, attacked (D-104). D-102 lets the end of the daily run start it;
each test here is one way in which that could go wrong, played on the workflow files
themselves (``tests/retry_machine.py``: no GitHub, no store)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from pricemon.schedule import (
    RETRY_WAIT_STEP,
    RETRY_WAITS,
    gate,
    next_run,
    retry_decision,
    run_place,
)
from pricemon.site import second_run_text
from tests.retry_machine import Machine, load, stamp

SLOT = "2026-12-31T06:17:00Z"
HALT = "run halted: 4 stores answered challenge pages within 120s"
END = datetime(2026, 12, 31, 6, 23, 10, tzinfo=UTC)


def _run(
    start: str = "06:17:09",
    end: str = "06:23:10",
    published: int = 15,
    by: str = "trigger",
    **over: Any,
) -> dict[str, Any]:
    left = [
        {"store_id": f"s{i}", "status": "failed", "reason": HALT} for i in range(158 - published)
    ]
    run = {
        "run_id": f"20261231T{start.replace(':', '')}Z",
        "started_at": f"2026-12-31T{start}Z",
        "finished_at": f"2026-12-31T{end}Z",
        "status": "partial",
        "trigger": "workflow_dispatch",
        "dispatch": {"by": by, "slot": SLOT} if by else None,
        "published": [f"p{i}" for i in range(published)],
        "stores_total": 158,
        "stores_not_updated": left if published < 150 else [],
        "edge": {"halted_reason": HALT} if published < 150 else {},
    }
    return {**run, **over}


def _good(start: str, end: str, by: str = "") -> dict[str, Any]:
    return _run(start, end, 156, by)


def _title(by: str = "", status: str = "completed", at: str = "2026-12-31T06:17:00Z") -> Any:
    return {
        "title": f"daily, slot auto{', retry' if by == 'retry' else ''}",
        "status": status,
        "at": at,
    }


@pytest.fixture
def day(tmp_path: Path) -> Machine:
    """31 Dec 2026, 40 seconds after a run that stopped after 15 of 158 stores."""
    return Machine(tmp_path, END + timedelta(seconds=40), [_run()], [_title()])


# -- what already held ------------------------------------------------------------------
def test_the_second_run_starts_90_minutes_after_the_end(day: Machine) -> None:
    day.daily_ended()
    assert len(day.retries()) == 1
    late = datetime.fromisoformat(day.retries()[0].replace("Z", "+00:00")) - END
    assert timedelta(minutes=86) <= late <= timedelta(minutes=95)


def test_a_normal_day_is_one_short_look(day: Machine) -> None:
    day.runs = [_good("06:17:09", "06:55:00", "trigger")]
    got = day.daily_ended()
    assert got["look"] == "success"
    assert {v for k, v in got.items() if k != "look"} == {"skipped"}
    assert day.started() == []


def test_a_late_daily_event_that_skips_starts_no_second_run_twice(day: Machine) -> None:
    """GitHub's own 06:17 event comes in the afternoon, finds the slot filled and skips:
    its end asks again, while the retry is going and has no record yet."""
    day.daily.append(_title("retry", "in_progress", "2026-12-31T07:53:00Z"))
    day.now = datetime(2026, 12, 31, 8, 10, tzinfo=UTC)
    day.daily_ended()
    assert day.retries() == []


def test_two_ends_at_once_start_one_second_run(day: Machine) -> None:
    """Two events: the lock lets the last jobs in one after the other, and the second one
    finds the first one's run by its name."""
    assert load("retry.yml")["jobs"]["retry"]["concurrency"]["cancel-in-progress"] is False
    day.daily_ended()
    day.daily.append(_title("retry", "queued", "2026-12-31T07:53:00Z"))
    day.now = END + timedelta(seconds=40)
    day.daily_ended()
    assert len(day.retries()) == 1


# -- a run that leaves no record ----------------------------------------------------------
def test_a_run_that_died_without_a_record_gets_its_second_run(day: Machine) -> None:
    """The machine of the run job died, the run was cancelled, or its files were not pushed
    (INC-036 says that the retry runs that day again): the log has no line of it."""
    day.runs = []
    day.daily_ended()
    assert len(day.retries()) == 1
    assert day.started()[0]["slot"] == SLOT
    # The retry's own gate lets it in, as it lets in any run for a slot nobody filled.
    assert gate("workflow_dispatch", [], day.now, slot=SLOT, by="retry")["run"] == "true"


def test_a_check_of_the_trigger_is_no_lost_run(day: Machine) -> None:
    """``slot=check`` reads nothing and leaves no record: that is no run that died."""
    day.runs = []
    day.daily_ended("daily, slot check")
    assert day.started() == []


def test_a_waiting_click_that_was_cancelled_starts_nothing(day: Machine) -> None:
    """GitHub cancels a run that waits when a newer one queues behind it. The run of the
    slot is still going then, and its record says what is needed."""
    day.runs = []
    good = _good("06:17:09", "06:55:00", "trigger")
    day.events.append((datetime(2026, 12, 31, 6, 56, tzinfo=UTC), lambda m: m.runs.append(good)))
    day.daily_ended()
    assert day.started() == []


# -- a click by hand ----------------------------------------------------------------------
def test_a_good_run_by_hand_during_the_wait_makes_the_second_run_needless(day: Machine) -> None:
    good = _good("06:40:00", "07:20:00")
    day.events.append((datetime(2026, 12, 31, 7, 20, tzinfo=UTC), lambda m: m.runs.append(good)))
    day.daily_ended()
    assert day.retries() == []  # 158 stores would have been asked a second time for nothing
    assert (
        gate("workflow_dispatch", [_run(), good], day.now, slot=SLOT, by="retry")["run"] == "false"
    )


def test_a_short_run_by_hand_moves_the_second_run_to_90_minutes_after_it(day: Machine) -> None:
    short = _run("07:00:00", "07:40:00", 40, "")
    got = retry_decision([_run(), short], SLOT, now=datetime(2026, 12, 31, 7, 41, tzinfo=UTC))
    assert (got["retry"], got["at"]) == ("true", "2026-12-31T09:10:00Z")


# -- midnight -----------------------------------------------------------------------------
def _late() -> dict[str, Any]:
    return _run("20:20:00", "23:10:00", by="watchdog")


def test_no_second_run_on_another_day() -> None:
    """D-087: "never on another day". A run that the watchdog started late ends at 23:10:
    90 minutes later it is the next day, whose own run is six hours away."""
    now = datetime(2026, 12, 31, 23, 11, tzinfo=UTC)
    assert retry_decision([_late()], SLOT, now=now)["retry"] == "false"
    early = _run()
    night = datetime(2027, 1, 1, 0, 30, tzinfo=UTC)
    assert retry_decision([early], SLOT, now=night)["retry"] == "false"
    assert gate("workflow_dispatch", [early], night, slot=SLOT, by="retry")["run"] == "false"


def test_the_page_promises_no_second_run_after_midnight() -> None:
    late = _late()
    plan = next_run([], late, datetime(2026, 12, 31, 23, 10, tzinfo=UTC))
    assert plan == {"at": "2027-01-01T06:17:00Z", "why": "daily"}
    assert second_run_text({**late, "next_run": plan}) == ""


# -- a broken machine -----------------------------------------------------------------------
@pytest.mark.parametrize("broken", ["look", *[f"wait-{i + 1}" for i in range(RETRY_WAITS)]])
def test_one_broken_job_does_not_cost_the_day_its_second_run(day: Machine, broken: str) -> None:
    day.daily_ended(broken=(broken,))
    assert len(day.retries()) == 1


def test_a_broken_look_on_a_normal_day_starts_nothing(day: Machine) -> None:
    day.runs = [_good("06:17:09", "06:55:00", "trigger")]
    before = day.now
    day.daily_ended(broken=("look",))
    assert day.started() == []
    assert day.now - before < timedelta(minutes=5)  # nobody waits for nothing


def test_the_waits_cover_90_minutes_when_one_of_them_breaks() -> None:
    assert (RETRY_WAITS - 1) * RETRY_WAIT_STEP + timedelta(minutes=25) >= timedelta(minutes=90)


# -- a run that the watchdog started ------------------------------------------------------------
def _watchdog(day: Machine) -> dict[str, str]:
    """The watchdog finds the slot empty at 16:30 and starts the run with the workflow's own
    token. GitHub sends no event at the end of such a run (31 Dec 2026: nothing followed
    the second run). Returns the inputs it gave the retry workflow."""
    day.runs, day.now = [], datetime(2026, 12, 31, 16, 30, tzinfo=UTC)
    day.run("watchdog.yml", {"event_name": "schedule"})
    told = {s["workflow"]: s for s in day.started()}
    assert told["daily.yml"]["by"] == "watchdog"
    return {k: v for k, v in told.get("retry.yml", {}).items() if k in ("after", "lost")}


CLICK = {"event_name": "workflow_dispatch"}


@pytest.mark.parametrize(("minutes", "due"), [(6, "18:07"), (54, "18:55"), (86, "19:27")])
def test_a_watchdog_run_that_stops_early_gets_its_second_run(
    day: Machine, minutes: int, due: str
) -> None:
    inputs = _watchdog(day)
    end = datetime(2026, 12, 31, 16, 31, tzinfo=UTC) + timedelta(minutes=minutes)
    short = _run("16:31:00", f"{end:%H:%M:%S}", by="watchdog")
    day.events.append((end, lambda m: m.runs.append(short)))
    day.run("retry.yml", CLICK, inputs)
    assert len(day.retries()) == 1
    first, plan = (datetime.strptime(t, "%H:%M") for t in (day.retries()[0][11:16], due))
    assert timedelta(minutes=-25) <= first - plan <= timedelta(minutes=5)


def test_a_watchdog_run_that_dies_gets_its_second_run(day: Machine) -> None:
    day.run("retry.yml", CLICK, _watchdog(day))
    assert len(day.retries()) == 1


def test_a_watchdog_run_that_publishes_gets_none(day: Machine) -> None:
    inputs = _watchdog(day)
    good = _good("16:31:00", "17:10:00", "watchdog")
    day.events.append((datetime(2026, 12, 31, 17, 10, tzinfo=UTC), lambda m: m.runs.append(good)))
    day.run("retry.yml", CLICK, inputs)
    assert day.retries() == []


def test_a_watchdog_run_that_still_goes_is_not_doubled(day: Machine) -> None:
    inputs = _watchdog(day)
    day.daily.append(_title("", "in_progress", "2026-12-31T16:31:00Z"))
    day.run("retry.yml", CLICK, inputs)
    assert day.retries() == []


def test_the_owners_click_on_the_retry_still_waits_for_nothing(day: Machine) -> None:
    day.now = datetime(2026, 12, 31, 9, 0, tzinfo=UTC)
    got = day.run("retry.yml", {"event_name": "workflow_dispatch"})
    assert got["look"] == "skipped"
    assert [t[11:16] for t in day.retries()] == ["09:00"]
    assert stamp(day.now)[11:16] == "09:00"


# -- the runs table ----------------------------------------------------------------------------
def test_the_second_run_is_never_the_run_on_time() -> None:
    """A held or crashed first run started on time; the run that repaired its day is the
    second run, not the other way round."""
    held = {**_run(), "status": "held"}
    again = _good("07:54:00", "08:30:00", "retry")
    by_hand = _good("10:00:00", "10:40:00")
    runs = [held, again, by_hand]
    now = datetime(2026, 12, 31, 11, 0, tzinfo=UTC)
    assert [run_place(r, runs, now) for r in runs] == ["on time", "second run", "extra run"]
    late = {**_run("16:30:00", "17:10:00", by="watchdog"), "status": "crashed"}
    assert run_place(late, [late], datetime(2026, 12, 31, 18, 0, tzinfo=UTC)) == "late"
