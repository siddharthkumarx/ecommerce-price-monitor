"""Small committed outputs: change log, run log, status, badges, site summary."""

from __future__ import annotations

import csv
import json
import os
import tempfile
from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import duckdb

from pricemon.changes import EVENT_TYPES, ChangeEvent
from pricemon.schedule import COMPLETE_SHARE, accounting, active_crons, due_slots

TEAL = "0E8A7D"  # SteadyData good (D-029)
AMBER = "D98E14"  # SteadyData look here (D-029)
GOOD_STATUSES = ("ok", "partial")
FINISHED_STATUSES = (*GOOD_STATUSES, "held")
# The run log (D-066): data/runs.jsonl holds one slim line per run, every field the
# status, feed, badges, README, alert and the next run read; the per-store reports and
# reject examples of each run are in its detail file, data/runs/YYYY/<run_id>.json.
RUNS_DIR = "runs"
DETAIL_KEYS = ("stores", "reject_examples")
# Per-request detail (each store's request log and second-source results) stays in a
# detail file for this many days; then the file keeps the per-store states and totals.
REQUEST_DETAIL_DAYS = 60
REQUEST_DETAIL_KEYS = ("request_log", "witnesses")
# Detail files this many days past REQUEST_DETAIL_DAYS are looked at by each run (a
# run never reads every old file); a gap of more days leaves older files as they are.
PRUNE_WINDOW_DAYS = 14
# runs.jsonl at or over this size raises the alert (D-066); the run still commits.
RUN_LOG_ALERT_BYTES = 30 * 1024 * 1024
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
    path = change_log_path(data, run_at)
    path.parent.mkdir(parents=True, exist_ok=True)
    new_file = not path.exists()
    with path.open("a", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=CHANGE_COLUMNS, lineterminator="\n")
        if new_file:
            writer.writeheader()
        for e in events:
            writer.writerow(e.to_row())
    return path


