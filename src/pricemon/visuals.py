"""Animated SVG visuals for the README, generated from real run data.

    python -m pricemon.visuals --data data --stores config/stores.yml --out assets

Writes ``hero.svg``, ``pipeline.svg`` and ``maintenance-loop.svg``, and a still
copy of each (``*-still.svg``, the final frame, no animation). Rules
(docs/decisions.md, D-022 and D-025):

* An SVG in a README loads as an image: no external fonts or scripts. Fonts are
  embedded as base64 WOFF2 (the self-hosted Latin subsets of the dashboard: Plus
  Jakarta Sans with tabular numbers).
* SteadyData light look (D-029): a light card with a hairline border, ink text,
  the accent for coloured text, teal and amber for marks only (never for text).
* CSS animation only, a 9 s loop whose last 2.4 s hold the final frame.
* Every element's final-frame state is its default style, so a renderer without
  animation shows the result. Under ``prefers-reduced-motion`` the animations stop
  and the final-state styles are forced with ``!important``. Browsers do not pass
  the viewer's motion preference into an SVG loaded as ``<img>``, so the README
  also switches to the still copy with ``<picture><source media=...>``.
* Text readable on a phone: in the 1000 px viewBox, headings at least 36 px and
  row text at least 30 px. At most three lines of text per beat.
* Every number, row and day comes from real runs (``data/runs.jsonl``, the latest
  snapshot) and the maintenance loop from one real dated incident in
  ``docs/incidents.md``: nothing is drawn from made-up data. Stores are shown by
  category only, never by name, and no product name is drawn.
* Words follow the owner's wording rule (``pricemon.wording``): ``write_all``
  refuses a visual whose title, description or text breaks it.
"""

from __future__ import annotations

import argparse
import base64
import html
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from pricemon import wording
from pricemon.outputs import GOOD_STATUSES, parse_iso, published_counts, read_runs
from pricemon.report import Facts, SampleRow, collect

ASSETS = Path(__file__).parent / "site_assets"
ICONS = Path(__file__).resolve().parents[2] / "assets" / "icons"
INCIDENTS = Path(__file__).resolve().parents[2] / "docs" / "incidents.md"

# SteadyData light system (D-029). GOOD and AMBER are marks only: below 4.5:1 as text.
BG, PANEL, BORDER = "#F3F8F7", "#FFFFFF", "#E2EAE8"
TEXT, BODY, QUIET, ACCENT = "#0B1416", "#3D4B49", "#5F716E", "#0B7468"
GOOD, AMBER = "#0E8A7D", "#D98E14"
TEAL = GOOD
LOOP_S = 9
MIN_HEADING_PX = 36
MIN_TEXT_PX = 30

FONT_FILES = {
    ("PJ", 400): "plus-jakarta-sans-latin-400-normal.woff2",
    ("PJ", 600): "plus-jakarta-sans-latin-600-normal.woff2",
    ("PJ", 700): "plus-jakarta-sans-latin-700-normal.woff2",
}

BASE_CSS = f"""
.sans{{font-family:PJ,"Plus Jakarta Sans",system-ui,sans-serif}}
.num{{font-family:PJ,"Plus Jakarta Sans",system-ui,sans-serif;font-weight:600;
font-variant-numeric:tabular-nums;font-feature-settings:"tnum" 1}}
.t{{fill:{TEXT}}}.b{{fill:{BODY}}}.q{{fill:{QUIET}}}.acc{{fill:{ACCENT}}}
.good{{fill:{GOOD}}}.amber{{fill:{AMBER}}}
.w6{{font-weight:600}}.w7{{font-weight:700}}
"""


@dataclass(frozen=True)
class Visual:
    """One drawing: its markup, its animation, and the styles of its final frame."""

    width: int
    height: int
    title: str
    desc: str
    body: str
    animation: str
    final: str  # declarations that describe the final frame, e.g. ".b1{opacity:0}"

    def render(self, animated: bool = True) -> str:
        css = BASE_CSS + self.final  # the default state IS the final frame
        if animated:
            forced = re.sub(r"([^;{}]+:[^;{}]+)(?=[;}])", r"\1!important", self.final)
            css += (
                self.animation
                + "@media (prefers-reduced-motion:reduce){*{animation:none!important}"
                + forced
                + "}"
            )
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.width} {self.height}" '
            f'width="{self.width}" height="{self.height}" role="img" '
            f'aria-labelledby="title desc">'
            f'<title id="title">{esc(self.title)}</title><desc id="desc">{esc(self.desc)}</desc>'
            f"<style>{fonts_css()}{css}</style>"
            f'<rect x="1" y="1" width="{self.width - 2}" height="{self.height - 2}" rx="20" '
            f'fill="{BG}" stroke="{BORDER}" stroke-width="2"/>'
            f"{self.body}</svg>\n"
        )


