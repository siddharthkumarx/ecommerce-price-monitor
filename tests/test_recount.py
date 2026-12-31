"""The published numbers, counted again from the raw run files by ``scripts/recount.py``,
which shares no code with ``src/pricemon``. A number on the page that the raw files do not
give fails here."""

from __future__ import annotations

import importlib.util
import json
import re
import shutil
from datetime import UTC, datetime
from pathlib import Path
from types import ModuleType
from typing import Any

ROOT = Path(__file__).resolve().parents[1]


def _recount() -> ModuleType:
    spec = importlib.util.spec_from_file_location("recount", ROOT / "scripts" / "recount.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_recount_shares_no_code_with_the_monitor() -> None:
    text = (ROOT / "scripts" / "recount.py").read_text(encoding="utf-8")
    assert "import pricemon" not in text
    assert "from pricemon" not in text


def test_every_published_number_is_what_the_raw_run_files_give() -> None:
    result = _recount().recount(ROOT)
    differ = [row for row in result.rows if row[3].startswith("DIFFERS")]
    assert differ == []
    assert result.differences == 0
    assert len(result.rows) >= 60


def _copy(tmp_path: Path) -> Path:
    for name in ("runs.jsonl", "status.json", "lineup.json"):
        (tmp_path / "data").mkdir(exist_ok=True)
        shutil.copy(ROOT / "data" / name, tmp_path / "data" / name)
    for name in ("runs", "changes", "latest", "public"):
        shutil.copytree(ROOT / "data" / name, tmp_path / "data" / name)
    (tmp_path / "config").mkdir()
    shutil.copy(ROOT / "config" / "retired.yml", tmp_path / "config" / "retired.yml")
    shutil.copy(ROOT / "README.md", tmp_path / "README.md")
    return tmp_path


def test_a_wrong_number_on_the_page_is_found(tmp_path: Path) -> None:
    root = _copy(tmp_path)
    status_path = root / "data" / "status.json"
    status = json.loads(status_path.read_text(encoding="utf-8"))
    status["schedule"]["missed"] = status["schedule"]["missed"] + 1
    status["rows_today"] += 5
    status_path.write_text(json.dumps(status), encoding="utf-8")
    readme = root / "README.md"
    text = readme.read_text(encoding="utf-8")
    # Any count of the day's sentence, made ten times too big: a day can have no price drop
    # at all (31 Dec 2026), and then the README does not name that kind.
    wrong = re.sub(r"(?m)^(In the run of [^:]+: [\d,]+)", r"\g<1>1", text, count=1)
    if wrong == text:  # a day on which nothing changed
        day = "No prices, sales or stock changed in the run of"
        wrong = text.replace(day, f"In the run of 1 January 2026: 1 price drop.\n\n{day}", 1)
    assert wrong != text
    readme.write_text(wrong, encoding="utf-8")
    result = _recount().recount(root)
    differ = {row[0] for row in result.rows if row[3].startswith("DIFFERS")}
    assert "due runs missed" in differ
    assert "rows live (status.json, feed, latest run record)" in differ
    assert "README: the latest run's eight change counts" in differ


def test_a_store_held_by_a_check_is_no_wrong_number(tmp_path: Path) -> None:
    """24 Dec 2026: one store was held, its last good rows stayed live, and the recount
    called two right numbers wrong (the rows read today, the products matched)."""
    root = _copy(tmp_path)
    runs = root / "data" / "runs.jsonl"
    lines = runs.read_text(encoding="utf-8").splitlines()
    at = max(i for i, x in enumerate(lines) if json.loads(x).get("published"))
    last = json.loads(lines[at])
    held = sorted(last["published"])[0]
    last["published"] = [s for s in last["published"] if s != held]
    lines[at] = json.dumps(last)
    runs.write_text("\n".join(lines) + "\n", encoding="utf-8")
    snapshot = (root / "data" / "latest" / "snapshot.csv").read_text(encoding="utf-8")
    kept = sum(1 for row in snapshot.splitlines() if row.startswith(f"{held},"))
    assert kept > 0
    status_path = root / "data" / "status.json"
    status = json.loads(status_path.read_text(encoding="utf-8"))
    status["rows_today"] -= kept
    status_path.write_text(json.dumps(status), encoding="utf-8")
    said = {row[0]: row[3] for row in _recount().recount(root).rows}
    assert not said["rows live (status.json, feed, latest run record)"].startswith("DIFFERS")
    assert not said["README: products matched a second source, of"].startswith("DIFFERS")


def test_a_change_missing_from_the_log_is_found(tmp_path: Path) -> None:
    root = _copy(tmp_path)
    log = sorted((root / "data" / "changes").glob("*/*.csv"))[-1]
    lines = log.read_text(encoding="utf-8").splitlines(keepends=True)
    log.write_text("".join(lines[:-3]), encoding="utf-8")
    result = _recount().recount(root)
    differ = {row[0] for row in result.rows if row[3].startswith("DIFFERS")}
    assert "runs whose change counts differ from the change log" in differ


def _run(at: str, status: str, ok: int = 10, by: str | None = None) -> dict[str, Any]:
    return {
        "run_id": at,
        "started_at": at,
        "status": status,
        "stores_ok": ok,
        "stores_total": 10,
        "dispatch": {"by": by} if by else None,
    }


def test_the_schedule_rule_on_a_small_run_log() -> None:
    runs = [
        _run("2027-03-01T06:17:30Z", "ok", by="trigger"),  # on time, complete
        _run("2027-03-02T09:30:00Z", "partial", ok=5),  # late, in part
        _run("2027-03-03T06:20:00Z", "held"),  # held, started on time
        # 4 March: nothing
        _run("2027-03-05T06:18:00Z", "crashed"),  # a crash delivers nothing
        _run("2027-03-05T23:50:00Z", "ok"),  # late, the same UTC day
        _run("2027-03-06T00:30:00Z", "ok"),  # before 06:17: belongs to no due run
    ]
    got = _recount().schedule(runs, datetime(2027, 3, 7, 1, 0, tzinfo=UTC))
    assert got["slots"] == 6
    assert (got["delivered"], got["delivered_complete"], got["partial"]) == (3, 2, 1)
    assert (got["held"], got["missed"], got["late"], got["on_time"]) == (1, 2, 2, 2)
    assert got["on_time_since"] == "2027-03-01T06:17:00Z"
    assert (got["since_slots"], got["since_on_time"], got["since_missed"]) == (6, 2, 2)


def test_the_change_counts_are_recounted_on_a_day_without_one_kind(tmp_path: Path) -> None:
    """27 Dec 2026: no new option in the run, so the README named seven kinds, and the
    recount quietly compared none of them."""
    root = _copy(tmp_path)
    name = "README: the latest run's eight change counts"
    rows = {row[0]: row for row in _recount().recount(root).rows}
    assert name in rows
    assert not rows[name][3].startswith("DIFFERS")
    readme = root / "README.md"
    text = readme.read_text(encoding="utf-8")
    # A kind of change that happened but is not named is a wrong page.
    told = re.search(r"(?m)^In the run of [^:]+: [^.]+\.", text)
    if told is None:  # a day on which nothing changed
        return
    kinds = told.group(0)[:-1].split(": ", 1)[1].split(", ")
    fewer = "In the run of today: " + (", ".join(kinds[1:]) or "1 price drop") + "."
    readme.write_text(text.replace(told.group(0), fewer, 1), encoding="utf-8")
    rows = {row[0]: row for row in _recount().recount(root).rows}
    assert rows[name][3].startswith("DIFFERS")


def test_a_proof_whose_re_read_was_refused_counts_by_its_own_date(tmp_path: Path) -> None:
    """27 Dec 2026: six stores refused the weekly read of their product page; their proofs
    were 1 to 7 days old, so the page's number was right and the recount was wrong."""
    root = _copy(tmp_path)
    name = "README: stores that showed US dollars today, and on an earlier day"
    runs = [json.loads(x) for x in (root / "data" / "runs.jsonl").read_text().splitlines()]
    last = [r for r in runs if r.get("published")][-1]
    path = root / "data" / last["detail"]
    detail = json.loads(path.read_text(encoding="utf-8"))
    earlier = [
        s
        for s in detail["stores"]
        if s["status"] == "ok" and re.match(r"proven \d", str(s.get("currency_check")))
    ]
    day = str(earlier[0]["currency_check"])[:17]

    def verdict(text: str) -> str:
        earlier[0]["currency_check"] = text
        path.write_text(json.dumps(detail), encoding="utf-8")
        rows = {row[0]: row for row in _recount().recount(root).rows}
        return str(rows[name][3])

    refused = "; re-proof due (weekly re-proof) not done: product page rate-limited"
    assert not verdict(day + refused).startswith("DIFFERS")
    assert verdict("proven 2026-11-05" + refused).startswith("DIFFERS")  # far too old
    # An earlier run of the same day proved it (a same-day retry): as good as yesterday's.
    assert not verdict(f"proven {last['started_at'][:10]}").startswith("DIFFERS")


def test_a_held_store_that_showed_us_dollars_counts_as_one_that_showed_them(tmp_path: Path) -> None:
    """28 Dec 2026: the run read a store's page, saw US dollars, and a check then held the
    store for its new size. The page counted it, as its words say; the recount did not."""
    root = _copy(tmp_path)
    name = "README: stores that showed US dollars today, and on an earlier day"

    def verdict() -> str:
        rows = {row[0]: row for row in _recount().recount(root).rows}
        return str(rows[name][3])

    assert not verdict().startswith("DIFFERS")
    path = root / "data" / "runs.jsonl"
    runs = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]
    last = [r for r in runs if r.get("published")][-1]
    detail_path = root / "data" / last["detail"]
    detail = json.loads(detail_path.read_text(encoding="utf-8"))
    showed = [s for s in detail["stores"] if (s["status"], s["currencies"]) == ("ok", ["USD"])]
    if not showed:  # a day on which every proof was an earlier one
        return
    store = showed[0]
    store["status"] = "held"
    store["currency_check"] = "not proven"  # what some holds leave behind
    last["published"].remove(store["store_id"])
    path.write_text("".join(json.dumps(r) + "\n" for r in runs), encoding="utf-8")
    detail_path.write_text(json.dumps(detail), encoding="utf-8")
    assert not verdict().startswith("DIFFERS")
    store["currencies"] = []  # one store less showed them: a wrong page
    detail_path.write_text(json.dumps(detail), encoding="utf-8")
    assert verdict().startswith("DIFFERS")


