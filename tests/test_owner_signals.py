"""D-074 (review R-09, R-10, S-8) and D-075 (R-08, S-7): owner signals and Terms upkeep.
The trigger missing 2 slots in a row alerts; the token warns 14 days before it
expires; a weekly check sums the week; a mirror file missing after 3 days alerts;
Terms readings are dated, re-read after 30 days, and a changed reading is named."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

from pricemon.alert import needs_alert, render
from pricemon.owner import token_due, token_expires, token_text, trigger_missed, weekly_text
from pricemon.releases import missing
from pricemon.stores import load_stores
from pricemon.termsread import (
    READ_FILE,
    changes,
    due,
    load_read_on,
    read_on_all,
    readings,
    render_read_on,
    request_for,
)

ROOT = Path(__file__).resolve().parents[1]


def slot(day: int, by: str | None, **kw: Any) -> dict[str, Any]:
    r: dict[str, Any] = {
        "run_id": f"r{day}",
        "started_at": f"2026-12-{day:02d}T06:17:00Z",
        "status": "ok",
        "stores_ok": 10,
        "stores_total": 10,
        "trigger": "workflow_dispatch" if by else "schedule",
        **kw,
    }
    if by:
        r["dispatch"] = {"slot": r["started_at"], "by": by}
    return r


# -- the on-time trigger and its token ----------------------------------------------
def test_two_slots_in_a_row_not_from_the_trigger_alert() -> None:
    assert not trigger_missed([slot(1, None), slot(2, None)])  # the trigger never ran yet
    ok = [slot(1, "trigger"), slot(2, "trigger")]
    assert not trigger_missed(ok)
    assert not trigger_missed([*ok, slot(3, None)])  # one miss
    manual = {"run_id": "m", "started_at": "2026-12-03T09:00:00Z", "status": "ok",
              "trigger": "workflow_dispatch"}  # fmt: skip
    assert not trigger_missed([*ok, slot(3, None), manual])  # a manual run is no slot
    late = [*ok, slot(3, None), slot(4, "watchdog")]
    assert trigger_missed(late)
    assert needs_alert(0, late[-1], late)
    assert "the on-time trigger did not start the last 2 slots" in render(0, late[-1], None, late)
    assert not needs_alert(0, ok[-1], ok)


def test_the_token_warns_from_14_days_before(tmp_path: Path) -> None:
    assert token_expires(tmp_path) is None
    (tmp_path / "trigger.yml").write_text("token_expires: 2027-02-20\n")
    expires = token_expires(tmp_path)
    assert expires == date(2027, 2, 20)
    assert not token_due(expires, date(2027, 2, 5))
    assert token_due(expires, date(2027, 2, 6))
    assert token_due(expires, date(2027, 3, 1))
    assert "expires in 14 days, on 2027-02-20" in token_text(date(2027, 2, 20), date(2027, 2, 6))
    assert token_expires(ROOT / "config") == date(2027, 2, 20)


def test_the_weekly_check_names_stale_stores_and_counts_half_runs() -> None:
    runs = [
        slot(1, "trigger"),
        slot(2, "trigger", status="partial", stores_ok=5),
        slot(3, "trigger", status="partial", stores_ok=6),
        slot(4, "trigger", status="held"),
        slot(
            5,
            "trigger",
            stores_resting=[{"store_id": "r", "until": "2026-12-12"}],
            health={"stale": [{"store_id": "darc-sport", "days_unpublished": 6}],
                    "quarantined": []},
            shards=[{"shard": [1, 2], "runner_refused": True}],
            run_log={"bytes": 120_000},
        ),
    ]  # fmt: skip
    text = weekly_text(runs, date(2026, 12, 6), {}, date(2027, 2, 20), 3)
    assert "1. Runs: 5 (2 complete at 90 % or more, 2 partial, 1 held)" in text
    assert "stale `darc-sport`: 6 days" in text
    assert "resting `r` until 2026-12-12" in text
    assert "3. Shards refused by their runner this week: 1." in text
    assert "in 76 days" in text
    assert "8. Terms re-reads due: 3 stores." in text


# -- the history mirror -----------------------------------------------------------------
def test_mirror_files_missing_after_three_days(tmp_path: Path) -> None:
    for day in ("2026-11-29", "2026-11-30", "2026-12-04", "2026-12-05"):
        path = tmp_path / "changes" / "2026" / f"{day}.csv"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x\n")
    assets = {"history-2026-11": {"events-2026-11-29.parquet"}}
    today = date(2026, 12, 6)
    assert missing(tmp_path, assets, today) == [
        "history-2026-11/events-2026-11-30.parquet",
        "history-2026-11/snapshot-2026-11.parquet",
    ]
    # Day 3 of the month: the snapshot may still come; the recent days may still come.
    assert missing(tmp_path, assets, date(2026, 12, 3)) == [
        "history-2026-11/events-2026-11-30.parquet"
    ]
    assets["history-2026-11"] |= {"events-2026-11-30.parquet", "snapshot-2026-11.parquet"}
    assert missing(tmp_path, assets, today) == []


# -- Terms upkeep ---------------------------------------------------------------------
def test_every_listed_store_has_a_terms_reading_date() -> None:
    listed = [s.id for s in load_stores(ROOT / "config" / "stores.yml", date.max)]
    # The stores that joined through data/lineup.json carry the date of the Terms
    # reading they joined with (D-086).
    read_on = read_on_all(ROOT / "config" / READ_FILE, ROOT / "config" / "stores.yml")
    assert set(listed) <= set(read_on), sorted(set(listed) - set(read_on))
    # A store that the daily run took off the list by itself (data/lineup.json) keeps its line:
    # it can come back, and the file is written only after a Terms check.
    lineup = json.loads((ROOT / "data" / "lineup.json").read_text(encoding="utf-8"))
    benched = {store["id"] for store in lineup["benched"]}
    left = set(load_read_on(ROOT / "config" / READ_FILE)) - set(listed)
    assert left <= benched, sorted(left - benched)
    assert (
        render_read_on(readings(ROOT / "checks" / "results"), [*listed, *left])
        == (ROOT / "config" / READ_FILE).read_text()
    )


def test_due_after_30_days_oldest_first() -> None:
    read_on = {"a": date(2026, 9, 1), "b": date(2026, 11, 6), "c": date(2026, 11, 28)}
    assert due(read_on, ["a", "b", "c", "d"], date(2026, 12, 6)) == ["d", "a", "b"]
    assert due(read_on, ["c"], date(2026, 12, 28)) == ["c"]
    assert due(read_on, ["c"], date(2026, 12, 27)) == []


def test_the_request_and_a_changed_reading(tmp_path: Path) -> None:
    stores = tmp_path / "stores.yml"
    stores.write_text(
        "stores:\n"
        "  - {id: a-shop, name: A Shop, category: audio, host: a.example, terms: no_ban}\n"
        "  - {id: b-shop, name: B Shop, category: audio, host: b.example, terms: none_found}\n"
    )
    text = request_for(stores, ["b-shop"], date(2026, 12, 6))
    assert "id: terms-20261206" in text
    assert "check: terms" in text
    assert '- "B Shop"' in text
    results = tmp_path / "terms-009"
    results.mkdir()
    (results / "terms.json").write_text(
        json.dumps(
            {
                "meta": {"id": "terms-009", "started_utc": "2026-12-06T10:00:00+00:00"},
                "results": [
                    {"store": "A Shop", "terms": "no_ban"},
                    {"store": "B Shop", "terms": "ban", "terms_sentence": "No robots."},
                ],
            }
        )
    )
    assert changes(results, stores) == ["- `b-shop`: none_found -> **ban** (No robots.)"]
    assert readings(tmp_path)["b-shop"] == (date(2026, 12, 6), "ban", "terms-009")
