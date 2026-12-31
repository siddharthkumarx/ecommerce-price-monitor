"""The public feed, ``data/public/feed.json`` (schema ``steadydata.feed/v1``).

    python -m pricemon.feed [--data data] [--stores config/stores.yml]

A small, stable summary of the monitor for other sites to read: what is
monitored, the latest good run, what its checks did, totals, and up to 60 days of
change counts. It is built only from committed run outputs (``data/runs.jsonl``,
``data/status.json``) and ``config/stores.yml``, and it never contains product
names or prices.

The daily pipeline rewrites it atomically at the end of every finished run. A held
run keeps the last good run's data in it and says so in ``held_run`` (labelled "Held
for a check · last good data <date> · next run <time>"), and its day stays in
``daily`` with ``held: true`` (D-087): the feed never has an empty day. A crashed run
never writes it, so its ``generated_at`` age shows how stale the published data is.
Field definitions: the dataset card, ``data/README.md``.

Contract: fields may be added, never removed or renamed.
"""

from __future__ import annotations

import argparse
import json
import os
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from pricemon import HOME, NAME
from pricemon.display import load_display
from pricemon.outputs import (
    build_status,
    held_days,
    held_label,
    held_next_run,
    iso,
    parse_iso,
    published_counts,
    published_ids,
    read_runs,
    rows_split,
    store_summary,
)
from pricemon.pace import NEW_GROUP
from pricemon.retire import HIDDEN
from pricemon.stores import category_title, load_stores

SCHEMA = "steadydata.feed/v1"
MONITOR_ID = "ecommerce-price-monitor"
DAILY_DAYS = 60
# The feed's one size limit, in the code and in the budget (owner, 9 Dec 2026, D-079;
# was 30,000 with a 25,000 budget): above it the oldest daily rows leave, and the run
# raises the alert.
MAX_BYTES = 25_000
# The resting stores listed in ``last_run.resting``: the 20 that have rested longest;
# ``last_run.stores_resting`` counts them all (owner, 9 Dec 2026, D-079).
RESTING_SHOWN = 20
# The newest retired stores named in the feed; the rest are counted (D-065).
RETIRED_SHOWN = 20
# Daily rows kept when the feed must shrink to fit MAX_BYTES (D-065).
DAILY_MIN = 7
GOOD = ("ok", "partial")
# The order of the contract's daily rows.
DAILY_EVENTS = (
    "price_down",
    "price_up",
    "discount_start",
    "discount_end",
    "out_of_stock",
    "back_in_stock",
    "new",
    "removed",
)
ROOT = Path(__file__).resolve().parents[2]


def checks(run: dict[str, Any]) -> dict[str, Any]:
    """What validation, the batch guard and the second-source re-reads did in ``run``.

    - ``rows_validated``: catalog rows checked by row validation (accepted + rejected).
    - ``rows_rejected``: rows that broke a validation rule and were set aside.
    - ``held_back``: rows read but not published because a check stopped them: the
      rows of stores whose ``.js`` re-read disagreed with ``/products.json`` or that a
      store check held (D-062), plus every row of a run the batch guard held.
    - ``second_source_checks``: re-reads of the daily sample product that were
      compared with ``/products.json`` (one ``.js`` re-read and one product-page
      JSON-LD re-read per store; a page without offers is not a comparison).
    - ``second_source_matches``: those comparisons that agreed exactly.
    """
    # From the per-store reports, or from the slim run log line (D-066): the same counts.
    summary = store_summary(run)
    js_checked, js_matches = summary["js_checked"], summary["js_match"]
    ld_checked, ld_matches = summary["jsonld_checked"], summary["jsonld_match"]
    if run.get("status") == "held":
        held_back = int(run.get("rows_observed") or 0)
    else:
        held_back = summary["variants_held_back"]
    guard = run.get("guard") or {}
    rows_observed = int(run.get("rows_observed") or 0)
    rows_rejected = int(run.get("rows_rejected") or 0)
    return {
        "rows_validated": rows_observed + rows_rejected,
        "rows_rejected": rows_rejected,
        "held_back": held_back,
        "second_source_checks": js_checked + ld_checked,
        "second_source_matches": js_matches + ld_matches,
        "second_source": {
            "js_checked": js_checked,
            "js_matches": js_matches,
            # Stores whose .js was refused that run, published on a .js match of the
            # last 7 days (D-070); added, never in the counts above.
            "js_reused": summary["js_reused"],
            "jsonld_checked": ld_checked,
            "jsonld_matches": ld_matches,
        },
        "rows_compared_with_last_run": int(guard.get("matched") or 0),
        "suspicious_price_moves": int(guard.get("suspicious") or 0),
        "guard_holds": len(guard.get("holds") or []),
    }


