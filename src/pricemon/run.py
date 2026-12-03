"""The daily pipeline.

    python -m pricemon.run --stores config/stores.yml --data data

Exit codes: 0 ok, 2 partial (some stores not updated), 3 held (nothing published,
last good data stays live), 1 crashed. Outputs are written for every code.

Sharded run (D-031): the daily workflow reads the stores in ``n`` shards, **one
after another** (never in parallel, so the run-wide request rate stays that of one
runner, D-020), then processes them once:

    python -m pricemon.run --shard 1/3 --run-at 2026-11-28T06:17:30Z --fetch-out work/fetch-1.json
    ...
    python -m pricemon.run --run-at 2026-11-28T06:17:30Z --fetch-in work/fetch-1.json ...

A shard writes only its fetch file; the process step writes every output. A store
whose shard file is missing (the shard job failed or timed out) is "not updated"
and keeps its last good rows, as for any failed store.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import math
import os
import sys
import time
import traceback
from collections import Counter
from collections.abc import Callable
from contextlib import nullcontext
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from pricemon import __version__
from pricemon.feed import publish as publish_feed
from pricemon.fetch import (
    WITNESS_THROTTLED,
    StoreFetch,
    fetch_store,
    give_up_witness,
    resume_witness,
)
from pricemon.guard import PrevVersion, accept_repeat, check_batch, same_shrink, shrink_note
from pricemon.history import (
    connect,
    load_snapshot,
    merge,
    previous_versions,
    write_snapshot,
)
from pricemon.models import VariantRow
from pricemon.normalize import normalize_products
from pricemon.outputs import (
    append_changes,
    append_run,
    build_status,
    event_counts,
    iso,
    parse_iso,
    read_runs,
    write_status,
)
from pricemon.pace import (
    MAX_DELAY_S,
    REST_AFTER,
    RESTING,
    PaceState,
    late_retry_eligible,
    load_pace,
    save_pace,
    update_pace,
)
from pricemon.polite import EdgeGuard, PoliteConfig, StoreSession, make_client
from pricemon.schedule import dispatch_slot
from pricemon.stores import Store, load_retired, load_stores, unlisted_ids

EXIT_OK, EXIT_CRASHED, EXIT_PARTIAL, EXIT_HELD = 0, 1, 2, 3
_SNAPSHOT_IDS = "SELECT DISTINCT store_id FROM prev"


@dataclass
class RunConfig:
    stores: Path
    data: Path
    concurrency: int = 5
    polite: PoliteConfig = field(default_factory=lambda: PoliteConfig(delay_s=4.0, jitter_s=3.0))
    edge_interval_s: float = 3.0
    edge_jitter_s: float = 1.5
    # No new request after 38 minutes: with setup, upload and commit the job stays
    # under the owner's 45-minute limit (D-020).
    budget_s: float = 38 * 60
    only: set[str] = field(default_factory=set)
    # Sharded runs (D-031): this shard of n, its output file, or the shard files to process.
    shard: tuple[int, int] | None = None
    fetch_out: Path | None = None
    fetch_in: list[Path] = field(default_factory=list)
    # Shard files of earlier shards of the same run: the run-wide pace and a halt
    # carry over to this shard (D-033).
    edge_from: list[Path] = field(default_factory=list)
    run_at: datetime | None = None
    # Per-store delays from the pace memory (D-056): store id -> seconds.
    store_delays: dict[str, float] = field(default_factory=dict)


def polite_for(cfg: RunConfig, store_id: str) -> PoliteConfig:
    """The store's pace: slower (delay and retry backoff stretched by the same
    factor) when the pace memory says so, never faster than the run's pace."""
    delay = cfg.store_delays.get(store_id)
    if not delay or delay <= cfg.polite.delay_s or cfg.polite.delay_s <= 0:
        return cfg.polite
    factor = delay / cfg.polite.delay_s
    return replace(cfg.polite, delay_s=delay, backoff_base_s=cfg.polite.backoff_base_s * factor)


