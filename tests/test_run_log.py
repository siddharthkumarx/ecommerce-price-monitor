"""D-066, review R-03 (5 Dec 2026): the run log stays small.

data/runs.jsonl had one full record per run, 75 to 91 KB at 117 stores (the per-store
reports were 80 KB of it): about 84 MB a year at 300 stores, past GitHub's 100 MB file
limit in about 14 months. Now each run adds one slim line; its per-store reports go to
data/runs/YYYY/<run_id>.json; a record written before is split at run time, in code.
"""

from __future__ import annotations

import json
import shutil
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from pricemon.alert import needs_alert, render
from pricemon.currency import seed_from_runs
from pricemon.feed import build_feed
from pricemon.outputs import (
    DETAIL_KEYS,
    REQUEST_DETAIL_DAYS,
    RUN_LOG_ALERT_BYTES,
    append_run,
    build_status,
    detail_path,
    migrate_runs,
    read_runs,
    split_record,
    write_status,
)
from pricemon.report import _quality
from pricemon.run import EXIT_OK, RunConfig, process
from tests.test_outputs import catalog, fetched

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
DAY0 = datetime(2026, 1, 1, 6, 17, tzinfo=UTC)


def _outputs(data: Path, out: Path) -> tuple[dict[str, Any], dict[str, Any] | None, dict[str, str]]:
    runs = read_runs(data)
    status = build_status(runs, NOW)
    feed = build_feed(runs, status, NOW, ROOT / "config" / "stores.yml")
    out.mkdir(parents=True, exist_ok=True)
    write_status(out, status)
    badges = {p.name: p.read_text() for p in sorted((out / "badges").glob("*.json"))}
    return status, feed, badges


def test_splitting_the_committed_log_changes_no_public_output(tmp_path: Path) -> None:
    """Migrating today's file gives the same status.json, feed and badges."""
    data = tmp_path / "data"
    data.mkdir()
    shutil.copy(ROOT / "data" / "runs.jsonl", data / "runs.jsonl")
    original = read_runs(data)
    before = _outputs(data, tmp_path / "before")
    quality_before = _quality([r for r in original if r["status"] in ("ok", "partial")][-1])

    migrate_runs(data)

    after = _outputs(data, tmp_path / "after")
    assert after[0] == before[0]
    assert after[1] == before[1]
    assert after[2] == before[2]
    slim = read_runs(data)
    assert _quality([r for r in slim if r["status"] in ("ok", "partial")][-1]) == quality_before
    assert not any(k in r for r in slim for k in DETAIL_KEYS)
    # Nothing is lost: each line with its detail file is the original record.
    for old, merged in zip(original, read_runs(data, detail=True), strict=True):
        assert {k: merged[k] for k in old} == old
    assert migrate_runs(data) == 0  # idempotent
    # The committed log was split by the first F1-SCALE run (6 Dec 2026): the shrink
    # holds only while it still has full lines.
    if any(k in r for r in original for k in DETAIL_KEYS):
        assert (data / "runs.jsonl").stat().st_size < 0.2 * (
            ROOT / "data" / "runs.jsonl"
        ).stat().st_size


def _legacy(run_id: str, started: str) -> dict[str, Any]:
    return {
        "run_id": run_id,
        "started_at": started,
        "status": "partial",
        "stores_total": 3,
        "stores_ok": 1,
        "rows_observed": 9,
        "rows_live": 12,
        "stores_not_updated": [{"store_id": "c", "status": "failed", "reason": "blocked"}],
        "reject_examples": {"a": ["price 0.00"]},
        "stores": [
            {
                "store_id": "a",
                "host": "a.example",
                "status": "ok",
                "variants": 5,
                "currencies": ["USD"],
                "request_log": [[0.1, "robots.txt", "200"]],
                "witnesses": [{"handle": "p1", "js": "match", "jsonld": "match",
                               "currencies": ["USD"]}],
            },
            {"store_id": "b", "host": "b.example", "status": "held", "variants": 4,
             "witnesses": [{"handle": "p2", "js": "mismatch", "jsonld": "no_offers"}]},
            {"store_id": "c", "host": "c.example", "status": "failed", "variants": 0,
             "reason": "blocked: http 403"},
        ],
    }  # fmt: skip


