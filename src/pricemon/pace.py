"""Per-store pace memory and resting stores, committed in ``data/pace.json`` (D-056).

A store that answered "slow down" (HTTP 429, or 503) in a run starts the next run
at a slower pace for its host: twice its delay of that run, up to ``MAX_DELAY_S``,
with the retry backoff stretched by the same factor, and late in its shard. After
``CLEAN_RUNS_TO_DECAY`` clean runs in a row (read, no 429 or 503) it is back at the
normal pace. The run-wide pace (``EdgeGuard``) and robots.txt rules are unchanged:
this only ever makes a store slower.

A store that fails with rate limits in ``REST_AFTER`` runs in a row (runs in which
it was read and answered 429 or 503 until its retries ran out; a halt, a block, a
store not read, or 429s answered while several stores were refused for the same
request class, the runner's limit (INC-015), never count; a store not read because
its runner was refused changes nothing, D-064) rests for ``REST_DAYS``
days: it is not read, keeps its last good prices, and every surface shows it as
"resting (rate-limited)". After the
rest it is read again; a clean read ends the count, another rate-limited failure
sends it back to rest at once.

A new-store group can be rested too (D-080): when the run on a group's first day
reads under ``GROUP_FLOOR`` of its stores that are not resting or quarantined, that
group rests for ``REST_DAYS`` days from the next run (``rest_group``), labelled
``GROUP_REST``, so a bad first day never turns into a retry storm on new stores.

The state is read by every shard (from the commit the run started on) and written
by the process step, which commits it with the rest of ``data/``.
"""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from pricemon.fetch import RUNNER_REFUSED, WITNESS_THROTTLED, StoreFetch

STATE_FILE = "pace.json"
# The daily per-store delay (RunConfig.polite, D-005).
BASE_DELAY_S = 4.0
MAX_DELAY_S = 32.0
CLEAN_RUNS_TO_DECAY = 3
REST_AFTER = 3
REST_DAYS = 7
RESTING = "resting (rate-limited)"
# The newest group of a store addition, rested after a weak first day (D-080).
NEW_GROUP = "new store group"
GROUP_REST = f"resting ({NEW_GROUP})"
GROUP_FLOOR = 0.95
RATE_LIMIT_CAUSES = frozenset({"http 429", "http 503"})
_RATE_LIMIT_REASON = re.compile(r"\bhttp (429|503)\b")
_EXHAUSTED = re.compile(r"retries exhausted: http (429|503)$")


@dataclass
class StorePace:
    """What the monitor remembers about one store's pace."""

    # The per-store delay for the next run; None = the normal pace.
    delay_s: float | None = None
    # Clean runs in a row since the last rate limit (counts towards the decay).
    clean_runs: int = 0
    # The last run in which the store answered 429 or 503.
    last_rate_limited: str | None = None
    # Runs in a row in which the store failed with rate limits.
    rate_limited_runs: int = 0
    # The current or last rest (UTC ISO), until a clean read clears it.
    resting_since: str | None = None
    resting_until: str | None = None
    # Why it rests, when not for rate limits: GROUP_REST (D-080). None: rate-limited.
    rest_reason: str | None = None

    def empty(self) -> bool:
        return self.delay_s is None and not self.rate_limited_runs and not self.resting_until


@dataclass
class PaceState:
    stores: dict[str, StorePace] = field(default_factory=dict)

    def delay_for(self, store_id: str, base: float = BASE_DELAY_S) -> float:
        entry = self.stores.get(store_id)
        return entry.delay_s if entry and entry.delay_s else base

    def slowed_ids(self) -> set[str]:
        return {sid for sid, e in self.stores.items() if e.delay_s}

    def resting_until(self, store_id: str, at: datetime) -> datetime | None:
        """The end of the store's rest if it is resting at ``at``, else None."""
        entry = self.stores.get(store_id)
        if entry is None or not entry.resting_until:
            return None
        until = _parse(entry.resting_until)
        return until if until > at else None

    def resting_since(self, store_id: str) -> str | None:
        entry = self.stores.get(store_id)
        return entry.resting_since if entry else None

    def rest_label(self, store_id: str) -> str:
        """How a resting store is shown: rate-limited, or its group's rest (D-080)."""
        entry = self.stores.get(store_id)
        return entry.rest_reason if entry and entry.rest_reason else RESTING

    def resting_ids(self, at: datetime) -> set[str]:
        return {sid for sid in self.stores if self.resting_until(sid, at)}

    def delays(self) -> dict[str, float]:
        return {sid: e.delay_s for sid, e in sorted(self.stores.items()) if e.delay_s}

    def to_json(self) -> dict[str, Any]:
        # ``rest_reason`` is written only when set (D-080): the file is unchanged for
        # every store resting for rate limits or read slower.
        return {
            sid: {k: v for k, v in asdict(e).items() if k != "rest_reason" or v}
            for sid, e in sorted(self.stores.items())
        }


def _is_halt(reason: str) -> bool:
    return "run halted" in reason or reason.startswith("not read:")


def hit_rate_limit(f: StoreFetch) -> bool:
    """The store itself answered 429 or 503 in this run (a run-wide halt is not the
    store's answer)."""
    if any(c in RATE_LIMIT_CAUSES for c in f.retry_causes):
        return True
    reason = f.reason or ""
    return not _is_halt(reason) and bool(_RATE_LIMIT_REASON.search(reason))


