"""Build the static dashboard into ``site/`` from the committed data.

    python -m pricemon.site --data data --stores config/stores.yml --out site

No JavaScript, no external requests: one HTML file with inline CSS, two
self-hosted font families (OFL): Plus Jakarta Sans (text, tabular numbers) and IBM
Plex Mono (run IDs), and the SteadyData icon set. The daily charts are plain HTML
and CSS bars with direct labels and their numbers in a table. Every number on the page is read from
``data/status.json``, ``data/runs.jsonl``, ``data/latest/snapshot.csv`` and
``data/changes/``.
"""

from __future__ import annotations

import argparse
import html
import json
import re
import shutil
from collections import defaultdict
from collections.abc import Collection
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from pricemon import HOME, NAME, __version__
from pricemon.dictionary import SNAPSHOT_FIELDS
from pricemon.display import Display, load_display
from pricemon.feed import daily
from pricemon.lineup import CLEAN_TITLE, LINEUP_FILE, clean_list_text, load_lineup
from pricemon.outputs import (
    GOOD_STATUSES,
    HELD_LABEL,
    build_status,
    covered_ids,
    held_days,
    held_label,
    parse_iso,
    published_counts,
    read_runs,
    recent_events,
    rows_split,
    snapshot_summary,
    store_summary,
)
from pricemon.schedule import COMPLETE_SHARE, run_place, slot_states
from pricemon.stores import CATEGORY_TITLES, Store, category_title

ASSETS = Path(__file__).parent / "site_assets"
EVENT_LABELS = {
    "price_down": "Price down",
    "price_up": "Price up",
    "discount_start": "Sale started",
    "discount_end": "Sale ended",
    "out_of_stock": "Sold out",
    "back_in_stock": "Back in stock",
    "new": "New",
    "removed": "Removed",
}
# good (#0E8A7D) = price drops, sales starting, back in stock; look (#D98E14) = price
# rises, sales ending, sold out. Colour is never the only cue: every mark has a label.
EVENT_TONE = {
    "price_down": "good",
    "price_up": "look",
    "discount_start": "good",
    "discount_end": "look",
    "out_of_stock": "look",
    "back_in_stock": "good",
    "new": "",
    "removed": "",
}
REPO_URL = "https://github.com/siddharthkumarx/ecommerce-price-monitor"
PAGE_URL = "https://monitor.steadydata.co/"
STEADYDATA_CONTACT = "https://steadydata.co/contact/"
STEADYDATA_PRICING = "https://steadydata.co/pricing/"
AUTHOR_LINKS = (("steadydata.co", "https://steadydata.co"),)

CSS = (ASSETS / "style.css").read_text(encoding="utf-8")
# The SteadyData mark, the same icon set as steadydata.co (site_assets/icons/ is copied
# from that site's repo, not edited here).
MARK = (
    '<svg viewBox="10 7 44 50" width="24" height="28" aria-hidden="true" focusable="false">'
    '<defs><linearGradient id="sdm" x1="49" x2="15" y1="12" y2="52" gradientUnits="userSpaceOnUse">'
    '<stop offset="0" stop-color="#1A9486"/><stop offset="1" stop-color="#5FE8D6"/></linearGradient>'
    '</defs><path fill="none" stroke="url(#sdm)" stroke-linejoin="round" stroke-width="8" '
    'd="M41 14H22l-6.5 6.5v5L22 32h20l6.5 6.5v5L42 50H23"/><path fill="#D98E14" '
    'fill-rule="evenodd" d="M40.4 14a6.6 6.6 0 1 0 13.2 0 6.6 6.6 0 1 0-13.2 0m4.1 0a2.5 2.5 0 1 1 '
    '5 0 2.5 2.5 0 1 1-5 0"/><path fill="#5FE8D6" fill-rule="evenodd" d="M10.4 50a6.6 6.6 0 1 0 '
    '13.2 0 6.6 6.6 0 1 0-13.2 0m4.1 0a2.5 2.5 0 1 1 5 0 2.5 2.5 0 1 1-5 0"/></svg>'
)
ICON_LINKS = (
    '<link rel="icon" href="favicon.ico" sizes="32x32">\n'
    '<link rel="icon" href="icon.svg" type="image/svg+xml">\n'
    '<link rel="apple-touch-icon" href="apple-touch-icon.png">\n'
    '<link rel="manifest" href="site.webmanifest">'
)


def esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def usd(cents: object) -> str:
    if cents in (None, ""):
        return ""
    return f"${int(str(cents)) / 100:,.2f}"


def pct(part: int, whole: int) -> str:
    if not whole:
        return "-"
    share = part / whole
    if 0 < share < 0.01:
        return "<1%"
    if 0.99 < share < 1:
        return ">99%"
    return f"{share:.0%}"


def day_label(date: str) -> str:
    """'2026-11-17' -> '17 Nov'."""
    return datetime.strptime(date, "%Y-%m-%d").strftime("%-d %b")


def when_label(ts: str) -> str:
    """'2026-11-20T15:30:59Z' -> '20 Nov 2026, 15:30 UTC'."""
    return parse_iso(ts).strftime("%-d %b %Y, %H:%M UTC")


# A label and its number stand side by side by their style alone: a search engine or an AI
# reader read "Prices live106,19699,160 read 31 Dec" (D-106). A space between them changes
# nothing on the screen. An empty mark (a dot, a swatch) has no word to keep apart.
_SIDE_BY_SIDE = re.compile(r"(?<=[^>])(</(?:span|b|i|a|label)>)(?=<(?!/|br|img)|[^\s<.,;:!?)%])")


def apart(html: str) -> str:
    return _SIDE_BY_SIDE.sub(r"\1 ", html)


def _kpi(label: str, value: str, sub: str = "", small: bool = False, wide: bool = False) -> str:
    cls = "value small" if small else "value"
    sub_html = f'<span class="sub">{esc(sub)}</span>' if sub else ""
    return (
        f'<li class="card kpi{" wide" if wide else ""}"><span class="label">{esc(label)}</span>'
        f'<span class="{cls}">{esc(value)}</span>{sub_html}</li>'
    )


def _kpi_lines(label: str, value: str, subs: list[str]) -> str:
    """A key figure with a small value and one line per sub text."""
    lines = "".join(f'<span class="sub">{esc(s)}</span>' for s in subs)
    return (
        f'<li class="card kpi wide"><span class="label">{esc(label)}</span>'
        f'<span class="value small">{esc(value)}</span>{lines}</li>'
    )


def _table(
    caption: str,
    head: list[tuple[str, bool]],
    rows: list[list[str]],
    label: str,
    kind: str = "",
    first: int = 0,
) -> str:
    """``kind`` says what a narrow screen does with the columns it has no room for (D-106):
    "wide" tells the reader to swipe, "stack" shows a row as a small card, "" fits.
    ``first``: the rows shown before "Show all" (0: every row)."""

    def th(h: str, num: bool) -> str:
        classes = " ".join(
            c for c in ("num" if num else "", "hide-sm" if h == "Category" else "") if c
        )
        return (
            f'<th scope="col" class="{classes}">{esc(h)}</th>'
            if classes
            else f'<th scope="col">{esc(h)}</th>'
        )

    ths = "".join(th(h, num) for h, num in head)
    body = "".join(
        ('<tr class="more">' if first and i >= first else "<tr>") + "".join(r) + "</tr>"
        for i, r in enumerate(rows)
    )
    return (
        f'<div class="{f"scroll {kind}".strip()}" role="region" aria-label="{esc(label)}" tabindex="0">'
        f'<table><caption><span class="cap">{esc(caption)}</span></caption><thead><tr>{ths}</tr></thead>'
        f"<tbody>{body}</tbody></table></div>"
    )


def show_all(tid: str, table: str, rows: int, first: int, what: str) -> str:
    """The table with its first rows and a "Show all" button (D-106): a checkbox and its
    label, no script, like the chart ranges. Every row is in the page's text."""
    if rows <= first:
        return table
    return (
        f'<div class="fold"><input class="sr-only" type="checkbox" id="{tid}">{table}'
        f'<label class="show-all" for="{tid}"><span class="few">Show all {rows:,} {esc(what)}</span>'
        f'<span class="all">Show the first {first} only</span></label></div>'
    )


def td(value: object, num: bool = False, cls: str = "") -> str:
    classes = " ".join(c for c in ("num" if num else "", cls) if c)
    return f'<td class="{classes}">{esc(value)}</td>' if classes else f"<td>{esc(value)}</td>"


def _prices_of(state: dict[str, Any], rows: int) -> str:
    """ " · prices of 3 Dec": when a store's shown prices were read (D-061); nothing for a
    store with no live row (never read, or back on the list and not read since)."""
    when = state.get("last_ok_at")
    return f" · prices of {parse_iso(when).strftime('%-d %b')}" if when and rows else ""


