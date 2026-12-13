"""Read one battle shard with F1's own collector, in dry run (docs/battle.md, "The read").

    python -m pricemon.battle.runner --shard 3/24 --out work/battle          # the vault's list
    python -m pricemon.battle.runner --fixtures tests/fixtures/battle/stores.yml --out DIR

The read is the daily run's own code path: ``run.fetch_all`` (robots.txt, the catalog in
pages of 250, the product ``.js`` and, when the currency proof is due, the product page;
the deferred check pass, the late retry pass and the refused-runner rule), at the daily
pace (``RunConfig``'s defaults: concurrency 5, 4 s + 3 s jitter per store, 3 s + 1.5 s
run-wide), with empty memories: every store is read as on its first day (no US-dollar
proof, D-060; no slower pace, D-056). Stores with 429 evidence are spread over the shards
(``plan_shards``), so no shard holds many of them.
Then the process step's per-store checks: ``normalize_products`` and ``check_batch``'s
store holds. Nothing is written to ``data/``, the feed or ``runs.jsonl``: the shard's
results go to ``--out`` only, and from there the workflow pushes them to the vault.

The collector prints one line per store and, on a surprise, a traceback; both can name
a store, so they go to the shard's private log (``shard-<k>.log``, pushed to the vault),
never to the job log. The job log gets counts only.
"""

from __future__ import annotations

import argparse
import asyncio
import io
import json
import math
import re
import sys
import time
import traceback
from collections import Counter
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import httpx

from pricemon.battle import storelist, vault
from pricemon.battle.fakeshop import FakeShops, ShopSpec, VirtualClock, load_specs
from pricemon.battle.outcomes import classify, flags, request_counts
from pricemon.currency import CurrencyState
from pricemon.fetch import PAGE_LIMIT, StoreFetch, unexpected_reason
from pricemon.guard import check_batch, hold_store
from pricemon.models import VariantRow
from pricemon.normalize import normalize_products
from pricemon.polite import EdgeGuard
from pricemon.run import RunConfig, fetch_all
from pricemon.stores import Store

# A shard reads for at most this long, so its job (setup, read, vault push) stays under
# the 30-minute job limit. A store not reached by then is "not_reached".
BUDGET_S = 24 * 60
# Requests a shard plans: about 10 minutes at the daily pace (D-020: 297 requests took 12
# to 22 minutes in a daily shard of 52 stores), so the daily run's own end-of-shard passes
# (deferred checks: 180 s and 360 s of cooldown; late retries: 120 s) still fit, as in
# the daily run's 38 minutes.
SHARD_REQUESTS = 150
DRY_RUN_DIR = Path("battle-dry-run")


def expected_requests(s: storelist.BattleStore) -> int:
    """robots.txt, the catalog pages, the product .js and page."""
    products = int(s.features.get("products") or 0)
    if s.features.get("variants_capped"):
        products = max(products, 2 * PAGE_LIMIT)
    return 3 + max(1, math.ceil(products / PAGE_LIMIT))


def plan_shards(stores: list[storelist.BattleStore], n: int) -> list[list[storelist.BattleStore]]:
    """``n`` shards of about equal expected requests (largest stores first, each to the
    lightest shard), the stores known to answer 429 spread first, so no shard holds them
    all; the same list gives the same shards."""
    shards: list[list[storelist.BattleStore]] = [[] for _ in range(n)]
    load = [0] * n
    slow = [0] * n
    order = sorted(stores, key=lambda s: (not _slow(s), -expected_requests(s), s.id))
    for s in order:
        if _slow(s):
            k = min(range(n), key=lambda i: (slow[i], load[i], i))
            slow[k] += 1
        else:
            k = min(range(n), key=lambda i: (load[i], i))
        shards[k].append(s)
        load[k] += expected_requests(s)
    return shards


def _slow(s: storelist.BattleStore) -> bool:
    return bool(s.features.get("rate_limited"))


def shard_count(stores: list[storelist.BattleStore], per_shard: int = SHARD_REQUESTS) -> int:
    total = sum(expected_requests(s) for s in stores)
    return max(1, math.ceil(total / per_shard))


def as_store(s: storelist.BattleStore) -> Store:
    """The daily run's store type; the battle id stands in for the name."""
    return Store(id=s.id, name=s.id, category=s.category, host=s.host, terms=s.terms.result)


@dataclass
class ShardResult:
    results: list[dict[str, Any]] = field(default_factory=list)
    edge: dict[str, Any] = field(default_factory=dict)
    run_holds: list[str] = field(default_factory=list)
    elapsed_s: float = 0.0


