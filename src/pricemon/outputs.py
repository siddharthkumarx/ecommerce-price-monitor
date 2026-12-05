"""Small committed outputs: change log, run log, status, badges, site summary."""

from __future__ import annotations

import csv
import json
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import duckdb

from pricemon.changes import EVENT_TYPES, ChangeEvent
from pricemon.schedule import COMPLETE_SHARE, accounting

TEAL = "0E8A7D"  # SteadyData good (D-029)
AMBER = "D98E14"  # SteadyData look here (D-029)
GOOD_STATUSES = ("ok", "partial")
CHANGE_COLUMNS = [
    "observed_at",
    "store_id",
    "product_id",
    "variant_id",
    "handle",
    "product_title",
    "variant_title",
    "event",
    "old_price_cents",
    "new_price_cents",
    "old_compare_at_cents",
    "new_compare_at_cents",
    "price_change_pct",
]


def iso(ts: datetime) -> str:
    return ts.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(UTC)


def append_changes(data: Path, events: list[ChangeEvent], run_at: datetime) -> Path | None:
    """Append the run's events to ``data/changes/YYYY/YYYY-MM-DD.csv``."""
    if not events:
        return None
    path = data / "changes" / f"{run_at:%Y}" / f"{run_at:%Y-%m-%d}.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    new_file = not path.exists()
    with path.open("a", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=CHANGE_COLUMNS, lineterminator="\n")
        if new_file:
            writer.writeheader()
        for e in events:
            writer.writerow(e.to_row())
    return path


def read_runs(data: Path) -> list[dict[str, Any]]:
    path = data / "runs.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def append_run(data: Path, record: dict[str, Any]) -> None:
    data.mkdir(parents=True, exist_ok=True)
    with (data / "runs.jsonl").open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n")


def amend_last_run(data: Path, fields: dict[str, Any]) -> None:
    """Set ``fields`` on the last run record (a step after the record was written, such
    as the public feed, failed: D-065)."""
    path = data / "runs.jsonl"
    lines = path.read_text(encoding="utf-8").splitlines()
    while lines and not lines[-1].strip():
        lines.pop()
    record = {**json.loads(lines[-1]), **fields}
    lines[-1] = json.dumps(record, sort_keys=True, separators=(",", ":"))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def published_ids(run: dict[str, Any]) -> set[str] | None:
    """The stores whose rows ``run`` published (read completely and not held); none for
    a held or crashed run. From the record's ``published`` list (D-065), else from its
    per-store reports; None when the record has neither."""
    if run.get("status") not in GOOD_STATUSES:
        return set()
    if isinstance(run.get("published"), list):
        return {str(x) for x in run["published"]}
    if "stores" not in run:
        return None
    return {
        str(s["store_id"])
        for s in run.get("stores") or []
        if s.get("status") == "ok" and s.get("store_id")
    }


def last_ok_times(runs: list[dict[str, Any]]) -> dict[str, str]:
    """When each store's data was last published (D-061): the start (UTC ISO) of the
    latest ok or partial run in which it was read completely and not held."""
    out: dict[str, str] = {}
    for r in runs:
        for sid in published_ids(r) or ():
            out[sid] = str(r["started_at"])
    return out


# The share of stores a run must publish for the stores badge to be teal, for no
# alert to be raised (D-061) and for its slot to count as complete (D-065).
STORES_OK_SHARE = COMPLETE_SHARE


def rows_split(run: dict[str, Any]) -> dict[str, int]:
    """The live rows that ``run`` read itself, and those kept from earlier runs for the
    stores it did not update (D-065). A held run read none into the live data. Records
    from before D-065 have no ``rows_published``: the rows observed less those of the
    stores a check held."""
    live = int(run.get("rows_live") or 0)
    if run.get("status") not in GOOD_STATUSES:
        return {"rows_published": 0, "rows_carried": live}
    if run.get("rows_published") is not None:
        read = int(run["rows_published"])
    else:
        held = sum(
            int(s.get("variants") or 0)
            for s in run.get("stores") or []
            if s.get("status") == "held"
        )
        read = max(0, int(run.get("rows_observed") or 0) - held)
    if run.get("rows_live") is None:  # a record without the live count: nothing to split
        return {"rows_published": read, "rows_carried": 0}
    read = min(read, live)
    return {"rows_published": read, "rows_carried": max(0, live - read)}


