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
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from pricemon import __version__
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
    RUNNER_REFUSED,
    WITNESS_THROTTLED,
    CurrencyPlan,
    StoreFetch,
    fetch_store,
    give_up_witness,
    resume_witness,
    retry_second_source,
)
from pricemon.guard import (
    PrevVersion,
    accept_repeat,
    check_batch,
    same_shrink,
    shrink_note,
)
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
    amend_last_run,
    append_changes,
    append_run,
    build_status,
    event_counts,
    iso,
    last_ok_times,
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
    rate_limit_failure,
    save_pace,
    update_pace,
)
from pricemon.polite import (
    CATALOG,
    CLASS_WIDE_HOSTS,
    RUNNER_REFUSED_HALT,
    WITNESS,
    EdgeGuard,
    PoliteConfig,
    StoreSession,
    make_client,
)
from pricemon.schedule import dispatch_slot
from pricemon.stores import (
    STORE_PACE_FILE,
    Store,
    load_min_delays,
    load_retired,
    load_stores,
    unlisted_ids,
)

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
    # The retry runner (D-073): read --fetch-in (the shard files), write --fetch-out.
    retry: bool = False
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


def currency_plans(cfg: RunConfig, stores: list[Store], day: Any) -> dict[str, CurrencyPlan]:
    """Each store's currency plan for the day (D-060); empty without the memory."""
    if cfg.currency is None:
        return {}
    return {s.id: cfg.currency.plan(s.id, day, cfg.prev_prices.get(s.id)) for s in stores}


