"""D-065, review R-02 and R-04 (5 Dec 2026): honest public numbers on a partial day,
and a public feed that never stops silently.

On 5 Dec one run updated 64 of 117 stores and read 31,862 rows, yet the hero said "the
latest run recorded 63,613 prices" (the whole live table), the README sample showed
rows of stores that run never read, and the slot counted as delivered like a full day.
"""

from __future__ import annotations

import json
import time
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from pricemon import run as run_mod
from pricemon.alert import needs_alert, render
from pricemon.feed import (
    DAILY_MIN,
    MAX_BYTES,
    RETIRED_SHOWN,
    FeedTooLarge,
    build_feed,
    dumps,
    fit,
)
from pricemon.outputs import build_status, read_runs, rows_split
from pricemon.readme import ROOT, context
from pricemon.readme import render as render_md
from pricemon.report import collect
from pricemon.run import EXIT_HELD, RunConfig, process
from pricemon.schedule import active_crons
from pricemon.site import build
from pricemon.visuals import hero, hero_square, maintenance
from tests.test_feed import CONTRACT, conforms
from tests.test_outputs import catalog, fetched

DAY0 = datetime(2026, 12, 1, 6, 17, tzinfo=UTC)
DAY2 = DAY0 + timedelta(days=2)
NOW = DAY2 + timedelta(hours=1)
IDS = [f"s{i}" for i in range(10)]
UPDATED = IDS[:4]


def _stores_yml(path: Path, retired: int = 0) -> Path:
    lines = ["stores:"] + [
        f"  - {{id: {i}, name: Store {i.upper()}, category: home, host: {i}.example, "
        "terms: no_ban}"
        for i in IDS
    ]
    if retired:
        lines.append("retired:")
        for n in range(retired):
            day = date(2026, 1, 1) + timedelta(days=n)
            lines += [
                f"  - id: old-{n:03d}",
                f'    name: "Old store {n:03d}"',
                "    category: home",
                f"    retired_on: {day.isoformat()}",
            ]
    path.write_text("\n".join(lines) + "\n")
    return path


def _partial_day(tmp_path: Path) -> tuple[RunConfig, dict[str, Any]]:
    """Day 0: all 10 stores read, every row on sale. Day 2: 4 stores updated (no sale
    any more), 6 not updated: their on-sale rows stay live from day 0."""
    cfg = RunConfig(stores=_stores_yml(tmp_path / "stores.yml"), data=tmp_path / "data")
    process(
        cfg, [fetched(i, catalog(3, "40.00", "50.00"), DAY0) for i in IDS], DAY0, time.monotonic()
    )
    fetches = [fetched(i, catalog(3, "50.00"), DAY2) for i in UPDATED] + [
        fetched(i, [], DAY2, status="failed") for i in IDS[4:]
    ]
    _, rec = process(cfg, fetches, DAY2, time.monotonic())
    assert (rec["status"], rec["stores_ok"], rec["stores_total"]) == ("partial", 4, 10)
    return cfg, rec


def test_the_run_record_splits_read_and_carried_rows(tmp_path: Path) -> None:
    _, rec = _partial_day(tmp_path)
    assert rec["rows_live"] == 30
    assert (rec["rows_published"], rec["rows_carried"]) == (12, 18)
    assert rec["published"] == UPDATED
    assert rec["feed_written"] is True
    assert rec["feed"]["written"] is True


