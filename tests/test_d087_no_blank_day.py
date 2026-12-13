"""D-087: no blank day on the dashboard or the public feed, ever.

1 Dec 2026 (run 20261201T061714Z) was held whole by one store's rows drop (pebblebee,
61 to 12 rows), before per-store holds (D-062): nothing published that day. The repo
keeps what that run read per store (its detail file: statuses, variant counts,
currencies, second-source checks) but not its rows, so these tests rebuild a run of the
same shape from that file: the same 117 stores, the same statuses, darc-sport failed on
429s, pebblebee down from 61 to 12 rows, and each store's row count (capped, to keep the
test fast). Under D-087 it publishes or carries every store, and the check still
catches what it caught.
"""

from __future__ import annotations

import json
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
import yaml

from pricemon.alert import needs_alert
from pricemon.feed import build_feed, daily
from pricemon.fetch import StoreFetch, WitnessResult
from pricemon.guard import RUN_FAULT_SHARE, PrevVersion, check_batch
from pricemon.lineup import MIN_LISTED, day_runs, to_bench
from pricemon.models import VariantRow
from pricemon.outputs import build_status, held_days, held_label, read_runs
from pricemon.run import EXIT_HELD, EXIT_PARTIAL, RunConfig, process
from pricemon.schedule import (
    MIN_PUBLISHED,
    RETRY_AFTER,
    RETRY_CRONS,
    check_slot,
    gate,
    next_run,
    retry_decision,
)
from pricemon.site import build

ROOT = Path(__file__).resolve().parents[1]
DEC1 = "20261201T061714Z"
DETAIL = ROOT / "data" / "runs" / "2026" / f"{DEC1}.json"
NOV30 = datetime(2026, 11, 30, 6, 17, 17, tzinfo=UTC)
DEC1_AT = datetime(2026, 12, 1, 6, 17, 14, tzinfo=UTC)
CAP = 40  # rows per store in the rebuilt runs (pebblebee keeps its real 61 and 12)
T0 = datetime(2026, 12, 1, 6, 17, tzinfo=UTC)


def _dec1() -> list[dict[str, Any]]:
    return list(json.loads(DETAIL.read_text())["stores"])


def _dec1_record() -> dict[str, Any]:
    for line in (ROOT / "data" / "runs.jsonl").read_text().splitlines():
        rec = json.loads(line)
        if rec["run_id"] == DEC1:
            return dict(rec)
    raise AssertionError(DEC1)


def test_the_repo_keeps_what_1_dec_read_per_store_not_its_rows() -> None:
    rec = _dec1_record()
    assert rec["status"] == "held"
    assert rec["published"] == []
    assert rec["guard"]["keys"] == ["rows_drop:pebblebee"]
    stores = _dec1()
    assert len(stores) == 117
    assert [s["store_id"] for s in stores if s["status"] != "ok"] == ["darc-sport"]
    pebble = next(s for s in stores if s["store_id"] == "pebblebee")
    assert pebble["variants"] == 12
    assert all("variants" in s and "rows" not in s for s in stores)


# -- the guard on 1 Dec's shape ---------------------------------------------------------
def _row(store: str, vid: int, price: int) -> VariantRow:
    return VariantRow.model_validate(
        {
            "store_id": store,
            "product_id": vid,
            "variant_id": vid,
            "handle": f"p{vid}",
            "product_title": f"Product {vid}",
            "variant_title": "Default",
            "price_cents": price,
            "compare_at_cents": None,
            "availability": "in_stock",
            "observed_at": T0,
        }
    )


def _counts() -> dict[str, tuple[int, int]]:
    """(rows before, rows on 1 Dec) per store 1 Dec read in full."""
    out = {}
    for s in _dec1():
        if s["status"] != "ok":
            continue
        now = min(int(s["variants"]), CAP)
        out[s["store_id"]] = (61, 12) if s["store_id"] == "pebblebee" else (now, now)
    return out