def esc(text: object) -> str:
    return html.escape(str(text), quote=True)


def fonts_css(used: tuple[tuple[str, int], ...] = tuple(FONT_FILES)) -> str:
    rules = []
    for family, weight in used:
        data = (ASSETS / "fonts" / FONT_FILES[(family, weight)]).read_bytes()
        b64 = base64.b64encode(data).decode()
        rules.append(
            f"@font-face{{font-family:{family};font-weight:{weight};"
            f'src:url(data:font/woff2;base64,{b64}) format("woff2")}}'
        )
    return "".join(rules)


def keyframes(name: str, show: float, hide: float | None, fade: float = 3.0) -> str:
    """Opacity keyframes in percent of the loop: visible from ``show`` to ``hide``."""
    if hide is None:
        return (
            f"@keyframes {name}{{0%,{show:g}%{{opacity:0}}"
            f"{min(show + fade, 100):g}%,100%{{opacity:1}}}}"
        )
    return (
        f"@keyframes {name}{{0%,{show:g}%{{opacity:0}}{show + fade:g}%,{hide:g}%{{opacity:1}}"
        f"{hide + fade:g}%,100%{{opacity:0}}}}"
    )


def animate(selector: str, name: str) -> str:
    return f"{selector}{{animation:{name} {LOOP_S}s infinite}}"


def icon(name: str, x: float, y: float, size: float, cls: str = "b") -> str:
    """A Simple Icons glyph (24x24 path data, CC0) placed at x, y."""
    raw = (ICONS / f"{name}.svg").read_text()
    paths = re.findall(r'<path d="([^"]+)"', raw)
    scale = size / 24
    inner = "".join(f'<path d="{d}"/>' for d in paths)
    return f'<g class="{cls}" transform="translate({x:g} {y:g}) scale({scale:g})">{inner}</g>'


def clip(text: str, n: int) -> str:
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


def row_label(r: SampleRow, chars: int) -> str:
    """A real row named by its store's category only (never the store's or the
    product's name): 'Audio · was $49.99' on sale, else 'Audio store', in at most
    ``chars`` characters."""
    label = f"{r.category} store"
    was = f"{r.category} · was {r.compare_at}" if r.compare_at else label
    return was if len(was) <= chars else clip(label, chars)


HERO_ANIMATION = (
    keyframes("k1", 0, 26)
    + keyframes("k2", 29, 66)
    + keyframes("kr1", 33, 66)
    + keyframes("kr2", 38, 66)
    + keyframes("kr3", 43, 66)
    + keyframes("k3", 70, None)
    + "@keyframes kf{0%,30%{stroke-dasharray:0 400}40%,100%{stroke-dasharray:400 0}}"
    + animate(".b1", "k1")
    + animate(".b2", "k2")
    + animate(".r1", "kr1")
    + animate(".r2", "kr2")
    + animate(".r3", "kr3")
    + animate(".b3", "k3")
    + animate(".flow", "kf")
)
HERO_FINAL = ".b1{opacity:0}.b2{opacity:0}.b3{opacity:1}.flow{stroke-dasharray:none}"


# -- hero ---------------------------------------------------------------------------
def _sentence(text: str) -> str:
    return f"{text[:1].upper()}{text[1:]}."


def _read_lines(f: Facts, stores: int) -> tuple[str, str]:
    """Two short lines under the live-price number: what the latest published run read
    itself (D-065). A partial day says how many stores it updated, never "every day"."""
    if not f.run:
        return "live", f"from {stores} US online stores"
    day = f"{parse_iso(f.run['started_at']):%-d %b}"
    if f.complete_read and not f.rows_carried:
        return f"live from {f.stores_covered} US online stores,", f"all read on {day}"
    return (
        f"live; {f.rows_published:,} read on {day}",
        f"from {f.stores_published} of {f.stores_covered} stores",
    )


