"""A battle run's numbers: public aggregates and the private record (docs/battle.md, "Metrics").

    python -m pricemon.battle.metrics --in DIR --id battle-2026-12-12 --date 2026-12-12 \
        --public proof/runs --private VAULT/f1/2026-12-12 [--actions actions.json]

Merges the shards' per-store files (``shard-<k>.jsonl``), then writes:

* public, ``proof/runs/<id>.json``: counts per outcome, tier and category, rates with
  95 % Wilson score intervals, flags by kind and tier, requests, rows, time per store,
  the shards that reported and the Actions minutes. No host, store id or reason.
* private, ``<vault>/f1/<date>/``: ``stores.jsonl`` (one line per store, as the shards
  wrote it) and ``metrics.json`` (the public numbers plus every flagged store and the
  outcome details).

Exit 2 (nothing written) when no shard reported a store, or the run reached under
``MIN_REACHED`` of the stores listed: such a run is held, not published. Its shard files
stay in the vault's staging folder, where the reason can be read.
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
from collections import Counter
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from pricemon.battle import vault
from pricemon.battle.outcomes import BUG_FLAGS, FLAGS, OUTCOMES, REACHED, REVIEW_FLAGS
from pricemon.battle.storelist import TIERS

Z95 = 1.959963984540054
# A run that reaches under this share of the listed stores is held, not published.
MIN_REACHED = 0.70


def wilson(k: int, n: int, z: float = Z95) -> tuple[float, float] | None:
    """The 95 % Wilson score interval of ``k`` successes in ``n`` trials (None if n=0)."""
    if n <= 0:
        return None
    p = k / n
    den = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / den
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return max(0.0, centre - half), min(1.0, centre + half)


def rate(k: int, n: int) -> dict[str, Any]:
    ci = wilson(k, n)
    return {
        "k": k,
        "n": n,
        "rate": round(k / n, 4) if n else None,
        "low95": round(ci[0], 4) if ci else None,
        "high95": round(ci[1], 4) if ci else None,
    }


def _spread(values: list[float]) -> dict[str, float | None]:
    if not values:
        return {"median": None, "p95": None, "max": None}
    ordered = sorted(values)
    p95 = ordered[min(len(ordered) - 1, math.ceil(0.95 * len(ordered)) - 1)]
    return {
        "median": round(statistics.median(ordered), 1),
        "p95": round(p95, 1),
        "max": round(ordered[-1], 1),
    }


def _group(rows: list[dict[str, Any]]) -> dict[str, Any]:
    reached = [r for r in rows if r["outcome"] in REACHED]
    outcomes = Counter(r["outcome"] for r in rows)
    flags = Counter(f["kind"] for r in rows for f in r.get("flags") or [])
    return {
        "stores": len(rows),
        "reached": len(reached),
        "outcomes": {o: outcomes.get(o, 0) for o in OUTCOMES if outcomes.get(o)},
        "ok": rate(outcomes.get("ok", 0), len(reached)),
        "crash": rate(outcomes.get("crash", 0), len(reached)),
        "bugs": sum(flags.get(k, 0) for k in BUG_FLAGS),
        "review": sum(flags.get(k, 0) for k in REVIEW_FLAGS),
        "flags": {k: flags[k] for k in FLAGS if flags.get(k)},
    }


def merge(folder: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """(per-store rows, shard summaries) of every shard file under ``folder``."""
    rows: list[dict[str, Any]] = []
    shards: list[dict[str, Any]] = []
    for path in sorted(folder.rglob("shard-*.jsonl")):
        rows += vault.read_jsonl(path)
        meta = path.with_suffix(".json")
        if meta.is_file():
            shards.append(json.loads(meta.read_text("utf-8")))
    seen: set[str] = set()
    unique = []
    for r in rows:  # a store read twice (a shard re-run) counts once: its first result
        if r["id"] not in seen:
            seen.add(r["id"])
            unique.append(r)
    return unique, shards


def aggregate(
    rows: list[dict[str, Any]],
    shards: Iterable[dict[str, Any]],
    *,
    run_id: str,
    day: str,
    listed: int | None = None,
    meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """The public numbers of a run: counts, rates and intervals; no store named."""
    shards = list(shards)
    whole = _group(rows)
    planned = max((int(s.get("shards") or 0) for s in shards), default=0)
    reached = [r for r in rows if r["outcome"] in REACHED]
    holds: Counter[str] = Counter(h for s in shards for h in s.get("run_holds") or [])
    return {
        "run": run_id,
        "date": day,
        "kind": "battle",
        **(meta or {}),
        "stores_listed": listed if listed is not None else len(rows),
        "stores_read": len(rows),
        "stores_reached": len(reached),
        **{k: whole[k] for k in ("outcomes", "ok", "crash", "bugs", "review", "flags")},
        "tiers": {t: _group([r for r in rows if r["tier"] == t]) for t in TIERS},
        "categories": {
            c: _group([r for r in rows if r["category"] == c])
            for c in sorted({r["category"] for r in rows})
        },
        "rows_read": sum(int(r.get("rows") or 0) for r in rows),
        "requests": sum(int(r.get("requests") or 0) for r in rows),
        "requests_per_store": _spread([float(r.get("requests") or 0) for r in reached]),
        "time_per_store_s": _spread([float(r.get("time_s") or 0) for r in reached]),
        "shards": {"planned": planned, "reported": len(shards)},
        "run_holds": dict(sorted(holds.items())),
    }


def private_record(public: dict[str, Any], rows: list[dict[str, Any]]) -> dict[str, Any]:
    """The vault's metrics.json: the public numbers, every flagged store, the details."""
    details = Counter(
        f"{r['outcome']}: {r['detail']}" if r.get("detail") else r["outcome"] for r in rows
    )
    return {
        **public,
        "flagged": [
            {k: r.get(k) for k in ("id", "host", "tier", "category", "outcome", "reason", "flags")}
            for r in rows
            if r.get("flags")
        ],
        "outcome_details": dict(sorted(details.items())),
        # The review queue: every content-screen hold with the titles that fired, for a
        # one-line label each (a real exclusion or a false positive, D-039); the owner
        # has the final say.
        "review_content_screen": [
            {k: r.get(k) for k in ("id", "host", "tier", "category", "content_flags")}
            for r in rows
            if r.get("detail") == "content screen"
        ],
    }