def _guard(fetches: list[StoreFetch]) -> tuple[dict[str, int], dict[str, list[str]], list[str]]:
    """The process step's checks on the stores read: rows per store, store holds and the
    run-wide holds (counted, not applied: a dry run publishes nothing)."""
    per_store: dict[str, list[VariantRow]] = {}
    rejected: dict[str, int] = {}
    for f in fetches:
        if not f.complete:
            continue
        try:
            rows, stats = normalize_products(f.store_id, f.products, f.observed_at)
        except Exception as exc:
            # As process() does: one store's catalog broke validation (grade review G-01).
            traceback.print_exc()
            f.status, f.reason = "failed", unexpected_reason(exc, "while validating")
            continue
        per_store[f.store_id] = rows
        rejected[f.store_id] = stats.rejected
    non_usd = {
        f.store_id: sorted(f.currencies)
        for f in fetches
        if f.status in ("ok", "mismatch") and f.currencies and f.currencies != {"USD"}
    }
    guard = check_batch(per_store, {}, rejected, non_usd, [])
    holds: dict[str, list[str]] = {}
    for h in guard.holds:
        sid = hold_store(h.key)
        if sid is not None:
            holds.setdefault(sid, []).append(h.message)
    run_holds = sorted(h.key for h in guard.holds if hold_store(h.key) is None)
    return {sid: len(r) for sid, r in per_store.items()}, holds, run_holds


_DIFF = re.compile(r"JSON-LD (\d+) vs catalog (\d+) cents")


def jsonld_ratio(f: StoreFetch) -> float | None:
    """The page's JSON-LD price over the catalog's for the first offer that differed: a
    number, never the store's text (1.27 is what a page converted from pounds shows)."""
    for w in f.witnesses:
        m = _DIFF.search(w.first_diff or "")
        if m and int(m.group(2)):
            return round(int(m.group(1)) / int(m.group(2)), 3)
    return None


def _edge_json(edge: EdgeGuard) -> dict[str, Any]:
    return {
        "halted_reason": edge.halted_reason,
        "throttle_events": edge.throttle_events,
        "class_throttles": dict(edge.class_throttles),
        "runner_refused": edge.runner_refused,
        "cooldown_s": round(edge.cooldown_s, 1),
    }


async def read_shard(
    stores: list[storelist.BattleStore],
    day: date,
    *,
    budget_s: float = BUDGET_S,
    client: httpx.AsyncClient | None = None,
    sleep: Callable[[float], Awaitable[None]] | None = None,
    clock: Callable[[], float] | None = None,
) -> ShardResult:
    """Read ``stores`` with the daily run's ``fetch_all`` and classify every store."""
    cfg = RunConfig(
        stores=DRY_RUN_DIR / "stores.yml",
        data=DRY_RUN_DIR,
        budget_s=budget_s,
        currency=CurrencyState(),
    )
    clock = clock or time.monotonic
    edge = EdgeGuard(
        interval_s=cfg.edge_interval_s,
        jitter_s=cfg.edge_jitter_s,
        deadline=clock() + budget_s,
        sleep=sleep or asyncio.sleep,
        clock=clock,
    )
    started = clock()
    by_id = {s.id: s for s in stores}
    out = ShardResult()
    try:
        fetches = await fetch_all([as_store(s) for s in stores], cfg, day, edge, client)
    except Exception as exc:
        # The shard itself broke: every store of it is a crash, the bug is named once.
        traceback.print_exc()
        why = unexpected_reason(exc, "in the shard")
        fetches = [
            StoreFetch(
                store_id=s.id,
                host=s.host,
                observed_at=datetime.now(UTC),
                status="failed",
                reason=why,
            )
            for s in stores
        ]
    rows, holds, out.run_holds = _guard(fetches)
    for f in fetches:
        b = by_id[f.store_id]
        outcome, detail = classify(f, holds.get(f.store_id, ()))
        n_rows = rows.get(f.store_id, 0) if outcome in ("ok", "wrong_currency", "held") else 0
        out.results.append(
            {
                "id": b.id,
                "host": b.host,
                "tier": b.tier,
                "category": b.category,
                "outcome": outcome or "unclassified",
                "detail": detail,
                "status": f.status,
                "reason": f.reason,
                "holds": holds.get(f.store_id, []),
                "rows": n_rows,
                "products": len(f.products),
                "pages": f.pages,
                "requests": f.requests,
                "retries": f.retries,
                "retry_causes": dict(Counter(f.retry_causes)),
                "time_s": f.elapsed_s,
                "answers": request_counts(f),
                "currencies": sorted(f.currencies),
                "currency_check": f.currency_check,
                "jsonld_disagrees": len(f.jsonld_disagrees),
                "theme_rates": sorted({w.theme_rate for w in f.witnesses if w.theme_rate}),
                # The content screen's examples (the store's own titles, private): the
                # review queue of the run (D-039 false positives are reviewed by title).
                "content_flags": f.content_flags,
                "jsonld_ratio": jsonld_ratio(f),
                "late_retry": f.late_retry,
                "witness_deferred": f.witness_deferred,
                "flags": flags(f, outcome, n_rows, b.features),
            }
        )
    out.edge = _edge_json(edge)
    out.elapsed_s = round(clock() - started, 1)
    return out


