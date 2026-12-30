"""The check after the daily run (D-090): did today's data reach every place people read?

    python -m pricemon.afterrun --data data --pages --wait 1500 --json after.json --out after.md

``watchdog.yml`` starts a run that did not start and ``retry.yml`` repeats one that ended
for a passing cause. This check looks at the result, about an hour after the slot, the way
a reader does: ``data/status.json``, the public feed, and the pages that show the numbers.

- RED (exit 1, so GitHub's failure email goes out): no run by 07:30 UTC, a held or crashed
  run, no rows, under 7 of 8 stores published, a feed that is not the run's, or a page that
  shows an empty number or a number that is not the run's.
- YELLOW (exit 0, a line on the ``after-run`` issue): under 15 of 16 stores, a store that was
  not updated two runs in a row, the site still on the run before after 12:30 UTC, no
  page readable at all, or the jobs or comparison dashboard broken.
- With ``--face`` also every page a visitor can open (``face.py``, D-094).
- GREEN: none of these. A page that could not be read is "not read", never "fine" and
  never a fault of the site while the feed is right.
- NOT DUE: today's run is not due yet, nothing is judged.

It reads the monitor's own pages only, once a look, never a store. Standard library only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

from pricemon.schedule import latest_slot

RUN_DUE = (7, 30)  # UTC: a run of the 06:17 slot has started long before this
SITE_DUE = (12, 30)  # UTC: from here on yesterday's numbers on the site are late
# The least stores a run must publish, as a share of the list (D-098): made for 160 listed
# stores as 150 and 140, and no longer right in numbers when the list is shorter or longer.
LIST_SIZE = 160
MIN_GREEN = 150
MIN_YELLOW = 140
PUBLISHED = frozenset({"ok", "partial"})

HOME = "https://steadydata.co/"
LIVE = "https://steadydata.co/live-data/"
DASHBOARD = "https://monitor.steadydata.co/"
OTHERS = ("https://jobs.steadydata.co/", "https://compare.steadydata.co/")
SITE = (HOME, LIVE)
PAGES = (HOME, LIVE, DASHBOARD, *OTHERS)
USER_AGENT = "ecommerce-price-monitor after-run check (+https://steadydata.co/bot)"

ORDER = {"NOT DUE": 0, "GREEN": 1, "YELLOW": 2, "RED": 3}


@dataclass
class Report:
    """The verdict with its reasons (what is wrong) and notes (worth knowing, not wrong)."""

    verdict: str = "GREEN"
    day: str = ""
    run_id: str = ""
    reasons: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    numbers: str = ""
    refused: list[str] = field(default_factory=list)  # pages that turned this computer away

    @property
    def again(self) -> bool:
        """Another computer has to look before anything is said (D-100). A finding of its own
        that is RED does not wait for that."""
        return bool(self.refused) and self.verdict != "RED"

    def add(self, verdict: str, reason: str) -> None:
        if ORDER[verdict] > ORDER[self.verdict]:
            self.verdict = verdict
        self.reasons.append(f"{verdict}: {reason}")

    @property
    def marker(self) -> str:
        """The same finding on the same day has the same marker, so it is mailed once."""
        digest = hashlib.sha256("\n".join(sorted(self.reasons)).encode()).hexdigest()[:10]
        return f"<!-- after-run {self.day} {self.verdict} {digest} -->"

    def markdown(self) -> str:
        lines = [f"After-run check: {self.verdict}, {self.day}", "", self.numbers, ""]
        lines += [f"- {r}" for r in self.reasons]
        lines += [f"- note: {n}" for n in self.notes]
        return "\n".join([*lines, "", self.marker, ""])


def floors(listed: object) -> tuple[int, int]:
    """The least stores for GREEN and for YELLOW, for a list of this many stores."""
    size = listed if isinstance(listed, int) and listed > 0 else LIST_SIZE
    return -(-size * MIN_GREEN // LIST_SIZE), -(-size * MIN_YELLOW // LIST_SIZE)


def _parse(value: object) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone(UTC)
    except ValueError:
        return None


VOID = frozenset(
    [
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "source",
        "track",
        "wbr",
    ]
)
SKIPPED = frozenset({"script", "style", "template"})


class _Reader(HTMLParser):
    """What a reader of the page sees: its text, and the numbers the site marks with
    ``data-m``. Scripts, styles and elements the page keeps ``hidden`` do not count."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.texts: list[str] = []
        self.marked: dict[str, list[str]] = {}
        self._open: list[tuple[str, bool, str]] = []  # tag, hidden, the data-m key

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        given = dict(attrs)
        hidden = tag in SKIPPED or "hidden" in given or self._hidden
        key = given.get("data-m") or ""
        if key and not hidden:
            self.marked.setdefault(key, []).append("")
        if tag not in VOID:
            self._open.append((tag, hidden, key))

    def handle_endtag(self, tag: str) -> None:
        for i in range(len(self._open) - 1, -1, -1):
            if self._open[i][0] == tag:
                del self._open[i:]
                return

    def handle_data(self, data: str) -> None:
        if self._hidden or not data.strip():
            return
        self.texts.append(" ".join(data.split()))
        for _, _, key in self._open:
            if key:
                self.marked[key][-1] += data.strip()

    @property
    def _hidden(self) -> bool:
        return bool(self._open) and self._open[-1][1]


