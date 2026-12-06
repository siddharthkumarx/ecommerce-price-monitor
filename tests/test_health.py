"""D-073 (review R-06, S-5, D-053): store health states and quarantine. A store not
published for 14 days is quarantined, read once a week, never makes a run partial, and
is proposed for retirement once; a clean read makes it healthy again; a store becoming
stale raises one alert line."""

from __future__ import annotations

import time
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from pricemon.alert import needs_alert, render, write_proposals
from pricemon.currency import slot_weekday
from pricemon.health import (
    QUARANTINE_DAYS,
    QUARANTINED,
    STALE_RUNS,
    entered,
    health_json,
    quarantined_ids,
    store_health,
    weekly_read_due,
)
from pricemon.outputs import append_run
from pricemon.pace import PaceState, update_pace
from pricemon.run import EXIT_OK, RunConfig, process, quarantined_fetch, split_resting
from pricemon.stores import Store
from tests.test_outputs import catalog, fetched

START = datetime(2026, 12, 1, 6, 17, tzinfo=UTC)


def run(day: int, published: list[str], missing: list[str] = (), **kw: Any) -> dict[str, Any]:  # type: ignore[assignment]
    at = START + timedelta(days=day)
    return {
        "run_id": at.strftime("%Y%m%dT%H%M%SZ"),
        "started_at": at.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "status": kw.get("status", "partial" if missing else "ok"),
        "published": published,
        "stores_not_updated": [
            {"store_id": s, "status": "failed", "reason": "retries exhausted: http 429"}
            for s in missing
        ],
        "stores_resting": [{"store_id": s} for s in kw.get("resting", [])],
    }


def history(days: int, fail: str = "b") -> list[dict[str, Any]]:
    """Day 0: a and b published; then b fails every day."""
    return [run(0, ["a", "b"])] + [run(d, ["a"], [fail]) for d in range(1, days + 1)]


# -- the states -----------------------------------------------------------------------
def test_states_from_the_run_log() -> None:
    h = store_health(history(2), ["a", "b"])
    assert (h["a"].state, h["b"].state) == ("healthy", "healthy")
    assert h["b"].missed_runs == 2
    h = store_health(history(STALE_RUNS), ["a", "b"], slow={"a"})
    assert (h["a"].state, h["b"].state) == ("slow", "stale")
    assert h["b"].last_ok_at == "2026-12-01T06:17:00Z"
    h = store_health(history(QUARANTINE_DAYS), ["a", "b"])
    assert h["b"].state == QUARANTINED
    assert h["b"].days_unpublished == QUARANTINE_DAYS
    # A held run is nobody's fault: it does not count as a missed run.
    held = [run(0, ["a", "b"]), run(1, [], status="held"), run(2, [], status="held")]
    assert store_health(held, ["a", "b"])["b"].missed_runs == 0


def test_resting_and_quarantine_wins_over_resting() -> None:
    runs = [run(0, ["a", "b"]), run(1, ["a"], resting=["b"])]
    assert store_health(runs, ["a", "b"])["b"].state == "resting"
    runs = [run(0, ["a", "b"])] + [run(d, ["a"], resting=["b"]) for d in range(1, 15)]
    assert store_health(runs, ["a", "b"])["b"].state == QUARANTINED


def test_a_store_never_published_is_quarantined_14_days_after_it_was_listed() -> None:
    runs = [run(d, ["a"], ["new"]) for d in range(0, QUARANTINE_DAYS)]
    assert store_health(runs, ["a", "new"])["new"].state == "stale"
    runs.append(run(QUARANTINE_DAYS, ["a"], ["new"]))
    assert store_health(runs, ["a", "new"])["new"].state == QUARANTINED


def test_entering_is_reported_once() -> None:
    before = store_health(history(QUARANTINE_DAYS - 1), ["a", "b"])
    after = store_health(history(QUARANTINE_DAYS), ["a", "b"])
    assert entered(before, after, QUARANTINED) == ["b"]
    again = store_health(history(QUARANTINE_DAYS + 1), ["a", "b"])
    assert entered(after, again, QUARANTINED) == []
    record = health_json(after, again)
    assert record["counts"] == {
        "healthy": 1,
        "slow": 0,
        "stale": 0,
        "resting": 0,
        "quarantined": 1,
    }
    assert record["quarantined"][0]["store_id"] == "b"


def test_a_clean_read_makes_a_quarantined_store_healthy() -> None:
    runs = [*history(QUARANTINE_DAYS + 2), run(QUARANTINE_DAYS + 3, ["a", "b"])]
    assert store_health(runs, ["a", "b"])["b"].state == "healthy"


