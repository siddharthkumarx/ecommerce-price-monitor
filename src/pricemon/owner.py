"""Owner signals (D-074, review R-09, R-10, S-8): what the owner reads instead of
computing it.

    python -m pricemon.owner --data data --today 2026-12-06 \\
        --weekly-out weekly.md --token-out token.md

* **The weekly owner check.** On Sundays (``--weekly-out``) the daily run comments on
  the ``weekly-check`` issue: runs of the week (complete, partial, held, late), stores
  stale, resting or quarantined with days since their last publish, refused shards,
  the run log size and when it would reach its alert at this rate, the feed written
  every day, the days until the on-time token expires, and Terms re-reads due.
* **The on-time token.** ``config/trigger.yml`` holds the expiry date of the owner's
  dispatch token (90 days, D-030). From ``TOKEN_WARN_DAYS`` days before it,
  ``--token-out`` is written and the daily run opens one ``token-expiry`` issue.
* **The trigger itself.** :func:`trigger_missed`: the last ``TRIGGER_MISSES`` slot runs
  were not started by the on-time trigger (the schedule or the watchdog started them),
  so the trigger or its token is broken; the alert names it (``pricemon.alert``).
* **The history mirror.** :func:`pricemon.releases.missing` lists mirror files that
  should be on Releases and are not; the daily run alerts on them (R-10).
"""

from __future__ import annotations

import argparse
from collections.abc import Mapping, Sequence
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import yaml

from pricemon.feed import MAX_BYTES as FEED_MAX_BYTES
from pricemon.health import QUARANTINED
from pricemon.outputs import GOOD_STATUSES, RUN_LOG_ALERT_BYTES, parse_iso, read_runs
from pricemon.schedule import COMPLETE_SHARE

TRIGGER_FILE = "trigger.yml"
TOKEN_WARN_DAYS = 14
TRIGGER_MISSES = 2
WEEK_DAYS = 7


def token_expires(config_dir: Path) -> date | None:
    """The on-time token's expiry date from ``config/trigger.yml``; None if unset."""
    path = config_dir / TRIGGER_FILE
    if not path.exists():
        return None
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    value = raw.get("token_expires")
    if value is None:
        return None
    return value if isinstance(value, date) else date.fromisoformat(str(value))


def token_due(expires: date | None, today: date) -> bool:
    return expires is not None and (expires - today).days <= TOKEN_WARN_DAYS


def token_text(expires: date, today: date) -> str:
    left = (expires - today).days
    when = f"in {left} days" if left > 0 else ("today" if left == 0 else f"{-left} days ago")
    return (
        f"The on-time trigger's token (`pricemon-dispatch`, fine-grained, 90 days) expires "
        f"{when}, on {expires.isoformat()}.\n\n"
        "1. Create a new token with the same scope (docs/maintainers.md, the on-time "
        "trigger).\n"
        "2. Put it in the server's cron script.\n"
        "3. Set `token_expires` in config/trigger.yml to the new date and close this "
        "issue.\n\n"
        "Without it, GitHub's own schedule starts the run 7 to 10 hours late (INC-009) "
        "and the alert names every late run.\n"
    )