def hero(f: Facts, width: int = 1000, height: int = 460) -> Visual:
    """Three beats: the problem, the run with real rows, the result as one number."""
    cx = width / 2
    stores = len(f.stores)
    b1 = (
        f'<g class="b1"><text class="sans t w7" x="{cx:g}" y="214" font-size="48" '
        f'text-anchor="middle">Competitor prices change every day.</text>'
        f'<text class="sans b" x="{cx:g}" y="276" font-size="36" text-anchor="middle">'
        f"Nobody can check them all by hand.</text></g>"
    )
    beat2 = [
        f'<rect x="40" y="120" width="250" height="170" rx="16" fill="{PANEL}" '
        f'stroke="{BORDER}" stroke-width="2"/>',
        icon("shopify", 64, 144, 48, "acc"),
        f'<text class="num t" x="64" y="252" font-size="36">{stores} stores</text>',
        f'<path class="flow" d="M304 205 h52" stroke="{TEAL}" stroke-width="5" '
        f'stroke-linecap="round" fill="none"/>',
    ]
    tx, tw, fs = 370, width - 370 - 40, MIN_TEXT_PX
    chars = int((tw - 48) / (fs * 0.55))  # Plus Jakarta Sans: about 0.55 em a character
    for i, r in enumerate(f.sample[:3]):
        y = 96 + i * 82
        label = row_label(r, chars - len(r.price) - 2)
        beat2.append(
            f'<g class="r{i + 1}"><rect x="{tx}" y="{y}" width="{tw}" height="68" rx="12" '
            f'fill="{PANEL}" stroke="{BORDER}" stroke-width="2"/>'
            + (
                f'<rect class="amber" x="{tx + 8}" y="{y + 14}" width="6" height="40" rx="3"/>'
                if r.discount_pct
                else ""
            )
            + f'<text class="sans b" x="{tx + 24}" y="{y + 44}" font-size="{fs}">{esc(label)}</text>'
            f'<text class="num t" x="{tx + tw - 24}" '
            f'y="{y + 44}" font-size="{fs}" text-anchor="end">{esc(r.price)}</text></g>'
        )
    beat2.append(
        f'<text class="sans q" x="{tx}" y="380" font-size="{fs}">'
        f"Real rows, run of {esc(f.run_date)}</text>"
    )
    if any(r.discount_pct for r in f.sample[:3]):
        # The amber bar marks a row on sale; this is its direct label.
        beat2.append(
            f'<rect class="amber" x="{tx + 8}" y="404" width="6" height="28" rx="3"/>'
            f'<text class="sans q" x="{tx + 24}" y="426" font-size="{fs}">'
            "on sale: price below its “was” price</text>"
        )
    b2 = f'<g class="b2">{"".join(beat2)}</g>'
    line1, line2 = _read_lines(f, stores)
    b3 = (
        f'<g class="b3"><text class="num acc" x="{cx:g}" y="248" font-size="110" '
        f'text-anchor="middle">{f.snapshot_rows:,} prices</text>'
        f'<text class="sans b" x="{cx:g}" y="318" font-size="36" text-anchor="middle">'
        f"{esc(line1)} {esc(line2)}</text></g>"
    )
    desc = (
        f"Competitor prices change every day. Each day one run is due to read {stores} US "
        f"online stores. {_sentence(f.live_text)}"
    )
    return Visual(
        width, height, "Shopify price monitor", desc, b1 + b2 + b3, HERO_ANIMATION, HERO_FINAL
    )


