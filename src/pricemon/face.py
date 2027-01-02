"""Is every page a visitor opens still right? (D-094)

``afterrun.py`` asks whether the day's run reached the pages that show its numbers. This part
asks the plain question for all of them, once a look, without knowing the run:

- steadydata.co: every page of the sitemap opens, has a headline and text, shows no empty
  number, and links to no page of ours that is gone; the two request forms are there. A page
  with its own offer does not carry the words of the monthly plans (D-098). No title or
  headline names a year in brackets that is over (D-099). No heading speaks of a day that
  is still to come (D-107).
- compare.steadydata.co and jobs.steadydata.co: the main number is not 0 or missing, and
  what is shown is at most two days old. The website names as many companies with open jobs
  as the jobs page counts (D-108).
- monitor.steadydata.co offers what the website offers: the same free sample and lowest price.
- siddharthkumar.com opens and has text.

RED: a visitor meets something dead, empty or zero. YELLOW: old data, or a page that no longer
has the words this check looks for. A page that could not be reached is "not read", never a
fault. A page that turns this computer away (HTTP 403, 429) may be open to everybody else:
another computer looks first, and only its refusal is a fault (D-100). It reads our own pages
only, never a store. Standard library only.
"""

from __future__ import annotations

import re
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from html import unescape
from urllib.parse import urljoin, urlsplit

from pricemon.afterrun import USER_AGENT, Report, _empty_numbers, _read, _Reader

ROOT = "https://steadydata.co/"
SITEMAP = ROOT + "sitemap.xml"
FORMS = (ROOT + "contact/", ROOT + "free-sample/")
FORM_ACTION = re.compile(r'<form\b[^>]*\baction="https://formspree\.io/f/\w+"')
FOUNDER = "https://siddharthkumar.com/"
COMPARE = "https://compare.steadydata.co/"
JOBS = "https://jobs.steadydata.co/"
MONITOR = "https://monitor.steadydata.co/"
# The offer under the monitor's page, and the website's page that decides it (D-095).
OFFER = (
    ("products in the free sample", r"up to (\d+) of your products", ROOT + "free-sample/"),
    ("hours to the free sample", r"within (\d+) hours you see", ROOT + "free-sample/"),
    ("lowest price a month", r"from \$(\d+) a month", ROOT + "pricing/"),
)
# Pages that sell something else than a monthly plan, and the plans' words that would tell a
# buyer a second, wrong offer there (D-098). The menu's own words are on every page: not used.
PLAN_WORDS = r"Weekly Watch|Daily Monitor|Pricing Desk|\$249\b|\$449\b|pick a plan|which plan fits"
OWN_OFFER = (
    (
        "services/product-data-extraction/",
        "a file delivered once",
        r"weekly on a fixed schedule",
    ),
    ("services/white-label-data/", "partner prices", r"from \$99\b|14-day"),
    ("services/custom-data-feeds/", "a fixed quote", r"from \$99\b"),
    ("solutions/map-monitoring/", "a fixed quote", r"14-day"),
)
HEADLINE = re.compile(r"<(title|h1)\b[^>]*>(.*?)</\1>", re.S)
YEAR = re.compile(r"\((20\d\d)\)")
HEADING = re.compile(r"<(title|h[1-3])\b[^>]*>(.*?)</\1>", re.S)
# A date as our pages write it ("1 Dec 2027"), with the first day of its span if it ends one.
_MONTH = (
    r"(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)"
    r"(?:uary|ruary|ch|il|e|y|ust|tember|ober|ember)?"
)
DATE = re.compile(
    rf"\b(?:(\d{{1,2}})(?: {_MONTH}(?: 20\d\d)?)?(?: to |\s?[-\u2013]\s?))?"
    rf"(\d{{1,2}}) {_MONTH} (20\d\d)\b"
)
COMPANIES = re.compile(r"\b(more than )?(\d[\d,]*) US tech companies\b", re.IGNORECASE)
# The website's text is written after the price run, so it can be a day or two behind the
# jobs page: 2 in 100 apart is no fault. 1,500 against 1,445 was 3.8 in 100.
COMPANIES_APART = 0.02
MIN_PAGES = 50  # 56 pages on 26 Dec 2026: a sitemap much shorter than that lost pages
MIN_TEXT = 200
MAX_AGE = timedelta(hours=48)
# "Not you", said to one computer: on 29 Dec 2026 steadydata.co answered 403 to one GitHub
# machine at 15:51, and a second one read all 57 pages two minutes later (D-100).
REFUSALS = (403, 429)

Answer = tuple[int, str]  # HTTP status and text; status 0 = could not be reached


