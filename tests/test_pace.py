"""Per-store pace memory (D-056): a store that answered 429 starts its next run at a
slower pace and late in its shard; the slower pace ends after 3 clean runs."""

from __future__ import annotations

import asyncio
import json
import time
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

import pricemon.run as run_mod
from pricemon.fetch import StoreFetch
from pricemon.pace import (
    BASE_DELAY_S,
    MAX_DELAY_S,
    PaceState,
    hit_rate_limit,
    load_pace,
    save_pace,
    update_pace,
)
from pricemon.polite import EdgeGuard, StoreSession
from pricemon.run import RunConfig, fetch_all, process
from pricemon.stores import Store
from tests.test_outputs import catalog, fetched

DAY1 = datetime(2026, 12, 1, 6, 17, tzinfo=UTC)


def day(n: int) -> datetime:
    return DAY1 + timedelta(days=n)


def throttled(store: str, at: datetime, *, failed: bool = False) -> StoreFetch:
    """A store that answered 429: read in the end, or failed with retries exhausted."""
    f = fetched(store, catalog(3), at)
    f.retry_causes = ["http 429", "http 429"]
    f.retries = 2
    if failed:
        f.status, f.reason, f.products = "failed", "retries exhausted: http 429", []
    return f


def test_a_429_doubles_the_store_delay_for_the_next_run_up_to_a_cap() -> None:
    state = PaceState()
    expected = [BASE_DELAY_S * 2, BASE_DELAY_S * 4, BASE_DELAY_S * 8, MAX_DELAY_S]
    for n, want in enumerate(expected):
        update_pace(state, [throttled("takeya", day(n), failed=n % 2 == 1)], day(n))
        assert state.delay_for("takeya") == min(want, MAX_DELAY_S)
    assert state.delay_for("other") == BASE_DELAY_S
    assert state.slowed_ids() == {"takeya"}


def test_the_slow_pace_ends_after_three_clean_runs() -> None:
    state = PaceState()
    update_pace(state, [throttled("takeya", day(0))], day(0))
    for n in (1, 2):
        update_pace(state, [fetched("takeya", catalog(3), day(n))], day(n))
        assert state.delay_for("takeya") == BASE_DELAY_S * 2
    update_pace(state, [fetched("takeya", catalog(3), day(3))], day(3))
    assert state.delay_for("takeya") == BASE_DELAY_S
    assert "takeya" not in state.stores  # nothing left to remember


def test_a_429_between_clean_runs_starts_the_count_again() -> None:
    state = PaceState()
    update_pace(state, [throttled("takeya", day(0))], day(0))
    update_pace(state, [fetched("takeya", catalog(3), day(1))], day(1))
    update_pace(state, [fetched("takeya", catalog(3), day(2))], day(2))
    update_pace(state, [throttled("takeya", day(3))], day(3))
    assert state.delay_for("takeya") == BASE_DELAY_S * 4
    for n in (4, 5):
        update_pace(state, [fetched("takeya", catalog(3), day(n))], day(n))
    assert state.delay_for("takeya") == BASE_DELAY_S * 4


def test_a_store_not_read_because_the_run_halted_keeps_its_pace() -> None:
    state = PaceState()
    update_pace(state, [throttled("takeya", day(0))], day(0))
    halted = StoreFetch(store_id="takeya", host="takeya.example", observed_at=day(1))
    halted.reason = "run halted: edge throttling persisted (8 429s in a row) (robots.txt)"
    update_pace(state, [halted], day(1))
    assert state.delay_for("takeya") == BASE_DELAY_S * 2
    assert state.stores["takeya"].clean_runs == 0


def test_what_counts_as_a_rate_limit() -> None:
    assert hit_rate_limit(throttled("a", DAY1))
    f = fetched("a", catalog(1), DAY1)
    f.retry_causes = ["http 503"]
    assert hit_rate_limit(f)
    f.retry_causes = ["network error: ConnectError"]
    assert not hit_rate_limit(f)
    halted = StoreFetch(store_id="a", host="a.example", observed_at=DAY1)
    halted.reason = "run halted: edge throttling persisted (8 429s in a row)"
    assert not hit_rate_limit(halted)


