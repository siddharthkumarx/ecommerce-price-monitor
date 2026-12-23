"""Switch each guard off in turn, in a copy of the code: the storm must notice.

    uv run python -m tests.storm.guards_off --out DIR [--only NAME ...] [--jobs 3]
        [--keep] [--sixty]

For every guard below: a copy of this checkout with one edit that switches the guard off,
the 14 days of ``tests/test_storm_replay.py`` played on the copy, and the judge's verdict
beside the verdict on the code as it is. A guard is noticed when the judge finds a wrong
number, a value a day behind, a lost day, a silent trouble or a missing dataset that the
whole code does not have.

Some guards stand behind another one: with the first in place, the second never has to
act. Such a guard names the one in front of it (``behind``); the storm is then played with
the front guard off, and again with both off, and the guard is noticed when the second
play is worse than the first. A guard nobody notices either way has no day in the 14, and
``note`` says why.

The copies are made once, from the checkout as it is when the program starts, and live
under ``--out``. Nothing here touches this checkout.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Edit:
    path: str
    old: str
    new: str
    after: str = ""  # the edit is the first ``old`` after this text


@dataclass(frozen=True)
class Guard:
    name: str
    what: str  # what the guard is there for, in plain words
    edits: tuple[Edit, ...] = field(default_factory=tuple)
    behind: tuple[str, ...] = ()  # the guards in front of it
    note: str = ""  # why its loss cannot show in a public number


def _g(name: str, what: str, *edits: Edit, behind: tuple[str, ...] = (), note: str = "") -> Guard:
    return Guard(name, what, tuple(edits), behind, note)


GUARD = "src/pricemon/guard.py"
FETCH = "src/pricemon/fetch.py"
RUN = "src/pricemon/run.py"

GUARDS: tuple[Guard, ...] = (
    _g(
        "currency-store",
        "a store whose product page shows another currency is held (D-006)",
        Edit(
            GUARD,
            "    result = GuardResult(read=len(set(current) | set(non_usd)))\n",
            "    non_usd = {}\n    result = GuardResult(read=len(set(current)))\n",
        ),
    ),
    _g(
        "currency-run",
        "two stores in another currency: every store without a page of this run is held (D-087)",
        Edit(GUARD, "    if len(non_usd) >= CURRENCY_RUN_STORES:\n", "    if False:\n"),
    ),
    _g(
        "page-converted",
        "a product page converted to another currency proves nothing (INC-017)",
        Edit(
            FETCH, "    if any(converted_mismatch(w) for w in out.witnesses):\n", "    if False:\n"
        ),
        note="without it the store is held just the same, for the other currency its page "
        "shows (D-006); it decides what the proof memory keeps, not what is public",
    ),
    _g(
        "catalog-for-another-visitor",
        "a catalog whose prices moved away from its product page is held (INC-019)",
        Edit(FETCH, "    if moved_away(out, plan):\n", "    if False:\n"),
        behind=("was-prices-moved-along",),
        note='since INC-034 the second check holds the same catalog when it has three "was" prices',
    ),
    _g(
        "was-prices-moved-along",
        'a catalog whose prices and "was" prices moved by one factor, with no page that '
        "shows them, is held (INC-034)",
        Edit(FETCH, "    if rescaled(out, plan):\n", "    if False:\n"),
        behind=("catalog-for-another-visitor",),
        note="in the 14 days the store's page shows a price, so the first check holds it; "
        "the case of a page without a price is tests/test_inc034_price_list_in_other_money.py",
    ),
    _g(
        "change-signal",
        "prices that move together send the reader to the product page (D-060, INC-026)",
        Edit(
            FETCH,
            "    if matched >= SHIFT_MIN:\n        return moved >= SHIFT_SHARE * matched\n"
            "    return matched > 0 and moved == matched\n",
            "    return False\n",
        ),
    ),
    _g(
        "weekly-page-read",
        "every store's product page is read once a week (D-060)",
        Edit(
            "src/pricemon/currency.py",
            "        if proof.day < last_slot_day(store_id, day):\n",
            "        if False:\n",
        ),
    ),
    _g(
        "prove-all-after-a-doubt",
        "after a page that did not prove dollars, every store's page is read (INC-024)",
        Edit("src/pricemon/currency.py", "DOUBT_DAYS = 3\n", "DOUBT_DAYS = -1\n"),
    ),
    _g(
        "rejects",
        "a store with more than 2 in 100 rows rejected is held",
        Edit(
            GUARD, "        if seen and n_rejected / seen > REJECT_SHARE:\n", "        if False:\n"
        ),
        behind=("kept-rows",),
    ),
    _g(
        "rows-drop",
        "a store whose rows fall by more than a fifth is held",
        Edit(GUARD, "STORE_ROWS_DROP = 0.20\n", "STORE_ROWS_DROP = 1.01\n"),
    ),
    _g(
        "rows-rise",
        "a store whose rows rise by more than a fifth is held until backed (D-084)",
        Edit(GUARD, "STORE_ROWS_RISE = 0.20\n", "STORE_ROWS_RISE = 1e9\n"),
        behind=("rise-checks-a-new-product",),
    ),
    _g(
        "rise-checks-a-new-product",
        "a catalog that rose has one of its new products checked against its own .js (D-084)",
        Edit(
            "src/pricemon/fetch.py",
            "        if rows > len(prev) * (1 + RISE_SHARE):\n",
            "        if False:\n",
        ),
        behind=("rows-rise",),
    ),
    _g(
        "identity",
        "a store whose option ids are mostly new is held",
        Edit(GUARD, "        if identity is not None:\n", "        if False:\n"),
        behind=("moved-by-ids",),
    ),
    _g(
        "price-factor",
        "a store whose prices moved by more than 5 times is held",
        Edit(GUARD, "STORE_SUSPICIOUS_SHARE = 0.20\n", "STORE_SUSPICIOUS_SHARE = 2.0\n"),
        Edit(GUARD, "SMALL_SUSPICIOUS_SHARE = 0.5\n", "SMALL_SUSPICIOUS_SHARE = 2.0\n"),
    ),
    _g(
        "price-factor-small-store",
        "the same for a store with under 10 matched prices (INC-026, INC-031)",
        Edit(GUARD, "SMALL_SUSPICIOUS_SHARE = 0.5\n", "SMALL_SUSPICIOUS_SHARE = 2.0\n"),
        Edit(GUARD, "SMALL_SUSPICIOUS_ROWS = 2\n", "SMALL_SUSPICIOUS_ROWS = 10**9\n"),
    ),
    _g(
        "many-stores-held",
        "many stores held at once hold the run (store_holds:run)",
        Edit(
            GUARD,
            "    if len(held) >= STORE_HOLDS_RUN_MIN and len(held) > STORE_HOLDS_RUN_SHARE * "
            "len(current):\n",
            "    if False:\n",
        ),
    ),
    _g(
        "run-rows-drop",
        "the run's rows falling by a fifth hold the run (rows_drop:run)",
        Edit(GUARD, "    if before and now < before * (1 - RUN_ROWS_DROP):\n", "    if False:\n"),
        behind=("rows-drop",),
        note="at a second read of such a day each store's shrink is a repeat and accepted, "
        "and this check is the one that holds the run "
        "(tests/test_models_normalize_guard.py)",
    ),
    _g(
        "run-price-factor",
        "many prices of the run moving by a factor hold it (suspicious:run)",
        Edit(
            GUARD,
            "        if suspicious / matched > RUN_SUSPICIOUS_SHARE:\n",
            "        if False:\n",
        ),
        behind=("price-factor",),
    ),
    _g(
        "run-mass-change",
        "nearly every price changing without a sale holds the run (mass_change:run)",
        Edit(
            GUARD, "        if unexplained / matched > MASS_CHANGE_SHARE:\n", "        if False:\n"
        ),
        behind=("change-signal",),
    ),
    _g(
        "second-source",
        "a catalog that disagrees with the product's own .js blocks the store (D-019)",
        Edit(
            FETCH,
            '    if bad:\n        out.status, out.reason = "mismatch"',
            '    if False:\n        out.status, out.reason = "mismatch"',
        ),
    ),
    _g(
        "reused-id",
        "a variant id that names another product is a removal and a new option (INC-020)",
        Edit(
            "src/pricemon/history.py",
            "        if old is not None and new is not None and other_product(old, new):\n",
            "        if False:\n",
        ),
    ),
    _g(
        "kept-rows",
        "an option listed without a price keeps its last good row (INC-021)",
        Edit(
            RUN,
            "        if held\n        else kept_rows(",
            "        if True\n        else kept_rows(",
        ),
    ),
    _g(
        "trade-only",
        "products sold only to trade customers stay out (D-083)",
        Edit(
            "src/pricemon/addons.py", "        if trade.product_reason(p):\n", "        if False:\n"
        ),
    ),
    _g(
        "add-ons",
        "add-ons, fees and test listings stay out (D-091)",
        Edit(
            "src/pricemon/addons.py", "        elif product_reason(p):\n", "        elif False:\n"
        ),
    ),
    _g(
        "moved-by-ids",
        "a store none of whose options the data knows is marked as moved (D-082)",
        Edit(
            "src/pricemon/moved.py",
            "        if now and not (now & held_ids):\n",
            "        if False:\n",
        ),
        behind=("identity",),
    ),
    _g(
        "cleared-store-waits",
        "a store cleared after a move stays a fresh start until it is published (INC-025)",
        Edit(RUN, "if held or sid not in published]\n", "if held]\n"),
    ),
    _g(
        "freshness",
        "no row older than its store's last read stays live (D-082)",
        Edit(
            RUN,
            "        stale_rows = unconfirmed(result.open_versions, seen, retired | gone)\n",
            "        stale_rows = []\n",
        ),
        note="a second look after the merge: it stops the run when a row older than its "
        "store's last read stayed live, which the merge itself never left in the 14 days",
    ),
    _g(
        "stale-compare-at",
        "an old price below the price is not a sale (normalize)",
        Edit(
            "src/pricemon/normalize.py",
            "            if compare_at is not None and price is not None and compare_at < price:\n",
            "            if False:\n",
        ),
        note="without it such a row fails the row model's own rule (a 'was' price is never "
        "below the price), the store has too many rejected rows and is held: its loss shows "
        "as good stores held, not as a wrong number",
    ),
    _g(
        "challenge-page",
        "a challenge or block page stops the store for the run (polite)",
        Edit(
            "src/pricemon/polite.py",
            "    for marker, reason in _CHALLENGE_MARKERS:\n        if marker in lowered:\n",
            "    for marker, reason in _CHALLENGE_MARKERS:\n        if False:\n",
        ),
        note="a rule of manners, not of numbers: without it the store still fails as "
        "'not a catalog', after more requests to a shop that asked us to stop",
    ),
    _g(
        "day-old-answer",
        "a catalog answer that says it is a day old is not read today (INC-028)",
        Edit(
            FETCH,
            "        if age is not None and age >= STALE_ANSWER_S:\n",
            "        if False:\n",
        ),
    ),
    _g(
        "whole-run",
        "a run that crashed leaves none of its files behind (INC-018, daily.yml)",
        Edit(
            ".github/workflows/daily.yml",
            "        run: |\n",
            "        run: |\n          exit 0\n",
            after="        id: whole\n",
        ),
    ),
    _g(
        "back-on-the-list",
        "only days on the list count towards quarantine (INC-027)",
        Edit(
            "src/pricemon/health.py",
            '        if r.get("status") in GOOD_STATUSES and '
            'isinstance(r.get("published"), list):\n',
            "        if False:\n",
        ),
        note="a store has to be off the list for two weeks before it comes back, which 14 "
        "days cannot hold. The 60 days at one eighth of the size (--sixty) show its loss: "
        "store-days published 4,356 -> 3,479, good store-days held without need 4,518 -> "
        "5,716",
    ),
    _g(
        "bench-return",
        "a store taken off the list keeps the date of its Terms reading (INC-022)",
        Edit(
            "src/pricemon/lineup.py",
            '    return g.get("terms") == "no_ban" and (today - checked).days <= JOIN_TERMS_DAYS\n',
            "    return False\n",
        ),
    ),
    _g(
        "watchdog",
        "a slot nobody started is started by the watchdog (INC-007)",
        Edit(
            "src/pricemon/schedule.py",
            '        "covered": "true" if covering or slot is None else "false",\n',
            '        "covered": "true",\n',
        ),
    ),
    _g(
        "retry",
        "a held or half run is run once more the same day (D-087)",
        Edit(
            "src/pricemon/schedule.py",
            "    slot = dispatch_slot(slot)\n    if not slot:\n"
            '        return out(False, "not a slot run: no retry")\n',
            "    slot = dispatch_slot(slot)\n    if True:\n"
            '        return out(False, "not a slot run: no retry")\n',
        ),
    ),
    _g(
        "alert",
        "a failed, held or thin run raises an alert (alert.needs_alert)",
        Edit(
            "src/pricemon/alert.py",
            "    if code in (None, 1, 3) or record is None:\n        return True\n",
            "    return False\n",
        ),
    ),
)


def copy_code(target: Path) -> None:
    """The tracked and the new files of this checkout, without its data."""
    listed = subprocess.run(
        ["git", "ls-files", "-co", "--exclude-standard"],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.splitlines()
    for name in listed:
        if name.startswith(("data/", "docs/reviews/", "tests/")):
            continue
        source = REPO / name
        if not source.is_file():
            continue
        dest = target / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, dest)


def apply(target: Path, guard: Guard) -> None:
    for edit in guard.edits:
        path = target / edit.path
        text = path.read_text(encoding="utf-8")
        start = text.index(edit.after) if edit.after else 0
        if not edit.after and text.count(edit.old) != 1:
            raise LookupError(f"{guard.name}: {edit.path} has {text.count(edit.old)} of its line")
        at = text.index(edit.old, start)
        path.write_text(text[:at] + edit.new + text[at + len(edit.old) :], encoding="utf-8")


KEEP = False  # --keep: the played days and the changed copy stay, to look into
# What is played: the 14 days of the suite, or with --sixty the 60 days at one eighth of
# the stores' size, for a guard whose trouble needs more than two weeks.
DAYS_PLAYED = ["--replay", "--scale", "40"]


def play(out: Path, off: tuple[Guard, ...]) -> dict[str, Any]:
    """The 14 days on a copy of ``out/base`` with these guards switched off."""
    name = "+".join(g.name for g in off) or "whole"
    code = out / name / "code"
    storm = out / name / "storm"
    if (out / name).exists():
        shutil.rmtree(out / name)
    shutil.copytree(out / "base", code)
    for guard in off:
        apply(code, guard)
    env = os.environ | {
        "PYTHONHASHSEED": "0",
        "STORM_CODE": str(code),
        "PYTHONPATH": str(code / "src"),
    }
    played = subprocess.run(
        [sys.executable, "-m", "tests.storm", *DAYS_PLAYED, "--out", str(storm)],
        cwd=REPO,
        env=env,
        capture_output=True,
        text=True,
    )
    result: dict[str, Any] = {"off": name, "crashed": ""}
    if played.returncode != 0:
        result["crashed"] = (played.stderr or played.stdout).strip().splitlines()[-1][:200]
        return result
    report = out / name / "report.json"
    subprocess.run(
        [
            sys.executable,
            str(REPO / "tests" / "storm" / "judge.py"),
            "--storm",
            str(storm),
            "--json",
            str(report),
            "--md",
            str(out / name / "report.md"),
            "--title",
            name,
        ],
        cwd=REPO,
        check=True,
        capture_output=True,
    )
    r = json.loads(report.read_text(encoding="utf-8"))
    result |= {
        "wrong_store_days": r["wrong"]["store_days"],
        "wrong_by_day": r["wrong"]["by_day"],
        "wrong_values": r["wrong"]["numbers"],
        "wrong_totals": r["wrong"]["totals"],
        "values_a_day_behind": r["day_old"]["values"],
        "lost_days": len(r["lost_days"]),
        "silent": r["silent"]["count"],
        "dataset_not_built": len(r["dataset"]["not_built"]) + len(r["dataset"]["wrong"]),
        "late_days": len(r["late_days"]),
        "needless": r["needless"]["store_days"],
        "published": r["published_store_days"],
    }
    if not KEEP:
        shutil.rmtree(storm, ignore_errors=True)  # the report stays, the played days go
        shutil.rmtree(code, ignore_errors=True)
    return result


NOTICED = (
    "wrong_store_days",
    "wrong_totals",
    "values_a_day_behind",
    "lost_days",
    "silent",
    "dataset_not_built",
)


def noticed(before: dict[str, Any], after: dict[str, Any]) -> list[str]:
    """What the judge's table shows of a guard's loss. The storm plays the same days every
    time, so any difference is the guard's. A loss that moves a wrong store-day to another
    day, or shows only as fewer store-days published and more good stores held without
    need, is said as that."""
    if after.get("crashed"):
        return ["the storm stopped: " + str(after["crashed"])]
    seen = [
        f"{k.replace('_', ' ')} {before[k]} -> {after[k]}" for k in NOTICED if after[k] > before[k]
    ]
    if not seen:
        # The same count on other days: a store-day that was right is wrong now.
        was, now = before["wrong_by_day"], after["wrong_by_day"]
        seen = [
            f"wrong store-days on {day}: {was.get(day, 0)} -> {n}"
            for day, n in sorted(now.items())
            if n > was.get(day, 0)
        ]
    if not seen and (
        after["needless"] > before["needless"] or after["published"] < before["published"]
    ):
        seen = [
            f"no wrong number: store-days published {before['published']} -> "
            f"{after['published']}, good store-days held without need {before['needless']} -> "
            f"{after['needless']}"
        ]
    return seen


def table(rows: list[dict[str, Any]]) -> str:
    lines = [
        "| Guard switched off | What it is there for | What the 14 days showed |",
        "| --- | --- | --- |",
    ]
    for r in rows:
        if r["alone"]:
            shown = "; ".join(r["alone"])
        elif r["behind"]:
            shown = f"behind `{'`, `'.join(r['front'])}`: with both off, " + "; ".join(r["behind"])
        else:
            a, b = r["base"], r["off"]
            shown = (
                f"**not noticed** (store-days published {a['published']} -> {b['published']}, "
                f"held without need {a['needless']} -> {b['needless']})"
            )
        if r["note"]:
            shown += ": " + r["note"]
        lines.append(f"| `{r['guard']}` | {r['what']} | {shown} |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--only", nargs="*", default=[])
    p.add_argument("--jobs", type=int, default=3)
    p.add_argument("--keep", action="store_true", help="keep the played days of every copy")
    p.add_argument("--sixty", action="store_true", help="play the 60 days, not the 14")
    a = p.parse_args(argv)
    global KEEP, DAYS_PLAYED
    KEEP = a.keep
    if a.sixty:
        DAYS_PLAYED = ["--days", "60", "--scale", "8"]
    a.out.mkdir(parents=True, exist_ok=True)
    if (a.out / "base").exists():
        shutil.rmtree(a.out / "base")
    copy_code(a.out / "base")
    by_name = {g.name: g for g in GUARDS}
    guards = [g for g in GUARDS if not a.only or g.name in a.only]
    # Every set of guards that has to be played: none, each alone, each front, each pair.
    sets: dict[tuple[str, ...], dict[str, Any]] = {(): {}}
    for g in guards:
        sets[(g.name,)] = {}
        if g.behind:
            sets[g.behind] = {}
            sets[(*g.behind, g.name)] = {}
    with ThreadPoolExecutor(max_workers=a.jobs) as pool:
        played = pool.map(lambda names: play(a.out, tuple(by_name[n] for n in names)), sets)
        for names, result in zip(sets, played, strict=True):
            sets[names] = result
    whole = sets[()]
    if whole.get("crashed"):
        print("the whole code did not play:", whole["crashed"])
        return 1
    rows = []
    for g in guards:
        alone = sets[(g.name,)]
        row = {
            "guard": g.name,
            "what": g.what,
            "note": g.note,
            "front": list(g.behind),
            "base": whole,
            "off": alone,
            "alone": noticed(whole, alone),
            "behind": [],
        }
        if g.behind and not row["alone"]:
            row["behind"] = noticed(sets[g.behind], sets[(*g.behind, g.name)])
        rows.append(row)
    (a.out / "guards.json").write_text(
        json.dumps({"whole": whole, "guards": rows}, indent=1), encoding="utf-8"
    )
    text = table(rows)
    (a.out / "guards.md").write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
