"""Write the public proof/ folder from the battle's aggregates (docs/battle.md, "Proof").

    python -m pricemon.battle.proof            # write proof/README.md, history.csv, trend.svg
    python -m pricemon.battle.proof --check    # exit 1 when the committed files differ

Inputs are the public aggregates only: ``proof/runs/<id>.json`` (one per published run,
from ``battle.metrics``) and ``proof/stores.json`` (the store list's counts per tier and
category, from ``battle.storelist``). Nothing here is typed by hand, and nothing names a
store: tiers and categories only. Every interval is a 95 % Wilson score interval from the
run's own counts. The picture sits on the light canvas (#F3F8F7) with white cards; its
animation stops under ``prefers-reduced-motion`` and its resting state is the final frame.
"""

from __future__ import annotations

import argparse
import csv
import html
import io
import json
import sys
from datetime import date
from pathlib import Path
from typing import Any

from pricemon import wording
from pricemon.battle.outcomes import FLAGS, OUTCOMES
from pricemon.battle.storelist import MIN_PER_TIER, TARGET_STORES, TIER_TITLES, TIERS
from pricemon.visuals import ACCENT, AMBER, BG, BODY, BORDER, GOOD, PANEL, QUIET, TEXT

ROOT = Path(__file__).resolve().parents[3]
PROOF = ROOT / "proof"
RUNS = PROOF / "runs"
STORES = PROOF / "stores.json"
OUTCOME_TITLES = {
    "ok": "ok",
    "partial": "partial",
    "rate_limited": "rate-limited",
    "blocked": "blocked",
    "closed": "closed",
    "no_products_json": "no /products.json",
    "parse_error": "parse error",
    "wrong_currency": "wrong currency",
    "held": "held by a check",
    "crash": "crash",
    "not_reached": "not reached",
}
TIER_COLOURS = {"T1": GOOD, "T2": ACCENT, "T3": "#4F6BB0", "T4": AMBER, "T5": "#B5475A"}
COLUMNS = [
    "run",
    "date",
    "stores_listed",
    "stores_read",
    "stores_reached",
    "ok",
    "ok_rate",
    "ok_low95",
    "ok_high95",
    *[f"outcome_{o}" for o in OUTCOMES],
    "bugs",
    "review",
    *[f"flag_{f}" for f in FLAGS],
    *[f"{t}_{k}" for t in TIERS for k in ("reached", "ok", "ok_rate", "ok_low95", "ok_high95")],
    "requests",
    "rows_read",
    "shards_planned",
    "shards_reported",
    "actions_minutes",
    "file",
]


def load_runs(folder: Path = RUNS) -> list[dict[str, Any]]:
    runs = [json.loads(p.read_text("utf-8")) for p in sorted(folder.glob("*.json"))]
    return sorted(runs, key=lambda r: (r["date"], r["run"]))


def load_stores(path: Path = STORES) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(path.read_text("utf-8"))
    return data


def pct(x: float | None, digits: int = 1) -> str:
    if x is None:
        return "-"
    text = f"{100 * x:.{digits}f}".rstrip("0").rstrip(".")
    return f"{text}%"


def interval(r: dict[str, Any]) -> str:
    """ "93.1% (412 of 442; 90.4% to 95.1%)", or "-" when nothing was counted."""
    if not r or not r.get("n"):
        return "-"
    return f"{pct(r['rate'])} ({r['k']:,} of {r['n']:,}; {pct(r['low95'])} to {pct(r['high95'])})"


def day_text(d: str) -> str:
    x = date.fromisoformat(d)
    return f"{x.day} {x:%b %Y}"