def published_counts(run: dict[str, Any]) -> dict[str, Any]:
    """Stores whose data this run published, and stores whose live data is older
    (not updated, held by a check or resting; every store of a held run), D-061."""
    total = int(run.get("stores_total") or 0)
    published = int(run.get("stores_ok") or 0) if run.get("status") in GOOD_STATUSES else 0
    return {
        "stores_published": published,
        "stores_stale": max(0, total - published),
        "stores_ok_share": round(published / total, 3) if total else None,
    }


def _badge(label: str, message: str, color: str) -> dict[str, Any]:
    return {"schemaVersion": 1, "label": label, "message": message, "color": color}


def build_status(
    runs: list[dict[str, Any]], now: datetime, crons: tuple[str, ...] | None = None
) -> dict[str, Any]:
    """status.json content, computed only from runs.jsonl."""
    good = [r for r in runs if r["status"] in GOOD_STATUSES]
    last = runs[-1] if runs else None
    first_good = parse_iso(good[0]["started_at"]) if good else None
    days_running = max(0, (now.date() - first_good.date()).days + 1) if first_good else 0
    # Every daily slot since the first run: on time (a good run started within 2 h),
    # late (later that day), held or missed (INC-009).
    schedule = accounting(runs, now, crons)
    today = now.date().isoformat()
    todays = [r for r in good if r["started_at"].startswith(today)]
    last_ok = last_ok_times(runs)
    return {
        "generated_at": iso(now),
        "first_run": iso(first_good) if first_good else None,
        "days_running": days_running,
        "runs_total": len(runs),
        "runs_good": len(good),
        "runs_held": sum(1 for r in runs if r["status"] == "held"),
        "missed_runs": schedule["missed"],
        "missed_slots": schedule["missed_slots"],
        "schedule": schedule,
        "last_run": (
            {
                "run_id": last["run_id"],
                "started_at": last["started_at"],
                "status": last["status"],
                "duration_s": last.get("duration_s"),
                "stores_ok": last.get("stores_ok"),
                "stores_total": last.get("stores_total"),
                # Stores whose prices this run published, and stores whose live prices
                # are older, each with when it was last published (D-061).
                **published_counts(last),
                "rows_live": last.get("rows_live"),
                # Rows read by this run, and live rows kept from earlier runs (D-065).
                "rows_observed": last.get("rows_observed"),
                **rows_split(last),
                "hold_reasons": [h["message"] for h in last.get("guard", {}).get("holds", [])],
                "stores_not_updated": last.get("stores_not_updated") or [],
                # Resting stores (D-056): not read, counted apart from the stores updated.
                "stores_resting": len(last.get("stores_resting") or []),
                "resting": [
                    {
                        "store_id": r["store_id"],
                        "until": r.get("until"),
                        "last_ok_at": r.get("last_ok_at") or last_ok.get(r["store_id"]),
                    }
                    for r in last.get("stores_resting") or []
                ],
            }
            if last
            else None
        ),
        # Live rows read by today's last good run itself (D-065): rows of stores a
        # check held, and rows kept from earlier runs, are not "today's".
        "rows_today": rows_split(todays[-1])["rows_published"] if todays else 0,
        # Stores published by today's last good run (0 before it, D-061).
        "stores_read_today": int(todays[-1].get("stores_ok") or 0) if todays else 0,
        "stores_listed": next(
            (int(r["stores_total"]) for r in reversed(runs) if r.get("stores_total")), 0
        ),
    }


ACCENT = "0B7468"


def on_time_text(schedule: dict[str, Any]) -> tuple[str, str]:
    """(label, value) of the on-time count shown to readers (INC-009).

    It starts at the first slot dispatched by the on-time trigger: before that,
    ("on time", "from next run"); after, ("on time since 22 Nov", "3 of 3").
    """
    since = schedule.get("on_time_since")
    counts = schedule.get("since") or {}
    if not since or not counts.get("slots"):
        return "on time", "from next run"
    day = parse_iso(str(since))
    return f"on time since {day.day} {day:%b}", f"{counts['on_time']} of {counts['slots']}"


def _on_time_badge(schedule: dict[str, Any]) -> dict[str, Any]:
    label, value = on_time_text(schedule)
    counts = schedule.get("since") or {}
    if value == "from next run":
        return _badge(label, value, ACCENT)
    return _badge(label, value, TEAL if counts["on_time"] == counts["slots"] else AMBER)