def test_a_full_record_splits_into_a_slim_line_and_its_detail_file(tmp_path: Path) -> None:
    record = _legacy("20261203T061700Z", "2026-12-03T06:17:00Z")
    line, detail = split_record(tmp_path, record)
    assert detail is not None
    assert "stores" not in line
    assert "reject_examples" not in line
    assert line["detail"] == "runs/2026/20261203T061700Z.json"
    assert line["published"] == ["a"]
    # 9 rows read, 4 of them held by a check: 5 published, 7 kept from earlier runs.
    assert (line["rows_published"], line["rows_carried"]) == (5, 7)
    assert line["summary"] == {
        "js_checked": 2,
        "js_match": 1,
        "js_compare_at_diffs": 0,
        "jsonld_checked": 1,
        "jsonld_match": 1,
        "usd_stores": 1,
        "usd_reused": 0,
        "js_reused": 0,
        "blocked": 1,
        "variants_held_back": 4,
        "variants_held": 4,
    }
    assert detail["stores"] == record["stores"]
    assert detail["reject_examples"] == record["reject_examples"]
    crashed = {"run_id": "x", "started_at": "2026-12-04T06:17:00Z", "status": "crashed"}
    assert split_record(tmp_path, crashed) == (crashed, None)


def test_a_new_run_splits_the_old_lines_first_and_the_currency_seed_reads_details(
    tmp_path: Path,
) -> None:
    data = tmp_path / "data"
    data.mkdir()
    legacy = [_legacy("20261201T061700Z", "2026-12-01T06:17:00Z")]
    legacy[0]["status"] = "ok"
    (data / "runs.jsonl").write_text(
        "".join(json.dumps(r, sort_keys=True, separators=(",", ":")) + "\n" for r in legacy)
    )
    seed_before = seed_from_runs(legacy)
    line = append_run(data, _legacy("20261202T061700Z", "2026-12-02T06:17:00Z"))
    lines = [json.loads(x) for x in (data / "runs.jsonl").read_text().splitlines()]
    assert [r["run_id"] for r in lines] == ["20261201T061700Z", "20261202T061700Z"]
    assert not any("stores" in r for r in lines)
    assert lines[-1] == line
    for r in lines:
        assert (data / r["detail"]).exists()
    assert seed_from_runs(read_runs(data, detail=True)[:1]).stores == seed_before.stores


def _store(i: int, ok: bool = True) -> dict[str, Any]:
    """A per-store report the size of a real one (about 700 bytes)."""
    return {
        "store_id": f"store-{i:03d}",
        "host": f"store-{i:03d}.example.com",
        "status": "ok" if ok else "failed",
        "reason": None if ok else "retries exhausted: http 429",
        "products": 250,
        "variants": 900,
        "pages": 1,
        "requests": 6,
        "retries": 1,
        "retry_causes": ["http 429"],
        "retry_details": ["http 429 on product .js, retry-after 60s"],
        "elapsed_s": 2048.9,
        "late_retry": None,
        "witness_deferred": "recovered",
        "witness_skipped": None,
        "content_flags": {},
        "jsonld_disagrees": [],
        "currencies": ["USD"],
        "request_log": [
            [0.1, "robots.txt", "200"],
            [19.5, "products.json", "200"],
            [36.5, "product .js", "429"],
            [126.7, "product .js", "200"],
            [2035.7, "product .js", "200"],
            [2048.9, "product page", "200"],
        ],
        "witnesses": [
            {
                "currencies": ["USD"],
                "first_diff": None,
                "handle": "black-circle-pocket-logo-t-shirt",
                "js": "match",
                "js_compared": 6,
                "js_price_diffs": 0,
                "js_stock_diffs": 0,
                "jsonld": "match",
                "jsonld_compared": 6,
                "jsonld_price_diffs": 0,
                "jsonld_stock_diffs": 0,
                "product_id": 6640445292694,
                "theme_currency": "USD",
            }
        ],
    }