def late_retry_eligible(f: StoreFetch) -> bool:
    """The store failed only because it kept answering 429 or 503: worth one more
    try at the end of the shard, after a cooldown. A block, a challenge, a network
    error or a halt never is."""
    reason = f.reason or ""
    return (
        f.status == "failed"
        and not _is_halt(reason)
        and bool(_EXHAUSTED.search(reason))
        and all(c in RATE_LIMIT_CAUSES for c in f.retry_causes)
    )


def rate_limit_failure(f: StoreFetch) -> bool:
    """The store was not read because it kept answering 429 or 503 (retries ran out,
    or it asked us to wait longer than we wait). A challenge or block served with a
    429 is a block, and a run-wide halt is not the store's answer."""
    reason = f.reason or ""
    return (
        f.status == "failed"
        and not _is_halt(reason)
        and not reason.startswith("blocked")
        and bool(_RATE_LIMIT_REASON.search(reason))
    )


def _read(f: StoreFetch) -> bool:
    """Read completely: published, or held by a check (the store answered, D-062)."""
    return f.complete or f.status == "held"


def _clean(f: StoreFetch) -> bool:
    return _read(f) and not hit_rate_limit(f)


def update_pace(
    state: PaceState,
    fetches: Iterable[StoreFetch],
    run_at: datetime,
    base_delay: float = BASE_DELAY_S,
    *,
    run_wide_throttle: bool = False,
) -> list[str]:
    """Apply one run's outcome to the pace memory, in place. Returns the stores that
    start a rest with this run."""
    stamp = _iso(run_at)
    started_rest: list[str] = []
    for f in fetches:
        if f.status in ("resting", "quarantined"):
            continue  # not read: nothing new about it (D-056, D-073)
        if (f.reason or "").startswith(RUNNER_REFUSED):
            continue  # the runner was refused, not this store (R-01, D-064)
        entry = state.stores.get(f.store_id) or StorePace()
        if rate_limit_failure(f) and (run_wide_throttle or f.class_wide_429s):
            # The shared edge throttled the whole run, or several stores in a row for
            # this request class (INC-015): no evidence about this store.
            pass
        elif (f.reason or "").startswith(WITNESS_THROTTLED):
            pass  # its product pages were refused (INC-014, INC-015): no evidence either way
        elif rate_limit_failure(f):
            entry.rate_limited_runs += 1
            if entry.rate_limited_runs >= REST_AFTER:
                entry.resting_since = stamp
                entry.resting_until = _iso(run_at + timedelta(days=REST_DAYS))
                entry.rest_reason = None
                started_rest.append(f.store_id)
        elif _read(f):
            entry.rate_limited_runs = 0
            entry.resting_since = entry.resting_until = entry.rest_reason = None
        elif not _is_halt(f.reason or ""):
            # Read, but failed for another reason (block, network, mismatch): the
            # rate-limited runs are no longer in a row.
            entry.rate_limited_runs = 0
        if hit_rate_limit(f):
            used = max(base_delay, entry.delay_s or 0.0)
            entry.delay_s = min(MAX_DELAY_S, used * 2)
            entry.clean_runs = 0
            entry.last_rate_limited = stamp
        elif _clean(f) and entry.delay_s:
            entry.clean_runs += 1
            if entry.clean_runs >= CLEAN_RUNS_TO_DECAY:
                entry.delay_s, entry.clean_runs = None, 0
        # Anything else (not read, blocked, network error) says nothing about the pace.
        if entry.empty():
            state.stores.pop(f.store_id, None)
        else:
            state.stores[f.store_id] = entry
    return started_rest


def rest_group(state: PaceState, store_ids: Iterable[str], run_at: datetime) -> list[str]:
    """Rest a new-store group for ``REST_DAYS`` days from the next run (D-080), in
    place: its stores are not read, keep the prices this run published, and show as
    ``GROUP_REST``. A clean read after the rest ends it, as for any rest. Returns the
    stores rested, sorted."""
    stamp = _iso(run_at)
    until = _iso(run_at + timedelta(days=REST_DAYS))
    rested = sorted(set(store_ids))
    for sid in rested:
        entry = state.stores.get(sid) or StorePace()
        entry.resting_since, entry.resting_until, entry.rest_reason = stamp, until, GROUP_REST
        state.stores[sid] = entry
    return rested


def _iso(t: datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def load_pace(data: Path) -> PaceState:
    """The committed pace memory; empty when missing or unreadable (normal pace)."""
    path = data / STATE_FILE
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        stores = {
            str(sid): StorePace(**{k: v for k, v in e.items() if k in StorePace.__annotations__})
            for sid, e in (raw.get("stores") or {}).items()
        }
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        if path.exists():  # unreadable, not absent: say so (review R-17)
            print(
                f"warning: {path} unreadable ({type(exc).__name__}); normal pace for every store",
                file=sys.stderr,
            )
        return PaceState()
    return PaceState(stores)


def save_pace(data: Path, state: PaceState, run_at: datetime) -> Path:
    path = data / STATE_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "updated_at": _iso(run_at),
        "note": "Per-store pace memory (D-056), written by every run; do not edit by hand.",
        "stores": state.to_json(),
    }
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(path)
    return path
