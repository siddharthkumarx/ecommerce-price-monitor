"""Grade review of 9 Dec 2026 (docs/reviews/2026-12-09-grade.md), data truth.

G-03: the dashboard states the method the runs follow, with the latest run's numbers.
G-04: a store is "added" when no earlier run published it, not when it has no row.
G-05: a day's stores_total is the number of different stores its runs covered.
G-06: the weekly owner check names a store published with no priced row.
G-08: the product .js check also compares the "was" price, recorded, not blocking.
G-31: the feed counts held slots; a tiny price move is 0.0 percent, not -0.0.
"""

from __future__ import annotations

import asyncio
import html as html_lib
import json
import re
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from pricemon import outputs
from pricemon.changes import Ident, State, diff
from pricemon.feed import build_feed, daily
from pricemon.fetch import StoreFetch, fetch_store
from pricemon.normalize import normalize_products
from pricemon.outputs import (
    build_status,
    covered_ids,
    published_since_listed,
    read_runs,
    store_summary,
)
from pricemon.owner import stores_without_rows, weekly_text
from pricemon.polite import PoliteConfig
from pricemon.run import RunConfig, process
from pricemon.site import build
from pricemon.witness import price_to_cents
from tests.fakes import session_for
from tests.test_fetch import DAY, STORE, shop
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
    shown = f"{s['usd_stores']} {'store' if s['usd_stores'] == 1 else 'stores'} showed US dollars"
    assert f"{shown} on a product page" in text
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


# --- G-08 ---------------------------------------------------------------------------


def _was_price_in_js(value: int | None) -> Any:
    def mutate(path: str, body: str) -> str:
        if not path.endswith(".js"):
            return body
        data = json.loads(body)
        for v in data["variants"]:
            v["compare_at_price"] = value
        return json.dumps(data)

    return mutate


def _fetch(mutate: Any = None) -> StoreFetch:
    session, _, _ = session_for(
        shop(mutate), base_url=STORE.base_url, config=PoliteConfig(delay_s=1, jitter_s=0)
    )
    return asyncio.run(fetch_store(session, STORE, DAY))


def test_the_js_check_compares_the_was_price_and_a_difference_is_a_mismatch() -> None:
    clean = _fetch()
    assert clean.status == "ok"
    assert [(w.js, w.js_compare_at_diffs) for w in clean.witnesses] == [("match", 0)]
    # The product .js shows another "was" price than /products.json for every option.
    out = _fetch(_was_price_in_js(999_999))
    w = out.witnesses[0]
    assert w.js_compare_at_diffs == w.js_compared >= 1
    assert (w.js_price_diffs, w.js_stock_diffs) == (0, 0)
    # A mismatch like a price difference (the switch-on rule of D-079, INC-035): the
    # store is not published and is listed as "second source disagreed".
    assert (out.status, w.js) == ("mismatch", "mismatch")
    assert out.reason == f"{w.handle}: .js mismatch"
    assert out.report()["witnesses"][0]["js_compare_at_diffs"] == w.js_compare_at_diffs


def test_was_price_differences_reach_the_run_log_and_the_weekly_check(tmp_path: Path) -> None:
    ids = ["a", "b"]
    cfg = RunConfig(stores=_stores_yml(tmp_path / "stores.yml", ids), data=tmp_path / "data")
    fetches = [fetched(i, catalog(3), D0) for i in ids]
    fetches[0].witnesses[0].js_compare_at_diffs = 2
    process(cfg, fetches, D0, time.monotonic())
    (line,) = read_runs(cfg.data)
    assert line["summary"]["js_compare_at_diffs"] == 2
    # A line written before this count reads as 0, never as an error.
    assert store_summary({"summary": {"js_checked": 3}})["js_compare_at_diffs"] == 0
    text = weekly_text(read_runs(cfg.data), D0.date(), {}, None, None, no_rows=[])
    assert '"was" price differences in the second-source check this week: 2' in text


# --- G-06 ---------------------------------------------------------------------------


def test_the_weekly_check_names_a_store_published_with_no_priced_row(tmp_path: Path) -> None:
    ids = ["a", "free"]
    cfg = RunConfig(stores=_stores_yml(tmp_path / "stores.yml", ids), data=tmp_path / "data")
    fetches = [fetched("a", catalog(3), D0), fetched("free", catalog(3, "0.00"), D0)]
    process(cfg, fetches, D0, time.monotonic())
    assert stores_without_rows(cfg.data) == ["free"]
    text = weekly_text(read_runs(cfg.data), D0.date(), {}, None, None, no_rows=["free"])
    assert "Stores published with no priced row: `free`" in text
    none = weekly_text(read_runs(cfg.data), D0.date(), {}, None, None, no_rows=[])
    assert "Stores published with no priced row: none." in none
    # The committed data, whatever it holds on the day: every store named was
    # published by the last good run and has no row in the snapshot.
    named = stores_without_rows(ROOT / "data")
    last = next(r for r in reversed(read_runs(ROOT / "data")) if r["status"] in ("ok", "partial"))
    with (ROOT / "data" / "latest" / "snapshot.csv").open(encoding="utf-8") as fh:
        with_rows = {line.split(",", 1)[0] for line in fh}
    assert set(named) <= set(last["published"])
    assert not set(named) & with_rows


# --- G-31 ---------------------------------------------------------------------------


