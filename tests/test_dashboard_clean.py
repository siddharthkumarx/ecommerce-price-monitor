"""D-084 (Part A3, 12 Dec 2026): the dashboard reads true and clean to a buyer.

The owner: "the live dashboard has many problems". Each item is pinned here: the
latest run's changes with its date and stores; only today's stores in the stores table
and one line for those that left; 7D / 1M / All ranges with 1M shown with no script;
store counts listed as text where they change; every labelled bar said in words; the
last 7 days leading the daily-runs figure; at most 3 recent rows per store; the status
pill saying why in plain words. Every number comes from the data.
"""

from __future__ import annotations

import re
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from pricemon.display import Display
from pricemon.outputs import build_status, read_runs
from pricemon.run import EXIT_HELD, RunConfig, process
from pricemon.site import (
    DEFAULT_RANGE,
    RANGES,
    PageError,
    apart,
    axis_days,
    build,
    chart,
    check_page,
    last_days_complete,
    on_time_line,
    pill_text,
    recent_rows,
    run_headline,
    steps,
)
from pricemon.stores import RetiredStore, Store
from tests.test_outputs import catalog, fetched

ROOT = Path(__file__).resolve().parents[1]
KEYS = ("price_up", "price_down", "discount_start", "discount_end", "back_in_stock", "out_of_stock")

# The 12 Dec 2026 run as recorded (run 20261212T061712Z).
RUN_1212: dict[str, Any] = {
    "run_id": "20261212T061712Z",
    "started_at": "2026-12-12T06:17:12Z",
    "status": "partial",
    "stores_total": 152,
    "stores_ok": 150,
    "stores_published": 150,
    "stores_not_updated": [
        {
            "store_id": "advanced-elements",
            "status": "failed",
            "reason": "retries exhausted: http 429",
            "last_ok_at": "2026-12-11T06:17:17Z",
        },
        {
            "store_id": "saint-frank-coffee",
            "status": "held",
            "reason": "held by a check: saint-frank-coffee: rows rose from 95 to 120",
            "last_ok_at": "2026-12-11T06:17:17Z",
        },
    ],
    "stores_resting": 0,
}


# -- g: the status pill says why --------------------------------------------------------
def test_the_status_says_why_in_plain_words() -> None:
    live = {"advanced-elements", "saint-frank-coffee", "a"}
    said = (
        "Prices updated 12 Dec 2026, 06:17 UTC: 150 of 152 stores (1 asked us to slow down, "
        "1 held by a check)"
    )
    kept = ". The other 2 show their last good prices, each with its date."
    assert pill_text(RUN_1212, RUN_1212, live) == said + kept
    # As status.json holds it: resting stores counted, and listed under "resting".
    rests = {
        **RUN_1212,
        "stores_published": 149,
        "stores_resting": 1,
        "resting": [{"store_id": "a", "last_ok_at": "2026-12-08T06:17:17Z"}],
    }
    assert pill_text(rests, RUN_1212, live).endswith(kept.replace("2", "3"))
    # Said only when it is true: a store never read, one that moved and one that is back
    # on the list have no live row.
    assert pill_text(RUN_1212, RUN_1212, live - {"advanced-elements"}) == (
        said + ". 1 other shows its last good prices, with their date."
    )
    read = {"store_id": "a", "status": "failed", "last_ok_at": "2026-12-11T06:17:17Z"}

    def one(**entry: Any) -> str:
        run = {**RUN_1212, "stores_published": 151, "stores_not_updated": [{**read, **entry}]}
        return pill_text(run, RUN_1212, live).split("152 stores ")[1]

    last = ". The other one shows its last good prices, with their date."
    assert one(reason="/products.json page 1: http 404, not a catalog") == (
        "(1 could not be read)" + last
    )
    assert one(last_ok_at=None, reason="network error: ReadTimeout") == "(1 could not be read)"
    # A store that was read, but whose second source disagreed, was not "not read".
    assert one(status="mismatch", reason="blue-mug: .js mismatch") == "(1 held by a check)" + last
    assert one(reason="unexpected error: TypeError at fetch.py:512") == "(1 not updated)" + last
    complete = {**RUN_1212, "stores_ok": 152, "stores_published": 152, "stores_not_updated": []}
    assert run_headline(complete) == "152 of 152 stores"
    assert pill_text(complete, complete, live).endswith("06:17 UTC: 152 of 152 stores")
    held = {**RUN_1212, "status": "held", "hold_reasons": ["2 stores show non-USD prices"]}
    # A held run says the label of D-087, from the records: the last good data's date
    # and the next run (the next daily slot, for a record without ``next_run``).
    assert pill_text(held, RUN_1212) == (
        "Held for a check · last good data 12 Dec 2026 · next run 13 Dec 2026, 06:17 UTC"
    )
    retried = {**held, "next_run": {"at": "2026-12-12T08:24:00Z", "why": "retry"}}
    assert pill_text(retried, RUN_1212).endswith("next run 12 Dec 2026, 08:24 UTC")
    resting = {
        **RUN_1212,
        "stores_not_updated": [],
        "stores_published": 150,
        "stores_resting": [{"store_id": "x"}, {"store_id": "y"}],
    }
    assert run_headline(resting) == "150 of 152 stores (2 resting)"