def _not_updated(state: dict[str, Any], rows: int) -> str:
    """A store the latest run did not update: "not updated · prices of 3 Dec", "held by a
    check · prices of 3 Dec". Never the run log's own word "failed": a buyer reads it as a
    broken service (D-095)."""
    if not rows and not state.get("last_ok_at"):
        return "new on the list · waits for its first read"  # never read yet (D-102)
    held = why_word(state) == "held by a check"
    return f"{'held by a check' if held else 'not updated'}{_prices_of(state, rows)}"


def tag(text: str, tone: str) -> str:
    return (
        f'<span class="tag"><span class="dot {tone}" aria-hidden="true"></span>{esc(text)}</span>'
    )


# The shared scale stops at the second-busiest day when the busiest is more than this
# many times higher; the busiest bar is then drawn cut, with its real number.
CAP_RATIO = 2.5
NO_RUN = "no run: nothing published"
HELD = "held: nothing published"


def scale(rows: list[dict[str, Any]], up_key: str, down_key: str) -> tuple[int, bool]:
    """The bars' shared scale and whether it is capped.

    Normally the busiest day (both halves together). When the busiest day is more than
    ``CAP_RATIO`` times the second-busiest, the scale is the second-busiest day, so one
    outlier (2 Dec 2026: 6,115 price rises) does not flatten every other day.
    """
    days = sorted((max(int(r[up_key]), int(r[down_key])) for r in rows), reverse=True)
    top = days[0] if days else 0
    if len(days) > 1 and days[1] > 0 and top > CAP_RATIO * days[1]:
        return days[1], True
    return max(top, 1), False


def axis_days(
    rows: list[dict[str, Any]], gaps: dict[str, str] | None = None
) -> list[dict[str, Any]]:
    """Every UTC date from the first daily row to the last day with a row or a gap: a
    day without a published run stays on the axis as an empty column, titled by
    ``gaps`` (else "no run")."""
    if not rows:
        return []
    by_date = {str(r["date"]): r for r in rows}
    first = str(rows[0]["date"])
    end = max([str(rows[-1]["date"]), *(d for d in gaps or {} if d >= first)])
    day = datetime.strptime(first, "%Y-%m-%d")
    last = datetime.strptime(end, "%Y-%m-%d")
    out: list[dict[str, Any]] = []
    while day <= last:
        key = day.strftime("%Y-%m-%d")
        out.append(by_date.get(key) or {"date": key, "gap": (gaps or {}).get(key, NO_RUN)})
        day += timedelta(days=1)
    return out


def coverage_text(r: dict[str, Any]) -> str:
    """ "N of M stores updated" for a day whose last run did not update every store."""
    published, total = int(r.get("stores_published") or 0), int(r.get("stores_total") or 0)
    return f"{published} of {total} stores updated" if total and published < total else ""


def in_part(r: dict[str, Any]) -> bool:
    """The day's last run updated under 90 % of its stores: the day was delivered in
    part, by the same rule as the slot count (D-065). A day with one store resting is
    complete, and its bars are not marked (grade review G-34)."""
    published, total = int(r.get("stores_published") or 0), int(r.get("stores_total") or 0)
    return bool(total) and published < COMPLETE_SHARE * total


IN_PART_NOTE = "Striped bars: days delivered in part (under 90 % of the stores updated)."


# The charts' ranges (D-084; the owner asked for Google-style ranges on 23 Nov 2026):
# (id, button text, days; 0 for every day). 1M is shown by default, with no script:
# three radio buttons and CSS choose the range.
RANGES: tuple[tuple[str, str, int], ...] = (("7d", "7D", 7), ("1m", "1M", 30), ("all", "All", 0))
DEFAULT_RANGE = "1m"

# The rows of the two long tables shown before "Show all" (D-106): the page was 19 phone
# screens long, and the way to a free sample stood under all of them.
STORES_FIRST = 20
PHONE_COLUMNS = 4  # a table with more columns does not fit 390 px
CHANGES_FIRST = 12


def _in_range(age: int, days: int) -> bool:
    return not days or age < days


def _out_classes(age: int) -> str:
    """The classes that hide a day outside the narrower ranges."""
    return "".join(f" x{rid}" for rid, _, n in RANGES if not _in_range(age, n))


def range_css() -> str:
    """The CSS that shows the checked range (no script): per range, the days outside
    it are hidden, the bars take that range's height and only that range's labels,
    cut marks and notes are shown."""
    out = []
    for rid, _, _ in RANGES:
        on = f"#r-{rid}:checked~.charts"
        out += [
            f"{on} .col{{--h:var(--h{rid})}}",
            f"{on} .x{rid}{{display:none}}",
            f"{on} .val:not(.l{rid}){{display:none}}",
            f"{on} .val.s{rid}{{left:0;transform:none}}",
            f"{on} .val.e{rid}{{left:auto;right:0;transform:none}}",
            f"{on} .val.l{rid}{{--t:var(--t{rid})}}",
            f'{on} .bar.c{rid}::after{{content:""}}',
            f"{on} .rn:not(.o{rid}){{display:none}}",
            f"#r-{rid}:checked~.range-bar label[for=r-{rid}]{{background:var(--accent);"
            "color:#FFFFFF;border-color:var(--accent)}",
            f"#r-{rid}:focus-visible~.range-bar label[for=r-{rid}]{{outline:2px solid "
            "var(--accent);outline-offset:2px}",
        ]
    return "".join(out)


# The bar labels' room (D-095), in CSS pixels: the narrowest plot the page draws (a phone
# of 320 px), a bar's full height, a label's line, and how far above its own bar a number
# still reads as that bar's.
PLOT_PX = 258.0
BAR_PX = 96.0
LABEL_LINE_PX = 14.0
LABEL_LIFT_PX = 6.0


def _label_px(value: int) -> float:
    """The drawn width of a bar's number (.75rem, bold): a little more than measured."""
    text = f"{value:,}"
    return 7.4 * sum(c.isdigit() for c in text) + 4.0 * text.count(",")


def _label_span(pos: int, n: int, value: int) -> tuple[float, float]:
    """Where the number of column ``pos`` of ``n`` stands, left to right: over the middle
    of its bar, or flush with it in the two first and the two last columns."""
    col, width = PLOT_PX / n, _label_px(value)
    if pos < 2:
        return pos * col, pos * col + width
    if pos > n - 3:
        return (pos + 1) * col - width, (pos + 1) * col
    return (pos + 0.5) * col - width / 2, (pos + 0.5) * col + width / 2


def _label_top(span: tuple[float, float], heights: list[float]) -> float:
    """The height (% of the plot) a number must stand on: the tallest bar under it. A
    number is wider than its bar, so it can reach over the days beside it."""
    col = PLOT_PX / len(heights)
    under = [
        h for j, h in enumerate(heights) if (j + 1) * col > span[0] + 1 and j * col < span[1] - 1
    ]
    return max(under, default=0.0)