def test_no_public_text_says_the_run_recorded_the_whole_live_table(tmp_path: Path) -> None:
    cfg, _ = _partial_day(tmp_path)
    ctx = context(cfg.data, cfg.stores, ROOT / "config" / "public.yml", NOW)
    readme = render_md(ROOT / "templates" / "README.md.j2", ctx)
    card = render_md(ROOT / "templates" / "DATASET_CARD.md.j2", ctx)
    f = collect(cfg.data, cfg.stores, NOW)
    descs = [v.desc for v in (hero(f), hero_square(f), maintenance(f))]
    for text in (readme, card, *descs):
        assert "recorded 30 prices" not in text
        assert "30 prices in the latest run" not in text
        assert "read every day" not in text
    live = (
        "30 prices live; 12 of them read by the run of 3 December 2026 from 4 of 10 stores, "
        "18 kept from earlier runs"
    )
    assert f.live_text == live
    assert f"record every price. {live}." in readme
    assert descs[0].endswith(f"online stores. {live}.")
    assert "each due to be read once a day. The run of 3 December 2026 updated 4 of 10; " in readme
    assert "The full table has 30 rows (12 read by the run of 3 December 2026, 18 kept" in readme
    assert "30 product options: 12 read by the run of 3 December 2026 from 4 of 10 stores" in card
    hero_body = hero(f).body
    assert "live; 12 read on 3 Dec from 4 of 10 stores" in hero_body
    assert "checked every day" not in hero_body


def test_the_sample_shows_only_stores_the_run_updated(tmp_path: Path) -> None:
    cfg, _ = _partial_day(tmp_path)
    f = collect(cfg.data, cfg.stores, NOW)
    # The 6 stores not updated still have on-sale rows live, which the sample would pick
    # first; it shows rows "from the run of 3 December" only from the 4 it updated.
    assert f.sample
    assert {s.store for s in f.sample} <= {f"Store {i.upper()}" for i in UPDATED}
    assert not any(s.discount_pct for s in f.sample)


def test_the_feed_and_status_show_the_partial_day(tmp_path: Path) -> None:
    cfg, _ = _partial_day(tmp_path)
    runs = read_runs(cfg.data)
    status = build_status(runs, NOW, active_crons())
    feed = build_feed(runs, status, NOW, cfg.stores)
    assert feed is not None
    day = feed["daily"][-1]
    assert (day["date"], day["stores_published"], day["stores_total"]) == ("2026-12-03", 4, 10)
    last = feed["last_run"]
    assert (last["rows_observed"], last["rows_published"], last["rows_carried"]) == (12, 12, 18)
    assert last["oldest_live_price_days"] == 2
    sched = feed["schedule"]
    # 1 Dec complete, 2 Dec missed, 3 Dec delivered only in part (4 of 10 < 90 %).
    assert (sched["delivered"], sched["delivered_complete"], sched["partial"]) == (2, 1, 1)
    assert status["schedule"]["partial_slots"] == ["2026-12-03T06:17:00Z"]
    assert status["rows_today"] == 12
    assert (status["last_run"]["rows_published"], status["last_run"]["rows_carried"]) == (12, 18)


def test_the_dashboard_says_complete_and_partial_apart(tmp_path: Path) -> None:
    cfg, _ = _partial_day(tmp_path)
    page = build(cfg.data, cfg.stores, tmp_path / "site", now=NOW).read_text()
    # D-084: the last 7 days lead, the count since the first run under it.
    assert 'Daily runs complete</span> <span class="value small">Last 7 days: 1 of 3' in page
    assert "All time: 1 of 3 updated 90 % of the stores or more" in page
    assert "1 more in part" in page
    assert "12 read 3 Dec · 18 kept from earlier runs" in page
    assert "partial · 4 of 10 stores published" in page
    assert "The last run of 3 Dec updated 4 of 10 stores." in page
    assert ">4/10<" in page
    assert "Daily runs delivered" not in page