def _batch(non_usd: dict[str, list[str]] | None = None) -> tuple[Any, Any, Any, set[str]]:
    counts = _counts()
    current = {
        sid: [_row(sid, v, 5000) for v in range(1, now + 1)] for sid, (_, now) in counts.items()
    }
    prev = {
        sid: {v: PrevVersion(5000) for v in range(1, before + 1)}
        for sid, (before, _) in counts.items()
    }
    proven = {s["store_id"] for s in _dec1() if s.get("currencies") == ["USD"]}
    return current, prev, non_usd or {}, proven


def test_1_dec_under_the_new_rules_holds_pebblebee_only() -> None:
    current, prev, non_usd, proven = _batch()
    result = check_batch(current, prev, {}, non_usd, [], None, proven)
    # The check still catches what it caught.
    assert result.keys == ["rows_drop:pebblebee"]
    assert list(result.held_stores) == ["pebblebee"]
    assert result.faults == []
    assert len(set(current) - set(result.held_stores)) == 115


def test_a_run_wide_check_on_1_dec_holds_the_stores_it_points_to_only() -> None:
    # Two stores showing CAD on 1 Dec's shape: a run-wide currency hold (D-006). Before
    # D-087 it held all 117 stores; now the two stores and those whose dollars this run
    # did not prove keep their last good rows, and the rest publish.
    current, prev, _, proven = _batch()
    cad = {"64-audio": ["CAD"], "pebblebee": ["CAD"]}
    proven -= set(cad) | {"audeze"}
    result = check_batch(current, prev, {}, cad, [], None, proven)
    assert "currency:run" in result.keys
    assert result.faults == []
    assert result.contained_by["currency:run"] == sorted({*cad, "audeze"} & set(current))
    held = set(result.held_stores)
    assert {"64-audio", "pebblebee"} <= held
    assert len(set(current) - held) >= 112


# -- the guard: contained or a proven run-wide fault ------------------------------------
def _prev(n: int) -> dict[int, PrevVersion]:
    return {v: PrevVersion(5000) for v in range(1, n + 1)}


def test_a_suspicious_run_holds_the_stores_that_moved_and_publishes_the_rest() -> None:
    ids = [f"s{k}" for k in range(10)]
    prev = {s: _prev(60) for s in ids}
    # 3 stores with 11 of 60 prices at 0.01x: under their own 20 %, and together 33 of
    # 600 matched prices, over the run's 5 %.
    current = {
        s: [_row(s, v, 50 if (k < 3 and v <= 11) else 5000) for v in range(1, 61)]
        for k, s in enumerate(ids)
    }
    result = check_batch(current, prev, {}, {})
    assert [h.key for h in result.run_holds] == ["suspicious:run"]
    assert result.faults == []
    assert sorted(result.held_stores) == ["s0", "s1", "s2"]
    # The stores that publish pass every run-wide check at the same limits.
    rest = {s: current[s] for s in ids[3:]}
    assert check_batch(rest, {s: prev[s] for s in rest}, {}, {}).holds == []


def test_the_same_check_over_most_stores_is_a_fault_and_holds_the_run() -> None:
    ids = [f"s{k}" for k in range(5)]
    prev = {s: _prev(60) for s in ids}
    current = {s: [_row(s, v, 50 if v <= 10 else 5000) for v in range(1, 61)] for s in ids}
    result = check_batch(current, prev, {}, {})
    assert [h.key for h in result.faults] == ["suspicious:run"]
    assert result.contained == {}


@pytest.mark.parametrize(("bad", "fault"), [(3, False), (6, True)])
def test_store_holds_on_many_stores_hold_the_run_only_over_half(bad: int, fault: bool) -> None:
    ids = [f"s{k}" for k in range(10)]
    prev = {s: _prev(20) for s in ids}
    current = {
        s: [_row(s, v, 50 if k < bad else 5000) for v in range(1, 21)] for k, s in enumerate(ids)
    }
    result = check_batch(current, prev, {}, {})
    assert "store_holds:run" in result.keys
    assert bool(result.faults) is fault
    assert len(result.held_stores) == bad