def _read(html: str) -> _Reader:
    reader = _Reader()
    reader.feed(html)
    reader.close()
    return reader


def _empty_numbers(page: _Reader) -> list[str]:
    """``NaN`` or ``undefined`` in the text, a lone ``Infinity`` or ``null`` (a product can be
    named Infinity), and a marked number with nothing in it."""
    bad = {
        word
        for text in page.texts
        for word in re.findall(r"(?<![\w.])(?:NaN|undefined)(?![\w.])", text)
    }
    bad |= {t for t in page.texts if t.strip("$% ") in {"Infinity", "null"}}
    bad |= {f"{key} is empty" for key, values in page.marked.items() if not all(values)}
    return sorted(bad)


def _site_page(url: str, html: str, run: Mapping[str, Any], report: Report, late: bool) -> bool:
    """One steadydata.co page against the run. True when it shows this run."""
    page = _read(html)
    for bad in _empty_numbers(page):
        report.add("RED", f"{url} shows {bad}")
    stamp = re.search(r'data-feed-at="([^"]+)"', html)
    shown = _parse(stamp.group(1)) if stamp else None
    started = _parse(run.get("started_at"))
    if shown is None or started is None:
        report.add("RED", f"{url} carries no data time")
        return False
    if shown < started:
        text = f"{url} still shows the data of {shown:%d %b %H:%M} UTC"
        if late:
            report.add("YELLOW", text)
        else:
            report.notes.append(text)
        return False
    expect = {
        "stores_ok": run.get("stores_ok"),
        "stores_total": run.get("stores_total"),
        "rows_live": run.get("rows_live"),
    }
    for key, value in expect.items():
        for got in sorted(set(page.marked.get(key) or [])):
            if got and got.replace(",", "") != str(value):
                report.add("RED", f"{url} shows {key} {got}, the run has {value}")
    return True


def _dashboard(html: str, run: Mapping[str, Any], report: Report, late: bool) -> bool:
    page = _read(html)
    for bad in _empty_numbers(page):
        report.add("RED", f"{DASHBOARD} shows {bad}")
    started = _parse(run.get("started_at"))
    if started is None:
        return False
    text = " ".join(page.texts)
    if f"{started.day} {started:%b %Y}, {started:%H:%M} UTC" not in text:
        said = f"{DASHBOARD} does not show the run of {started:%d %b %H:%M} UTC"
        if late:
            report.add("RED", said)
        else:
            report.notes.append(said)
        return False
    want = f"{run.get('stores_published')} of {run.get('stores_total')} stores"
    if want not in text:
        report.add("RED", f"{DASHBOARD} does not say {want}")
    return True


