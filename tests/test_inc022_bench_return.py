"""INC-022 (storm-1223): a store taken off the list could never come back.

The two-miss rule (D-084 Part B) sends a store back to the trial, and a trial graduate
joins only with a Terms reading of at most 30 days. The entry of a store taken off the
list carried no date of its Terms reading, so the rule could never say yes: in the storm
156 stores left the list in 60 days and none returned, and nothing told the owner.

Now the entry keeps the date the store's Terms were last read (``config/terms-read.yml``,
or the date it joined with), the 30-day rule decides as written, and the lineup counts the
graduates that wait for nothing but a Terms reading; the weekly owner check says it."""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import yaml

from pricemon import lineup, owner, trial
from tests.test_lineup_trial import DAY1, _listed, _miss, _run


def _clean_reads(state: dict[str, Any], sid: str, first: date, n: int = 5) -> None:
    for k in range(n):
        day = first + timedelta(days=k)
        trial.record_reads(
            state,
            day,
            [
                {
                    "id": sid,
                    "outcome": "ok",
                    "retries": 0,
                    "answers": {"product .js": {"200": 1}},
                    "currency_check": "proven today",
                }
            ],
        )


def _bench(read_on: dict[str, date]) -> tuple[list[dict[str, Any]], dict[str, Any], str, date]:
    listed = _listed()
    sid = listed[0]["id"]
    runs = [_run(DAY1, [_miss(sid)]), _run(DAY1 + timedelta(days=1), [_miss(sid)])]
    day = DAY1 + timedelta(days=2)
    new = lineup.decide(day, listed, lineup.empty(), runs, [], terms_read=read_on)
    return listed, new, sid, day


def test_a_store_taken_off_the_list_keeps_its_terms_date_and_comes_back() -> None:
    listed, lu, sid, day = _bench({_listed()[0]["id"]: DAY1 - timedelta(days=9)})
    (entry,) = lu["benched"]
    assert entry["terms_checked"] == (DAY1 - timedelta(days=9)).isoformat()
    # Back on the trial, five clean reads on five days, and it joins again by the rule.
    state: dict[str, Any] = {"stores": []}
    trial.sync(state, {s["id"] for s in listed} - {sid}, lu["benched"], day)
    assert state["stores"][0]["terms_checked"] == entry["terms_checked"]
    _clean_reads(state, sid, day)
    back_on = day + timedelta(days=5)
    grads = trial.graduates(state, back_on)
    assert [g["id"] for g in grads] == [sid]
    new = lineup.decide(back_on, listed, lu, [], grads)
    assert new["today"]["joined"] == [{"id": sid}]
    assert new["benched"] == []
    assert new["trial"]["terms_due"] == 0
    assert sid in {s["id"] for s in lineup.merged_stores(listed, new)}


def test_an_old_reading_keeps_it_out_and_the_owner_is_told() -> None:
    listed, lu, sid, day = _bench({_listed()[0]["id"]: DAY1 - timedelta(days=27)})
    state: dict[str, Any] = {"stores": []}
    trial.sync(state, set(), lu["benched"], day)
    _clean_reads(state, sid, day)
    back_on = day + timedelta(days=5)  # the reading is 34 days old now
    grads = trial.graduates(state, back_on)
    new = lineup.decide(back_on, listed, lu, [], grads, trial=trial.public_counts(state))
    assert new["today"]["joined"] == []
    assert [b["id"] for b in new["benched"]] == [sid]
    assert new["trial"]["graduates_waiting"] == 0
    assert new["trial"]["terms_due"] == 1
    line = owner.store_list_line(new)
    assert line.startswith("12. Store list: 150 listed; 1 taken off the list and not back;")
    assert "1 graduate waits only for a Terms reading of at most 30 days" in line
    assert sid not in line  # counts only