def test_the_pace_file_round_trips_and_a_broken_file_starts_empty(tmp_path: Path) -> None:
    state = PaceState()
    update_pace(state, [throttled("takeya", day(0))], day(0))
    save_pace(tmp_path, state, day(0))
    back = load_pace(tmp_path)
    assert back.stores == state.stores
    payload = json.loads((tmp_path / "pace.json").read_text())
    assert payload["updated_at"] == "2026-12-01T06:17:00Z"
    (tmp_path / "pace.json").write_text("{not json")
    assert load_pace(tmp_path).stores == {}
    assert load_pace(tmp_path / "missing").stores == {}


def test_process_remembers_the_pace_in_the_committed_state_file(tmp_path: Path) -> None:
    cfg = RunConfig(stores=tmp_path / "stores.yml", data=tmp_path / "data")
    _, rec = process(
        cfg,
        [throttled("takeya", DAY1), fetched("gir", catalog(3), DAY1)],
        DAY1,
        time.monotonic(),
    )
    state = load_pace(cfg.data)
    assert state.delay_for("takeya") == BASE_DELAY_S * 2
    assert state.delay_for("gir") == BASE_DELAY_S
    assert rec["pace"]["slower_next_run"] == {"takeya": BASE_DELAY_S * 2}


def _store(sid: str) -> Store:
    return Store(sid, sid.title(), "audio", f"{sid}.example", "no_ban")


def test_a_slowed_store_is_read_last_in_its_shard_at_its_slower_pace(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[tuple[str, float, float]] = []

    async def fake_fetch_store(
        session: StoreSession, store: Store, d: date, plan: object = None
    ) -> StoreFetch:
        seen.append((store.id, session.config.delay_s, session.config.backoff_base_s))
        return fetched(store.id, catalog(1), DAY1)

    monkeypatch.setattr(run_mod, "fetch_store", fake_fetch_store)
    stores = [_store(s) for s in ("aa", "bb", "cc", "dd", "ee")]
    order = [s.id for s in run_mod.daily_order(stores, DAY1.date())]
    slowed = order[0]  # first in the day's order without pace memory
    cfg = RunConfig(stores=Path("x"), data=Path("x"), concurrency=1)
    cfg.store_delays = {slowed: 16.0}
    edge = EdgeGuard(interval_s=0.0, jitter_s=0.0)
    out = asyncio.run(fetch_all(stores, cfg, DAY1.date(), edge))
    assert [f.store_id for f in out] == [s.id for s in stores]  # list order kept
    assert [s for s, _, _ in seen] == [*order[1:], slowed]
    by_id: dict[str, Any] = {s: (d, b) for s, d, b in seen}
    assert by_id[slowed] == (16.0, cfg.polite.backoff_base_s * 16.0 / cfg.polite.delay_s)
    assert by_id[order[1]] == (cfg.polite.delay_s, cfg.polite.backoff_base_s)


def test_a_shard_starts_with_the_remembered_pace(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.test_shards import _write_stores

    stores_path = tmp_path / "stores.yml"
    _write_stores(stores_path, 3)
    data = tmp_path / "data"
    state = PaceState()
    update_pace(state, [throttled("s1", day(0))], day(0))
    save_pace(data, state, day(0))
    seen: list[dict[str, float]] = []

    async def fake(
        stores: list[Store], cfg: RunConfig, d: Any, edge: EdgeGuard | None = None
    ) -> list[StoreFetch]:
        seen.append(dict(cfg.store_delays))
        return [fetched(s.id, catalog(1), day(1)) for s in stores]

    monkeypatch.setattr(run_mod, "fetch_all", fake)
    out = tmp_path / "fetch-1.json"
    cfg = RunConfig(stores=stores_path, data=data, shard=(1, 1), fetch_out=out, run_at=day(1))
    assert run_mod.run(cfg) == 0
    assert seen == [{"s1": BASE_DELAY_S * 2}]
