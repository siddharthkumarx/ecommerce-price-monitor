"""A day that stops early (D-102, INC-037).

31 Dec 2026: Shopify's shared edge refused one GitHub machine 212 seconds into the run,
four stores in a row answered with a block page, and the breaker (INC-001) stopped the day
after 15 of 158 stores. That was right. Wrong were the two things after it: the one
same-day retry (D-087) waits for GitHub's cron, which comes 6 to 11 hours late, and the
page said only "15 of 158 stores"."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
import yaml

from pricemon.schedule import (
    RETRY_AFTER,
    RETRY_EARLY,
    RETRY_WAIT_STEP,
    RETRY_WAITS,
    main,
    retry_decision,
    retry_wait_s,
)
from pricemon.site import (
    _not_updated,
    joined_text,
    pill_text,
    real_changes,
    second_run_text,
    stopped_early,
)

ROOT = Path(__file__).resolve().parents[1]
SLOT = "2026-12-31T06:17:00Z"
ENDED = datetime(2026, 12, 31, 6, 23, 10, tzinfo=UTC)
HALT = "run halted: 4 stores answered challenge pages within 120s"


def _halted(**over: Any) -> dict[str, Any]:
    """The run of 31 Dec 2026 in small: 15 published, 4 blocked, 137 not reached of 156,
    one resting, one new store never read."""
    left: list[dict[str, Any]] = [
        {
            "store_id": f"b{i}",
            "status": "failed",
            "reason": "blocked: cloudflare challenge (http 429)",
            "last_ok_at": "2026-12-30T06:17:14Z",
        }
        for i in range(4)
    ] + [
        {
            "store_id": f"s{i}",
            "status": "failed",
            "reason": "not read: the run halted in an earlier shard",
            "last_ok_at": "2026-12-30T06:17:14Z",
        }
        for i in range(137)
    ]
    left.append({"store_id": "new", "status": "failed", "reason": HALT, "last_ok_at": None})
    run = {
        "run_id": "20261231T061709Z",
        "started_at": "2026-12-31T06:17:09Z",
        "finished_at": "2026-12-31T06:23:10Z",
        "status": "partial",
        "dispatch": {"by": "trigger", "slot": SLOT},
        "edge": {"halted_reason": HALT},
        "published": [f"p{i}" for i in range(15)],
        "stores_published": 15,
        "stores_total": 158,
        "stores_not_updated": left,
        "stores_resting": [{"store_id": "r", "last_ok_at": "2026-12-24T06:17:14Z"}],
        "next_run": {"at": "2026-12-31T07:53:10Z", "why": "retry"},
    }
    return {**run, **over}


# The stores with live rows: those kept from earlier runs and those the run published.
KEPT = {f"b{i}" for i in range(4)} | {f"s{i}" for i in range(137)} | {"r"}
LIVE = KEPT | {f"p{i}" for i in range(15)}


# -- the second run comes on time ------------------------------------------------------
def test_the_waiting_jobs_reach_the_retry_and_none_breaks_the_45_minute_rule() -> None:
    assert timedelta(minutes=45) > RETRY_WAIT_STEP
    now = ENDED + timedelta(seconds=40)
    at = retry_decision([_halted()], SLOT, now=now)["at"]
    assert at == "2026-12-31T07:53:10Z"
    for _ in range(RETRY_WAITS):
        now += timedelta(seconds=retry_wait_s(at, now) + 20)  # each job starts a little later
    # What is left after the waits is inside the early window of a look.
    assert ENDED + RETRY_AFTER - now <= RETRY_EARLY
    assert retry_decision([_halted()], SLOT, now=now, due=True)["retry"] == "true"
    # Without the waits the same look says "later".
    early = ENDED + timedelta(minutes=5)
    assert retry_decision([_halted()], SLOT, now=early, due=True)["retry"] == "false"


def test_a_wait_is_never_negative_and_never_longer_than_one_step() -> None:
    at = "2026-12-31T07:53:10Z"
    assert retry_wait_s(at, datetime(2026, 12, 31, 9, 0, tzinfo=UTC)) == 0
    assert retry_wait_s(at, datetime(2026, 12, 31, 7, 53, 0, tzinfo=UTC)) == 10
    assert retry_wait_s(at, ENDED) == int(RETRY_WAIT_STEP.total_seconds())
    assert retry_wait_s("", ENDED) == 0


@pytest.mark.parametrize("retried", [False, True])
def test_the_command_says_how_long_to_wait(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], retried: bool
) -> None:
    import json

    runs = [_halted()]
    if retried:
        again = {"by": "retry", "slot": SLOT}
        runs.append(_halted(started_at="2026-12-31T07:54:00Z", dispatch=again))
    log = tmp_path / "runs.jsonl"
    log.write_text("".join(json.dumps(r) + "\n" for r in runs), encoding="utf-8")
    main(["retry", "--runs", str(log), "--slot", SLOT, "--now", "2026-12-31T06:24:00Z"])
    got = dict(line.split("=", 1) for line in capsys.readouterr().out.splitlines())
    assert (got["retry"], got["wait_s"]) == (("false", "0") if retried else ("true", "2580"))


def test_the_end_of_the_daily_run_starts_the_retry_workflow() -> None:
    wf = yaml.safe_load((ROOT / ".github" / "workflows" / "retry.yml").read_text())
    on = wf[True]
    assert on["workflow_run"] == {
        "workflows": ["daily"],
        "types": ["completed"],
        "branches": ["main"],
    }
    assert "workflow_dispatch" in on  # the owner's click stays
    jobs = wf["jobs"]
    waits = [n for n in jobs if n.startswith("wait-")]
    assert len(waits) == RETRY_WAITS
    assert "workflow_run" in jobs["look"]["if"]
    for name in waits:
        # A normal day ends after the look: no waiting job (D-104: also when one breaks).
        assert "needs.look.outputs.retry != 'false'" in jobs[name]["if"]
        assert "needs.look.result != 'skipped'" in jobs[name]["if"]
        assert jobs[name]["timeout-minutes"] * 60 > RETRY_WAIT_STEP.total_seconds()
        assert jobs[name]["timeout-minutes"] <= 45
        assert jobs[name]["permissions"] == {"contents": "read"}
    # Skipped jobs before it must not skip the retry of a click or of the cron.
    assert set(jobs["retry"]["needs"]) == {"look", *waits}
    assert "!cancelled()" in jobs["retry"]["if"]
    assert "needs.look.outputs.retry != 'false'" in jobs["retry"]["if"]
    # A run that waits holds back no click: the lock is on the last job only.
    assert "concurrency" not in wf
    assert jobs["retry"]["concurrency"] == {"group": "retry", "cancel-in-progress": False}


# -- what a visitor reads ---------------------------------------------------------------
def test_a_run_that_stopped_early_says_what_is_live_and_what_comes_next() -> None:
    run = _halted()
    assert stopped_early(run)
    assert pill_text(run, run, LIVE, second_run_text(run)) == (
        "Live prices from 157 of 158 stores. The run of 31 Dec 2026, 06:17 UTC stopped early, "
        "after 15 stores. 142 others show their last good prices, each with its date. 1 new "
        "store waits for its first read. A second run is planned for about 07:53 UTC the same day."
    )
    # As status.json holds the resting stores: counted, and listed under "resting".
    listed = {**run, "stores_resting": 1, "resting": run["stores_resting"]}
    assert "142 others" in pill_text(listed, run, LIVE)


def test_no_second_run_is_promised_when_none_is_planned() -> None:
    daily = _halted(next_run={"at": "2027-01-01T06:17:00Z", "why": "daily"})
    for run in (daily, _halted(next_run=None), _halted(next_run={"why": "retry"})):
        assert second_run_text(run) == ""
        assert "second run" not in pill_text(run, run, LIVE, second_run_text(run))
    assert second_run_text(None) == ""


def test_a_day_with_slow_stores_or_a_held_run_keeps_its_words() -> None:
    slow = [
        {"store_id": f"x{i}", "status": "failed", "reason": "retries exhausted: http 429"}
        for i in range(30)
    ]
    few = {"stores_published": 128, "published": ["p"] * 128, "stores_not_updated": slow}
    assert not stopped_early(_halted(**few))  # under 90 %, but no store was left unasked
    nearly = _halted(stores_published=150, published=["p"] * 150)
    assert not stopped_early(nearly)
    assert not stopped_early(_halted(status="held"))
    assert not stopped_early(_halted(status="crashed"))


def test_a_store_never_read_is_new_not_empty() -> None:
    new = {"status": "failed", "reason": HALT, "last_ok_at": None}
    assert _not_updated(new, 0) == "new on the list · waits for its first read"
    read = {**new, "last_ok_at": "2026-12-30T06:17:14Z"}
    assert _not_updated(read, 5) == "not updated · prices of 30 Dec"


# -- the stores that join in a run -------------------------------------------------------
def test_a_joining_stores_first_rows_are_no_new_products() -> None:
    """31 Dec 2026: three stores joined with 1,781 rows. The dashboard said "New 1,982",
    the README "201 new product options", for one and the same run."""
    run = {"events": {"new": 1982, "price_up": 700}, "baseline_rows": 1781, "stores_added": "abc"}
    assert real_changes(run) == {"new": 201, "price_up": 700}
    assert joined_text(run) == (
        "3 stores joined in this run: their 1,781 product options are a starting point, not changes"
    )
    one = {"events": {"new": 1}, "baseline_rows": 1, "stores_added": ["a"]}
    assert real_changes(one) == {"new": 0}
    assert joined_text(one) == (
        "1 store joined in this run: its 1 product option is a starting point, not a change"
    )
    plain = {"events": {"new": 5}, "stores_added": []}
    assert real_changes(plain) == {"new": 5}
    assert joined_text(plain) == ""
    assert real_changes(None) == {}
    assert joined_text(None) == ""


def test_the_dashboard_and_the_readme_name_the_same_number_of_new_products() -> None:
    """On the committed data: the page's own list against the feed's daily numbers."""
    import json

    runs = [json.loads(x) for x in (ROOT / "data" / "runs.jsonl").read_text().splitlines() if x]
    feed = json.loads((ROOT / "data" / "public" / "feed.json").read_text())
    for day in feed["daily"][-14:]:
        same = [
            r
            for r in runs
            if r["started_at"].startswith(day["date"]) and r["status"] in ("ok", "partial")
        ]
        ours = sum(real_changes(r).get("new", 0) for r in same)
        assert ours == day["new"] - day["baseline_rows"], day["date"]
