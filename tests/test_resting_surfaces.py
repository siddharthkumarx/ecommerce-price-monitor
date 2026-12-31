"""Every public surface shows a resting store honestly (D-056): as "resting", counted
apart, never as ok and never hidden; badges stay green when the system works."""

from __future__ import annotations

import json
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from pricemon.feed import build_feed
from pricemon.outputs import AMBER, TEAL, build_status, write_status
from pricemon.readme import ROOT, context, render
from pricemon.run import RunConfig, process
from pricemon.schedule import active_crons
from pricemon.site import build
from tests.test_outputs import catalog, fetched
from tests.test_resting import limited

DAY0 = datetime(2026, 12, 1, 6, 17, tzinfo=UTC)
NOW = DAY0 + timedelta(days=3, hours=1)


@pytest.fixture
def resting_run(tmp_path: Path) -> tuple[Path, Path, dict[str, Any]]:
    stores = tmp_path / "stores.yml"
    stores.write_text(
        "stores:\n"
        "  - {id: gir, name: GIR, category: home, host: gir.example, terms: no_ban}\n"
        "  - {id: takeya, name: Takeya, category: home, host: takeya.example, terms: no_ban}\n"
    )
    cfg = RunConfig(stores=stores, data=tmp_path / "data")
    rec: dict[str, Any] = {}
    for n in range(4):
        at = DAY0 + timedelta(days=n)
        takeya = fetched("takeya", catalog(5), at) if n == 0 else limited("takeya", at)
        if n == 0:
            takeya.retry_causes = []
            takeya.reason = None
        _, rec = process(cfg, [fetched("gir", catalog(30), at), takeya], at, time.monotonic())
    assert rec["status"] == "ok"
    assert [s["store_id"] for s in rec["stores_resting"]] == ["takeya"]
    return cfg.data, stores, rec


def test_status_and_last_run_badge_say_resting_in_green(
    resting_run: tuple[Path, Path, dict[str, Any]],
) -> None:
    data, _, _ = resting_run
    status = json.loads((data / "status.json").read_text())
    assert status["last_run"]["stores_resting"] == 1
    assert status["last_run"]["resting"] == [
        {
            "store_id": "takeya",
            "until": "2026-12-11T06:17:00Z",
            "last_ok_at": "2026-12-01T06:17:00Z",
        }
    ]
    badge = json.loads((data / "badges" / "last-run.json").read_text())
    assert badge["message"].endswith(" ok · 1 resting")
    assert badge["color"] == TEAL


def test_a_partial_run_with_a_resting_store_stays_amber(tmp_path: Path) -> None:
    run = {
        "run_id": "x",
        "started_at": "2026-12-03T06:17:00Z",
        "status": "partial",
        "rows_observed": 1,
        "stores_resting": [{"store_id": "takeya", "until": "2026-12-10T06:17:00Z"}],
    }
    write_status(tmp_path, build_status([run], NOW))
    badge = json.loads((tmp_path / "badges" / "last-run.json").read_text())
    assert badge["message"] == "2026-12-03 06:17 UTC partial · 1 resting"
    assert badge["color"] == AMBER


@pytest.mark.parametrize("status", ["ok", "partial"])
def test_on_time_counts_runs_that_finished_on_time_with_resting_stores(
    tmp_path: Path, status: str
) -> None:
    runs = [
        {
            "run_id": f"r{d}",
            "started_at": f"2026-11-{d}T06:18:00Z",
            "status": status,
            "trigger": "workflow_dispatch",
            "dispatch": {"slot": f"2026-11-{d}T06:17:00Z", "by": "trigger"},
            "rows_observed": 1,
            "stores_resting": [{"store_id": "takeya", "until": "2026-12-10T06:17:00Z"}],
        }
        for d in (22, 23)
    ]
    write_status(
        tmp_path, build_status(runs, datetime(2026, 11, 23, 9, tzinfo=UTC), active_crons())
    )
    badge = json.loads((tmp_path / "badges" / "on-time-runs.json").read_text())
    assert (badge["message"], badge["color"]) == ("2 of 2", TEAL)


def test_feed_counts_resting_stores_without_naming_them(
    resting_run: tuple[Path, Path, dict[str, Any]],
) -> None:
    data, stores, _ = resting_run
    runs = [json.loads(x) for x in (data / "runs.jsonl").read_text().splitlines()]
    feed = build_feed(runs, build_status(runs, NOW), NOW, stores)
    assert feed is not None
    last = feed["last_run"]
    assert (last["status"], last["stores_ok"], last["stores_total"]) == ("ok", 1, 2)
    assert last["stores_resting"] == 1
    assert last["resting"] == [
        {
            "status": "resting",
            "reason": "rate-limited",
            "category": "Home",
            "category_id": "home",
            "since": "2026-12-04T06:17:00Z",
            "until": "2026-12-11T06:17:00Z",
        }
    ]
    assert "takeya" not in json.dumps(feed).lower()
    on_disk = json.loads((data / "public" / "feed.json").read_text())
    assert on_disk["last_run"]["stores_resting"] == 1


def test_readme_counts_the_resting_store_apart_and_never_names_it(
    resting_run: tuple[Path, Path, dict[str, Any]],
) -> None:
    data, stores, _ = resting_run
    text = render(
        ROOT / "templates" / "README.md.j2", context(data, stores, ROOT / "config" / "public.yml")
    )
    # Each store is due daily; the sentence stays true on a day a store is not read
    # (D-065): the resting store is not counted as updated.
    assert ", each due to be read once a day. The run of 4 December 2026 updated 1 of 2." in text
    assert (
        "Resting after repeated rate limits: 1 store (not read until 11 Dec 2026); "
        "its last good prices stay live." in text
    )
    assert "Takeya" not in text
    assert "Latest run: 1 of 2 stores updated; 1 resting." in text
    assert "all read every day" not in text


def test_dataset_card_says_resting(resting_run: tuple[Path, Path, dict[str, Any]]) -> None:
    data, stores, _ = resting_run
    card = render(
        ROOT / "templates" / "DATASET_CARD.md.j2",
        context(data, stores, ROOT / "config" / "public.yml"),
    )
    assert "1 of 2 stores updated, 1 resting" in card
    assert "`last_run.stores_resting`, `resting`" in card


def test_dashboard_shows_resting(resting_run: tuple[Path, Path, dict[str, Any]]) -> None:
    data, stores, _ = resting_run
    page = build(data, stores, data.parent / "site", now=NOW).read_text()
    # D-084: the status says why in plain words.
    assert "Prices updated 4 Dec 2026, 06:17 UTC: 1 of 2 stores (1 resting)" in page
    assert (
        'class="dot look" aria-hidden="true"></span>resting until 11 Dec · prices of 1 Dec</span>'
        in page
    )
    assert "1 of 2 stores published · 1 resting" in page
    assert ">1/2 + 1 resting<" in page


def test_an_alert_lists_resting_stores_and_resting_alone_raises_none() -> None:
    from pricemon.alert import needs_alert, render

    resting = [{"store_id": "takeya", "until": "2026-12-11T06:17:00Z", "reason": "x"}]
    record = {"status": "ok", "stores_total": 10, "stores_ok": 9, "stores_resting": resting}
    assert not needs_alert(0, record)
    text = render(3, {"run_id": "r", "status": "held", "stores_resting": resting[:1]}, None)
    assert "- resting `takeya` until 2026-12-11T06:17:00Z: x" in text