def check(
    status: Mapping[str, Any],
    feed: Mapping[str, Any],
    previous: Mapping[str, Any],
    now: datetime,
    pages: Mapping[str, str | None] | None = None,
) -> Report:
    """The verdict of this moment. ``pages``: address to HTML, None = could not be read;
    ``pages=None`` = the pages were not looked at. ``previous``: the run before the last."""
    run = status.get("last_run") or {}
    started = _parse(run.get("started_at"))
    report = Report(day=f"{now:%Y-%m-%d}", run_id=str(run.get("run_id") or ""))
    minute = (now.hour, now.minute)

    if started is None or started.date() < now.date():
        if minute < RUN_DUE:
            report.verdict = "NOT DUE"
            report.numbers = "Today's run is not due yet."
            return report
        slot = latest_slot(now)
        name = f"{slot:%Y-%m-%dT%H:%MZ}" if slot else "empty"
        last = f"{started:%d %b %H:%M} UTC" if started else "unknown"
        report.numbers = f"Last run: {last}."
        report.add(
            "RED",
            f"no daily run started today. To start it: Actions, daily, Run workflow, slot {name} "
            '("auto" works only within 10 minutes of 06:17 UTC). The watchdog starts it later too.',
        )
        return report

    published = int(run.get("stores_published") or 0)
    rows = int(run.get("rows_published") or 0)
    total = run.get("stores_total")
    # Measured on the longer of today's and yesterday's list: a list that breaks down in one
    # day must not make its own few stores look complete.
    sizes = [n for n in (total, previous.get("stores_total")) if isinstance(n, int)]
    green, yellow = floors(max(sizes, default=None))
    report.numbers = (
        f"Run {report.run_id}: {run.get('status')}, {published} of {total} stores published, "
        f"{rows:,} rows, {int(run.get('rows_live') or 0):,} live."
    )

    # The run itself.
    if run.get("status") not in PUBLISHED:
        # The feed and the site keep the last good run then, as they should.
        report.notes.append("the feed and the site keep the last good run")
        why = "; ".join(str(r) for r in run.get("hold_reasons") or []) or "no reason recorded"
        report.add(
            "RED",
            f"the run ended {run.get('status')}: {why}. Do not start it again by hand: a second "
            "run accepts a hold. The retry workflow repeats a passing cause by itself.",
        )
        return report
    if rows <= 0:
        report.add("RED", "the run published no rows")
    elif published < yellow:
        report.add("RED", f"only {published} of {total} stores published (under {yellow})")
    elif published < green:
        report.add("YELLOW", f"{published} of {total} stores published (under {green})")

    before = _parse(previous.get("started_at"))
    for store in run.get("stores_not_updated") or []:
        name = f"{store.get('store_id')} ({store.get('reason')})"
        last_ok = _parse(store.get("last_ok_at"))
        if before is not None and (last_ok is None or last_ok < before):
            report.add("YELLOW", f"not updated two runs in a row: {name}")
        else:
            report.notes.append(f"not updated today, first day: {name}")

    # The public feed, which the site's own script reads.
    late = minute >= SITE_DUE
    shown = feed.get("last_run") or {}
    if shown.get("run_id") != run.get("run_id"):
        report.add("RED", f"the public feed holds run {shown.get('run_id')}, not this run")
    else:
        for key in ("status", "stores_ok", "stores_total", "stores_published", "rows_published"):
            if shown.get(key) != run.get(key):
                report.add("RED", f"feed says {key} {shown.get(key)}, the run {run.get(key)}")

    if pages is None:
        report.notes.append("the pages were not looked at")
        return report
    _pages(pages, run, report, late)
    return report


def _pages(
    pages: Mapping[str, str | None], run: Mapping[str, Any], report: Report, late: bool
) -> None:
    unread = [url for url in PAGES if pages.get(url) is None]
    for url in SITE:
        html = pages.get(url)
        if html is not None and _site_page(url, html, run, report, late):
            report.notes.append(f"{url} shows today's run")
    html = pages.get(DASHBOARD)
    if html is not None and _dashboard(html, run, report, late):
        report.notes.append(f"{DASHBOARD} shows today's run")
    for url in OTHERS:
        html = pages.get(url)
        if html is None:
            continue
        page = _read(html)
        bad = _empty_numbers(page)
        if bad or len(" ".join(page.texts)) < 200:
            report.add("YELLOW", f"{url} looks broken: {', '.join(bad) or 'almost no text'}")
    if len(unread) == len(PAGES):
        report.add("YELLOW", "none of the five pages could be read")
    elif unread:
        report.notes.append(f"not read: {', '.join(unread)}")