def _stores_badge(status: dict[str, Any]) -> dict[str, Any]:
    """Stores the last run published, of the stores it covered (D-061): amber under
    90 %, and for a held run (it published none)."""
    last = status.get("last_run") or {}
    total = int(last.get("stores_total") or 0)
    if not total:
        return _badge("stores updated", "none yet", AMBER)
    published = int(last.get("stores_published") or 0)
    good = published >= STORES_OK_SHARE * total
    return _badge("stores updated", f"{published} of {total}", TEAL if good else AMBER)


def write_status(data: Path, status: dict[str, Any]) -> None:
    """status.json plus one shields.io endpoint file per badge."""
    (data / "status.json").write_text(json.dumps(status, indent=2) + "\n", encoding="utf-8")
    badges = data / "badges"
    badges.mkdir(parents=True, exist_ok=True)
    last = status["last_run"]
    if last:
        when = parse_iso(last["started_at"]).strftime("%Y-%m-%d %H:%M UTC")
        # A resting store is said, never hidden; it does not make an ok run amber (D-056).
        resting = int(last.get("stores_resting") or 0)
        extra = f" · {resting} resting" if resting else ""
        last_badge = _badge(
            "last run",
            f"{when} {last['status']}{extra}",
            TEAL if last["status"] == "ok" else AMBER,
        )
    else:
        last_badge = _badge("last run", "none yet", AMBER)
    files = {
        "days-running.json": _badge("days running", str(status["days_running"]), TEAL),
        "last-run.json": last_badge,
        "missed-runs.json": _badge(
            "missed runs", str(status["missed_runs"]), TEAL if status["missed_runs"] == 0 else AMBER
        ),
        "on-time-runs.json": _on_time_badge(status.get("schedule") or {}),
        "rows-today.json": _badge(
            "rows today", f"{status['rows_today']:,}", TEAL if status["rows_today"] else AMBER
        ),
        "stores-updated.json": _stores_badge(status),
    }
    for name, body in files.items():
        (badges / name).write_text(json.dumps(body) + "\n", encoding="utf-8")


_SUMMARY_SQL = """
SELECT s.store_id,
       count(*) AS variants,
       count(DISTINCT s.product_id) AS products,
       count(*) FILTER (WHERE s.available) AS in_stock,
       count(*) FILTER (WHERE s.compare_at_cents > s.price_cents) AS discounted,
       median(s.price_cents)::BIGINT AS median_price_cents,
       round(avg(CASE WHEN s.compare_at_cents > s.price_cents
                      THEN 100.0 * (s.compare_at_cents - s.price_cents)
                           / s.compare_at_cents END), 1) AS avg_discount_pct
FROM read_csv(?, header = true, columns = {
    'store_id': 'VARCHAR', 'product_id': 'BIGINT', 'variant_id': 'BIGINT',
    'handle': 'VARCHAR', 'product_title': 'VARCHAR', 'variant_title': 'VARCHAR',
    'price_cents': 'BIGINT', 'compare_at_cents': 'BIGINT', 'available': 'BOOLEAN',
    'valid_from': 'VARCHAR'
}) AS s
GROUP BY s.store_id
ORDER BY s.store_id
"""


def snapshot_summary(snapshot: Path) -> list[dict[str, Any]]:
    """Per-store aggregates of the live snapshot (DuckDB over the CSV)."""
    if not snapshot.exists():
        return []
    con = duckdb.connect()
    cur = con.execute(_SUMMARY_SQL, [str(snapshot)])
    names = [d[0] for d in cur.description]
    return [dict(zip(names, row, strict=True)) for row in cur.fetchall()]


def recent_events(data: Path, limit_days: int = 14) -> list[dict[str, str]]:
    files = sorted((data / "changes").glob("*/*.csv"))[-limit_days:]
    rows: list[dict[str, str]] = []
    for path in files:
        with path.open(encoding="utf-8") as fh:
            rows.extend(csv.DictReader(fh))
    return rows


def event_counts(events: list[ChangeEvent]) -> dict[str, int]:
    counts = Counter(e.event for e in events)
    return {k: counts.get(k, 0) for k in EVENT_TYPES}