def test_a_held_run_shows_no_store_published_anywhere(tmp_path: Path) -> None:
    cfg, _ = _partial_day(tmp_path)
    feed_file = cfg.data / "public" / "feed.json"
    before = feed_file.read_bytes()
    day3 = DAY2 + timedelta(days=1)
    # Two stores showing CAD: a run-wide hold (D-006, D-062), every store "read".
    held = [fetched(i, catalog(3, "45.00"), day3, currency="CAD") for i in IDS[:2]] + [
        fetched(i, catalog(3, "50.00"), day3) for i in IDS[2:]
    ]
    code, rec = process(cfg, held, day3, time.monotonic())
    assert code == EXIT_HELD
    assert rec["published"] == []
    # The feed is written on a held run too, with the last good data labelled (D-087).
    assert rec["feed_written"] is True
    feed = json.loads(feed_file.read_text())
    assert feed_file.read_bytes() != before
    assert feed["held_run"]["label"].startswith("Held for a check · last good data 3 Dec 2026")
    assert feed["daily"][-1]["held"] is True
    status = build_status(read_runs(cfg.data), day3 + timedelta(hours=1))
    last = status["last_run"]
    assert (last["status"], last["stores_published"], last["rows_published"]) == ("held", 0, 0)
    assert last["rows_carried"] == last["rows_live"]
    page = build(cfg.data, cfg.stores, tmp_path / "site", now=day3 + timedelta(hours=1))
    text = page.read_text()
    assert "held · 0 of 10 stores published" in text
    assert ">0/10<" in text
    assert "(the latest run, held, published no store)." in text
    assert rows_split(rec) == {"rows_published": 0, "rows_carried": rec["rows_live"]}


def test_a_feed_that_cannot_be_built_says_so_and_alerts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = RunConfig(stores=_stores_yml(tmp_path / "stores.yml"), data=tmp_path / "data")

    def broken(*_: Any, **__: Any) -> dict[str, Any]:
        raise KeyError("stores_total")

    monkeypatch.setattr(run_mod, "build_feed", broken)
    _, rec = process(cfg, [fetched(i, catalog(3), DAY0) for i in IDS], DAY0, time.monotonic())
    assert rec["status"] == "ok"
    assert rec["feed_written"] is False
    assert rec["feed"]["error"] == "KeyError: 'stores_total'"
    assert read_runs(cfg.data)[-1]["feed_written"] is False
    assert needs_alert(0, rec)
    assert "- public feed not written: `KeyError: 'stores_total'`" in render(0, rec, None)
    assert not (cfg.data / "public" / "feed.json").exists()


def test_a_feed_that_cannot_be_written_amends_the_record_and_alerts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = RunConfig(stores=_stores_yml(tmp_path / "stores.yml"), data=tmp_path / "data")

    def full_disk(*_: Any, **__: Any) -> Path:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(run_mod, "write_feed_text", full_disk)
    _, rec = process(cfg, [fetched(i, catalog(3), DAY0) for i in IDS], DAY0, time.monotonic())
    on_disk = read_runs(cfg.data)[-1]
    assert on_disk["run_id"] == rec["run_id"]
    assert on_disk["feed_written"] is False
    assert on_disk["feed"]["error"].startswith("OSError: [Errno 28] No space left on device")
    assert needs_alert(0, on_disk)


def test_a_complete_run_raises_no_feed_alert(tmp_path: Path) -> None:
    cfg = RunConfig(stores=_stores_yml(tmp_path / "stores.yml"), data=tmp_path / "data")
    _, rec = process(cfg, [fetched(i, catalog(3), DAY0) for i in IDS], DAY0, time.monotonic())
    assert rec["feed_written"] is True
    assert not needs_alert(0, rec)


def test_200_retired_stores_keep_the_feed_under_its_limit(tmp_path: Path) -> None:
    cfg, _ = _partial_day(tmp_path)
    stores = _stores_yml(tmp_path / "stores-200.yml", retired=200)
    runs = read_runs(cfg.data)
    feed = build_feed(runs, build_status(runs, NOW), NOW, stores)
    assert feed is not None
    retired = feed["monitor"]["stores_retired"]
    assert len(retired) == RETIRED_SHOWN
    assert feed["monitor"]["stores_retired_total"] == 200
    # Newest first: the last retired (day 199 of 2026) leads.
    assert retired[0]["name"] == "Old store 199"
    text, dropped = fit(feed)
    assert len(text.encode("utf-8")) < MAX_BYTES
    assert dropped == 0