# -- a: the latest run's changes, or the latest published one, named ------------------
def _stores_yml(path: Path, ids: list[str]) -> Path:
    path.write_text(
        "stores:\n"
        + "".join(
            f"  - {{id: {i}, name: Store {i.upper()}, category: audio, host: {i}.example, "
            "terms: no_ban}\n"
            for i in ids
        )
    )
    return path


DAY0 = datetime(2026, 12, 1, 6, 17, tzinfo=UTC)


def test_changes_name_the_run_its_date_and_its_stores(tmp_path: Path) -> None:
    ids = ["a", "b", "c"]
    cfg = RunConfig(stores=_stores_yml(tmp_path / "stores.yml", ids), data=tmp_path / "data")
    process(cfg, [fetched(i, catalog(3), DAY0) for i in ids], DAY0, time.monotonic())
    day1 = DAY0 + timedelta(days=1)
    process(cfg, [fetched(i, catalog(3, "45.00"), day1) for i in ids], day1, time.monotonic())
    page = build(cfg.data, cfg.stores, tmp_path / "site", now=day1 + timedelta(hours=1))
    text = page.read_text()
    assert '<h2 id="changes-h">Changes in the latest run</h2>' in text
    assert "2 Dec 2026, 06:17 UTC · 3 of 3 stores" in text
    assert "latest good run" not in text
    # The newest run is held: the newest run that published is shown, named as such.
    day2 = day1 + timedelta(days=1)
    held = [fetched(i, catalog(3, "45.00"), day2, currency="CAD") for i in ids]
    code, _ = process(cfg, held, day2, time.monotonic())
    assert code == EXIT_HELD
    text = build(cfg.data, cfg.stores, tmp_path / "site", now=day2 + timedelta(hours=1)).read_text()
    assert '<h2 id="changes-h">Changes in the latest published run</h2>' in text
    # Every store showed CAD: a proven run-wide fault holds the run, and the page says so
    # with the last good data's date and the next run (D-087).
    assert (
        "2 Dec 2026, 06:17 UTC · 3 of 3 stores. The newest run, 3 Dec 2026, 06:17 UTC, was "
        "held for a check (a: currency proof shows [&#x27;CAD&#x27;]; " in text
    )
    assert (
        "the last good data stays live. Held for a check · last good data 2 Dec 2026 · next "
        "run 4 Dec 2026, 06:17 UTC." in text
    )


# -- b: only today's stores; one line for those that left -----------------------------
def test_stores_that_left_are_counted_never_listed() -> None:
    listed = [Store("a", "A", "audio", "a.example", "no_ban")]
    moved = [Store("m", "Moved Co", "apparel", "m.example", "no_ban")]
    retired = [
        RetiredStore("old", "Oldie", "audio", datetime(2026, 11, 27).date()),
        RetiredStore("store-005", "Store #5", "audio", datetime(2026, 11, 28).date()),
    ]
    assert Display(listed, retired, moved).left_count == 3