def daily_order(stores: list[Store], day: Any) -> list[Store]:
    """A daily rotating order: a budget cut never hits the same stores every day."""
    return sorted(stores, key=lambda s: hashlib.sha256(f"{day}|{s.id}".encode()).hexdigest())


def shard_stores(stores: list[Store], day: Any, k: int, n: int) -> list[Store]:
    """Shard ``k`` of ``n`` (1-based): every n-th store of the day's order, so each
    shard gets a mix of stores and the shards are about equally long."""
    if not 1 <= k <= n:
        raise ValueError(f"shard {k}/{n} out of range")
    order = daily_order(stores, day)
    chosen = {s.id for s in order[k - 1 :: n]}
    return [s for s in stores if s.id in chosen]


async def fetch_all(
    stores: list[Store],
    cfg: RunConfig,
    day: Any,
    edge: EdgeGuard | None = None,
    client: httpx.AsyncClient | None = None,
) -> list[StoreFetch]:
    edge = edge or EdgeGuard(
        interval_s=cfg.edge_interval_s,
        jitter_s=cfg.edge_jitter_s,
        deadline=time.monotonic() + cfg.budget_s,
    )
    guard = edge
    guard.witness_pause = True  # the daily run defers throttled witness checks (INC-014)
    gate = asyncio.Semaphore(cfg.concurrency)
    async with nullcontext(client) if client is not None else make_client() as http:

        def session_for(store: Store, config: PoliteConfig) -> StoreSession:
            # One time source for the run: the edge guard's clock and sleep.
            return StoreSession(
                client=http,
                base_url=store.base_url,
                config=config,
                edge=guard,
                sleep=guard.sleep,
                clock=guard.clock,
            )

        sessions: dict[str, StoreSession] = {}

        async def one(store: Store) -> StoreFetch:
            async with gate:
                session = sessions[store.id] = session_for(store, polite_for(cfg, store.id))
                result = await fetch_store(session, store, day)
                _log(result)
                return result

        # No store whose terms ban robots is ever listed: load_stores refuses one (D-042).
        # A store slowed by the pace memory goes last in its shard (D-056).
        order = sorted(daily_order(stores, day), key=lambda s: s.id in cfg.store_delays)
        results = {r.store_id: r for r in await asyncio.gather(*(one(s) for s in order))}
        await _witness_pass(order, results, sessions, day, guard)
        await _late_pass(order, results, cfg, day, guard, session_for)
        return [results[s.id] for s in stores]


def _log(result: StoreFetch, prefix: str = "") -> None:
    print(
        f"{prefix}{result.store_id:<24} {result.status:<8} products={len(result.products):<5} "
        f"reqs={result.requests:<3} {result.reason or ''}",
        flush=True,
    )


# The deferred witness pass (INC-014): product pages answered 429 so often that
# witness requests were paused while the catalogs kept being read. After the shard and
# a cooldown, the deferred witness checks run one store at a time on each store's own
# session; if product pages are still throttled (the pause trips again), the rest fail
# honestly ("no currency proof"), and nothing unproven is published.
WITNESS_COOLDOWN_S = 180.0
WITNESS_STORE_S = 90.0


async def _witness_pass(
    order: list[Store],
    results: dict[str, StoreFetch],
    sessions: dict[str, StoreSession],
    day: Any,
    edge: EdgeGuard,
) -> None:
    todo = [s for s in order if results[s.id].witness_pending]
    if not todo:
        return

    def left() -> float:
        return math.inf if edge.deadline is None else edge.deadline - edge.clock()

    def give_up(stores: list[Store], why: str) -> None:
        for s in stores:
            give_up_witness(
                results[s.id], f"{WITNESS_THROTTLED} ({why})" if why else WITNESS_THROTTLED
            )
            _log(results[s.id], prefix="witness ")

    if edge.halted_reason:
        give_up(todo, "the run halted")
        return
    if left() < WITNESS_COOLDOWN_S + WITNESS_STORE_S:
        give_up(todo, "not enough time left in the run budget")
        return
    print(
        f"deferred witness pass for {len(todo)} stores after {WITNESS_COOLDOWN_S:.0f}s", flush=True
    )
    await edge.sleep(WITNESS_COOLDOWN_S)
    edge.resume_witnesses()
    for i, store in enumerate(todo):
        if edge.halted_reason:
            give_up(todo[i:], "the run halted")
            return
        if edge.witness_paused:
            give_up(todo[i:], "")
            return
        if left() < WITNESS_STORE_S:
            give_up(todo[i:], "not enough time left in the run budget")
            return
        await resume_witness(sessions[store.id], store, day, results[store.id])
        _log(results[store.id], prefix="witness ")


