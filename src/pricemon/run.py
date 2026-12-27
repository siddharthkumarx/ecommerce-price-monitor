"""The daily pipeline.

    python -m pricemon.run --stores config/stores.yml --data data

Exit codes: 0 ok, 2 partial (some stores not updated), 3 held (nothing published,
last good data stays live), 1 crashed. Outputs are written for every code.

Store-scoped (INC-015, D-060 to D-063): a 429 slows only the store that answered it,
unless several stores answer 429 for the same request class in a row; no 429 halts
the daily run. A store whose US-dollar proof is due reads one product page (weekly or
on a change signal, ``currency.py``); a check that fails for one store holds that
store only, which keeps its last good rows (shown with ``last_ok_at``).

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
import contextlib
import hashlib
import json
import math
import os
import re
import sys
import time
import traceback
from collections import Counter
from collections.abc import Callable, Iterable
from contextlib import nullcontext
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx

from pricemon import __version__
from pricemon.addons import shop_products, split, title_reason
from pricemon.currency import (
    CurrencyState,
    keep_listed,
    load_currency,
    load_prev_prices,
    save_currency,
    update_currency,
)
from pricemon.feed import build_feed
from pricemon.feed import fit as fit_feed
from pricemon.feed import write_text as write_feed_text
from pricemon.fetch import (
    HOST_OUTSIDE_CONFIG,
    RUNNER_REFUSED,
    WITNESS_THROTTLED,
    CurrencyPlan,
    StoreFetch,
    fetch_store,
    give_up_witness,
    resume_witness,
    unexpected_reason,
)
from pricemon.guard import (
    PrevVersion,
    accept_repeat,
    check_batch,
    contained_notes,
    same_shrink,
    shrink_note,
)
from pricemon.health import (
    QUARANTINED,
    health_json,
    quarantine_reason,
    quarantined_ids,
    store_health,
    weekly_read_due,
)
from pricemon.history import (
    connect,
    drop_products,
    load_snapshot,
    merge,
    prev_products,
    prev_rows,
    previous_versions,
    write_snapshot,
)
from pricemon.lineup import benched_ids, lineup_path, load_lineup
from pricemon.models import VariantRow
from pricemon.moved import (
    MOVED_FILE,
    Moved,
    back_note,
    configured_hosts,
    detect,
    load_moved,
    mark_moved,
    save_moved,
    site,
    unconfirmed,
)
from pricemon.moved import note as moved_note
from pricemon.normalize import normalize_products
from pricemon.outputs import (
    amend_last_run,
    append_changes,
    append_run,
    build_status,
    change_log_path,
    detail_path,
    drop_run_record,
    event_counts,
    iso,
    last_ok_times,
    newer_run,
    parse_iso,
    published_since_listed,
    read_runs,
    recorded_run,
    run_detail,
    write_status,
)
from pricemon.pace import (
    GROUP_FLOOR,
    MAX_DELAY_S,
    REST_AFTER,
    REST_DAYS,
    RESTING,
    PaceState,
    late_retry_eligible,
    load_pace,
    rest_group,
    save_pace,
    update_pace,
)
from pricemon.polite import (
    CATALOG,
    RUNNER_REFUSED_HALT,
    WITNESS,
    EdgeGuard,
    PoliteConfig,
    StoreSession,
    make_client,
)
from pricemon.schedule import dispatch_slot, next_run
from pricemon.signing import Signer, SigningError, in_signed_half, signer_from_env
from pricemon.stores import (
    STORE_PACE_FILE,
    STORE_START_FILE,
    Store,
    load_min_delays,
    load_retired,
    load_start_dates,
    load_stores,
    unlisted_ids,
)
from pricemon.trade import row_reason as trade_row_reason
from pricemon.trade import variant_count

EXIT_OK, EXIT_CRASHED, EXIT_PARTIAL, EXIT_HELD = 0, 1, 2, 3
_SNAPSHOT_IDS = "SELECT DISTINCT store_id FROM prev"
_PREV_STORES = "SELECT store_id FROM prev"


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
    # Per-store minimum gaps from config/store-pace.yml (D-071): store id -> seconds.
    min_delays: dict[str, float] = field(default_factory=dict)
    # The US-dollar proof memory (D-060); None: every sampled product page is read
    # and must show the currency (callers without the memory, as before D-060).
    currency: CurrencyState | None = None
    # The live snapshot's prices per store, for the price-level change signal (D-060).
    prev_prices: dict[str, dict[int, int]] = field(default_factory=dict)
    # Its "was" prices per store, for the options that have one (INC-034).
    prev_was: dict[str, dict[int, int]] = field(default_factory=dict)
    # Signs the requests to one half of the stores as SteadyDataBot; None: all unsigned
    # (D-096).
    signer: Signer | None = None


def currency_plans(cfg: RunConfig, stores: list[Store], day: Any) -> dict[str, CurrencyPlan]:
    """Each store's currency plan for the day (D-060); empty without the memory."""
    if cfg.currency is None:
        return {}
    return {
        s.id: cfg.currency.plan(s.id, day, cfg.prev_prices.get(s.id), cfg.prev_was.get(s.id))
        for s in stores
    }


def load_memories(cfg: RunConfig) -> None:
    """The committed per-store memories a fetching step reads (D-056, D-060)."""
    cfg.store_delays = load_pace(cfg.data).delays()
    cfg.min_delays = load_min_delays(cfg.stores.parent / STORE_PACE_FILE)
    cfg.currency = load_currency(cfg.data)
    cfg.prev_prices = load_prev_prices(cfg.data / "latest" / "snapshot.csv")
    cfg.prev_was = load_prev_prices(cfg.data / "latest" / "snapshot.csv", "compare_at_cents")


