"""The page, the README and the feed say the same, and say only what is true, on every
recorded day (D-105). Found by building all three from the committed data of the last 30
runs and counting again from the raw files."""

from __future__ import annotations

import json
import re
from datetime import datetime
from html import unescape
from pathlib import Path
from typing import Any

import pytest

from pricemon.feed import stale, stale_reason
from pricemon.readme import render as render_readme
from pricemon.report import _quality
from pricemon.site import pill_text, render, run_headline, why_counts, why_word
from pricemon.stores import load_stores
from tests.test_readme import two_runs  # noqa: F401  (a fixture)

ROOT = Path(__file__).resolve().parents[1]
RUNS: list[dict[str, Any]] = [
    json.loads(x) for x in (ROOT / "data" / "runs.jsonl").read_text().splitlines() if x.strip()
]
ENTRIES = [e for r in RUNS for e in r.get("stores_not_updated") or [] if isinstance(e, dict)]
READ = "2026-12-30T06:17:14Z"


def _left(reason: str, i: int = 0, last: str | None = READ, status: str = "failed") -> Any:
    return {"store_id": f"x{i}", "status": status, "reason": reason, "last_ok_at": last}


def _run(left: list[Any], total: int = 158, **over: Any) -> dict[str, Any]:
    n = total - len(left)
    run = {
        "run_id": "20261231T085809Z",
        "started_at": "2026-12-31T08:58:09Z",
        "status": "partial",
        "stores_total": total,
        "stores_ok": n,
        "stores_published": n,
        "stores_not_updated": left,
        "stores_resting": 0,
    }
    return {**run, **over}


# -- one store, one reason ---------------------------------------------------------------
BLOCKED = "blocked: cloudflare challenge (http 429)"
SECOND = "no second-source check: product pages rate-limited (product .js, http 429)"


def test_a_store_that_blocked_us_is_not_counted_as_slowing_us_too() -> None:
    """31 Dec, 06:17: the README said "4 stores blocked us; 4 stores asked us to slow
    down" of the same four stores, because their block page came with http 429."""
    assert stale_reason(_left(BLOCKED)) == "blocked"
    assert why_word(_left(BLOCKED)) == "blocked"
    assert _quality(_run([_left(BLOCKED, i) for i in range(4)]))["slowed"] == 0


def test_a_store_whose_second_source_was_refused_was_read() -> None:
    """26 Dec: "11 asked us to slow down" on the page, "9 stores" in the README; and on
    6 Dec the page itself counted one and the same answer under two names."""
    assert why_word(_left(SECOND)) == "held by a check"
    assert why_word(_left(SECOND.split(" (")[0])) == "held by a check"


@pytest.mark.parametrize("run", RUNS[-30:], ids=lambda r: r["run_id"])
def test_the_page_and_the_readme_count_the_same_stores(run: dict[str, Any]) -> None:
    """Every store that is not updated has one reason, and both pages give it that one."""
    left = run.get("stores_not_updated") or []
    page = sum(why_word(e) == "rate-limited" for e in left)
    assert page == _quality(run)["slowed"]


def test_every_recorded_reason_has_a_name_in_the_feed() -> None:
    """31 Dec, 06:17: 21 stores that the stopped run did not reach stood under "other"."""
    halt = "run halted: 4 stores answered challenge pages within 120s"
    assert stale_reason(_left(halt)) == "not read"
    assert stale(_run([_left(halt)]))["by_reason"] == {"not read": 1}
    unproven = "no currency proof: product pages rate-limited for this run (the run halted)"
    assert stale_reason(_left(unproven)) == "currency not proven"  # that store was read
    # One answer keeps the name "other", as feed readers know it: a page that is no catalog.
    unnamed = {e["reason"] for e in ENTRIES if stale_reason(e) == "other"}
    assert all("not a catalog" in reason for reason in unnamed)


# -- a store that was never read --------------------------------------------------------------
def test_the_status_line_keeps_its_good_news_beside_a_new_store() -> None:
    """31 Dec, 08:58: one new store among the five left, and the page said nothing at all
    about the other four."""
    left = [_left("retries exhausted: http 429", i) for i in range(4)]
    run = _run([*left, _left("retries exhausted: http 429", 9, None)])
    live = {f"x{i}" for i in range(4)}
    said = pill_text(run, run, live)
    assert said.endswith(
        "(5 asked us to slow down). 4 others show their last good prices, each with its "
        "date. 1 new store waits for its first read."
    )
    two = _run([left[0], _left("network error", 8, None), _left("network error", 9, None)])
    assert pill_text(two, two, live).endswith(
        ". 1 other shows its last good prices, with their date. 2 new stores wait for their "
        "first read."
    )
    # The records before 6 Dec do not say when a store was last read: none is called new.
    old = _run([{k: v for k, v in left[0].items() if k != "last_ok_at"}])
    assert pill_text(old, old, live).endswith("(1 asked us to slow down)")
    # A store that was read once and has no live row now is not new, and shows no price.
    gone = _run([left[0], left[1]])
    assert pill_text(gone, gone, {"x0"}).endswith(
        ". 1 other shows its last good prices, with their date."
    )


