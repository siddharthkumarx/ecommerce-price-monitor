"""The ``.js`` match memory (D-074, INC-017): the fallback after the retry runner.

Every store's daily sample product is re-read as ``/products/<handle>.js`` and compared
with ``/products.json`` (the second source, D-010). On 5 and 6 Dec 2026 one runner per
run was refused that request for most of its stores (INC-017), so their prices were not
published although their catalog had been read.

The memory stands in for today's ``.js`` check of a store only when all of these hold:

* the store's catalog was read today, screened and served from its configured host,
  and only its second-source check was refused with 429 (``catalog_kept``);
* that check was tried once more on the retry runner and refused again (D-073), so
  the memory is never the first answer to a refusal;
* the store's ``.js`` matched ``/products.json`` in a published run of the last
  ``MEMORY_DAYS`` days (by date, as the US-dollar proof, D-060);
* its US-dollar proof is valid and no change signal stands against it (D-060);
* the batch guard and the store checks pass on today's catalog (``run.process`` puts
  the store through them like any other).

Nothing is stored apart: the matches come from the committed per-store run reports
(``data/runs/YYYY/<run_id>.json``, D-066), whose ``witnesses`` stay 60 days. A store
published on the memory has no ``.js`` match of its own that day, so the memory never
renews itself: after ``MEMORY_DAYS`` days without a real match it ends. Every surface
says which stores and rows used it, with the date of the match.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from pricemon.outputs import GOOD_STATUSES, parse_iso, read_runs, run_detail

MEMORY_DAYS = 7


@dataclass(frozen=True)
class JsMatch:
    """A store's latest ``.js`` match in a published run."""

    day: str  # YYYY-MM-DD (UTC) of the run that read it
    run_id: str
    handle: str | None = None


def js_matches(
    runs: Iterable[Mapping[str, Any]], run_at: datetime, days: int = MEMORY_DAYS
) -> dict[str, JsMatch]:
    """Each store's latest ``.js`` match from a published (ok or partial) run that
    started before ``run_at`` and at most ``days`` days before it, by date. Only a store
    the run published with its own match counts: a store published on the memory has
    none (no chaining)."""
    out: dict[str, JsMatch] = {}
    for r in runs:
        if r.get("status") not in GOOD_STATUSES or not r.get("started_at"):
            continue
        started = parse_iso(str(r["started_at"]))
        age = (run_at.date() - started.date()).days
        if started >= run_at or not 0 <= age <= days:
            continue
        for s in r.get("stores") or []:
            if s.get("status") != "ok" or s.get("js_memory"):
                continue
            w = next((w for w in s.get("witnesses") or [] if w.get("js") == "match"), None)
            if w is None:
                continue
            out[str(s["store_id"])] = JsMatch(
                day=started.date().isoformat(),
                run_id=str(r.get("run_id") or ""),
                handle=w.get("handle"),
            )
    return out


def recent_runs(data: Path, run_at: datetime, days: int = MEMORY_DAYS) -> list[dict[str, Any]]:
    """The run log's records of the last ``days`` days, with their per-store reports."""
    out = []
    for r in read_runs(data):
        started = r.get("started_at")
        if not started:
            continue
        age = (run_at.date() - parse_iso(str(started)).date()).days
        if 0 <= age <= days:
            out.append(run_detail(data, r))
    return out