def polite_for(cfg: RunConfig, store_id: str) -> PoliteConfig:
    """The store's pace: slower (delay and retry backoff stretched by the same
    factor) when the pace memory or the store's minimum gap (D-071) says so, never
    faster than the run's pace."""
    delay = max(cfg.store_delays.get(store_id) or 0.0, cfg.min_delays.get(store_id) or 0.0)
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
    # The daily run: a 429 is one store's answer, never a reason to halt (INC-015).
    guard.store_scoped = True
    gate = asyncio.Semaphore(cfg.concurrency)
    plans = currency_plans(cfg, stores, day)
    # The two halves of the comparison (D-096) share the guard, so the pace is one.
    signed_cm = (
        make_client(signer=cfg.signer) if cfg.signer is not None and client is None else None
    )
    async with (
        nullcontext(client) if client is not None else make_client() as http,
        signed_cm if signed_cm is not None else nullcontext() as signed_http,
    ):

        def session_for(store: Store, config: PoliteConfig, defer: bool = True) -> StoreSession:
            # One time source for the run: the edge guard's clock and sleep.
            return StoreSession(
                client=signed_http if signed_http and in_signed_half(store.id) else http,
                base_url=store.base_url,
                config=config,
                edge=guard,
                sleep=guard.sleep,
                clock=guard.clock,
                defer_witness=defer,
                # Its catalog 429s are its own: never a refused runner (D-064).
                known_slow=store.id in cfg.store_delays or store.id in cfg.min_delays,
            )

        sessions: dict[str, StoreSession] = {}

        async def one(store: Store) -> StoreFetch:
            async with gate:
                session = sessions[store.id] = session_for(store, polite_for(cfg, store.id))
                result = await fetch_store(session, store, day, plans.get(store.id))
                _log(result)
                return result

        # No store whose terms ban robots is ever listed: load_stores refuses one (D-042).
        # A store slowed by the pace memory goes last in its shard (D-056).
        order = sorted(daily_order(stores, day), key=lambda s: s.id in cfg.store_delays)
        results = {r.store_id: r for r in await asyncio.gather(*(one(s) for s in order))}
        await _witness_pass(order, results, sessions, plans, day, guard)
        await _late_pass(order, results, cfg, plans, day, guard, session_for)
        if guard.runner_refused:
            blame_runner(results.values(), guard.halted_reason or RUNNER_REFUSED_HALT)
        return [results[s.id] for s in stores]


_RATE_LIMITED = re.compile(r"\bhttp (429|503)\b")


def blame_runner(results: Iterable[StoreFetch], halted_reason: str) -> int:
    """A refused runner (R-01, D-064): every store of the shard left unread because of
    it is "not read: the runner was refused", so no store is blamed (pace and rest skip
    it). A store read, held, mismatched, excluded or blocked keeps its own outcome.
    Returns the number of stores relabelled."""
    why = halted_reason.removeprefix(RUNNER_REFUSED_HALT).strip(" ()") or "catalog refused"
    n = 0
    for f in results:
        reason = f.reason or ""
        if f.status != "failed" or reason.startswith(("blocked", "robots.txt disallows")):
            continue
        if (
            "run halted" in reason
            or _RATE_LIMITED.search(reason)
            or reason.startswith(WITNESS_THROTTLED)
            or f.witness_pending
        ):
            f.reason = f"{RUNNER_REFUSED} ({why})"
            f.witness_pending = False
            f.products = []
            n += 1
    return n


def _log(result: StoreFetch, prefix: str = "") -> None:
    print(
        f"{prefix}{result.store_id:<24} {result.status:<8} products={len(result.products):<5} "
        f"reqs={result.requests:<3} {result.reason or ''}",
        flush=True,
    )


# The deferred witness pass (INC-014, INC-015): a store whose own witness request
# (product .js or page) answered 429 keeps its catalog and waits for the end of the
# shard. After a cooldown the deferred checks run one store at a time on each store's
# own session, retried in place (at most WITNESS_ATTEMPTS tries per request). A store
# still refused fails alone ("no second-source check"); nothing unproven is published.
# Only when CLASS_WIDE_HOSTS stores in a row are refused again (this runner's product
# pages are throttled) does the round stop knocking; one more round follows after a
# longer cooldown while the time budget allows.
WITNESS_COOLDOWN_S = 180.0
WITNESS_STORE_S = 90.0
WITNESS_ATTEMPTS = 2
WITNESS_ROUNDS = 2