def load_memories(cfg: RunConfig) -> None:
    """The committed per-store memories a fetching step reads (D-056, D-060)."""
    cfg.store_delays = load_pace(cfg.data).delays()
    cfg.min_delays = load_min_delays(cfg.stores.parent / STORE_PACE_FILE)
    cfg.currency = load_currency(cfg.data)
    cfg.prev_prices = load_prev_prices(cfg.data / "latest" / "snapshot.csv")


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
    async with nullcontext(client) if client is not None else make_client() as http:

        def session_for(store: Store, config: PoliteConfig, defer: bool = True) -> StoreSession:
            # One time source for the run: the edge guard's clock and sleep.
            return StoreSession(
                client=http,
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
            f.catalog_kept = False
            f.refused_runner = "catalog"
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
    rounds: int = WITNESS_ROUNDS,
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

    for round_no in range(1, rounds + 1):
        final = round_no == rounds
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


# A runner refused for the second source (INC-017, D-073): at least CLASS_WIDE_HOSTS
# stores, and more than half of the stores whose catalog it read, had their second-source
# check refused with 429 to the end of the shard (run #67, shard 2: 42 of 58; 6 Dec,
# shard 2: 55 of 57). The runner's limit, not the stores': their checks go to the retry
# runner and their pace does not change.
def second_source_counts(fetches: Iterable[StoreFetch]) -> tuple[int, int]:
    """(stores whose second source stayed refused, stores whose catalog was read)."""
    refused = read = 0
    for f in fetches:
        if f.catalog_kept:
            refused += 1
            read += 1
        elif f.status in ("ok", "mismatch", "held", "excluded"):
            read += 1
    return refused, read


def runner_refused_second_source(fetches: Iterable[StoreFetch]) -> bool:
    refused, read = second_source_counts(fetches)
    return refused >= CLASS_WIDE_HOSTS and 2 * refused > read


# The retry runner (D-073): after the last shard, ONE fresh runner of the same run tries
# once more what a refused runner left: the stores a shard refused for the catalog never
# read (read whole), and the second-source checks of a runner refused for them (the
# catalog read earlier in the run is kept). One try per store per run, never a third
# runner, never a proxy, never a faster pace: the run-wide pace of the shards and each
# store's own pace (D-056). Refused again, a store is "not updated" with its last_ok_at;
# a refused second source may then fall back on the .js memory (D-074).
RETRY_STORE, RETRY_SECOND = "store", "second source"
RETRY_RECOVERED = "recovered"
RETRY_REFUSED = "refused again"
RETRY_FAILED = "failed"
RETRY_NOT_TRIED = "not tried"


@dataclass
class RetryPlan:
    """What the retry runner tries, in this order: second-source checks (cheap, their
    catalog already read), then whole stores."""

    second_source: list[str] = field(default_factory=list)
    stores: list[str] = field(default_factory=list)

    def __bool__(self) -> bool:
        return bool(self.second_source or self.stores)

    def kind(self, store_id: str) -> str | None:
        if store_id in self.second_source:
            return RETRY_SECOND
        return RETRY_STORE if store_id in self.stores else None

    def to_json(self) -> dict[str, list[str]]:
        return {"second_source": list(self.second_source), "stores": list(self.stores)}


def plan_retry(payloads: Iterable[dict[str, Any]]) -> RetryPlan:
    """The retry runner's work, from the shard files of the run (never a retry file):
    the unread stores of a shard refused for the catalog (D-064), and the stores whose
    second source stayed refused on a runner refused for it (INC-017)."""
    plan = RetryPlan()
    for payload in sorted(payloads, key=lambda p: int(p["shard"][0])):
        fetches = [StoreFetch.from_json(f) for f in payload.get("fetches") or []]
        if (payload.get("edge") or {}).get("runner_refused"):
            plan.stores += [
                f.store_id for f in fetches if (f.reason or "").startswith(RUNNER_REFUSED)
            ]
        flag = (payload.get("second_source") or {}).get("refused")
        if flag if flag is not None else runner_refused_second_source(fetches):
            plan.second_source += [f.store_id for f in fetches if f.catalog_kept]
    return plan


def retry_outcome(f: StoreFetch) -> str:
    """How one store's try on the retry runner ended (its ``retry`` field)."""
    reason = f.reason or ""
    if f.complete:
        return RETRY_RECOVERED
    if (
        f.catalog_kept
        or reason.startswith((WITNESS_THROTTLED, RUNNER_REFUSED))
        or rate_limit_failure(f)
    ):
        return f"{RETRY_REFUSED}: {reason}"
    return f"{RETRY_FAILED}: {reason or f.status}"


def _untried(store: Store, kind: str, outcome: str, run_at: datetime) -> StoreFetch:
    """A planned store the retry runner sent no request for, and why."""
    f = StoreFetch(store_id=store.id, host=store.host, observed_at=run_at)
    f.reason, f.retry, f.retry_kind = outcome.split(": ", 1)[-1], outcome, kind
    return f


async def retry_all(
    plan: RetryPlan,
    firsts: dict[str, StoreFetch],
    stores: dict[str, Store],
    cfg: RunConfig,
    run_at: datetime,
    edge: EdgeGuard,
    client: httpx.AsyncClient | None = None,
) -> list[StoreFetch]:
    """The retry runner's one try per planned store (D-073). Second-source checks go one
    store at a time, retried in place at most WITNESS_ATTEMPTS times per request; once
    CLASS_WIDE_HOSTS stores in a row are refused again, the rest are not knocked on
    ("refused again", no request). Whole stores are read as in a shard, with one
    deferred-witness round and no late pass."""
    day = run_at.date()
    edge.store_scoped = True
    planned = [stores[i] for i in [*plan.second_source, *plan.stores] if i in stores]
    plans = currency_plans(cfg, planned, day)
    results: dict[str, StoreFetch] = {}

    def left() -> float:
        return math.inf if edge.deadline is None else edge.deadline - edge.clock()

    def stopped_why() -> str:
        why = edge.halted_reason or ""
        return f"{RETRY_REFUSED}: {why}" if edge.runner_refused else f"{RETRY_NOT_TRIED}: {why}"

    async with nullcontext(client) if client is not None else make_client() as http:

        def session_for(store: Store, config: PoliteConfig, defer: bool = True) -> StoreSession:
            return StoreSession(
                client=http,
                base_url=store.base_url,
                config=config,
                edge=edge,
                sleep=edge.sleep,
                clock=edge.clock,
                defer_witness=defer,
                known_slow=store.id in cfg.store_delays,
            )

        second = [stores[i] for i in plan.second_source if i in stores and i in firsts]
        for i, store in enumerate(second):
            edge.check_deadline()
            outcome = None
            if edge.halted_reason:
                outcome = stopped_why()
            elif edge.class_wide(WITNESS):
                outcome = (
                    f"{RETRY_REFUSED}: the retry runner's second source was refused too "
                    f"({CLASS_WIDE_HOSTS} stores in a row)"
                )
            elif left() < WITNESS_STORE_S:
                outcome = f"{RETRY_NOT_TRIED}: not enough time left in the run budget"
            if outcome is not None:
                for rest in second[i:]:
                    results[rest.id] = _untried(rest, RETRY_SECOND, outcome, run_at)
                break
            config = polite_for(cfg, store.id)
            config = replace(config, max_attempts=min(config.max_attempts, WITNESS_ATTEMPTS))
            out = await retry_second_source(
                session_for(store, config, False), store, day, firsts[store.id], plans.get(store.id)
            )
            out.retry, out.retry_kind = retry_outcome(out), RETRY_SECOND
            results[store.id] = out
            _log(out, prefix="retry ")

        whole = [stores[i] for i in plan.stores if i in stores]
        edge.check_deadline()
        if whole and edge.halted_reason:
            for store in whole:
                results[store.id] = _untried(store, RETRY_STORE, stopped_why(), run_at)
        elif whole:
            gate = asyncio.Semaphore(cfg.concurrency)
            sessions: dict[str, StoreSession] = {}

            async def one(store: Store) -> StoreFetch:
                async with gate:
                    session = sessions[store.id] = session_for(store, polite_for(cfg, store.id))
                    result = await fetch_store(session, store, day, plans.get(store.id))
                    _log(result, prefix="retry ")
                    return result

            order = sorted(daily_order(whole, day), key=lambda s: s.id in cfg.store_delays)
            got = {r.store_id: r for r in await asyncio.gather(*(one(s) for s in order))}
            await _witness_pass(order, got, sessions, plans, day, edge, rounds=1)
            if edge.runner_refused:
                blame_runner(got.values(), edge.halted_reason or RUNNER_REFUSED_HALT)
            for sid, f in got.items():
                f.retry, f.retry_kind = retry_outcome(f), RETRY_STORE
                results[sid] = f
    return [results[s.id] for s in planned if s.id in results]


def with_retry(first: StoreFetch, second: StoreFetch | None, kind: str) -> StoreFetch:
    """One store's result after the retry runner: the retry's answer when it sent a
    request (its counts added to the first runner's), else the first result with why
    the retry did not happen. A planned store missing from the retry file was not tried:
    the retry runner did not finish."""
    if second is None:
        first.retry = f"{RETRY_NOT_TRIED}: the retry runner did not finish"
        first.retry_kind = kind
        return first
    if not second.requests:
        first.retry, first.retry_kind = second.retry, kind
        return first
    kept = second
    kept.requests = first.requests + second.requests
    kept.retries = first.retries + second.retries
    kept.retry_causes = first.retry_causes + second.retry_causes
    kept.retry_details = first.retry_details + second.retry_details
    kept.request_log = first.request_log + second.request_log
    kept.class_wide_429s = first.class_wide_429s + second.class_wide_429s
    kept.elapsed_s = round(first.elapsed_s + second.elapsed_s, 1)
    kept.late_retry = first.late_retry
    kept.witness_deferred = first.witness_deferred
    kept.refused_runner = first.refused_runner or second.refused_runner
    kept.retry_kind = kind
    if kind == RETRY_SECOND and first.catalog_kept and (kept.retry or "").startswith(RETRY_REFUSED):
        # Refused again before the check could run (robots.txt, the retry runner itself):
        # the catalog read earlier in the run is still the day's catalog (D-074).
        kept.products, kept.catalog_kept = first.products, True
    return kept


def apply_js_memory(
    fetches: list[StoreFetch], cfg: RunConfig, run_at: datetime
) -> list[dict[str, Any]]:
    """The .js memory (D-074): a store whose second source was refused on its runner
    and refused again on the retry runner is published on its latest .js match of the
    last 7 days, when today's catalog was read and its US-dollar proof is valid with no
    change signal. The batch guard and store checks still run on it afterwards. Returns
    the stores it stood in for, each with the date and run of its match.

    The match is the store's latest ``.js`` check in ``data/currency.json`` (D-070): a
    later mismatch replaces it, and a store published on the memory has no check of
    its own that day, so the memory never renews itself."""
    eligible = [
        f
        for f in fetches
        if f.catalog_kept and f.products and (f.retry or "").startswith(RETRY_REFUSED)
    ]
    if not eligible:
        return []
    proofs = load_currency(cfg.data)
    prev_prices = load_prev_prices(cfg.data / "latest" / "snapshot.csv")
    used: list[dict[str, Any]] = []
    for f in eligible:
        plan = proofs.plan(f.store_id, run_at.date(), prev_prices.get(f.store_id))
        if plan.js_checked is None:
            continue  # no .js match in the last 7 days (or a later mismatch)
        if plan.proof is None or f.currency_signal:
            continue  # no valid US-dollar proof without a change signal: no publish
        check = proofs.js[f.store_id]
        f.status, f.reason = "ok", None
        f.js_memory, f.js_memory_run = plan.js_checked, check.run_id
        f.currency_check = f"proven {plan.proof}" + (
            f"; re-proof due ({plan.due}) not done: second source refused" if plan.due else ""
        )
        used.append(
            {"store_id": f.store_id, "js_match_on": plan.js_checked, "run_id": check.run_id}
        )
    return used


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
    retry: dict[str, Any] | None = None,
) -> tuple[int, dict[str, Any]]:
    """Validate, guard, merge and write outputs. Returns (exit code, run record)."""
    data = cfg.data
    # A refused second source, refused again on the retry runner, may stand on the .js
    # memory (D-074); the checks below run on it like on any store.
    memory = apply_js_memory(fetches, cfg, run_at)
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
    history = read_runs(data)
    last = history[-1] if history else None
    last_guard = (last or {}).get("guard") or {}
    guard = check_batch(per_store, prev, rejected, non_usd, last_guard.get("holds") or [])
    # A store hold holds that store only (D-062); a run-wide hold holds the run. A
    # rows drop repeated with the same lower count is a real shrink (D-056).
    run_holds = guard.run_holds
    run_accepted = bool(run_holds) and (
        accept_repeat(
            [h.key for h in run_holds],
            last["status"] if last else None,
            last_guard.get("keys", []),
        )
        and same_shrink(run_holds, last_guard.get("holds") or [])
    )
    notes = [shrink_note(h) for h in guard.accepted]
    notes += [shrink_note(h) for h in run_holds] if run_accepted else []
    held = bool(run_holds) and not run_accepted
    held_stores = guard.held_stores
    for f in fetches:
        if f.store_id in held_stores and f.complete:
            # Read and checked, not published: its last good rows stay live (D-062).
            f.status = "held"
            f.reason = "held by a check: " + "; ".join(held_stores[f.store_id])
    published = {sid: r for sid, r in per_store.items() if sid not in held_stores}

    events_by_type: dict[str, int] = {}
    rows_live = sum(len(v) for v in prev.values())
    rows_published = 0
    retired_closed = 0
    stores_added: list[str] = []
    baseline_rows = 0
    if not held:
        retired = {r.id for r in load_retired(cfg.stores)}
        result = merge(
            con, [r for rs in published.values() for r in rs], set(published), run_at, retired
        )
        retired_closed = result.retired_closed
        write_snapshot(con, result.open_versions, snapshot)
        append_changes(data, result.events, run_at)
        events_by_type = event_counts(result.events)
        # Stores read for the first time (added to the list): every option is "new",
        # a starting point, not a change (D-031).
        stores_added = sorted(set(published) - set(prev))
        baseline_rows = sum(
            1 for e in result.events if e.event == "new" and e.store_id in stores_added
        )
        rows_live = len(result.open_versions)
        rows_published = sum(len(v) for v in published.values())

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
    update_currency(proofs, fetches, run_at)
    if cfg.stores.exists():
        listed = {s.id for s in load_stores(cfg.stores)}
        pace.stores = {k: v for k, v in pace.stores.items() if k in listed}
        keep_listed(proofs, listed)
    # When each store's data was last published (shown for stores not updated, D-061).
    last_ok = last_ok_times(history)
    # A resting store is counted apart and never makes the run partial (D-056).
    resting = [f for f in fetches if f.status == "resting" or f.store_id in started_rest]
    resting_ids = {f.store_id for f in resting}
    failed = [f for f in fetches if not f.complete and f.store_id not in resting_ids]
    for f in failed:
        # A kept catalog that was not published is not part of the record (D-073).
        if f.catalog_kept and f.status == "failed":
            f.products = []
    for m in memory:
        sid = m["store_id"]
        m["rows"] = len(published.get(sid) or []) if not held else 0
        m["published"] = not held and sid in published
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
            {
                "store_id": f.store_id,
                "status": f.status,
                "reason": f.reason,
                "last_ok_at": last_ok.get(f.store_id),
            }
            for f in failed
        ],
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
        # The retry runner (D-073): what it was given, and how each try ended.
        "retry_runner": _retry_json(retry, fetches),
        # The .js memory (D-074): stores whose refused second source stood on an earlier
        # .js match, with its date, and the live rows this run published from them.
        "js_memory": {
            "stores": memory,
            "rows": sum(int(m["rows"]) for m in memory),
        },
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
            # Stores held by a check this run, published by none (D-062).
            "held_stores": sorted(held_stores),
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
    save_currency(data, proofs, run_at)
    record["pace"] = {"slower_next_run": pace.delays()}
    # The public feed: only a published (ok or partial) run rewrites it, so a held run
    # leaves it as it was and its age shows the staleness. It never fails the run, and
    # it never fails silently either: the record says whether it was written, and a
    # feed that could not be built or written raises the alert (D-065).
    now = datetime.now(UTC).replace(microsecond=0)
    feed_text: str | None = None
    if held:
        record["feed"] = {"written": False, "why": "held run: the feed keeps the last one"}
    else:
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
    write_status(data, build_status(read_runs(data), now))
    if feed_text is not None:
        try:
            write_feed_text(data, feed_text)
        except Exception as exc:
            record["feed"] = {"written": False, "error": f"{type(exc).__name__}: {exc}"[:300]}
            print(f"public feed not written: {record['feed']['error']}", flush=True)
            record["feed_written"] = False
            amend_last_run(data, {"feed": record["feed"], "feed_written": False})
    code = EXIT_HELD if held else (EXIT_PARTIAL if failed else EXIT_OK)
    return code, record