def test_currency_on_more_than_half_of_the_stores_is_a_fault() -> None:
    ids = [f"s{k}" for k in range(4)]
    current = {s: [_row(s, 1, 5000)] for s in ids}
    prev = {s: _prev(1) for s in ids}
    result = check_batch(current, prev, {}, {s: ["CAD"] for s in ids[:3]}, [], None, set(ids))
    assert "currency:run" in [h.key for h in result.faults]
    two = check_batch(current, prev, {}, {s: ["CAD"] for s in ids[:2]}, [], None, set(ids))
    # Two of four is not more than half: those two keep their last good rows.
    assert two.faults == []
    assert sorted(two.held_stores) == ["s0", "s1"]
    assert RUN_FAULT_SHARE == 0.5


# -- the pipeline on 1 Dec's shape ------------------------------------------------------
def _fetch(store: str, n: int, at: datetime, *, ok: bool = True, cad: bool = False) -> StoreFetch:
    f = StoreFetch(store_id=store, host=f"{store}.example", observed_at=at)
    if not ok:
        f.status, f.reason = "failed", "retries exhausted: http 429"
        return f
    f.status = "ok"
    f.products = [
        {
            "id": v,
            "handle": f"p{v}",
            "title": f"Product {v}",
            "product_type": "Gear",
            "tags": [],
            "variants": [
                {
                    "id": v,
                    "title": "Default",
                    "price": "50.00",
                    "compare_at_price": None,
                    "available": True,
                }
            ],
        }
        for v in range(1, n + 1)
    ]
    cur = "CAD" if cad else "USD"
    f.witnesses = [
        WitnessResult(product_id=1, handle="p1", js="match", jsonld="match", currencies=[cur])
    ]
    f.currency_check = "proven today" if not cad else f"read today: {cur}"
    return f


def _stores_yml(path: Path) -> Path:
    stores = [
        {
            "id": s["store_id"],
            "name": s["store_id"],
            "category": "audio",
            "host": f"{s['store_id']}.example",
            "terms": "no_ban",
        }
        for s in _dec1()
    ]
    path.write_text(yaml.safe_dump({"stores": stores}, sort_keys=False))
    return path


def _replay(
    tmp_path: Path, cad: frozenset[str] = frozenset()
) -> tuple[RunConfig, int, dict[str, Any]]:
    cfg = RunConfig(stores=_stores_yml(tmp_path / "stores.yml"), data=tmp_path / "data")
    stores = _dec1()
    day0 = [
        _fetch(
            s["store_id"],
            61 if s["store_id"] == "pebblebee" else min(int(s["variants"]) or CAP, CAP),
            NOV30,
        )
        for s in stores
    ]
    process(cfg, day0, NOV30, time.monotonic())
    day1 = [
        _fetch(
            s["store_id"],
            12 if s["store_id"] == "pebblebee" else min(int(s["variants"]), CAP),
            DEC1_AT,
            ok=s["status"] == "ok",
            cad=s["store_id"] in cad,
        )
        for s in stores
    ]
    code, rec = process(cfg, day1, DEC1_AT, time.monotonic())
    return cfg, code, rec


