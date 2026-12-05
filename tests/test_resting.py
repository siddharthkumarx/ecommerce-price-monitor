"""Resting stores (D-056): a store that fails with rate limits in 3 runs in a row
rests for 7 days. It is not read, keeps its last good prices, is shown as resting and
counted apart, and is read again after 7 days. Only a non-resting store that fails
makes a run partial."""

from __future__ import annotations

import json
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

import pricemon.run as run_mod
from pricemon.fetch import StoreFetch
from pricemon.outputs import read_runs
from pricemon.pace import REST_DAYS, PaceState, load_pace, rate_limit_failure, update_pace
from pricemon.polite import EdgeGuard
from pricemon.run import EXIT_OK, EXIT_PARTIAL, RunConfig, process, run
from pricemon.stores import Store
from tests.test_outputs import catalog, fetched
from tests.test_shards import _write_stores

DAY0 = datetime(2026, 12, 1, 6, 17, tzinfo=UTC)


def day(n: float) -> datetime:
    return DAY0 + timedelta(days=n)


def limited(store: str, at: datetime) -> StoreFetch:
    f = StoreFetch(store_id=store, host=f"{store}.example", observed_at=at)
    f.reason = "retries exhausted: http 429"
    f.retry_causes = ["http 429"] * 3
    return f


def blocked(store: str, at: datetime) -> StoreFetch:
    return fetched(store, [], at, status="failed")  # blocked: http 403


def ok(store: str, at: datetime) -> StoreFetch:
    return fetched(store, catalog(25), at)


def go(cfg: RunConfig, fetches: list[StoreFetch], at: datetime) -> tuple[int, dict[str, Any]]:
    return process(cfg, fetches, at, time.monotonic())


def cfg_for(tmp_path: Path) -> RunConfig:
    return RunConfig(stores=tmp_path / "stores.yml", data=tmp_path / "data")


def test_three_rate_limited_runs_in_a_row_put_a_store_to_rest(tmp_path: Path) -> None:
    cfg = cfg_for(tmp_path)
    for n in (0, 1):
        code, rec = go(cfg, [ok("gir", day(n)), limited("takeya", day(n))], day(n))
        assert (code, rec["status"]) == (EXIT_PARTIAL, "partial")
        assert rec["stores_resting"] == []
    code, rec = go(cfg, [ok("gir", day(2)), limited("takeya", day(2))], day(2))
    assert (code, rec["status"]) == (EXIT_OK, "ok")
    assert rec["stores_not_updated"] == []
    assert rec["stores_resting"] == [
        {
            "store_id": "takeya",
            "status": "resting",
            "reason": "resting (rate-limited): retries exhausted: http 429 in 3 runs in a row",
            "since": "2026-12-03T06:17:00Z",
            "until": "2026-12-10T06:17:00Z",
            "new": True,
            "last_ok_at": None,  # never read completely in these runs (D-061)
        }
    ]
    assert rec["stores_ok"] == 1
    assert rec["stores_total"] == 2
    # Its last good rows stay live: the resting store keeps its old prices.
    assert load_pace(cfg.data).resting_until("takeya", day(3)) == day(2 + REST_DAYS)


def test_a_clean_read_starts_the_count_again(tmp_path: Path) -> None:
    cfg = cfg_for(tmp_path)
    plan = [limited, limited, ok, limited, limited]
    for n, make in enumerate(plan):
        _, rec = go(cfg, [make("takeya", day(n))], day(n))
        assert rec["stores_resting"] == []


@pytest.mark.parametrize("other", [blocked, "halted", "not read"])
def test_blocks_halts_and_unread_stores_never_count_towards_rest(other: Any) -> None:
    state = PaceState()
    for n in range(5):
        if callable(other):
            f = other("takeya", day(n))
        else:
            f = StoreFetch(store_id="takeya", host="t.example", observed_at=day(n))
            f.reason = (
                "run halted: edge throttling persisted (8 429s in a row) (robots.txt)"
                if other == "halted"
                else "not read: its shard did not finish"
            )
        assert not rate_limit_failure(f)
        assert update_pace(state, [f], day(n)) == []
    assert state.resting_ids(day(5)) == set()


def test_a_long_retry_after_counts_as_a_rate_limit() -> None:
    f = StoreFetch(store_id="a", host="a.example", observed_at=DAY0)
    f.reason = "http 429, Retry-After 600s too long"
    assert rate_limit_failure(f)
    f.reason = "blocked: cloudflare challenge (http 429)"
    assert not rate_limit_failure(f)


