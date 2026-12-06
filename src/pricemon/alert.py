"""Decide whether the last run needs an alert, and write its text.

    python -m pricemon.alert --data data --code 3 --out alert.md

Alert when the run crashed (1) or was held (3), when the pipeline step produced
no exit code (killed, timed out), or when an ok or partial run published fewer than
``STORES_OK_SHARE`` (90 %) of the stores (D-061; a store not updated, held by a check or
resting is not published), held a store by a check (D-062, D-067), had a shard
whose runner was refused (D-064) or refused the second source for most of its stores
(INC-017), had a retry runner refused for the catalog (D-073), could not write the
public feed (D-065), left the run log at or over 30 MB (D-066), had a store served from
a host outside the config (D-067), or saw ``RESTS_STARTED_ALERT`` stores start a rest
(D-056). Writes ``--out`` only when an alert is needed; the workflow opens or comments
on the ``run-alert`` issue from it.
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from pricemon.fetch import HOST_OUTSIDE_CONFIG
from pricemon.outputs import RUN_LOG_ALERT_BYTES, STORES_OK_SHARE, read_runs

# Two or more stores starting a rest in one run looks like a run-wide limit, not
# one store's (D-056): the owner should look.
RESTS_STARTED_ALERT = 2


def needs_alert(code: int | None, record: dict[str, Any] | None) -> bool:
    if code in (None, 1, 3) or record is None:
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
        # The public feed could not be built or written (D-065): never silent.
        if (record.get("feed") or {}).get("error"):
            return True
        # A shard whose runner was refused left its stores unread (D-064), or was refused
        # the second source for most of its stores (INC-017); the retry runner was
        # refused for the catalog too (D-073).
        if any(
            s.get("runner_refused") or s.get("second_source_refused")
            for s in record.get("shards") or []
        ):
            return True
        if (record.get("retry_runner") or {}).get("runner_refused"):
            return True
        if (record.get("edge") or {}).get("runner_refused"):
            return True
        # The run log grows by one slim line a day (D-066); at 30 MB the owner should
        # look long before GitHub's 100 MB file limit stops the data commit.
        if _log_bytes(record) >= RUN_LOG_ALERT_BYTES:
            return True
        return sum(1 for r in resting if r.get("new")) >= RESTS_STARTED_ALERT
    return False


def _log_bytes(record: dict[str, Any]) -> int:
    return int((record.get("run_log") or {}).get("bytes") or 0)


def _last_ok(entry: dict[str, Any]) -> str:
    when = entry.get("last_ok_at")
    return (
        f"; last published {when}"
        if when
        else ("; never published" if "last_ok_at" in entry else "")
    )


def render(code: int | None, record: dict[str, Any] | None, run_url: str | None) -> str:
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
            lines.append(f"- error: `{record['error']}`")
        feed = record.get("feed") or {}
        if feed.get("error"):
            lines.append(
                f"- public feed not written: `{feed['error']}`; data/public/feed.json still "
                "holds the last feed written, and the dashboard reads it"
            )
        if _log_bytes(record) >= RUN_LOG_ALERT_BYTES:
            lines.append(
                f"- run log data/runs.jsonl is {_log_bytes(record) / 1024 / 1024:.1f} MB, at or "
                f"over the {RUN_LOG_ALERT_BYTES // 1024 // 1024} MB alert (GitHub refuses a file "
                "over 100 MB); this run was committed"
            )
        for shard in record.get("shards") or []:
            k, n = shard["shard"]
            if shard.get("runner_refused"):
                lines.append(
                    f"- shard {k} of {n}: the runner was refused for the catalog; its "
                    "unread stores are not blamed (no slower pace, no rest)"
                )
            if shard.get("second_source_refused"):
                lines.append(
                    f"- shard {k} of {n}: the runner was refused the second source (.js) for "
                    "most of its stores (INC-017); they are not blamed, and their checks went "
                    "to the retry runner"
                )
        retry = record.get("retry_runner") or {}
        planned = retry.get("planned") or {}
        if planned.get("second_source") or planned.get("stores"):
            lines.append(
                f"- retry runner: {planned.get('second_source', 0)} second-source checks and "
                f"{planned.get('stores', 0)} whole stores given; {retry.get('recovered', 0)} "
                f"recovered, {retry.get('refused_again', 0)} refused again, "
                f"{retry.get('failed', 0)} failed, {retry.get('not_tried', 0)} not tried"
                + (
                    "; the retry runner was refused for the catalog"
                    if retry.get("runner_refused")
                    else ""
                )
            )
        memory = (record.get("js_memory") or {}).get("stores") or []
        for m in memory:
            shown = "published" if m.get("published") else "not published (held by a check)"
            lines.append(
                f"- `.js` memory `{m['store_id']}`: {shown} on its `.js` match of "
                f"{m['js_match_on']} (run `{m['run_id']}`), {m.get('rows', 0)} rows"
            )
        for hold in record.get("guard", {}).get("holds", []):
            lines.append(f"- hold `{hold['key']}`: {hold['message']}")
        for s in record.get("stores_not_updated") or []:
            lines.append(
                f"- not updated `{s['store_id']}` ({s['status']}): {s['reason']}{_last_ok(s)}"
            )
        for r in record.get("stores_resting") or []:
            lines.append(
                f"- resting `{r['store_id']}` until {r.get('until')}: {r.get('reason')}"
                f"{_last_ok(r)}"
            )
    lines += ["", "The last good data stays live until a run succeeds."]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data", type=Path, default=Path("data"))
    p.add_argument("--code", default="")
    p.add_argument("--run-url")
    p.add_argument("--out", type=Path, default=Path("alert.md"))
    a = p.parse_args(argv)
    code = int(a.code) if a.code.strip().isdigit() else None
    runs = read_runs(a.data)
    record = runs[-1] if runs else None
    if needs_alert(code, record):
        a.out.write_text(render(code, record, a.run_url), encoding="utf-8")
        print(f"alert written to {a.out}")
    else:
        print("no alert")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