def test_the_committed_page_names_no_store_by_number_and_lists_today_only(
    tmp_path: Path,
) -> None:
    text = build(ROOT / "data", ROOT / "config" / "stores.yml", tmp_path / "site").read_text()
    assert "Store #" not in text
    table = text[
        text.index('aria-labelledby="stores-h"') : text.index('aria-labelledby="recent-h"')
    ]
    assert "retired on" not in table
    assert "Advanced Elements" not in table
    assert "Richer Poorer" not in table
    assert re.search(
        r"\d+ stores left the list since 4 Nov 2026; their history stays in the data "
        r'\(<a href="https://github.com/siddharthkumarx/ecommerce-price-monitor/blob/main/'
        r'docs/decisions.md">why each left</a>\)',
        table,
    )


# -- c: ranges, store counts as text ----------------------------------------------------
def _day(date: str, total: int, up: int = 5) -> dict[str, Any]:
    row: dict[str, Any] = dict.fromkeys(KEYS, 1)
    row.update(date=date, price_up=up, stores_published=total, stores_total=total)
    return row


REAL_STEPS = [
    ("2026-11-26", 7),
    ("2026-11-27", 71),
    ("2026-11-28", 117),
    ("2026-12-09", 117),
    ("2026-12-10", 133),
    ("2026-12-11", 154),
    ("2026-12-12", 152),
    ("2026-12-13", 151),
]


def test_store_counts_are_text_where_they_change_with_the_headline_number() -> None:
    rows = [_day(d, n) for d, n in REAL_STEPS]
    marks = steps(axis_days(rows))
    assert [text for _, text in marks] == [
        "27 Nov: 71",
        "28 Nov: 117",
        "10 Dec: 133",
        "11 Dec: 154",
        "12 Dec: 152",
        "13 Dec: 151",
    ]
    # The newest label is the newest run's stores read, the headline's "of" number.
    assert marks[-1][1].endswith(str(rows[-1]["stores_total"]))
    html = chart("c", "Price drops and rises per day", rows, *_series())
    assert "step-label" not in html
    assert "--n:" not in html
    # 7D hides the steps older than 7 days; 1M and All show them all.
    assert '<li class="x7d">27 Nov: 71</li>' in html
    assert "<li>10 Dec: 133</li>" in html


def _series() -> tuple[tuple[str, str, str], tuple[str, str, str]]:
    return ("price_up", "Price rises", "look"), ("price_down", "Price drops", "good")


def test_the_ranges_need_no_script_and_1m_is_the_default(tmp_path: Path) -> None:
    assert [(rid, text) for rid, text, _ in RANGES] == [("7d", "7D"), ("1m", "1M"), ("all", "All")]
    assert DEFAULT_RANGE == "1m"
    text = build(ROOT / "data", ROOT / "config" / "stores.yml", tmp_path / "site").read_text()
    assert '<input class="sr-only" type="radio" name="range" id="r-1m" value="1m" checked>' in text
    assert text.count(" checked>") == 1
    for rid in ("7d", "1m", "all"):
        assert f'<label for="r-{rid}">' in text
        assert f"#r-{rid}:checked~.charts .col{{--h:var(--h{rid})}}" in text
    assert re.findall(r"<script(?![^>]*application/ld\+json)", text) == []


# -- d: every labelled bar said in words --------------------------------------------------
def test_every_labelled_bar_carries_its_day_and_series() -> None:
    rows = [_day("2026-12-01", 117, 100), _day("2026-12-02", 117, 6115), _day("2026-12-03", 117)]
    html = chart("c", "Price drops and rises per day", rows, *_series())
    assert (
        '<span class="sr-only">2 Dec: </span>6,115<span class="sr-only"> price rises</span>' in html
    )
    plain = re.sub(r"<[^>]+>", "", html[html.index('<div class="plot">') : html.index("<details>")])
    assert "↑6,115" not in plain
    assert "2 Dec: 6,115 price rises" in plain
    with pytest.raises(PageError, match="without its words"):
        check_page('<span class="val l1m">6,115</span></span>')
    with pytest.raises(PageError, match="Store #n"):
        check_page("Store #5")