# The late retry pass (D-056): after the shard, a store that failed only with 429 or
# 503 is read once more, one store at a time, after a cooldown, at twice its pace,
# with at most LATE_ATTEMPTS tries per request, and only while the time budget
# leaves LATE_STORE_S for it.
LATE_COOLDOWN_S = 120.0
LATE_STORE_S = 90.0
LATE_ATTEMPTS = 2


def _slower(config: PoliteConfig) -> PoliteConfig:
    factor = min(MAX_DELAY_S, config.delay_s * 2) / config.delay_s if config.delay_s > 0 else 1.0
    factor = max(1.0, factor)
    return replace(
        config,
        delay_s=config.delay_s * factor,
        backoff_base_s=config.backoff_base_s * factor,
        max_attempts=min(config.max_attempts, LATE_ATTEMPTS),
    )


def _combine(first: StoreFetch, second: StoreFetch) -> StoreFetch:
    """One store's result after the late pass: the late read if it succeeded, else
    the first failure; the requests and retries of both passes stay counted."""
    # The latest answer wins when it is a read or a block: a store that blocked the
    # late try is blocked, not rate-limited.
    kept = second if second.complete or (second.reason or "").startswith("blocked") else first
    kept.requests = first.requests + second.requests
    kept.retries = first.retries + second.retries
    kept.retry_causes = first.retry_causes + second.retry_causes
    kept.retry_details = first.retry_details + second.retry_details
    kept.request_log = first.request_log + second.request_log
    kept.elapsed_s = round(first.elapsed_s + second.elapsed_s, 1)
    kept.late_retry = "recovered" if second.complete else f"failed again: {second.reason}"
    kept.witness_deferred = second.witness_deferred or first.witness_deferred
    return kept


async def _late_pass(
    order: list[Store],
    results: dict[str, StoreFetch],
    cfg: RunConfig,
    day: Any,
    edge: EdgeGuard,
    session_for: Callable[[Store, PoliteConfig], StoreSession],
) -> None:
    todo = [s for s in order if late_retry_eligible(results[s.id])]
    if not todo:
        return

    def left() -> float:
        return math.inf if edge.deadline is None else edge.deadline - edge.clock()

    def skip(stores: list[Store], why: str) -> None:
        for s in stores:
            results[s.id].late_retry = f"skipped: {why}"

    if edge.halted_reason:
        skip(todo, "the run halted")
        return
    if left() < LATE_COOLDOWN_S + LATE_STORE_S:
        skip(todo, "not enough time left in the run budget")
        return
    print(f"late retry pass for {len(todo)} stores after {LATE_COOLDOWN_S:.0f}s", flush=True)
    await edge.sleep(LATE_COOLDOWN_S)
    for i, store in enumerate(todo):
        if edge.halted_reason:
            skip(todo[i:], "the run halted")
            return
        if left() < LATE_STORE_S:
            skip(todo[i:], "not enough time left in the run budget")
            return
        if edge.witness_paused:
            # Product pages are still throttled: a late read could never be proven, so
            # it would only re-read the catalog for nothing (INC-014).
            skip(todo[i:], "product pages still rate-limited")
            return
        if edge.recent_blocks:
            # A block could trip the run-wide breaker and stop later shards: stop here.
            skip(todo[i:], "a store blocked the late pass")
            return
        if edge.consecutive_429 + LATE_ATTEMPTS >= edge.max_consecutive_429:
            # One more refusal could halt the whole run: stop knocking (INC-005).
            skip(todo[i:], "the edge is still answering 429")
            return
        config = _slower(polite_for(cfg, store.id))
        second = await fetch_store(session_for(store, config), store, day)
        results[store.id] = _combine(results[store.id], second)
        _log(results[store.id], prefix="late ")