def _retry_json(retry: dict[str, Any] | None, fetches: list[StoreFetch]) -> dict[str, Any]:
    """The run record's ``retry_runner`` (D-073), counted from the stores' outcomes."""
    tried = [f for f in fetches if f.retry]
    out: dict[str, Any] = {
        "planned": {
            "second_source": sum(1 for f in tried if f.retry_kind == RETRY_SECOND),
            "stores": sum(1 for f in tried if f.retry_kind == RETRY_STORE),
        },
        "ran": False,
        "why": None,
        "duration_s": 0.0,
        "requests": 0,
        "runner_refused": False,
    }
    out.update(retry or {})
    for key, prefix in (
        ("recovered", RETRY_RECOVERED),
        ("refused_again", RETRY_REFUSED),
        ("failed", RETRY_FAILED),
        ("not_tried", RETRY_NOT_TRIED),
    ):
        out[key] = sum(1 for f in tried if (f.retry or "").startswith(prefix))
    return out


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
        if payload.get("run_at") != iso(run_at) or payload.get("retry"):
            continue  # another run, or the retry runner's own file (D-073)
        e = payload.get("edge") or {}
        if e.get("runner_refused") or RUNNER_REFUSED_HALT in str(e.get("halted_reason") or ""):
            continue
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
    load_memories(cfg)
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
    refused, read_n = second_source_counts(fetches)
    second_refused = runner_refused_second_source(fetches)
    if second_refused:
        # This runner was refused the second source (INC-017): the stores it refused are
        # not blamed, and their checks go to the retry runner (D-073).
        for f in fetches:
            if f.catalog_kept or f.witness_deferred:
                f.refused_runner = f.refused_runner or RETRY_SECOND
        print(f"shard {k}/{n}: second source refused for {refused} of {read_n} stores", flush=True)
    payload = {
        "run_at": iso(run_at),
        "shard": [k, n],
        "stores": [s.id for s in stores],
        "duration_s": round(time.monotonic() - started, 1),
        "edge": _edge_json(edge),
        # INC-017: the runner was refused the second source for most of its stores.
        "second_source": {"refused": second_refused, "stores": refused, "read": read_n},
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


def write_retry(cfg: RunConfig, run_at: datetime) -> int:
    """The retry runner (D-073): read the run's shard files, try once what a refused
    runner left, and write the retry file for the process step; no other output. Sends
    no request when there is nothing to retry or an earlier shard tripped the breaker."""
    assert cfg.fetch_out is not None
    started = time.monotonic()
    payloads, firsts = [], {}
    for path in cfg.fetch_in:
        if not path.exists():
            continue
        payload = json.loads(path.read_text(encoding="utf-8"))
        if payload.get("run_at") != iso(run_at) or payload.get("retry"):
            continue
        payloads.append(payload)
        for f in payload.get("fetches") or []:
            firsts[f["store_id"]] = StoreFetch.from_json(f)
    plan = plan_retry(payloads)
    why: str | None = None
    edge: EdgeGuard | None = None
    results: list[StoreFetch] = []
    shard_files = [p for p in cfg.fetch_in if p.exists()]
    prev_interval, prev_halt = carried_edge(shard_files, run_at)
    stores = {s.id: s for s in load_stores(cfg.stores)}
    if not plan:
        why = "nothing to retry"
    elif prev_halt:
        # The breaker (challenge pages) holds for the rest of the run (D-033, D-064).
        why = f"{RETRY_NOT_TRIED}: halted in an earlier shard ({prev_halt})"
        results = [
            _untried(stores[i], plan.kind(i) or RETRY_STORE, why, run_at)
            for i in [*plan.second_source, *plan.stores]
            if i in stores
        ]
    else:
        load_memories(cfg)
        edge = EdgeGuard(
            interval_s=cfg.edge_interval_s,
            jitter_s=cfg.edge_jitter_s,
            deadline=time.monotonic() + cfg.budget_s,
            current_interval_s=max(cfg.edge_interval_s, prev_interval),
        )
        print(
            f"retry runner: {len(plan.second_source)} second-source checks, "
            f"{len(plan.stores)} whole stores",
            flush=True,
        )
        results = asyncio.run(retry_all(plan, firsts, stores, cfg, run_at, edge))
    out = {
        "run_at": iso(run_at),
        "retry": True,
        "planned": plan.to_json(),
        "why": why,
        "duration_s": round(time.monotonic() - started, 1),
        "edge": _edge_json(edge) if edge is not None else None,
        "fetches": [f.to_json() for f in results],
    }
    cfg.fetch_out.parent.mkdir(parents=True, exist_ok=True)
    tmp = cfg.fetch_out.with_name(cfg.fetch_out.name + ".tmp")
    tmp.write_text(json.dumps(out), encoding="utf-8")
    tmp.replace(cfg.fetch_out)
    counts = Counter((f.retry or "").split(":", 1)[0] for f in results)
    print(f"retry runner: {why or dict(counts)}, {sum(f.requests for f in results)} requests")
    return EXIT_OK


def read_shards(
    cfg: RunConfig, stores: list[Store], run_at: datetime
) -> tuple[list[StoreFetch], EdgeGuard, list[dict[str, Any]], dict[str, Any]]:
    """The fetches of every shard file, in store-list order, with the retry runner's
    answers in place (D-073); stores of a missing shard are failed fetches. Returns the
    fetches, the combined edge counters, the shards and the retry runner's summary."""
    by_id: dict[str, StoreFetch] = {}
    edge = EdgeGuard(interval_s=cfg.edge_interval_s, jitter_s=cfg.edge_jitter_s)
    edge.current_interval_s = 0.0
    shards: list[dict[str, Any]] = []
    halted: list[str] = []
    payloads: list[dict[str, Any]] = []
    retry_payload: dict[str, Any] | None = None
    for path in cfg.fetch_in:
        if not path.exists():
            continue
        payload = json.loads(path.read_text(encoding="utf-8"))
        if payload.get("run_at") != iso(run_at):
            raise ValueError(f"{path} belongs to run {payload.get('run_at')}, not {iso(run_at)}")
        if payload.get("retry"):
            retry_payload = payload  # the retry runner's file (D-073), applied below
            continue
        payloads.append(payload)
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
                # The runner was refused the second source for most of its stores
                # (INC-017); their checks went to the retry runner (D-073).
                "second_source_refused": bool((payload.get("second_source") or {}).get("refused")),
            }
        )
    if not shards:
        # Every shard failed (or none was downloaded): a crash, not a quiet run in
        # which every store keeps its old prices.
        raise RuntimeError("no shard file to process")
    edge.current_interval_s = edge.current_interval_s or cfg.edge_interval_s
    edge.halted_reason = "; ".join(halted) or None
    retry = _apply_retry(by_id, plan_retry(payloads), retry_payload, edge)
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
    return fetches, edge, sorted(shards, key=lambda x: int(x["shard"][0])), retry


