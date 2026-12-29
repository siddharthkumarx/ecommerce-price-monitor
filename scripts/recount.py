"""Recount the published numbers from the raw run files, with code of its own.

    python scripts/recount.py [--root .] [--md out.md]

Standard library only, and nothing from ``src/pricemon``: the rules below are written
from the public text (README, docs/architecture.md), not copied from the code that
publishes the numbers. It reads

* ``data/runs.jsonl`` and ``data/runs/<year>/<run>.json``: one record and one detail
  file per recorded run,
* ``data/changes/<year>/<date>.csv``: every published change,
* ``data/latest/snapshot.csv``: the rows that are live now,

and compares them with what is published in ``data/status.json``,
``data/public/feed.json`` and ``README.md``. Exit code 1 when a published number differs
from its recount.

The rules:

* A run is due once a day at 06:17 UTC, from the day of the first run. On 26 and 27 Nov
  2026 (Black Friday) runs were also due at 00:17, 12:17 and 18:17 UTC.
* A run belongs to the latest due time at or before its start, the same UTC day.
* A due run is delivered when a run that published (status ok or partial) belongs to
  it; complete when one of them updated at least 90 % of the stores; held when its only
  runs were held; missed when no run belongs to it.
* It started on time when its first run, published or held, started within 2 hours.
* The on-time count shown to readers starts at the first run started by the on-time
  trigger (the run record's ``dispatch.by`` is ``trigger``).
* The feed's daily table has one line per UTC day with a published run, the first run's
  day left out (it is the starting point), and a line with no changes for a day whose
  runs were all held. A day's stores are the different stores its runs published.
* The stores that left the list are the entries of ``config/retired.yml``, the stores
  benched in ``data/lineup.json`` and the stores still marked moved.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import Counter
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

EVENTS = (
    "price_down",
    "price_up",
    "discount_start",
    "discount_end",
    "out_of_stock",
    "back_in_stock",
    "new",
    "removed",
)
PUBLISHED = ("ok", "partial")
BLACK_FRIDAY = [
    datetime(2026, 11, day, hour, 17, tzinfo=UTC) for day in (26, 27) for hour in (0, 12, 18)
]


def when(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def stamp(t: datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def number(text: str) -> int:
    return int(text.replace(",", ""))


def due_times(first: datetime, last: datetime) -> list[datetime]:
    day = first.replace(hour=0, minute=0, second=0, microsecond=0)
    out = []
    while day <= last:
        slot = day.replace(hour=6, minute=17)
        if slot <= last:
            out.append(slot)
        day += timedelta(days=1)
    out += [t for t in BLACK_FRIDAY if first.replace(hour=0, minute=0, second=0) <= t <= last]
    return sorted(out)


def schedule(runs: list[dict[str, Any]], now: datetime) -> dict[str, Any]:
    """The due runs up to ``now`` and what became of each."""
    counted = [r for r in runs if r.get("status") in (*PUBLISHED, "held")]
    if not counted:
        return {}
    first = min(when(r["started_at"]) for r in counted)
    times = due_times(first, now)
    states: list[dict[str, Any]] = []
    for i, slot in enumerate(times):
        day_end = slot.replace(hour=0, minute=0, second=0) + timedelta(days=1)
        end = min(times[i + 1], day_end) if i + 1 < len(times) else day_end
        mine = sorted(
            (r for r in counted if slot <= when(r["started_at"]) < end),
            key=lambda r: r["started_at"],
        )
        good = [r for r in mine if r["status"] in PUBLISHED]
        if not mine and now < end:
            continue  # still open
        shares = [
            int(r.get("stores_ok") or 0) / int(r["stores_total"])
            for r in good
            if int(r.get("stores_total") or 0)
        ]
        states.append(
            {
                "slot": slot,
                "state": (
                    "missed"
                    if not mine
                    else "held"
                    if not good
                    else "on_time"
                    if when(good[0]["started_at"]) - slot <= timedelta(hours=2)
                    else "late"
                ),
                "started_on_time": bool(mine)
                and when(mine[0]["started_at"]) - slot <= timedelta(hours=2),
                "complete": bool(good) and (not shares or max(shares) >= 0.9),
                "by_trigger": any((r.get("dispatch") or {}).get("by") == "trigger" for r in mine),
            }
        )
    since = next((s["slot"] for s in states if s["by_trigger"]), None)
    after = [s for s in states if since is not None and s["slot"] >= since]
    delivered = [s for s in states if s["state"] in ("on_time", "late")]
    return {
        "slots": len(states),
        "delivered": len(delivered),
        "delivered_complete": sum(1 for s in delivered if s["complete"]),
        "partial": sum(1 for s in delivered if not s["complete"]),
        "held": sum(1 for s in states if s["state"] == "held"),
        "missed": sum(1 for s in states if s["state"] == "missed"),
        "late": sum(1 for s in states if s["state"] == "late"),
        "on_time": sum(1 for s in states if s["started_on_time"]),
        "on_time_since": stamp(since) if since else None,
        "since_slots": len(after),
        "since_on_time": sum(1 for s in after if s["started_on_time"]),
        "since_missed": sum(1 for s in after if s["state"] == "missed"),
        "since_held": sum(1 for s in after if s["state"] == "held"),
    }


def change_counts(root: Path) -> dict[str, Counter[str]]:
    """Run start -> the number of published changes of each kind, from the change logs."""
    out: dict[str, Counter[str]] = {}
    for path in sorted((root / "data" / "changes").glob("*/*.csv")):
        with path.open(newline="", encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                out.setdefault(row["observed_at"], Counter())[row["event"]] += 1
    return out


class Recount:
    def __init__(self) -> None:
        self.rows: list[tuple[str, str, str, str]] = []
        self.differences = 0

    def claim(self, what: str, published: Any, recount: Any, where: str) -> None:
        same = published == recount
        if not same:
            self.differences += 1
        self.rows.append(
            (what, str(published), str(recount), "same" if same else f"DIFFERS ({where})")
        )

    def note(self, what: str, published: Any, recount: Any, verdict: str) -> None:
        self.rows.append((what, str(published), str(recount), verdict))

    def table(self) -> str:
        lines = ["| Claim | Published | Recount | |", "| --- | --- | --- | --- |"]
        lines += [f"| {a} | {b} | {c} | {d} |" for a, b, c, d in self.rows]
        return "\n".join(lines)


def recount(root: Path) -> Recount:
    data = root / "data"
    runs: list[dict[str, Any]] = [
        json.loads(line)
        for line in (data / "runs.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    status = json.loads((data / "status.json").read_text(encoding="utf-8"))
    feed = json.loads((data / "public" / "feed.json").read_text(encoding="utf-8"))
    readme = (root / "README.md").read_text(encoding="utf-8")
    out = Recount()
    good = [r for r in runs if r.get("status") in PUBLISHED]
    last = good[-1]
    now = when(status["generated_at"])

    # -- the runs -----------------------------------------------------------------------
    out.claim("runs recorded", status.get("runs_total"), len(runs), "status.json runs_total")
    out.claim("runs that published", status.get("runs_good"), len(good), "status.json runs_good")
    held = sum(1 for r in runs if r.get("status") == "held")
    out.claim("runs held", status.get("runs_held"), held, "status.json runs_held")
    files = {p.stem for p in (data / "runs").glob("*/*.json")}
    out.claim(
        "runs with a detail file",
        sum(1 for r in runs if r.get("detail")),
        sum(1 for r in runs if r.get("detail") and r["run_id"] in files),
        "data/runs",
    )
    days = (now.date() - when(runs[0]["started_at"]).date()).days + 1
    out.claim("days running", status.get("days_running"), days, "status.json days_running")

    # -- the schedule -------------------------------------------------------------------
    mine = schedule(runs, now)
    theirs = status.get("schedule") or {}
    since = theirs.get("since") or {}
    for what, published, key in (
        ("runs due", theirs.get("slots"), "slots"),
        ("due runs delivered", theirs.get("delivered"), "delivered"),
        (
            "delivered complete (90 % of the stores)",
            theirs.get("delivered_complete"),
            "delivered_complete",
        ),
        ("delivered in part", theirs.get("partial"), "partial"),
        ("due runs held", theirs.get("held"), "held"),
        ("due runs missed", theirs.get("missed"), "missed"),
        ("missed runs (status.json missed_runs)", status.get("missed_runs"), "missed"),
        ("due runs delivered late", theirs.get("late"), "late"),
        ("due runs started on time", theirs.get("on_time"), "on_time"),
        ("on-time count starts at", theirs.get("on_time_since"), "on_time_since"),
        ("due runs since then", since.get("slots"), "since_slots"),
        ("started on time since then", since.get("on_time"), "since_on_time"),
        ("missed since then", since.get("missed"), "since_missed"),
        ("held since then", since.get("held"), "since_held"),
    ):
        out.claim(what, published, mine.get(key), "status.json schedule")
    shown = feed.get("schedule") or {}
    for key, mine_key in (
        ("slots", "slots"),
        ("delivered", "delivered"),
        ("delivered_complete", "delivered_complete"),
        ("partial", "partial"),
        ("missed", "missed"),
        ("held", "held"),
        ("on_time_slots", "since_slots"),
        ("on_time", "since_on_time"),
    ):
        out.claim(f"feed schedule.{key}", shown.get(key), mine.get(mine_key), "feed.json")
    m = re.search(
        r"(\d+) of (\d+) due runs so far were delivered complete[^.]*?"
        r"(?:, and (\d+) more only in part[^;.]*)?(?:; (\d+) (?:was|were) held[^.]*)?\.",
        readme,
    )
    if m:
        out.claim(
            "README: due runs delivered complete, of, in part, held",
            tuple(int(x or 0) for x in m.groups()),
            (mine["delivered_complete"], mine["slots"], mine["partial"], mine["held"]),
            "README.md",
        )
    else:
        out.note("README: due runs delivered complete", "not found", "-", "not on the page")
    m = re.search(r"(\d+) of (\d+) started on time", readme)
    if m:
        out.claim(
            "README: started on time since the trigger",
            (int(m.group(1)), int(m.group(2))),
            (mine["since_on_time"], mine["since_slots"]),
            "README.md",
        )

    # -- the stores each run published ----------------------------------------------------
    wrong_stores = []
    for r in runs:
        if "published" not in r:
            continue
        published = len(r["published"]) if r["status"] in PUBLISHED else 0
        claimed = int(r.get("stores_ok") or 0) if r["status"] in PUBLISHED else 0
        listed = int(r.get("stores_total") or 0)
        not_updated = {str(s.get("store_id")) for s in r.get("stores_not_updated") or []}
        detail_path = data / str(r.get("detail") or "")
        read_ok: set[str] | None = None
        if r.get("detail") and detail_path.is_file():
            detail = json.loads(detail_path.read_text(encoding="utf-8"))
            read_ok = {
                str(s["store_id"]) for s in detail.get("stores") or [] if s.get("status") == "ok"
            }
        if (
            published != claimed
            or (r["status"] in PUBLISHED and set(r["published"]) & not_updated)
            or (r["status"] in PUBLISHED and published + len(not_updated) > listed)
            or (
                read_ok is not None
                and r["status"] in PUBLISHED
                and not set(r["published"]) <= read_ok
            )
        ):
            wrong_stores.append(r["run_id"])
    out.claim("runs whose published stores do not add up", [], wrong_stores, "data/runs.jsonl")
    out.claim(
        "stores published, latest run",
        (status.get("stores_read_today"), (feed.get("last_run") or {}).get("stores_published")),
        (len(last["published"]), len(last["published"])),
        "status.json, feed.json",
    )
    m = re.search(r"\*\*([\d,]+) prices live\*\*, (\d+) of (\d+) stores updated", readme)
    if m:
        out.claim(
            "README: stores updated, of",
            (int(m.group(2)), int(m.group(3))),
            (len(last["published"]), int(last["stores_total"])),
            "README.md",
        )

    # -- the rows -----------------------------------------------------------------------
    with (data / "latest" / "snapshot.csv").open(newline="", encoding="utf-8") as handle:
        snapshot = list(csv.DictReader(handle))
    keys = {(row["store_id"], row["variant_id"]) for row in snapshot}
    out.claim(
        "snapshot rows that are one product option each", len(snapshot), len(keys), "snapshot.csv"
    )
    out.claim(
        "rows live (status.json, feed, latest run record)",
        (
            status.get("rows_today"),
            (feed.get("last_run") or {}).get("rows_live"),
            last.get("rows_live"),
        ),
        # rows_today is what the latest run read itself: a store it did not update keeps its
        # last good rows in the snapshot, and they are no rows of today.
        (sum(1 for row in snapshot if row["store_id"] in set(last["published"])),)
        + (len(snapshot),) * 2,
        "snapshot.csv",
    )
    if m:
        out.claim("README: prices live", number(m.group(1)), len(snapshot), "README.md")
    out.claim(
        "stores with live rows that the latest run did not list",
        [],
        sorted(
            {row["store_id"] for row in snapshot}
            - set(last["published"])
            - {str(s.get("store_id")) for s in last.get("stores_not_updated") or []}
            # a store that rests (D-056) is listed apart; its last good rows stay live, dated
            - {str(s.get("store_id")) for s in last.get("stores_resting") or []}
        ),
        "snapshot.csv",
    )

    # -- the changes --------------------------------------------------------------------
    logged = change_counts(root)
    starts = {r["started_at"] for r in good}
    out.claim(
        "changes logged outside a published run", [], sorted(set(logged) - starts), "data/changes"
    )
    off = [
        r["run_id"]
        for r in good
        if any(
            int((r.get("events") or {}).get(e) or 0) != logged.get(r["started_at"], Counter())[e]
            for e in EVENTS
        )
    ]
    out.claim("runs whose change counts differ from the change log", [], off, "data/runs.jsonl")
    first_day = good[0]["started_at"][:10]
    by_day: dict[str, Counter[str]] = {}
    for r in good:
        by_day.setdefault(r["started_at"][:10], Counter()).update(logged.get(r["started_at"], {}))
    daily = {d["date"]: d for d in feed.get("daily") or []}
    held_days = {r["started_at"][:10] for r in runs if r.get("status") == "held"} - set(by_day)
    out.claim(
        "days in the feed's daily table",
        len(daily),
        len({d for d in by_day if d != first_day} | {d for d in held_days if d > first_day}),
        "feed.json daily",
    )
    out.claim(
        "held days in the feed's daily table that show a change",
        [],
        sorted(d for d in held_days if d in daily and any(daily[d].get(e) for e in EVENTS)),
        "feed.json daily",
    )
    labels = {
        "price_down": "price drops",
        "price_up": "price rises",
        "discount_start": "sales started",
        "discount_end": "sales ended",
        "out_of_stock": "sold out",
        "back_in_stock": "back in stock",
        "new": "new product options, starting points included",
        "removed": "product options removed",
    }
    for event in EVENTS:
        days_off = [d for d in daily if d in by_day and daily[d].get(event) != by_day[d][event]]
        out.claim(
            f"{labels[event]}, all days of the feed",
            sum(int(d.get(event) or 0) for d in daily.values()),
            sum(by_day[d][event] for d in daily if d in by_day),
            f"feed.json daily, days {days_off[:5]}",
        )
        out.claim(f"days whose {labels[event]} differ", [], days_off, "feed.json daily")
    rows_off = [
        d
        for d in daily
        if d in by_day
        and daily[d].get("rows_live")
        != next(r for r in reversed(good) if r["started_at"][:10] == d).get("rows_live")
    ]
    out.claim(
        "days whose rows live differ from the day's last run", [], rows_off, "feed.json daily"
    )
    stores_off = [
        d
        for d in daily
        if d in by_day
        and daily[d].get("stores_published")
        != len({sid for r in good if r["started_at"][:10] == d for sid in r.get("published") or []})
    ]
    out.claim(
        "days whose stores published differ from the day's runs", [], stores_off, "feed.json daily"
    )
    # The README leaves out a kind of change that did not happen (27 Dec 2026: no new
    # option), so each kind is looked for alone, and one that is not named says 0.
    m = re.search(r"(?m)^In the run of [^:]+: ([\d,]+ [^.]*?)\.", readme)
    if m:
        said = []
        for words in (
            "price drops?",
            "price rises?",
            "sales? started",
            "sales? ended",
            "items? sold out",
            "items? back in stock",
            "new product options?",
            "product options? removed",
        ):
            one = re.search(rf"(?:^|, )([\d,]+) {words}(?:,|$)", m.group(1))
            said.append(number(one.group(1)) if one else 0)
        got = logged.get(last["started_at"], Counter())
        want = [got[e] for e in EVENTS]
        want[6] -= int(last.get("baseline_rows") or 0)  # a joined store's rows are a start
        out.claim("README: the latest run's eight change counts", said, want, "README.md")
    elif "No prices, sales or stock changed in the run of" in readme:
        got = logged.get(last["started_at"], Counter())
        want = [got[e] for e in EVENTS]
        want[6] -= int(last.get("baseline_rows") or 0)
        out.claim("README: the latest run's eight change counts", [0] * 8, want, "README.md")

    # -- the latest run, store by store ---------------------------------------------------
    detail = json.loads((data / str(last["detail"])).read_text(encoding="utf-8"))
    stores = [s for s in detail.get("stores") or [] if s.get("store_id") in set(last["published"])]
    # The second source is asked for every store the run read, also for one a check held after.
    asked = [s for s in detail.get("stores") or [] if s.get("witnesses")]
    matched = sum(1 for s in asked if any(w.get("js") == "match" for w in s["witnesses"]))
    m = re.search(r"(\d+) of (\d+) products matched a second source", readme)
    if m:
        out.claim(
            "README: products matched a second source, of",
            (int(m.group(1)), int(m.group(2))),
            (matched, len(asked)),
            "README.md",
        )
    m = re.search(r"(\d+) stores? showed US dollars on (?:their|its) page, (\d+) more", readme)
    if m:
        # Every store whose page showed US dollars and nothing else in this run, also one that a
        # check held after (as above). Not the label "proven today": a held store can lose it.
        today = sum(1 for s in detail.get("stores") or [] if s.get("currencies") == ["USD"])
        # A proof of the last 7 days counts, also on a day its weekly re-read was refused
        # ("proven 2026-12-20; re-proof due (weekly re-proof) not done: ..."), and one of an
        # earlier run of the same day (a same-day retry).
        run_day = when(last["started_at"]).date()
        proofs = [
            re.match(r"proven (\d{4}-\d\d-\d\d)(?:;|$)", str(s.get("currency_check")))
            for s in stores
            if s.get("status") == "ok"
        ]
        earlier = sum(
            1 for m2 in proofs if m2 and 0 <= (run_day - date.fromisoformat(m2.group(1))).days <= 7
        )
        out.claim(
            "README: stores that showed US dollars today, and on an earlier day",
            (int(m.group(1)), int(m.group(2))),
            (today, earlier),
            "README.md",
        )
    m = re.search(r"([\d,]+) page requests in ([\d.]+) minutes", readme)
    if m:
        # The page counts parts of a second, the two times are whole seconds: the same run can
        # round to 64.9 and 64.8 minutes. Within that second (and 3 of rounding) it is the same.
        seconds = (when(last["finished_at"]) - when(last["started_at"])).total_seconds()
        told = float(m.group(2))
        took = told if abs(told * 60 - seconds) <= 4 else round(seconds / 60, 1)
        out.claim(
            "README: page requests, in minutes",
            (number(m.group(1)), float(m.group(2))),
            (sum(int(s.get("requests") or 0) for s in detail.get("stores") or []), took),
            "README.md",
        )
    m = re.search(r"(\d+) stores? left the list", readme)
    if m:
        ever = set()
        for path in sorted((data / "changes").glob("*/*.csv")):
            with path.open(newline="", encoding="utf-8") as handle:
                ever.update(row["store_id"] for row in csv.DictReader(handle))
        now_listed = set(last["published"]) | {
            str(s.get("store_id")) for s in last.get("stores_not_updated") or []
        }
        retired = len(re.findall(r"(?m)^\s*- id: ", (root / "config" / "retired.yml").read_text()))
        lineup = json.loads((data / "lineup.json").read_text(encoding="utf-8"))
        moved_file = data / "moved.json"
        moved = json.loads(moved_file.read_text(encoding="utf-8")) if moved_file.is_file() else {}
        gone = retired + len(lineup.get("benched") or []) + len(moved.get("stores") or {})
        out.claim("README: stores that left the list", int(m.group(1)), gone, "README.md")
        out.note(
            "of them, stores with published history",
            "-",
            len(ever - now_listed),
            "the others left before their first published read",
        )
    m = re.search(r"Latest run: ([\d,]+) rows? set aside", readme)
    if m:
        # The detail file lists the first rejected rows of every store that had one.
        examples = detail.get("reject_examples") or {}
        if number(m.group(1)) == 0 or not examples:
            out.claim(
                "README: rows set aside (stores with a rejected row)",
                0 if number(m.group(1)) == 0 else "some",
                0 if not examples else "some",
                "README.md",
            )
        else:
            out.note(
                "README: rows set aside",
                number(m.group(1)),
                sum(len(v) for v in examples.values()),
                "the detail file lists the first rejected rows of each store, not all",
            )
    m = re.search(r"([\d,]+) free gifts and \$0 items left out", readme)
    if m:
        # A count with nothing behind it in the raw files: the run does not keep the items
        # it left out, so nobody can count them again. The page stops showing it with the
        # first run on the template of storm-1223; a page rendered before that still does.
        out.note(
            "README: free gifts and $0 items left out",
            number(m.group(1)),
            "-",
            "cannot be counted again from the raw files: leaves the page (storm-1223)",
        )
    return out


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--root", default=".")
    p.add_argument("--md", help="also write the table to this file")
    a = p.parse_args(argv)
    result = recount(Path(a.root))
    text = result.table()
    print(text)
    print(f"\n{len(result.rows)} claims, {result.differences} differ.")
    if a.md:
        Path(a.md).write_text(text + "\n", encoding="utf-8")
    return 1 if result.differences else 0


if __name__ == "__main__":
    sys.exit(main())