def test_the_readme_gives_no_old_prices_to_a_store_never_read(
    two_runs: tuple[Path, Path],  # noqa: F811
) -> None:
    from pricemon.readme import context

    data, stores = two_runs
    ctx = context(data, stores, ROOT / "config" / "public.yml")
    f = ctx["f"]
    f.stores_published, f.stores_covered = 154, 158
    left = [_left("retries exhausted: http 429", i) for i in range(3)]
    new = _left("retries exhausted: http 429", 9, None)

    def text(entries: list[Any]) -> str:
        ctx["q"] = {**ctx["q"], **_quality(_run(entries))}
        return render_readme(ROOT / "templates" / "README.md.j2", ctx)

    said = text([*left, new])
    assert (
        "; 3 keep their last good prices, each marked with the day it was read, and 1 new "
        "store waits for its first read." in said
    )
    assert "; 3 kept their previous prices; 1 new store waits for its first read" in said
    assert "4 kept" not in said
    assert "the last good prices stayed live" not in said  # not true of the new store
    ctx["q"] = {**ctx["q"], **_quality(_run(left), {"x0", "x1"})}  # one has no live row
    said = render_readme(ROOT / "templates" / "README.md.j2", ctx)
    assert "; 2 keep their last good prices, each marked" in said
    assert "; 2 kept their previous prices" in said
    said = text(left)
    assert "; the others keep their last good prices, each marked with the day" in said
    assert "; 3 kept their previous prices" in said
    assert "first read" not in said


# -- the page's own words, on the committed data -----------------------------------------------
@pytest.fixture(scope="module")
def page() -> str:
    stores = ROOT / "config" / "stores.yml"
    now = datetime.fromisoformat(RUNS[-1]["finished_at"].replace("Z", "+00:00"))
    return render(ROOT / "data", load_stores(stores, on=now.date()), now)


def _text(html: str) -> str:
    html = re.sub(r"<(script|style).*?</\1>", " ", html, flags=re.S)
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", html)).split())


def test_the_list_under_the_charts_is_named_for_what_it_counts(page: str) -> None:
    """It counts the stores on the list. "Stores read: 31 Dec: 158" stood on a page whose
    run had read 15."""
    assert "Stores read:" not in page
    assert page.count("<b>Stores on the list:</b>") == 3


def test_a_day_with_two_runs_says_why_the_charts_count_more(page: str) -> None:
    """31 Dec: "587 back in stock" in the chart, "520" in the list below it: the chart adds
    up both runs of the day."""
    good = [r for r in RUNS if r["status"] in ("ok", "partial")]
    day = good[-1]["started_at"][:10]
    same = sum(r["started_at"].startswith(day) for r in good)
    assert ("runs of the day together" in _text(page)) == (same > 1)


def test_the_first_screen_leads_with_the_prices_and_their_age(page: str) -> None:
    """The order of the first screen: what this is, how fresh it is, how it works, the
    live prices. The explanation stood before the date, and the prices came after it."""
    text = _text(page)
    stamp = datetime.fromisoformat(RUNS[-1]["started_at"].replace("Z", "+00:00"))
    fresh = text.index(f"{stamp.day} {stamp:%b %Y}, {stamp:%H:%M} UTC")
    assert text.index("US online stores") < fresh < text.index("matched a second source")
    cards = re.findall(r'<span class="label">([^<]+)</span>', page)
    assert cards[:4] == ["Prices live", "In stock", "On sale", "Latest run"]


def test_a_complete_run_is_not_called_partial_on_its_card() -> None:
    """153 of 158 stores: "partial" stood beside "Last 7 days: 7 of 7" complete."""
    from pricemon.site import run_card

    few = _run([_left("retries exhausted: http 429", i) for i in range(5)], duration_s=3222)
    assert run_card(few) == "153 of 158 stores published · 53.7 min"
    assert run_card({**few, "status": "ok"}).startswith("153 of 158")
    many = _run([_left("retries exhausted: http 429", i) for i in range(30)], duration_s=60)
    assert run_card(many).startswith("partial · 128 of 158 stores published")
    lost = _run([], stores_ok=0, stores_published=0, status="crashed", stores_resting=2)
    assert run_card(lost) == "not finished · 0 of 158 stores published · 2 resting · 0.0 min"


def test_a_run_that_died_is_said_in_a_visitors_words() -> None:
    good = _run([])
    dead = {**_run([]), "status": "crashed", "stores_published": 0, "stores_ok": 0}
    said = pill_text(dead, good, set())
    assert said == (
        "The prices of 31 Dec 2026, 08:58 UTC stay live. The run of 31 Dec 2026, 08:58 UTC "
        "did not finish and published nothing."
    )
    assert pill_text(dead, good, set(), "a second run is planned for about 10:30 UTC the same day")[
        -70:
    ].endswith("A second run is planned for about 10:30 UTC the same day.")


def test_the_words_of_a_reason_are_a_visitors() -> None:
    run = _run([_left(BLOCKED), _left("retries exhausted: http 429", 1)])
    assert dict(why_counts(run)) == {"rate-limited": 1, "blocked": 1}
    assert run_headline(run) == "156 of 158 stores (1 asked us to slow down, 1 blocked us)"


def test_a_phone_shows_the_product_and_the_price_before_the_time(page: str) -> None:
    """At 390 px the table of recent changes showed a time and a store name, no product
    and no price; the store table did not show which prices are older."""
    heads = [
        re.findall(r'<th scope="col"[^>]*>([^<]+)</th>', t)
        for t in re.findall(r"<table>.*?</table>", page, re.S)
    ]
    recent = next(h for h in heads if "Product" in h)
    assert recent == ["Store", "Product", "What changed", "Before", "Now", "Change", "UTC"]
    stores = next(h for h in heads if "Median price" in h)
    assert stores[:3] == ["Store", "Category", "Last published run"]