def _half(
    days: list[dict[str, Any]],
    key: str,
    label: str,
    tone: str,
    tops: dict[str, float],
    direction: str,
) -> str:
    """One side of a diverging bar chart, with its direct series label and value labels.

    ``days`` is the full axis (``axis_days``): an empty column for a day with nothing
    published. Each range (``RANGES``) has its own scale (``tops``) and its own labelled
    bars: its busiest day, its last day when 3 or more days after, and every bar above
    its scale, drawn full height with a break mark. A number stands clear of every bar
    under it (``_label_top``). The last day's number is left out where it would stand on
    another day's bar or number: the sentence above the chart says it (D-095). A labelled
    bar carries its text for screen readers and crawlers ("2 Dec: 6,115 price rises"). A day delivered in part
    is striped (``in_part``).
    """
    values = [None if "gap" in r else int(r[key]) for r in days]
    n = len(values)
    ages = [n - 1 - i for i in range(n)]
    labelled: dict[str, set[int]] = {}
    label_tops: dict[int, dict[str, float]] = {}
    edges: dict[int, list[str]] = {}

    def height(v: int | None, top: float) -> float:
        return 0.0 if not v or not top else 100.0 if v > top else 100 * v / top

    for rid, _, span in RANGES:
        shown = [i for i in range(n) if _in_range(ages[i], span)]
        real = [i for i in shown if values[i] is not None]
        top = tops[rid]
        peak = max(real, key=lambda i: (values[i] or 0, i)) if real else -1
        marks = {peak} if real and values[peak] else set()
        if real and values[real[-1]] and (real[-1] - peak) >= 3:
            marks.add(real[-1])
        marks |= {i for i in real if (values[i] or 0) > top}
        bars = [height(values[i], top) for i in shown]
        spans = {i: _label_span(shown.index(i), len(shown), values[i] or 0) for i in marks}
        stands = {i: _label_top(spans[i], bars) for i in marks}
        newest = real[-1] if real else -1
        if newest in marks - {peak}:
            lift = stands[newest] - height(values[newest], top)
            touches = any(
                spans[i][1] > spans[newest][0]
                and abs(stands[i] - stands[newest]) * BAR_PX / 100 < LABEL_LINE_PX
                for i in marks - {newest}
            )
            if touches or lift * BAR_PX / 100 > LABEL_LIFT_PX:
                marks.discard(newest)
        for i in marks:
            label_tops.setdefault(i, {})[rid] = stands[i]
        labelled[rid] = marks
        for i in marks:
            pos = shown.index(i)
            if pos < 2:
                edges.setdefault(i, []).append(f"s{rid}")
            elif pos > len(shown) - 3:
                edges.setdefault(i, []).append(f"e{rid}")
    cols = []
    for i, (r, v) in enumerate(zip(days, values, strict=True)):
        out = _out_classes(ages[i])
        if v is None:
            title = f"{day_label(r['date'])}: {r['gap']}"
            # A held day is never an empty slot (D-087): its column is drawn hatched,
            # titled with the last good data's date and the next run.
            kind = " held" if str(r["gap"]).startswith(HELD_LABEL) else " empty"
            cols.append(
                f'<span class="col{kind}{out}" style="--i:{i}" title="{esc(title)}" '
                'aria-hidden="true"></span>'
            )
            continue
        heights = ";".join(f"--h{rid}:{height(v, tops[rid]):.1f}%" for rid, _, _ in RANGES)
        cuts = "".join(f" c{rid}" for rid, _, _ in RANGES if v > tops[rid])
        text = f"{day_label(r['date'])}: {v:,} {label.lower()}"
        title = text
        part = in_part(r)
        if coverage_text(r):
            title += f"; {coverage_text(r)}" + (", delivered in part" if part else "")
        if cuts:
            title += "; bar cut where the scale stops"
        on = [rid for rid, _, _ in RANGES if i in labelled[rid]]
        val = ""
        if on:
            classes = " ".join([*(f"l{rid}" for rid in on), *edges.get(i, [])])
            # The day and the series are said in words to screen readers and crawlers;
            # the number alone is drawn (grade review: the page text read "↑6,115215").
            stand = ";".join(f"--t{rid}:{label_tops[i][rid]:.1f}%" for rid in on)
            val = (
                f'<span class="val {classes}" style="{stand}"><span class="sr-only">'
                f"{esc(day_label(r['date']))}: </span>{v:,}"
                f'<span class="sr-only"> {esc(label.lower())}</span></span>'
            )
        cls = f"bar {tone}{' nz' if v else ''}{cuts}{' part' if part else ''}"
        hidden = "" if on else ' aria-hidden="true"'
        cols.append(
            f'<span class="col{out}" style="--i:{i};{heights}" title="{esc(title)}"{hidden}>'
            f'<span class="{cls}"></span>{val}</span>'
        )
    arrow = "↑" if direction == "up" else "↓"
    series = (
        f'<span class="series"><span class="swatch {tone}" aria-hidden="true"></span>'
        f'{esc(label)} <span aria-hidden="true">{arrow}</span></span>'
    )
    # Whitespace between the columns (not drawn in a flex row) keeps their words apart in
    # the page's text: "... price rises 8 Dec: ...", never "rises8 Dec".
    return f'<div class="half {direction}">{series} {" ".join(cols)} </div>'


def steps(days: list[dict[str, Any]]) -> list[tuple[int, str]]:
    """(axis index, "<day>: <n>", under the heading "Stores on the list") wherever the list
    of a day's last run changed, up or down: the "of N stores" of that run's headline
    (its stores_total), not the stores it could read (D-105)."""
    out: list[tuple[int, str]] = []
    prev = 0
    for i, r in enumerate(days):
        if "gap" in r:
            continue
        total = int(r.get("stores_total") or 0)
        if prev and total and total != prev:
            out.append((i, f"{day_label(r['date'])}: {total}"))
        prev = total or prev
    return out


def rise_rule(rows: list[dict[str, Any]]) -> str:
    """The website's rule line under the price chart: on the day with the most price
    rises, when at least half as many sales ended, both counts; else nothing."""
    if not rows:
        return ""
    day = max(rows, key=lambda r: (int(r["price_up"]), r["date"]))
    up, ended = int(day["price_up"]), int(day["discount_end"])
    if not up or 2 * ended < up:
        return ""
    return f"{day_label(day['date'])}: {ended:,} sales ended and {up:,} prices rose."


def range_controls() -> str:
    """The 7D / 1M / All buttons: radio inputs (first, so CSS can follow them) and their
    labels. 1M is checked in the HTML, so it shows with no script."""
    inputs = "".join(
        f'<input class="sr-only" type="radio" name="range" id="r-{rid}" value="{rid}"'
        f"{' checked' if rid == DEFAULT_RANGE else ''}>"
        for rid, _, _ in RANGES
    )
    labels = "".join(f'<label for="r-{rid}">{esc(text)}</label>' for rid, text, _ in RANGES)
    return (
        f'{inputs}<div class="range-bar" role="group" aria-label="Chart range">'
        f'<span class="muted">Range</span>{labels}</div>'
    )


def chart(
    cid: str,
    title: str,
    rows: list[dict[str, Any]],
    up: tuple[str, str, str],
    down: tuple[str, str, str],
    gaps: dict[str, str] | None = None,
    rule: str = "",
) -> str:
    """A diverging daily bar chart (HTML and CSS, no script) with its numbers as a table.

    ``up`` and ``down`` are (key, label, tone). Both halves share one scale per range
    (``scale`` over the range's days). ``gaps`` titles the days with nothing published
    (``axis_days``); ``rule`` is a line shown under the plot. The stores each day read
    are listed under the plot where they changed, as text in the flow of the page, so
    their labels never overlap. The numbers table holds the published days only.
    """
    if not rows:
        return (
            f'<figure class="card chart" aria-labelledby="{cid}-h"><h3 id="{cid}-h">'
            f'{esc(title)}</h3><p class="takeaway">Shown from the second run on: the first run '
            "is the starting point.</p></figure>"
        )
    days = axis_days(rows, gaps)
    n = len(days)
    last_day = datetime.strptime(str(days[-1]["date"]), "%Y-%m-%d")

    def age(r: dict[str, Any]) -> int:
        return (last_day - datetime.strptime(str(r["date"]), "%Y-%m-%d")).days

    tops: dict[str, float] = {}
    notes: dict[str, str] = {}
    for rid, _, span in RANGES:
        some = [r for r in rows if _in_range(age(r), span)] or rows[-1:]
        top, capped = scale(some, up[0], down[0])
        tops[rid] = top
        if capped:
            notes[rid] = (
                f"The scale stops at {top:,}: a taller day is drawn cut, with its real number."
            )
    last = rows[-1]

    def busiest(key: str) -> dict[str, Any]:
        return max(rows, key=lambda r: (int(r[key]), r["date"]))

    b_up, b_down = busiest(up[0]), busiest(down[0])
    takeaway = (
        f"{esc(day_label(last['date']))}: <b>{int(last[up[0]]):,} {esc(up[1].lower())}</b>, "
        f"<b>{int(last[down[0]]):,} {esc(down[1].lower())}</b>. Most in one day: "
        f"{int(b_up[up[0]]):,} {esc(up[1].lower())} ({esc(day_label(b_up['date']))}), "
        f"{int(b_down[down[0]]):,} {esc(down[1].lower())} ({esc(day_label(b_down['date']))})."
    )
    # A partial day is said, not hidden: its counts hold only the stores updated that
    # day (D-065).
    if int(last.get("stores_published") or 0) < int(last.get("stores_total") or 0):
        takeaway += (
            f" The last run of {esc(day_label(last['date']))} updated "
            f"{int(last['stores_published'])} of {int(last['stores_total'])} stores."
        )
    newest = days[-1]
    if "gap" in newest and str(newest["gap"]).startswith(HELD_LABEL):
        takeaway += f" {esc(day_label(newest['date']))}: {esc(str(newest['gap']))}."
    # One span per distinct note, shown with the ranges it belongs to.
    by_text: dict[str, list[str]] = {}
    for rid, text in notes.items():
        by_text.setdefault(text, []).append(rid)
    for text, rids in by_text.items():
        takeaway += f' <span class="rn {" ".join(f"o{r}" for r in rids)}">{esc(text)}</span>'
    xlabels = "".join(
        f'<div class="xlabels rn o{rid}" aria-hidden="true">'
        f"<span>{esc(day_label(str(next(r for r in days if _in_range(age(r), span))['date'])))}"
        f"</span><span>{esc(day_label(str(days[-1]['date'])))}</span></div>"
        for rid, _, span in RANGES
    )
    marks = steps(days)
    step_list = (
        '<div class="steps"><b>Stores on the list:</b><ul>'
        + "".join(
            f'<li class="{_out_classes(n - 1 - i).strip()}">{esc(text)}</li>'
            if _out_classes(n - 1 - i)
            else f"<li>{esc(text)}</li>"
            for i, text in marks
        )
        + "</ul></div>"
        if marks
        else ""
    )

    def shown_in(ages_of: list[int]) -> str:
        """The range classes of a note about these days: shown with a range that holds
        one of them."""
        return " ".join(
            f"o{rid}" for rid, _, span in RANGES if any(_in_range(a, span) for a in ages_of)
        )

    rule_line = ""
    if rule:
        rule_day = max(rows, key=lambda r: (int(r["price_up"]), r["date"]))
        rule_line = f'<p class="rule rn {shown_in([age(rule_day)])}">{esc(rule)}</p>'
    part_days = [age(r) for r in rows if in_part(r)]
    if part_days:
        rule_line += f'<p class="rule muted rn {shown_in(part_days)}">{esc(IN_PART_NOTE)}</p>'

    def coverage(r: dict[str, Any]) -> str:
        total = int(r.get("stores_total") or 0)
        return f"{int(r.get('stores_published') or 0)}/{total}" if total else "-"

    # Held days are listed too (D-087), with their label in place of numbers.
    table_rows = [
        [
            td(day_label(r["date"])),
            td(f"{int(r[up[0]]):,}", num=True),
            td(f"{int(r[down[0]]):,}", num=True),
            td(coverage(r), num=True),
        ]
        if "gap" not in r
        else [
            td(day_label(r["date"])),
            td("-", num=True),
            td("-", num=True),
            td(str(r["gap"]), cls="held-cell"),
        ]
        for r in reversed(days)
        if "gap" not in r or str(r["gap"]).startswith(HELD_LABEL)
    ]
    numbers = _table(
        f"{title}, newest first. Stores updated: by the day's last run.",
        [("Day (UTC)", False), (up[1], True), (down[1], True), ("Stores updated", True)],
        table_rows,
        f"{title}: numbers by day",
    )
    return (
        f'<figure class="card chart" aria-labelledby="{cid}-h">'
        f'<h3 id="{cid}-h">{esc(title)}</h3><p class="takeaway">{takeaway}</p>'
        f'<div class="plot">{_half(days, up[0], up[1], up[2], tops, "up")}<div class="axis"></div>'
        f"{_half(days, down[0], down[1], down[2], tops, 'down')}</div>"
        f"{xlabels}{step_list}{rule_line}"
        f"<details><summary>Numbers by day</summary>{numbers}</details></figure>"
    )