def test_a_store_with_no_known_reading_waits_and_is_counted() -> None:
    listed, lu, sid, day = _bench({})
    assert "terms_checked" not in lu["benched"][0]
    state: dict[str, Any] = {"stores": []}
    trial.sync(state, set(), lu["benched"], day)
    _clean_reads(state, sid, day)
    back_on = day + timedelta(days=5)
    new = lineup.decide(back_on, listed, lu, [], trial.graduates(state, back_on))
    assert new["today"]["joined"] == []
    assert new["trial"]["terms_due"] == 1


def test_a_joined_store_keeps_the_date_it_joined_with_and_a_newer_reading_wins() -> None:
    listed = _listed()
    joined = {
        "id": "came-in",
        "name": "Came In",
        "category": "audio",
        "host": "came-in.example",
        "terms": "no_ban",
        "joined_on": DAY1.isoformat(),
        "terms_checked": (DAY1 - timedelta(days=3)).isoformat(),
    }
    lu = lineup.empty() | {"joined": [joined]}
    runs = [_run(DAY1, [_miss("came-in")]), _run(DAY1 + timedelta(days=1), [_miss("came-in")])]
    day = DAY1 + timedelta(days=2)
    new = lineup.decide(day, listed, lu, runs, [])
    assert new["benched"][0]["terms_checked"] == joined["terms_checked"]
    # Its trial entry from before it joined holds an older date: the newer one is kept.
    state: dict[str, Any] = {
        "stores": [{"id": "came-in", "state": trial.JOINED, "terms_checked": "2026-11-20"}]
    }
    trial.sync(state, set(), new["benched"], day)
    assert state["stores"][0]["terms_checked"] == joined["terms_checked"]
    assert state["stores"][0]["state"] == trial.ON_TRIAL


def test_the_lineup_job_reads_the_terms_record(tmp_path: Path) -> None:
    listed = _listed()
    sid = listed[0]["id"]
    (tmp_path / "config").mkdir()
    (tmp_path / "data").mkdir()
    stores = tmp_path / "config" / "stores.yml"
    stores.write_text(yaml.safe_dump({"stores": listed}), encoding="utf-8")
    runs = [_run(DAY1, [_miss(sid)]), _run(DAY1 + timedelta(days=1), [_miss(sid)])]
    (tmp_path / "data" / "runs.jsonl").write_text(
        "".join(json.dumps(r) + "\n" for r in runs), encoding="utf-8"
    )
    day = DAY1 + timedelta(days=2)
    args = ["--stores", str(stores), "--data", str(tmp_path / "data"), "--on", day.isoformat()]

    # A record that cannot be read never stops the lineup: the store is taken off, undated.
    (tmp_path / "config" / "terms-read.yml").write_text("read_on: [not, a, map]\n", "utf-8")
    assert lineup.main(args) == 0
    lu = json.loads((tmp_path / "data" / lineup.LINEUP_FILE).read_text("utf-8"))
    assert [b["id"] for b in lu["benched"]] == [sid]
    assert "terms_checked" not in lu["benched"][0]

    (tmp_path / "data" / lineup.LINEUP_FILE).unlink()
    (tmp_path / "config" / "terms-read.yml").write_text(
        f"read_on:\n  {sid}: 2026-12-03  # terms-001: no_ban\n", encoding="utf-8"
    )
    assert lineup.main(args) == 0
    lu = json.loads((tmp_path / "data" / lineup.LINEUP_FILE).read_text("utf-8"))
    assert lu["benched"][0]["terms_checked"] == "2026-12-03"


def test_the_weekly_check_says_the_store_list_in_one_line() -> None:
    lu = lineup.empty() | {
        "today": {"on": "2026-12-27", "listed": 158},
        "benched": [{"id": "a"}, {"id": "b"}],
        "trial": {"on_trial": 9, "waiting": 0, "graduates_waiting": 1, "terms_due": 0},
    }
    text = owner.weekly_text([], date(2026, 12, 27), lineup=lu)
    assert text.rstrip().endswith(
        "12. Store list: 158 listed; 2 taken off the list and not back; trial: 9 on trial, "
        "0 waiting for a place, 1 graduates ready."
    )
    assert "12." not in owner.weekly_text([], date(2026, 12, 27))