def test_1_dec_replayed_publishes_and_carries_instead_of_a_blank_day(tmp_path: Path) -> None:
    cfg, code, rec = _replay(tmp_path)
    assert (code, rec["status"]) == (EXIT_PARTIAL, "partial")
    assert len(rec["published"]) == 115
    # The check still catches pebblebee, and the owner still hears of it.
    assert rec["guard"]["keys"] == ["rows_drop:pebblebee"]
    assert rec["guard"]["held_stores"] == ["pebblebee"]
    assert needs_alert(code, rec, read_runs(cfg.data))
    # pebblebee and darc-sport keep their last good data, carried with its date.
    carried = {s["store_id"]: s for s in rec["stores_not_updated"]}
    assert set(carried) == {"pebblebee", "darc-sport"}
    assert carried["pebblebee"]["reason"] == "held by a check: pebblebee: rows fell from 61 to 12"
    assert carried["pebblebee"]["last_ok_at"] == "2026-11-30T06:17:17Z"
    assert rec["rows_carried"] == 61 + carried_rows(cfg, "darc-sport")
    # The feed has the day, with 115 of 117 stores published; the dashboard draws it.
    feed = json.loads((cfg.data / "public" / "feed.json").read_text())
    assert feed["held_run"] is None
    day = feed["daily"][-1]
    assert (day["date"], day["stores_published"], day["stores_total"]) == ("2026-12-01", 115, 117)
    page = build(cfg.data, cfg.stores, tmp_path / "site", now=DEC1_AT + timedelta(hours=1))
    text = page.read_text()
    assert 'class="col held' not in text
    assert 'class="col empty' not in text
    assert "1 Dec: no run" not in text


def carried_rows(cfg: RunConfig, store: str) -> int:
    snap = (cfg.data / "latest" / "snapshot.csv").read_text().splitlines()
    return sum(1 for line in snap[1:] if f",{store}," in f",{line}")


def test_1_dec_with_a_run_wide_currency_hold_still_publishes(tmp_path: Path) -> None:
    _cfg, code, rec = _replay(tmp_path, frozenset({"64-audio", "audeze"}))
    assert (code, rec["status"]) == (EXIT_PARTIAL, "partial")
    assert "currency:run" in rec["guard"]["keys"]
    assert rec["guard"]["faults"] == []
    assert sorted(rec["guard"]["contained"]["currency:run"]) == ["64-audio", "audeze"]
    assert {"64-audio", "audeze", "pebblebee"} <= set(rec["guard"]["held_stores"])
    assert len(rec["published"]) == 113
    assert any("run-wide check currency:run" in n for n in rec["notes"])


def test_a_proven_fault_shows_the_last_good_run_labelled(tmp_path: Path) -> None:
    # Most stores show CAD: a proven run-wide fault holds the run whole.
    cad = frozenset(s["store_id"] for s in _dec1()[:80])
    cfg, code, rec = _replay(tmp_path, cad)
    assert (code, rec["status"]) == (EXIT_HELD, "held")
    assert "currency:run" in rec["guard"]["faults"]
    label = "Held for a check · last good data 30 Nov 2026 · next run 2 Dec 2026, 06:17 UTC"
    feed = json.loads((cfg.data / "public" / "feed.json").read_text())
    assert rec["feed_written"] is True
    assert feed["held_run"]["label"] == label
    assert feed["last_run"]["run_id"] == "20261130T061717Z"
    assert feed["daily"][-1]["date"] == "2026-12-01"
    assert feed["daily"][-1]["held"] is True
    status = json.loads((cfg.data / "status.json").read_text())
    assert status["last_run"]["held_label"] == label
    text = build(
        cfg.data, cfg.stores, tmp_path / "site", now=DEC1_AT + timedelta(hours=1)
    ).read_text()
    assert label in text


# -- the committed history: 1 Dec is never an empty slot again ---------------------------
def test_the_committed_1_dec_shows_the_last_good_data_labelled() -> None:
    runs = read_runs(ROOT / "data")
    days = held_days(runs)
    label = "Held for a check · last good data 30 Nov 2026 · next run 2 Dec 2026, 06:17 UTC"
    assert days["2026-12-01"]["label"] == label
    row = next(r for r in daily(runs) if r["date"] == "2026-12-01")
    assert row["held"] is True
    assert row["last_good_data"] == "2026-11-30"
    assert row["rows_live"] == 60025
    now = datetime(2026, 12, 13, 8, tzinfo=UTC)
    feed = build_feed(runs, build_status(runs, now), now, ROOT / "config" / "stores.yml")
    assert feed is not None
    dates = [d["date"] for d in feed["daily"]]
    first, last = datetime.fromisoformat(dates[0]), datetime.fromisoformat(dates[-1])
    assert len(dates) == (last - first).days + 1  # every day, none blank