def read_page(url: str) -> str | None:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})  # noqa: S310
    try:
        with urllib.request.urlopen(request, timeout=30) as answer:  # noqa: S310
            body: bytes = answer.read(5_000_000)
            return body.decode("utf-8", "replace")
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        print(f"not read: {url}: {error}")
        return None


def look(
    status: Mapping[str, Any],
    feed: Mapping[str, Any],
    previous: Mapping[str, Any],
    wait_s: int,
    clock: Callable[[], datetime],
    read: Callable[[str], str | None] = read_page,
    sleep: Callable[[float], None] = time.sleep,
    step_s: int = 240,
) -> Report:
    """Read the pages; while the site is still on the run before, look again until ``wait_s``
    is used up (the site takes the new feed about six minutes after the data commit)."""
    pages: dict[str, str | None] = {url: read(url) for url in PAGES}
    left = wait_s
    while True:
        report = check(status, feed, previous, clock(), pages)
        behind = [u for u in (*SITE, DASHBOARD) if any(n.startswith(u) for n in _behind(report))]
        if report.verdict == "NOT DUE" or not behind or left < step_s:
            return report
        sleep(step_s)
        left -= step_s
        pages.update({url: read(url) for url in behind})


def _behind(report: Report) -> list[str]:
    said = [*report.notes, *(r.split(": ", 1)[1] for r in report.reasons)]
    return [s for s in said if "still shows the data" in s or "does not show the run" in s]


def _previous(runs_path: Path, run_id: str) -> dict[str, Any]:
    """The run before ``run_id`` in the run log (its last lines are enough)."""
    before: dict[str, Any] = {}
    for line in runs_path.read_text().splitlines()[-10:]:
        record = json.loads(line)
        if record.get("run_id") == run_id:
            break
        before = record
    return before


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="The check after the daily run (D-090).")
    p.add_argument("--data", type=Path, default=Path("data"))
    p.add_argument("--now", default="", help="ISO time to judge at (default: now)")
    p.add_argument("--pages", action="store_true", help="read the monitor's own pages too")
    p.add_argument("--face", action="store_true", help="open every page a visitor can (D-094)")
    p.add_argument("--last-look", action="store_true", help="a refusal is a fault now (D-100)")
    p.add_argument("--wait", type=int, default=0, help="seconds to wait for the site")
    p.add_argument("--json", type=Path, default=None)
    p.add_argument("--out", type=Path, default=None)
    a = p.parse_args(argv)

    fixed = _parse(a.now) if a.now else None

    def clock() -> datetime:
        return fixed or datetime.now(UTC)

    status = json.loads((a.data / "status.json").read_text())
    feed = json.loads((a.data / "public" / "feed.json").read_text())
    previous = _previous(a.data / "runs.jsonl", str((status.get("last_run") or {}).get("run_id")))
    if a.pages:
        report = look(status, feed, previous, a.wait, clock)
    else:
        report = check(status, feed, previous, clock())
    if a.face:
        from pricemon.face import check_face  # it reads this module

        check_face(report, clock(), last_look=a.last_look)
    print(report.markdown())
    if a.out:
        a.out.write_text(report.markdown())
    if a.json:
        a.json.write_text(
            json.dumps(
                {
                    "verdict": report.verdict,
                    "day": report.day,
                    "run_id": report.run_id,
                    "marker": report.marker,
                    "reasons": report.reasons,
                    "again": report.again,
                },
                indent=1,
            )
        )
    return 1 if report.verdict == "RED" else 0


if __name__ == "__main__":
    sys.exit(main())