def test_the_feed_says_how_many_slots_were_held() -> None:
    runs = read_runs(ROOT / "data")
    last = datetime.fromisoformat(runs[-1]["finished_at"].replace("Z", "+00:00"))
    status = build_status(runs, last)
    feed = build_feed(runs, status, last, ROOT / "config" / "stores.yml")
    assert feed is not None
    s = feed["schedule"]
    assert s["held"] == status["schedule"]["held"]
    # Every due slot is accounted for inside the feed.
    assert s["delivered"] + s["held"] + s["missed"] == s["slots"]


def test_a_move_of_under_a_twentieth_of_a_percent_is_zero_not_minus_zero() -> None:
    ident = Ident("s", 1, 2, "h", "P", "V")
    (event,) = diff(ident, State(11152, None, True), State(11151, None, True), D0)
    assert event.event == "price_down"
    assert str(event.price_change_pct) == "0.0"


# --- fresh review of the branch (M1, L1, L5) -----------------------------------------


def _relist_yml(path: Path, listed: list[str], retired: list[str]) -> Path:
    _stores_yml(path, listed)
    if retired:
        with path.open("a") as fh:
            fh.write("retired:\n")
            for sid in retired:
                fh.write(
                    f"  - {{id: {sid}, name: Store {sid}, category: home, "
                    "retired_on: 2026-12-02}\n"
                )
    return path


def test_a_store_listed_again_is_added_again(tmp_path: Path) -> None:
    """Review M1: a store retired and listed again (retire --restore, D-055) has no row
    left; its rows are a starting point once more, not thousands of "new" changes."""
    stores = tmp_path / "stores.yml"
    cfg = RunConfig(stores=_relist_yml(stores, ["a", "b"], []), data=tmp_path / "data")
    process(cfg, [fetched(i, catalog(4), D0) for i in "ab"], D0, time.monotonic())
    day1, day2, day3 = (D0 + timedelta(days=n) for n in (1, 2, 3))
    _relist_yml(stores, ["a"], ["b"])
    _, rec = process(cfg, [fetched("a", catalog(4), day1)], day1, time.monotonic())
    assert rec["retired_rows_closed"] == 4
    _relist_yml(stores, ["a", "b"], [])
    # Back on the list: its first read fails, the next one publishes it.
    fetches = [fetched("a", catalog(4), day2), fetched("b", [], day2, status="failed")]
    _, rec = process(cfg, fetches, day2, time.monotonic())
    assert rec["stores_added"] == []
    fetches = [fetched("a", catalog(4), day3), fetched("b", catalog(4), day3)]
    _, rec = process(cfg, fetches, day3, time.monotonic())
    assert (rec["stores_added"], rec["baseline_rows"], rec["events"]["new"]) == (["b"], 4, 4)


def test_a_store_no_published_run_has_read_is_not_called_read(tmp_path: Path) -> None:
    """Review L1: a store listed after the last published run (a new store on a day
    whose run was held) has no row; the Stores table must not say it was read."""
    stores = _stores_yml(tmp_path / "stores.yml", ["a", "free"])
    cfg = RunConfig(stores=stores, data=tmp_path / "data")
    fetches = [fetched("a", catalog(3), D0), fetched("free", catalog(3, "0.00"), D0)]
    process(cfg, fetches, D0, time.monotonic())
    _stores_yml(tmp_path / "stores.yml", ["a", "free", "newcomer"])
    text = _text(build(cfg.data, cfg.stores, tmp_path / "site", now=D0 + timedelta(hours=1)))
    assert "Store free Home 0 - - - - read · no priced products" in text
    assert "Store newcomer Home 0 - - - - not read yet" in text


def test_a_price_too_small_to_be_cents_is_no_price_not_free() -> None:
    """Second review L11: 1e-999999999 times 100 rounds to zero, and the option was
    counted as free."""
    assert price_to_cents("1e-999999999") is None
    assert price_to_cents("1e-999999") is None
    assert price_to_cents("0.001") is None
    assert price_to_cents("0") == 0
    assert price_to_cents("0.00") == 0


def test_an_old_record_without_store_ids_adds_no_store() -> None:
    """Second review L5: a run record from before the store ids were kept cannot say
    whether it published a store, so the store is not counted as new."""
    old = {"run_id": "r0", "started_at": "2026-11-04T06:17:00Z", "status": "ok"}
    assert covered_ids(old) is None
    assert published_since_listed([old], "a") is True
    assert published_since_listed([], "a") is False
    # A held or crashed run says nothing either way.
    held = {**old, "run_id": "r1", "status": "held", "published": ["a"]}
    assert published_since_listed([held], "a") is False


def test_a_file_written_whole_is_readable_like_any_data_file(tmp_path: Path) -> None:
    """The temporary file of an atomic write is private (0600) by default; the run log,
    the status and the badges are public data and keep the usual mode (review 1)."""
    target = tmp_path / "status.json"
    outputs._write_atomic(target, "{}\n")
    assert target.stat().st_mode & 0o777 == 0o644
    assert [p.name for p in tmp_path.iterdir()] == ["status.json"]


def test_a_price_with_an_absurd_exponent_is_no_price() -> None:
    """Review L5: "1e999999" overflowed the decimal arithmetic itself."""
    assert price_to_cents("1e999999") is None
    assert price_to_cents("-1e999999") is None
    assert price_to_cents("1e-999999") is None
    rows, stats = normalize_products(
        "s",
        [
            {
                "id": 1,
                "handle": "h",
                "title": "T",
                "variants": [{"id": 2, "title": "V", "price": "1e999999", "available": True}],
            }
        ],
        D0,
    )
    assert (rows, stats.rejected) == ([], 1)
