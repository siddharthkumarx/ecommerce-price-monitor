"""Render README.md and the dataset card from templates and the latest real run.

    python -m pricemon.readme [--data data] [--stores config/stores.yml]

Run by the daily workflow after every run, so the README's numbers, real rows
and "What changed today" always match the newest data. Templates live in
``templates/``; the rendered files must never contain template syntax or HTML
comments (tests/test_readme.py), and never a word the owner's wording rule bans
(``pricemon.wording``): ``check_rendered`` stops the render before anything is
written.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml
from jinja2 import Environment, FileSystemLoader, StrictUndefined

from pricemon import HOME, NAME, wording
from pricemon.dataset import SIZE_BUCKETS
from pricemon.dictionary import (
    CHANGE_FIELDS,
    DETAIL_FIELDS,
    RUN_FIELDS,
    SNAPSHOT_FIELDS,
    STATE_FILES,
    STATUS_FIELDS,
    WITNESS_FIELDS,
    Field,
)
from pricemon.display import md_code, md_text
from pricemon.lineup import CLEAN_TITLE, LINEUP_FILE, clean_list_text, load_lineup
from pricemon.moved import moved_ids
from pricemon.outputs import on_time_text, parse_iso, read_runs
from pricemon.report import Facts, collect
from pricemon.schedule import BFCM_2026_END, BFCM_2026_START, past_extra_slots
from pricemon.stores import category_title, load_stores
from pricemon.visuals import maintenance_desc

ROOT = Path(__file__).resolve().parents[2]

PLURAL = {
    "price_down": ("price drop", "price drops"),
    "price_up": ("price rise", "price rises"),
    "discount_start": ("sale started", "sales started"),
    "discount_end": ("sale ended", "sales ended"),
    "out_of_stock": ("item sold out", "items sold out"),
    "back_in_stock": ("item back in stock", "items back in stock"),
    "new": ("new product option", "new product options"),
    "removed": ("product option removed", "product options removed"),
}


def change_summary(counts: dict[str, int]) -> str:
    parts = []
    for key, (one, many) in PLURAL.items():
        n = counts.get(key, 0)
        if n:
            parts.append(f"{n:,} {one if n == 1 else many}")
    return ", ".join(parts) if parts else "no changes"


def _latest_change_row(data: Path, listed: set[str]) -> tuple[dict[str, str], str]:
    """A real change row of a listed store (never of a retired one) from the newest
    change log, and that log's day ("8 Dec 2026"; "" when there is none)."""
    files = sorted((data / "changes").glob("*/*.csv"))
    if not files:
        return {}, ""
    with files[-1].open(encoding="utf-8") as fh:
        rows = [r for r in csv.DictReader(fh) if r["store_id"] in listed]
    preferred = [r for r in rows if r["event"] in ("price_down", "discount_start")]
    return (preferred or rows or [{}])[0], _short_day(files[-1].stem)


def _short_day(iso_day: str) -> str:
    """'2026-12-08' as '8 Dec 2026'; '' when it is not a date."""
    try:
        day = datetime.strptime(iso_day, "%Y-%m-%d")
    except ValueError:
        return ""
    return f"{day.day} {day:%b %Y}"


def dictionary(f: Facts, data: Path) -> dict[str, list[dict[str, str]]]:
    snap = f.sample[0].raw if f.sample else {}
    change, _ = _latest_change_row(data, {s.id for s in f.stores})

    def table(fields: list[Field], real: dict[str, str] | None = None) -> list[dict[str, str]]:
        # "real_value": the field's value in a real row of the latest data (README
        # column "Real value", with the day of that data).
        return [
            {
                "field": name,
                "type": typ,
                "meaning": meaning,
                "real_value": (real or {}).get(name) or "(empty)",
            }
            for name, typ, meaning in fields
        ]

    return {
        "snapshot": table(SNAPSHOT_FIELDS, snap),
        "changes": table(CHANGE_FIELDS, change),
        # The files a reader of the data meets beside the two tables (dataset card).
        "runs": table(RUN_FIELDS),
        "status": table(STATUS_FIELDS),
        "detail": table(DETAIL_FIELDS),
        "witness": table(WITNESS_FIELDS),
        "state": table(STATE_FILES),
    }


def size_category(rows: int) -> str:
    """The Hugging Face size bucket of ``rows`` rows."""
    return next((label for limit, label in SIZE_BUCKETS if rows < limit), SIZE_BUCKETS[-1][1])


def screenshot_date(assets: Path) -> str:
    """The day of the run ``assets/dashboard.png`` shows ("8 December 2026"), from the
    note ``scripts/make_media.sh`` writes beside it; "" when there is none. The README
    says it under the picture: a screenshot is of one day, not live (G-30)."""
    try:
        started = json.loads((assets / "dashboard.json").read_text(encoding="utf-8"))["started_at"]
        return parse_iso(str(started)).strftime("%-d %B %Y")
    except (OSError, ValueError, KeyError, TypeError):
        return ""


def _first_day(f: Facts) -> str:
    first = f.status.get("first_run")
    return parse_iso(str(first)).strftime("%-d %b %Y") if first else ""