def history_rows(runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for r in runs:
        row: dict[str, Any] = {
            "run": r["run"],
            "date": r["date"],
            "stores_listed": r["stores_listed"],
            "stores_read": r["stores_read"],
            "stores_reached": r["stores_reached"],
            "ok": r["ok"]["k"],
            "ok_rate": r["ok"]["rate"],
            "ok_low95": r["ok"]["low95"],
            "ok_high95": r["ok"]["high95"],
            "bugs": r["bugs"],
            "review": r["review"],
            "requests": r["requests"],
            "rows_read": r["rows_read"],
            "shards_planned": r["shards"]["planned"],
            "shards_reported": r["shards"]["reported"],
            "actions_minutes": (r.get("actions") or {}).get("minutes"),
            "file": f"proof/runs/{r['run']}.json",
        }
        for o in OUTCOMES:
            row[f"outcome_{o}"] = r["outcomes"].get(o, 0)
        for f in FLAGS:
            row[f"flag_{f}"] = r["flags"].get(f, 0)
        for t in TIERS:
            g = r["tiers"][t]
            row[f"{t}_reached"] = g["reached"]
            row[f"{t}_ok"] = g["ok"]["k"]
            row[f"{t}_ok_rate"] = g["ok"]["rate"]
            row[f"{t}_ok_low95"] = g["ok"]["low95"]
            row[f"{t}_ok_high95"] = g["ok"]["high95"]
        out.append(row)
    return out


def history_csv(runs: list[dict[str, Any]]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=COLUMNS, lineterminator="\n")
    w.writeheader()
    for row in history_rows(runs):
        w.writerow({k: "" if row.get(k) is None else row[k] for k in COLUMNS})
    return buf.getvalue()


# -- README ------------------------------------------------------------------------------


def _short(n: int, want: int) -> str:
    return "enough" if n >= want else f"{want - n:,} short"


def _store_section(st: dict[str, Any]) -> list[str]:
    tiers, by = st["tiers"], st["by_tier_category"]
    cats = sorted(st["categories"])
    lines = [
        "## The store list",
        "",
        f"Built on {day_text(st['built'])}: {st['stores']:,} Shopify stores, every one with a "
        "Terms of Service reading of `no_ban` from F1's own Terms pipeline, dated "
        + (
            f"{day_text(st['terms_checked_from'])} to {day_text(st['terms_checked_to'])}."
            if st.get("terms_checked_from")
            else "(none yet)."
        )
        + " The list itself is private; these are its counts.",
        "",
        "| Tier | Stores | Wanted |",
        "|---|---|---|",
    ]
    for t in TIERS:
        title = st["tier_titles"].get(t, TIER_TITLES[t])
        n = tiers.get(t, 0)
        lines.append(f"| {t} {title} | {n:,} | {MIN_PER_TIER} ({_short(n, MIN_PER_TIER)}) |")
    total = st["stores"]
    lines.append(f"| All | {total:,} | {TARGET_STORES:,} ({_short(total, TARGET_STORES)}) |")
    lines += ["", "| Category | " + " | ".join(TIERS) + " | All |"]
    lines.append("|---" * (len(TIERS) + 2) + "|")
    for c in cats:
        cells = [str(by.get(t, {}).get(c, 0)) for t in TIERS]
        total_c = st["categories"][c]
        lines.append(f"| {c.replace('_', ' ')} | " + " | ".join(cells) + f" | {total_c} |")
    return [*lines, ""]


def _runs_section(runs: list[dict[str, Any]]) -> list[str]:
    lines = ["## Runs", ""]
    if not runs:
        return [*lines, "No battle run is published yet.", ""]
    lines += [
        "| Run | Stores read | Reached | Ok (95% interval) | Crashes | Bugs flagged | "
        "For review | Requests | Actions minutes |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for r in runs:
        mins = (r.get("actions") or {}).get("minutes")
        lines.append(
            f"| [{day_text(r['date'])}](runs/{r['run']}.json) | {r['stores_read']:,} of "
            f"{r['stores_listed']:,} | {r['stores_reached']:,} | {interval(r['ok'])} | "
            f"{r['outcomes'].get('crash', 0)} | {r['bugs']} | {r['review']} | "
            f"{r['requests']:,} | {'-' if mins is None else mins} |"
        )
    return [*lines, ""]


def _newest_section(r: dict[str, Any]) -> list[str]:
    lines = [
        f"## Newest run: {day_text(r['date'])}",
        "",
        "Outcomes per tier (counts; the ok share of the stores reached with its 95% interval).",
        "",
        "| Tier | Reached | Ok | " + " | ".join(OUTCOME_TITLES[o] for o in OUTCOMES[1:]) + " |",
        "|---" * (len(OUTCOMES) + 2) + "|",
    ]
    for t in TIERS:
        g = r["tiers"][t]
        cells = [str(g["outcomes"].get(o, 0)) for o in OUTCOMES[1:]]
        head = f"| {t} | {g['reached']} | {interval(g['ok'])} | "
        lines.append(head + " | ".join(cells) + " |")
    lines += [
        "",
        "| Category | Reached | Ok | Bugs flagged | For review |",
        "|---|---|---|---|---|",
    ]
    for c, g in r["categories"].items():
        lines.append(
            f"| {c.replace('_', ' ')} | {g['reached']} | {interval(g['ok'])} | {g['bugs']} | "
            f"{g['review']} |"
        )
    flags = r.get("flags") or {}
    lines += [
        "",
        "Flags (each is a store in the private record; docs/battle.md says what each means): "
        + (", ".join(f"{k} {v}" for k, v in flags.items()) if flags else "none")
        + ".",
        "",
    ]
    return lines


def readme(runs: list[dict[str, Any]], st: dict[str, Any]) -> str:
    alt = alt_text(runs, st)
    lines = [
        "# Proof: the F1 weekly battle",
        "",
        "This folder is written by `python -m pricemon.battle.proof` from the battle's public "
        "aggregates (`proof/runs/*.json`, `proof/stores.json`) and is never edited by hand. "
        "Method, tiers and outcomes: [docs/battle.md](../docs/battle.md). Every interval is a "
        "95% Wilson score interval from the run's own counts. Stores are counted by tier and "
        "category; none is named here. The same rows, with every count, are in "
        "[history.csv](history.csv).",
        "",
        '<p align="center">',
        f'  <img src="trend.svg" width="760" alt="{html.escape(alt, quote=True)}">',
        "</p>",
        "",
        *_store_section(st),
        *_runs_section(runs),
        *(_newest_section(runs[-1]) if runs else []),
    ]
    text = "\n".join(lines).rstrip() + "\n"
    wording.check(text, "proof/README.md")
    return text


# -- the picture -------------------------------------------------------------------------

W, H = 1000, 460
CSS = f"""
.t{{fill:{TEXT}}}.b{{fill:{BODY}}}.q{{fill:{QUIET}}}
text{{font-family:system-ui,-apple-system,"Segoe UI",sans-serif}}
.h{{font-size:30px;font-weight:700}}.s{{font-size:22px}}.n{{font-size:20px;font-variant-numeric:tabular-nums}}
.draw{{stroke-dasharray:1600;stroke-dashoffset:0;animation:draw 2.4s ease-out both}}
.grow{{transform-box:fill-box;transform-origin:bottom;animation:grow 1.2s ease-out both}}
@keyframes draw{{from{{stroke-dashoffset:1600}}to{{stroke-dashoffset:0}}}}
@keyframes grow{{from{{transform:scaleY(0)}}to{{transform:scaleY(1)}}}}
@media (prefers-reduced-motion:reduce){{*{{animation:none!important}}
.draw{{stroke-dashoffset:0!important}}.grow{{transform:none!important}}}}
"""


def alt_text(runs: list[dict[str, Any]], st: dict[str, Any]) -> str:
    if not runs:
        return (
            f"F1 weekly battle store list built {day_text(st['built'])}: {st['stores']:,} stores "
            "in five tiers ("
            + ", ".join(f"{t} {st['tiers'].get(t, 0)}" for t in TIERS)
            + f", {MIN_PER_TIER} wanted in each); no battle run published yet."
        )
    r = runs[-1]
    return (
        f"F1 weekly battle, {len(runs)} run(s) from {day_text(runs[0]['date'])} to "
        f"{day_text(r['date'])}: in the newest, {interval(r['ok'])} of the stores reached "
        f"were read ok, {r['outcomes'].get('crash', 0)} crashed, {r['bugs']} bugs flagged."
    )


def _e(x: object) -> str:
    return html.escape(str(x), quote=True)


def _bars(st: dict[str, Any]) -> str:
    """The store list per tier against the 150 wanted in each (no run yet)."""
    top = max([MIN_PER_TIER, *[st["tiers"].get(t, 0) for t in TIERS]])
    x0, y0, bw, gap, hmax = 110, 380, 120, 50, 220
    want_y = y0 - hmax * MIN_PER_TIER / top
    out = [
        f'<line x1="{x0 - 20}" y1="{want_y:.1f}" x2="{x0 + 5 * (bw + gap) - gap + 20}" '
        f'y2="{want_y:.1f}" stroke="{QUIET}" stroke-width="2" stroke-dasharray="8 8"/>',
        f'<text class="q n" x="{x0 + 5 * (bw + gap) - gap + 20}" y="{want_y - 10:.1f}" '
        f'text-anchor="end">{MIN_PER_TIER} wanted per tier</text>',
    ]
    for i, t in enumerate(TIERS):
        n = st["tiers"].get(t, 0)
        h = hmax * n / top
        x = x0 + i * (bw + gap)
        out.append(
            f'<rect class="grow" x="{x}" y="{y0 - h:.1f}" width="{bw}" height="{h:.1f}" rx="6" '
            f'fill="{TIER_COLOURS[t]}"/>'
            f'<text class="t n" x="{x + bw / 2}" y="{y0 - h - 10:.1f}" '
            f'text-anchor="middle">{n}</text>'
            f'<text class="b s" x="{x + bw / 2}" y="{y0 + 30}" text-anchor="middle">{t}</text>'
        )
    return "".join(out)


def _lines(runs: list[dict[str, Any]]) -> str:
    """The ok share per tier, one line per tier, run by run."""
    x0, x1, y0, y1 = 110, 760, 380, 130
    n = len(runs)

    def x(i: int) -> float:
        return x0 if n == 1 else x0 + (x1 - x0) * i / (n - 1)

    def y(v: float) -> float:
        return y0 - (y0 - y1) * v

    out = []
    for v in (0.0, 0.5, 1.0):
        out.append(
            f'<line x1="{x0}" y1="{y(v):.1f}" x2="{x1}" y2="{y(v):.1f}" stroke="{BORDER}" '
            f'stroke-width="2"/><text class="q n" x="{x0 - 12}" y="{y(v) + 7:.1f}" '
            f'text-anchor="end">{pct(v, 0)}</text>'
        )
    for j, t in enumerate(TIERS):
        pts = [
            (x(i), y(r["tiers"][t]["ok"]["rate"]))
            for i, r in enumerate(runs)
            if r["tiers"][t]["ok"]["rate"] is not None
        ]
        if not pts:
            continue
        path = " ".join(f"{px:.1f},{py:.1f}" for px, py in pts)
        out.append(
            f'<polyline class="draw" points="{path}" fill="none" stroke="{TIER_COLOURS[t]}" '
            f'stroke-width="4" stroke-linejoin="round"/>'
            + "".join(
                f'<circle cx="{px:.1f}" cy="{py:.1f}" r="6" fill="{TIER_COLOURS[t]}"/>'
                for px, py in pts
            )
            + f'<text class="b s" x="{x1 + 30}" y="{150 + 44 * j}">{t} {_e(TIER_TITLES[t])}</text>'
            + f'<rect x="{x1 + 6}" y="{136 + 44 * j}" width="16" height="16" rx="4" '
            f'fill="{TIER_COLOURS[t]}"/>'
        )
    out.append(
        f'<text class="q n" x="{x0}" y="{y0 + 40}">{_e(day_text(runs[0]["date"]))}</text>'
        f'<text class="q n" x="{x1}" y="{y0 + 40}" text-anchor="end">'
        f"{_e(day_text(runs[-1]['date']))}</text>"
    )
    return "".join(out)


def trend_svg(runs: list[dict[str, Any]], st: dict[str, Any]) -> str:
    if runs:
        title = "Stores read ok per tier, run by run"
        sub = (
            f"Newest run {day_text(runs[-1]['date'])}: {interval(runs[-1]['ok'])} ok, "
            f"{runs[-1]['outcomes'].get('crash', 0)} crashes, {runs[-1]['bugs']} bugs flagged"
        )
        body = _lines(runs)
    else:
        title = "The battle store list per tier"
        sub = f"{st['stores']:,} stores of {TARGET_STORES:,} wanted; no battle run published yet"
        body = _bars(st)
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" '
        f'height="{H}" role="img" aria-labelledby="title desc">'
        f'<title id="title">F1 weekly battle: {_e(title)}</title>'
        f'<desc id="desc">{_e(alt_text(runs, st))}</desc><style>{CSS}</style>'
        f'<rect x="0" y="0" width="{W}" height="{H}" fill="{BG}"/>'
        f'<rect x="20" y="20" width="{W - 40}" height="{H - 40}" rx="14" fill="{PANEL}" '
        f'stroke="{BORDER}" stroke-width="2"/>'
        f'<text class="t h" x="56" y="74">{_e(title)}</text>'
        f'<text class="b s" x="56" y="108">{_e(sub)}</text>'
        f"{body}</svg>\n"
    )
    wording.check(alt_text(runs, st) + title + sub, "proof/trend.svg")
    return svg


def render(runs_dir: Path = RUNS, stores: Path = STORES) -> dict[str, str]:
    runs = load_runs(runs_dir)
    st = load_stores(stores)
    return {
        "README.md": readme(runs, st),
        "history.csv": history_csv(runs),
        "trend.svg": trend_svg(runs, st),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--proof", type=Path, default=PROOF)
    parser.add_argument("--check", action="store_true", help="fail when the files differ")
    args = parser.parse_args(argv)
    files = render(args.proof / "runs", args.proof / "stores.json")
    stale = [n for n, text in files.items() if _read(args.proof / n) != text]
    if args.check:
        if stale:
            print(f"proof/ is not what the generator writes: {', '.join(stale)}")
            return 1
        print("proof/ matches its generator")
        return 0
    for name, text in files.items():
        (args.proof / name).write_text(text, encoding="utf-8")
    print(f"proof/: wrote {', '.join(files)}")
    return 0


def _read(path: Path) -> str | None:
    return path.read_text("utf-8") if path.is_file() else None


if __name__ == "__main__":
    sys.exit(main())