def daily(runs: list[dict[str, Any]], days: int = DAILY_DAYS) -> list[dict[str, Any]]:
    """Change counts per UTC date of good runs, oldest first, the baseline run excluded.

    The baseline is the first good run: it records every row as ``new``, which is a
    starting point, not a change. Several good runs on one date are summed;
    ``rows_live`` is that of the date's last good run. ``baseline_rows`` (added with
    F1-EXPAND) counts the ``new`` rows of stores that joined the data that day: a
    starting point for those stores, included in ``new``.
    """
    good = [r for r in runs if r.get("status") in GOOD]
    by_date: dict[str, dict[str, Any]] = {}
    published: dict[str, set[str]] = {}
    covered: dict[str, set[str]] = {}
    for r in good[1:]:
        date = str(r["started_at"])[:10]
        row = by_date.setdefault(
            date,
            {
                "date": date,
                "runs": 0,
                "rows_live": 0,
                **dict.fromkeys(DAILY_EVENTS, 0),
                "baseline_rows": 0,
                "stores_published": 0,
                "stores_total": 0,
            },
        )
        row["runs"] += 1
        row["rows_live"] = int(r.get("rows_live") or 0)
        events = r.get("events") or {}
        for key in DAILY_EVENTS:
            row[key] += int(events.get(key) or 0)
        row["baseline_rows"] += int(r.get("baseline_rows") or 0)
        # Added with D-065: the stores whose changes the day's counts hold (every good
        # run of the day together), of the stores the day's runs covered.
        ids = published_ids(r)
        row["stores_total"] = max(row["stores_total"], int(r.get("stores_total") or 0))
        if ids is None:  # an old record without per-store states: its own count
            row["stores_published"] = max(
                row["stores_published"], published_counts(r)["stores_published"]
            )
        else:
            published.setdefault(date, set()).update(ids)
            row["stores_published"] = max(row["stores_published"], len(published[date]))
            # The different stores the day's runs covered: on a day whose runs read
            # two store lists, the largest single run is fewer than the stores published
            # together (27 Nov 2026 said 72 of 71; grade review G-05).
            seen = covered.setdefault(date, set())
            seen.update(ids)
            for key in ("stores_not_updated", "stores_resting"):
                seen.update(str(s["store_id"]) for s in r.get(key) or [] if s.get("store_id"))
            row["stores_total"] = max(row["stores_total"], len(seen))
    # A day whose runs were all held (D-087) stays in the feed: the last good run's data
    # is still live, so the day shows its live rows, no change, and says it was held.
    first = str(good[0]["started_at"])[:10] if good else ""
    for date, held in held_days(runs).items():
        if date in by_date or not first or date <= first:
            continue
        last_good = held["last_good"] or {}
        by_date[date] = {
            "date": date,
            "runs": 0,
            "rows_live": int(last_good.get("rows_live") or 0),
            **dict.fromkeys(DAILY_EVENTS, 0),
            "baseline_rows": 0,
            "stores_published": 0,
            "stores_total": int(held["run"].get("stores_total") or 0),
            # Added with D-087.
            "held": True,
            "last_good_data": str(last_good.get("started_at") or "")[:10],
            "label": held["label"],
        }
    return [by_date[d] for d in sorted(by_date)][-days:]