def _day(n: int, stores: int = 300) -> dict[str, Any]:
    """Day ``n`` of a year at ``stores`` stores: every tenth day half the stores are not
    updated (a bad day like 5 Dec), otherwise 3 %."""
    at = DAY0 + timedelta(days=n)
    failing = stores // 2 if n % 10 == 0 else stores * 3 // 100
    reports = [_store(i, ok=i >= failing) for i in range(stores)]
    return {
        "run_id": at.strftime("%Y%m%dT%H%M%SZ"),
        "started_at": at.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "finished_at": (at + timedelta(minutes=95)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "status": "partial",
        "stores_total": stores,
        "stores_ok": stores - failing,
        "rows_observed": 900 * (stores - failing),
        "rows_live": 900 * stores,
        "rows_published": 900 * (stores - failing),
        "rows_carried": 900 * failing,
        "published": [s["store_id"] for s in reports if s["status"] == "ok"],
        "stores_not_updated": [
            {
                "store_id": s["store_id"],
                "status": "failed",
                "reason": "retries exhausted: http 429",
                "last_ok_at": "2026-12-04T06:17:11Z",
            }
            for s in reports
            if s["status"] != "ok"
        ],
        "events": {"price_down": 400, "price_up": 200, "new": 30},
        "guard": {"keys": [], "holds": [], "held_stores": [], "matched": 270000},
        "stores": reports,
        "reject_examples": {},
    }


def test_a_simulated_year_at_300_stores_keeps_every_file_small() -> None:
    year = 0
    worst_line = 0
    worst_detail = 0
    for n in range(365):
        line, detail = split_record(Path("data"), _day(n))
        size = len(json.dumps(line, sort_keys=True, separators=(",", ":"))) + 1
        year += size
        worst_line = max(worst_line, size)
        worst_detail = max(worst_detail, len(json.dumps(detail, separators=(",", ":"))))
    assert worst_line < 40_000
    assert worst_detail < 1_000_000  # one file per run, never near GitHub's limits
    assert year < 10 * 1024 * 1024  # "no file over 10 MB" after a year
    assert 3 * year < RUN_LOG_ALERT_BYTES  # three years at 300 stores stay under the alert


def test_each_run_records_the_log_size_and_writes_its_detail(tmp_path: Path) -> None:
    data = tmp_path / "data"
    for n in range(12):
        line = append_run(data, _day(n))
        assert line["run_log"]["bytes"] == (data / "runs.jsonl").stat().st_size
        detail = detail_path(data, line)
        assert line["run_log"]["detail_bytes"] == detail.stat().st_size
        assert detail.stat().st_size < 1_000_000
    assert len(list((data / "runs").glob("2026/*.json"))) == 12
    assert len(read_runs(data)) == 12


def test_the_daily_run_alerts_at_30_mb_and_still_publishes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = RunConfig(stores=tmp_path / "stores.yml", data=tmp_path / "data")
    code, rec = process(cfg, [fetched("a", catalog(3), DAY0)], DAY0, time.monotonic())
    assert code == EXIT_OK
    assert rec["run_log"]["bytes"] == (cfg.data / "runs.jsonl").stat().st_size
    assert not needs_alert(code, rec)
    # A log at the limit: same run, same exit code (the workflow commits), an alert.
    big = {**rec, "run_log": {**rec["run_log"], "bytes": RUN_LOG_ALERT_BYTES}}
    assert needs_alert(EXIT_OK, big)
    assert "- run log data/runs.jsonl is 30.0 MB, at or over the 30 MB alert" in render(
        EXIT_OK, big, None
    )
    monkeypatch.setattr("pricemon.outputs.RUN_LOG_ALERT_BYTES", 100)
    monkeypatch.setattr("pricemon.alert.RUN_LOG_ALERT_BYTES", 100)
    code, rec = process(cfg, [fetched("a", catalog(3), DAY0 + timedelta(days=1))],
                        DAY0 + timedelta(days=1), time.monotonic())  # fmt: skip
    assert code == EXIT_OK
    assert rec["status"] == "ok"
    assert needs_alert(code, read_runs(cfg.data)[-1])


def test_old_request_detail_is_dropped_after_60_days(tmp_path: Path) -> None:
    data = tmp_path / "data"
    for n in (0, 10, 20, 24, 50):
        append_run(data, _day(n, stores=3))
    # The run of day 85 drops the request detail of runs over 60 days old (days 20 and
    # 24), looking only 14 days back from there: days 0 and 10 stay as they are.
    append_run(data, _day(85, stores=3))
    runs = {r["run_id"][:8]: r for r in read_runs(data, detail=True)}

    def has_requests(day: str) -> bool:
        return all("request_log" in s and "witnesses" in s for s in runs[day]["stores"])

    assert REQUEST_DETAIL_DAYS == 60
    assert not has_requests("20260121")  # day 20
    assert not has_requests("20260125")  # day 24
    assert has_requests("20260220")  # day 50
    assert has_requests("20260327")  # day 85
    assert has_requests("20260101")  # day 0, before the window
    assert has_requests("20260111")  # day 10, before the window
    pruned = json.loads((data / runs["20260121"]["detail"]).read_text())
    assert pruned["request_detail_dropped"] is True
    assert [s["status"] for s in pruned["stores"]] == ["failed", "ok", "ok"]
    assert [s["variants"] for s in pruned["stores"]] == [900, 900, 900]