def _apply_retry(
    by_id: dict[str, StoreFetch],
    plan: RetryPlan,
    payload: dict[str, Any] | None,
    edge: EdgeGuard,
) -> dict[str, Any]:
    """Put the retry runner's answers in place of the first ones (D-073), in
    ``by_id``; returns what the run record says about the retry runner."""
    got: dict[str, StoreFetch] = {}
    if payload is not None:
        got = {f["store_id"]: StoreFetch.from_json(f) for f in payload.get("fetches") or []}
    # The retry runner's own requests, counted before its answers take in the first ones.
    sent = sum(f.requests for f in got.values())
    if payload is not None:
        e = payload.get("edge") or {}
        edge.throttle_events += int(e.get("throttle_events") or 0)
        for cls, n in (e.get("class_throttles") or {}).items():
            edge.class_throttles[cls] = edge.class_throttles.get(cls, 0) + int(n or 0)
        edge.cooldown_s += float(e.get("cooldown_s") or 0.0)
    for sid in [*plan.second_source, *plan.stores]:
        first = by_id.get(sid)
        kind = plan.kind(sid)
        if first is None or kind is None:
            continue
        by_id[sid] = with_retry(first, got.get(sid), kind)
    if payload is None:
        why = "the retry runner did not finish" if plan else "nothing to retry"
        return {"ran": False, "why": why}
    e = payload.get("edge") or {}
    return {
        "ran": sent > 0,
        "why": payload.get("why"),
        "duration_s": float(payload.get("duration_s") or 0.0),
        "requests": sent,
        "runner_refused": bool(e.get("runner_refused")),
    }