# -- e: the last 7 days lead; the on-time line from the data ----------------------------
def test_the_daily_runs_figure_leads_with_the_last_7_days() -> None:
    now = datetime(2026, 12, 12, 8, 0, tzinfo=UTC)
    runs = [r for r in read_runs(ROOT / "data") if r["started_at"] < "2026-12-12T23"]
    schedule = build_status(runs, now)["schedule"]
    assert on_time_line(schedule, runs, now) == (
        "27 of 27 scheduled runs on time since 22 Nov (4 a day on 26-27 Nov)"
    )
    done, days = last_days_complete(runs, now)
    assert days == 7
    assert 0 <= done <= 7


def test_a_missed_day_counts_against_the_last_7_days() -> None:
    def run(day: int, ok: int) -> dict[str, Any]:
        at = f"2026-12-{day:02d}T06:17:10Z"
        return {
            "run_id": at,
            "started_at": at,
            "status": "partial",
            "stores_total": 100,
            "stores_ok": ok,
        }

    runs = [run(d, 100) for d in range(1, 8)] + [run(8, 50), run(10, 100)]
    done, days = last_days_complete(runs, datetime(2026, 12, 10, 12, tzinfo=UTC))
    # 4 to 10 Dec: 8 Dec in part, 9 Dec missed.
    assert (done, days) == (5, 7)


# -- f: at most 3 rows per store, 60 in all, newest first ---------------------------------
def test_recent_changes_are_capped_per_store_and_in_all() -> None:
    events = [
        {"observed_at": f"2026-12-{d:02d}T06:17:00Z", "store_id": s, "variant_id": str(v)}
        for d in (10, 11, 12)
        for s in [f"s{i}" for i in range(30)] + ["gone"]
        for v in range(5)
    ]
    listed = {f"s{i}" for i in range(30)}
    groups = recent_rows(events, listed)
    assert len(groups) == 60
    per: dict[str, int] = {}
    for g in groups:
        per[g[0]["store_id"]] = per.get(g[0]["store_id"], 0) + 1
    assert max(per.values()) == 3
    assert "gone" not in per  # a store no longer listed
    times = [g[0]["observed_at"] for g in groups]
    assert times == sorted(times, reverse=True)


def test_the_page_links_the_full_change_file(tmp_path: Path) -> None:
    text = build(ROOT / "data", ROOT / "config" / "stores.yml", tmp_path / "site").read_text()
    newest = sorted((ROOT / "data" / "changes").glob("*/*.csv"))[-1]
    assert (
        f'href="https://github.com/siddharthkumarx/ecommerce-price-monitor/blob/main/data/'
        f'changes/{newest.parent.name}/{newest.name}">the full change file (CSV)</a>' in text
    )
    recent = text[text.index('aria-labelledby="recent-h"') : text.index('aria-labelledby="runs-h"')]
    names = re.findall(r"<tr><td>[^<]*</td><td>([^<]*)</td>", recent)
    assert len(names) <= 60
    assert all(names.count(n) <= 3 for n in names)


# -- D-106: what a phone shows of the tables -------------------------------------------------
def _site_of(tmp_path: Path, n: int) -> str:
    """The page of a run over ``n`` stores with four options each."""
    ids = [f"s{i:02d}" for i in range(n)]
    tmp_path.mkdir(exist_ok=True)
    stores = _stores_yml(tmp_path / "stores.yml", ids)
    now = datetime(2026, 12, 31, 6, 17, tzinfo=UTC)
    cfg = RunConfig(stores=stores, data=tmp_path / "data")
    process(cfg, [fetched(i, catalog(4), now) for i in ids], now, time.monotonic())
    return build(cfg.data, stores, tmp_path / "site", now=now).read_text(encoding="utf-8")


