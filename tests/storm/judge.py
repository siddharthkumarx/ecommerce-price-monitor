"""The judge of the storm: what the public saw, against the truth.

    python tests/storm/judge.py --storm /tmp/storm --json report.json --md table.md

A separate program: standard library only, no import from ``src/pricemon`` and none from
the storm's own modules. It reads files: the truth of each day (``truth/``), the temporary
git remote as it stood at the end of each day (the snapshot, the change logs, the run log,
``status.json``, the public feed, the README), the pages that were deployed
(``pages.json``) and what the owner was told (``signals.jsonl``).

It counts four things:

* wrong number public: a price, "was" price or stock value of a store published that day
  that is not the truth of the day it was read; a row that is no product of the store; a
  change event that did not happen or one that did and is missing; a total on the feed,
  ``status.json``, the README or the dashboard that is not what a recount gives;
* day lost: a day with no published run;
* trouble nobody was told about: a store that was not updated and is not named as such in
  ``status.json`` nor in anything the owner got; a store stale three days running or in a
  state that needs a hand, with no word to the owner; a lost, late or thin day or a page
  left on old numbers, with no word to the owner that day;
* good store held without need: an honest, readable store, its shard read by a working
  machine, on a day with a published run, that was not published.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import html
import io
import json
import re
import subprocess
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

GOOD = ("ok", "partial")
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
SLOT = (6, 17)
ON_TIME_H = 2
MIN_STORES = 150
MACHINE_REASONS = (
    "shard did not finish",
    "runner was refused",
    "time budget",
    "run halted",
    "edge is still answering",
)
STORE_ID = re.compile(r"\bstorm-\d{3}\b")
OWNER_CHANNELS = ("run-alert", "job-red", "watchdog", "after-run", "quarantine")


class Remote:
    def __init__(self, path: Path) -> None:
        self.path = path

    def show(self, sha: str, name: str) -> str | None:
        got = subprocess.run(
            ["git", "--git-dir", str(self.path), "show", f"{sha}:{name}"],
            capture_output=True,
            text=True,
            check=False,
        )
        return got.stdout if got.returncode == 0 else None

    def json(self, sha: str, name: str) -> Any:
        text = self.show(sha, name)
        return json.loads(text) if text else None

    def names(self, sha: str, folder: str) -> list[str]:
        got = subprocess.run(
            ["git", "--git-dir", str(self.path), "ls-tree", "-r", "--name-only", sha, folder],
            capture_output=True,
            text=True,
            check=False,
        )
        return got.stdout.split() if got.returncode == 0 else []


def load_truth(folder: Path, day: str, cache: dict[str, Any]) -> dict[str, Any]:
    if day not in cache:
        if len(cache) > 6:
            cache.pop(next(iter(cache)))
        with gzip.open(folder / f"{day}.json.gz", "rt", encoding="utf-8") as fh:
            raw = json.load(fh)
        for store in raw["stores"].values():
            store["by_vid"] = {r[0]: r for r in store["rows"]}
        cache[day] = raw
    return cache[day]  # type: ignore[no-any-return]


def shows(row: tuple[int, int, bool], real: list[Any] | None) -> bool:
    """Whether a public row (price, was price, in stock) is the truth's row."""
    return real is not None and row == (
        real[3],
        real[4] if real[4] > real[3] else 0,
        bool(real[5]),
    )


def across_midnight(
    rows: dict[int, tuple[int, int, bool]], then: dict[int, Any], after: dict[int, Any]
) -> dict[int, Any]:
    """The truth of a store read while the day changed: its first catalog pages showed the
    old day, its later ones the new. A public row is held against the day it shows, the old
    one when in doubt; an option that only one of the two days has is not owed, an option
    of both days is."""
    out: dict[int, Any] = {}
    for vid in set(then) | set(after):
        old, new = then.get(vid), after.get(vid)
        row = rows.get(vid)
        if row is None:
            if old is not None and new is not None:
                out[vid] = old
        elif old is not None and (new is None or shows(row, old) or not shows(row, new)):
            out[vid] = old
        elif new is not None:
            out[vid] = new
    return out


def snapshot_rows(text: str | None) -> dict[str, dict[int, tuple[int, int, bool]]]:
    out: dict[str, dict[int, tuple[int, int, bool]]] = defaultdict(dict)
    for r in csv.DictReader(io.StringIO(text or "")):
        price = int(r["price_cents"])
        was = int(r["compare_at_cents"]) if r["compare_at_cents"] else 0
        # A "was" price below the price is shown as it is: the monitor must not publish one.
        out[r["store_id"]][int(r["variant_id"])] = (
            price,
            was if was != price else 0,
            r["available"] == "true",
        )
    return out