def fetch(url: str) -> Answer:
    """One page. An error answer is asked once more after 20 seconds."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})  # noqa: S310
    answer: Answer = (0, "")
    for attempt in range(2):
        if attempt:
            time.sleep(20)
        try:
            with urllib.request.urlopen(request, timeout=30) as got:  # noqa: S310
                return int(got.status), got.read(5_000_000).decode("utf-8", "replace")
        except urllib.error.HTTPError as error:
            answer = (error.code, "")
        except (urllib.error.URLError, TimeoutError, OSError):
            answer = (0, "")
    return answer


def _turned_away(url: str, status: int, report: Report, last_look: bool) -> bool:
    """This computer was refused and another one will look: noted, not judged."""
    if last_look or status not in REFUSALS:
        return False
    report.refused.append(url)
    report.notes.append(f"refused here, another computer looks: {url} (HTTP {status})")
    return True


def _opens(url: str, answer: Answer, report: Report, last_look: bool) -> _Reader | None:
    """The page as a visitor reads it, or None when there is nothing to read."""
    status, html = answer
    if status == 0:
        report.notes.append(f"not read: {url}")
        return None
    if _turned_away(url, status, report, last_look):
        return None
    if status != 200:
        report.add("RED", f"{url} does not open (HTTP {status})")
        return None
    page = _read(html)
    if len(" ".join(page.texts)) < MIN_TEXT:
        report.add("RED", f"{url} is almost empty")
        return None
    for bad in _empty_numbers(page):
        report.add("RED", f"{url} shows {bad}")
    return page


def _links(url: str, html: str) -> set[str]:
    """The pages of ours that this page links to (files and anchors do not count)."""
    found = set()
    for href in re.findall(r'<a\b[^>]*\bhref="([^"#?]+)', html):
        target = urljoin(url, href)
        if target.startswith(ROOT) and "." not in urlsplit(target).path:
            found.add(target)
    return found


def _days_to_come(html: str, now: datetime) -> list[str]:
    """The headings that name a day after tomorrow's start, hidden ones too: search engines
    read them. A box of last year's numbers whose year turns by itself says 0 (D-107).
    A span of days is judged by its first day: while it runs, its heading is right."""
    found = []
    for _, inner in HEADING.findall(html):
        heading = " ".join(unescape(re.sub(r"<[^>]+>", " ", inner)).split())
        for day, month, last_day, last_month, year in DATE.findall(heading):
            try:
                last = _day(last_day, last_month, year)
                first = _day(day, month or last_month, year) if day else last
            except ValueError:
                continue  # 31 Feb is no date
            if first > last:  # 30 Dec to 2 Jan 2028
                first -= timedelta(days=365)
            if first > now + timedelta(days=1):
                found.append(heading)
                break
    return found


def _day(day: str, month: str, year: str) -> datetime:
    return datetime.strptime(f"{day} {month} {year}", "%d %b %Y").replace(tzinfo=UTC)


def _site(
    report: Report,
    now: datetime,
    get: Callable[[str], Answer],
    pause: Callable[[float], None],
    last_look: bool,
) -> dict[str, str]:
    """Checks every page of the sitemap; returns the words of those it could read."""
    words: dict[str, str] = {}
    status, xml = get(SITEMAP)
    if status == 0:
        report.notes.append(f"not read: {SITEMAP}")
        return words
    if _turned_away(SITEMAP, status, report, last_look):
        return words
    pages = re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", xml)
    if status != 200 or not pages:
        report.add("RED", f"{SITEMAP} lists no page (HTTP {status})")
        return words
    if len(pages) < MIN_PAGES:
        report.add("YELLOW", f"{SITEMAP} lists {len(pages)} pages, under {MIN_PAGES}")
    linked: dict[str, str] = {}
    opened = 0
    for url in pages:
        pause(0.5)
        answer = get(url)
        page = _opens(url, answer, report, last_look)
        if page is None:
            continue
        opened += 1
        words[url] = " ".join(" ".join(page.texts).split())
        if not re.search(r"<h1\b", answer[1]):
            report.add("RED", f"{url} has no headline")
        heads = " ".join(m.group(2) for m in HEADLINE.finditer(answer[1]))
        for year in sorted({y for y in YEAR.findall(heads) if int(y) < now.year}):
            report.add("YELLOW", f"{url} still says ({year}) in its title or headline")
        for heading in _days_to_come(answer[1], now):
            report.add("YELLOW", f'{url} has a heading about a day to come: "{heading}"')
        if url in FORMS and not FORM_ACTION.search(answer[1]):
            report.add("RED", f"{url} has no request form")
        for target in _links(url, answer[1]):
            linked.setdefault(target, url)
    for target in sorted(set(linked) - set(pages)):
        pause(0.5)
        code = get(target)[0]
        if code >= 400 and not _turned_away(target, code, report, last_look):
            report.add("RED", f"{linked[target]} links to {target}, which is gone (HTTP {code})")
    report.notes.append(f"steadydata.co: {opened} of {len(pages)} pages open")
    return words


def _own_offer(words: dict[str, str], report: Report) -> None:
    """A page with its own offer tells only that one. A page that was not read says nothing."""
    for path, offer, plans in OWN_OFFER:
        if ROOT + path not in words:
            report.notes.append(f"not compared: the offer of {ROOT}{path}, it was not read")
            continue
        found = re.search(f"{plans}|{PLAN_WORDS}", words[ROOT + path], re.IGNORECASE)
        if found:
            report.add("YELLOW", f'{ROOT}{path} sells {offer} and also says "{found.group(0)}"')


def _offer(page: _Reader, words: dict[str, str], report: Report) -> None:
    """The dashboard promises what the website promises. A website page that was not read
    proves nothing; one that no longer says it this way needs a new word here."""
    said = " ".join(" ".join(page.texts).split())
    for what, pattern, home in OFFER:
        if home not in words:
            report.notes.append(f"not compared: {what}, {home} was not read")
            continue
        site = [int(x) for x in re.findall(pattern, words[home], re.IGNORECASE)]
        here = {int(x) for x in re.findall(pattern, said, re.IGNORECASE)}
        if not site:
            report.add("YELLOW", f"{home} no longer says: {what}. This check needs a new word")
        elif not here:
            report.add("YELLOW", f"{MONITOR} does not say the website's offer: {what}")
        elif here != {min(site)}:
            shown = ", ".join(str(x) for x in sorted(here))
            report.add("YELLOW", f"{MONITOR} says {shown} ({what}), {home} says {min(site)}")


def _after(page: _Reader, label: str) -> str | None:
    """The text right after ``label``: the number under a tile's name."""
    for i, text in enumerate(page.texts[:-1]):
        if text == label:
            return page.texts[i + 1]
    return None