def test_fit_drops_the_oldest_daily_rows_only_when_needed() -> None:
    feed: dict[str, Any] = {
        "schema": "steadydata.feed/v1",
        "daily": [{"date": f"2026-10-{d:02d}", "pad": "x" * 1200} for d in range(1, 31)],
        "daily_rows_dropped": 0,
    }
    text, dropped = fit(feed)
    assert dropped > 0
    out = json.loads(text)
    assert out["daily_rows_dropped"] == dropped
    assert len(out["daily"]) == 30 - dropped >= DAILY_MIN
    assert out["daily"][-1]["date"] == "2026-10-30"  # the newest days stay
    assert len(text.encode("utf-8")) <= MAX_BYTES
    small = {**feed, "daily": feed["daily"][:3]}
    assert fit(small) == (dumps(small), 0)
    with pytest.raises(FeedTooLarge):
        fit({**feed, "pad": "y" * MAX_BYTES})


def test_the_feed_contract_keeps_every_old_field(tmp_path: Path) -> None:
    """Additive only: every field of the committed feed (written before or after D-065)
    is in a feed built now, and the new fields are there with their types."""
    cfg, _ = _partial_day(tmp_path)
    runs = read_runs(cfg.data)
    feed = build_feed(runs, build_status(runs, NOW), NOW, cfg.stores)
    assert feed is not None
    conforms(feed, CONTRACT)
    new = {
        "monitor": {"stores_retired": list, "stores_retired_total": int},
        "last_run": {
            "rows_observed": int,
            "rows_published": int,
            "rows_carried": int,
            "oldest_live_price_days": int,
        },
        "schedule": {"delivered_complete": int, "partial": int, "complete_share": float},
        "daily_rows_dropped": int,
    }
    conforms(feed, new)
    for row in feed["daily"]:
        conforms(row, {"stores_published": int, "stores_total": int})

    def paths(value: Any, prefix: str = "") -> set[str]:
        out: set[str] = set()
        if isinstance(value, dict):
            for k, v in value.items():
                out |= {f"{prefix}{k}"} | paths(v, f"{prefix}{k}.")
        elif isinstance(value, list) and value and isinstance(value[0], dict):
            out |= paths(value[0], f"{prefix}[].")
        return out

    committed = json.loads((ROOT / "data" / "public" / "feed.json").read_text())
    real = build_feed(
        read_runs(ROOT / "data"),
        build_status(read_runs(ROOT / "data"), NOW),
        NOW,
        ROOT / "config" / "stores.yml",
    )
    assert real is not None
    # Lists that can be empty on a given day (resting stores) are compared when both
    # sides have an element.
    assert paths(committed) - paths(real) <= {
        p for p in paths(committed) if ".resting[]." in p or "stores_retired[]." in p
    }


def test_a_held_day_stays_on_the_dashboard_charts(tmp_path: Path) -> None:
    cfg, _ = _partial_day(tmp_path)
    day3 = DAY2 + timedelta(days=1)
    held = [fetched(i, catalog(3, "45.00"), day3, currency="CAD") for i in IDS[:2]] + [
        fetched(i, catalog(3, "50.00"), day3) for i in IDS[2:]
    ]
    code, _ = process(cfg, held, day3, time.monotonic())
    assert code == EXIT_HELD
    page = build(cfg.data, cfg.stores, tmp_path / "site", now=day3 + timedelta(hours=1))
    text = page.read_text()
    # Three charts, two halves each: 4 Dec is a hatched held column, never an empty
    # slot, titled with the last good data's date and the next run (D-087).
    label = "Held for a check · last good data 3 Dec 2026 · next run 5 Dec 2026, 06:17 UTC"
    assert text.count('class="col held') == 6
    assert text.count(f'title="4 Dec: {label}"') == 6
    assert text.count(label) >= 8  # the columns, the status line and the changes
    # The axis ends on the held day, in each of the 3 ranges of the 3 charts (D-084).
    assert text.count("<span>4 Dec</span>") == 9
    # Only the price chart has the rule line, and only when the rule holds.
    assert text.count('<p class="rule rn') <= 1