def _slot_runs(runs: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """Runs that filled a daily slot: started by the schedule, or by a dispatch that
    named its slot (the trigger or the watchdog). Manual runs are not slot runs."""
    return [
        r for r in runs if r.get("trigger") == "schedule" or isinstance(r.get("dispatch"), dict)
    ]


def trigger_missed(runs: Sequence[Mapping[str, Any]]) -> bool:
    """The last ``TRIGGER_MISSES`` slot runs were not started by the on-time trigger,
    once the trigger has started any run at all."""
    slots = _slot_runs(runs)
    by_trigger = [
        isinstance(r.get("dispatch"), dict) and r["dispatch"].get("by") == "trigger" for r in slots
    ]
    if not any(by_trigger):
        return False  # the trigger never ran yet (before 22 Nov 2026)
    last = by_trigger[-TRIGGER_MISSES:]
    return len(last) == TRIGGER_MISSES and not any(last)


def _week(runs: Sequence[Mapping[str, Any]], today: date) -> list[Mapping[str, Any]]:
    start = today - timedelta(days=WEEK_DAYS - 1)
    return [r for r in runs if start <= parse_iso(str(r["started_at"])).date() <= today]


def _complete(r: Mapping[str, Any]) -> bool:
    total = int(r.get("stores_total") or 0)
    return bool(total) and int(r.get("stores_ok") or 0) >= COMPLETE_SHARE * total


def weekly_text(
    runs: Sequence[Mapping[str, Any]],
    today: date,
    status: Mapping[str, Any] | None = None,
    expires: date | None = None,
    terms_due: int | None = None,
    no_rows: Sequence[str] | None = None,
    screenshot: date | None = None,
    lineup: Mapping[str, Any] | None = None,
) -> str:
    """The weekly owner check: numbers only, from the committed data. ``no_rows``:
    the stores the last published run published that have no priced row (None: not
    looked at)."""
    week = _week(runs, today)
    good = [r for r in week if r.get("status") in GOOD_STATUSES]
    complete = sum(1 for r in good if _complete(r))
    held = sum(1 for r in week if r.get("status") == "held")
    late_slots = [
        s
        for s in ((status or {}).get("schedule") or {}).get("late_slots") or []
        if today - timedelta(days=WEEK_DAYS - 1) <= parse_iso(str(s)).date() <= today
    ]
    refused = sum(
        1
        for r in week
        for s in r.get("shards") or []
        if isinstance(s, dict) and s.get("runner_refused")
    )
    feed_missing = sum(
        1
        for r in good
        if (r.get("feed") or {}).get("written") is False or r.get("feed_written") is False
    )
    last = runs[-1] if runs else {}
    health = (last.get("health") or {}) if last else {}
    lines = [
        f"Weekly owner check, {today - timedelta(days=WEEK_DAYS - 1):%-d %b} to {today:%-d %b %Y}"
        " (from the committed data).",
        "",
        f"1. Runs: {len(week)} ({complete} complete at 90 % or more, {len(good) - complete} "
        f"partial, {held} held); late slots: {len(late_slots)}.",
    ]
    stale = [*(health.get("stale") or []), *(health.get(QUARANTINED) or [])]
    resting = last.get("stores_resting") or [] if last else []
    if stale or resting:
        lines.append("2. Stores not published:")
        for e in health.get("stale") or []:
            lines.append(f"   - stale `{e['store_id']}`: {e.get('days_unpublished', '?')} days")
        for e in health.get(QUARANTINED) or []:
            lines.append(
                f"   - quarantined `{e['store_id']}`: {e.get('days_unpublished', '?')} days"
            )
        for e in resting:
            lines.append(f"   - resting `{e['store_id']}` until {e.get('until')}")
    else:
        lines.append("2. Stores not published: none stale, resting or quarantined.")
    lines.append(f"3. Shards refused by their runner this week: {refused}.")
    size = int(((last.get("run_log") or {}).get("bytes")) or 0) if last else 0
    lines.append(f"4. Run log: {_size_line(size, week)}")
    lines.append("5. History mirror: checked by every daily run; a missing file raises the alert.")
    feed_bytes = int(((last.get("feed") or {}).get("bytes")) or 0) if last else 0
    feed_size = f" Latest: {feed_bytes:,} bytes (limit {FEED_MAX_BYTES:,})." if feed_bytes else ""
    lines.append(
        f"6. Public feed: written by every published run this week.{feed_size}"
        if not feed_missing
        else f"6. Public feed: NOT written by {feed_missing} published runs this week."
    )
    if expires is None:
        lines.append("7. On-time token: expiry date not set in config/trigger.yml.")
    else:
        lines.append(
            f"7. On-time token: expires {expires.isoformat()}, in {(expires - today).days} days."
        )
    lines.append(
        "8. Terms re-reads due: "
        + ("not tracked yet." if terms_due is None else f"{terms_due} stores.")
    )
    # A store read ok whose every product is free has no price in the data, yet counts
    # as a store updated (grade review G-06): the owner retires it or keeps it.
    if no_rows is not None:
        lines.append(
            "9. Stores published with no priced row: "
            + (", ".join(f"`{s}`" for s in no_rows) if no_rows else "none.")
        )
    # The product .js "was" price against /products.json (G-08): a difference is a
    # mismatch of the store (the switch-on rule of D-079, switched on with INC-035).
    was_diffs = sum(int((r.get("summary") or {}).get("js_compare_at_diffs") or 0) for r in good)
    lines.append(f'10. "was" price differences in the second-source check this week: {was_diffs}.')
    # The README's dashboard picture is rendered by hand (scripts/make_media.sh): its
    # age is said every week, so it is not 11 days and two store batches old again (G-30).
    if screenshot is not None:
        lines.append(
            f"11. README screenshot: from the run of {screenshot:%-d %b %Y}, "
            f"{(today - screenshot).days} days old (`scripts/make_media.sh` renders it again)."
        )
    if lineup is not None:
        lines.append(store_list_line(lineup))
    return "\n".join(lines) + "\n"


def store_list_line(lineup: Mapping[str, Any]) -> str:
    """The store list in one line (INC-022): how many stores are listed, how many were
    taken off and are not back, and how many trial graduates wait for nothing but a
    Terms reading, which no run can give them."""
    trial = lineup.get("trial") or {}
    listed = (lineup.get("today") or {}).get("listed")
    off = len(lineup.get("benched") or [])
    due = trial.get("terms_due")
    text = (
        f"12. Store list: {listed if listed is not None else 'unknown'} listed; {off} taken "
        f"off the list and not back; trial: {trial.get('on_trial', 'unknown')} on trial, "
        f"{trial.get('waiting', 'unknown')} waiting for a place, "
        f"{trial.get('graduates_waiting', 'unknown')} graduates ready."
    )
    if due:
        text += (
            f" {due} {'graduate waits' if due == 1 else 'graduates wait'} only for a Terms "
            "reading of at most 30 days: no run reads Terms, so they join only after the "
            "survey has read theirs again."
        )
    return text


def screenshot_day(assets: Path) -> date | None:
    """The day of the run the README's dashboard screenshot shows; None when unknown."""
    import json

    try:
        note = json.loads((assets / "dashboard.json").read_text(encoding="utf-8"))
        return parse_iso(str(note["started_at"])).date()
    except (OSError, ValueError, KeyError, TypeError):
        return None


def stores_without_rows(data: Path) -> list[str]:
    """The stores the last published run published that have no row in the snapshot:
    every product of theirs is free, so they add no price (grade review G-06)."""
    from pricemon.outputs import published_ids, snapshot_summary

    last = next((r for r in reversed(read_runs(data)) if r.get("status") in GOOD_STATUSES), None)
    if last is None:
        return []
    with_rows = {str(s["store_id"]) for s in snapshot_summary(data / "latest" / "snapshot.csv")}
    return sorted((published_ids(last) or set()) - with_rows)


def _size_line(size: int, week: Sequence[Mapping[str, Any]]) -> str:
    sizes = [int((r.get("run_log") or {}).get("bytes") or 0) for r in week]
    sizes = [s for s in sizes if s]
    mb = size / 1024 / 1024
    if len(sizes) < 2 or sizes[-1] <= sizes[0]:
        return f"{mb:.2f} MB (alert at {RUN_LOG_ALERT_BYTES // 1024 // 1024} MB)."
    per_day = (sizes[-1] - sizes[0]) / max(1, len(sizes) - 1)
    days = (RUN_LOG_ALERT_BYTES - size) / per_day
    years = days / 365
    return (
        f"{mb:.2f} MB, growing about {per_day / 1024:.0f} KB a run; the 30 MB alert in "
        f"about {years:.0f} years at this rate."
        if years >= 1
        else f"{mb:.2f} MB; the 30 MB alert in about {days:.0f} days at this rate."
    )


def main(argv: list[str] | None = None) -> int:
    import json

    from pricemon.termsread import READ_FILE, terms_due_count

    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("--data", type=Path, default=Path("data"))
    p.add_argument("--config", type=Path, default=Path("config"))
    p.add_argument("--today", type=date.fromisoformat, required=True)
    p.add_argument("--weekly-out", type=Path, help="write the weekly owner check here")
    p.add_argument("--token-out", type=Path, help="write the token warning here when due")
    a = p.parse_args(argv)
    runs = read_runs(a.data)
    expires = token_expires(a.config)
    status_path = a.data / "status.json"
    status = json.loads(status_path.read_text(encoding="utf-8")) if status_path.exists() else {}
    if a.weekly_out is not None:
        due = terms_due_count(a.config / READ_FILE, a.config / "stores.yml", a.today)
        lineup_path = a.data / "lineup.json"
        try:
            lineup = json.loads(lineup_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            lineup = None
        text = weekly_text(
            runs,
            a.today,
            status,
            expires,
            due,
            stores_without_rows(a.data),
            screenshot_day(a.config.parent / "assets"),
            lineup if isinstance(lineup, dict) else None,
        )
        a.weekly_out.write_text(text, encoding="utf-8")
        print(f"weekly owner check written to {a.weekly_out}")
    if a.token_out is not None and expires is not None and token_due(expires, a.today):
        a.token_out.write_text(token_text(expires, a.today), encoding="utf-8")
        print(f"token warning written to {a.token_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