# -- reading once a week --------------------------------------------------------------
def test_a_quarantined_store_is_read_on_its_weekday_only() -> None:
    sid = "b"
    stores = [Store(id=sid, name="B", category="audio", host="b.example", terms="no_ban")]
    day = date(2026, 12, 7)
    on = day + timedelta(days=(slot_weekday(sid) - day.weekday()) % 7)
    assert weekly_read_due(sid, on)
    for d in range(7):
        at = datetime.combine(on + timedelta(days=d), datetime.min.time(), tzinfo=UTC)
        to_read, skipped = split_resting(stores, PaceState(), at, {sid})
        assert (to_read == stores) == (d == 0)
        if d:
            assert skipped[sid].status == "quarantined"
            assert skipped[sid].reason is not None
            assert skipped[sid].reason.startswith("quarantined: not published for 14 days")
    # Not quarantined: read every day.
    to_read, _ = split_resting(stores, PaceState(), datetime(2026, 12, 8, tzinfo=UTC))
    assert to_read == stores


def test_a_store_not_read_for_quarantine_changes_nothing_in_the_pace_memory() -> None:
    store = Store(id="b", name="B", category="audio", host="b.example", terms="no_ban")
    state = PaceState()
    update_pace(state, [quarantined_fetch(store, START)], START)
    assert state.stores == {}


def test_quarantined_ids_from_the_committed_log() -> None:
    assert quarantined_ids(history(QUARANTINE_DAYS), ["a", "b"]) == {"b"}
    assert quarantined_ids([], ["a"]) == set()


# -- the run, the alert and the proposal ------------------------------------------------
def test_a_run_whose_only_unpublished_store_is_quarantined_is_ok(tmp_path: Path) -> None:
    cfg = RunConfig(stores=tmp_path / "stores.yml", data=tmp_path / "data")
    for r in history(QUARANTINE_DAYS):
        append_run(cfg.data, r)
    at = START + timedelta(days=QUARANTINE_DAYS + 1)
    store = Store(id="b", name="B", category="audio", host="b.example", terms="no_ban")
    code, rec = process(
        cfg, [fetched("a", catalog(3), at), quarantined_fetch(store, at)], at, time.monotonic()
    )
    assert code == EXIT_OK
    assert rec["status"] == "ok"
    assert rec["stores_ok"] == 1
    # Still said everywhere: not updated, quarantined.
    [entry] = rec["stores_not_updated"]
    assert (entry["store_id"], entry["status"], entry["health"]) == (
        "b",
        "quarantined",
        QUARANTINED,
    )
    assert rec["health"]["counts"][QUARANTINED] == 1
    assert rec["health"]["entered_quarantine"] == []  # entered the run before


def test_entering_stale_and_quarantine_alert_once_and_propose_once(tmp_path: Path) -> None:
    listed = ["a", "b"]
    stale_rec = {
        **run(STALE_RUNS, ["a"], ["b"]),
        # 1 of 1: the 90 % floor is not what raises this alert.
        "stores_ok": 1,
        "stores_total": 1,
        "health": health_json(
            store_health(history(STALE_RUNS - 1), listed), store_health(history(STALE_RUNS), listed)
        ),
    }
    assert needs_alert(2, stale_rec)
    text = render(2, stale_rec, None)
    assert text.count("- stale `b`") == 1
    later = {
        **stale_rec,
        "health": health_json(
            store_health(history(STALE_RUNS), listed), store_health(history(STALE_RUNS + 1), listed)
        ),
    }
    assert not needs_alert(2, later)

    q_rec = {
        **run(QUARANTINE_DAYS, ["a"], ["b"]),
        "health": health_json(
            store_health(history(QUARANTINE_DAYS - 1), listed),
            store_health(history(QUARANTINE_DAYS), listed),
        ),
    }
    assert "- quarantined `b`" in render(2, q_rec, None)
    stores = tmp_path / "stores.yml"
    stores.write_text(
        "stores:\n"
        "  - {id: a, name: A, category: audio, host: a.example, terms: no_ban}\n"
        "  - {id: b, name: B, category: fitness, host: b.example, terms: no_ban}\n"
    )
    [path] = write_proposals(q_rec, tmp_path / "proposals", stores)
    body = path.read_text()
    assert path.name == "b.md"
    assert "uv run python -m pricemon.retire --id b" in body
    assert "Fitness" in body
    assert "Nothing goes live without your approval." in body
    assert write_proposals(later, tmp_path / "none", stores) == []