def _number(url: str, page: _Reader, label: str, report: Report) -> None:
    shown = _after(page, label)
    if shown is None:
        report.add("YELLOW", f'{url} no longer says "{label}": this check needs a new word')
    elif not re.search(r"[1-9]", shown):
        report.add("RED", f'{url} shows "{label}: {shown}"')
    else:
        report.notes.append(f"{url} {label}: {shown}")


def _age(url: str, page: _Reader, pattern: str, now: datetime, report: Report) -> None:
    text = " ".join(page.texts)
    found = re.search(pattern, text)
    if found is None:
        report.add("YELLOW", f"{url} shows no date of its data")
        return
    day = found.group(1)
    written = DATE.fullmatch(day)  # "1 January 2027"
    if written:
        day = f"{_day(*written.group(3, 4, 5)):%Y-%m-%d}"
    # A date without a time counts from the end of that day.
    shown = datetime.fromisoformat(day if " " in day else f"{day} 23:59").replace(tzinfo=UTC)
    if now - shown > MAX_AGE:
        report.add("YELLOW", f"{url} shows data of {day}, older than two days")


def _companies(page: _Reader, words: dict[str, str], report: Report) -> None:
    """The website's number of companies with open jobs, held against the jobs page (D-108)."""
    _number(JOBS, page, "Companies hiring", report)
    counted = int(re.sub(r"\D", "", _after(page, "Companies hiring") or "") or 0)
    if not counted:
        return
    for url, said in words.items():
        for more, number in sorted(set(COMPANIES.findall(said))):
            n = int(number.replace(",", ""))
            right = n < counted if more else abs(n - counted) <= COMPANIES_APART * counted
            if not right:
                found = f"{more}{number} US tech companies"
                report.add("YELLOW", f'{url} says "{found}", {JOBS} counts {counted:,}')


def check_face(
    report: Report,
    now: datetime,
    get: Callable[[str], Answer] = fetch,
    pause: Callable[[float], None] = time.sleep,
    last_look: bool = False,
) -> None:
    """Adds what a visitor would meet to the report of the day."""
    words = _site(report, now, get, pause, last_look)
    _own_offer(words, report)
    page = _opens(MONITOR, get(MONITOR), report, last_look)
    if page is not None:
        _offer(page, words, report)
    page = _opens(COMPARE, get(COMPARE), report, last_look)
    if page is not None:
        _number(COMPARE, page, "Products compared", report)
        stamp = r"(\d{4}-\d\d-\d\d \d\d:\d\d) UTC"
        held = "Prices from " in " ".join(page.texts)
        _age(COMPARE, page, f"Prices from {stamp}" if held else stamp, now, report)
    page = _opens(JOBS, get(JOBS), report, last_look)
    if page is not None:
        _number(JOBS, page, "Open roles", report)
        _age(JOBS, page, rf"Numbers of (\d{{1,2}} {_MONTH} 20\d\d)\b", now, report)
        _companies(page, words, report)
    _opens(FOUNDER, get(FOUNDER), report, last_look)
    if report.refused and not report.again:
        # RED for another reason: no second look follows, so the refusals are said now.
        for url in report.refused:
            report.add("YELLOW", f"{url} refused this computer, and no other one has looked")