def test_the_label_is_built_from_the_records_only() -> None:
    good = {"started_at": "2026-12-12T06:17:09Z"}
    held = {"started_at": "2026-12-13T06:17:09Z", "next_run": {"at": "2026-12-13T08:23:00Z"}}
    assert held_label(held, good) == (
        "Held for a check · last good data 12 Dec 2026 · next run 13 Dec 2026, 08:23 UTC"
    )


# -- the one same-day retry -------------------------------------------------------------
SLOT = "2026-12-14T06:17:00Z"
ENDED = "2026-12-14T06:52:00Z"


def _run(
    status: str = "partial", published: int = 158, total: int = 158, **kw: Any
) -> dict[str, Any]:
    return {
        "run_id": "20261214T061709Z",
        "started_at": "2026-12-14T06:17:09Z",
        "finished_at": ENDED,
        "status": status,
        "trigger": "workflow_dispatch",
        "dispatch": {"slot": SLOT, "by": "trigger"},
        "stores_total": total,
        "stores_ok": published,
        "published": [f"s{i}" for i in range(published)] if status != "held" else [],
        **kw,
    }


AT = datetime(2026, 12, 14, 8, 23, tzinfo=UTC)


def test_a_run_short_for_a_run_wide_cause_is_retried_90_minutes_after_it_ended() -> None:
    halted = [
        {"store_id": f"x{i}", "reason": "not read: the run halted (time budget reached)"}
        for i in range(12)
    ]
    run = _run(
        published=146, stores_not_updated=halted, edge={"halted_reason": "time budget reached"}
    )
    got = retry_decision([run], SLOT, now=AT)
    assert got["retry"] == "true"
    assert got["at"] == "2026-12-14T08:22:00Z"
    assert "time budget" in got["reason"]
    assert timedelta(minutes=90) == RETRY_AFTER
    assert MIN_PUBLISHED == MIN_LISTED == 150


@pytest.mark.parametrize(
    ("run", "retry"),
    [
        (_run(), "false"),  # 158 published
        (_run(published=151), "false"),  # 150 or more
        # Short for the stores' own reasons: their own 429s, a store's check.
        (
            _run(
                published=146,
                stores_not_updated=[{"store_id": "a", "reason": "retries exhausted: http 429"}],
            ),
            "false",
        ),
        # 3 stores or more with network errors: run-wide.
        (
            _run(
                published=146,
                stores_not_updated=[
                    {"store_id": f"n{i}", "reason": "connection reset (timeout)"} for i in range(3)
                ],
            ),
            "true",
        ),
        (_run(published=146, edge={"runner_refused": True}), "true"),
        # Held by a proven fault: the runner's location (currency) is retried, a data
        # check is not.
        (_run("held", guard={"faults": ["currency:run"], "keys": ["currency:run"]}), "true"),
        (_run("held", guard={"faults": ["store_holds:run"], "keys": ["store_holds:run"]}), "false"),
        (_run("crashed", published=0), "true"),
    ],
)
def test_which_runs_are_retried(run: dict[str, Any], retry: str) -> None:
    assert retry_decision([run], SLOT, now=AT)["retry"] == retry