def test_a_part_of_a_second_is_no_difference_in_minutes(tmp_path: Path) -> None:
    """25 Dec 2026: 3,891.7 seconds on the clock are 64.9 minutes, the two times of the record
    are 3,891 seconds apart, 64.8 minutes."""
    root = _copy(tmp_path)
    path = root / "data" / "runs.jsonl"
    runs = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]
    last = [r for r in runs if r.get("published")][-1]
    last["started_at"], last["finished_at"] = "2026-12-25T06:17:11Z", "2026-12-25T07:22:02Z"
    path.write_text("".join(json.dumps(r) + "\n" for r in runs), encoding="utf-8")
    readme = root / "README.md"
    text = readme.read_text(encoding="utf-8")

    def verdict(minutes: str) -> str:
        told, n = re.subn(r"(page requests in )[\d.]+( minutes)", rf"\g<1>{minutes}\2", text)
        assert n == 1
        readme.write_text(told, encoding="utf-8")
        rows = {row[0]: row for row in _recount().recount(root).rows}
        return str(rows["README: page requests, in minutes"][3])

    assert not verdict("64.9").startswith("DIFFERS")
    assert not verdict("64.8").startswith("DIFFERS")
    assert verdict("65.0").startswith("DIFFERS")
    assert verdict("64.7").startswith("DIFFERS")
