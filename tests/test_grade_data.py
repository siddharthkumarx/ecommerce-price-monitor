"""Grade review of 9 Dec 2026 (docs/reviews/2026-12-09-grade.md), data truth.

G-03: the dashboard states the method the runs follow, with the latest run's numbers.
G-04: a store is "added" when no earlier run published it, not when it has no row.
G-05: a day's stores_total is the number of different stores its runs covered.
"""

from __future__ import annotations

import html as html_lib
import re
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from pricemon.feed import build_feed, daily
from pricemon.outputs import build_status, read_runs, store_summary
from pricemon.run import RunConfig, process
from pricemon.site import build
from tests.test_outputs import catalog, fetched

ROOT = Path(__file__).resolve().parents[1]
D0 = datetime(2026, 12, 1, 6, 17, tzinfo=UTC)


def _stores_yml(path: Path, ids: list[str]) -> Path:
    path.write_text(
        "stores:\n"
        + "".join(
            f"  - {{id: {i}, name: Store {i}, category: home, host: {i}.example, terms: no_ban}}\n"
            for i in ids
        )
    )
    return path


def _text(page: Path) -> str:
    """The page as a reader sees it: tags dropped, entities resolved, one line."""
    return " ".join(html_lib.unescape(re.sub(r"<[^>]+>", " ", page.read_text())).split())


# --- G-03 ---------------------------------------------------------------------------

FALSE_CLAIMS = (
    "re-read from two more sources",
    "every run proves",
    "Each run reads every store",
)


def test_the_dashboard_states_the_method_the_run_followed(tmp_path: Path) -> None:
    ids = ["a", "b", "c", "d"]
    cfg = RunConfig(stores=_stores_yml(tmp_path / "stores.yml", ids), data=tmp_path / "data")
    process(cfg, [fetched(i, catalog(3), D0) for i in ids], D0, time.monotonic())
    day1 = D0 + timedelta(days=1)
    fetches = [fetched(i, catalog(3, "45.00"), day1) for i in ids]
    # As since D-060: one store's page was read today, the others publish on their
    # proof of the day before; every store's product .js was compared.
    for f in fetches[1:]:
        f.witnesses[0].currencies = []
        f.witnesses[0].jsonld = "missing"
        f.currency_check = "proven 2026-12-01"
    process(cfg, fetches, day1, time.monotonic())
    text = _text(build(cfg.data, cfg.stores, tmp_path / "site", now=day1 + timedelta(hours=1)))
    for claim in FALSE_CLAIMS:
        assert claim not in text, claim
    assert "is due to read every store" in text
    assert "at least once a week" in text
    assert "its exact match of the last 7 days stands in" in text
    assert (
        "Latest published run: 4 of 4 checked products matched; 1 store showed US dollars on "
        "a product page, 3 more used a proof from the last 7 days." in text
    )


def test_the_dashboard_method_numbers_are_those_of_the_committed_run_log(tmp_path: Path) -> None:
    runs = read_runs(ROOT / "data")
    last = next(r for r in reversed(runs) if r["status"] in ("ok", "partial"))
    s = store_summary(last)
    now = datetime.fromisoformat(last["finished_at"].replace("Z", "+00:00"))
    text = _text(build(ROOT / "data", ROOT / "config" / "stores.yml", tmp_path / "site", now=now))
    for claim in FALSE_CLAIMS:
        assert claim not in text, claim
    assert f"{s['js_match']} of {s['js_checked']} checked products matched" in text
    assert f"{s['usd_stores']} stores showed US dollars on a product page" in text
    assert f"{s['usd_reused']} more used a proof from the last 7 days" in text


# --- G-04 ---------------------------------------------------------------------------


def test_a_store_with_no_priced_row_is_added_once(tmp_path: Path) -> None:
    """jones-natural-chews: read ok every day, every variant $0, so no live row. It was
    "added" again by every run, and the feed said one store was added every day."""
    ids = ["a", "free"]
    cfg = RunConfig(stores=_stores_yml(tmp_path / "stores.yml", ids), data=tmp_path / "data")
    added = []
    for d in range(3):
        at = D0 + timedelta(days=d)
        fetches = [fetched("a", catalog(3, "40.00"), at), fetched("free", catalog(3, "0.00"), at)]
        _, rec = process(cfg, fetches, at, time.monotonic())
        assert rec["published"] == ["a", "free"]
        added.append(rec["stores_added"])
    assert added == [["a", "free"], [], []]
    runs = read_runs(cfg.data)
    now = D0 + timedelta(days=2, hours=1)
    feed = build_feed(runs, build_status(runs, now), now, cfg.stores)
    assert feed is not None
    assert feed["last_run"]["stores_added"] == 0


def test_a_new_store_is_added_on_the_day_it_is_first_published(tmp_path: Path) -> None:
    cfg = RunConfig(stores=_stores_yml(tmp_path / "stores.yml", ["a"]), data=tmp_path / "data")
    process(cfg, [fetched("a", catalog(3), D0)], D0, time.monotonic())
    _stores_yml(tmp_path / "stores.yml", ["a", "b", "c"])
    day1, day2 = D0 + timedelta(days=1), D0 + timedelta(days=2)
    # b is published on its first day; c fails first and is published a day later.
    fetches = [
        fetched("a", catalog(3), day1),
        fetched("b", catalog(4), day1),
        fetched("c", [], day1, status="failed"),
    ]
    _, rec = process(cfg, fetches, day1, time.monotonic())
    assert (rec["stores_added"], rec["baseline_rows"]) == (["b"], 4)
    fetches = [fetched("a", catalog(3), day2), fetched("b", catalog(4), day2)]
    _, rec = process(cfg, [*fetches, fetched("c", catalog(5), day2)], day2, time.monotonic())
    assert (rec["stores_added"], rec["baseline_rows"]) == (["c"], 5)


# --- G-05 ---------------------------------------------------------------------------


def _run(at: datetime, published: list[str], missing: list[str]) -> dict[str, Any]:
    return {
        "run_id": at.strftime("%Y%m%dT%H%M%SZ"),
        "started_at": at.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "status": "partial" if missing else "ok",
        "stores_total": len(published) + len(missing),
        "stores_ok": len(published),
        "published": published,
        "stores_not_updated": [{"store_id": s} for s in missing],
        "stores_resting": [],
        "rows_live": 10,
        "events": {},
    }


def test_a_day_never_publishes_more_stores_than_it_covered() -> None:
    """27 Nov 2026: a 7-store run, then 71-store runs with another list: the feed said
    72 of 71."""
    first = _run(D0, ["x"], [])
    old = [f"old{i}" for i in range(7)]
    new = [f"new{i}" for i in range(70)]
    day = D0 + timedelta(days=1)
    runs = [
        first,
        _run(day, old, []),
        _run(day + timedelta(hours=6), [*new, "old0"], []),
        _run(day + timedelta(hours=12), new, ["old0"]),
    ]
    (row,) = daily(runs)
    assert row["stores_published"] == 77
    assert row["stores_total"] == 77


def test_no_day_of_the_committed_run_log_publishes_more_than_it_covered() -> None:
    rows = daily(read_runs(ROOT / "data"))
    over = [r["date"] for r in rows if r["stores_published"] > r["stores_total"]]
    assert over == []