def test_another_failure_still_makes_the_run_partial(tmp_path: Path) -> None:
    cfg = cfg_for(tmp_path)
    for n in range(3):
        go(cfg, [ok("gir", day(n)), limited("takeya", day(n))], day(n))
    resting = StoreFetch(store_id="takeya", host="takeya.example", observed_at=day(3))
    resting.status, resting.reason = "resting", "resting (rate-limited) until 10 Dec 2026"
    code, rec = go(cfg, [blocked("gir", day(3)), resting], day(3))
    assert (code, rec["status"]) == (EXIT_PARTIAL, "partial")
    assert [s["store_id"] for s in rec["stores_not_updated"]] == ["gir"]
    assert [s["store_id"] for s in rec["stores_resting"]] == ["takeya"]
    assert rec["stores_resting"][0]["new"] is False
    total = rec["stores_ok"] + len(rec["stores_not_updated"]) + len(rec["stores_resting"])
    assert total == rec["stores_total"]


def _rest(data: Path, store: str) -> None:
    cfg = RunConfig(stores=Path("none.yml"), data=data)
    for n in range(3):
        go(cfg, [limited(store, day(n))], day(n))


def _shard(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, at: datetime
) -> tuple[list[list[str]], dict[str, Any]]:
    stores_path = tmp_path / "stores.yml"
    _write_stores(stores_path, 3)
    calls: list[list[str]] = []

    async def fake(
        stores: list[Store], cfg: RunConfig, d: Any, edge: EdgeGuard | None = None
    ) -> list[StoreFetch]:
        calls.append([s.id for s in stores])
        return [ok(s.id, at) for s in stores]

    monkeypatch.setattr(run_mod, "fetch_all", fake)
    out = tmp_path / "fetch-1.json"
    data = tmp_path / "data"
    assert run(RunConfig(stores_path, data, shard=(1, 1), fetch_out=out, run_at=at)) == 0
    assert run(RunConfig(stores_path, data, fetch_in=[out], run_at=at)) == 0
    # The slim line with its per-store reports from its detail file (D-066).
    record = read_runs(data, detail=True)[-1]
    return calls, record


def test_a_resting_store_is_not_read_and_is_shown_as_resting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _rest(tmp_path / "data", "s1")
    calls, record = _shard(tmp_path, monkeypatch, day(5))
    assert calls == [["s0", "s2"]]
    assert record["status"] == "ok"
    assert record["stores_ok"] == 2
    assert record["stores_total"] == 3
    assert [s["store_id"] for s in record["stores_resting"]] == ["s1"]
    by_id = {s["store_id"]: s for s in record["stores"]}
    assert by_id["s1"]["status"] == "resting"
    assert by_id["s1"]["requests"] == 0
    assert by_id["s1"]["reason"] == "resting (rate-limited) until 10 Dec 2026"


def test_a_resting_store_is_read_again_after_seven_days(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _rest(tmp_path / "data", "s1")
    calls, record = _shard(tmp_path, monkeypatch, day(2 + REST_DAYS))
    assert calls == [["s0", "s1", "s2"]]
    assert record["stores_resting"] == []
    assert load_pace(tmp_path / "data").resting_ids(day(20)) == set()


def test_a_store_still_rate_limited_after_its_rest_rests_again(tmp_path: Path) -> None:
    cfg = cfg_for(tmp_path)
    for n in range(3):
        go(cfg, [limited("takeya", day(n))], day(n))
    back = day(2 + REST_DAYS)
    code, rec = go(cfg, [limited("takeya", back)], back)
    assert code == EXIT_OK
    assert rec["stores_resting"][0]["until"] == "2026-12-17T06:17:00Z"


def test_a_store_of_a_missing_shard_that_rests_is_still_resting(tmp_path: Path) -> None:
    stores_path = tmp_path / "stores.yml"
    _write_stores(stores_path, 2)
    _rest(tmp_path / "data", "s1")
    at = day(4)
    shard_file = tmp_path / "fetch-1.json"
    shard_file.write_text(
        json.dumps(
            {
                "run_at": "2026-12-05T06:17:00Z",
                "shard": [1, 2],
                "stores": ["s0"],
                "duration_s": 1.0,
                "edge": {"throttle_events": 0, "cooldown_s": 0, "final_interval_s": 3.0},
                "fetches": [ok("s0", at).to_json()],
            }
        )
    )
    cfg = RunConfig(stores_path, tmp_path / "data", fetch_in=[shard_file], run_at=at)
    assert run(cfg) == 0
    record = json.loads((tmp_path / "data" / "runs.jsonl").read_text().splitlines()[-1])
    assert [s["store_id"] for s in record["stores_resting"]] == ["s1"]
