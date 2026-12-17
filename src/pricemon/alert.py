"""Decide whether the last run needs an alert, and write its text.

    python -m pricemon.alert --data data --code 3 --out alert.md

Alert when the run crashed (1) or was held (3), when the pipeline step produced
no exit code (killed, timed out), or when an ok or partial run published fewer than
``STORES_OK_SHARE`` (90 %) of the stores (D-061; a store not updated, held by a check or
resting is not published), held a store by a check (D-062, D-067), had a shard
whose runner was refused (D-064), could not write the public feed (D-065), left the
run log at or over 30 MB (D-066), had a store served from a host outside the config
(D-067), marked a store moved to another address (D-082), saw ``RESTS_STARTED_ALERT``
stores start a rest (D-056), or saw a store become stale or quarantined (D-073).
Writes ``--out`` only when an alert is needed; the workflow opens or comments on the
``run-alert`` issue from it. For each store that entered quarantine with the run,
``--proposals`` gets one file: the workflow opens one ``quarantine`` issue from it,
proposing retirement and a replacement (D-053); nothing is retired or replaced without
the owner.

``--conclusion <data commit outcome>`` prints instead whether the run published
(``published=true|false``) and one line for the job's summary (D-088): the daily job
ends red only when nothing was published, and a run that published (ok or partial, data
committed, feed written) ends green with a warning; the alert is written as before.
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from pricemon.display import md_code, md_text
from pricemon.feed import MAX_BYTES as FEED_MAX_BYTES
from pricemon.fetch import HOST_OUTSIDE_CONFIG, UNEXPECTED
from pricemon.health import QUARANTINE_DAYS, STALE_RUNS
from pricemon.moved import moved_notes
from pricemon.outputs import RUN_LOG_ALERT_BYTES, STORES_OK_SHARE, read_runs
from pricemon.owner import TRIGGER_MISSES, trigger_missed
from pricemon.stores import category_title, load_stores

# Two or more stores starting a rest in one run looks like a run-wide limit, not
# one store's (D-056): the owner should look.
RESTS_STARTED_ALERT = 2


def needs_alert(
    code: int | None, record: dict[str, Any] | None, runs: list[dict[str, Any]] | None = None
) -> bool:
    if code in (None, 1, 3) or record is None:
        return True
    # The on-time trigger did not start the last 2 slots (D-074, review R-09).
    if runs and trigger_missed(runs):
        return True
    if code in (0, 2):
        total = int(record.get("stores_total") or 0)
        resting = record.get("stores_resting") or []
        # Resting stores are not read either: they are not published (D-056, D-061).
        if total and int(record.get("stores_ok") or 0) < STORES_OK_SHARE * total:
            return True
        # A store held by a check (its currency, a rows drop, ...) is the owner's to see,
        # as when such a hold held the whole run (D-062).
        if (record.get("guard") or {}).get("held_stores"):
            return True
        # A store answered from a host outside the config: perhaps another shop (D-067).
        if any(
            str(s.get("reason") or "").startswith(HOST_OUTSIDE_CONFIG)
            for s in record.get("stores_not_updated") or []
        ):
            return True
        # A store moved to another address (D-082): its rows left the data; HQ sets
        # its new address by hand.
        if moved_notes(record):
            return True
        # A store failed on an error no rule expects (a value of an unknown shape, a
        # bug): the owner hears of it even when the run is over 90 % (grade review G-01).
        if any(
            str(s.get("reason") or "").startswith(UNEXPECTED)
            for s in record.get("stores_not_updated") or []
        ):
            return True
        # The public feed could not be built or written (D-065): never silent.
        if (record.get("feed") or {}).get("error"):
            return True
        # The feed had to leave out its oldest daily rows to stay within its 25,000
        # bytes (G-24, D-079): the owner hears of it.
        if _feed_rows_dropped(record):
            return True
        # A shard whose runner was refused left its stores unread (D-064).
        if any(s.get("runner_refused") for s in record.get("shards") or []):
            return True
        if (record.get("edge") or {}).get("runner_refused"):
            return True
        # The run log grows by one slim line a day (D-066); at 30 MB the owner should
        # look long before GitHub's 100 MB file limit stops the data commit.
        if _log_bytes(record) >= RUN_LOG_ALERT_BYTES:
            return True
        # The list fell under 150 stores and no trial graduate was ready (D-084).
        if (record.get("lineup") or {}).get("alert"):
            return True
        # A new store group read under 95 % on its first day rests (D-080).
        if (record.get("group_first_day") or {}).get("rested"):
            return True
        # A store became stale or quarantined with this run (D-073): once, on entry.
        health = record.get("health") or {}
        if health.get("entered_stale") or health.get("entered_quarantine"):
            return True
        return sum(1 for r in resting if r.get("new")) >= RESTS_STARTED_ALERT
    return False


def _feed_rows_dropped(record: dict[str, Any]) -> int:
    return int((record.get("feed") or {}).get("daily_rows_dropped") or 0)


def _log_bytes(record: dict[str, Any]) -> int:
    return int((record.get("run_log") or {}).get("bytes") or 0)


def _last_ok(entry: dict[str, Any]) -> str:
    when = entry.get("last_ok_at")
    return (
        f"; last published {when}"
        if when
        else ("; never published" if "last_ok_at" in entry else "")
    )


def render(
    code: int | None,
    record: dict[str, Any] | None,
    run_url: str | None,
    runs: list[dict[str, Any]] | None = None,
) -> str:
    lines = [f"Pipeline exit code: `{code if code is not None else 'none (step did not finish)'}`"]
    if run_url:
        lines.append(f"Workflow run: {run_url}")
    if record:
        lines += [
            "",
            f"- run: `{record['run_id']}`, status **{record['status']}**",
            f"- stores updated: {record.get('stores_ok', '?')} of "
            f"{record.get('stores_total', '?')}",
        ]
        if record.get("error"):
            lines.append(f"- error: `{md_code(record['error'], cell=False)}`")
        feed = record.get("feed") or {}
        if feed.get("error"):
            lines.append(
                f"- public feed not written: `{md_code(feed['error'], cell=False)}`; "
                "data/public/feed.json still holds the last feed written, and the dashboard "
                "reads it"
            )
        if _feed_rows_dropped(record):
            lines.append(
                f"- public feed: its {_feed_rows_dropped(record)} oldest daily rows were left "
                f"out to stay within {FEED_MAX_BYTES:,} bytes (`daily_rows_dropped`)"
            )
        if _log_bytes(record) >= RUN_LOG_ALERT_BYTES:
            lines.append(
                f"- run log data/runs.jsonl is {_log_bytes(record) / 1024 / 1024:.1f} MB, at or "
                f"over the {RUN_LOG_ALERT_BYTES // 1024 // 1024} MB alert (GitHub refuses a file "
                "over 100 MB); this run was committed"
            )
        lineup = record.get("lineup") or {}
        if lineup.get("alert"):
            lines.append(f"- store list: {lineup['alert']} (D-084)")
        for b in lineup.get("benched") or []:
            lines.append(
                f"- store list: `{b['id']}` benched ({md_text(str(b['why']))}), back to the trial"
            )
        for j in lineup.get("joined") or []:
            took = f" in place of `{j['replaces']}`" if j.get("replaces") else ""
            lines.append(f"- store list: `{j['id']}` joined from the trial{took}")
        group = record.get("group_first_day") or {}
        if group.get("rested"):
            lines.append(
                f"- new store group: {group['read']} of {group['counted']} stores read on its "
                f"first day ({group['share']:.1%}, under 95 %); its {len(group['rested'])} "
                "stores rest for 7 days from the next run, no retry before (D-080): "
                + ", ".join(f"`{sid}`" for sid in group["rested"])
            )
        for shard in record.get("shards") or []:
            if shard.get("runner_refused"):
                k, n = shard["shard"]
                lines.append(
                    f"- shard {k} of {n}: the runner was refused for the catalog; its "
                    "unread stores are not blamed (no slower pace, no rest)"
                )
        for hold in record.get("guard", {}).get("holds", []):
            # A hold can quote what a store's page says (its currency codes): text.
            lines.append(f"- hold `{hold['key']}`: {md_text(hold['message'])}")
        for s in record.get("stores_not_updated") or []:
            lines.append(
                # A reason can quote the store's own text (a handle): shown as text.
                f"- not updated `{s['store_id']}` ({s['status']}): "
                f"{md_text(s.get('reason') or '')}{_last_ok(s)}"
            )
        for sid, what in moved_notes(record):
            # The reason can name the other host: shown as text.
            lines.append(
                f"- moved `{sid}`: {md_text(what)}. Check the new address and set `host` in "
                "config/stores.yml, or, if it stayed at its address, run "
                f"`python -m pricemon.moved --clear {sid}` (D-082)"
            )
        for r in record.get("stores_resting") or []:
            lines.append(
                f"- resting `{r['store_id']}` until {r.get('until')}: "
                f"{md_text(r.get('reason') or '')}"
                f"{_last_ok(r)}"
            )
        health = record.get("health") or {}
        for sid in health.get("entered_stale") or []:
            lines.append(
                f"- stale `{sid}`: not published in the last {STALE_RUNS} runs or more"
                f"{_health_last_ok(health, 'stale', sid)}"
            )
        for sid in health.get("entered_quarantine") or []:
            lines.append(
                f"- quarantined `{sid}`: not published for {QUARANTINE_DAYS} days or more; read "
                "once a week from now on, and a `quarantine` issue proposes retirement and a "
                "replacement (D-053)"
            )
    if runs and trigger_missed(runs):
        lines.append(
            f"- the on-time trigger did not start the last {TRIGGER_MISSES} slots (the schedule "
            "or the watchdog did): check the server's cron and its token (docs/maintainers.md)"
        )
    lines += ["", "The last good data stays live until a run succeeds."]
    return "\n".join(lines) + "\n"


def _health_last_ok(health: dict[str, Any], state: str, sid: str) -> str:
    entry = next((e for e in health.get(state) or [] if e.get("store_id") == sid), None)
    return _last_ok(entry) if entry is not None else ""


def proposal(record: dict[str, Any], sid: str, category: str | None) -> str:
    """The body of a ``quarantine`` issue (D-053): the evidence, retirement as a
    proposal with its command, and how a replacement is chosen. The owner decides."""
    entry: dict[str, Any] = next(
        (e for e in (record.get("health") or {}).get("quarantined") or [] if e["store_id"] == sid),
        {},
    )
    reasons = [
        f"- {s.get('status')}: {md_text(s.get('reason') or '')}"
        for s in record.get("stores_not_updated") or []
        if s.get("store_id") == sid
    ]
    cat = category_title(category) if category else "its category"
    when = entry.get("last_ok_at") or "never"
    return (
        "\n".join(
            [
                f"`{sid}` has not been published for {entry.get('days_unpublished', '?')} days "
                f"(last published: {when}; {entry.get('missed_runs', '?')} runs in a row).",
                "",
                f"Run `{record.get('run_id')}`:",
                *(reasons or ["- not read this run"]),
                "",
                "It is quarantined: its last good prices stay live and every surface says so; "
                "it is read once a week, and a clean read makes it healthy again with no step "
                "from you.",
                "",
                "**Proposal (D-053), for the owner:**",
                "",
                f"1. Retire it: `uv run python -m pricemon.retire --id {sid} --reason "
                f'"quarantined {QUARANTINE_DAYS} days: not published"` (or keep it in quarantine).',
                f"2. Replace it with a store of {cat}: a recon of the candidate first (recon "
                "evidence older than 30 days is re-checked), then the store list as usual. "
                "Nothing goes live without your approval.",
            ]
        )
        + "\n"
    )


def write_proposals(
    record: dict[str, Any] | None, out_dir: Path, stores_path: Path | None = None
) -> list[Path]:
    """One file per store that entered quarantine with this run (D-073)."""
    if not record:
        return []
    ids = (record.get("health") or {}).get("entered_quarantine") or []
    if not ids:
        return []
    categories: dict[str, str] = {}
    if stores_path is not None and stores_path.exists():
        categories = {s.id: s.category for s in load_stores(stores_path)}
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for sid in ids:
        path = out_dir / f"{sid}.md"
        path.write_text(proposal(record, sid, categories.get(sid)), encoding="utf-8")
        paths.append(path)
    return paths


PUBLISHED_STATUSES = ("ok", "partial")


def conclusion(code: int | None, commit: str, record: dict[str, Any] | None) -> tuple[bool, str]:
    """Whether the run published, and one line saying so (D-088).

    Red on the Actions page means nothing was published: the run crashed, was held or
    did not finish, its data commit did not complete, or its public feed was not
    written. A run that published (ok or partial) ends green; its alert, its record and
    its data commit line still say partial. Fails closed: anything unknown is red.
    """
    if code not in (0, 2) or record is None:
        return False, "the run crashed, was held or did not finish: nothing was published"
    status = str(record.get("status") or "")
    if status not in PUBLISHED_STATUSES:
        return False, f"the run ended {status or 'without a status'}: nothing was published"
    if commit != "success":
        return False, "the data commit did not complete: nothing was published"
    if (record.get("feed") or {}).get("error"):
        return False, "the public feed was not written: nothing new was published"
    line = (
        f"run {record.get('run_id', '?')} ({status}): {record.get('stores_ok', '?')} of "
        f"{record.get('stores_total', '?')} stores published"
    )
    held = len((record.get("guard") or {}).get("held_stores") or {})
    if held:
        line += f", {held} held by a check"
    return True, line


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data", type=Path, default=Path("data"))
    p.add_argument("--code", default="")
    p.add_argument("--run-url")
    p.add_argument("--out", type=Path, default=Path("alert.md"))
    p.add_argument("--proposals", type=Path, help="write quarantine proposals here (D-073)")
    p.add_argument("--stores", type=Path, default=Path("config/stores.yml"))
    p.add_argument(
        "--conclusion",
        metavar="COMMIT_OUTCOME",
        help="print whether the run published (D-088), given the data commit step's outcome",
    )
    a = p.parse_args(argv)
    code = int(a.code) if a.code.strip().isdigit() else None
    runs = read_runs(a.data)
    record = runs[-1] if runs else None
    if a.conclusion is not None:
        published, line = conclusion(code, a.conclusion, record)
        print(f"published={'true' if published else 'false'}")
        print(f"line={line}")
        return 0
    if needs_alert(code, record, runs):
        a.out.write_text(render(code, record, a.run_url, runs), encoding="utf-8")
        print(f"alert written to {a.out}")
    else:
        print("no alert")
    if a.proposals is not None:
        for path in write_proposals(record, a.proposals, a.stores):
            print(f"quarantine proposal written to {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
