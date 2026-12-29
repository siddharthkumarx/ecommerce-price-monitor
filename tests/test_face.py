"""Every page a visitor opens (D-094): what is a fault, what is old, what is only not read.

The texts are those of the live pages of 26 Dec 2026. On that day compare.steadydata.co said
"0 products" for an hour, and the check of the same minute called the page fine."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
import yaml

from pricemon import face
from pricemon.afterrun import Report, main

NOW = datetime(2026, 12, 26, 12, 0, tzinfo=UTC)
TEXT = "<p>" + "Competitor prices and stock, checked every day. " * 6 + "</p>"
FORM = '<form class="card" method="POST" action="https://formspree.io/f/abc123">'
OFFER = (
    "<p>Within 48 hours you see up to 20 of your products. Plans from $99 a month.</p>"
    "<p>On time: within 2 hours. A store that opts out is removed within 24 hours.</p>"
)
PATHS = ["", "contact/", "free-sample/", "pricing/", *(f"guides/g{i}/" for i in range(50))]


def compare(products: str = "51", prices: str = "2026-12-24 15:07", held: bool = True) -> str:
    when = f"<span>Prices from {prices} UTC</span>" if held else f"<span>{prices} UTC</span>"
    return f"{when}<div>Products compared</div><div>{products}</div>{TEXT}"


def jobs(roles: str = "61,459", day: str = "2026-12-26") -> str:
    return f"<p>Latest run {day}: published</p><span>Open roles</span><b>{roles}</b>{TEXT}"


def pages() -> dict[str, tuple[int, str]]:
    urls = [face.ROOT + p for p in PATHS]
    body = f"<h1>Prices</h1>{TEXT}{FORM}<a href='/x'>no</a><a href=\"/contact/\">Contact</a>"
    found = dict.fromkeys(urls, (200, body))
    found[face.SITEMAP] = (200, "".join(f"<url><loc>{u}</loc></url>" for u in urls))
    for url in (face.ROOT + "free-sample/", face.ROOT + "pricing/", face.MONITOR):
        found[url] = (200, body + OFFER)
    found[face.COMPARE] = (200, compare())
    found[face.JOBS] = (200, jobs())
    found[face.FOUNDER] = (200, TEXT)
    return found


def judge(changed: dict[str, tuple[int, str]] | None = None, now: datetime = NOW) -> Report:
    known = {**pages(), **(changed or {})}
    report = Report(day="2026-12-26")
    face.check_face(report, now, lambda url: known.get(url, (404, "")), lambda _: None)
    return report


def test_a_day_on_which_everything_is_right() -> None:
    report = judge()
    assert (report.verdict, report.reasons) == ("GREEN", [])
    assert "steadydata.co: 54 of 54 pages open" in report.notes


@pytest.mark.parametrize("shown", ["0", "\N{EN DASH}", "0 of 0"])
def test_the_zero_of_26_december_is_red(shown: str) -> None:
    report = judge({face.COMPARE: (200, compare(products=shown))})
    assert report.verdict == "RED"
    assert report.reasons == [f'RED: {face.COMPARE} shows "Products compared: {shown}"']
    assert judge({face.JOBS: (200, jobs(roles=shown))}).verdict == "RED"


def test_a_year_that_is_over_is_yellow_from_the_first_of_january() -> None:
    guide = face.ROOT + "guides/g1/"
    body = f"<title>How to choose (2026)</title><h1>Prices, November 2026</h1>{TEXT}"
    new_year = datetime(2027, 1, 1, 0, 11, tzinfo=UTC)
    fresh = {
        face.COMPARE: (200, compare(prices="2026-12-31 14:27", held=False)),
        face.JOBS: (200, jobs(day="2026-12-31")),
    }
    assert judge({guide: (200, body)}).verdict == "GREEN"  # 2026 is not over yet
    report = judge({**fresh, guide: (200, body)}, new_year)
    assert report.reasons == [f"YELLOW: {guide} still says (2026) in its title or headline"]
    assert judge(fresh, new_year).verdict == "GREEN"  # a report on a month keeps its date


def test_old_data_is_yellow_after_two_days() -> None:
    late = datetime(2026, 12, 26, 15, 8, tzinfo=UTC)
    report = judge(now=late)
    assert report.reasons == [
        f"YELLOW: {face.COMPARE} shows data of 2026-12-24 15:07, older than two days"
    ]
    fresh = {face.COMPARE: (200, compare(prices="2026-12-26 14:27", held=False))}
    assert judge(fresh, late).verdict == "GREEN"
    assert judge({face.JOBS: (200, jobs(day="2026-12-23"))}).verdict == "YELLOW"
    assert judge({face.JOBS: (200, jobs(day="2026-12-24"))}).verdict == "GREEN"


@pytest.mark.parametrize(
    ("path", "answer", "says"),
    [
        ("guides/g7/", (404, ""), "does not open (HTTP 404)"),
        ("guides/g7/", (503, ""), "does not open (HTTP 503)"),
        ("guides/g7/", (200, "<h1>Prices</h1>"), "is almost empty"),
        ("guides/g7/", (200, TEXT), "has no headline"),
        ("guides/g7/", (200, f"<h1>P</h1>{TEXT}<b>NaN</b>"), "shows NaN"),
        ("contact/", (200, f"<h1>P</h1>{TEXT}"), "has no request form"),
        ("free-sample/", (200, f"<h1>P</h1>{TEXT}{OFFER}<form action='#'>"), "has no request form"),
    ],
)
def test_a_page_of_the_site_that_a_visitor_cannot_use_is_red(
    path: str, answer: tuple[int, str], says: str
) -> None:
    report = judge({face.ROOT + path: answer})
    assert report.verdict == "RED"
    assert report.reasons == [f"RED: {face.ROOT}{path} {says}"]


def test_a_link_to_a_page_that_is_gone_is_red() -> None:
    body = f'<h1>P</h1>{TEXT}<a class="b" href="/old/#top">Old</a><a href="/a.csv">f</a>'
    report = judge({face.ROOT: (200, body)})
    assert report.reasons == [
        f"RED: {face.ROOT} links to {face.ROOT}old/, which is gone (HTTP 404)"
    ]


def test_a_page_that_could_not_be_reached_is_no_fault() -> None:
    gone = dict.fromkeys(pages(), (0, ""))
    report = judge(gone)
    assert (report.verdict, report.reasons) == ("GREEN", [])
    assert f"not read: {face.SITEMAP}" in report.notes
    assert f"not read: {face.COMPARE}" in report.notes


def test_a_sitemap_that_lost_its_pages() -> None:
    assert judge({face.SITEMAP: (404, "")}).verdict == "RED"
    short = f"<loc>{face.ROOT}</loc><loc>{face.ROOT}contact/</loc>"
    assert judge({face.SITEMAP: (200, short)}).verdict == "YELLOW"


def test_a_page_with_new_words_asks_for_a_look() -> None:
    report = judge({face.COMPARE: (200, compare().replace("Products compared", "Products"))})
    assert report.verdict == "YELLOW"
    assert "needs a new word" in report.reasons[0]


def test_an_error_answer_is_asked_twice(monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[str] = []

    def refuse(request: object, timeout: int) -> object:
        asked.append("x")
        raise TimeoutError

    monkeypatch.setattr("urllib.request.urlopen", refuse)
    monkeypatch.setattr("time.sleep", lambda _: None)
    assert face.fetch(face.ROOT) == (0, "")
    assert len(asked) == 2


def test_the_workflow_asks_for_it(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    flow = yaml.safe_load((root / ".github/workflows/afterrun.yml").read_text())
    steps = " ".join(str(s.get("run", "")) for s in flow["jobs"]["check"]["steps"])
    assert "--pages --face" in steps

    seen: list[Report] = []
    monkeypatch.setattr(face, "check_face", lambda report, now: seen.append(report))
    main(["--data", str(root / "data"), "--face", "--out", str(tmp_path / "a.md")])
    assert len(seen) == 1


# -- the dashboard's offer is the website's offer (D-095) ---------------------------------
def test_an_old_offer_on_the_monitor_is_found() -> None:
    """Until 27 Dec 2026 the monitor still offered "up to 1,000 rows and a first change
    report", days after the website had changed the free sample."""
    old = TEXT + "<p>Send 1-3 competitor links and get up to 1,000 rows within 48 hours.</p>"
    report = judge({face.MONITOR: (200, old)})
    assert report.verdict == "YELLOW"
    assert report.reasons == [
        f"YELLOW: {face.MONITOR} does not say the website's offer: products in the free sample",
        f"YELLOW: {face.MONITOR} does not say the website's offer: hours to the free sample",
        f"YELLOW: {face.MONITOR} does not say the website's offer: lowest price a month",
    ]
    other = TEXT + OFFER.replace("$99", "$79")
    assert judge({face.MONITOR: (200, other)}).reasons == [
        f"YELLOW: {face.MONITOR} says 79 (lowest price a month), {face.ROOT}pricing/ says 99"
    ]


