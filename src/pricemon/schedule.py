"""The daily workflow's schedule, as data.

``CRONS`` must equal the ``schedule`` entries of .github/workflows/daily.yml
(tests/test_outputs.py checks this). Only the cron subset used there is
supported: fixed minute, hour lists, day-of-month ranges or lists, month lists.

``WATCHDOG_CRONS`` must equal the ``schedule`` entries of
.github/workflows/watchdog.yml. They are not run slots: the watchdog only checks
that the latest slot was run, and starts it if not (INC-007).

    python -m pricemon.schedule check --runs data/runs.jsonl \\
        --workflow .github/workflows/daily.yml

prints ``slot=``, ``covered=`` and ``run_id=`` lines for $GITHUB_OUTPUT.

    python -m pricemon.schedule gate --event schedule --cron "17 6 * * *" \\
        --runs data/runs.jsonl
    python -m pricemon.schedule gate --event workflow_dispatch \\
        --slot 2026-11-26T06:17Z --runs data/runs.jsonl

is the daily workflow's gate: it prints ``run=``, ``slot=``, ``wait_s=`` and
``reason=``. A dispatch that names its slot (the on-time external trigger, or the
watchdog) fills that slot exactly like the scheduled run would; GitHub's own
schedule event, which often arrives hours late, then finds the slot filled and
skips (INC-009). ``--slot auto`` (the on-time trigger, whose request body is fixed)
names the active slot within ``AUTO_WINDOW`` of now, or skips (D-030).

    python -m pricemon.schedule retry --runs data/runs.jsonl --due

decides the one same-day retry (D-087) for the latest slot: it prints ``slot=``,
``retry=``, ``reason=``, ``at=`` (``RETRY_AFTER`` after the slot's run ended) and
``wait_s=``; the retry workflow, started by the end of the daily run (D-102) and by
``RETRY_CRONS``, starts it when it is due. A slot run that ended
held, crashed or with under ``MIN_PUBLISHED`` stores published for a run-wide
transient cause (the runner, the time budget, edge throttling, the network) is run
once more; a cause of the stores' own, or a data check, is not. Never more than one retry a slot,
and never on another day. ``--lost`` is the end of a daily run: when the slot has no record, that
run died without one and the slot is run once more (D-104).
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

CRONS: tuple[str, ...] = ("17 6 * * *",)

# Black Friday 2026: from 26 Nov the workflow also ran at 00:17, 12:17 and 18:17 UTC
# (D-021, D-026). The owner lifted that on 27 Nov 2026 (D-031): one run a day again.
# The extra slots that were due before the lift stay in the slot accounting, so past
# "delivered" and "missed" counts do not change; no cron line names them any more, so
# they never fire again (build-progress item 17).
BFCM_2026_START = datetime(2026, 11, 26, tzinfo=UTC)
BFCM_2026_END = datetime(2026, 11, 27, 18, 30, tzinfo=UTC)
BFCM_2026_CRONS: tuple[str, ...] = ("17 0,12,18 26-30 11 *",)


def active_crons() -> tuple[str, ...]:
    """The cron slots that are meant to run from now on."""
    return CRONS


# Same-day guard (INC-007): 2.5 h after the 06:17 slot, and a second look at 16:47.
# Off the hour and the half hour, like every cron here.
WATCHDOG_CRONS: tuple[str, ...] = ("47 8 * * *", "47 16 * * *")

# The after-run check (D-090) starts when the daily run ends; these lines are for a day on
# which no daily run started. GitHub starts them hours late, so the first one, before the
# slot, usually arrives in the morning; the check says "not due" when it arrives too early.
AFTERRUN_CRONS: tuple[str, ...] = ("11 0 * * *", "53 7 * * *", "37 12 * * *")

# Honest accounting (INC-009): a slot is on time when a good run started within
# ON_TIME after it, late when the first good run started later the same UTC day
# (and before the next slot), missed when no run started in that window.
ON_TIME = timedelta(hours=2)
GOOD_STATUSES = frozenset({"ok", "partial"})

# A dispatch that names its slot may arrive this much before it (a caller clock
# skew); the gate then waits until the slot so the run starts at or after it.
EARLY = timedelta(minutes=10)
# The slot value of a dispatch that only proves the trigger works: never runs.
CHECK_SLOT = "check"
# The slot value of a scheduler that cannot put the time in its request body
# (the owner's own cron, D-030, D-035): the active slot within AUTO_WINDOW of now, before or after.
AUTO_SLOT = "auto"
AUTO_WINDOW = timedelta(minutes=10)

# A slot counts as run once a run record with one of these statuses started at or
# after it. "held" counts: the pipeline ran, and running it again sooner would
# accept the hold before the owner looked at it. "crashed" does not count.
COVERING_STATUSES = frozenset({"ok", "partial", "held"})


def _field(spec: str, lo: int, hi: int) -> set[int]:
    if spec == "*":
        return set(range(lo, hi + 1))
    out: set[int] = set()
    for part in spec.split(","):
        if "-" in part:
            a, b = part.split("-")
            out.update(range(int(a), int(b) + 1))
        else:
            out.add(int(part))
    return out


def slots(start: datetime, end: datetime, crons: tuple[str, ...] = CRONS) -> Iterator[datetime]:
    """Scheduled run times in ``[start, end)``, UTC, sorted, de-duplicated."""
    times: set[datetime] = set()
    for expr in crons:
        minute, hour, dom, month, dow = expr.split()
        if dow != "*":
            raise ValueError(f"day-of-week not supported: {expr}")
        minutes, hours = _field(minute, 0, 59), _field(hour, 0, 23)
        days, months = _field(dom, 1, 31), _field(month, 1, 12)
        day = start.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
        while day < end:
            if day.day in days and day.month in months:
                for h in hours:
                    for m in minutes:
                        t = day.replace(hour=h, minute=m)
                        if start <= t < end:
                            times.add(t)
            day += timedelta(days=1)
    yield from sorted(times)


def past_extra_slots(start: datetime, end: datetime) -> list[datetime]:
    """The Black Friday 2026 extra slots in ``[start, end)`` that were due (before the lift)."""
    lo, hi = max(start, BFCM_2026_START), min(end, BFCM_2026_END)
    return list(slots(lo, hi, BFCM_2026_CRONS)) if lo < hi else []


def due_slots(start: datetime, end: datetime, crons: tuple[str, ...]) -> list[datetime]:
    """Every slot that was or is due in ``[start, end)``: the crons plus past extra slots."""
    return sorted(set(slots(start, end, crons)) | set(past_extra_slots(start, end)))


def latest_slot(now: datetime, crons: tuple[str, ...] | None = None) -> datetime | None:
    """The most recent active slot at or before ``now`` (looking back two days)."""
    found = list(
        slots(now - timedelta(days=2), now + timedelta(seconds=1), crons or active_crons())
    )
    return found[-1] if found else None


def _parse(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(UTC)


def check_slot(
    runs: list[dict[str, object]], now: datetime, crons: tuple[str, ...] | None = None
) -> dict[str, str]:
    """Has the latest slot been run? A late scheduled run and the watchdog both ask."""
    slot = latest_slot(now, crons)
    # A retry covers its slot whatever its end (D-087): never more than one retry a day,
    # so the watchdog does not start another run after a retry that crashed.
    covering = [
        r
        for r in runs
        if slot is not None
        and (r.get("status") in COVERING_STATUSES or _is_retry(r))
        and _parse(str(r["started_at"])) >= slot
    ]
    return {
        "slot": slot.strftime("%Y-%m-%dT%H:%M:%SZ") if slot else "",
        "covered": "true" if covering or slot is None else "false",
        "run_id": str(covering[-1]["run_id"]) if covering else "",
    }


# A delivered slot is complete when one of its good runs published at least this share
# of the stores it covered (D-061, D-065); below it the slot was delivered only in part.
COMPLETE_SHARE = 0.90


def published_share(run: dict[str, object]) -> float | None:
    """The share of its stores a run published (a held run published none), D-061."""
    total = int(str(run.get("stores_total") or 0))
    if not total:
        return None
    if run.get("status") not in GOOD_STATUSES:
        return 0.0
    return int(str(run.get("stores_ok") or 0)) / total


@dataclass(frozen=True)
class SlotState:
    slot: datetime
    state: str  # on_time | late | held | missed | pending
    run_id: str = ""
    started_at: str = ""
    # The slot's first run, good or held (D-057: on time is about the schedule only).
    first_at: datetime | None = None
    # The highest share of stores published by a good run of the slot (D-065).
    share: float | None = None

    @property
    def complete(self) -> bool:
        """Delivered with at least COMPLETE_SHARE of the stores published (D-065); a run
        record without store counts (the earliest runs) counts as complete."""
        return self.state in ("on_time", "late") and (
            self.share is None or self.share >= COMPLETE_SHARE
        )


def slot_states(
    runs: list[dict[str, object]], now: datetime, crons: tuple[str, ...] | None = None
) -> list[SlotState]:
    """Every slot from the day of the first good run up to ``now``, judged from runs.

    A run belongs to the latest slot at or before its start (the slot the daily gate
    would let it fill). A slot's window ends at the next slot or at the end of its UTC
    day, whichever is first; an empty window is ``pending`` until it ends, then
    ``missed``. A slot whose only runs were held is ``held``.
    """
    crons = crons or active_crons()
    good = sorted(
        (_parse(str(r["started_at"])), str(r["run_id"]), str(r["started_at"]))
        for r in runs
        if r.get("status") in GOOD_STATUSES
    )
    shares = {str(r["run_id"]): published_share(r) for r in runs}
    held = sorted(
        (_parse(str(r["started_at"])), str(r["run_id"]), str(r["started_at"]))
        for r in runs
        if r.get("status") == "held"
    )
    if not good and not held:
        return []
    first = min(x[0] for x in good + held)
    day0 = first.replace(hour=0, minute=0, second=0, microsecond=0)
    times = due_slots(day0, now + timedelta(seconds=1), crons)
    later = due_slots(now + timedelta(seconds=1), now + timedelta(days=3), crons)
    out: list[SlotState] = []
    for i, slot in enumerate(times):
        nxt = times[i + 1] if i + 1 < len(times) else (later[0] if later else None)
        day_end = slot.replace(hour=0, minute=0, second=0) + timedelta(days=1)
        end = min(nxt, day_end) if nxt else day_end
        filled = [g for g in good if slot <= g[0] < end]
        held_here = [h for h in held if slot <= h[0] < end]
        first_at = min((x[0] for x in filled + held_here), default=None)
        if filled:
            t, run_id, started = filled[0]
            state = "on_time" if t - slot <= ON_TIME else "late"
            known = [x for x in (shares.get(g[1]) for g in filled) if x is not None]
            share = max(known) if known else None
            out.append(SlotState(slot, state, run_id, started, first_at, share))
            continue
        if held_here:
            out.append(SlotState(slot, "held", held_here[0][1], held_here[0][2], first_at))
        elif now < end:
            out.append(SlotState(slot, "pending"))
        else:
            out.append(SlotState(slot, "missed"))
    return out


def dispatch_slot(value: str) -> str:
    """The slot a dispatch named, as ``YYYY-MM-DDTHH:MM:SSZ``; "" for none, ``check`` or junk."""
    value = (value or "").strip()
    if not value or value in (CHECK_SLOT, AUTO_SLOT):
        return ""
    try:
        return _parse(value).replace(second=0, microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return ""


def trigger_since(runs: list[dict[str, object]]) -> datetime | None:
    """The first slot the on-time trigger dispatched (a run record with ``dispatch.by``
    "trigger"); None until it has started one. Watchdog dispatches do not count."""
    slots_seen = []
    for r in runs:
        d = r.get("dispatch")
        if isinstance(d, dict) and d.get("by") == "trigger" and d.get("slot"):
            slots_seen.append(_parse(str(d["slot"])))
    return min(slots_seen) if slots_seen else None


def _day(t: datetime) -> str:
    return f"{t.day} {t:%b %Y}"


def schedule_note(
    runs: list[dict[str, object]], states: list[SlotState], since: datetime | None
) -> str:
    """One plain sentence on the slots before the on-time trigger (INC-009).

    The lateness range is that of the scheduled (``schedule``) runs before ``since``,
    from the run log; the delivery part counts those slots' good runs.
    """
    before = [s for s in states if s.state != "pending" and (since is None or s.slot < since)]
    if not before:
        return ""
    trig = {str(r["run_id"]): r.get("trigger") for r in runs}
    hours = [
        (_parse(s.started_at) - s.slot).total_seconds() / 3600
        for s in before
        if s.run_id and s.started_at and trig.get(s.run_id) == "schedule"
    ]
    if hours:
        lo, hi = int(min(hours)), int(max(hours))
        span = f"{lo} h" if lo == hi else f"{lo}-{hi} h"
        late = f"GitHub started the scheduled run {span} late"
    else:
        late = "GitHub's scheduler often started runs late"
    delivered = sum(1 for s in before if s.state in ("on_time", "late"))
    if delivered == len(before):
        kept = "every day was still delivered"
    else:
        kept = f"{delivered} of {len(before)} due runs were still delivered"
    # Plain words for readers of the README, the dashboard and the feed: the incident's
    # number (INC-009) stays in the docs, not in client text (D-022, grade review G-36).
    if since is None:
        return f"So far {late}; {kept}."
    return f"Before {_day(since)}, {late}; {kept}."


def accounting(
    runs: list[dict[str, object]], now: datetime, crons: tuple[str, ...] | None = None
) -> dict[str, object]:
    """Slot counts for status.json, the badges and the dashboard.

    Every slot is kept (``slots``, ``on_time``, ``late``, ``held``, ``missed``), and
    ``delivered`` counts the slots that got a good run, late or not. The on-time count
    shown to readers starts at the first slot dispatched by the on-time trigger
    (``on_time_since``): ``since`` holds the counts from that slot on, and
    ``on_time_pct`` is computed only from those slots (None before). ``on_time``
    counts slots whose run started within the window, held runs included (schedule
    only); ``held`` still counts held slots, and they are not ``delivered``.
    """
    states = slot_states(runs, now, crons)
    since = trigger_since(runs)
    after = [s for s in states if since is not None and s.slot >= since and s.state != "pending"]

    def ran_on_time(s: SlotState) -> bool:
        # On time is about the schedule only (owner, 3 Dec 2026): the slot's first run,
        # good or held, started within the window. A held slot is still not
        # "delivered", and a later good run that repaired it does not make it late.
        if s.state == "on_time":
            return True
        return s.first_at is not None and s.first_at - s.slot <= ON_TIME

    since_on_time = sum(1 for s in after if ran_on_time(s))

    def of(kind: str) -> list[SlotState]:
        return [s for s in states if s.state == kind]

    def stamp(items: list[SlotState]) -> list[str]:
        return [s.slot.strftime("%Y-%m-%dT%H:%M:%SZ") for s in items[-10:]]

    judged = [s for s in states if s.state != "pending"]
    delivered = sum(1 for s in judged if s.state in ("on_time", "late"))
    complete = sum(1 for s in judged if s.complete)
    return {
        "on_time_window_h": int(ON_TIME.total_seconds() // 3600),
        "delivered": delivered,
        # Delivered slots whose run published at least 90 % of the stores, and those
        # delivered only in part (D-065). "delivered" stays for feed readers.
        "complete_share": COMPLETE_SHARE,
        "delivered_complete": complete,
        "partial": delivered - complete,
        "partial_slots": stamp(
            [s for s in judged if s.state in ("on_time", "late") and not s.complete]
        ),
        "on_time_since": since.strftime("%Y-%m-%dT%H:%M:%SZ") if since else None,
        "since": {
            "slots": len(after),
            "on_time": since_on_time,
            "late": sum(1 for s in after if s.state == "late"),
            "held": sum(1 for s in after if s.state == "held"),
            "missed": sum(1 for s in after if s.state == "missed"),
        },
        "on_time_pct": round(100 * since_on_time / len(after), 1) if after else None,
        "note": schedule_note(runs, states, since),
        "slots": len(judged),
        "on_time": sum(1 for s in states if ran_on_time(s)),
        "late": len(of("late")),
        "held": len(of("held")),
        "missed": len(of("missed")),
        "pending": len(of("pending")),
        "late_slots": stamp(of("late")),
        "missed_slots": stamp(of("missed")),
    }


def _is_slot(t: datetime, crons: tuple[str, ...]) -> bool:
    return t in set(slots(t, t + timedelta(minutes=1), crons))


def auto_slot(now: datetime, crons: tuple[str, ...] | None = None) -> datetime | None:
    """The active slot within ``AUTO_WINDOW`` of ``now`` (before or after), if any.

    Slots are hours apart, so there is at most one; the nearest wins regardless.
    """
    near = slots(
        (now - AUTO_WINDOW).replace(second=0, microsecond=0),
        now + AUTO_WINDOW + timedelta(seconds=1),
        crons or active_crons(),
    )
    found = [t for t in near if abs(t - now) <= AUTO_WINDOW]
    return min(found, key=lambda t: abs(t - now)) if found else None


def gate(
    event: str,
    runs: list[dict[str, object]],
    now: datetime,
    *,
    cron: str = "",
    slot: str = "",
    crons: tuple[str, ...] | None = None,
    by: str = "",
) -> dict[str, str]:
    """Should this trigger of the daily workflow run the pipeline?

    - A retry (``by=retry``, D-087) runs for its slot only while the slot still needs
      it (``retry_decision`` of the slot's latest run) and only once.

    - A manual run (``workflow_dispatch`` without a slot) always runs.
    - A dispatch naming a slot (the external on-time trigger, the watchdog) runs only
      for the current slot and only if no run has filled it yet; it may arrive up to
      ``EARLY`` before the slot and then waits for it. ``slot=check`` never runs: it
      proves that the trigger and its token work. ``slot=auto`` names the active slot
      within ``AUTO_WINDOW`` of now and then follows the same rule; with no such slot
      it skips.
    - A ``schedule`` event runs only if the latest slot is not filled yet (a late
      event of a cron that was removed, such as a Black Friday slot, finds the
      latest daily slot filled and skips).
    """
    crons = crons or active_crons()

    def out(run: bool, reason: str, at: str = "", wait: int = 0) -> dict[str, str]:
        return {
            "run": "true" if run else "false",
            "slot": at,
            "wait_s": str(wait),
            "reason": reason,
        }

    if event == "workflow_dispatch" and by == RETRY_BY:
        again = dispatch_slot(slot)
        if not again or latest_slot(now, crons) != _parse(again):
            return out(False, f"retry for {slot[:40] or 'no slot'}: not the current slot, skipped")
        # A run that died left no record of its slot (D-104): like any dispatch for a slot,
        # its second run is let in while no run has filled it.
        lost = again if check_slot(runs, now, crons)["covered"] == "false" else ""
        got = retry_decision(runs, again, now=now, lost=lost)
        if got["retry"] != "true":
            return out(False, f"retry: {got['reason']}: skipped", again)
        return out(True, f"retry of slot {again}: {got['reason']}", again)
    if event == "schedule":
        c = check_slot(runs, now, crons)
        if c["covered"] == "true":
            return out(
                False, f"slot {c['slot']} already filled by run {c['run_id']}: skipped", c["slot"]
            )
        return out(True, f"slot {c['slot']} not filled yet: runs", c["slot"])
    if event != "workflow_dispatch" or not slot.strip():
        return out(True, f"{event} without a slot: manual run, runs")
    slot = slot.strip()
    if slot == CHECK_SLOT:
        return out(False, "check dispatch: the trigger works, nothing to run")
    if slot == AUTO_SLOT:
        found = auto_slot(now, crons)
        if found is None:
            mins = int(AUTO_WINDOW.total_seconds() // 60)
            return out(
                False,
                f"auto: no active slot within {mins} minutes of {now:%Y-%m-%dT%H:%M:%SZ}: skipped",
            )
        got = gate(event, runs, now, slot=found.strftime("%Y-%m-%dT%H:%M:%SZ"), crons=crons)
        return {**got, "reason": f"auto: {got['reason']}"}
    try:
        want = _parse(slot).replace(second=0, microsecond=0)
    except ValueError:
        return out(False, f"slot '{slot[:40]}' is not an ISO time: skipped")
    at = want.strftime("%Y-%m-%dT%H:%M:%SZ")
    if not _is_slot(want, crons):
        return out(False, f"{at} is not an active daily slot: skipped", at)
    if now < want - EARLY:
        return out(False, f"{at} is more than {EARLY} away: skipped", at)
    wait = max(0, int((want - now).total_seconds()))
    effective = max(now, want)
    current = latest_slot(effective, crons)
    if current != want:
        cur = current.strftime("%Y-%m-%dT%H:%M:%SZ") if current else "none"
        return out(False, f"{at} is no longer the current slot ({cur}): skipped", at)
    c = check_slot(runs, effective, crons)
    if c["covered"] == "true":
        return out(False, f"slot {at} already filled by run {c['run_id']}: skipped", at)
    return out(True, f"dispatch for slot {at}: runs", at, wait)


# The one same-day retry (D-087). The daily list's floor (pricemon.lineup.MIN_LISTED):
# a slot run that published fewer stores for a run-wide transient cause runs once more,
# about RETRY_AFTER after it ended. Its pace and 429 handling are those of any run.
MIN_PUBLISHED = 150
RETRY_AFTER = timedelta(minutes=90)
RETRY_BY = "retry"
# The retry workflow's looks (.github/workflows/retry.yml; tested equal). Each look
# starts the retry when it is due by then (RETRY_EARLY ahead at most): about 90
# minutes after a run that ended between 06:50 and 08:00 UTC. Off the hour and the
# half hour, and away from the watchdog's 08:47.
RETRY_CRONS: tuple[str, ...] = ("23 8 * * *", "7 9 * * *", "13 10 * * *")
RETRY_EARLY = timedelta(minutes=25)
# GitHub starts those looks 6 to 11 hours late (21 to 30 Dec 2026), so on 31 Dec a run
# that had stopped after 15 stores stood on the pages all day. The end of the daily run
# itself starts the retry workflow now (D-102): it waits until the retry is due, in
# RETRY_WAITS jobs of at most RETRY_WAIT_STEP each, so no job breaks the 45-minute rule
# (D-020). The looks above stay as the second way. Two of them reach the 90 minutes, less
# RETRY_EARLY; the others are for a day on which one of them breaks, and for a run that the
# watchdog started, where the waiting begins with the run and not with its end (D-104).
RETRY_WAITS = 4
RETRY_WAIT_STEP = timedelta(minutes=43)
# Words of a store's "not updated" reason that name a run-wide transient cause: the
# shard's runner, the time budget, the shared edge, or the shard job itself.
TRANSIENT_REASONS = (
    "runner was refused",
    "run halted",
    "time budget",
    "its shard did not finish",
    "halted in an earlier shard",
)
# Network errors (timeouts, resets, DNS) count as run-wide when this many stores of one
# run met them: one store's network error is that store's.
NETWORK_WORDS = ("timeout", "timed out", "connection", "network", "name resolution", "dns")
NETWORK_RUN_MIN = 3


def slot_of(run: dict[str, Any]) -> str:
    """The slot a run filled: the slot its dispatch named, or for a scheduled run the
    latest slot at its start; "" for a manual run."""
    dispatch = run.get("dispatch")
    if isinstance(dispatch, dict) and dispatch.get("slot"):
        return str(dispatch["slot"])
    if run.get("trigger") == "schedule" and run.get("started_at"):
        latest = latest_slot(_parse(str(run["started_at"])))
        return latest.strftime("%Y-%m-%dT%H:%M:%SZ") if latest else ""
    return ""


def _is_retry(run: dict[str, Any]) -> bool:
    dispatch = run.get("dispatch")
    return isinstance(dispatch, dict) and dispatch.get("by") == RETRY_BY


def _published(run: dict[str, Any]) -> int:
    if run.get("status") not in GOOD_STATUSES:
        return 0
    if isinstance(run.get("published"), list):
        return len(run["published"])
    return int(run.get("stores_ok") or 0)


def transient_cause(run: dict[str, Any]) -> str:
    """The run-wide transient cause of a run's shortfall, in words; "" when its stores
    were not updated for reasons of their own (D-087)."""
    status = str(run.get("status") or "")
    if status == "held":
        keys = ((run.get("guard") or {}).get("faults")) or (run.get("guard") or {}).get("keys")
        if "currency:run" in (keys or []):
            return "held: non-USD pages on several stores, the runner's location"
        return ""
    not_updated = [s for s in run.get("stores_not_updated") or [] if isinstance(s, dict)]
    reasons = [str(s.get("reason") or "").lower() for s in not_updated]
    edge = run.get("edge") or {}
    runner = sum(1 for r in reasons if any(w in r for w in TRANSIENT_REASONS))
    if runner or edge.get("runner_refused") or edge.get("halted_reason"):
        why = str(edge.get("halted_reason") or "a shard did not read its stores")
        return f"{runner} stores not reached: {why}"
    network = sum(1 for r in reasons if any(w in r for w in NETWORK_WORDS))
    if network >= NETWORK_RUN_MIN:
        return f"{network} stores met network errors"
    return ""


def retry_decision(
    runs: list[dict[str, Any]],
    slot: str,
    run_at: str = "",
    now: datetime | None = None,
    due: bool = False,
    lost: str = "",
) -> dict[str, str]:
    """Whether the slot's run is run once more (D-087): ``retry``, ``reason`` and
    ``at`` (the time the retry is due). ``run_at`` names the run just ended; without
    it, the slot's latest run. Never for a manual run, never a second time a slot.
    With ``due``, only a retry due by ``now`` + ``RETRY_EARLY`` says true (a later
    look starts the others). A slot with no run recorded is not retried: the watchdog
    starts a missed slot (INC-007); but when ``lost`` names the end of a daily run, that
    run died without a record, like a crash (D-104).

    A run by hand after the slot's run counts too (D-104): one that published enough makes
    the second run needless, any other moves it to ``RETRY_AFTER`` after its own end. And
    a second run is due on the slot's own UTC day or not at all."""

    def out(retry: bool, reason: str, at: datetime | None = None) -> dict[str, str]:
        return {
            "retry": "true" if retry else "false",
            "reason": reason,
            "at": at.strftime("%Y-%m-%dT%H:%M:%SZ") if at else "",
        }

    slot = dispatch_slot(slot)
    if not slot:
        return out(False, "not a slot run: no retry")
    mine = [r for r in runs if slot_of(r) == slot]
    if any(_is_retry(r) for r in mine):
        return out(False, f"slot {slot} was retried already: one retry a day")
    now = now or datetime.now(UTC).replace(microsecond=0)
    if run_at:
        run = next((r for r in mine if str(r.get("started_at")) == run_at), None)
    else:
        run = mine[-1] if mine else None
    start = _parse(slot)
    lost_at = _parse(lost) if lost else None
    if run is None and (lost_at is None or lost_at < start):
        return out(False, f"no run recorded for slot {slot}: the watchdog starts a missed slot")
    today = [r for r in runs if r.get("started_at") and _parse(str(r["started_at"])) >= start]
    ends = [
        _parse(str(r.get("finished_at") or r["started_at"]))
        for r in [*today, *([run] if run else [])]
    ]
    ended = max([*ends, *([lost_at] if run is None and lost_at else [])])

    def later(reason: str) -> dict[str, str]:
        at = ended + RETRY_AFTER
        if at.date() != start.date() or now.date() != start.date():
            return out(False, f"{reason}; due {_day(at)}: the next daily run comes instead")
        if due and at > now + RETRY_EARLY:
            return out(False, f"{reason}; due at {at:%H:%M} UTC: a later look starts it", at)
        return out(True, reason, at)

    for r in today:
        total = int(r.get("stores_total") or 0)
        floor = min(MIN_PUBLISHED, total) if total else MIN_PUBLISHED
        if r.get("status") in GOOD_STATUSES and _published(r) >= floor:
            return out(False, f"{_published(r)} of {total} stores published: no retry")
    if run is None:
        return later(f"slot {slot} has no record: its run died, or is still going")
    if run.get("status") not in COVERING_STATUSES:
        return later(f"the run ended {run.get('status')}: the runner or the code")
    total, published = int(run.get("stores_total") or 0), _published(run)
    cause = transient_cause(run)
    if not cause:
        return out(
            False,
            f"{published} of {total} stores published, for reasons of the stores' own or a "
            "data check: a retry would read the same",
        )
    return later(f"{published} of {total} stores published; {cause}")


def retry_wait_s(at: str, now: datetime) -> int:
    """Seconds one waiting job sleeps towards the time a retry is due (D-102): never
    more than ``RETRY_WAIT_STEP``, 0 when it is due already or no time is given."""
    if not at:
        return 0
    left = int((_parse(at) - now).total_seconds())
    return max(0, min(left, int(RETRY_WAIT_STEP.total_seconds())))


def next_run(runs: list[dict[str, Any]], run: dict[str, Any], now: datetime) -> dict[str, str]:
    """When the next run is due after ``run`` (D-087): its retry, or the next slot."""
    slot = slot_of(run)
    if slot and not _is_retry(run):
        got = retry_decision([*runs, run], slot, str(run.get("started_at") or ""), now)
        if got["retry"] == "true" and got["at"]:
            return {"at": got["at"], "why": "retry"}
    # The next daily slot after the run started (a run ends long before the next slot).
    start = _parse(str(run["started_at"])) if run.get("started_at") else now
    later = due_slots(start + timedelta(seconds=1), start + timedelta(days=2), active_crons())
    return {"at": later[0].strftime("%Y-%m-%dT%H:%M:%SZ"), "why": "daily"} if later else {}


def run_place(run: dict[str, Any], runs: list[dict[str, Any]], now: datetime) -> str:
    """A run's place in its day, for the runs table (D-104): "on time" or "late" for the
    slot's first run whatever its end (D-057: on time is about the schedule only), "second
    run" for the same-day retry, else "extra run"."""
    if _is_retry(run):
        return "second run"
    start = _parse(str(run["started_at"]))
    day = start.replace(hour=0, minute=0, second=0, microsecond=0)
    before = [s for s in due_slots(day, now + timedelta(seconds=1), active_crons()) if s <= start]
    if not before:
        return "extra run"
    first = min(t for t in (_parse(str(r["started_at"])) for r in runs) if t >= before[-1])
    if start != first:
        return "extra run"
    return "on time" if start - before[-1] <= ON_TIME else "late"


def _read_runs(path: str) -> list[dict[str, object]]:
    try:
        text = Path(path).read_text(encoding="utf-8")
    except FileNotFoundError:
        return []
    return [json.loads(line) for line in text.splitlines() if line.strip()]


# Sequential shards of the daily run (D-033): one shard per this many stores, so the
# shard count follows the store list as it grows (D-036). 40 since 26 Dec 2026 (D-093):
# on a day when many stores answer 429, the waits they ask for take most of the time, and
# 53 stores used 37.5 of a shard's 38 minutes. The pace is the same at any count.
STORES_PER_SHARD = 40
MAX_SHARDS = 8


def monitored_count(stores_yml: str) -> int:
    """Stores listed under ``stores:`` in config/stores.yml (standard library only)."""
    n, inside = 0, False
    for line in stores_yml.splitlines():
        if line and not line.startswith((" ", "#")):
            inside = line.rstrip() == "stores:"
        elif inside and line.startswith("  - id:"):
            n += 1
    return n


def listed_count(stores_yml: str, lineup: dict[str, Any] | None) -> int:
    """Stores listed today: ``config/stores.yml`` less the benched, plus the joined
    (``data/lineup.json``, D-084, D-086); the lineup job's own count when it ran today."""
    lineup = lineup or {}
    n = monitored_count(stores_yml)
    today = lineup.get("today") or {}
    if today.get("listed"):
        return int(today["listed"])
    return n - len(lineup.get("benched") or []) + len(lineup.get("joined") or [])


def shard_plan(n_stores: int) -> list[int]:
    """The shard numbers for ``n_stores`` stores: 1..k, k = ceil(n / STORES_PER_SHARD)."""
    k = max(1, -(-n_stores // STORES_PER_SHARD))
    return list(range(1, min(k, MAX_SHARDS) + 1))


def main(argv: list[str] | None = None) -> int:
    # Standard library only, so the workflows run it with the runner's python3
    # without installing the project.
    p = argparse.ArgumentParser(description="Was the latest scheduled slot run?")
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("--runs", default="data/runs.jsonl")
    c.add_argument("--now", help="ISO time, default now (UTC)")
    g = sub.add_parser("gate")
    g.add_argument("--event", required=True)
    g.add_argument("--cron", default="")
    g.add_argument("--slot", default="")
    g.add_argument("--runs", default="data/runs.jsonl")
    g.add_argument("--now", help="ISO time, default now (UTC)")
    g.add_argument("--by", default="", help="who dispatched: retry = the same-day retry")
    r = sub.add_parser("retry", help="the one same-day retry of a slot run (D-087)")
    r.add_argument("--runs", default="data/runs.jsonl")
    r.add_argument("--slot", default="", help="default: the latest slot")
    r.add_argument("--due", action="store_true", help="true only when due by now")
    r.add_argument("--run-at", default="")
    r.add_argument("--lost", default="", help="end of a daily run, for a slot without a record")
    r.add_argument("--now", help="ISO time, default now (UTC)")
    s = sub.add_parser("shards", help="the shard list for the daily workflow's matrix")
    s.add_argument("--stores", default="config/stores.yml")
    s.add_argument("--lineup", default="", help="data/lineup.json: today's benched and joined")
    a = p.parse_args(argv)
    if a.cmd == "shards":
        # The slot job passes no lineup: then the committed data/lineup.json beside the
        # store list counts its benched and joined stores (D-086).
        lineup_file = (
            Path(a.lineup) if a.lineup else Path(a.stores).parent.parent / "data/lineup.json"
        )
        lineup = (
            json.loads(lineup_file.read_text(encoding="utf-8")) if lineup_file.exists() else None
        )
        n = listed_count(Path(a.stores).read_text(encoding="utf-8"), lineup)
        print(f"stores={n}")
        print(f"shards={json.dumps(shard_plan(n), separators=(',', ':'))}")
        return 0
    now = _parse(a.now) if a.now else datetime.now(UTC).replace(microsecond=0)
    if a.cmd == "gate":
        result = gate(
            a.event,
            _read_runs(a.runs),
            now,
            cron=a.cron,
            slot=a.slot,
            crons=active_crons(),
            by=a.by,
        )
    elif a.cmd == "retry":
        latest = latest_slot(now, active_crons())
        slot = a.slot or (latest.strftime("%Y-%m-%dT%H:%M:%SZ") if latest else "")
        got = retry_decision(_read_runs(a.runs), slot, a.run_at, now, a.due, a.lost)
        wait = retry_wait_s(got["at"], now) if got["retry"] == "true" else 0
        result = {"slot": slot, **got, "wait_s": str(wait)}
    else:
        result = check_slot(_read_runs(a.runs), now, active_crons())
    for key, value in result.items():
        print(f"{key}={value}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