def hero_square(f: Facts, size: int = 1080) -> Visual:
    """The hero as a square for social video: same beats, every text at least 40 px."""
    cx = size / 2
    stores = len(f.stores)
    b1 = (
        f'<g class="b1"><text class="sans t w7" x="{cx}" y="420" font-size="72" text-anchor="middle">'
        f'Competitor prices</text><text class="sans t w7" x="{cx}" y="510" font-size="72" '
        f'text-anchor="middle">change every day.</text><text class="sans b" x="{cx}" y="620" '
        f'font-size="48" text-anchor="middle">Nobody can check them all by hand.</text></g>'
    )
    parts = [
        f'<rect x="{cx - 230}" y="150" width="460" height="130" rx="20" fill="{PANEL}" '
        f'stroke="{BORDER}" stroke-width="3"/>',
        icon("shopify", cx - 200, 185, 60, "acc"),
        f'<text class="num t" x="{cx - 120}" y="236" font-size="52">{stores} stores</text>',
        f'<path class="flow" d="M{cx} 300 v70" stroke="{TEAL}" stroke-width="6" '
        f'stroke-linecap="round" fill="none"/>',
    ]
    fs = 44
    for i, r in enumerate(f.sample[:3]):
        y = 400 + i * 130
        parts.append(
            f'<g class="r{i + 1}"><rect x="40" y="{y}" width="{size - 80}" height="110" rx="18" '
            f'fill="{PANEL}" stroke="{BORDER}" stroke-width="3"/>'
            + (
                f'<rect class="amber" x="52" y="{y + 18}" width="7" height="74" rx="3.5"/>'
                if r.discount_pct
                else ""
            )
            + f'<text class="sans t w6" x="76" y="{y + 50}" font-size="{fs}">'
            f"{esc(clip(f'{r.category} store', 34))}</text>"
            f'<text class="sans b" x="76" y="{y + 96}" font-size="{fs}">'
            f"{esc(f'was {r.compare_at}' if r.compare_at else 'in stock')}</text>"
            f'<text class="num t" x="{size - 70}" y="{y + 96}" '
            f'font-size="{fs}" text-anchor="end">{esc(r.price)}</text></g>'
        )
    parts.append(
        f'<text class="sans q" x="{cx}" y="{400 + 3 * 130 + 44}" font-size="40" '
        f'text-anchor="middle">Real rows, run of {esc(f.run_date)}</text>'
    )
    if any(r.discount_pct for r in f.sample[:3]):
        y = 400 + 3 * 130 + 104
        parts.append(
            f'<rect class="amber" x="{cx - 170}" y="{y - 34}" width="7" height="40" rx="3.5"/>'
            f'<text class="sans q" x="{cx - 150}" y="{y}" font-size="40">on sale</text>'
        )
    b2 = f'<g class="b2">{"".join(parts)}</g>'
    line1, line2 = _read_lines(f, stores)
    b3 = (
        f'<g class="b3"><text class="num acc" x="{cx}" y="470" font-size="150" '
        f'text-anchor="middle">{f.snapshot_rows:,}</text><text class="num acc" x="{cx}" '
        f'y="580" font-size="80" text-anchor="middle">prices</text><text class="sans b" '
        f'x="{cx}" y="700" font-size="48" text-anchor="middle">{esc(line1)}'
        f'</text><text class="sans b" x="{cx}" y="770" font-size="48" text-anchor="middle">'
        f'{esc(line2)}</text><text class="sans q" x="{cx}" y="{size - 80}" font-size="40" '
        f'text-anchor="middle">Siddharth Kumar · steadydata.co</text></g>'
    )
    desc = _sentence(f.live_text)
    return Visual(
        size, size, "Shopify price monitor", desc, b1 + b2 + b3, HERO_ANIMATION, HERO_FINAL
    )


# -- pipeline -------------------------------------------------------------------------
STAGES = (
    ("Stores", ("shopify",)),
    ("Collect", ("python", "githubactions")),
    ("Check", ("pydantic",)),
    ("Store", ("duckdb", "apacheparquet")),
    ("Deliver", ("googlesheets",)),
)