def _env_run_meta() -> dict[str, Any]:
    server, repo, run_id = (
        os.environ.get("GITHUB_SERVER_URL"),
        os.environ.get("GITHUB_REPOSITORY"),
        os.environ.get("GITHUB_RUN_ID"),
    )
    meta: dict[str, Any] = {
        "trigger": os.environ.get("GITHUB_EVENT_NAME", "local"),
        "git_sha": os.environ.get("GITHUB_SHA"),
        "run_url": f"{server}/{repo}/actions/runs/{run_id}" if server and repo and run_id else None,
        "version": __version__,
    }
    # A dispatch that named its slot: the on-time trigger, or the watchdog (INC-009).
    slot = dispatch_slot(os.environ.get("DISPATCH_SLOT", ""))
    if meta["trigger"] == "workflow_dispatch" and slot:
        meta["dispatch"] = {"slot": slot, "by": os.environ.get("DISPATCH_BY") or "trigger"}
    return meta


def process(
    cfg: RunConfig,
    fetches: list[StoreFetch],
    run_at: datetime,
    started: float,
    edge: EdgeGuard | None = None,
    shards: list[dict[str, Any]] | None = None,
) -> tuple[int, dict[str, Any]]:
    """Validate, guard, merge and write outputs. Returns (exit code, run record)."""
    data = cfg.data
    rows: list[VariantRow] = []
    per_store: dict[str, list[VariantRow]] = {}
    rejected: dict[str, int] = {}
    compare_at_ignored = 0
    duplicate_variants = 0
    free_variants = 0
    reject_examples: dict[str, list[str]] = {}
    for f in fetches:
        if not f.complete:
            continue
        store_rows, stats = normalize_products(f.store_id, f.products, f.observed_at)
        per_store[f.store_id] = store_rows
        rows += store_rows
        rejected[f.store_id] = stats.rejected
        duplicate_variants += stats.duplicates
        compare_at_ignored += stats.compare_at_ignored
        free_variants += stats.free
        if stats.examples:
            reject_examples[f.store_id] = stats.examples

    snapshot = data / "latest" / "snapshot.csv"
    con = connect()
    load_snapshot(con, snapshot)
    if cfg.stores.exists():
        # A store leaves the data only by being retired (or by the one-off withdraw
        # command); a store that just vanished from the list is a mistake (D-049).
        stray = unlisted_ids(cfg.stores, {str(r[0]) for r in con.sql(_SNAPSHOT_IDS).fetchall()})
        if stray:
            raise ValueError(
                f"the snapshot holds stores that are neither listed nor retired: {stray} "
                "(retire them with python -m pricemon.retire, or withdraw them)"
            )
    prev = {
        store: {vid: PrevVersion(price, compare) for vid, (price, compare) in versions.items()}
        for store, versions in previous_versions(con).items()
    }
    non_usd = {
        f.store_id: sorted(f.currencies)
        for f in fetches
        if f.status in ("ok", "mismatch") and f.currencies and f.currencies != {"USD"}
    }
    guard = check_batch(per_store, prev, rejected, non_usd)
    history = read_runs(data)
    last = history[-1] if history else None
    last_guard = (last or {}).get("guard") or {}
    # A rows drop repeated with the same lower count is a real shrink (D-056).
    accepted = (
        guard.held
        and accept_repeat(guard.keys, last["status"] if last else None, last_guard.get("keys", []))
        and same_shrink(guard.holds, last_guard.get("holds") or [])
    )
    notes = [shrink_note(h) for h in guard.holds] if accepted else []
    held = guard.held and not accepted

    events_by_type: dict[str, int] = {}
    rows_live = sum(len(v) for v in prev.values())
    retired_closed = 0
    stores_added: list[str] = []
    baseline_rows = 0
    if not held:
        retired = {r.id for r in load_retired(cfg.stores)}
        result = merge(con, rows, set(per_store), run_at, retired)
        retired_closed = result.retired_closed
        write_snapshot(con, result.open_versions, snapshot)
        append_changes(data, result.events, run_at)
        events_by_type = event_counts(result.events)
        # Stores read for the first time (added to the list): every option is "new",
        # a starting point, not a change (D-031).
        stores_added = sorted(set(per_store) - set(prev))
        baseline_rows = sum(
            1 for e in result.events if e.event == "new" and e.store_id in stores_added
        )
        rows_live = len(result.open_versions)

    # Pace memory for the next run (D-056), updated for held runs too: it is about
    # how the stores answered, not about the data.
    pace = load_pace(data)
    # When the edge halted the run for throttling, the 429s were the shared edge's,
    # not one store's: they slow the stores down but never put one to rest.
    run_wide = bool(edge and edge.halted_reason and "edge throttling" in edge.halted_reason)
    started_rest = set(
        update_pace(pace, fetches, run_at, cfg.polite.delay_s, run_wide_throttle=run_wide)
    )
    if cfg.stores.exists():
        listed = {s.id for s in load_stores(cfg.stores)}
        pace.stores = {k: v for k, v in pace.stores.items() if k in listed}
    # A resting store is counted apart and never makes the run partial (D-056).
    resting = [f for f in fetches if f.status == "resting" or f.store_id in started_rest]
    resting_ids = {f.store_id for f in resting}
    failed = [f for f in fetches if not f.complete and f.store_id not in resting_ids]
    status = "held" if held else ("partial" if failed else "ok")
    record: dict[str, Any] = {
        "run_id": run_at.strftime("%Y%m%dT%H%M%SZ"),
        "started_at": iso(run_at),
        "finished_at": iso(datetime.now(UTC)),
        "duration_s": round(time.monotonic() - started, 1),
        "status": status,
        **_env_run_meta(),
        "stores_total": len(fetches),
        "stores_ok": sum(1 for f in fetches if f.complete),
        "stores_not_updated": [
            {"store_id": f.store_id, "status": f.status, "reason": f.reason} for f in failed
        ],
        "stores_resting": [_resting_json(f, pace, f.store_id in started_rest) for f in resting],
        "rows_observed": len(rows),
        "rows_live": rows_live,
        "rows_rejected": sum(rejected.values()),
        "duplicate_variants": duplicate_variants,
        "reject_examples": reject_examples,
        "compare_at_ignored": compare_at_ignored,
        "free_variants": free_variants,
        "retired_rows_closed": retired_closed,
        "stores_added": stores_added,
        "baseline_rows": baseline_rows,
        "events": events_by_type,
        "requests": sum(f.requests for f in fetches),
        "retries": sum(f.retries for f in fetches),
        "retry_causes": dict(Counter(c for f in fetches for c in f.retry_causes)),
        "late_retries": {
            "tried": sum(
                1 for f in fetches if f.late_retry and not f.late_retry.startswith("skipped")
            ),
            "recovered": sum(1 for f in fetches if f.late_retry == "recovered"),
        },
        # Witness checks deferred to the end of a shard because product pages answered
        # 429 (INC-014), and how many of them were proven there.
        "witness_deferred": {
            "deferred": sum(1 for f in fetches if f.witness_deferred),
            "recovered": sum(1 for f in fetches if f.witness_deferred == "recovered"),
        },
        "edge": _edge_json(edge) if edge is not None else None,
        # Sequential shards of a sharded run (D-031); [] for a single-job run.
        "shards": shards or [],
        "guard": {
            "keys": guard.keys,
            "holds": [h.to_json() for h in guard.holds],
            "accepted_after_repeat": accepted,
            "matched": guard.matched,
            "price_changed": guard.price_changed,
            "unexplained": guard.unexplained,
            "suspicious": guard.suspicious,
        },
        "stores": [f.report() for f in fetches],
        # Plain notes about this run, e.g. an accepted catalog shrink (D-056).
        "notes": notes,
    }
    save_pace(data, pace, run_at)
    record["pace"] = {"slower_next_run": pace.delays()}
    append_run(data, record)
    write_status(data, build_status(read_runs(data), datetime.now(UTC)))
    # The public feed: only a published (ok or partial) run rewrites it, so a held
    # run leaves it as it was and its age shows the staleness. It is additive and
    # must never fail the run.
    if not held:
        try:
            publish_feed(data, datetime.now(UTC).replace(microsecond=0), cfg.stores)
        except Exception as exc:  # pragma: no cover - logged, never fatal
            print(f"public feed not written: {type(exc).__name__}: {exc}", flush=True)
    code = EXIT_HELD if held else (EXIT_PARTIAL if failed else EXIT_OK)
    return code, record