def test_never_more_than_one_retry_a_day() -> None:
    first = _run("crashed", published=0)
    again = {
        **_run("crashed", published=0),
        "run_id": "r2",
        "started_at": "2026-12-14T08:24:00Z",
        "dispatch": {"slot": SLOT, "by": "retry"},
    }
    assert retry_decision([first], SLOT, now=AT)["retry"] == "true"
    got = retry_decision([first, again], SLOT, now=AT)
    assert got["retry"] == "false"
    assert "one retry a day" in got["reason"]
    # A retry covers its slot even when it crashed: the watchdog starts no other run.
    assert check_slot([first, again], AT)["covered"] == "true"
    assert check_slot([first], AT)["covered"] == "false"
    # The retry's own gate runs it once, for the current slot only.
    assert gate("workflow_dispatch", [first], AT, slot=SLOT, by="retry")["run"] == "true"
    assert gate("workflow_dispatch", [first, again], AT, slot=SLOT, by="retry")["run"] == "false"
    tomorrow = AT + timedelta(days=1)
    assert gate("workflow_dispatch", [first], tomorrow, slot=SLOT, by="retry")["run"] == "false"


def test_manual_runs_and_unrecorded_slots_are_not_retried() -> None:
    manual = {**_run("crashed", published=0), "dispatch": None, "trigger": "workflow_dispatch"}
    assert retry_decision([manual], SLOT, now=AT)["retry"] == "false"
    assert retry_decision([], SLOT, now=AT)["reason"].endswith("the watchdog starts a missed slot")
    assert retry_decision([manual], "", now=AT)["retry"] == "false"


def test_a_look_starts_the_retry_only_when_it_is_due() -> None:
    late = {**_run("crashed", published=0), "finished_at": "2026-12-14T07:40:00Z"}
    early = retry_decision([late], SLOT, now=AT, due=True)
    assert early["retry"] == "false"
    assert "a later look starts it" in early["reason"]
    assert retry_decision([late], SLOT, now=AT + timedelta(minutes=44), due=True)["retry"] == "true"


def test_the_next_run_is_the_retry_or_the_next_slot() -> None:
    held = _run("held", guard={"faults": ["currency:run"], "keys": ["currency:run"]})
    assert next_run([], held, AT) == {"at": "2026-12-14T08:22:00Z", "why": "retry"}
    ok = _run()
    assert next_run([], ok, AT) == {"at": "2026-12-15T06:17:00Z", "why": "daily"}


def test_a_retry_and_the_run_it_retried_are_one_day_for_the_bench() -> None:
    def day(at: str) -> dict[str, Any]:
        return {
            "started_at": at,
            "status": "partial",
            "edge": {},
            "stores_not_updated": [
                {"store_id": "a", "status": "failed", "reason": "blocked: http 403"}
            ],
        }

    same_day = [day("2026-12-14T06:17:09Z"), day("2026-12-14T08:24:00Z")]
    assert len(day_runs(same_day)) == 1
    assert to_bench(["a", "b"], same_day) == {}
    assert to_bench(["a", "b"], [day("2026-12-13T06:17:09Z"), *same_day]) == {"a": "blocked"}


def test_the_retry_workflow_matches_the_schedule_and_starts_once() -> None:
    wf = yaml.safe_load((ROOT / ".github" / "workflows" / "retry.yml").read_text())
    on = wf["on" if "on" in wf else True]
    assert tuple(s["cron"] for s in on["schedule"]) == RETRY_CRONS
    steps = wf["jobs"]["retry"]["steps"]
    start = next(s for s in steps if s.get("name") == "Start the retry")
    assert "steps.busy.outputs.busy == 'false'" in start["if"]
    assert "-f by=retry" in start["run"]
    busy = next(s for s in steps if s.get("id") == "busy")
    assert 'endswith(", retry")' in busy["run"]
    daily_wf = yaml.safe_load((ROOT / ".github" / "workflows" / "daily.yml").read_text())
    assert "', retry'" in daily_wf["run-name"]
    decide = next(s for s in daily_wf["jobs"]["slot"]["steps"] if s.get("id") == "decide")
    assert '--by "$BY"' in decide["run"]
    assert '[ "$BY" = "retry" ]' in decide["run"]  # a failed gate never runs a retry