def pipeline(width: int = 1000, height: int = 340) -> Visual:
    n = len(STAGES)
    box_w, box_h = 156, 140
    gap = (width - 80 - n * box_w) / (n - 1)
    y = 108
    body = [
        '<text class="sans t w7" x="40" y="68" font-size="36">One run a day, from store page '
        "to your spreadsheet.</text>",
    ]
    for i in range(n - 1):
        x1 = 40 + (i + 1) * box_w + i * gap
        body.append(
            f'<path d="M{x1 + 6:g} {y + box_h / 2:g} h{gap - 12:g}" stroke="{BORDER}" '
            f'stroke-width="4" stroke-linecap="round"/>'
            f'<path class="conn c{i}" d="M{x1 + 6:g} {y + box_h / 2:g} h{gap - 12:g}" '
            f'stroke="{TEAL}" stroke-width="4" stroke-linecap="round"/>'
        )
    for i, (label, icons) in enumerate(STAGES):
        x = 40 + i * (box_w + gap)
        body.append(
            f'<g class="s{i}"><rect x="{x:g}" y="{y}" width="{box_w}" height="{box_h}" rx="16" '
            f'fill="{PANEL}" stroke="{BORDER}" stroke-width="2"/>'
            f'<rect class="lit" x="{x:g}" y="{y}" width="{box_w}" height="{box_h}" rx="16" '
            f'fill="none" stroke="{ACCENT}" stroke-width="3"/>'
        )
        size = 44
        total = len(icons) * size + (len(icons) - 1) * 16
        ix = x + (box_w - total) / 2
        for name in icons:
            body.append(icon(name, ix, y + 22, size, "t"))
            ix += size + 16
        body.append(
            f'<text class="sans t" x="{x + box_w / 2:g}" y="{y + 114}" font-size="{MIN_TEXT_PX}" '
            f'text-anchor="middle">{label}</text></g>'
        )
    body.append(
        f'<text class="sans q" x="40" y="{height - 30}" font-size="{MIN_TEXT_PX}">'
        "Python · Actions · Pydantic · DuckDB · Parquet · Sheets</text>"
    )
    animation = []
    for i in range(n):
        start = 6 + i * 13
        animation.append(keyframes(f"ks{i}", start, None, 4) + animate(f".s{i} .lit", f"ks{i}"))
        if i < n - 1:
            animation.append(
                f"@keyframes kc{i}{{0%,{start + 4:g}%{{stroke-dasharray:0 400}}"
                f"{start + 13:g}%,100%{{stroke-dasharray:400 0}}}}" + animate(f".c{i}", f"kc{i}")
            )
    desc = (
        "Five steps: read public store catalogs, collect politely once a day, check the "
        "prices and compare one product per store with a second source, keep every change, "
        "deliver CSV, Parquet, an optional Google Sheet and a dashboard."
    )
    final = ".lit{opacity:1}.conn{stroke-dasharray:none}"
    return Visual(
        width, height, "How the price monitor works", desc, "".join(body), "".join(animation), final
    )


# -- maintenance loop -----------------------------------------------------------------
# The one real incident the loop shows (docs/incidents.md), and its fix in plain words.
LOOP_INCIDENT = "INC-015"
LOOP_FIX = "a refusal now slows only that store"
LOOP_DAYS_BEFORE, LOOP_DAYS_AFTER = 7, 6  # the window around the incident's date: 14 days


@dataclass(frozen=True)
class Incident:
    id: str
    day: date  # the date of its write-up (the heading)
    run_id: str  # the first run it names


@dataclass(frozen=True)
class LoopDay:
    day: date
    published: int
    total: int
    complete: bool  # at least the complete share of the stores updated (D-065)


@dataclass(frozen=True)
class LoopFacts:
    days: list[LoopDay]
    start: date
    end: date
    incident: Incident | None
    hit: LoopDay | None  # the day of the incident's run
    hit_run: dict[str, Any] | None
    fixed: LoopDay | None  # the first complete day after the incident's date


