"""Switch each guard off in turn, in a copy of the code: the storm must notice.

    uv run python -m tests.storm.guards_off --out DIR [--only NAME ...] [--jobs 3]

For every guard below: a copy of this checkout with one edit that switches the guard off,
the 14 days of ``tests/test_storm_replay.py`` played on the copy, and the judge's verdict
beside the verdict on the code as it is. A guard is noticed when the judge finds a wrong
number, a lost day, a silent trouble or a missing dataset that the whole code does not
have. A guard nobody notices has no day in the storm that only it stands in front of: it
gets one in ``tests.storm.plan.replay``, or the table says why it cannot.

Nothing here touches this checkout: the copies live under ``--out``.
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


def _g(name: str, what: str, *edits: Edit) -> Guard:
    return Guard(name, what, tuple(edits))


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
    ),
    _g(
        "catalog-for-another-visitor",
        "a catalog whose prices moved away from its product page is held (INC-019)",
        Edit(FETCH, "    if moved_away(out, plan):\n", "    if False:\n"),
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
        Edit("src/pricemon/currency.py", "PROOF_DAYS = 7\n", "PROOF_DAYS = 10**6\n"),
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
    ),
    _g(
        "identity",
        "a store whose option ids are mostly new is held",
        Edit(GUARD, "        if identity is not None:\n", "        if False:\n"),
    ),
    _g(
        "price-factor",
        "a store whose prices moved by more than 5 times is held",
        Edit(GUARD, "STORE_SUSPICIOUS_SHARE = 0.20\n", "STORE_SUSPICIOUS_SHARE = 2.0\n"),
        Edit(GUARD, "SMALL_SUSPICIOUS_SHARE = 0.5\n", "SMALL_SUSPICIOUS_SHARE = 2.0\n"),
    ),
    _g(
        "price-factor-small-store",
        "the same for a store with under 10 matched prices (INC-026)",
        Edit(GUARD, "SMALL_SUSPICIOUS_SHARE = 0.5\n", "SMALL_SUSPICIOUS_SHARE = 2.0\n"),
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
    ),
    _g(
        "run-price-factor",
        "many prices of the run moving by a factor hold it (suspicious:run)",
        Edit(
            GUARD,
            "        if suspicious / matched > RUN_SUSPICIOUS_SHARE:\n",
            "        if False:\n",
        ),
    ),
    _g(
        "run-mass-change",
        "nearly every price changing without a sale holds the run (mass_change:run)",
        Edit(
            GUARD, "        if unexplained / matched > MASS_CHANGE_SHARE:\n", "        if False:\n"
        ),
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
    ),
    _g(
        "stale-compare-at",
        "an old price below the price is not a sale (normalize)",
        Edit(
            "src/pricemon/normalize.py",
            "            if compare_at is not None and price is not None and compare_at < price:\n",
            "            if False:\n",
        ),
    ),
    _g(
        "challenge-page",
        "a challenge or block page stops the store for the run (polite)",
        Edit(
            "src/pricemon/polite.py",
            "    for marker, reason in _CHALLENGE_MARKERS:\n        if marker in lowered:\n",
            "    for marker, reason in _CHALLENGE_MARKERS:\n        if False:\n",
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


def play(out: Path, guard: Guard | None) -> dict[str, Any]:
    name = guard.name if guard else "whole"
    code = out / name / "code"
    storm = out / name / "storm"
    if (out / name).exists():
        shutil.rmtree(out / name)
    copy_code(code)
    if guard is not None:
        apply(code, guard)
    env = os.environ | {
        "PYTHONHASHSEED": "0",
        "STORM_CODE": str(code),
        "PYTHONPATH": str(code / "src"),
    }
    played = subprocess.run(
        [sys.executable, "-m", "tests.storm", "--replay", "--scale", "40", "--out", str(storm)],
        cwd=REPO,
        env=env,
        capture_output=True,
        text=True,
    )
    result: dict[str, Any] = {"guard": name, "what": guard.what if guard else "", "crashed": ""}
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
        "wrong_values": r["wrong"]["numbers"],
        "wrong_totals": r["wrong"]["totals"],
        "lost_days": len(r["lost_days"]),
        "silent": r["silent"]["count"],
        "dataset_not_built": len(r["dataset"]["not_built"]) + len(r["dataset"]["wrong"]),
        "late_days": len(r["late_days"]),
        "needless": r["needless"]["store_days"],
        "published": r["published_store_days"],
    }
    shutil.rmtree(storm, ignore_errors=True)  # the report stays, the played days go
    shutil.rmtree(code, ignore_errors=True)
    return result


NOTICED = ("wrong_store_days", "wrong_totals", "lost_days", "silent", "dataset_not_built")


def noticed(whole: dict[str, Any], off: dict[str, Any]) -> list[str]:
    if off.get("crashed"):
        return ["the storm stopped: " + str(off["crashed"])]
    return [f"{k.replace('_', ' ')} {whole[k]} -> {off[k]}" for k in NOTICED if off[k] > whole[k]]


def table(whole: dict[str, Any], results: list[dict[str, Any]]) -> str:
    lines = [
        "| Guard switched off | What it is there for | What the 14 days showed |",
        "| --- | --- | --- |",
    ]
    for r in results:
        seen = noticed(whole, r)
        if seen:
            shown = "; ".join(seen)
        else:
            shown = (
                "**not noticed** (store-days published "
                f"{whole['published']} -> {r['published']}, held without need "
                f"{whole['needless']} -> {r['needless']})"
            )
        lines.append(f"| `{r['guard']}` | {r['what']} | {shown} |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--only", nargs="*", default=[])
    p.add_argument("--jobs", type=int, default=3)
    a = p.parse_args(argv)
    a.out.mkdir(parents=True, exist_ok=True)
    guards = [g for g in GUARDS if not a.only or g.name in a.only]
    whole = play(a.out, None)
    if whole.get("crashed"):
        print("the whole code did not play:", whole["crashed"])
        return 1
    with ThreadPoolExecutor(max_workers=a.jobs) as pool:
        results = list(pool.map(lambda g: play(a.out, g), guards))
    (a.out / "guards.json").write_text(
        json.dumps({"whole": whole, "off": results}, indent=1), encoding="utf-8"
    )
    text = table(whole, results)
    (a.out / "guards.md").write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