def _dump(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def read_runs(data: Path, *, detail: bool = False) -> list[dict[str, Any]]:
    """The run log, one record per run (slim lines, D-066). With ``detail`` each record
    also carries its per-store reports and reject examples from its detail file."""
    path = data / "runs.jsonl"
    if not path.exists():
        return []
    runs = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
    return [run_detail(data, r) for r in runs] if detail else runs


def detail_path(data: Path, run: dict[str, Any]) -> Path:
    """Where the detail file of ``run`` is: data/runs/YYYY/<run_id>.json."""
    run_id = str(run["run_id"])
    year = str(run.get("started_at") or run_id)[:4]
    return data / RUNS_DIR / year / f"{run_id}.json"


def run_detail(data: Path, run: dict[str, Any]) -> dict[str, Any]:
    """``run`` with its per-store reports and reject examples (a record written before
    D-066 already holds them)."""
    if any(k in run for k in DETAIL_KEYS) or not run.get("detail"):
        return run
    path = data / str(run["detail"])
    if not path.exists():
        return run
    detail = json.loads(path.read_text(encoding="utf-8"))
    return {**run, **{k: detail[k] for k in DETAIL_KEYS if k in detail}}


def store_summary(run: dict[str, Any]) -> dict[str, int]:
    """Counts over a run's per-store reports that the feed, README and status show
    (second-source checks, US-dollar proofs, blocked stores, rows held back). Computed
    from the reports when the record holds them, else read from its slim line."""
    if "stores" not in run:
        return {**dict.fromkeys(SUMMARY_KEYS, 0), **(run.get("summary") or {})}
    stores = run.get("stores") or []
    witnesses = [w for s in stores for w in s.get("witnesses") or []]
    return {
        "js_checked": sum(1 for w in witnesses if w.get("js") in ("match", "mismatch")),
        "js_match": sum(1 for w in witnesses if w.get("js") == "match"),
        "jsonld_checked": sum(1 for w in witnesses if w.get("jsonld") in ("match", "mismatch")),
        "jsonld_match": sum(1 for w in witnesses if w.get("jsonld") == "match"),
        # "Was" prices that differed between the product .js and /products.json: a
        # mismatch of the store (grade review G-08; D-079, switched on with INC-035).
        "js_compare_at_diffs": sum(int(w.get("js_compare_at_diffs") or 0) for w in witnesses),
        "usd_stores": sum(1 for s in stores if s.get("currencies") == ["USD"]),
        # Stores published on a USD proof from an earlier run of the last 7 days (D-060).
        "usd_reused": sum(
            1
            for s in stores
            if s.get("status") == "ok" and str(s.get("currency_check") or "").startswith("proven 2")
        ),
        # Stores published on a .js match from an earlier run of the last 7 days,
        # because today's .js was refused (D-070).
        "js_reused": sum(1 for s in stores if s.get("status") == "ok" and s.get("js_memory")),
        "blocked": sum(1 for s in stores if str(s.get("reason") or "").startswith("blocked")),
        # Rows read but held back by a check: .js disagreed or a store check held them.
        "variants_held_back": sum(
            int(s.get("variants") or 0) for s in stores if s.get("status") in ("mismatch", "held")
        ),
        "variants_held": sum(
            int(s.get("variants") or 0) for s in stores if s.get("status") == "held"
        ),
    }


SUMMARY_KEYS = (
    "js_checked",
    "js_match",
    "jsonld_checked",
    "jsonld_match",
    "js_compare_at_diffs",
    "usd_stores",
    "usd_reused",
    "js_reused",
    "blocked",
    "variants_held_back",
    "variants_held",
)


def split_record(
    data: Path, record: dict[str, Any]
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """A run record as its slim line and its detail file content (None without per-store
    detail, as for a crashed run). The slim line carries what readers took from the
    per-store reports: the stores published, the read and carried rows, and the counts
    of ``store_summary``; so status, feed and badges are the same either way (D-066)."""
    line = {k: v for k, v in record.items() if k not in DETAIL_KEYS}
    if not any(k in record for k in DETAIL_KEYS):
        return line, None
    if "published" not in record:
        ids = published_ids(record)
        if ids is not None:
            line["published"] = sorted(ids)
    if "rows_published" not in record and record.get("rows_live") is not None:
        line.update(rows_split(record))
    line["summary"] = store_summary(record)
    line["detail"] = detail_path(data, record).relative_to(data).as_posix()
    detail = {
        "run_id": record["run_id"],
        "started_at": record.get("started_at"),
        **{k: record[k] for k in DETAIL_KEYS if k in record},
    }
    return line, detail


def change_log_path(data: Path, run_at: datetime) -> Path:
    """The change log of the UTC day of ``run_at``."""
    return data / "changes" / f"{run_at:%Y}" / f"{run_at:%Y-%m-%d}.csv"


def _write_atomic(path: Path, text: str) -> None:
    """Write ``text`` to a temporary file beside ``path`` and rename it: the file is
    the old one or the new one, never a part of either."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        Path(tmp).chmod(0o644)  # mkstemp makes it 0600; the file is public data
        Path(tmp).replace(path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def migrate_runs(data: Path) -> int:
    """Split every full run record of runs.jsonl (written before D-066) into its slim
    line and its detail file, at run time; the number of records split. Idempotent."""
    path = data / "runs.jsonl"
    if not path.exists():
        return 0
    lines = [x for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]
    out: list[str] = []
    split = 0
    for text in lines:
        record = json.loads(text)
        if not any(k in record for k in DETAIL_KEYS):
            out.append(text)
            continue
        line, detail = split_record(data, record)
        if detail is not None:
            _write_atomic(detail_path(data, record), _dump(detail) + "\n")
        out.append(_dump(line))
        split += 1
    if split:
        _write_atomic(path, "\n".join(out) + "\n")
    return split


def prune_details(data: Path, today: datetime) -> list[Path]:
    """Drop the per-request detail (REQUEST_DETAIL_KEYS of each store) from detail files
    older than REQUEST_DETAIL_DAYS, looking only at the PRUNE_WINDOW_DAYS before that
    cutoff; the files changed. Per-store states, counts and reasons stay."""
    cutoff = (today - timedelta(days=REQUEST_DETAIL_DAYS)).strftime("%Y%m%d")
    start = (today - timedelta(days=REQUEST_DETAIL_DAYS + PRUNE_WINDOW_DAYS)).strftime("%Y%m%d")
    changed: list[Path] = []
    root = data / RUNS_DIR
    if not root.exists():
        return changed
    for path in sorted(root.glob("*/*.json")):
        day = path.stem[:8]
        if not (start <= day < cutoff):
            continue
        detail = json.loads(path.read_text(encoding="utf-8"))
        hit = False
        for s in detail.get("stores") or []:
            for key in REQUEST_DETAIL_KEYS:
                if key in s:
                    del s[key]
                    hit = True
        if hit:
            detail["request_detail_dropped"] = True
            _write_atomic(path, _dump(detail) + "\n")
            changed.append(path)
    return changed


def append_run(data: Path, record: dict[str, Any]) -> dict[str, Any]:
    """Append ``record`` to the run log as a slim line, its per-store detail to its own
    file (D-066); first split any line written before D-066, and drop old per-request
    detail. Sets ``record["run_log"]``: the size of runs.jsonl with this line and of the
    detail file, so the daily run itself sees the log grow (alert at 30 MB). Returns the
    slim line."""
    data.mkdir(parents=True, exist_ok=True)
    migrate_runs(data)
    started = record.get("started_at")
    if started:
        prune_details(data, parse_iso(str(started)))
    line, detail = split_record(data, record)
    detail_bytes = 0
    if detail is not None:
        text = _dump(detail) + "\n"
        detail_bytes = len(text.encode("utf-8"))
        _write_atomic(detail_path(data, record), text)
    path = data / "runs.jsonl"
    before = path.stat().st_size if path.exists() else 0
    log = {"bytes": 0, "detail_bytes": detail_bytes, "alert_bytes": RUN_LOG_ALERT_BYTES}
    text = ""
    for _ in range(3):  # the size field counts itself: settle in a pass or two
        line["run_log"] = log
        text = _dump(line) + "\n"
        size = before + len(text.encode("utf-8"))
        if log["bytes"] == size:
            break
        log = {**log, "bytes": size}
    record["run_log"] = line["run_log"]
    # The whole log is written to a temporary file and renamed: an error in the middle
    # of the write can never leave a torn line for every later run to fail on.
    existing = path.read_text(encoding="utf-8") if path.exists() else ""
    if existing and not existing.endswith("\n"):
        existing += "\n"
    _write_atomic(path, existing + text)
    return line


def recorded_run(data: Path, run_id: str) -> dict[str, Any] | None:
    """The run log's record of ``run_id`` when that run finished (ok, partial or held);
    None when the log has no such record or only a crashed one. A run is processed
    once: a second pass over the same shard files (a job started again) would add a
    second record with no changes in it (grade review G-10)."""
    found: dict[str, Any] | None = None
    for record in read_runs(data):
        if record.get("run_id") == run_id and record.get("status") in FINISHED_STATUSES:
            found = record
    return found


def newer_run(data: Path, run_at: datetime) -> dict[str, Any] | None:
    """The latest finished run (ok, partial or held) that started after ``run_at``; None
    when there is none. A run that started before one already in the log is a run of the
    past: its job was started again a day later, say. Processing it would put the older
    catalog back over the newer one and publish the difference as changes (INC-029)."""
    found: dict[str, Any] | None = None
    latest = run_at
    for record in read_runs(data):
        started = record.get("started_at")
        if record.get("status") not in FINISHED_STATUSES or not started:
            continue
        at = parse_iso(str(started))
        if at > latest:
            found, latest = record, at
    return found


def drop_run_record(data: Path, run_id: str) -> bool:
    """Take the last line off the run log when it is the record of ``run_id``; True when
    it went. For a run that wrote its record and then could not write the status: with
    the record gone the run counts as crashed, its files go back and the day is run again
    (INC-030). The file is cut in place, which needs no free space."""
    path = data / "runs.jsonl"
    try:
        body = path.read_bytes().rstrip(b"\n")
        start = body.rfind(b"\n") + 1
        if json.loads(body[start:]).get("run_id") != run_id:
            return False
        os.truncate(path, start)
    except (OSError, ValueError, AttributeError):
        return False
    return True


def rewrite_run_log(
    data: Path, edit: Callable[[dict[str, Any], dict[str, Any] | None], None]
) -> list[Path]:
    """Apply ``edit(line, detail)`` to every run: its runs.jsonl line and the content of
    its detail file (None when it has none); write back only what changed, and return
    those paths, runs.jsonl first. How the retire tool rewrites the run log (D-066)."""
    path = data / "runs.jsonl"
    if not path.exists():
        return []
    out: list[str] = []
    details: list[Path] = []
    dirty = False
    for text in path.read_text(encoding="utf-8").splitlines():
        if not text.strip():
            continue
        record = json.loads(text)
        dpath = data / str(record["detail"]) if record.get("detail") else None
        detail = json.loads(dpath.read_text(encoding="utf-8")) if dpath and dpath.exists() else None
        detail_before = _dump(detail) if detail is not None else ""
        before = _dump(record)
        edit(record, detail)
        if dpath is not None and detail is not None and _dump(detail) != detail_before:
            _write_atomic(dpath, _dump(detail) + "\n")
            details.append(dpath)
        if _dump(record) != before:
            text = _dump(record)
            dirty = True
        out.append(text)
    if dirty:
        _write_atomic(path, "\n".join(out) + "\n")
    return ([path] if dirty else []) + details


def amend_last_run(data: Path, fields: dict[str, Any]) -> None:
    """Set ``fields`` on the last run record (a step after the record was written, such
    as the public feed, failed: D-065)."""
    path = data / "runs.jsonl"
    lines = path.read_text(encoding="utf-8").splitlines()
    while lines and not lines[-1].strip():
        lines.pop()
    record = {**json.loads(lines[-1]), **fields}
    lines[-1] = json.dumps(record, sort_keys=True, separators=(",", ":"))
    _write_atomic(path, "\n".join(lines) + "\n")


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


def covered_ids(run: dict[str, Any]) -> set[str] | None:
    """The stores a good run covered: published, not updated or resting. None when the
    record does not name the stores it published."""
    ids = published_ids(run)
    if ids is None:
        return None
    out = set(ids)
    for key in ("stores_not_updated", "stores_resting"):
        out |= {str(s["store_id"]) for s in run.get(key) or [] if s.get("store_id")}
    return out


def published_since_listed(runs: list[dict[str, Any]], store_id: str) -> bool:
    """Whether a good run has published the store since it last joined the list. Walking
    back from the newest good run: a run that published it says yes; a run that did not
    cover it at all is from before it was listed (or listed again after being retired),
    so no. A store that was only ever not updated or resting has not been published."""
    for run in reversed(runs):
        if run.get("status") not in GOOD_STATUSES:
            continue
        ids, covered = published_ids(run), covered_ids(run)
        if ids is None or covered is None:
            return True  # an old record without store ids: not counted as new
        if store_id in ids:
            return True
        if store_id not in covered:
            return False
    return False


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
        held = store_summary(run)["variants_held"]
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


HELD_LABEL = "Held for a check"


def held_next_run(run: dict[str, Any]) -> str:
    """When the run after a held run was due: its record's ``next_run`` (D-087), else
    the next daily slot after it started (records before D-087)."""
    at = str((run.get("next_run") or {}).get("at") or "")
    if at:
        return at
    start = parse_iso(str(run["started_at"]))
    later = due_slots(start + timedelta(seconds=1), start + timedelta(days=2), active_crons())
    return iso(later[0]) if later else ""


def held_label(run: dict[str, Any], last_good: dict[str, Any] | None) -> str:
    """ "Held for a check · last good data 12 Dec 2026 · next run 14 Dec 2026, 06:17
    UTC": what the dashboard and the feed say for a held run (D-087), from its record
    and the last good run's."""
    parts = [HELD_LABEL]
    if last_good:
        parts.append(f"last good data {parse_iso(last_good['started_at']):%-d %b %Y}")
    nxt = held_next_run(run)
    if nxt:
        parts.append(f"next run {parse_iso(nxt):%-d %b %Y, %H:%M UTC}")
    return " · ".join(parts)


def held_days(runs: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """The UTC dates whose runs were all held (D-087), each with the held run, its label
    and the last good run before it: such a day shows the last good data, labelled."""
    out: dict[str, dict[str, Any]] = {}
    good_dates = {str(r["started_at"])[:10] for r in runs if r.get("status") in GOOD_STATUSES}
    last_good: dict[str, Any] | None = None
    for r in runs:
        if r.get("status") in GOOD_STATUSES:
            last_good = r
            continue
        date = str(r.get("started_at") or "")[:10]
        if r.get("status") != "held" or not date or date in good_dates:
            continue
        out[date] = {
            "run": r,
            "last_good": last_good,
            "label": held_label(r, last_good),
        }
    return out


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
                # A held run (D-087): the label the dashboard and the feed show, with the
                # last good data's date and the next run; and when the next run is due.
                "held_label": (
                    held_label(last, good[-1] if good else None)
                    if last["status"] == "held"
                    else None
                ),
                "next_run_at": str((last.get("next_run") or {}).get("at") or "") or None,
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
    _write_atomic(data / "status.json", json.dumps(status, indent=2) + "\n")
    badges = data / "badges"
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
        _write_atomic(badges / name, json.dumps(body) + "\n")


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
