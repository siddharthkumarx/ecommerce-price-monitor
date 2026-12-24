"""Store health states and quarantine (D-073, review R-06 and S-5, D-053).

One state per listed store, computed from the run log after each run, never stored
by hand:

* ``healthy``: published by the run, or not published in fewer than ``STALE_RUNS``
  good runs in a row.
* ``slow``: like healthy, read at a remembered slower pace (D-056) or with a minimum
  gap (D-071).
* ``stale``: not published in the last ``STALE_RUNS`` good runs (ok or partial; a
  held run is nobody's fault and does not count).
* ``resting``: rests after repeated rate limits (D-056).
* ``quarantined``: not published for ``QUARANTINE_DAYS`` days (or, never published,
  listed that long). It wins over resting. Only days on the list count: a store that was
  off it (benched, moved, retired) and is back starts again, like a store listed for the
  first time (INC-027).

A quarantined store is read once a week, on its own weekday (the same stable day as
its currency re-proof), not daily; its last good prices stay and every surface says
so. It never makes a run partial. When a weekly read publishes it, it is healthy again
with no owner step. Entering quarantine proposes retirement and a replacement to the
owner in an issue, once (D-053): nothing is retired or replaced automatically.
Entering stale raises one alert line.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

from pricemon.currency import slot_weekday
from pricemon.outputs import GOOD_STATUSES, parse_iso, published_ids

STATES = ("healthy", "slow", "stale", "resting", "quarantined")
STALE_RUNS = 3
QUARANTINE_DAYS = 14
QUARANTINED = "quarantined"


@dataclass(frozen=True)
class StoreHealth:
    store_id: str
    state: str
    # Good runs in a row, newest first, that did not publish the store.
    missed_runs: int
    # When the store was last published (UTC ISO), None if never.
    last_ok_at: str | None
    # Days from the last publish (or from the first run that listed it) to the run.
    days_unpublished: int


def _seen_ids(run: Mapping[str, Any]) -> set[str]:
    ids = set(published_ids(dict(run)) or ())
    for key in ("stores_not_updated", "stores_resting"):
        ids |= {str(s["store_id"]) for s in run.get(key) or [] if s.get("store_id")}
    ids |= {str(s["store_id"]) for s in run.get("stores") or [] if s.get("store_id")}
    return ids


def _resting_ids(run: Mapping[str, Any]) -> set[str]:
    return {str(s["store_id"]) for s in run.get("stores_resting") or [] if s.get("store_id")}


def store_health(
    runs: Sequence[Mapping[str, Any]],
    listed: Iterable[str],
    slow: set[str] | None = None,
) -> dict[str, StoreHealth]:
    """The state of each listed store after the last run of ``runs`` (oldest first)."""
    slow = slow or set()
    good = [r for r in runs if r.get("status") in GOOD_STATUSES]
    last = runs[-1] if runs else None
    now = parse_iso(str(last["started_at"])).date() if last else None
    out: dict[str, StoreHealth] = {}
    published_by = [published_ids(dict(r)) or set() for r in good]
    wanted = set(listed)
    # One pass each: the first run of a store's present time on the list, its last
    # publish, and the good runs in a row, newest first, that did not publish it.
    # A good run that names every store it covered and does not name this one is a run
    # the store was off the list for (benched, moved, retired): its time on the list
    # starts again with the next run that covers it (INC-027).
    first: dict[str, str] = {}
    for r in runs:
        seen = _seen_ids(r)
        for sid in seen & wanted:
            first.setdefault(sid, str(r["started_at"]))
        if r.get("status") in GOOD_STATUSES and isinstance(r.get("published"), list):
            for sid in [s for s in first if s not in seen]:
                del first[sid]
    last_ok: dict[str, str] = {}
    for r, ids in zip(good, published_by, strict=True):
        for sid in ids:
            last_ok[sid] = str(r["started_at"])
    last_index: dict[str, int] = {}
    for i, ids in enumerate(published_by):
        for sid in ids:
            last_index[sid] = i
    resting_now = _resting_ids(last) if last else set()
    current_good = bool(good) and last is good[-1]
    for sid in sorted(wanted):
        back = sid in last_ok and (sid not in first or first[sid] > last_ok[sid])
        if sid in last_index and not back:
            missed = len(good) - 1 - last_index[sid]
        elif sid in first:
            # Never published, or not since it is back on the list: only the good runs
            # since the log listed it count. A store added today has missed one run at
            # most, not the whole history (grade review G-13).
            missed = sum(1 for r in good if str(r["started_at"]) >= first[sid])
        else:
            missed = 0  # listed now, in no run yet
        since = first.get(sid) if back else last_ok.get(sid) or first.get(sid)
        days = (now - parse_iso(since).date()).days if now and since else 0
        published_now = current_good and missed == 0
        if not published_now and since and days >= QUARANTINE_DAYS:
            state = QUARANTINED
        elif sid in resting_now:
            state = "resting"
        elif missed >= STALE_RUNS:
            state = "stale"
        else:
            state = "slow" if sid in slow else "healthy"
        out[sid] = StoreHealth(sid, state, missed, last_ok.get(sid), days)
    return out


def quarantined_ids(runs: Sequence[Mapping[str, Any]], listed: Iterable[str]) -> set[str]:
    """Stores quarantined after the last run (read once a week by the next runs)."""
    return {s for s, h in store_health(runs, listed).items() if h.state == QUARANTINED}


def weekly_read_due(store_id: str, day: date) -> bool:
    """A quarantined store is read on its own weekday only."""
    return day.weekday() == slot_weekday(store_id)


def entered(
    before: Mapping[str, StoreHealth], after: Mapping[str, StoreHealth], state: str
) -> list[str]:
    """Stores in ``state`` after the run that were not in it before."""
    return sorted(
        sid
        for sid, h in after.items()
        if h.state == state and (sid not in before or before[sid].state != state)
    )


def health_json(
    before: Mapping[str, StoreHealth], after: Mapping[str, StoreHealth]
) -> dict[str, Any]:
    """The run record's ``health``: counts per state, the stale and quarantined stores,
    and the stores that entered stale or quarantine with this run."""
    counts = dict.fromkeys(STATES, 0)
    for h in after.values():
        counts[h.state] += 1
    return {
        "counts": counts,
        "stale": [_entry(h) for h in after.values() if h.state == "stale"],
        QUARANTINED: [_entry(h) for h in after.values() if h.state == QUARANTINED],
        "entered_stale": entered(before, after, "stale"),
        "entered_quarantine": entered(before, after, QUARANTINED),
    }


def _entry(h: StoreHealth) -> dict[str, Any]:
    return {
        "store_id": h.store_id,
        "missed_runs": h.missed_runs,
        "days_unpublished": h.days_unpublished,
        "last_ok_at": h.last_ok_at,
    }


_DAYS = ("Mondays", "Tuesdays", "Wednesdays", "Thursdays", "Fridays", "Saturdays", "Sundays")


def quarantine_reason(store_id: str) -> str:
    """Why a quarantined store was not read in this run."""
    day = _DAYS[slot_weekday(store_id)]
    return f"{QUARANTINED}: not published for {QUARANTINE_DAYS} days, read on {day} only"