def read_incident(incident_id: str = LOOP_INCIDENT, path: Path = INCIDENTS) -> Incident | None:
    """The incident's date and the first run id it names, from its write-up."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return None
    head = re.search(
        rf"^## {re.escape(incident_id)} - .*\((\d{{4}}-\d{{2}}-\d{{2}})\)\s*$", text, re.M
    )
    if not head:
        return None
    section = text[head.end() :].split("\n## ", 1)[0]
    run = re.search(r"\b(\d{8}T\d{6}Z)\b", section)
    return Incident(incident_id, date.fromisoformat(head.group(1)), run.group(1) if run else "")


def loop_facts(f: Facts, runs: list[dict[str, Any]], incident: Incident | None) -> LoopFacts:
    """One dot per day of the window that has a run: its best share of stores updated."""
    share = float((f.status.get("schedule") or {}).get("complete_share") or 0.9)
    anchor = incident.day if incident else f.now.date()
    start = anchor - timedelta(days=LOOP_DAYS_BEFORE)
    end = anchor + timedelta(days=LOOP_DAYS_AFTER)
    best: dict[date, tuple[float, int, int]] = {}
    for r in runs:
        day = parse_iso(r["started_at"]).date()
        if not start <= day <= end:
            continue
        total = int(r.get("stores_total") or 0)
        done = published_counts(r)["stores_published"] if r.get("status") in GOOD_STATUSES else 0
        ratio = done / total if total else 0.0
        if day not in best or ratio > best[day][0]:
            best[day] = (ratio, done, total)
    days = [LoopDay(d, n, t, ratio >= share) for d, (ratio, n, t) in sorted(best.items())]
    hit_run = next((r for r in runs if incident and r.get("run_id") == incident.run_id), None)
    hit = None
    if hit_run:
        hit_day = parse_iso(hit_run["started_at"]).date()
        hit = next((d for d in days if d.day == hit_day), None)
    fixed = None
    if incident:
        fixed = next((d for d in days if d.day > incident.day and d.complete), None)
    return LoopFacts(days, start, end, incident, hit, hit_run, fixed)


def short_day(d: date) -> str:
    return f"{d.day} {d:%b}"


def maintenance_desc(f: Facts, runs: list[dict[str, Any]], incident: Incident | None = None) -> str:
    """The loop's description, also the README's alt text: real days, real counts."""
    lf = loop_facts(f, runs, incident if incident is not None else read_incident())
    sched = f.status.get("schedule") or {}
    complete = int(sched.get("delivered_complete") or 0)
    partial = int(sched.get("partial") or 0)
    slots = int(sched.get("slots") or 0)
    parts = []
    if lf.days:
        parts.append(
            f"Daily runs from {short_day(lf.days[0].day)} to {short_day(lf.days[-1].day)} "
            f"{lf.days[-1].day.year}: a teal dot when at least 90 % of the stores were "
            "updated, an amber dot when fewer."
        )
    if lf.incident and lf.hit and lf.hit_run:
        parts.append(
            f"Real incident {lf.incident.id}: on {short_day(lf.hit.day)} "
            f"{published_counts(lf.hit_run)['stores_published']} of "
            f"{int(lf.hit_run.get('stores_total') or 0)} stores were updated; "
            f"the fix: {LOOP_FIX}."
        )
    parts.append(
        f"Due daily runs delivered complete so far: {complete} of {slots}"
        + (f", {partial} more in part." if partial else ".")
    )
    return " ".join(parts)


def maintenance(
    f: Facts,
    runs: list[dict[str, Any]] | None = None,
    incident: Incident | None = None,
    width: int = 1000,
    height: int = 430,
) -> Visual:
    """Real daily runs around one real incident (LOOP_INCIDENT), its fix, and the days
    after it: every dot is a day with a run, coloured by its real share of stores
    updated; days still to come are not drawn."""
    runs = list(runs or [])
    incident = incident if incident is not None else read_incident()
    lf = loop_facts(f, runs, incident)
    sched = f.status.get("schedule") or {}
    complete = int(sched.get("delivered_complete") or 0)
    slots = int(sched.get("slots") or 0)
    total = LOOP_DAYS_BEFORE + LOOP_DAYS_AFTER + 1
    xs = [80 + i * (width - 160) / (total - 1) for i in range(total)]
    y = 214

    def x_of(d: date) -> float:
        return xs[(d - lf.start).days]

    body = [
        f'<path d="M{xs[0]:g} {y} H{xs[-1]:g}" stroke="{BORDER}" stroke-width="4"/>',
        f'<g class="num"><text class="num acc" x="40" y="88" font-size="52">'
        f"{complete:,} of {slots:,} daily runs complete</text></g>",
    ]
    for i, d in enumerate(lf.days):
        cls = "good" if d.complete else "amber"
        body.append(f'<circle class="dot d{i} {cls}" cx="{x_of(d.day):g}" cy="{y}" r="13"/>')
    # Day labels under the first, the incident's and the last dot, never crowded.
    labelled: list[float] = []
    for d in [x for x in (lf.days[:1] + ([lf.hit] if lf.hit else []) + lf.days[-1:]) if x]:
        x = x_of(d.day)
        if all(abs(x - other) >= 120 for other in labelled):
            labelled.append(x)
            body.append(
                f'<text class="sans q" x="{x:g}" y="{y + 56}" font-size="{MIN_TEXT_PX}" '
                f'text-anchor="middle">{esc(short_day(d.day))}</text>'
            )
    if lf.hit and lf.hit_run:
        hx = x_of(lf.hit.day)
        done = published_counts(lf.hit_run)["stores_published"]
        body.append(
            f'<g class="inc"><path d="M{hx:g} {y - 22} V{y - 46}" stroke="{AMBER}" '
            f'stroke-width="3"/><text class="sans t" x="40" y="{y - 62}" font-size="32">'
            f"{esc(short_day(lf.hit.day))}: {done} of "
            f"{int(lf.hit_run.get('stores_total') or 0)} stores updated.</text></g>"
        )
    if lf.fixed and lf.incident:
        fx = x_of(lf.fixed.day)
        body.append(
            f'<g class="fix"><path d="M{fx:g} {y + 22} V{y + 76}" stroke="{TEAL}" '
            f'stroke-width="3"/><text class="sans t" x="40" y="{y + 118}" font-size="32">'
            f"Fix ({esc(lf.incident.id)}): {esc(LOOP_FIX)}.</text></g>"
        )
    # The amber mark's direct label (marks only, never text colour).
    body.append(
        f'<g class="leg"><rect class="amber" x="40" y="{height - 58}" width="6" height="28" '
        f'rx="3"/><text class="sans q" x="58" y="{height - 34}" font-size="{MIN_TEXT_PX}">'
        "amber: fewer than 90 % of the stores updated</text></g>"
    )
    animation = []
    for i in range(len(lf.days)):
        start = 4 + i * 4.2
        animation.append(keyframes(f"kd{i}", start, None, 2) + animate(f".d{i}", f"kd{i}"))
    hit_i = lf.days.index(lf.hit) if lf.hit else 0
    inc_start = 4 + hit_i * 4.2
    fix_i = lf.days.index(lf.fixed) if lf.fixed else hit_i
    animation.append(keyframes("kinc", inc_start + 1, None, 3) + animate(".inc", "kinc"))
    animation.append(keyframes("kfix", 4 + fix_i * 4.2 + 1, None, 3) + animate(".fix", "kfix"))
    animation.append(keyframes("knum", 70, None, 4) + animate(".num", "knum"))
    animation.append(keyframes("kleg", 60, None, 4) + animate(".leg", "kleg"))
    final = ".dot{opacity:1}.inc{opacity:1}.fix{opacity:1}.num{opacity:1}.leg{opacity:1}"
    return Visual(
        width,
        height,
        "What broke and how it was fixed",
        maintenance_desc(f, runs, incident),
        "".join(body),
        "".join(animation),
        final,
    )


def visible_text(svg: str) -> str:
    """The words a reader or a screen reader gets from an SVG: title, desc, texts."""
    body = re.sub(r"<style>.*?</style>", " ", svg, flags=re.S)
    return html.unescape(" ".join(re.findall(r">([^<>]+)<", body)))


def write_all(data: Path, stores: Path, out: Path, now: datetime | None = None) -> list[Path]:
    """Write each visual animated (``name.svg``) and as its final frame (``name-still.svg``)."""
    f = collect(data, stores, now or datetime.now(UTC))
    out.mkdir(parents=True, exist_ok=True)
    visuals = {
        "hero": hero(f),
        "pipeline": pipeline(),
        "maintenance-loop": maintenance(f, read_runs(data)),
    }
    # The owner's wording rule: a banned word stops the run before any file is written.
    for name, visual in visuals.items():
        wording.check(visible_text(visual.render(animated=False)), f"{name}.svg")
    written = []
    for name, visual in visuals.items():
        for suffix, animated in (("", True), ("-still", False)):
            path = out / f"{name}{suffix}.svg"
            path.write_text(visual.render(animated), encoding="utf-8")
            written.append(path)
    return written


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("--data", type=Path, default=Path("data"))
    p.add_argument("--stores", type=Path, default=Path("config/stores.yml"))
    p.add_argument("--out", type=Path, default=Path("assets"))
    a = p.parse_args(argv)
    for path in write_all(a.data, a.stores, a.out):
        print(f"{path} {path.stat().st_size / 1024:.0f} KiB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