def change_rows(text: str | None) -> dict[str, Counter[tuple[int, str]]]:
    out: dict[str, Counter[tuple[int, str]]] = defaultdict(Counter)
    for r in csv.DictReader(io.StringIO(text or "")):
        out[r["store_id"]][(int(r["variant_id"]), r["event"])] += 1
    return out


def true_events(
    before: dict[int, list[int]], after: dict[int, list[int]]
) -> Counter[tuple[int, str]]:
    """The change events between two true states of a store. A variant id that names
    another product is one option removed and one new, nothing else."""
    events: Counter[tuple[int, str]] = Counter()
    for vid, new in after.items():
        old = before.get(vid)
        if old is None:
            events[(vid, "new")] += 1
            continue
        if old[2] != new[2]:
            # The id names another product now: one option left, another arrived. A price,
            # sale or stock change between the two is no true event.
            events[(vid, "removed")] += 1
            events[(vid, "new")] += 1
            continue
        if new[3] != old[3]:
            events[(vid, "price_up" if new[3] > old[3] else "price_down")] += 1
        was_old, was_new = old[4] > old[3], new[4] > new[3]
        if was_new != was_old:
            events[(vid, "discount_start" if was_new else "discount_end")] += 1
        if new[5] != old[5]:
            events[(vid, "back_in_stock" if new[5] else "out_of_stock")] += 1
    for vid in before:
        if vid not in after:
            events[(vid, "removed")] += 1
    return events


def page_text(source: str) -> str:
    text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", source, flags=re.S)
    return html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", text)))


def number(text: str) -> int:
    return int(text.replace(",", ""))


def schedule_recount(runs: list[dict[str, Any]], first: date, last: date) -> dict[str, Any]:
    """Due slots (one a day at 06:17 UTC) against the public run log, by the rule the data
    dictionary states: on time = the slot's first run, published or held, started within
    2 hours; late = its first published run started later, the same UTC day; held = its
    only runs were held; missed = no run at all. A slot whose held run started on time
    and whose published run came later is both on time and late."""
    out: dict[str, Any] = {"slots": 0, "on_time": 0, "late": 0, "held": 0, "missed": 0}
    out["missed_days"], out["late_days"], out["held_days"] = [], [], []
    day = first
    while day <= last:
        slot = datetime(day.year, day.month, day.day, *SLOT)
        nxt = datetime(day.year, day.month, day.day) + timedelta(days=1)  # its UTC day ends
        mine = []
        for r in runs:
            started = datetime.strptime(str(r["started_at"]), "%Y-%m-%dT%H:%M:%SZ")
            if slot <= started < nxt and r.get("status") in (*GOOD, "held"):
                mine.append((started, str(r.get("status"))))
        good = [s for s, status in mine if status in GOOD]
        out["slots"] += 1
        window = slot + timedelta(hours=ON_TIME_H)
        if mine and min(s for s, _ in mine) <= window:
            out["on_time"] += 1
        if good and good[0] > window:
            out["late"] += 1
            out["late_days"].append(day.isoformat())
        if not good and mine:
            out["held"] += 1
            out["held_days"].append(day.isoformat())
        elif not good:
            out["missed"] += 1
            out["missed_days"].append(day.isoformat())
        day += timedelta(days=1)
    return out


