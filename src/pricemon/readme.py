"""Render README.md and the dataset card from templates and the latest real run.

    python -m pricemon.readme [--data data] [--stores config/stores.yml]

Run by the daily workflow after every run, so the README's numbers, sample rows
and "What changed today" always match the newest data. Templates live in
``templates/``; the rendered files must never contain template syntax, HTML
comments or placeholders (tests/test_readme.py).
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
from pricemon.outputs import on_time_text, parse_iso, read_runs
from pricemon.report import Facts, collect
from pricemon.schedule import BFCM_2026_END, BFCM_2026_START, past_extra_slots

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


def _latest_change_row(data: Path, listed: set[str]) -> dict[str, str]:
    """An example change row of a listed store (never of a retired one)."""
    files = sorted((data / "changes").glob("*/*.csv"))
    if not files:
        return {}
    with files[-1].open(encoding="utf-8") as fh:
        rows = [r for r in csv.DictReader(fh) if r["store_id"] in listed]
    preferred = [r for r in rows if r["event"] in ("price_down", "discount_start")]
    return (preferred or rows or [{}])[0]


def dictionary(f: Facts, data: Path) -> dict[str, list[dict[str, str]]]:
    snap = f.sample[0].raw if f.sample else {}
    change = _latest_change_row(data, {s.id for s in f.stores})

    def table(fields: list[Field], example: dict[str, str] | None = None) -> list[dict[str, str]]:
        return [
            {
                "field": name,
                "type": typ,
                "meaning": meaning,
                "example": (example or {}).get(name) or "(empty)",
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


def _newest_retirement(f: Facts) -> str:
    if not f.retired:
        return ""
    on = max(r.retired_on for r in f.retired)
    return f"{on.day} {on:%b %Y}"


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
        "repo_url": repo_url,
        "raw": f"https://raw.githubusercontent.com/{pub['repo']}/{pub['branch']}",
        # A store read for the first time records every option as "new": a starting
        # point, told apart in the README (D-031).
        "change_summary": change_summary(
            {
                **f.change_counts,
                "new": f.change_counts.get("new", 0) - int(f.quality.get("baseline_rows") or 0),
            }
        ),
        "dictionary": dictionary(f, data),
        "categories": f.categories,
        "bfcm_extra": len(past_extra_slots(BFCM_2026_START, BFCM_2026_END)),
        # Runs beyond one per due slot: started by hand, or again after a failed run.
        "extra_runs": max(0, int(f.status["runs_total"]) - int(f.status["schedule"]["slots"])),
        # The card's size bucket counts the snapshot and every change event.
        "size_category": size_category(
            f.snapshot_rows + sum(sum((r.get("events") or {}).values()) for r in read_runs(data))
        ),
        # The newest retirement date, said once above the folded list of retired stores.
        "retired_newest": _newest_retirement(f),
        "shot_date": screenshot_date(ROOT / "assets"),
    }


# Characters that mean something to GitHub's Markdown inside a table cell or a link
# label. A product or option name is the store's text: it is shown as text, whatever
# it holds (grade review G-02).
_MD_SPECIAL = re.compile(r"([\\`*_\[\]<>|~$])")
_WWW = re.compile(r"(?i)\b(www)\.")


def md_text(value: object) -> str:
    """Text for a Markdown table cell or link label: on one line, every character
    Markdown would read (emphasis, links, code, HTML, a cell border, maths) escaped,
    and a bare web address left as text, not made into a link."""
    text = _MD_SPECIAL.sub(r"\\\1", " ".join(str(value).split()))
    text = _WWW.sub(r"\1\\.", text.replace("://", "\\://"))
    # GitHub links anything shaped like an e-mail address after it has read the
    # escapes; only an invisible word joiner after the "@" keeps it text.
    return text.replace("@", "@\u2060")


def md_code(value: object) -> str:
    """Text for a code span in a table cell: on one line, no backtick to end the span,
    no cell border."""
    return " ".join(str(value).split()).replace("`", "'").replace("|", "\\|")


def render(template: Path, ctx: dict[str, Any]) -> str:
    # Markdown output, not HTML: autoescaping would corrupt it. Table cells are
    # escaped with the `md` filter.
    env = Environment(
        loader=FileSystemLoader(str(template.parent)),
        undefined=StrictUndefined,
        keep_trailing_newline=True,
        autoescape=False,  # noqa: S701  (Markdown, see above)
    )
    env.filters["md"] = md_text
    env.filters["mdcode"] = md_code
    text = env.get_template(template.name).render(**ctx)
    return "\n".join(line.rstrip() for line in text.splitlines()).strip() + "\n"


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
    for name, target in targets.items():
        source = a.templates / name
        if source.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(render(source, ctx), encoding="utf-8")
            print(target)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
