"""Per-store pace memory, committed in ``data/pace.json`` (D-056).

A store that answered "slow down" (HTTP 429, or 503) in a run starts the next run
at a slower pace for its host: twice its delay of that run, up to ``MAX_DELAY_S``,
with the retry backoff stretched by the same factor, and late in its shard. After
``CLEAN_RUNS_TO_DECAY`` clean runs in a row (read, no 429 or 503) it is back at the
normal pace. The run-wide pace (``EdgeGuard``) and robots.txt rules are unchanged:
this only ever makes a store slower.

The state is read by every shard (from the commit the run started on) and written
by the process step, which commits it with the rest of ``data/``.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from pricemon.fetch import StoreFetch

STATE_FILE = "pace.json"
# The daily per-store delay (RunConfig.polite, D-005).
BASE_DELAY_S = 4.0
MAX_DELAY_S = 32.0
CLEAN_RUNS_TO_DECAY = 3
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

    def empty(self) -> bool:
        return self.delay_s is None


@dataclass
class PaceState:
    stores: dict[str, StorePace] = field(default_factory=dict)

    def delay_for(self, store_id: str, base: float = BASE_DELAY_S) -> float:
        entry = self.stores.get(store_id)
        return entry.delay_s if entry and entry.delay_s else base

    def slowed_ids(self) -> set[str]:
        return {sid for sid, e in self.stores.items() if e.delay_s}

    def delays(self) -> dict[str, float]:
        return {sid: e.delay_s for sid, e in sorted(self.stores.items()) if e.delay_s}

    def to_json(self) -> dict[str, Any]:
        return {sid: asdict(e) for sid, e in sorted(self.stores.items())}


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


def _clean(f: StoreFetch) -> bool:
    return f.complete and not hit_rate_limit(f)


def update_pace(
    state: PaceState,
    fetches: Iterable[StoreFetch],
    run_at: datetime,
    base_delay: float = BASE_DELAY_S,
) -> None:
    """Apply one run's outcome to the pace memory, in place."""
    stamp = run_at.strftime("%Y-%m-%dT%H:%M:%SZ")
    for f in fetches:
        entry = state.stores.get(f.store_id) or StorePace()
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


def load_pace(data: Path) -> PaceState:
    """The committed pace memory; empty when missing or unreadable (normal pace)."""
    path = data / STATE_FILE
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        stores = {
            str(sid): StorePace(**{k: v for k, v in e.items() if k in StorePace.__annotations__})
            for sid, e in (raw.get("stores") or {}).items()
        }
    except (OSError, ValueError, TypeError, AttributeError):
        return PaceState()
    return PaceState(stores)


def save_pace(data: Path, state: PaceState, run_at: datetime) -> Path:
    path = data / STATE_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "updated_at": run_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "note": "Per-store pace memory (D-056), written by every run; do not edit by hand.",
        "stores": state.to_json(),
    }
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(path)
    return path