def judge(storm: Path) -> dict[str, Any]:
    remote = Remote(storm / "remote.git")
    timeline = json.loads((storm / "timeline.json").read_text(encoding="utf-8"))
    signals = [
        json.loads(line)
        for line in (storm / "signals.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    pages = json.loads((storm / "pages.json").read_text(encoding="utf-8"))
    truth_cache: dict[str, Any] = {}
    first = date.fromisoformat(timeline[0]["date"])

    wrong: Counter[str] = Counter()  # kind -> rows or numbers
    wrong_store_days: dict[tuple[str, str], Counter[str]] = defaultdict(Counter)
    wrong_by_trouble: Counter[str] = Counter()
    totals_wrong: list[str] = []
    lost_days: list[str] = []
    held_days: list[str] = []  # lost days on which a run ended held by a check
    rightly_held: list[str] = []  # held whole on a day most stores lied
    late_days: list[str] = []
    thin_days: list[str] = []
    silent: list[str] = []
    silent_kinds: Counter[str] = Counter()
    needless: Counter[str] = Counter()
    needless_examples: dict[str, list[str]] = defaultdict(list)
    machine_lost = 0
    good_store_days = 0
    good_all = 0  # store-days of a store with no trouble, lost days included
    good_published = 0
    store_days = 0
    published_store_days = 0
    examples: dict[str, list[str]] = defaultdict(list)
    prev_pub: dict[str, str] = {}  # store -> the truth day of its last publication
    # (store, variant id) -> the truth day its public row shows, while the monitor keeps
    # the row as it was because the shop lists the option without a price (INC-021). The
    # run's detail file names these rows: they are held rows, compared again when read.
    kept_since: dict[tuple[str, int], str] = {}
    kept_rows = 0
    # (store, variant id) of options the shop listed for the first time with no price a
    # reader can take: the monitor has nothing to publish for them until one is shown.
    left_out: set[tuple[str, int]] = set()
    left_out_rows = 0
    # Stores read while the day changed: what their public rows are held against.
    mixed: dict[str, dict[int, Any]] = {}
    mixed_store_days = 0
    # Published from the catalog of the day before: what the store answered, not its day.
    day_old_days = 0
    day_old_values = 0
    day_old_examples: list[dict[str, Any]] = []
    # Stores published since they came on the list (or came back to it): the rows of any
    # other store are a starting point, not new products.
    in_stint: set[str] = set()
    stale_run: Counter[str] = Counter()
    told_ever: set[str] = set()
    recent: dict[str, list[tuple[int, list[str]]]] = defaultdict(list)
    prev_public: dict[str, dict[int, tuple[int, int, bool]]] = {}
    prev_log_names: set[str] = set()
    universe: set[str] = set()
    wrong_by_day: Counter[str] = Counter()
    # Which troubles met: on a store that was read that day, on one day of the machine,
    # and a store's trouble on a day of a machine trouble.
    met_planned: set[tuple[str, str]] = set()
    met_played: set[tuple[str, str]] = set()
    met_machine: set[tuple[str, str]] = set()
    met_cross: set[tuple[str, str]] = set()
    singles_played: set[str] = set()

    for index, entry in enumerate(timeline):
        day = entry["date"]
        head = entry["head"]
        truth = load_truth(storm / "truth", day, truth_cache)
        if not universe:
            universe = {sid for sid, s in truth["stores"].items() if s.get("listed")}
        nxt = (date.fromisoformat(day) + timedelta(days=1)).isoformat()
        said = [
            s
            for s in signals
            if s["at"][:10] == day or (s["at"][:10] == nxt and s["at"][11:13] < "06")
        ]
        owner_said = [s for s in said if s["channel"] in OWNER_CHANNELS]
        named = {m for s in owner_said for m in STORE_ID.findall(s["text"])}
        told_ever |= named
        run_log = [
            json.loads(line)
            for line in (remote.show(head, "data/runs.jsonl") or "").splitlines()
            if line.strip()
        ]
        today_runs = [r for r in run_log if str(r["started_at"])[:10] == day]
        published_runs = [r for r in today_runs if r.get("status") in GOOD]
        status = remote.json(head, "data/status.json") or {}
        feed = remote.json(head, "data/public/feed.json") or {}
        public = snapshot_rows(remote.show(head, "data/latest/snapshot.csv"))
        asked = {sid for r in entry["runs"] for sid in (r.get("reads") or {})}
        machine_today = sorted(entry["troubles"])
        met_machine.update(
            (a, b) for i, a in enumerate(machine_today) for b in machine_today[i + 1 :]
        )
        for sid, s in truth["stores"].items():
            if not s["troubles"]:
                continue
            recent[sid].append((index, s["troubles"]))
            mine_today = sorted(s["troubles"])
            pairs = {(a, b) for i, a in enumerate(mine_today) for b in mine_today[i + 1 :]}
            met_planned |= pairs
            if sid in asked:
                met_played |= pairs
                singles_played.update(mine_today)
                met_cross.update((m, t) for m in machine_today for t in mine_today)

        # -- the day itself -------------------------------------------------------------
        on_list = [s for s in truth["stores"].values() if s.get("listed")]
        lying = sum(1 for s in on_list if not s.get("honest"))
        held_today = any(r.get("status") == "held" for r in today_runs)
        if not published_runs and held_today and lying * 2 > len(on_list):
            # More than half of the stores did not show their truth: a day that is held
            # whole is the right answer, and the public was told "held".
            rightly_held.append(day)
        elif not published_runs:
            lost_days.append(day)
            if held_today:
                held_days.append(day)
        else:
            started = str(published_runs[0]["started_at"])[11:16]
            if started > f"{SLOT[0] + ON_TIME_H:02d}:{SLOT[1]:02d}":
                late_days.append(day)
            if len(published_runs[-1].get("published") or []) < MIN_STORES:
                thin_days.append(day)
        until = f"{nxt}T06:00:00Z"  # a run that crossed midnight shows up a little later
        dashboards = [p for p in pages if p["page"] == "dashboard" and p["at"] < until]
        sites = [p for p in pages if p["page"] == "site" and p["at"] < until]
        last = published_runs[-1] if published_runs else None
        stale_pages = []
        if last is not None:
            stamp = datetime.strptime(str(last["started_at"]), "%Y-%m-%dT%H:%M:%SZ")
            want = f"{stamp.day} {stamp:%b %Y}, {stamp:%H:%M} UTC"
            if not dashboards or want not in page_text(dashboards[-1]["html"]):
                stale_pages.append("the dashboard")
            if not sites or f'data-feed-at="{last["started_at"]}"' not in sites[-1]["html"]:
                stale_pages.append("the site")
        effect = []
        if not published_runs:
            effect.append("no published run")
        elif day in late_days:
            effect.append("late run")
        if day in thin_days:
            effect.append("under 150 stores")
        effect += [f"{p} kept old numbers" for p in stale_pages]
        if effect and not owner_said:
            silent.append(f"{day}: {', '.join(effect)}; the owner got nothing")
            silent_kinds["machine: " + effect[0]] += 1

        # -- totals: the feed, status.json, the README, the dashboard -----------------------
        rows_public = sum(len(v) for v in public.values())
        log_name = f"data/changes/{day[:4]}/{day}.csv"
        log = change_rows(remote.show(head, log_name))
        counted = Counter(
            event for per in log.values() for (_, event), n in per.items() for _ in range(n)
        )
        # The rows of a store not published since it came on the list: its starting point.
        starting = sum(
            n
            for sid, per in log.items()
            if sid not in in_stint
            for (_, event), n in per.items()
            if event == "new"
        )

        def total(what: str, got: Any, want: Any, day: str = day) -> None:
            if got is not None and got != want:
                totals_wrong.append(f"{day}: {what} says {got}, a recount gives {want}")
                wrong["total"] += 1

        last_record = run_log[-1] if run_log else {}
        if last is not None and last_record is last:
            total(
                "status.json last_run.rows_live",
                (status.get("last_run") or {}).get("rows_live"),
                rows_public,
            )
            shown = feed.get("last_run") or {}
            if shown.get("run_id") != last["run_id"]:
                total("feed last_run.run_id", shown.get("run_id"), last["run_id"])
            else:
                total("feed rows_live", shown.get("rows_live"), rows_public)
                total(
                    "feed stores_published", shown.get("stores_published"), len(last["published"])
                )
            daily = next((d for d in feed.get("daily") or [] if d.get("date") == day), None)
            if daily is None:
                if index:  # the first run is the starting point: no entry for it
                    total("feed daily entry", "none", "one")
            else:
                for event in EVENTS:
                    total(f"feed daily {event}", daily.get(event), counted.get(event, 0))
                total("feed daily baseline_rows", daily.get("baseline_rows"), starting)
            readme = remote.show(head, "README.md") or ""
            m = re.search(r"\*\*([\d,]+) prices live\*\*, (\d+) of (\d+) stores updated", readme)
            if m is None:
                total("README latest-run line", "none", "one")
            else:
                total("README prices live", number(m.group(1)), rows_public)
                total("README stores updated", int(m.group(2)), len(last["published"]))
            m = re.search(
                r"In the run of [^:]+: ([\d,]+) price drops?, ([\d,]+) price rises?, "
                r"([\d,]+) sales? started, ([\d,]+) sales? ended, ([\d,]+) items? sold out, "
                r"([\d,]+) items? back in stock, ([\d,]+) new product options?, "
                r"([\d,]+) product options? removed",
                readme,
            )
            if m is not None and len(published_runs) == 1 and len(today_runs) == 1:
                for event, got in zip(EVENTS, m.groups(), strict=True):
                    # A store's first rows are a starting point, not new product options.
                    shown_new = counted.get(event, 0) - (starting if event == "new" else 0)
                    total(f"README {event}", number(got), shown_new)
            if dashboards and "the dashboard" not in stale_pages:
                text = page_text(dashboards[-1]["html"])
                m = re.search(r"Prices live ([\d,]+)", text)
                if m is not None:
                    total("dashboard prices live", number(m.group(1)), rows_public)
                m = re.search(r"(\d+) of (\d+) stores published", text)
                if m is not None:
                    total("dashboard stores published", int(m.group(1)), len(last["published"]))
        recount = schedule_recount(run_log, first, date.fromisoformat(day))
        schedule = status.get("schedule") or {}
        if run_log and str(run_log[-1]["started_at"])[:10] == day:
            for key in ("slots", "on_time", "late", "missed"):
                total(f"status.json schedule.{key}", schedule.get(key), recount[key])

        # -- store by store ------------------------------------------------------------------
        published = set(last["published"]) if last is not None else set()
        universe |= published
        not_updated = {
            str(s.get("store_id")): str(s.get("reason") or "")
            for s in (last.get("stores_not_updated") or [] if last is not None else [])
        }
        reads: dict[str, str] = {}
        crossed = False
        for run in entry["runs"]:
            if last is not None and run.get("run_at") == last["started_at"]:
                reads = run.get("reads") or {}
                crossed = str(run.get("ended") or "")[:10] > str(run.get("run_at"))[:10]
        after_truth: dict[str, Any] = {}
        if crossed and (storm / "truth" / f"{nxt}.json.gz").exists():
            after_truth = load_truth(storm / "truth", nxt, truth_cache)["stores"]
        moved = set((remote.json(head, "data/moved.json") or {}).get("stores") or {})
        lineup = remote.json(head, "data/lineup.json") or {}
        benched = {str(b.get("id")) for b in lineup.get("benched") or []}
        public_events = log if last is not None else {}
        detail = (
            remote.json(head, f"data/{last['detail']}") if last and last.get("detail") else None
        ) or {}
        kept_by_store = {
            str(s.get("store_id")): {int(v) for v in (s.get("rows_kept") or {})}
            for s in detail.get("stores") or []
        }
        for sid in sorted(universe):
            store_days += 1
            read_day = reads.get(sid, day)
            mine = load_truth(storm / "truth", read_day, truth_cache)["stores"].get(sid)
            today = truth["stores"].get(sid) or {}
            if mine is None:
                continue
            honest = bool(today.get("honest")) and bool(mine.get("honest"))
            if honest and last is not None:
                good_store_days += 1
            good_all += int(honest)
            good_published += int(honest and sid in published)
            if sid in published:
                published_store_days += 1
                stale_run[sid] = 0
                rows = public.get(sid, {})
                by_vid = mine["by_vid"]
                if read_day == day and sid in after_truth:
                    by_vid = across_midnight(rows, by_vid, after_truth[sid]["by_vid"])
                    if by_vid != mine["by_vid"]:
                        mixed_store_days += 1
                kept_today = {v for v in kept_by_store.get(sid, set()) if v in rows}
                kept_rows += len(kept_today)
                found: Counter[str] = Counter()
                for vid, (price, was, available) in rows.items():
                    if vid in kept_today:
                        continue  # held as it was, and the run record says so
                    real = by_vid.get(vid)
                    if real is None:
                        kind = mine["not_products"].get(str(vid))
                        found["ghost row (not a product)" if kind else "ghost row"] += 1
                        continue
                    if price != real[3]:
                        found["price"] += 1
                    elif mine.get("usd") is False:
                        # The same number, but the shop's prices are not US dollars today.
                        found["price in another currency"] += 1
                    if was != (real[4] if real[4] > real[3] else 0):
                        found["was price"] += 1
                    if available != bool(real[5]):
                        found["stock"] += 1
                if read_day < day and today.get("by_vid") is not None:
                    # The store served the catalog of the day before and the monitor
                    # published it as today's read: every value that is not today's.
                    now_true = today["by_vid"]
                    behind = sum(
                        1
                        for vid, (price, was, available) in rows.items()
                        if vid not in kept_today
                        and (
                            (real := now_true.get(vid)) is None
                            or price != real[3]
                            or was != (real[4] if real[4] > real[3] else 0)
                            or available != bool(real[5])
                        )
                    ) + sum(1 for vid in now_true if vid not in rows)
                    day_old_days += 1
                    day_old_values += behind
                    if behind and len(day_old_examples) < 40:
                        day_old_examples.append({"day": day, "store": sid, "values": behind})
                no_price = set(mine.get("no_price") or [])
                before_rows = prev_public.get(sid) or {}
                left_today = {
                    vid
                    for vid in by_vid
                    if vid not in rows
                    and vid in no_price
                    and (vid not in before_rows or (sid, vid) in left_out)
                }
                left_out_rows += len(left_today)
                missing_rows = sum(1 for vid in by_vid if vid not in rows and vid not in left_today)
                if missing_rows:
                    found["row missing"] += missing_rows
                before_day = prev_pub.get(sid)
                had_rows = bool(prev_public.get(sid))
                if before_day is not None and had_rows:
                    before = load_truth(storm / "truth", before_day, truth_cache)["stores"][sid]
                    # A kept row is compared with the day it shows, once it is read again.
                    was_then = dict(mixed.pop(sid, None) or before["by_vid"])
                    now = dict(by_vid)
                    for vid in {v for (s_, v) in kept_since if s_ == sid} | kept_today:
                        shown_day = kept_since.get((sid, vid), before_day)
                        shown = load_truth(storm / "truth", shown_day, truth_cache)["stores"][sid][
                            "by_vid"
                        ].get(vid)
                        if shown is None:
                            was_then.pop(vid, None)
                        else:
                            was_then[vid] = shown
                        if vid in kept_today and shown is not None:
                            now[vid] = shown
                    # An option left out so far is new on the day its price is shown.
                    for vid in left_today:
                        now.pop(vid, None)
                        was_then.pop(vid, None)
                    for s_, vid in left_out:
                        if s_ == sid and vid in rows:
                            was_then.pop(vid, None)
                    expected = true_events(was_then, now)
                    got = public_events.get(sid, Counter())
                    for seen, n in got.items():
                        if n > expected.get(seen, 0):
                            found["event that did not happen"] += n - expected.get(seen, 0)
                    for due, n in expected.items():
                        if got.get(due, 0) < n:
                            found["event missing"] += n - got.get(due, 0)
                for vid in kept_today:
                    kept_since.setdefault((sid, vid), before_day or read_day)
                for gone in [k for k in kept_since if k[0] == sid and k[1] not in kept_today]:
                    del kept_since[gone]
                left_out -= {k for k in left_out if k[0] == sid}
                left_out |= {(sid, vid) for vid in left_today}
                in_stint.add(sid)
                prev_pub[sid] = read_day
                mixed.pop(sid, None)
                if by_vid is not mine["by_vid"]:
                    mixed[sid] = by_vid
                if found:
                    for kind, n in found.items():
                        wrong[kind] += n
                    wrong_store_days[(day, sid)] = found
                    wrong_by_day[day] += 1
                    now_troubles = today.get("troubles") or mine.get("troubles") or []
                    if not now_troubles:
                        back = [t for i, t in recent[sid] if index - i <= 7]
                        now_troubles = [f"after {x}" for x in (back[-1] if back else ["nothing"])]
                    wrong_by_trouble[" + ".join(sorted(now_troubles))] += 1
                    if len(examples["wrong"]) < 400:
                        examples["wrong"].append(
                            f"{day} {sid} {dict(found)} [{', '.join(now_troubles)}]"
                        )
                    if sid not in named:
                        silent_kinds["wrong number, the owner got nothing"] += 1
                continue
            if last is None:
                continue
            # Not published on a day with a published run.
            stale_run[sid] += 1
            reason = not_updated.get(sid, "")
            where = (
                "moved"
                if sid in moved
                else "benched"
                if sid in benched
                else "not on the list"
                if not reason
                else ""
            )
            if where:
                in_stint.discard(sid)  # off the list: it starts again when it is back
            disclosed = bool(reason) or bool(where)
            if not disclosed and sid not in named:
                silent.append(f"{day}: {sid} was not updated and nothing says so")
                silent_kinds["store not updated, said nowhere"] += 1
            if stale_run[sid] == 3 and sid not in told_ever:
                silent.append(f"{day}: {sid} not updated three days running, the owner got nothing")
                silent_kinds["store stale three days, the owner got nothing"] += 1
            if honest:
                if any(word in reason for word in MACHINE_REASONS):
                    machine_lost += 1
                    continue
                label = where or re.sub(r"\d+", "N", reason)[:70]
                needless[label] += 1
                if len(needless_examples[label]) < 4:
                    after = [t for i, t in recent[sid] if index - i <= 14]
                    needless_examples[label].append(
                        f"{day} {sid} (after {', '.join(after[-1]) if after else 'no trouble'})"
                    )
        # What the public saw before the next day: the snapshot of this head, also when no
        # run published (a held run still takes a moved store's rows out of the live data).
        prev_public = public
        prev_log_names.add(log_name)

    episodes_path = storm / "episodes.json"
    episodes = (
        json.loads(episodes_path.read_text(encoding="utf-8")) if episodes_path.exists() else {}
    )
    final = timeline[-1]
    final_status = remote.json(final["head"], "data/status.json") or {}
    final_runs = [
        json.loads(line)
        for line in (remote.show(final["head"], "data/runs.jsonl") or "").splitlines()
        if line.strip()
    ]
    recount = schedule_recount(final_runs, first, date.fromisoformat(final["date"]))
    wrong_rows = sum(n for kind, n in wrong.items() if kind not in ("total", "row missing"))
    held = sum(needless.values())
    return {
        "days": len(timeline),
        "store_days": store_days,
        "published_store_days": published_store_days,
        "good_store_days": good_store_days,
        "good_all": good_all,
        "good_published": good_published,
        "wrong": {
            "store_days": len(wrong_store_days),
            "numbers": wrong_rows,
            "rows_missing": wrong.get("row missing", 0),
            "totals": wrong.get("total", 0),
            "by_kind": dict(wrong.most_common()),
            "by_day": dict(sorted(wrong_by_day.items())),
            "untold": silent_kinds.get("wrong number, the owner got nothing", 0),
            "by_trouble": dict(wrong_by_trouble.most_common(40)),
            "examples": examples["wrong"],
            "totals_examples": totals_wrong[:40],
        },
        "read_across_midnight": mixed_store_days,
        "day_old": {
            "store_days": day_old_days,
            "values": day_old_values,
            "examples": day_old_examples,
        },
        "kept_rows": kept_rows,
        "left_out_rows": left_out_rows,
        "lost_days": lost_days,
        "rightly_held_days": rightly_held,
        "held_days": [d for d in lost_days if d in held_days],
        "late_days": late_days,
        "thin_days": thin_days,
        "silent": {"count": len(silent), "by_kind": dict(silent_kinds), "examples": silent[:60]},
        "needless": {
            "store_days": held,
            "share_of_good": round(held / good_store_days, 4) if good_store_days else 0.0,
            "by_reason": dict(needless.most_common()),
            "examples": dict(needless_examples),
            "lost_to_the_machine": machine_lost,
        },
        "schedule": {
            "recount": recount,
            "status_json": {
                k: (final_status.get("schedule") or {}).get(k) for k in recount if k[-4:] != "days"
            },
            "missed_runs_claim": final_status.get("missed_runs"),
        },
        "signals": dict(Counter(s["channel"] for s in signals)),
        "met": {
            "store_troubles_played": len(singles_played),
            "store_troubles": sorted(singles_played),
            "machine_troubles": sorted({t for e in timeline for t in e["troubles"]}),
            "store_pairs_in_the_truth": len(met_planned),
            "store_pairs_on_a_store_that_was_read": len(met_played),
            "store_pairs_never_read": sorted(" + ".join(p) for p in met_planned - met_played),
            "machine_pairs": len(met_machine),
            "machine_with_store": len(met_cross),
            "episodes_played_on_another_store": len(episodes.get("moved") or []),
            "episodes_not_played": len(episodes.get("not_played") or []),
        },
        "dataset": dataset_check(storm, remote, timeline),
    }


def dataset_check(storm: Path, remote: Remote, timeline: list[dict[str, Any]]) -> dict[str, Any]:
    """The monthly dataset releases the storm asked for: built or not, and the row counts
    of a built one against the change logs and the month's last snapshot in the remote."""
    path = storm / "datasets.json"
    asked = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    out: dict[str, Any] = {"asked": len(asked), "built": 0, "not_built": [], "wrong": []}
    for entry in asked:
        release = entry.get("release")
        if entry.get("code") != 0:
            out["not_built"].append(f"{entry['on']}: {str(entry.get('said'))[:160]}")
            continue
        out["built"] += 1
        if not release:
            continue  # built, and the storm kept no word of its counts
        month = str(release["release"])
        rows = release.get("rows") or {}
        left_out = int((release.get("snapshot") or {}).get("rows_left_out") or 0)
        last = [t for t in timeline if t["date"][:7] <= month]
        if not last:
            continue
        head = last[-1]["head"]
        names = [
            n
            for n in remote.names(head, "data/changes")
            if n.endswith(".csv") and n.rsplit("/", 1)[-1][:7] <= month
        ]
        events = sum(
            sum(n for per in change_rows(remote.show(head, name)).values() for n in per.values())
            for name in names
        )
        if rows.get("changes") != events:
            out["wrong"].append(
                f"{month}: the release says {rows.get('changes')} change events, "
                f"the logs hold {events}"
            )
        public = snapshot_rows(remote.show(head, "data/latest/snapshot.csv"))
        live = sum(len(v) for v in public.values())
        if int(rows.get("snapshot") or 0) + left_out != live:
            out["wrong"].append(
                f"{month}: the release holds {rows.get('snapshot')} snapshot rows and left out "
                f"{left_out}, the month's last snapshot has {live}"
            )
    return out


def table(report: dict[str, Any], title: str) -> str:
    w, n, s = report["wrong"], report["needless"], report["silent"]
    d, m = report["dataset"], report["met"]
    lines = [
        f"### {title}",
        "",
        f"{report['days']} days, {report['store_days']:,} store-days, "
        f"{report['published_store_days']:,} of them published. A store had no trouble of its "
        f"own on {report.get('good_all', 0):,} store-days; "
        f"{report.get('good_published', 0):,} of those were published.",
        "",
        "| What | Count |",
        "| --- | --- |",
        f"| Wrong number public: store-days with a wrong row or event | {w['store_days']:,} |",
        f"| - wrong values and events in them | {w['numbers']:,} |",
        f"| - rows missing from a published store | {w['rows_missing']:,} |",
        f"| - rows kept at their last good value, said in the run record (not counted "
        f"wrong) | {report.get('kept_rows', 0):,} |",
        f"| - new options the shop listed without a price, left out until one is shown (not "
        f"counted wrong) | {report.get('left_out_rows', 0):,} |",
        f"| - store-days read while the day changed, each row held against the day it shows "
        f"(not counted wrong) | {report.get('read_across_midnight', 0):,} |",
        f"| - store-days published from a catalog the store served a day old, as today's read "
        f"(counted apart) | {report.get('day_old', {}).get('store_days', 0):,} |",
        f"| - values in them that were not the day's | "
        f"{report.get('day_old', {}).get('values', 0):,} |",
        f"| - wrong totals (feed, status.json, README, dashboard) | {w['totals']:,} |",
        f"| - wrong store-days with no word to the owner | {w['untold']:,} |",
        f"| - monthly dataset: wrong row counts | {len(d['wrong'])} |",
        f"| Day lost (no published run) | {len(report['lost_days'])} |",
        f"| - of them held whole by a check | {len(report.get('held_days', []))} |",
        f"| - days held whole on which most stores did not show their truth (not counted "
        f"lost) | {len(report.get('rightly_held_days', []))} |",
        f"| - days published late (after 08:17 UTC) | {len(report['late_days'])} |",
        f"| - days published with under 150 stores | {len(report['thin_days'])} |",
        f"| - monthly dataset releases not built | {len(d['not_built'])} of {d['asked']} |",
        f"| Trouble nobody was told about | {s['count']:,} |",
        f"| Good store held without need (store-days) | {n['store_days']:,} "
        f"({n['share_of_good']:.1%} of {report['good_store_days']:,} good store-days) |",
        f"| - good store-days lost to the machine (shard, runner) | {n['lost_to_the_machine']:,} |",
        "",
        f"Troubles that met: {m['store_troubles_played']} store troubles played on a store "
        f"that was read; {m['store_pairs_on_a_store_that_was_read']} of "
        f"{m['store_pairs_in_the_truth']} pairs of store troubles met on a store that was "
        f"read that day; {m['machine_pairs']} pairs of machine troubles shared a day; "
        f"{m['machine_with_store']} meetings of a machine trouble with a store trouble. "
        f"{m['episodes_played_on_another_store']} episodes were played on another store than "
        f"planned (theirs was off the list), {m['episodes_not_played']} found no store.",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("--storm", type=Path, required=True)
    p.add_argument("--json", type=Path)
    p.add_argument("--md", type=Path)
    p.add_argument("--title", default="The storm")
    a = p.parse_args(argv)
    report = judge(a.storm)
    if a.json:
        a.json.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    text = table(report, a.title)
    if a.md:
        a.md.write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