def _resting_json(f: StoreFetch, pace: PaceState, new: bool) -> dict[str, Any]:
    entry = pace.stores.get(f.store_id)
    reason = (
        f"{RESTING}: {f.reason} in {REST_AFTER} runs in a row" if new else (f.reason or RESTING)
    )
    return {
        "store_id": f.store_id,
        "status": "resting",
        "reason": reason,
        "since": entry.resting_since if entry else None,
        "until": entry.resting_until if entry else None,
        "new": new,
    }


def resting_fetch(store: Store, run_at: datetime, until: datetime) -> StoreFetch:
    """A store not read in this run because it rests (D-056)."""
    f = StoreFetch(store_id=store.id, host=store.host, observed_at=run_at)
    f.status = "resting"
    f.reason = f"{RESTING} until {until:%-d %b %Y}"
    return f


def split_resting(
    stores: list[Store], pace: PaceState, run_at: datetime
) -> tuple[list[Store], dict[str, StoreFetch]]:
    """The stores to read, and a resting fetch for each store that rests now."""
    resting: dict[str, StoreFetch] = {}
    for s in stores:
        until = pace.resting_until(s.id, run_at)
        if until is not None:
            resting[s.id] = resting_fetch(s, run_at, until)
    return [s for s in stores if s.id not in resting], resting