def run(cfg: RunConfig, now: datetime | None = None) -> int:
    started = time.monotonic()
    run_at = (cfg.run_at or now or datetime.now(UTC)).replace(microsecond=0)
    if cfg.retry:
        return write_retry(cfg, run_at)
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
        retry: dict[str, Any] | None = None
        if cfg.fetch_in:
            fetches, edge, shards, retry = read_shards(cfg, stores, run_at)
        else:
            pace = load_pace(cfg.data)
            load_memories(cfg)
            to_read, resting = split_resting(stores, pace, run_at)
            read = {
                f.store_id: f for f in asyncio.run(fetch_all(to_read, cfg, run_at.date(), edge))
            }
            fetches = [resting.get(s.id) or read[s.id] for s in stores]
        code, record = process(cfg, fetches, run_at, started, edge, shards, retry)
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
    p.add_argument(
        "--retry",
        action="store_true",
        help="the retry runner: try once what a refused runner left (--fetch-in, --fetch-out)",
    )
    a = p.parse_args(argv)
    if a.retry and a.fetch_out is None:
        p.error("--retry needs --fetch-out")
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
        retry=a.retry,
        run_at=parse_iso(a.run_at) if a.run_at else None,
    )
    return run(cfg)


if __name__ == "__main__":
    sys.exit(main())
