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
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml
from jinja2 import Environment, FileSystemLoader, StrictUndefined

from pricemon.outputs import on_time_text
from pricemon.report import EVENT_WORDS, Facts, collect
from pricemon.schedule import BFCM_2026_END, BFCM_2026_START, past_extra_slots

ROOT = Path(__file__).resolve().parents[2]

SNAPSHOT_FIELDS = [
    ("store_id", "text", "Store, as listed in `config/stores.yml`"),
    ("product_id", "integer", "The store's product id"),
    ("variant_id", "integer", "The store's id for this option (size, colour); unique per store"),
    ("handle", "text", "Product address: `https://<store>/products/<handle>`"),
    ("product_title", "text", "Product name as shown by the store"),
    ("variant_title", "text", "Option name (`Default Title` when there is only one)"),
    ("price_cents", "integer", "Current price in US cents"),
    ("compare_at_cents", "integer or empty", '"Was" price in US cents when on sale, else empty'),
    ("available", "true/false", "In stock"),
    ("valid_from", "UTC time", "When this price and stock state was first seen"),
]
CHANGE_FIELDS = [
    ("observed_at", "UTC time", "Run that saw the change"),
    ("store_id", "text", "Store"),
    ("variant_id", "integer", "Product option"),
    ("product_title", "text", "Product name"),
    ("event", "text", "One of: " + ", ".join(f"`{k}`" for k in EVENT_WORDS)),
    ("old_price_cents", "integer or empty", "Price before, US cents"),
    ("new_price_cents", "integer or empty", "Price after, US cents"),
    ("old_compare_at_cents", "integer or empty", '"Was" price before'),
    ("new_compare_at_cents", "integer or empty", '"Was" price after'),
    ("price_change_pct", "number or empty", "Price change in percent, for price events"),
]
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

    def table(fields: list[tuple[str, str, str]], example: dict[str, str]) -> list[dict[str, str]]:
        return [
            {
                "field": name,
                "type": typ,
                "meaning": meaning,
                "example": example.get(name) or "(empty)",
            }
            for name, typ, meaning in fields
        ]

    return {"snapshot": table(SNAPSHOT_FIELDS, snap), "changes": table(CHANGE_FIELDS, change)}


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
        # The newest retirement date, said once above the folded list of retired stores.
        "retired_newest": _newest_retirement(f),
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