def test_a_wide_table_says_what_a_phone_does_with_its_columns(tmp_path: Path) -> None:
    """31 Dec 2026, 390 px: "Recent changes" ended after the store's name. The product, what
    changed and both prices stood outside the screen, and nothing said so."""
    page = _site_of(tmp_path, 3)
    found = re.findall(r'<div class="(scroll[^"]*)" role="region" aria-label="([^"]*)"', page)
    by_label = {label: kind for kind, label in found}
    assert by_label["Stores table"] == by_label["Runs table"] == "scroll wide"
    css = (ROOT / "src/pricemon/site_assets/style.css").read_text(encoding="utf-8")
    assert 'content:"Swipe sideways for more columns"' in css
    assert ".stack tr{display:flex" in css
    with pytest.raises(PageError, match="hides columns on a phone"):
        check_page(page.replace('class="scroll wide"', 'class="scroll"'))


def test_the_phone_card_labels_stand_on_the_right_columns() -> None:
    """The card finds its columns by their place. The two repairs of 31 Dec moved the time to
    the end (D-105) while the card still took the first column for the time (D-106)."""
    source = (ROOT / "src/pricemon/site.py").read_text(encoding="utf-8")
    block = source.split("changed product options, newest first.", 1)[1].split("]", 1)[0]
    heads = re.findall(r'\("([^"]+)", (?:True|False)\)', block)
    css = (ROOT / "src/pricemon/site_assets/style.css").read_text(encoding="utf-8")
    labels = dict(
        re.findall(r'\.stack td:nth-child\((\d)\)::(?:before|after)\{content:"([^"]+)"', css)
    )
    assert {heads[int(n) - 1]: word.strip() for n, word in labels.items()} == {
        "Before": "Before",
        "Now": "Now",
        "UTC": "UTC",
    }


def test_a_long_table_shows_its_first_rows_and_a_button_for_all(tmp_path: Path) -> None:
    page = _site_of(tmp_path, 25)
    table = page.split('aria-label="Stores table"', 1)[1].split("</table>", 1)[0]
    assert table.count("<tr>") == 1 + 20  # the head and the first 20
    assert table.count('<tr class="more">') == 5  # in the text, for search and "Show all"
    assert '<label class="show-all" for="all-stores">' in page
    assert "Show all 25 stores" in page
    assert re.search(r'<input class="sr-only" type="checkbox" id="all-stores">', page)
    # A short list has no button.
    assert "all-stores" not in _site_of(tmp_path / "short", 3)


def test_show_all_does_not_throw_the_reader_back_to_the_top() -> None:
    """The checkbox stood above the table: a click on its label scrolled 900 px up."""
    css = (ROOT / "src/pricemon/site_assets/style.css").read_text(encoding="utf-8")
    assert ".fold{position:relative}.fold>input{bottom:" in css
    assert ".fold>input:checked~.show-all{overflow-anchor:none}" in css


def test_the_count_beside_the_chart_is_the_list_not_the_stores_read() -> None:
    """31 Dec 2026: "Stores read: 31 Dec: 158" stood under "updated 15 of 158 stores"."""
    day = dict.fromkeys(KEYS, 0)
    rows = [
        {**day, "date": "2026-12-30", "stores_published": 144, "stores_total": 154},
        {**day, "date": "2026-12-31", "stores_published": 15, "stores_total": 158},
    ]
    html = chart("c", "T", rows, ("price_up", "Up", "look"), ("price_down", "Down", "good"))
    assert "<b>Stores on the list:</b>" in html
    assert "31 Dec: 158" in html
    assert "Stores read" not in html


def test_words_and_numbers_stand_apart_without_the_layout(tmp_path: Path) -> None:
    """31 Dec 2026: the live page read "Prices live106,19699,160 read 31 Dec" without it."""
    page = _site_of(tmp_path, 3)
    body = re.sub(r"<(script|style|svg)\b.*?</\1>", "", page[page.index("<main") :], flags=re.S)
    block = r"</?(?:li|p|ul|h\d|div|section|figure|figcaption|table|t[rdh]|details|summary)\b[^>]*>"
    text = re.sub(r"<[^>]+>", "", re.sub(block, "\n", body))
    assert re.findall(r"[a-z]{3}\d[\d,.]+|\d[A-Z][a-z]+|\d,\d{4,}", text) == []
    assert "Prices live 12 product options" in " ".join(text.split())
    assert apart("<b>10</b>% of <a>it</a>.") == "<b>10</b>% of <a>it</a>."
