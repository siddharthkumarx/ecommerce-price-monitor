"""INC-027: only days on the list count towards quarantine. A store that was off the list
for two weeks (benched, moved, retired) and came back was quarantined before its first
read: it was read on its weekday only, missed two runs for "a reason of its own", and the
two-miss rule took it off again."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from pricemon.health import QUARANTINE_DAYS, QUARANTINED, STALE_RUNS, quarantined_ids, store_health
from pricemon.lineup import own_misses
from pricemon.pace import PaceState
from pricemon.run import split_resting
from pricemon.stores import Store
from tests.test_health import START, run

AWAY = QUARANTINE_DAYS + 6


def away_and_back() -> list[dict[str, Any]]:
    """Day 0: a and b published. Then b is off the list: the runs do not name it."""
    return [run(0, ["a", "b"])] + [run(d, ["a"]) for d in range(1, AWAY + 1)]


def test_a_store_back_on_the_list_is_read_on_its_first_day() -> None:
    runs = away_and_back()
    b = store_health(runs, ["a", "b"])["b"]
    assert (b.state, b.missed_runs, b.days_unpublished) == ("healthy", 0, 0)
    assert quarantined_ids(runs, ["a", "b"]) == set()
    # Every day of its first week back the run reads it, whatever its weekday.
    store = Store(id="b", name="B", category="audio", host="b.example", terms="no_ban")
    for d in range(7):
        at = datetime(2026, 12, 22, 6, 17, tzinfo=UTC) + timedelta(days=d)
        to_read, skipped = split_resting([store], PaceState(), at, quarantined_ids(runs, ["b"]))
        assert (to_read, skipped) == ([store], {})


def test_its_misses_count_from_the_day_it_is_back() -> None:
    runs = away_and_back()
    for n in range(1, STALE_RUNS + 2):
        runs.append(run(AWAY + n, ["a"], ["b"]))
        b = store_health(runs, ["a", "b"])["b"]
        assert b.missed_runs == n
        assert b.days_unpublished == n - 1
        assert b.state == ("stale" if n >= STALE_RUNS else "healthy")
    # Still failing two weeks after it came back: quarantined, as any listed store.
    runs = away_and_back() + [run(AWAY + n, ["a"], ["b"]) for n in range(1, QUARANTINE_DAYS + 2)]
    assert store_health(runs, ["a", "b"])["b"].state == QUARANTINED


def test_published_after_it_is_back_it_is_a_store_like_any_other() -> None:
    runs = [*away_and_back(), run(AWAY + 1, ["a", "b"]), run(AWAY + 2, ["a"], ["b"])]
    b = store_health(runs, ["a", "b"])["b"]
    assert (b.state, b.missed_runs, b.days_unpublished) == ("healthy", 1, 1)
    assert b.last_ok_at == (START + timedelta(days=AWAY + 1)).strftime("%Y-%m-%dT%H:%M:%SZ")


def test_a_held_run_or_an_old_record_does_not_take_a_store_off_the_list() -> None:
    # b fails every day; one run in between is held and names nobody, and one record is
    # of the kind written before runs named their stores. Neither starts b's time again.
    runs = [run(0, ["a", "b"])]
    for d in range(1, QUARANTINE_DAYS + 1):
        if d == 5:
            runs.append({**run(d, []), "status": "held"})
        elif d == 9:
            old = run(d, ["a"], ["b"])
            del old["published"]
            runs.append(old)
        else:
            runs.append(run(d, ["a"], ["b"]))
    assert store_health(runs, ["a", "b"])["b"].state == QUARANTINED


def test_a_store_never_off_the_list_keeps_the_rule_it_had() -> None:
    runs = [run(0, ["a", "b"])] + [run(d, ["a"], ["b"]) for d in range(1, QUARANTINE_DAYS + 1)]
    b = store_health(runs, ["a", "b"])["b"]
    assert (b.state, b.missed_runs, b.days_unpublished) == (
        QUARANTINED,
        QUARANTINE_DAYS,
        QUARANTINE_DAYS,
    )


def test_the_two_miss_rule_has_no_quarantine_to_count_for_a_store_just_back() -> None:
    # What took the store off again: two runs that did not read it, each a miss of its own.
    runs = away_and_back()
    assert quarantined_ids(runs, ["a", "b"]) == set()
    back = run(AWAY + 1, ["a", "b"])
    assert own_misses(back) == {}