async def _witness_pass(
    order: list[Store],
    results: dict[str, StoreFetch],
    sessions: dict[str, StoreSession],
    plans: dict[str, CurrencyPlan],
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

    for round_no in range(1, WITNESS_ROUNDS + 1):
        final = round_no == WITNESS_ROUNDS
        cooldown = max(WITNESS_COOLDOWN_S * round_no, edge.witness_cooling())
        if edge.halted_reason:
            give_up(todo, "the run halted")
            return
        if left() < cooldown + WITNESS_STORE_S:
            give_up(todo, "not enough time left in the run budget")
            return
        print(
            f"deferred witness pass, round {round_no}, for {len(todo)} stores "
            f"after {cooldown:.0f}s",
            flush=True,
        )
        await edge.sleep(cooldown)
        edge.reset_class(WITNESS)  # a fresh look after the cooldown
        later: list[Store] = []  # still refused: the next round
        for i, store in enumerate(todo):
            if edge.halted_reason:
                give_up(later + todo[i:], "the run halted")
                return
            if edge.class_wide(WITNESS):
                later += todo[i:]  # this runner's product pages are still throttled
                break
            if left() < WITNESS_STORE_S + edge.witness_cooling():
                give_up(later + todo[i:], "not enough time left in the run budget")
                return
            session = sessions[store.id]
            session.config = replace(
                session.config, max_attempts=min(session.config.max_attempts, WITNESS_ATTEMPTS)
            )
            result = results[store.id]
            await resume_witness(session, store, day, result, plans.get(store.id), final=final)
            if result.witness_pending:
                later.append(store)
            else:
                _log(result, prefix="witness ")
        todo = later
        if not todo:
            return
    give_up(todo, "still rate-limited after the deferred passes")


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
    kept = (
        second
        if second.complete or second.status == "held" or (second.reason or "").startswith("blocked")
        else first
    )
    kept.requests = first.requests + second.requests
    kept.retries = first.retries + second.retries
    kept.retry_causes = first.retry_causes + second.retry_causes
    kept.retry_details = first.retry_details + second.retry_details
    kept.request_log = first.request_log + second.request_log
    kept.class_wide_429s = first.class_wide_429s + second.class_wide_429s
    kept.elapsed_s = round(first.elapsed_s + second.elapsed_s, 1)
    kept.late_retry = "recovered" if second.complete else f"failed again: {second.reason}"
    kept.witness_deferred = second.witness_deferred or first.witness_deferred
    return kept


async def _late_pass(
    order: list[Store],
    results: dict[str, StoreFetch],
    cfg: RunConfig,
    plans: dict[str, CurrencyPlan],
    day: Any,
    edge: EdgeGuard,
    session_for: Callable[[Store, PoliteConfig, bool], StoreSession],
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
    edge.reset_class(CATALOG)  # a fresh look after the cooldown
    for i, store in enumerate(todo):
        if edge.halted_reason:
            skip(todo[i:], "the run halted")
            return
        if left() < LATE_STORE_S:
            skip(todo[i:], "not enough time left in the run budget")
            return
        if edge.recent_blocks:
            # A challenge page could trip the run-wide breaker and stop later shards.
            skip(todo[i:], "a store blocked the late pass")
            return
        if edge.class_wide(CATALOG):
            # Several stores in a row still refuse their catalog: this runner is
            # throttled, so stop knocking (INC-005, INC-015).
            skip(todo[i:], "the edge is still answering 429 to several stores")
            return
        if edge.class_wide(WITNESS) or edge.witness_cooling():
            # This runner's product pages are refused: a late read could not be
            # checked, so it would re-read the catalog for nothing (INC-014).
            skip(todo[i:], "product pages still rate-limited")
            return
        config = _slower(polite_for(cfg, store.id))
        # Retried in place, never deferred: the pass ends with a finished result.
        second = await fetch_store(
            session_for(store, config, False), store, day, plans.get(store.id)
        )
        results[store.id] = _combine(results[store.id], second)
        _log(results[store.id], prefix="late ")
        if (second.reason or "").startswith("blocked"):
            # A store blocked the late try: stop knocking for this shard (D-056).
            skip(todo[i + 1 :], "a store blocked the late pass")
            return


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


def _moved_stores(
    cfg: RunConfig, fetches: list[StoreFetch], con: Any, run_at: datetime
) -> tuple[dict[str, Moved], dict[str, Moved], dict[str, str], list[str]]:
    """The stores moved after this run's reads (D-082), those marked today, those back
    at a new address (id -> host), and the run log's notes about them. A store marked
    today, or still listed at the host it moved from, gets the status ``moved``."""
    state = load_moved(cfg.data)
    # Without a store list (a bare data folder) every recorded move stands.
    hosts = (
        configured_hosts(cfg.stores)
        if cfg.stores.exists()
        else {sid: m.host for sid, m in state.items()}
    )
    notes: list[str] = []
    back: dict[str, str] = {}
    for sid, m in sorted(state.items()):
        if sid in hosts and (m.cleared or site(hosts[sid]) != site(m.host)):
            back[sid] = hosts[sid]
            notes.append(back_note(sid, hosts[sid], cleared=bool(m.cleared)))
    # A retired or withdrawn store leaves the state with its list entry.
    moved = {sid: m for sid, m in state.items() if sid in hosts and sid not in back}
    held = previous_versions(con)
    today: dict[str, Moved] = {}
    run_id = run_at.strftime("%Y%m%dT%H%M%SZ")
    for f in fetches:
        if f.store_id in moved:  # read although still moved: its rows stay out
            mark_moved(f, moved[f.store_id].reason)
            continue
        host = hosts.get(f.store_id, f.host)
        why = detect(f, host, set(held.get(f.store_id, {})), outside_config=HOST_OUTSIDE_CONFIG)
        if why is None:
            continue
        entry = Moved(host=host, since=run_at.date().isoformat(), reason=why, marked_by=run_id)
        today[f.store_id] = moved[f.store_id] = entry
        mark_moved(f, why)
        notes.append(moved_note(f.store_id, entry, len(held.get(f.store_id, {}))))
    return moved, today, back, notes


Products = dict[str, list[dict[str, Any]]]


def _product_keys(left: Products) -> set[tuple[str, int]]:
    return {
        (sid, int(p["id"]))
        for sid, ps in left.items()
        for p in ps
        if isinstance(p.get("id"), int) and not isinstance(p.get("id"), bool)
    }


def _drop_left_out(con: Any, fetches: list[StoreFetch]) -> tuple[Products, int, Products, int]:
    """The trade-only products (D-083) and the add-ons, fees and test listings (D-091)
    of each store read, each with the live rows taken out of the previous data: those of
    the products just read, and those whose title (or handle) says so for every store."""
    trade: Products = {}
    others: Products = {}
    for f in fetches:
        if not f.complete:
            continue
        _, trade_only, addons = split(f.products)
        if trade_only:
            trade[f.store_id] = trade_only
        if addons:
            others[f.store_id] = addons
    live = prev_products(con)
    trade_keys = _product_keys(trade)
    trade_keys |= {(s, p) for s, p, h, t in live if trade_row_reason(h, t)}
    other_keys = _product_keys(others) | {(s, p) for s, p, _, t in live if title_reason(t)}
    trade_rows = drop_products(con, trade_keys)
    other_rows = drop_products(con, other_keys)
    return trade, trade_rows, others, other_rows


def trade_note(left: Products, dropped: int) -> str:
    products = sum(len(ps) for ps in left.values())
    text = (
        f"trade-only: {variant_count(p for ps in left.values() for p in ps)} options of "
        f"{products} products left out (sold only to trade or wholesale customers, D-083)"
    )
    return text + (f"; {dropped} of their rows left the live data" if dropped else "")


def addon_note(left: Products, dropped: int) -> str:
    products = sum(len(ps) for ps in left.values())
    text = (
        f"add-ons: {variant_count(p for ps in left.values() for p in ps)} options of "
        f"{products} items left out (protection plans, fees, donations, test listings: "
        "nothing a shopper compares, D-091)"
    )
    return text + (f"; {dropped} rows left the live data" if dropped else "")


def witnessed(fetches: Iterable[StoreFetch]) -> dict[str, set[int]]:
    """Per store read completely with its US-dollar prices proven, the products whose
    ``.js`` was read and matched today (a ``.js`` memory stands in for nothing here):
    what backs a rows rise (D-084)."""
    return {
        f.store_id: {w.product_id for w in f.witnesses if w.js == "match"}
        for f in fetches
        if f.complete and f.js_memory is None and f.currency_check
    }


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
    # Stores that moved to another address (D-082): marked today from what the read
    # showed, kept moved until their new address is set by hand, and back once it is.
    moved, _, back, moved_notes = _moved_stores(cfg, fetches, con, run_at)
    gone = set(moved)
    # Trade-only products never enter the public data (D-083); their rows already live
    # leave it now, without change events.
    # So do the add-ons, fees and test listings of a catalog (D-091).
    trade_left, trade_dropped, addons_left, addons_dropped = _drop_left_out(con, fetches)
    rows: list[VariantRow] = []
    per_store: dict[str, list[VariantRow]] = {}
    rejected: dict[str, int] = {}
    compare_at_ignored = 0
    duplicate_variants = 0
    free_variants = 0
    reject_examples: dict[str, list[str]] = {}
    no_row: dict[str, set[int]] = {}
    for f in fetches:
        if not f.complete:
            continue
        try:
            store_rows, stats = normalize_products(
                f.store_id, shop_products(f.products), f.observed_at
            )
        except Exception as exc:
            # One store's catalog broke validation itself: that store keeps its last
            # good rows and the others publish (grade review G-01).
            traceback.print_exc()
            f.status, f.reason = "failed", unexpected_reason(exc, "while validating")
            f.products = []
            continue
        per_store[f.store_id] = store_rows
        rows += store_rows
        rejected[f.store_id] = stats.rejected
        duplicate_variants += stats.duplicates
        compare_at_ignored += stats.compare_at_ignored
        free_variants += stats.free
        no_row[f.store_id] = stats.left_out
        if stats.examples:
            reject_examples[f.store_id] = stats.examples

    prev = {
        store: {vid: PrevVersion(price, compare) for vid, (price, compare) in versions.items()}
        for store, versions in previous_versions(con).items()
        if store not in gone
    }
    non_usd = {
        f.store_id: sorted(f.currencies)
        for f in fetches
        if f.status in ("ok", "mismatch") and f.currencies and f.currencies != {"USD"}
    }
    history = read_runs(data)
    last = history[-1] if history else None
    last_guard = (last or {}).get("guard") or {}
    guard = check_batch(
        per_store,
        prev,
        rejected,
        non_usd,
        last_guard.get("holds") or [],
        witnessed(fetches),
        {f.store_id for f in fetches if f.currency_check == "proven today"},
    )
    # A store hold holds that store only (D-062); a run-wide hold holds the stores it
    # points to, and the whole run only for a proven run-wide fault (D-087). A rows drop
    # repeated with the same lower count is a real shrink (D-056).
    run_holds = guard.faults
    run_accepted = bool(run_holds) and (
        accept_repeat(
            [h.key for h in run_holds],
            last["status"] if last else None,
            last_guard.get("keys", []),
        )
        and same_shrink(run_holds, last_guard.get("holds") or [])
    )
    notes = [*moved_notes]
    if trade_left or trade_dropped:
        notes.append(trade_note(trade_left, trade_dropped))
    if addons_left or addons_dropped:
        notes.append(addon_note(addons_left, addons_dropped))
    notes += [shrink_note(h) for h in guard.accepted]
    notes += [shrink_note(h) for h in run_holds] if run_accepted else []
    notes += contained_notes(guard)
    held = bool(run_holds) and not run_accepted
    held_stores = guard.held_stores
    for f in fetches:
        if f.store_id in held_stores and f.complete:
            # Read and checked, not published: its last good rows stay live (D-062).
            f.status = "held"
            f.reason = "held by a check: " + "; ".join(held_stores[f.store_id])
    published = {sid: r for sid, r in per_store.items() if sid not in held_stores}

    # Options a published store still lists but gave no row for today (a $0 price, a
    # price that is no amount): their last good rows stay, for KEEP_DAYS at most (INC-021).
    kept = (
        {}
        if held
        else kept_rows(no_row, prev, set(published), kept_before(data, history, run_at), run_at)
    )
    if kept:
        notes.append(kept_note(kept))
    events_by_type: dict[str, int] = {}
    rows_live = sum(len(v) for v in prev.values())
    rows_published = 0
    retired_closed = 0
    stores_added: list[str] = []
    baseline_rows = 0
    if not held:
        # A store back at its new address starts again from nothing: rows still held
        # from its old address (marked by hand, rebuild not yet run) never meet the
        # new read.
        drop_products(con, {(s, p) for s, p, _, _ in prev_products(con) if s in back})
        retired = {r.id for r in load_retired(cfg.stores)}
        # A moved store's open rows are closed like a retired store's: no change events,
        # its history stays (D-082).
        moved_rows = sum(1 for (sid,) in con.execute(_PREV_STORES).fetchall() if sid in gone)
        # A benched store's open rows are closed the same way (D-084): it is not read
        # while it is on the trial again; its history stays.
        bench = benched_ids(load_lineup(lineup_path(cfg.stores))) if cfg.stores.exists() else set()
        benched_rows = sum(1 for (sid,) in con.execute(_PREV_STORES).fetchall() if sid in bench)
        result = merge(
            con,
            [r for rs in published.values() for r in rs],
            set(published),
            run_at,
            retired | gone | bench,
            {(sid, vid) for sid, ids in kept.items() for vid in ids},
        )
        retired_closed = result.retired_closed - moved_rows - benched_rows
        # No row older than its store's last successful read is published as current
        # (D-082): the merge keeps none, and this check makes sure of it.
        # A kept row was seen too: the store lists it, only its price could not be read.
        seen = {
            sid: {r.variant_id for r in rs} | set(kept.get(sid, ()))
            for sid, rs in published.items()
        }
        stale_rows = unconfirmed(result.open_versions, seen, retired | gone)
        if stale_rows:
            notes.append(
                f"freshness check: {len(stale_rows)} rows older than their store's last "
                "successful read left the live data"
            )
            stale_keys = {id(v) for v in stale_rows}
            result.open_versions = [v for v in result.open_versions if id(v) not in stale_keys]
        write_snapshot(con, result.open_versions, snapshot)
        append_changes(data, result.events, run_at)
        events_by_type = event_counts(result.events)
        # Stores no run has published since they were listed (or listed again
        # after being retired): every option is "new", a starting point, not a change
        # (D-031). No row in the snapshot is not enough: a store with no priced row
        # never has one, and was "added" again by every run (grade review G-04).
        stores_added = sorted(
            sid
            for sid in set(published) - set(prev)
            # Back at a new address after a move: a new starting point too (D-082).
            if sid in back or not published_since_listed(history, sid)
        )
        baseline_rows = sum(
            1 for e in result.events if e.event == "new" and e.store_id in stores_added
        )
        rows_live = len(result.open_versions)
        rows_published = sum(len(v) for v in published.values())
    else:
        # A held run publishes nothing new, but the rows of a moved store (and rows of
        # a store back at a new address still held from its old one) and of
        # trade-only products and add-ons still leave the live data that day (D-082, D-083,
        # D-091).
        carried = prev_rows(con)
        keep = [v for v in carried if v.store_id not in gone and v.store_id not in back]
        left_out = trade_dropped + addons_dropped
        if len(keep) < len(carried) or left_out:
            write_snapshot(con, keep, snapshot)
            notes.append(
                f"held run: {len(carried) - len(keep) + left_out} rows of moved stores, "
                "trade-only products or add-ons left the live data anyway (D-082, D-083, D-091)"
            )

    # Pace memory for the next run (D-056), updated for held runs too: it is about
    # how the stores answered, not about the data.
    pace = load_pace(data)
    # When the edge halted the run for throttling, the 429s were the shared edge's,
    # not one store's: they slow the stores down but never put one to rest.
    run_wide = bool(edge and edge.halted_reason and "edge throttling" in edge.halted_reason)
    started_rest = set(
        update_pace(pace, fetches, run_at, cfg.polite.delay_s, run_wide_throttle=run_wide)
    )
    # The US-dollar proof memory (D-060): every product page read in this run, held or
    # not (a non-USD page keeps its store's page due until it shows USD again).
    proofs = load_currency(data)
    doubted = proofs.doubted(run_at.date())
    if doubted:
        notes.append(doubt_note(doubted))
    update_currency(proofs, fetches, run_at)
    if cfg.stores.exists():
        listed = {s.id for s in load_stores(cfg.stores, on=run_at.date(), skip_moved=True)}
        pace.stores = {k: v for k, v in pace.stores.items() if k in listed}
        keep_listed(proofs, listed)
    # When each store's data was last published (shown for stores not updated, D-061).
    last_ok = last_ok_times(history)
    # A resting store is counted apart and never makes the run partial (D-056).
    resting = [f for f in fetches if f.status == "resting" or f.store_id in started_rest]
    resting_ids = {f.store_id for f in resting}
    # A store marked moved today is not "not updated": its rows left the data (D-082).
    unpublished = [
        f
        for f in fetches
        if not f.complete and f.store_id not in resting_ids and f.store_id not in moved
    ]
    # A new-store group's first day (D-080): under 95 % read, the group rests.
    group = group_first_day(cfg, fetches, run_at, resting_ids, pace)
    lineup_today = _lineup_today(cfg, run_at)
    if group and group["rested"]:
        notes.append(group["note"])
    # Store health after this run (D-073): a quarantined store is listed as not updated
    # but never makes the run partial.
    slow = set(pace.delays()) | set(load_min_delays(cfg.stores.parent / STORE_PACE_FILE))
    listed_now = [f.store_id for f in fetches if f.store_id not in moved]
    health_before = store_health(history, listed_now)
    this_run = {
        "started_at": iso(run_at),
        "status": "held" if held else "partial",
        "published": [] if held else sorted(published),
        "stores_not_updated": [{"store_id": f.store_id} for f in unpublished],
        "stores_resting": [{"store_id": f.store_id} for f in resting],
    }
    health_after = store_health([*history, this_run], listed_now, slow)
    quarantined_now = {sid for sid, h in health_after.items() if h.state == QUARANTINED}
    failed = [f for f in unpublished if f.store_id not in quarantined_now]
    status = "held" if held else ("partial" if failed else "ok")
    record: dict[str, Any] = {
        "run_id": run_at.strftime("%Y%m%dT%H%M%SZ"),
        "started_at": iso(run_at),
        "finished_at": iso(datetime.now(UTC)),
        "duration_s": round(time.monotonic() - started, 1),
        "status": status,
        **_env_run_meta(),
        "stores_total": len(listed_now),
        "stores_ok": sum(1 for f in fetches if f.complete),
        "stores_not_updated": [
            {
                "store_id": f.store_id,
                "status": f.status,
                "reason": f.reason,
                "last_ok_at": last_ok.get(f.store_id),
                **({"health": QUARANTINED} if f.store_id in quarantined_now else {}),
            }
            for f in unpublished
        ],
        # Store health states (D-073): counts, the stale and quarantined stores, and the
        # stores that entered stale or quarantine with this run.
        "health": health_json(health_before, health_after),
        "stores_resting": [
            {
                **_resting_json(f, pace, f.store_id in started_rest),
                "last_ok_at": last_ok.get(f.store_id),
            }
            for f in resting
        ],
        "rows_observed": len(rows),
        "rows_live": rows_live,
        # Live rows this run read itself, and live rows kept from earlier runs for
        # the stores it did not update (D-065).
        "rows_published": rows_published,
        "rows_carried": max(0, rows_live - rows_published),
        # The stores whose rows this run published (D-065): last_ok_at and the public
        # counts come from it, so the slim run log needs no per-store reports.
        "published": [] if held else sorted(published),
        "rows_rejected": sum(rejected.values()),
        "duplicate_variants": duplicate_variants,
        "reject_examples": reject_examples,
        "compare_at_ignored": compare_at_ignored,
        "free_variants": free_variants,
        # Rows kept at their last good state: listed today with no usable price (INC-021).
        "rows_kept": sum(len(ids) for ids in kept.values()),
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
        # Stores whose .js was refused today, published on a .js match of the last 7
        # days (D-070).
        "js_memory": sum(1 for f in fetches if f.complete and f.js_memory),
        # How each store's US-dollar prices were proven (D-060).
        "currency": {
            "proven_today": sum(1 for f in fetches if f.currency_check == "proven today"),
            "proof_reused": sum(
                1 for f in fetches if (f.currency_check or "").startswith("proven 2")
            ),
            "not_proven": sum(1 for f in fetches if f.currency_check == "not proven"),
            "signals": sum(1 for f in fetches if f.currency_signal),
        },
        "edge": _edge_json(edge) if edge is not None else None,
        # Sequential shards of a sharded run (D-031); [] for a single-job run.
        "shards": shards or [],
        "guard": {
            "keys": guard.keys,
            "holds": [h.to_json() for h in guard.holds],
            "accepted_after_repeat": run_accepted or bool(guard.accepted),
            # Run-wide holds that held only the stores they point to (D-087), and those
            # that were a proven run-wide fault and held the run.
            "contained": guard.contained_by,
            "faults": sorted(h.key for h in guard.faults),
            # Stores held by a check this run, published by none (D-062).
            "held_stores": sorted(held_stores),
            "matched": guard.matched,
            "price_changed": guard.price_changed,
            "unexplained": guard.unexplained,
            "suspicious": guard.suspicious,
        },
        "stores": [
            f.report()
            | (
                {"rows_kept": {str(v): day for v, day in sorted(kept[f.store_id].items())}}
                if f.store_id in kept
                else {}
            )
            for f in fetches
        ],
        # Plain notes about this run, e.g. an accepted catalog shrink (D-056).
        "notes": notes,
        **({"group_first_day": group} if group else {}),
        # The daily list's changes of this run (D-084 Part B): benched, joined, an alert.
        **({"lineup": lineup_today} if lineup_today else {}),
        # Rows rises backed and published this run (D-084).
        **({"rows_rise_confirmed": guard.rise_confirmed} if guard.rise_confirmed else {}),
    }
    save_pace(data, pace, run_at)
    save_currency(data, proofs, run_at)
    # A store back at its new address leaves the state with the first run that
    # publishes it. A held run, and a run that did not publish that store (not read,
    # failed, held by a check), keep it there, so the run that does publish it still
    # starts it again from nothing: a starting point, not new products (INC-025).
    waiting = [sid for sid in back if held or sid not in published]
    if waiting:
        before = load_moved(data)
        moved = {**moved, **{sid: before[sid] for sid in waiting if sid in before}}
    save_moved(data, moved, run_at)
    record["pace"] = {"slower_next_run": pace.delays()}
    # When the next run is due (D-087): the same-day retry, or the next daily slot. The
    # dashboard and the feed say it on a held run.
    record["next_run"] = next_run(history, record, datetime.now(UTC).replace(microsecond=0))
    # The public feed: every finished run rewrites it. A held run keeps the last good
    # run's data in it, labelled held with that run's date and the next run (D-087), so
    # the feed never has an empty day. It never fails the run, and it never fails
    # silently either: the record says whether it was written, and a feed that could
    # not be built or written raises the alert (D-065).
    now = datetime.now(UTC).replace(microsecond=0)
    feed_text: str | None = None
    try:
        runs_now = [*history, record]
        built = build_feed(runs_now, build_status(runs_now, now), now, cfg.stores)
        if built is None:
            record["feed"] = {"written": False, "why": "no published run yet"}
        else:
            feed_text, dropped = fit_feed(built)
            record["feed"] = {
                "written": True,
                "bytes": len(feed_text.encode("utf-8")),
                "daily_rows_dropped": dropped,
            }
    except Exception as exc:
        record["feed"] = {"written": False, "error": f"{type(exc).__name__}: {exc}"[:300]}
        print(f"public feed not written: {record['feed']['error']}", flush=True)
    record["feed_written"] = bool(record["feed"].get("written"))
    append_run(data, record)
    try:
        write_status(data, build_status(read_runs(data), now))
        if feed_text is not None:
            try:
                write_feed_text(data, feed_text)
            except Exception as exc:
                error = f"{type(exc).__name__}: {exc}"[:300]
                record["feed"] = {"written": False, "error": error}
                print(f"public feed not written: {error}", flush=True)
                record["feed_written"] = False
                amend_last_run(data, {"feed": record["feed"], "feed_written": False})
    except BaseException:
        # The record is written and the status, or the word that the feed is not, could
        # not be: the run log would call a run finished whose status and feed still show
        # the run before. Its record goes, so it is a crashed run like any other: its
        # files are put back and the day is run again (INC-030).
        drop_run_record(data, str(record["run_id"]))
        raise
    code = EXIT_HELD if held else (EXIT_PARTIAL if failed else EXIT_OK)
    return code, record


# A listed option without a usable price keeps its last good row this many days; then it
# leaves the data like any option that is gone (INC-021).
KEEP_DAYS = 7


def kept_before(
    data: Path, history: list[dict[str, Any]], run_at: datetime
) -> dict[str, dict[int, str]]:
    """Store id -> variant id -> the first day its row was kept, from the published runs
    of the last ``KEEP_DAYS`` days (their detail files)."""
    out: dict[str, dict[int, str]] = {}
    since = iso(run_at - timedelta(days=KEEP_DAYS + 1))
    for r in history:
        if not r.get("rows_kept") or r.get("status") not in ("ok", "partial"):
            continue
        if str(r.get("started_at") or "") < since:
            continue
        for s in run_detail(data, r).get("stores") or []:
            for vid, day in (s.get("rows_kept") or {}).items():
                mine = out.setdefault(str(s.get("store_id")), {})
                mine[int(vid)] = min(mine.get(int(vid), str(day)), str(day))
    return out


def kept_rows(
    left_out: dict[str, set[int]],
    prev: dict[str, dict[int, PrevVersion]],
    published: set[str],
    before: dict[str, dict[int, str]],
    run_at: datetime,
) -> dict[str, dict[int, str]]:
    """The rows that stay as they are today: store id -> variant id -> the first day it
    was kept. Only a row the data holds, of a store published today, whose option is
    listed today without a usable row; not for longer than ``KEEP_DAYS``."""
    today = run_at.date()
    out: dict[str, dict[int, str]] = {}
    for sid in sorted(published):
        held_rows = prev.get(sid) or {}
        for vid in sorted(left_out.get(sid) or ()):
            if vid not in held_rows:
                continue
            first = (before.get(sid) or {}).get(vid, today.isoformat())
            try:
                age = (today - date.fromisoformat(first)).days
            except ValueError:
                age = 0
                first = today.isoformat()
            if 0 <= age < KEEP_DAYS:
                out.setdefault(sid, {})[vid] = first
    return out


def doubt_note(doubted: list[str]) -> str:
    """The run log's note when every store's product page was due (INC-024)."""
    n = len(doubted)
    return (
        f"currency: the last product page of {n} store{'s' if n != 1 else ''} did not prove "
        f"US dollars ({', '.join(doubted[:5])}{', ...' if n > 5 else ''}); every store's page "
        "was due in this run"
    )


def kept_note(kept: dict[str, dict[int, str]]) -> str:
    rows = sum(len(ids) for ids in kept.values())
    return (
        f"kept: {rows} options of {len(kept)} stores are listed without a price that can be "
        f"read ($0 or no amount); their last good rows stay for up to {KEEP_DAYS} days (INC-021)"
    )


def _lineup_today(cfg: RunConfig, run_at: datetime) -> dict[str, Any]:
    """The lineup job's changes for this run's day (``data/lineup.json``, D-084), when
    there were any to say: benched, joined, an alert or a note."""
    if not cfg.stores.exists():
        return {}
    today = dict(load_lineup(lineup_path(cfg.stores)).get("today") or {})
    if today.get("on") != run_at.date().isoformat():
        return {}
    if not (today.get("benched") or today.get("joined") or today.get("alert") or today.get("note")):
        return {}
    return today


def group_first_day(
    cfg: RunConfig,
    fetches: list[StoreFetch],
    run_at: datetime,
    resting_ids: set[str],
    pace: PaceState,
) -> dict[str, Any] | None:
    """The fallback of D-080 on a run that is a new-store group's first day
    (``config/store-start.yml``): when it reads under ``GROUP_FLOOR`` of its stores that
    are not resting or quarantined, the group (the stores whose first day this is)
    rests for ``REST_DAYS`` days from the next run, in ``pace``. No retry storm on new
    stores: they are not read again until the rest ends, and the owner hears of it
    (the alert names it). None on any other day."""
    if not cfg.stores.exists():
        return None
    every = {s.id for s in load_stores(cfg.stores, date.max)}
    fetched = {f.store_id for f in fetches}
    starts = load_start_dates(cfg.stores.parent / STORE_START_FILE, every)
    newest = sorted(sid for sid, on in starts.items() if on == run_at.date() and sid in fetched)
    if not newest:
        return None
    counted = [f for f in fetches if f.store_id not in resting_ids and f.status != "quarantined"]
    read = sum(1 for f in counted if f.complete or f.status == "held")
    share = read / len(counted) if counted else 1.0
    rested = rest_group(pace, newest, run_at) if share < GROUP_FLOOR else []
    note = (
        f"new store group of {run_at:%-d %b %Y}: {read} of {len(counted)} stores read "
        f"({share:.1%}), under {GROUP_FLOOR:.0%}; its {len(rested)} stores rest for "
        f"{REST_DAYS} days from the next run (D-080)"
    )
    return {
        "first_day": run_at.date().isoformat(),
        "stores": newest,
        "read": read,
        "counted": len(counted),
        "share": round(share, 4),
        "rested": rested,
        "note": note if rested else "",
    }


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


def resting_fetch(
    store: Store, run_at: datetime, until: datetime, label: str = RESTING
) -> StoreFetch:
    """A store not read in this run because it rests (D-056), for rate limits or with
    its new-store group (``GROUP_REST``, D-080)."""
    f = StoreFetch(store_id=store.id, host=store.host, observed_at=run_at)
    f.status = "resting"
    f.reason = f"{label} until {until:%-d %b %Y}"
    return f


def quarantined_fetch(store: Store, run_at: datetime) -> StoreFetch:
    """A quarantined store not read in this run: it is read on its weekday (D-073)."""
    f = StoreFetch(store_id=store.id, host=store.host, observed_at=run_at)
    f.status = "quarantined"
    f.reason = quarantine_reason(store.id)
    return f


def split_resting(
    stores: list[Store],
    pace: PaceState,
    run_at: datetime,
    quarantined: set[str] | frozenset[str] = frozenset(),
) -> tuple[list[Store], dict[str, StoreFetch]]:
    """The stores to read, and a fetch for each store not read now: one that rests
    (D-056), or a quarantined one off its weekly day (D-073)."""
    skipped: dict[str, StoreFetch] = {}
    for s in stores:
        until = pace.resting_until(s.id, run_at)
        if until is not None:
            skipped[s.id] = resting_fetch(s, run_at, until, pace.rest_label(s.id))
        elif s.id in quarantined and not weekly_read_due(s.id, run_at.date()):
            skipped[s.id] = quarantined_fetch(s, run_at)
    return [s for s in stores if s.id not in skipped], skipped


def load_quarantined(cfg: RunConfig, run_at: datetime) -> set[str]:
    """The stores quarantined after the last committed run (D-073)."""
    if not cfg.stores.exists():
        return set()
    listed = load_stores(cfg.stores, on=run_at.date(), skip_moved=True)
    return quarantined_ids(read_runs(cfg.data), [s.id for s in listed])


def _edge_json(edge: EdgeGuard) -> dict[str, Any]:
    return {
        # The runner was refused for the catalog: the shard stopped knocking (D-064).
        "runner_refused": edge.runner_refused,
        "throttle_events": edge.throttle_events,
        "witness_pauses": edge.witness_pauses,
        # Class-wide throttles (several stores refused one request class, INC-015).
        "class_throttles": dict(edge.class_throttles),
        "cooldown_s": round(edge.cooldown_s, 1),
        "final_interval_s": round(edge.current_interval_s, 2),
        "halted_reason": edge.halted_reason,
    }


def carried_edge(paths: list[Path], run_at: datetime) -> tuple[float, str | None]:
    """The slowest run-wide interval and the first halt of earlier shards of this run.

    A halt for the time budget is the shard's own. So is a refused runner (D-064): the
    next shard is a new runner with a new IP, so neither its halt nor the interval it
    slowed to while refused carries over. Any other halt (the circuit breaker) holds for
    the rest of the run (INC-005, D-033).
    """
    interval, halt = 0.0, None
    for path in paths:
        if not path.exists():
            continue
        payload = json.loads(path.read_text(encoding="utf-8"))
        if payload.get("run_at") != iso(run_at):
            continue
        e = payload.get("edge") or {}
        if e.get("runner_refused") or RUNNER_REFUSED_HALT in str(e.get("halted_reason") or ""):
            continue
        interval = max(interval, float(e.get("final_interval_s") or 0.0))
        reason = e.get("halted_reason")
        if reason and "time budget" not in reason and halt is None:
            halt = f"shard {payload['shard'][0]}: {reason}"
    return interval, halt


def daily_signer() -> Signer | None:
    """The key of the workflow's secret (D-096). A key that cannot be used never costs a
    day: the run says so and reads unsigned, as it did before."""
    try:
        signer = signer_from_env()
    except SigningError as exc:
        print(f"::warning::requests are not signed: {exc}", flush=True)
        return None
    print(f"half of the stores signed: {signer.keyid if signer else 'no, no key'}", flush=True)
    return signer


def write_shard(cfg: RunConfig, run_at: datetime) -> int:
    """Fetch this shard's stores and write them for the process step; no other output."""
    assert cfg.shard is not None
    assert cfg.fetch_out is not None
    k, n = cfg.shard
    started = time.monotonic()
    # The stores of the run's own start date, whenever this shard's job starts: every
    # shard and the process step split and list the same stores (D-033, D-076, G-11).
    stores = shard_stores(
        load_stores(cfg.stores, on=run_at.date(), skip_moved=True), run_at.date(), k, n
    )
    pace = load_pace(cfg.data)
    load_memories(cfg)
    cfg.signer = cfg.signer or daily_signer()
    to_read, resting = split_resting(stores, pace, run_at, load_quarantined(cfg, run_at))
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
        throttles = e.get("class_throttles") or {WITNESS: int(e.get("witness_pauses") or 0)}
        for cls, n in throttles.items():
            edge.class_throttles[cls] = edge.class_throttles.get(cls, 0) + int(n or 0)
        edge.cooldown_s += float(e["cooldown_s"])
        edge.current_interval_s = max(edge.current_interval_s, float(e["final_interval_s"]))
        if e.get("halted_reason"):
            halted.append(f"shard {payload['shard'][0]}: {e['halted_reason']}")
        refused = bool(e.get("runner_refused"))
        edge.runner_refused = edge.runner_refused or refused
        shards.append(
            {
                "shard": payload["shard"],
                "stores": len(payload["stores"]),
                "duration_s": payload["duration_s"],
                "requests": sum(int(f.get("requests") or 0) for f in payload["fetches"]),
                # The runner was refused for the catalog; its unread stores are not
                # blamed (D-064). Counted per day for the 157-store gate.
                "runner_refused": refused,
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


@dataclass
class Undo:
    """The files a run rewrites before it writes its record, as they were before it."""

    saved: dict[Path, bytes | None]

    @classmethod
    def of(cls, data: Path, run_at: datetime) -> Undo:
        run_id = run_at.strftime("%Y%m%dT%H%M%SZ")
        paths = [
            data / "latest" / "snapshot.csv",
            change_log_path(data, run_at),
            data / "pace.json",
            data / "currency.json",
            data / MOVED_FILE,
            detail_path(data, {"run_id": run_id, "started_at": iso(run_at)}),
        ]
        return cls({p: p.read_bytes() if p.exists() else None for p in paths})

    def restore(self) -> list[str]:
        """Put every file back; the names of those that could not be (the disk is
        still full, say). Never raises and never leaves a half-written copy."""
        failed: list[str] = []
        for path, content in self.saved.items():
            tmp = path.with_name(path.name + ".undo")
            try:
                if content is None:
                    path.unlink(missing_ok=True)
                elif not path.exists() or path.read_bytes() != content:
                    tmp.write_bytes(content)
                    tmp.replace(path)
            except OSError:
                failed.append(path.name)
            finally:
                with contextlib.suppress(OSError):
                    tmp.unlink(missing_ok=True)
        return failed


def run(cfg: RunConfig, now: datetime | None = None) -> int:
    started = time.monotonic()
    run_at = (cfg.run_at or now or datetime.now(UTC)).replace(microsecond=0)
    if cfg.shard is not None:
        return write_shard(cfg, run_at)
    run_id = run_at.strftime("%Y%m%dT%H%M%SZ")
    done = recorded_run(cfg.data, run_id)
    if done is not None:
        # The same run a second time (its job started again): nothing is written, so
        # the run log keeps one record per run and its counts stay true (G-10).
        print(f"run {run_id} is already recorded as {done['status']}: not processed again")
        return {"ok": EXIT_OK, "partial": EXIT_PARTIAL}.get(str(done["status"]), EXIT_HELD)
    later = newer_run(cfg.data, run_at)
    if later is not None:
        # A run of the past (its job started again after a later run finished): nothing
        # is read and nothing is written, the later run's data stays as it is (INC-029).
        print(
            f"run {run_id} started before run {later['run_id']}, which is recorded as "
            f"{later['status']}: a run of the past is not processed"
        )
        return {"ok": EXIT_OK, "partial": EXIT_PARTIAL}.get(str(later["status"]), EXIT_HELD)
    if cfg.fetch_in:
        # The run started with its first shard: duration and record time from there.
        started -= max(0.0, (datetime.now(UTC) - run_at).total_seconds())
    stores = load_stores(cfg.stores, on=run_at.date(), skip_moved=True)
    if cfg.only:
        stores = [s for s in stores if s.id in cfg.only]
    undo = Undo.of(cfg.data, run_at)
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
            load_memories(cfg)
            to_read, resting = split_resting(stores, pace, run_at, load_quarantined(cfg, run_at))
            read = {
                f.store_id: f for f in asyncio.run(fetch_all(to_read, cfg, run_at.date(), edge))
            }
            fetches = [resting.get(s.id) or read[s.id] for s in stores]
        code, record = process(cfg, fetches, run_at, started, edge, shards)
    except Exception as exc:
        not_restored: list[str] = []
        if recorded_run(cfg.data, run_id) is None:
            # It crashed before its record was written: the snapshot, the day's change
            # log and the memories go back as they were, so the crashed record below is
            # committed with data that an earlier run explains (review R-13, G-12).
            not_restored = undo.restore()
        append_run(
            cfg.data,
            {
                "run_id": run_id,
                "started_at": iso(run_at),
                "finished_at": iso(datetime.now(UTC)),
                "duration_s": round(time.monotonic() - started, 1),
                "status": "crashed",
                **_env_run_meta(),
                "error": (
                    f"{type(exc).__name__}: {exc}"[:500]
                    + (f"; not put back: {', '.join(not_restored)}" if not_restored else "")
                ),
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