def context(data: Path, stores: Path, public: Path, now: datetime | None = None) -> dict[str, Any]:
    f = collect(data, stores, now or datetime.now(UTC))
    pub = yaml.safe_load(public.read_text(encoding="utf-8"))
    repo_url = f"https://github.com/{pub['repo']}"
    return {
        "f": f,
        "q": f.quality,
        "sched": f.status["schedule"],
        "on_time": dict(zip(("label", "value"), on_time_text(f.status["schedule"]), strict=True)),
        "stores": f.stores,
        "pub": pub,
        # The monitor's one name and its home (D-079), for the dataset card.
        "name": NAME,
        "home": HOME,
        "repo_url": repo_url,
        "raw": f"https://raw.githubusercontent.com/{pub['repo']}/{pub['branch']}",
        # A store that joins the data records every option as "new": a starting
        # point, told apart in the README (D-031).
        "change_summary": change_summary(
            {
                **f.change_counts,
                "new": f.change_counts.get("new", 0) - int(f.quality.get("baseline_rows") or 0),
            }
        ),
        "dictionary": dictionary(f, data),
        # The real rows of "What you get", and the day each data dictionary table's
        # "Real value" column comes from.
        "today_rows": f.sample,
        "dictionary_days": {
            "snapshot": _short_day(f.run["started_at"][:10]) if f.run else "",
            "changes": _latest_change_row(data, {s.id for s in f.stores})[1],
        },
        # The maintenance-loop picture's alt text: the same words as its <desc>.
        "loop_alt": maintenance_desc(f, read_runs(data)),
        "categories": f.categories,
        "bfcm_extra": len(past_extra_slots(BFCM_2026_START, BFCM_2026_END)),
        # Runs beyond one per due slot: started by hand, or again after a failed run.
        "extra_runs": max(0, int(f.status["runs_total"]) - int(f.status["schedule"]["slots"])),
        # The card's size bucket counts the snapshot and every change event.
        "size_category": size_category(
            f.snapshot_rows + sum(sum((r.get("events") or {}).values()) for r in read_runs(data))
        ),
        # One line under the store table: the stores that left the list since the first
        # run (retired or moved), never named, never "Store #n" (D-084).
        "left_count": f.display.left_count,
        "clean_title": CLEAN_TITLE,
        "clean_list": clean_list_text(load_lineup(data / LINEUP_FILE)),
        "left_since": _first_day(f),
        "shot_date": screenshot_date(ROOT / "assets"),
        # The categories of the stores that moved and wait for their new address (D-082):
        # the README names categories only, never a store.
        "moved_categories": moved_categories(stores),
    }


def moved_categories(stores: Path) -> list[str]:
    """One category title per moved store still listed at its old address, sorted."""
    if not stores.exists():
        return []
    moved = moved_ids(stores)
    return sorted(category_title(s.category) for s in load_stores(stores) if s.id in moved)


def render(template: Path, ctx: dict[str, Any], *, mask_store_text: bool = False) -> str:
    # Markdown output, not HTML: autoescaping would corrupt it. Table cells are
    # escaped with the `md` filter. ``mask_store_text`` blanks every store text (the
    # `md` and `mdcode` filters carry all of it, D-078) for ``check_rendered``.
    env = Environment(
        loader=FileSystemLoader(str(template.parent)),
        undefined=StrictUndefined,
        keep_trailing_newline=True,
        autoescape=False,  # noqa: S701  (Markdown, see above)
    )
    env.filters["md"] = (lambda _v: "") if mask_store_text else md_text
    env.filters["mdcode"] = (lambda _v: "") if mask_store_text else md_code
    text = env.get_template(template.name).render(**ctx)
    return "\n".join(line.rstrip() for line in text.splitlines()).strip() + "\n"


def check_rendered(template: Path, ctx: dict[str, Any]) -> None:
    """Raise ``ValueError`` when the template's own words or its rendered text use a
    word the owner's wording rule bans (``pricemon.wording``). The store's own text
    (names through `md`/`mdcode`, product links) is the store's and is left out; the
    template source is read whole, so a branch this run did not take is checked too."""
    wording.check(template.read_text(encoding="utf-8"), str(template.name))
    text = render(template, ctx, mask_store_text=True)
    text = re.sub(r"\]\([^)\s]*\)", "]()", text)  # link targets: product handles
    wording.check(text, f"rendered {template.name}")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("--data", type=Path, default=ROOT / "data")
    p.add_argument("--stores", type=Path, default=ROOT / "config" / "stores.yml")
    p.add_argument("--public", type=Path, default=ROOT / "config" / "public.yml")
    p.add_argument("--templates", type=Path, default=ROOT / "templates")
    p.add_argument("--out", type=Path, default=ROOT)
    a = p.parse_args(argv)
    ctx = context(a.data, a.stores, a.public)
    targets = {"README.md.j2": a.out / "README.md", "DATASET_CARD.md.j2": a.data / "README.md"}
    # Every template is checked before any file is written: a banned word fails the run.
    for name in targets:
        if (a.templates / name).exists():
            check_rendered(a.templates / name, ctx)
    for name, target in targets.items():
        source = a.templates / name
        if source.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(render(source, ctx), encoding="utf-8")
            print(target)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