def private_dir(day_dir: Path, run_id: str) -> Path:
    """``f1/<date>/`` for the day's first run, ``f1/<date>/<run>/`` for a later one: a
    re-run the same day never writes over the first one's results."""
    return day_dir / run_id if (day_dir / "stores.jsonl").exists() else day_dir


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--in", dest="src", type=Path, required=True, help="the shard files")
    parser.add_argument("--id", required=True)
    parser.add_argument("--date", required=True)
    parser.add_argument("--public", type=Path, required=True, help="proof/runs")
    parser.add_argument("--private", type=Path, required=True, help="the vault's f1/<date>")
    parser.add_argument("--listed", type=int)
    parser.add_argument("--actions", type=Path, help="Actions minutes (battle.actions)")
    parser.add_argument("--commit")
    parser.add_argument("--run-url")
    args = parser.parse_args(argv)
    rows, shards = merge(args.src)
    listed = args.listed or len(rows)
    reached = sum(1 for r in rows if r["outcome"] in REACHED)
    if not rows or reached < MIN_REACHED * listed:
        print(f"battle: held, {reached} of {listed} stores reached; nothing is published")
        return 2
    meta: dict[str, Any] = {"commit": args.commit, "run_url": args.run_url}
    if args.actions and args.actions.is_file():
        meta["actions"] = json.loads(args.actions.read_text("utf-8"))
    public = aggregate(rows, shards, run_id=args.id, day=args.date, listed=args.listed, meta=meta)
    private = private_dir(args.private, args.id)
    vault.write_jsonl(private / "stores.jsonl", rows)
    vault.write_json(private / "metrics.json", private_record(public, rows))
    vault.write_json(args.public / f"{args.id}.json", public)
    print(
        json.dumps(
            {"run": args.id, "stores": len(rows), "outcomes": public["outcomes"]}, sort_keys=True
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