def held_run(runs: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The newest run when it was held (D-087): the feed's other fields are the last good
    run's, and this says so; None when the newest run published."""
    if not runs or runs[-1].get("status") != "held":
        return None
    run = runs[-1]
    good = [r for r in runs if r.get("status") in GOOD]
    last_good = good[-1] if good else None
    return {
        "run_id": run["run_id"],
        "started_at": run["started_at"],
        "label": held_label(run, last_good),
        "last_good_run_id": last_good["run_id"] if last_good else None,
        "last_good_data": str(last_good["started_at"])[:10] if last_good else None,
        "next_run_at": held_next_run(run) or None,
        "checks": sorted(((run.get("guard") or {}).get("faults")) or []),
    }


def _schedule(sched: dict[str, Any]) -> dict[str, Any]:
    """Delivery for every slot; the on-time count only from the on-time trigger's first slot.

    All-time on-time counts stay in status.json: before the trigger, GitHub's late
    scheduler decided them (INC-009), so they are not a percentage to show.
    """
    since = sched.get("since") or {}
    return {
        "slots": int(sched.get("slots") or 0),
        "delivered": int(sched.get("delivered") or 0),
        # Added with D-065: delivered slots whose run published at least 90 % of the
        # stores, and those delivered only in part.
        "delivered_complete": int(sched.get("delivered_complete") or 0),
        "partial": int(sched.get("partial") or 0),
        "complete_share": sched.get("complete_share"),
        "missed": int(sched.get("missed") or 0),
        # Added with the grade review of 9 Dec 2026 (G-31): slots whose only runs were
        # held, so delivered + held + missed = slots inside the feed.
        "held": int(sched.get("held") or 0),
        "on_time_window_h": int(sched.get("on_time_window_h") or 2),
        "on_time_since": sched.get("on_time_since"),
        "on_time_slots": int(since.get("slots") or 0),
        "on_time": int(since.get("on_time") or 0),
        "on_time_pct": sched.get("on_time_pct"),
        "note": sched.get("note") or "",
    }


def _resting(run: dict[str, Any], categories: dict[str, str]) -> list[dict[str, Any]]:
    """The ``RESTING_SHOWN`` stores of ``run`` that have rested longest (earliest
    ``since`` first), never named; the count of all of them is ``stores_resting``."""
    longest = sorted(
        run.get("stores_resting") or [],
        key=lambda r: (r.get("since") is None, str(r.get("since") or ""), str(r["store_id"])),
    )
    out = []
    for r in longest[:RESTING_SHOWN]:
        cat = categories.get(r["store_id"], "")
        out.append(
            {
                "status": "resting",
                "reason": _rest_word(r),
                "category": category_title(cat) if cat else "",
                "category_id": cat,
                "since": r.get("since"),
                "until": r.get("until"),
            }
        )
    return out


def _rest_word(entry: dict[str, Any]) -> str:
    """Why a store rests: rate limits (D-056), or its new store group's weak first day
    (D-080)."""
    return NEW_GROUP if NEW_GROUP in str(entry.get("reason") or "") else "rate-limited"


# Why a store's live prices are older than the run, in plain words (no store names).
_STALE_REASONS: tuple[tuple[str, str], ...] = (
    # The shard's runner was refused for the catalog: no store's fault (D-064).
    ("the runner was refused", "runner refused"),
    # Served from a host outside the config: perhaps another shop (D-067).
    ("host outside config", "host changed"),
    ("currency not proven", "currency not proven"),
    ("no currency proof", "currency not proven"),
    ("held by a check", "held by a check"),
    ("no second-source check", "second source not checked"),
    ("time budget", "not reached in the time budget"),
    # Before the 429: a block page can come with that code, and one store has one reason
    # (31 Dec 2026: the README counted four stores as both, D-105).
    ("blocked", "blocked"),
    ("http 429", "rate-limited"),
    ("http 503", "rate-limited"),
    # The catalog answer said of itself it was a day old (INC-028).
    ("its catalog answer is", "catalog answer a day old"),
    ("not read", "not read"),
    ("run halted", "not read"),
)


def stale_reason(entry: dict[str, Any]) -> str:
    if entry.get("status") == "resting":
        return f"resting ({_rest_word(entry)})"
    if entry.get("status") == "quarantined" or entry.get("health") == "quarantined":
        return "quarantined"  # D-073
    if entry.get("status") == "mismatch":
        return "second source disagreed"
    reason = str(entry.get("reason") or "")
    return next((label for marker, label in _STALE_REASONS if marker in reason), "other")


def stale(run: dict[str, Any]) -> dict[str, Any]:
    """Stores whose live prices come from an earlier run than ``run`` (D-061), counted
    by why and by when they were last published; never named."""
    entries = [
        *(run.get("stores_not_updated") or []),
        *({**r, "status": "resting"} for r in run.get("stores_resting") or []),
    ]
    started = parse_iso(str(run["started_at"]))
    ages = {"1 day": 0, "2 to 7 days": 0, "over 7 days": 0, "never": 0}
    oldest: str | None = None
    reasons: dict[str, int] = {}
    for e in entries:
        label = stale_reason(e)
        reasons[label] = reasons.get(label, 0) + 1
        when = e.get("last_ok_at")
        if not when:
            ages["never"] += 1
            continue
        oldest = min(oldest, str(when)) if oldest else str(when)
        days = (started.date() - parse_iso(str(when)).date()).days
        ages["1 day" if days <= 1 else "2 to 7 days" if days <= 7 else "over 7 days"] += 1
    return {
        "stores": len(entries),
        "by_reason": dict(sorted(reasons.items())),
        "last_published": ages,
        "oldest_last_ok_at": oldest,
    }


def oldest_live_price_days(run: dict[str, Any]) -> int:
    """Days between ``run`` and the oldest read among the prices it left live (D-065):
    0 when it updated every store that has prices."""
    oldest = stale(run)["oldest_last_ok_at"]
    if not oldest:
        return 0
    started = parse_iso(str(run["started_at"])).date()
    return max(0, (started - parse_iso(str(oldest)).date()).days)


def _public(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    loaded = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return dict(loaded)


def build_feed(
    runs: list[dict[str, Any]],
    status: dict[str, Any],
    now: datetime,
    stores_path: Path | None = None,
    public_path: Path | None = None,
) -> dict[str, Any] | None:
    """The feed, or None when there is no good run yet."""
    good = [r for r in runs if r.get("status") in GOOD]
    if not good:
        return None
    last = good[-1]
    stores_path = stores_path or ROOT / "config" / "stores.yml"
    stores = load_stores(stores_path, skip_moved=True) if stores_path.exists() else []
    public_path = public_path or ROOT / "config" / "public.yml"
    pub = _public(public_path)
    display = load_display(stores_path)
    repo = pub.get("repo", f"siddharthkumarx/{MONITOR_ID}")
    stores_total = len(stores) or int(last.get("stores_total") or 0)
    category_ids = sorted({s.category for s in stores})
    return {
        "schema": SCHEMA,
        "generated_at": iso(now),
        "monitor": {
            "id": MONITOR_ID,
            # The monitor's one name (D-079; was "Daily price monitor, N US online
            # stores") and its home, added with D-079.
            "title": NAME,
            "home": HOME,
            "repo": f"https://github.com/{repo}",
            "dashboard": pub.get("dashboard", ""),
            "first_run": status.get("first_run") or good[0]["started_at"],
            "stores_total": stores_total,
            "categories": [category_title(c) for c in category_ids],
            "category_ids": category_ids,
            "cadence": "daily at 06:17 UTC",
            # Added with F1-EXPAND (27 Nov 2026); the feed never names a monitored store.
            "stores_by_category": {
                c: sum(1 for s in stores if s.category == c) for c in category_ids
            },
            # Every listed store is shown by name (D-046); kept at 0 for feed readers.
            "stores_shown_without_name": 0,
            # The newest RETIRED_SHOWN retired stores, newest first (capped with
            # D-065 so the feed cannot outgrow its limit), and how many there are.
            "stores_retired": [
                {
                    # A store retired under a number is not named, not even by its number:
                    # no public text says "Store #n" (D-084; its id stays in the data).
                    "name": HIDDEN if r.name.startswith("Store #") else r.name,
                    "category": category_title(r.category),
                    "category_id": r.category,
                    "retired_on": r.retired_on.isoformat(),
                    "label": r.label,
                }
                for r in sorted(
                    display.retired, key=lambda r: (r.retired_on, r.name), reverse=True
                )[:RETIRED_SHOWN]
            ],
            "stores_retired_total": len(display.retired),
        },
        "last_run": {
            "run_id": last["run_id"],
            "started_at": last["started_at"],
            "finished_at": last.get("finished_at") or last["started_at"],
            "status": last["status"],
            "stores_ok": int(last.get("stores_ok") or 0),
            "stores_total": int(last.get("stores_total") or 0),
            "rows_live": int(last.get("rows_live") or 0),
            "run_url": last.get("run_url") or "",
            "requests": int(last.get("requests") or 0),
            "duration_s": float(last.get("duration_s") or 0),
            "stores_added": len(last.get("stores_added") or []),
            "baseline_rows": int(last.get("baseline_rows") or 0),
            # Added with D-056: stores resting after rate limits in 3 runs in a row, not
            # read until "until"; counted apart from stores_ok, never named here.
            # "resting" lists the 20 that have rested longest (D-079); the count is all.
            "stores_resting": len(last.get("stores_resting") or []),
            "resting": _resting(last, {s.id: s.category for s in stores}),
            # Added with F1-RELIABILITY (D-061): stores whose prices this run published,
            # and stores whose live prices are older (not updated, held by a check,
            # resting), by why and by when they were last published; never named.
            **published_counts(last),
            "stale": stale(last),
            # Added with D-065: rows this run read, the live rows it read itself and
            # those kept from earlier runs, and the age of the oldest live price.
            "rows_observed": int(last.get("rows_observed") or 0),
            **rows_split(last),
            "oldest_live_price_days": oldest_live_price_days(last),
            # Added with D-073: listed stores per health state (healthy, slow, stale,
            # resting, quarantined) after this run; never named. Empty before D-073.
            "health": dict((last.get("health") or {}).get("counts") or {}),
        },
        "checks": checks(last),
        "totals": {
            "days_running": int(status.get("days_running") or 0),
            "runs_total": int(status.get("runs_total") or len(runs)),
            "runs_good": int(status.get("runs_good") or len(good)),
            "runs_held": int(status.get("runs_held") or 0),
        },
        "schedule": _schedule(status.get("schedule") or {}),
        "daily": daily(runs),
        # Added with D-087: set when the newest run was held; the rest of the feed is then
        # the last good run's data, labelled with its date and the next run.
        "held_run": held_run(runs),
        # Added with D-065: the oldest daily rows left out to keep the feed within its
        # size limit (0 unless the feed had to shrink).
        "daily_rows_dropped": 0,
    }


def dumps(feed: dict[str, Any]) -> str:
    """Readable JSON with one line per daily row (keeps 60 days under 25,000 bytes)."""
    rows = feed.get("daily") or []
    head = json.dumps({**feed, "daily": []}, indent=2, ensure_ascii=False)
    if not rows:
        return head + "\n"
    body = ",\n".join("    " + json.dumps(r, separators=(",", ":")) for r in rows)
    return head.replace('"daily": []', '"daily": [\n' + body + "\n  ]") + "\n"


class FeedTooLarge(ValueError):
    """The feed does not fit MAX_BYTES even with only DAILY_MIN daily rows."""


def fit(feed: dict[str, Any]) -> tuple[str, int]:
    """The feed's text within MAX_BYTES, and how many of the oldest daily rows were left
    out to fit (D-065; normally 0). Raises FeedTooLarge when it cannot fit."""
    rows = list(feed.get("daily") or [])
    dropped = 0
    while True:
        text = dumps({**feed, "daily": rows, "daily_rows_dropped": dropped})
        size = len(text.encode("utf-8"))
        if size <= MAX_BYTES:
            return text, dropped
        if len(rows) <= DAILY_MIN:
            raise FeedTooLarge(f"feed is {size} bytes, over {MAX_BYTES}")
        rows = rows[1:]
        dropped += 1


def write_feed(data: Path, feed: dict[str, Any]) -> Path:
    """Fit the feed to its size budget and write it (``write_text``)."""
    text, _ = fit(feed)
    return write_text(data, text)


def write_text(data: Path, text: str) -> Path:
    """Write ``data/public/feed.json`` atomically (temp file in the same folder, rename)."""
    if len(text.encode("utf-8")) > MAX_BYTES:
        raise FeedTooLarge(f"feed is {len(text.encode())} bytes, over {MAX_BYTES}")
    out = data / "public" / "feed.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".feed-", suffix=".json", dir=out.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        Path(tmp).chmod(0o644)
        Path(tmp).replace(out)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return out


def publish(
    data: Path,
    now: datetime,
    stores_path: Path | None = None,
    public_path: Path | None = None,
) -> Path | None:
    """Build the feed from ``data/`` and write it; None when there is nothing to publish."""
    runs = read_runs(data)
    status_file = data / "status.json"
    status = (
        json.loads(status_file.read_text(encoding="utf-8"))
        if status_file.exists()
        else build_status(runs, now)
    )
    feed = build_feed(runs, status, now, stores_path, public_path)
    return write_feed(data, feed) if feed else None


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("--data", type=Path, default=ROOT / "data")
    p.add_argument("--stores", type=Path, default=ROOT / "config" / "stores.yml")
    p.add_argument("--public", type=Path, default=ROOT / "config" / "public.yml")
    a = p.parse_args(argv)
    out = publish(a.data, datetime.now(UTC).replace(microsecond=0), a.stores, a.public)
    print(out or "no good run yet: feed not written")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