def summary(res: ShardResult) -> dict[str, Any]:
    """Counts only: what the job log may print."""
    return {
        "stores": len(res.results),
        "outcomes": dict(sorted(Counter(r["outcome"] for r in res.results).items())),
        "flags": dict(sorted(Counter(f["kind"] for r in res.results for f in r["flags"]).items())),
        "requests": sum(r["requests"] for r in res.results),
        "rows": sum(r["rows"] for r in res.results),
        "elapsed_s": res.elapsed_s,
        "run_holds": len(res.run_holds),
    }


def write_shard(out: Path, k: int, res: ShardResult, log: str, meta: dict[str, Any]) -> None:
    """The shard's private files: per-store results, its edge and summary, its log."""
    vault.write_jsonl(out / f"shard-{k}.jsonl", res.results)
    vault.write_json(
        out / f"shard-{k}.json",
        {**meta, "summary": summary(res), "edge": res.edge, "run_holds": res.run_holds},
    )
    (out / f"shard-{k}.log").write_text(log, encoding="utf-8")


def fixture_stores(specs: list[ShopSpec]) -> list[storelist.BattleStore]:
    """Battle stores for fixture specs, with the features a survey would have recorded."""
    out = []
    for s in specs:
        feats = {
            "products": s.products,
            "variants": s.products * s.variants_per_product,
            "meta_country": s.meta_country,
            "meta_currency": s.meta_currency,
            "page_currency": [s.page_currency] if s.page_currency else [],
        }
        out.append(
            storelist.BattleStore(
                host=s.host,
                category=s.category,
                tier=s.tier,
                tier_why=s.models,
                terms=storelist.Terms("no_ban", "2026-12-09", "fixture"),
                features=feats,
            )
        )
    return out


def _parse_shard(text: str) -> tuple[int, int]:
    k, _, n = text.partition("/")
    shard, total = int(k), int(n)
    if not 1 <= shard <= total:
        raise argparse.ArgumentTypeError(f"shard {text} out of range")
    return shard, total


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", action="store_true", help="print the shards (counts only)")
    parser.add_argument("--shard", type=_parse_shard, default=(1, 1), help="k/n")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--fixtures", type=Path, help="fixture stores: no vault, no network")
    parser.add_argument("--day", default=datetime.now(UTC).date().isoformat())
    parser.add_argument("--budget-s", type=float, default=BUDGET_S)
    args = parser.parse_args(argv)
    k, n = args.shard
    day = date.fromisoformat(args.day)
    client: httpx.AsyncClient | None = None
    virtual: VirtualClock | None = None
    if args.fixtures:
        specs = load_specs(args.fixtures)
        stores = fixture_stores(specs)
        client = httpx.AsyncClient(transport=httpx.MockTransport(FakeShops(specs)))
        virtual = VirtualClock()
        source = "fixtures"
    else:
        folder = vault.require()  # fail closed: no key, no vault, no store list
        stores = storelist.load(folder)
        source = "vault store list"
    if args.plan:
        total = shard_count(stores)
        print(f"shards={json.dumps(list(range(1, total + 1)))}")
        print(f"listed={len(stores)}")
        return 0
    if args.out is None:
        parser.error("--out is required to read")
    mine = plan_shards(stores, n)[k - 1]
    log = io.StringIO()
    started = time.monotonic()
    try:
        with vault.quiet(log):
            reading = read_shard(
                mine,
                day,
                budget_s=args.budget_s,
                client=client,
                sleep=virtual.sleep if virtual else None,
                clock=virtual.clock if virtual else None,
            )
            res = asyncio.run(virtual.drive(reading) if virtual else reading)
    except vault.PrivateFailure as exc:
        args.out.mkdir(parents=True, exist_ok=True)
        (args.out / f"shard-{k}.log").write_text(log.getvalue(), encoding="utf-8")
        print(f"shard {k}/{n} broke ({exc}); the traceback is in the shard's private log")
        return 1
    meta = {
        "shard": k,
        "shards": n,
        "day": day.isoformat(),
        "source": source,
        "wall_s": round(time.monotonic() - started, 1),
    }
    write_shard(args.out, k, res, log.getvalue(), meta)
    # The job log is public: counts only, never a host, a store id or a reason.
    print(json.dumps({"shard": f"{k}/{n}", **summary(res)}, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