def _edge_json(edge: EdgeGuard) -> dict[str, Any]:
    return {
        "throttle_events": edge.throttle_events,
        "witness_pauses": edge.witness_pauses,
        "cooldown_s": round(edge.cooldown_s, 1),
        "final_interval_s": round(edge.current_interval_s, 2),
        "halted_reason": edge.halted_reason,
    }


def carried_edge(paths: list[Path], run_at: datetime) -> tuple[float, str | None]:
    """The slowest run-wide interval and the first halt of earlier shards of this run.

    A halt for the time budget is the shard's own; any other halt (the edge refusing
    this IP, the circuit breaker) holds for the rest of the run (INC-005, D-033).
    """
    interval, halt = 0.0, None
    for path in paths:
        if not path.exists():
            continue
        payload = json.loads(path.read_text(encoding="utf-8"))
        if payload.get("run_at") != iso(run_at):
            continue
        e = payload.get("edge") or {}
        interval = max(interval, float(e.get("final_interval_s") or 0.0))
        reason = e.get("halted_reason")
        if reason and "time budget" not in reason and halt is None:
            halt = f"shard {payload['shard'][0]}: {reason}"
    return interval, halt


def write_shard(cfg: RunConfig, run_at: datetime) -> int:
    """Fetch this shard's stores and write them for the process step; no other output."""
    assert cfg.shard is not None
    assert cfg.fetch_out is not None
    k, n = cfg.shard
    started = time.monotonic()
    stores = shard_stores(load_stores(cfg.stores), run_at.date(), k, n)
    pace = load_pace(cfg.data)
    cfg.store_delays = pace.delays()
    to_read, resting = split_resting(stores, pace, run_at)
    prev_interval, prev_halt = carried_edge(cfg.edge_from, run_at)
    edge = EdgeGuard(
        interval_s=cfg.edge_interval_s,
        jitter_s=cfg.edge_jitter_s,
        deadline=time.monotonic() + cfg.budget_s,
        current_interval_s=max(cfg.edge_interval_s, prev_interval),
    )
    if prev_halt:
        # An earlier shard was refused by the edge: this one sends no request.
        edge.halted_reason = f"halted in an earlier shard ({prev_halt})"
        raw = []
        for s in to_read:
            f = StoreFetch(store_id=s.id, host=s.host, observed_at=run_at)
            f.reason = "not read: the run halted in an earlier shard"
            raw.append(f)
        print(f"shard {k}/{n}: not read, {edge.halted_reason}", flush=True)
    else:
        raw = asyncio.run(fetch_all(to_read, cfg, run_at.date(), edge))
    read = {f.store_id: f for f in raw}
    fetches = [resting.get(s.id) or read[s.id] for s in stores]
    payload = {
        "run_at": iso(run_at),
        "shard": [k, n],
        "stores": [s.id for s in stores],
        "duration_s": round(time.monotonic() - started, 1),
        "edge": _edge_json(edge),
        "fetches": [f.to_json() for f in fetches],
    }
    cfg.fetch_out.parent.mkdir(parents=True, exist_ok=True)
    tmp = cfg.fetch_out.with_name(cfg.fetch_out.name + ".tmp")
    tmp.write_text(json.dumps(payload), encoding="utf-8")
    tmp.replace(cfg.fetch_out)
    ok = sum(1 for f in fetches if f.complete)
    print(
        f"shard {k}/{n}: {ok}/{len(fetches)} stores complete, "
        f"{sum(f.requests for f in fetches)} requests, {payload['duration_s']}s",
        flush=True,
    )
    return EXIT_OK