def test_a_new_offer_on_the_website_is_seen_from_there_too() -> None:
    body = f"<h1>Prices</h1>{TEXT}{FORM}"
    cheaper = OFFER + "<p>From $79 a month, or from $99 a month with alerts.</p>"
    assert judge({face.ROOT + "pricing/": (200, body + cheaper)}).reasons == [
        f"YELLOW: {face.MONITOR} says 99 (lowest price a month), {face.ROOT}pricing/ says 79"
    ]
    reworded = OFFER.replace("up to 20 of your products", "30 of your best sellers")
    assert judge({face.ROOT + "free-sample/": (200, body + reworded)}).reasons == [
        f"YELLOW: {face.ROOT}free-sample/ no longer says: products in the free sample. "
        "This check needs a new word"
    ]


def test_a_website_page_that_was_not_read_proves_nothing_about_the_offer() -> None:
    report = judge({face.ROOT + "pricing/": (0, "")})
    assert report.verdict == "GREEN"
    assert f"not compared: lowest price a month, {face.ROOT}pricing/ was not read" in report.notes


@pytest.mark.parametrize(
    ("path", "words", "found"),
    [
        # what the four pages said on 28 Dec 2026
        ("services/product-data-extraction/", "then you pick a plan or it simply ends", True),
        ("services/product-data-extraction/", "daily or weekly on a fixed schedule", True),
        ("services/white-label-data/", "Plans from $99 a month. Month-to-month.", True),
        ("services/white-label-data/", "then the 14-day free pilot", True),
        ("services/custom-data-feeds/", "From $99 a month, setup included.", True),
        ("solutions/map-monitoring/", "Which plan fits?", True),
        ("solutions/map-monitoring/", "Daily Monitor $249 /month", True),
        # what they say now, and the plans' words where they belong
        ("services/product-data-extraction/", "$99 once for 1 store, delivered once.", False),
        ("services/white-label-data/", "from $59 a month per client, a free 30-day pilot", False),
        ("services/custom-data-feeds/", "A fixed monthly price for your feed", False),
        ("solutions/map-monitoring/", "Never part of the listed plans. Listed at $99.99.", False),
        ("solutions/stock-availability/", "Which plan fits? From $99 a month.", False),
    ],
)
def test_a_page_with_its_own_offer_does_not_carry_the_plans_words(
    path: str, words: str, found: bool
) -> None:
    url = face.ROOT + path
    sitemap = pages()[face.SITEMAP][1] + f"<url><loc>{url}</loc></url>"
    page = f"<h1>Service</h1>{TEXT}<p>{words}</p>"
    report = judge({face.SITEMAP: (200, sitemap), url: (200, page)})
    assert report.verdict == ("YELLOW" if found else "GREEN")
    assert any(url in r for r in report.reasons) is found


def test_a_page_with_its_own_offer_that_was_not_read_is_said() -> None:
    report = judge()  # the four pages are not in this sitemap
    assert report.verdict == "GREEN"
    assert sum(n.startswith("not compared: the offer of") for n in report.notes) == 4