def method_numbers(run: dict[str, Any] | None) -> str:
    """What the latest published run's checks did, for the method note: from the run
    record only, never a claim a run has not proven (grade review G-03)."""
    if not run:
        return ""
    s = store_summary(run)
    shown, reused = s["usd_stores"], s["usd_reused"]
    js_reused = (
        f", {s['js_reused']} {'store' if s['js_reused'] == 1 else 'stores'} on a match "
        "from the last 7 days"
        if s["js_reused"]
        else ""
    )
    return (
        f" Latest published run: {s['js_match']} of {s['js_checked']} checked products "
        f"matched{js_reused}; {shown} {'store' if shown == 1 else 'stores'} showed US dollars "
        f"on a product page, {reused} more used a proof from the last 7 days."
    )


def last_run_coverage(
    runs: list[dict[str, Any]], rows: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """The daily rows with each day's stores updated taken from the day's LAST good run.

    ``feed.daily`` adds a day's good runs up. A day whose runs read two store lists
    (27 Nov 2026: 7 stores, then 71) then showed more stores updated than listed
    ("72/71"); the dashboard shows the day's last run instead. The change counts stay
    the day's sum: each run's changes are different changes.
    """
    last: dict[str, dict[str, Any]] = {}
    for r in runs:
        if r.get("status") in GOOD_STATUSES:
            last[str(r["started_at"])[:10]] = r
    out = []
    for row in rows:
        run = last.get(str(row["date"]))
        if run is None:
            out.append(row)
            continue
        out.append(
            {
                **row,
                "stores_published": published_counts(run)["stores_published"],
                "stores_total": int(run.get("stores_total") or 0),
            }
        )
    return out


# The order the reasons are said in, when their counts are equal: the store's own
# answers first, then the checks, then the states that last more than a day.
WHY_ORDER = (
    "rate-limited",
    "blocked",
    "served from another address",
    "dollars not proven",
    "could not be read",
    "failed",
    "not reached by the run",
    "held by a check",
    "resting",
    "quarantined",
    "moved",
    "benched",
)


# The words a visitor reads for a reason (D-095): "rate-limited" and "failed" are the run
# log's words. A 429 is the store's server asking for fewer requests, and it is obeyed.
READER_WORDS = {
    "rate-limited": "asked us to slow down",
    "failed": "not updated",
    "blocked": "blocked us",
}
# A run's status in a visitor's words: the run log's "crashed" reads as a broken service.
STATUS_WORDS = {"crashed": "not finished"}
# An answer that was no catalog, or no answer: such a store was really not read.
UNREAD = re.compile(r"\bhttp \d{3}\b|network error|http error|not a catalog|unreachable")


def why_word(entry: dict[str, Any]) -> str:
    """A store the run did not publish, in plain words for buyers (D-084)."""
    status, reason = str(entry.get("status") or ""), str(entry.get("reason") or "").lower()
    if status in ("held", "mismatch", "excluded"):
        return "held by a check"  # read, but a check did not pass
    if "no second-source check" in reason:
        # Read, but its second source was not there, or asked us to slow down: the README
        # and the feed do not count that as the store's catalog refused either (D-100).
        return "held by a check"
    if status in ("resting", "quarantined", "moved", "benched"):
        return status
    if "run halted" in reason or "runner was refused" in reason or "time budget" in reason:
        return "not reached by the run"
    # Before the 429: a block page can come with that code (31 Dec 2026).
    if "block" in reason or "challenge" in reason:
        return "blocked"
    if "currency" in reason:
        return "dollars not proven"
    if "429" in reason or "rate-limited" in reason or "rate limit" in reason:
        return "rate-limited"
    if "host outside config" in reason:
        return "served from another address"
    return "could not be read" if UNREAD.search(reason) else "failed"


def why_counts(run: dict[str, Any]) -> list[tuple[str, int]]:
    """Why the run's stores that were not published were not, counted, most first."""
    counts: dict[str, int] = defaultdict(int)
    for entry in run.get("stores_not_updated") or []:
        counts[why_word(entry)] += 1
    resting = run.get("stores_resting")
    if isinstance(resting, list):
        counts["resting"] += sum(
            1
            for r in resting
            if r.get("store_id")
            not in {e.get("store_id") for e in run.get("stores_not_updated") or []}
        )
    elif isinstance(resting, int) and not counts.get("resting"):
        counts["resting"] += resting
    order = {w: i for i, w in enumerate(WHY_ORDER)}
    return sorted(
        ((k, v) for k, v in counts.items() if v),
        key=lambda kv: (-kv[1], order.get(kv[0], len(order)), kv[0]),
    )


def real_changes(run: dict[str, Any] | None) -> dict[str, int]:
    """The run's changes by kind, without the first rows of the stores that joined in it:
    those are a starting point, not new products (the README and the feed say so too)."""
    counts = {k: int(v or 0) for k, v in ((run or {}).get("events") or {}).items()}
    if "new" in counts:
        counts["new"] = max(0, counts["new"] - int((run or {}).get("baseline_rows") or 0))
    return counts


def joined_text(run: dict[str, Any] | None) -> str:
    """ "3 stores joined in this run: their 1,781 product options are a starting point,
    not changes": "" when none joined."""
    n = len((run or {}).get("stores_added") or [])
    rows = int((run or {}).get("baseline_rows") or 0)
    if not n or not rows:
        return ""
    who = "1 store joined in this run: its" if n == 1 else f"{n} stores joined in this run: their"
    what = "1 product option is" if rows == 1 else f"{rows:,} product options are"
    return f"{who} {what} a starting point, not {'a change' if rows == 1 else 'changes'}"


def run_headline(run: dict[str, Any]) -> str:
    """ "150 of 152 stores (1 asked us to slow down, 1 held by a check)": the stores a run
    published of the stores it read, and why the others were not published."""
    total = int(run.get("stores_total") or 0)
    published = int(run.get("stores_published") or published_counts(run)["stores_published"])
    text = f"{published} of {total} stores"
    why = why_counts(run)
    if why and published < total:
        text += " (" + ", ".join(f"{n} {READER_WORDS.get(w, w)}" for w, n in why) + ")"
    return text


def _others_kept(run: dict[str, Any], live: Collection[str]) -> str:
    """ ". The other 2 show their last good prices, each with its date": what the stores
    show that the run did not publish. Said only of a store with live rows (``live``: the
    stores in the snapshot) whose day is known; a store that no run has read yet is said to
    be new (D-105), and one that has no live row any more is not spoken of."""
    left = int(run.get("stores_total") or 0) - int(
        run.get("stores_published") or published_counts(run)["stores_published"]
    )
    # The run log lists the resting stores; ``status.json`` counts them and lists them
    # under "resting".
    resting = run.get("stores_resting")
    if not isinstance(resting, list):
        resting = run.get("resting") or []
    entries = [*(run.get("stores_not_updated") or []), *resting]
    kept = len({str(e.get("store_id")) for e in entries if e.get("last_ok_at")} & set(live))
    # A record that does not say when its stores were last read (before 6 Dec) names none.
    unread = {str(e.get("store_id")) for e in entries if e.get("last_ok_at", "?") is None}
    new = len(unread - set(live))
    if left < 1:
        return ""
    text = ""
    if kept == left == 1:
        text = ". The other one shows its last good prices, with their date"
    elif kept == left and not stopped_early(run):
        text = f". The other {left:,} show their last good prices, each with its date"
    elif kept == 1:
        text = ". 1 other shows its last good prices, with their date"
    elif kept:
        text = f". {kept:,} others show their last good prices, each with its date"
    if new:
        text += f". {new:,} new " + (
            "store waits for its first read" if new == 1 else "stores wait for their first read"
        )
    return f"{text}." if text else ""


def stopped_early(run: dict[str, Any]) -> bool:
    """A run that published, but stopped before it had read most of its stores (D-102):
    some stores were not reached and the day is one "in part" (D-065)."""
    published = int(run.get("stores_published") or published_counts(run)["stores_published"])
    return (
        run.get("status") in GOOD_STATUSES
        and published < COMPLETE_SHARE * int(run.get("stores_total") or 0)
        and dict(why_counts(run)).get("not reached by the run", 0) > 0
    )


def second_run_text(run: dict[str, Any] | None) -> str:
    """ "a second run is planned for about 07:53 UTC the same day": only for a run whose
    record says that it is run once more (D-087); its time is that record's."""
    nxt = (run or {}).get("next_run") or {}
    if nxt.get("why") != "retry" or not nxt.get("at"):
        return ""
    return f"a second run is planned for about {parse_iso(nxt['at']):%H:%M} UTC the same day"


def _sentence(text: str) -> str:
    return f" {text[0].upper()}{text[1:]}." if text else ""


def _stopped_text(run: dict[str, Any], live: Collection[str], second: str) -> str:
    """The status line of a run that stopped early (D-102): what is live comes first
    (D-105), then how old it is and what comes next, not only a small number."""
    total = int(run.get("stores_total") or 0)
    published = int(run.get("stores_published") or published_counts(run)["stores_published"])
    head = f"Live prices from {len(set(live)):,} of {total:,} stores. " if live else ""
    text = f"The run of {when_label(run['started_at'])} stopped early, after {published} stores"
    return f"{head}{text}{_others_kept(run, live) or '.'}{_sentence(second)}"


def run_card(run: dict[str, Any]) -> str:
    """The latest run's card: "153 of 158 stores published · 1 resting · 53.7 min". A word
    before it only when the day is not a complete one (D-065): "partial" beside "Last 7
    days: 7 of 7" said two things of one run (D-105)."""
    # Stores this run published: 0 for a held run (D-061, D-065).
    published, total = int(run.get("stores_published") or 0), int(run.get("stores_total") or 0)
    status = str(run.get("status") or "")
    word = ""
    if stopped_early(run):
        word = "stopped early · "
    elif status not in GOOD_STATUSES:
        word = f"{STATUS_WORDS.get(status, status)} · "
    elif published < COMPLETE_SHARE * total:
        word = f"{status} · "
    resting = int(run.get("stores_resting") or 0)
    return (
        f"{word}{published} of {total} stores published"
        + (f" · {resting} resting" if resting else "")
        + f" · {(run.get('duration_s') or 0) / 60:.1f} min"
    )


def pill_text(
    last: dict[str, Any],
    last_good: dict[str, Any] | None,
    live: Collection[str] = (),
    second: str = "",
) -> str:
    """The status line in plain words (D-084, D-095): "Prices updated 12 Dec 2026, 06:17 UTC:
    150 of 152 stores (1 asked us to slow down, 1 held by a check). The other 2 show their
    last good prices, each with its date.". ``live``: the stores with live rows; ``second``:
    the words of ``second_run_text``, for a run that stopped early (D-102)."""
    when = when_label(last["started_at"])
    if stopped_early(last):
        return _stopped_text(last, live, second)
    if last.get("status") in GOOD_STATUSES:
        return f"Prices updated {when}: {run_headline(last)}{_others_kept(last, live)}"
    if last.get("status") == "held":
        # A held run (D-087): the label, from the run records only.
        return str(last.get("held_label") or held_label(last, last_good))
    kept = f"The prices of {when_label(last_good['started_at'])} stay live. " if last_good else ""
    return f"{kept}The run of {when} did not finish and published nothing.{_sentence(second)}"


def last_days_complete(runs: list[dict[str, Any]], now: datetime, n: int = 7) -> tuple[int, int]:
    """(days delivered complete, days counted) over the last ``n`` UTC days that had a
    due slot: a day is complete when one of its slots published 90 % of the stores or
    more (D-065). Pending slots are not counted yet."""
    states = [s for s in slot_states(runs, now) if s.state != "pending"]
    if not states:
        return 0, 0
    newest = max(s.slot for s in states).date()
    first = min(s.slot for s in states).date()
    window = [newest - timedelta(days=k) for k in range(n)]
    window = [d for d in window if d >= first]
    done = {s.slot.date() for s in states if s.complete}
    return sum(1 for d in window if d in done), len(window)


def on_time_line(schedule: dict[str, Any], runs: list[dict[str, Any]], now: datetime) -> str:
    """ "27 of 27 scheduled runs on time since 22 Nov (4 a day on 26-27 Nov)", from the
    schedule accounting (INC-009, D-057); days with more than one slot are said."""
    since, counts = schedule.get("on_time_since"), schedule.get("since") or {}
    if not since or not counts.get("slots"):
        return "On time: counted from the next run"
    start = parse_iso(str(since))
    per_day: dict[Any, int] = defaultdict(int)
    for s in slot_states(runs, now):
        if s.slot >= start and s.state != "pending":
            per_day[s.slot.date()] += 1
    groups: list[tuple[int, Any, Any]] = []
    for d in sorted(per_day):
        k = per_day[d]
        if k < 2:
            continue
        if groups and groups[-1][0] == k and (d - groups[-1][2]).days == 1:
            groups[-1] = (k, groups[-1][1], d)
        else:
            groups.append((k, d, d))

    def span(a: Any, b: Any) -> str:
        if a == b:
            return f"{a.day} {a:%b}"
        if a.month == b.month:
            return f"{a.day}-{b.day} {b:%b}"
        return f"{a.day} {a:%b}-{b.day} {b:%b}"

    extra = (
        " (" + "; ".join(f"{k} a day on {span(a, b)}" for k, a, b in groups) + ")" if groups else ""
    )
    word = "run" if counts["slots"] == 1 else "runs"
    return (
        f"{counts['on_time']} of {counts['slots']} scheduled {word} on time since "
        f"{start.day} {start:%b}{extra}"
    )


def newest_change_file(data: Path) -> Path | None:
    """The newest day's change log (``data/changes/YYYY/YYYY-MM-DD.csv``)."""
    files = sorted((data / "changes").glob("*/*.csv"))
    return files[-1] if files else None


def recent_rows(
    events: list[dict[str, str]], listed: set[str], per_store: int = 3, total: int = 60
) -> list[list[dict[str, str]]]:
    """The newest changes of stores on today's list, one group per option and run, at
    most ``per_store`` groups per store and ``total`` in all, newest first (D-084)."""
    grouped: dict[tuple[str, str, str], list[dict[str, str]]] = {}
    for e in events:
        if e["store_id"] in listed:
            grouped.setdefault((e["observed_at"], e["store_id"], e["variant_id"]), []).append(e)
    ordered = sorted(grouped.items(), key=lambda kv: kv[0][0], reverse=True)
    seen: dict[str, int] = defaultdict(int)
    out: list[list[dict[str, str]]] = []
    for (_, store, _), group in ordered:
        if seen[store] >= per_store:
            continue
        seen[store] += 1
        out.append(group)
        if len(out) >= total:
            break
    return out


def render(data: Path, stores: list[Store], now: datetime, display: Display | None = None) -> str:
    display = display or Display(stores)
    runs = read_runs(data)
    status = build_status(runs, now)
    schedule = status.get("schedule") or {}
    ids = {s.id for s in stores}
    # Monitored stores only: a retired store's rows are not live prices.
    summary = {
        s["store_id"]: s
        for s in snapshot_summary(data / "latest" / "snapshot.csv")
        if s["store_id"] in ids
    }
    events = recent_events(data)
    last = status["last_run"]
    good_runs = [r for r in runs if r["status"] in ("ok", "partial")]
    last_good = good_runs[-1] if good_runs else None
    # The latest run published nothing (held or crashed): the store tags are those of the
    # last published run, and the table says so (D-065).
    unpublished = runs[-1]["status"] if runs and last_good and runs[-1] is not last_good else ""
    per_day = last_run_coverage(runs, [r for r in daily(runs) if not r.get("held")])
    # A day whose runs published nothing stays on the charts' axis; a held day (1 Dec
    # 2026) is labelled with the last good data's date and the next run (D-087).
    gaps = {str(r["started_at"])[:10]: NO_RUN for r in runs if r.get("status") not in GOOD_STATUSES}
    gaps.update({d: h["label"] for d, h in held_days(runs).items()})

    variants = sum(int(s["variants"]) for s in summary.values())
    in_stock = sum(int(s["in_stock"]) for s in summary.values())
    discounted = sum(int(s["discounted"]) for s in summary.values())

    second = second_run_text(runs[-1]) if runs else ""
    if last:
        tone = "good" if last["status"] == "ok" else "look"
        pill = f'<span class="dot {tone}" aria-hidden="true"></span>{esc(pill_text(last, last_good, set(summary), second))}'
    else:
        pill = '<span class="dot" aria-hidden="true"></span>No runs yet'

    first_run = status.get("first_run")
    week = last_days_complete(runs, now)
    slots_n = int(schedule.get("slots", 0))
    partial_n = int(schedule.get("partial") or 0)
    # The slots that delivered nothing are said too: complete + in part + held + missed
    # is every due slot (grade review G-34).
    held_n, missed_n = int(schedule.get("held") or 0), int(schedule.get("missed") or 0)
    # Live prices: those the last published run read itself, and those kept from earlier
    # runs for the stores it did not update (D-065).
    split = rows_split({**last_good, "rows_live": variants}) if last_good else None
    good_day = parse_iso(last_good["started_at"]).strftime("%-d %b") if last_good else ""
    if split is None:
        live_sub = f"product options in {len(stores)} stores"
    elif split["rows_carried"]:
        live_sub = (
            f"{split['rows_published']:,} read {good_day} · "
            f"{split['rows_carried']:,} kept from earlier runs"
        )
    else:
        live_sub = f"product options in {len(stores)} stores, all read {good_day}"
    kpis = "".join(
        [
            # The live prices lead, their age stands in the status line above (D-105).
            _kpi("Prices live", f"{variants:,}", live_sub, wide=True),
            _kpi("In stock", pct(in_stock, variants), f"{in_stock:,} of {variants:,}"),
            _kpi("On sale", pct(discounted, variants), "below their “was” price"),
            _kpi(
                "Latest run",
                when_label(last["started_at"]) if last else "none yet",
                run_card(last) if last else "",
                small=True,
            ),
            _kpi(
                "Days running",
                str(status["days_running"]),
                f"since {parse_iso(first_run).strftime('%-d %b %Y')}" if first_run else "",
            ),
            # Complete: 90 % or more of the stores updated; a half run is "in part" (D-065).
            # The last 7 days lead; the count since the first run follows (D-084).
            _kpi_lines(
                "Daily runs complete",
                "Last 7 days: {} of {}".format(*week) if week[1] else "-",
                [
                    f"All time: {schedule.get('delivered_complete', 0)} of {slots_n} updated "
                    "90 % of the stores or more"
                    + (f" · {partial_n} more in part" if partial_n else "")
                    + (f" · {held_n} held" if held_n else "")
                    + (f" · {missed_n} missed" if missed_n else ""),
                    on_time_line(schedule, runs, now),
                ]
                if slots_n
                else [],
            ),
        ]
    )

    counts = real_changes(last_good)
    event_items = "".join(
        f'<li><span class="name"><span class="mark {EVENT_TONE[k] if counts.get(k) else ""}" '
        f'aria-hidden="true"></span>{esc(EVENT_LABELS[k])}</span>'
        f"<b>{int(counts.get(k, 0)):,}</b></li>"
        for k in EVENT_LABELS
    )
    # The latest run's changes, with its date and its stores; when the newest run was
    # held, the newest run that published, named as such (D-084).
    if not last_good:
        changes_title, changes_lede = "Changes in the latest run", "No run published yet."
    elif unpublished == "held":
        changes_title = "Changes in the latest published run"
        reasons = "; ".join(str(r) for r in last.get("hold_reasons") or [])
        changes_lede = (
            f"{when_label(last_good['started_at'])} · {run_headline(last_good)}. The newest "
            f"run, {when_label(runs[-1]['started_at'])}, was held for a check"
            + (f" ({reasons})" if reasons else "")
            + ": the last good data stays live. "
            + str(last.get("held_label") or held_label(runs[-1], last_good))
            + "."
        )
    elif unpublished:
        changes_title = "Changes in the latest published run"
        changes_lede = (
            f"{when_label(last_good['started_at'])} · {run_headline(last_good)}. The newest "
            f"run, {when_label(runs[-1]['started_at'])}, did not finish and published nothing."
        )
    else:
        changes_title = "Changes in the latest run"
        changes_lede = f"{when_label(last_good['started_at'])} · {run_headline(last_good)}"
    if last_good and (joined := joined_text(last_good)):
        changes_lede = f"{changes_lede.rstrip('.')}. {joined}."
    if last_good:
        # The charts add a day's runs up; this list is one run's (D-105).
        same_day = sum(r["started_at"][:10] == last_good["started_at"][:10] for r in good_runs)
        if same_day > 1:
            changes_lede = (
                f"{changes_lede.rstrip('.')}. The charts above count the {same_day} runs of "
                "the day together."
            )

    charts = "".join(
        [
            chart(
                "c-price",
                "Price drops and rises per day",
                per_day,
                ("price_up", "Price rises", "look"),
                ("price_down", "Price drops", "good"),
                gaps,
                rise_rule(per_day),
            ),
            chart(
                "c-sale",
                "Sales started and ended per day",
                per_day,
                ("discount_start", "Sales started", "good"),
                ("discount_end", "Sales ended", "look"),
                gaps,
            ),
            chart(
                "c-stock",
                "Stock changes per day",
                per_day,
                ("back_in_stock", "Back in stock", "good"),
                ("out_of_stock", "Sold out", "look"),
                gaps,
            ),
        ]
    )

    by_cat: dict[str, list[Store]] = defaultdict(list)
    for s in stores:
        by_cat[s.category].append(s)
    # Per-store states of the last published (ok or partial) run: a held or crashed
    # run changed no store's data, and its record may list no store at all.
    not_updated = {s["store_id"]: s for s in (last_good or {}).get("stores_not_updated") or []}
    resting = {r["store_id"]: r for r in (last_good or {}).get("stores_resting") or []}
    # The stores that run covered; a store listed since then (a new store on a day
    # whose run was held) has not been read by any published run.
    covered = covered_ids(last_good) if last_good else None
    store_rows: list[list[str]] = []
    cats = [c for c in CATEGORY_TITLES if c in by_cat] + sorted(set(by_cat) - set(CATEGORY_TITLES))
    for cat in cats:
        # Named stores by name, then the stores shown by number (D-031).
        members = sorted(
            by_cat.get(cat, []),
            key=lambda x: display.name(x.id).lower(),
        )
        for s in members:
            agg = summary.get(s.id, {})
            v = int(agg.get("variants", 0))
            state = not_updated.get(s.id)
            rest = resting.get(s.id)
            url = display.store_url(s.id)
            name = esc(display.name(s.id))
            unread = not v and (
                (covered is not None and s.id not in covered and not state and not rest)
                or (state is not None and not state.get("last_ok_at"))
            )
            store_rows.append(
                [
                    f'<td><a href="{esc(url)}" rel="nofollow noopener">{name}</a></td>'
                    if url
                    else f"<td>{name}</td>",
                    td(category_title(cat), cls="hide-sm"),
                    '<td class="wrap-sm">'
                    + (
                        tag(
                            (
                                f"resting until {parse_iso(rest['until']).strftime('%-d %b')}"
                                if rest.get("until")
                                else "resting"
                            )
                            + _prices_of(rest, v),
                            "look",
                        )
                        if rest
                        else tag(_not_updated(state, v), "look")
                        if state
                        else tag("not read yet", "")
                        if covered is not None and s.id not in covered
                        # Read, yet no priced row: every product of the store is free (G-06).
                        else tag("read · no priced products", "look")
                        if last_good and not v
                        else (tag("updated", "good") if last_good else "-")
                    )
                    + "</td>",
                    # "-", not 0, for a store that no run has read yet (D-102, D-106).
                    td("-" if unread else f"{v:,}", num=True),
                    td(pct(int(agg.get("in_stock", 0)), v), num=True),
                    td(pct(int(agg.get("discounted", 0)), v), num=True),
                    td(
                        f"{agg['avg_discount_pct']}%"
                        if agg.get("avg_discount_pct") is not None
                        else "-",
                        num=True,
                    ),
                    td(usd(agg.get("median_price_cents")) or "-", num=True),
                ]
            )
    # Only the stores on today's list (D-084): retired, moved and benched stores leave
    # the table; one line under it counts them, and their history stays in the data.
    left_n = display.left_count
    since = parse_iso(first_run).strftime("%-d %b %Y") if first_run else ""
    left_line = (
        f'<p class="note">{left_n} {"store" if left_n == 1 else "stores"} left the list'
        + (f" since {esc(since)}" if since else "")
        + f'; their history stays in the data (<a href="{REPO_URL}/blob/main/docs/decisions.md">'
        "why each left</a>).</p>"
        if left_n
        else ""
    )
    store_table = _table(
        "Live snapshot per store. On sale: a “was” (compare-at) price above the price. "
        + (
            f"Last published run: the run of {good_day}"
            + (f" (the latest run, {unpublished}, published no store)." if unpublished else ".")
            if last_good
            else ""
        ),
        [
            ("Store", False),
            ("Category", False),
            ("Last published run", False),
            ("Options", True),
            ("In stock", True),
            ("On sale", True),
            ("Avg discount", True),
            ("Median price", True),
        ],
        store_rows,
        "Stores table",
        kind="wide",
        first=STORES_FIRST,
    )
    store_table = show_all("all-stores", store_table, len(store_rows), STORES_FIRST, "stores")

    # One row per variant and run: a sale is "Price down · Sale started". At most 3 rows
    # per store and 60 in all, newest first, stores on today's list only (D-084).
    latest_groups = recent_rows(events, {s.id for s in stores})

    def event_cell(group: list[dict[str, str]]) -> str:
        parts = [
            f'<span class="tag"><span class="mark {EVENT_TONE.get(g["event"], "")}" '
            f'aria-hidden="true"></span>{esc(EVENT_LABELS.get(g["event"], g["event"]))}</span>'
            for g in group
        ]
        return "<td>" + " · ".join(parts) + "</td>"

    def product_cell(e: dict[str, str], group: list[dict[str, str]]) -> str:
        # A removed product's page is gone from the store, so its title is not a link.
        title = esc(e["product_title"])
        url = display.product_url(e["store_id"], e["handle"])
        if not url or all(g["event"] == "removed" for g in group):
            return title
        return f'<a href="{esc(url)}" rel="nofollow noopener">{title}</a>'

    event_rows = []
    for group in latest_groups:
        e = group[0]
        pct_values = [g["price_change_pct"] for g in group if g["price_change_pct"]]
        event_rows.append(
            [
                td(display.name(e["store_id"]), cls="wrap-sm"),
                f'<td class="wrap-cell">{product_cell(e, group)}'
                + (
                    f' <span class="muted">{esc(e["variant_title"])}</span>'
                    if e["variant_title"] not in ("", "Default Title")
                    else ""
                )
                + "</td>",
                event_cell(group),
                td(usd(e["old_price_cents"]), num=True),
                td(usd(e["new_price_cents"]), num=True),
                td(f"{float(pct_values[0]):+.1f}%" if pct_values else "", num=True),
                td(e["observed_at"][:16].replace("T", " ")),
            ]
        )
    newest_file = newest_change_file(data)
    full_log = (
        f'<p class="note">At most 3 rows per store. Every change of '
        f"{esc(day_label(newest_file.stem))}: "
        f'<a href="{REPO_URL}/blob/main/data/changes/{newest_file.parent.name}/{newest_file.name}">'
        f"the full change file (CSV)</a>; every day: "
        f'<a href="{REPO_URL}/tree/main/data/changes">the daily change logs</a>.</p>'
        if newest_file
        else ""
    )
    events_table = (
        _table(
            f"Latest {len(event_rows)} changed product options, newest first.",
            [
                ("Store", False),
                ("Product", False),
                ("What changed", False),
                ("Before", True),
                ("Now", True),
                ("Change", True),
                ("UTC", False),
            ],
            event_rows,
            "Recent changes table",
            kind="stack",
            first=CHANGES_FIRST,
        )
        if event_rows
        else '<p class="note">No changes recorded yet.</p>'
    )
    events_table = show_all(
        "all-changes", events_table, len(event_rows), CHANGES_FIRST, "changes listed here"
    )

    run_rows = []
    for r in list(reversed(runs))[:14]:
        run_id = esc(r["run_id"])
        id_cell = (
            f'<td><a class="mono" href="{esc(r["run_url"])}" rel="noopener">{run_id}</a></td>'
            if r.get("run_url")
            else f'<td class="mono">{run_id}</td>'
        )
        run_rows.append(
            [
                td(r["started_at"][:16].replace("T", " ")),
                "<td>"
                + tag(
                    STATUS_WORDS.get(r["status"], r["status"]),
                    "good" if r["status"] == "ok" else "look",
                )
                + "</td>",
                td(run_place(r, runs, now)),
                td(f"{(r.get('duration_s') or 0) / 60:.1f} min", num=True),
                td(
                    # Stores the run published: 0 for a held run (D-065).
                    f"{published_counts(r)['stores_published']}/{r.get('stores_total', '-')}"
                    + (f" + {len(r['stores_resting'])} resting" if r.get("stores_resting") else ""),
                    num=True,
                ),
                td(f"{r.get('rows_live', 0):,}", num=True),
                td(f"{sum(real_changes(r).values()):,}", num=True),
                id_cell,
            ]
        )
    runs_table = (
        _table(
            "Most recent runs. Partial: some stores were not updated; from "
            f"{COMPLETE_SHARE:.0%} of the stores a day counts as complete. "
            "On time: started within 2 hours of its scheduled time. "
            + str(schedule.get("note") or ""),
            [
                ("Started UTC", False),
                ("Status", False),
                ("Start", False),
                ("Duration", True),
                ("Stores published", True),
                ("Prices live", True),
                ("Changes", True),
                ("Run ID", False),
            ],
            run_rows,
            "Runs table",
            kind="wide",
        )
        if run_rows
        else '<p class="note">No runs yet.</p>'
    )

    author = " · ".join(f'<a href="{u}">{esc(t)}</a>' for t, u in AUTHOR_LINKS)
    description = (
        f"Daily price, sale and stock monitor for {len(stores)} US direct-to-consumer brands "
        "on Shopify."
    )
    first_good = good_runs[0] if good_runs else None
    structured = ld_json(structured_data(len(stores), first_good, last_good, description))
    return apart(f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{NAME}</title>
<meta name="description" content="{esc(description)}">
<meta name="author" content="SteadyData">
<link rel="canonical" href="{PAGE_URL}">
<link rel="alternate" type="application/json" title="Public feed" href="{RAW_URL}/data/public/feed.json">
<meta name="theme-color" content="#FFFFFF">
{ICON_LINKS}
<meta property="og:type" content="website">
<meta property="og:site_name" content="SteadyData">
<meta property="og:url" content="{PAGE_URL}">
<meta property="og:title" content="{NAME}">
<meta property="og:description" content="{esc(description)}">
<meta property="og:image" content="{PAGE_URL}og.png">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="{NAME}: US online stores, monitored daily">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{NAME}">
<meta name="twitter:description" content="{esc(description)}">
<meta name="twitter:image" content="{PAGE_URL}og.png">
<link rel="preload" href="fonts/plus-jakarta-sans-latin-400-normal.woff2" as="font" type="font/woff2" crossorigin>
<link rel="preload" href="fonts/plus-jakarta-sans-latin-700-normal.woff2" as="font" type="font/woff2" crossorigin>
<script type="application/ld+json">{structured}</script>
<style>{CSS}{range_css()}</style>
</head>
<body>
<a class="skip" href="#main">Skip to the figures</a>
<header>
<div class="wrap">
<div class="topbar">
<a class="brand" href="https://steadydata.co/">{MARK}<span>{NAME}</span></a>
<span class="by">Built by SteadyData · <a href="{STEADYDATA_CONTACT}">Get a free sample</a></span>
</div>
<div class="hero">
<h1>Every price, sale and stock change from {len(stores)} US online stores</h1>
<p class="status" role="status">{pill}</p>
<p class="lede">Direct-to-consumer brands on Shopify. Each daily run is due to read every store;
a store's prices go live only after one of its products matched a second source, that day or in
the 7 days before.</p>
</div>
</div>
</header>
<main id="main">
<div class="wrap">
<h2 class="sr-only">Key figures</h2>
<ul class="kpis">{kpis}</ul>
</div>
<div class="band">
<section class="wrap" aria-labelledby="trend-h">
<h2 id="trend-h">What changed, day by day</h2>
<p class="section-lede">Counts of changes found by each day's runs (UTC). The first run is the
starting point and is not counted.</p>
{range_controls()}<div class="charts">{charts}</div>
</section>
</div>
<div class="wrap">
<section aria-labelledby="changes-h">
<h2 id="changes-h">{esc(changes_title)}</h2>
<p class="section-lede muted">{esc(changes_lede)}</p>
<ul class="events">{event_items}</ul>
</section>
<section aria-labelledby="stores-h">
<h2 id="stores-h">Stores</h2>
{store_table}
{left_line}
<h3 id="clean-h">{esc(CLEAN_TITLE)}</h3>
{"".join(f'<p class="note">{esc(line)}</p>' for line in clean_list_text(load_lineup(data / LINEUP_FILE)))}
</section>
<section aria-labelledby="recent-h">
<h2 id="recent-h">Recent changes</h2>
{events_table}
{full_log}
</section>
<section aria-labelledby="runs-h">
<h2 id="runs-h">Runs</h2>
{runs_table}
</section>
<section aria-labelledby="cta-h">
<div class="card cta">
<div><h2 id="cta-h">Want this for your competitors?</h2>
<p>Send one competitor link, or up to 3. Within 48 hours you see up to 20 of your products next to one
competitor's, plus a change report of up to 1,000 rows. It is free, with no card.
<a href="{STEADYDATA_PRICING}">Plans from $99 a month</a></p></div>
<a class="button" href="{STEADYDATA_CONTACT}">Get a free sample</a>
</div>
</section>
</div>
</main>
<footer>
<div class="wrap">
<p class="note">Method: robots.txt respected, one store request every few seconds with jitter, one pace for
the whole run, Retry-After honoured, a store stops on any block page. Every day one product per store is
checked against a second source on the same store (its product JS); when a store refuses that check for the
day, its exact match of the last 7 days stands in. Each store must show US dollars on a product page at least
once a week. A store without either is not published that day and keeps its last good prices; a run that
looks wrong is held and the last good data stays live. A store that moved to another web address leaves
the live data that day instead of showing old stock as current, and is read again once its new address is
checked by hand. Products sold only to approved wholesale or trade customers are left out: their prices
are not shop prices. So are protection plans, warranties sold as add-ons, fees, donations and test listings
in a store's catalog: they are not products a shopper compares.{esc(method_numbers(last_good))}</p>
<p class="note">Data: <a href="{RAW_URL}/data/latest/snapshot.csv">latest snapshot (CSV)</a>,
<a href="{REPO_URL}/tree/main/data/changes">daily change logs</a>,
<a href="{REPO_URL}/releases">daily history (Parquet)</a>,
<a href="{REPO_URL}/blob/main/data/public/feed.json">public feed (JSON)</a>,
<a href="{REPO_URL}/blob/main/data/README.md">every field explained</a>. Built {esc(now.strftime("%Y-%m-%d %H:%M UTC"))}.</p>
<p class="note">Licences: the data is shared under <a href="{REPO_URL}/blob/main/data/LICENSE">CC BY-NC 4.0</a>
(free to use with attribution, not for commercial use), the code under the
<a href="{REPO_URL}/blob/main/LICENSE">PolyForm Noncommercial 1.0.0</a> licence. Commercial use:
<a href="mailto:hello@steadydata.co">hello@steadydata.co</a>.</p>
<p class="note">Store owners can opt out: email <a href="mailto:hello@steadydata.co">hello@steadydata.co</a>
and the store is removed within 24 hours.</p>
<p class="author">Built and maintained by Siddharth Kumar, Founder of SteadyData · {author}</p>
</div>
</footer>
</body>
</html>
""")


RAW_URL = "https://raw.githubusercontent.com/siddharthkumarx/ecommerce-price-monitor/main"
DATA_LICENCE = "https://creativecommons.org/licenses/by-nc/4.0/"
CODE_LICENCE = "https://polyformproject.org/licenses/noncommercial/1.0.0/"


def ld_json(data: dict[str, Any]) -> str:
    """``data`` as the text of a JSON-LD block: "<" is written as an escape, so no value
    can close the block or open a tag."""
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")


def structured_data(
    stores: int,
    first: dict[str, Any] | None,
    last: dict[str, Any] | None,
    description: str,
) -> dict[str, Any]:
    """schema.org Dataset and SoftwareSourceCode for crawlers and AI search (grade
    review G-26). Every value is a fixed address or comes from the run log: the stores
    count, the first and the latest published run. A data block, not a script."""
    org = {"@id": "https://steadydata.co/#organization"}
    dataset: dict[str, Any] = {
        "@type": "Dataset",
        "@id": f"{PAGE_URL}#dataset",
        "name": NAME,
        "description": (
            f'Daily prices, "was" prices and stock of every product option of {stores} US '
            "direct-to-consumer brands on Shopify, with a log of every change. A store's "
            "prices are published only after one of its products matched a second source, "
            "that day or in the 7 days before; a store that fails a check keeps its last "
            "good prices."
        ),
        # The home an AI search engine should attach to the monitor (D-079); this page
        # and the repository are the same thing.
        "url": HOME,
        "sameAs": [PAGE_URL, REPO_URL],
        "isAccessibleForFree": True,
        "license": DATA_LICENCE,
        "creator": org,
        "publisher": org,
        "keywords": [
            "e-commerce prices",
            "price monitoring",
            "Shopify",
            "discounts",
            "stock availability",
            "daily time series",
        ],
        "spatialCoverage": {"@type": "Place", "name": "United States"},
        "measurementTechnique": (
            "Public store catalogs read once a day at a polite pace, robots.txt respected; "
            "integer US cents; one product per store compared with a second source."
        ),
        "variableMeasured": [
            {"@type": "PropertyValue", "name": name, "description": meaning.replace("`", "")}
            for name, _, meaning in SNAPSHOT_FIELDS
        ],
        "distribution": [
            {
                "@type": "DataDownload",
                "name": "Latest prices",
                "encodingFormat": "text/csv",
                "contentUrl": f"{RAW_URL}/data/latest/snapshot.csv",
            },
            {
                "@type": "DataDownload",
                "name": "Summary feed",
                "encodingFormat": "application/json",
                "contentUrl": f"{RAW_URL}/data/public/feed.json",
            },
        ],
        # Folders of files, not one download each: parts of the dataset, with their format.
        "hasPart": [
            {
                "@type": "Dataset",
                "name": "Daily change logs",
                "description": (
                    "Every change event the monitor recorded, in one CSV file per UTC day."
                ),
                "encodingFormat": "text/csv",
                "url": f"{REPO_URL}/tree/main/data/changes",
            },
            {
                "@type": "Dataset",
                "name": "Daily history",
                "description": "The change events and month-end snapshots as Parquet files.",
                "encodingFormat": "application/vnd.apache.parquet",
                "url": f"{REPO_URL}/releases",
            },
        ],
    }
    if first and last:
        dataset["temporalCoverage"] = f"{first['started_at'][:10]}/{last['started_at'][:10]}"
        dataset["datePublished"] = first["started_at"][:10]
        dataset["dateModified"] = last.get("finished_at") or last["started_at"]
    return {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "Organization",
                **org,
                "name": "SteadyData",
                "url": "https://steadydata.co",
                "email": "hello@steadydata.co",
                "founder": {
                    "@type": "Person",
                    "name": "Siddharth Kumar",
                    "url": "https://steadydata.co/about/",
                },
            },
            dataset,
            {
                "@type": "SoftwareSourceCode",
                "@id": f"{REPO_URL}#code",
                "name": "ecommerce-price-monitor",
                "description": description,
                "codeRepository": REPO_URL,
                "url": REPO_URL,
                "programmingLanguage": "Python",
                "runtimePlatform": "Python 3.12",
                "version": __version__,
                "license": CODE_LICENCE,
                "author": org,
            },
        ],
    }


class PageError(ValueError):
    """The built page broke one of its own rules: nothing is written."""


def check_page(text: str) -> None:
    """The page's own checks, run on every build (D-084): no script but the JSON-LD data
    block; no store named by a number ("Store #n"); every drawn bar number carries its
    day and series in words; 1M is the range shown without a script; a table with more
    columns than a phone holds says what a phone does with them (D-106)."""
    if re.findall(r"<script(?![^>]*application/ld\+json)", text):
        raise PageError("the page holds a script")
    if "Store #" in text:
        raise PageError('the page names a store by number ("Store #n")')
    for val in re.findall(r'<span class="val [^"]*">(.*?)</span></span>', text):
        if not val.startswith('<span class="sr-only">'):
            raise PageError(f"a bar label without its words: {val[:60]}")
    for kind, head in re.findall(r'<div class="scroll([^"]*)".*?<thead>(.*?)</thead>', text, re.S):
        if head.count("<th ") > PHONE_COLUMNS and kind.strip() not in ("wide", "stack"):
            raise PageError(f"a table hides columns on a phone: {re.sub('<[^>]+>', ' ', head)}")
    if '<figure class="card chart" aria-labelledby="c-price-h"><h3' in text and (
        f'id="r-{DEFAULT_RANGE}" value="{DEFAULT_RANGE}" checked>' not in text
    ):
        raise PageError("the default range is not checked in the HTML")


def build(data: Path, stores_path: Path, out: Path, now: datetime | None = None) -> Path:
    display = load_display(stores_path)
    stores = display.stores
    out.mkdir(parents=True, exist_ok=True)
    fonts = out / "fonts"
    fonts.mkdir(exist_ok=True)
    for f in (ASSETS / "fonts").iterdir():
        if f.name.startswith(("plus-jakarta-sans", "ibm-plex-mono-latin-400", "OFL")):
            shutil.copy2(f, fonts / f.name)
    for f in (ASSETS / "icons").iterdir():
        shutil.copy2(f, out / f.name)
    shutil.copy2(ASSETS / "og.png", out / "og.png")
    page = out / "index.html"
    text = render(data, stores, now or datetime.now(UTC), display)
    check_page(text)
    page.write_text(text, encoding="utf-8")
    return page


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("--data", type=Path, default=Path("data"))
    p.add_argument("--stores", type=Path, default=Path("config/stores.yml"))
    p.add_argument("--out", type=Path, default=Path("site"))
    a = p.parse_args(argv)
    print(build(a.data, a.stores, a.out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