def read_shards(
    cfg: RunConfig, stores: list[Store], run_at: datetime
) -> tuple[list[StoreFetch], EdgeGuard, list[dict[str, Any]]]:
    """The fetches of every shard file, in store-list order; stores of a missing shard
    are failed fetches. Returns the fetches, the combined edge counters and the shards."""
    by_id: dict[str, StoreFetch] = {}
    edge = EdgeGuard(interval_s=cfg.edge_interval_s, jitter_s=cfg.edge_jitter_s)
    edge.current_interval_s = 0.0
    shards: list[dict[str, Any]] = []
    halted: list[str] = []
    for path in cfg.fetch_in:
        if not path.exists():
            continue
        payload = json.loads(path.read_text(encoding="utf-8"))
        if payload.get("run_at") != iso(run_at):
            raise ValueError(f"{path} belongs to run {payload.get('run_at')}, not {iso(run_at)}")
        for f in payload["fetches"]:
            fetch = StoreFetch.from_json(f)
            by_id[fetch.store_id] = fetch
        e = payload["edge"]
        edge.throttle_events += int(e["throttle_events"])
        edge.witness_pauses += int(e.get("witness_pauses") or 0)
        edge.cooldown_s += float(e["cooldown_s"])
        edge.current_interval_s = max(edge.current_interval_s, float(e["final_interval_s"]))
        if e.get("halted_reason"):
            halted.append(f"shard {payload['shard'][0]}: {e['halted_reason']}")
        shards.append(
            {
                "shard": payload["shard"],
                "stores": len(payload["stores"]),
                "duration_s": payload["duration_s"],
                "requests": sum(int(f.get("requests") or 0) for f in payload["fetches"]),
            }
        )
    if not shards:
        # Every shard failed (or none was downloaded): a crash, not a quiet run in
        # which every store keeps its old prices.
        raise RuntimeError("no shard file to process")
    edge.current_interval_s = edge.current_interval_s or cfg.edge_interval_s
    edge.halted_reason = "; ".join(halted) or None
    fetches = []
    pace = load_pace(cfg.data)
    for s in stores:
        found = by_id.get(s.id)
        if found is None:
            until = pace.resting_until(s.id, run_at)
            if until is not None:
                found = resting_fetch(s, run_at, until)
            else:
                found = StoreFetch(store_id=s.id, host=s.host, observed_at=run_at)
                found.reason = "not read: its shard did not finish"
        fetches.append(found)
    return fetches, edge, sorted(shards, key=lambda x: int(x["shard"][0]))


