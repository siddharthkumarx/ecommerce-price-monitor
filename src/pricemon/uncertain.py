"""Uncertain stores: the listed stores the owner's order of 13 Dec 2026 takes off (D-086).

    python -m pricemon.uncertain [--data data] [--stores config/stores.yml] [--runs 14]

A listed store is uncertain when, in the last ``RUNS`` runs, it had a 429, a block (a
401, 403 or challenge), a hold, a move or redirect off its address, a currency doubt
(its prices moved at once, or non-US-dollar prices, or no dollar proof) or missed being
published for a reason of its own. The run's own detail file (``data/runs/<year>/<run>.json``)
says which. A run-wide incident counts for no store, as in Part B's bench
(``lineup.countable``: a run held or failed as a whole, or whose edge throttled a request
class, halted or was refused): on 3, 5 and 6 Dec 2026 our own pace (INC-014, INC-015) made
the shared Shopify edge answer 429 to most stores at once.

The command prints one line per uncertain store with its signals and the runs; it changes
nothing. A store is retired by hand (``python -m pricemon.retire``).
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Iterable, Mapping, Sequence
from datetime import date
from pathlib import Path
from typing import Any

from pricemon.lineup import countable
from pricemon.stores import load_stores

RUNS = 14
BLOCK_CODES = ("401", "403")
BLOCK_WORDS = ("block", "challenge", "captcha")
MOVE_WORDS = ("host outside config", "redirect", "moved")
CURRENCY_WORDS = ("currency", "dollar")


def signals(store: Mapping[str, Any]) -> list[str]:
    """The kinds of doubt one store's entry of a run's detail file shows."""
    out: list[str] = []
    codes = [str(e[2]) for e in store.get("request_log") or [] if len(e) > 2]
    causes = [str(c) for c in store.get("retry_causes") or []]
    reason = str(store.get("reason") or "").lower()
    status = str(store.get("status") or "")
    if "429" in codes or any("429" in c for c in causes) or store.get("class_wide_429s"):
        out.append("429")
    elif store.get("retries"):
        out.append("retry")
    if any(c in BLOCK_CODES for c in codes) or any(w in reason for w in BLOCK_WORDS):
        out.append("block")
    if status == "held":
        out.append("hold")
    if status == "moved" or any(w in reason for w in MOVE_WORDS):
        out.append("move")
    currencies = set(store.get("currencies") or [])
    if (
        store.get("currency_signal")
        or (currencies and currencies != {"USD"})
        or any(w in reason for w in CURRENCY_WORDS)
    ):
        out.append("currency")
    if store.get("js_memory") or store.get("witness_deferred") or store.get("late_retry"):
        out.append("second source deferred")
    if status in ("failed", "resting", "quarantined", "excluded"):
        out.append("not published")
    return out


def detail_path(data: Path, run_id: str) -> Path:
    return data / "runs" / run_id[:4] / f"{run_id}.json"


def uncertain(
    runs: Sequence[Mapping[str, Any]],
    details: Mapping[str, Mapping[str, Any]],
    listed: Iterable[str],
) -> dict[str, dict[str, list[str]]]:
    """Store id -> signal -> the run ids that showed it, for the listed stores with any
    signal in a run that counts. ``details``: run id -> that run's detail file."""
    ids = set(listed)
    out: dict[str, dict[str, list[str]]] = {}
    for run in runs:
        if not countable(run):
            continue
        rid = str(run["run_id"])
        stores = (details.get(rid) or {}).get("stores") or []
        if isinstance(stores, Mapping):
            stores = list(stores.values())
        for s in stores:
            sid = str(s.get("store_id"))
            if sid not in ids:
                continue
            for kind in signals(s):
                out.setdefault(sid, {}).setdefault(kind, []).append(rid)
    return out


def load(
    data: Path, last: int = RUNS, until: str | None = None
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """The last ``last`` run records (up to run id ``until``) and their detail files."""
    lines = (data / "runs.jsonl").read_text(encoding="utf-8").splitlines()
    runs = [json.loads(x) for x in lines if x.strip()]
    if until is not None:
        runs = [r for r in runs if str(r["run_id"]) <= until]
    runs = runs[-last:]
    details: dict[str, dict[str, Any]] = {}
    for r in runs:
        p = detail_path(data, str(r["run_id"]))
        if p.exists():
            details[str(r["run_id"])] = json.loads(p.read_text(encoding="utf-8"))
    return runs, details


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("--data", type=Path, default=Path("data"))
    p.add_argument("--stores", type=Path, default=Path("config/stores.yml"))
    p.add_argument("--runs", type=int, default=RUNS)
    p.add_argument("--until", help="the newest run id to read (default: the newest)")
    a = p.parse_args(argv)
    runs, details = load(a.data, a.runs, a.until)
    listed = [s.id for s in load_stores(a.stores, date.max)]
    found = uncertain(runs, details, listed)
    counted = sum(1 for r in runs if countable(r))
    print(f"{len(found)} uncertain of {len(listed)} listed, {counted} of {len(runs)} runs counted")
    for sid, kinds in sorted(found.items()):
        print(sid + ": " + "; ".join(f"{k} ({', '.join(v)})" for k, v in sorted(kinds.items())))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