def run(cfg: RunConfig, now: datetime | None = None) -> int:
    started = time.monotonic()
    run_at = (cfg.run_at or now or datetime.now(UTC)).replace(microsecond=0)
    if cfg.shard is not None:
        return write_shard(cfg, run_at)
    if cfg.fetch_in:
        # The run started with its first shard: duration and record time from there.
        started -= max(0.0, (datetime.now(UTC) - run_at).total_seconds())
    stores = load_stores(cfg.stores)
    if cfg.only:
        stores = [s for s in stores if s.id in cfg.only]
    try:
        edge = EdgeGuard(
            interval_s=cfg.edge_interval_s,
            jitter_s=cfg.edge_jitter_s,
            deadline=time.monotonic() + cfg.budget_s,
        )
        shards: list[dict[str, Any]] = []
        if cfg.fetch_in:
            fetches, edge, shards = read_shards(cfg, stores, run_at)
        else:
            pace = load_pace(cfg.data)
            cfg.store_delays = pace.delays()
            to_read, resting = split_resting(stores, pace, run_at)
            read = {
                f.store_id: f for f in asyncio.run(fetch_all(to_read, cfg, run_at.date(), edge))
            }
            fetches = [resting.get(s.id) or read[s.id] for s in stores]
        code, record = process(cfg, fetches, run_at, started, edge, shards)
    except Exception as exc:
        append_run(
            cfg.data,
            {
                "run_id": run_at.strftime("%Y%m%dT%H%M%SZ"),
                "started_at": iso(run_at),
                "finished_at": iso(datetime.now(UTC)),
                "duration_s": round(time.monotonic() - started, 1),
                "status": "crashed",
                **_env_run_meta(),
                "error": f"{type(exc).__name__}: {exc}"[:500],
            },
        )
        write_status(cfg.data, build_status(read_runs(cfg.data), datetime.now(UTC)))
        traceback.print_exc()
        return EXIT_CRASHED
    print(
        f"status={record['status']} stores_ok={record['stores_ok']}/{record['stores_total']} "
        f"rows_live={record['rows_live']} events={record['events']} "
        f"duration_s={record['duration_s']}",
        flush=True,
    )
    return code


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("--stores", type=Path, default=Path("config/stores.yml"))
    p.add_argument("--data", type=Path, default=Path("data"))
    p.add_argument("--concurrency", type=int, default=5, help="stores in flight")
    # Daily pace (docs/decisions.md, D-005).
    p.add_argument("--delay", type=float, default=4.0, help="per-store delay, seconds")
    p.add_argument("--jitter", type=float, default=3.0, help="per-store jitter, seconds")
    p.add_argument("--edge-interval", type=float, default=3.0, help="run-wide interval, seconds")
    p.add_argument("--edge-jitter", type=float, default=1.5, help="run-wide jitter, seconds")
    p.add_argument("--only", action="append", default=[], help="store id (repeatable)")
    p.add_argument("--shard", help="k/n: fetch shard k of n and write --fetch-out only")
    p.add_argument("--fetch-out", type=Path, help="this shard's fetch file")
    p.add_argument("--fetch-in", type=Path, nargs="*", default=[], help="shard files to process")
    p.add_argument(
        "--edge-from",
        type=Path,
        nargs="*",
        default=[],
        help="earlier shard files of this run: their run-wide pace and halt carry over",
    )
    p.add_argument("--run-at", help="the run's start (UTC ISO), shared by its shards")
    a = p.parse_args(argv)
    shard = None
    if a.shard:
        k, n = (int(x) for x in a.shard.split("/"))
        shard = (k, n)
        if a.fetch_out is None:
            p.error("--shard needs --fetch-out")
    cfg = RunConfig(
        stores=a.stores,
        data=a.data,
        concurrency=a.concurrency,
        polite=PoliteConfig(delay_s=a.delay, jitter_s=a.jitter),
        edge_interval_s=a.edge_interval,
        edge_jitter_s=a.edge_jitter,
        only=set(a.only),
        shard=shard,
        fetch_out=a.fetch_out,
        fetch_in=list(a.fetch_in),
        edge_from=list(a.edge_from),
        run_at=parse_iso(a.run_at) if a.run_at else None,
    )
    return run(cfg)


if __name__ == "__main__":
    sys.exit(main())
