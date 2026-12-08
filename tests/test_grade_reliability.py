"""Grade review of 9 Dec 2026 (docs/reviews/2026-12-09-grade.md), run reliability.

G-01: one malformed product must fail one store, never a shard or the run.
G-10: a run already recorded is not processed a second time.
G-11: every step of a run lists the stores of the run's own start date.
G-12: a run that crashes before its record is written leaves the data as it was.
G-13: a new store's missed runs are counted from the run that first listed it.
G-16: the run log and the status are written whole or not at all.
"""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from pricemon import outputs
from pricemon import run as run_mod
from pricemon.alert import needs_alert, render
from pricemon.fetch import UNEXPECTED, StoreFetch, fetch_store
from pricemon.health import store_health
from pricemon.history import connect, load_snapshot, merge
from pricemon.normalize import normalize_products, slim_product
from pricemon.outputs import append_run, read_runs, write_status
from pricemon.polite import PoliteConfig
from pricemon.run import EXIT_CRASHED, EXIT_OK, EXIT_PARTIAL, RunConfig, process, write_shard
from pricemon.stores import load_stores
from pricemon.witness import price_to_cents
from tests.fakes import session_for
from tests.test_fetch import DAY, SHOP, STORE, shop
from tests.test_outputs import catalog, fetched

D0 = datetime(2026, 12, 1, 6, 17, tzinfo=UTC)
Mutation = Callable[[dict[str, Any]], None]


def _variant(**fields: Any) -> Mutation:
    def apply(data: dict[str, Any]) -> None:
        data["products"][0]["variants"][0].update(fields)

    return apply


def _products(**fields: Any) -> Mutation:
    def apply(data: dict[str, Any]) -> None:
        for p in data["products"]:
            p.update(fields)

    return apply


# Values a catalog answer can hold when a store, an app or a proxy in front of it is
# broken. Each one stopped a shard or the whole run before the fix.
MALFORMED: dict[str, Mutation] = {
    "variant id is a list": _variant(id=[1]),
    "variant id is an object": _variant(id={"a": 1}),
    "variant id over 63 bits": _variant(id=10**30),
    "available is an object": _variant(available={}),
    "available is a list": _variant(available=[]),
    "price is Infinity": _variant(price="Infinity"),
    "price is 1e400": _variant(price="1e400"),
    "price has 30 digits": _variant(price="9" * 30),
    "was price is Infinity": _variant(compare_at_price="Infinity"),
    "product id is text": _products(id="abc"),
    "product id is an object": _products(id={"x": 1}),
    "product id over 63 bits": _products(id=10**30),
    "tags are numbers": _products(tags=[1, 2]),
    "variants is a number": _products(variants=5),
}


def _mutated(change: Mutation) -> Callable[[str, str], str]:
    def mutate(path: str, body: str) -> str:
        if path != "/products.json":
            return body
        data = json.loads(body)
        if data.get("products"):
            change(data)
        return json.dumps(data)

    return mutate


# The cases whose one bad row is rejected by validation while the store's other rows
# stay (the fixture shop has 5 rows).
ONE_ROW_REJECTED = {
    "variant id is a list",
    "variant id is an object",
    "variant id over 63 bits",
    "available is an object",
    "available is a list",
    "price is Infinity",
    "price is 1e400",
    "price has 30 digits",
}


@pytest.mark.parametrize("name", sorted(MALFORMED))
def test_a_malformed_catalog_never_raises(name: str) -> None:
    session, _, _ = session_for(
        shop(_mutated(MALFORMED[name])),
        base_url=STORE.base_url,
        config=PoliteConfig(delay_s=1, jitter_s=0),
    )
    out = asyncio.run(fetch_store(session, STORE, DAY))
    assert out.status in ("ok", "failed", "mismatch"), out.reason
    assert not (out.reason or "").startswith(UNEXPECTED), out.reason
    rows, stats = normalize_products(STORE.id, out.products, datetime.now(UTC))
    con = connect()
    load_snapshot(con, None)
    merge(con, rows, {STORE.id}, datetime.now(UTC))
    if name in ONE_ROW_REJECTED:
        assert (stats.rows, stats.rejected) == (4, 1), name
    if name == "was price is Infinity":
        # The row stays (D-007); the unreadable "was" price is dropped and counted.
        clean = json.loads((SHOP / "products_page1.json").read_text())["products"]
        _, base = normalize_products(STORE.id, [slim_product(p) for p in clean], datetime.now(UTC))
        assert (stats.rows, stats.rejected) == (5, 0)
        assert stats.compare_at_ignored == base.compare_at_ignored + 1


def test_a_price_that_is_not_a_finite_amount_is_no_price() -> None:
    assert price_to_cents("Infinity") is None
    assert price_to_cents("-Infinity") is None
    assert price_to_cents("NaN") is None
    assert price_to_cents("1e400") is None
    assert price_to_cents("9" * 30) is None
    assert price_to_cents({"amount": "1.00"}) is None  # type: ignore[arg-type]
    assert price_to_cents("19.99") == 1999
    assert price_to_cents(19.99) == 1999
    assert price_to_cents("0.00") == 0


def test_an_unexpected_error_fails_that_store_only(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*_: Any, **__: Any) -> dict[str, list[str]]:
        raise RuntimeError("a bug nobody thought of, with <store text>")

    monkeypatch.setattr("pricemon.fetch.screen_content", boom)
    session, _, _ = session_for(
        shop(), base_url=STORE.base_url, config=PoliteConfig(delay_s=1, jitter_s=0)
    )
    out = asyncio.run(fetch_store(session, STORE, DAY))
    assert out.status == "failed"
    # The reason names the error type and where, never the store's own text.
    assert out.reason is not None
    assert out.reason.startswith(f"{UNEXPECTED}: RuntimeError at fetch.py:")
    assert "store text" not in out.reason
    assert out.products == []


def _stores_yml(path: Path, ids: list[str]) -> Path:
    path.write_text(
        "stores:\n"
        + "".join(
            f"  - {{id: {i}, name: Store {i}, category: home, host: {i}.example, terms: no_ban}}\n"
            for i in ids
        )
    )
    return path


def test_a_store_that_breaks_validation_fails_alone_and_is_alerted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ids = [f"s{i}" for i in range(12)]
    cfg = RunConfig(stores=_stores_yml(tmp_path / "stores.yml", ids), data=tmp_path / "data")

    def poisoned(store_id: str, products: list[dict[str, Any]], at: datetime) -> Any:
        if store_id == "s3":
            raise TypeError("unhashable type: 'list'")
        return normalize_products(store_id, products, at)

    monkeypatch.setattr("pricemon.run.normalize_products", poisoned)
    code, rec = process(
        cfg, [fetched(i, catalog(3, "40.00"), D0) for i in ids], D0, time.monotonic()
    )
    assert (code, rec["status"]) == (EXIT_PARTIAL, "partial")
    assert rec["stores_ok"] == 11
    assert sorted(rec["published"]) == sorted(i for i in ids if i != "s3")
    (entry,) = rec["stores_not_updated"]
    assert entry["store_id"] == "s3"
    assert entry["reason"].startswith(f"{UNEXPECTED} while validating: TypeError")
    # 11 of 12 is over 90 %, yet the owner hears of it: it is a bug, not a bad day.
    assert needs_alert(code, rec)
    assert "s3" in render(code, rec, None)


# --- G-10 ---------------------------------------------------------------------------


def _shard_file(path: Path, run_at: datetime, fetches: list[StoreFetch]) -> Path:
    payload = {
        "run_at": outputs.iso(run_at),
        "shard": [1, 1],
        "stores": [f.store_id for f in fetches],
        "duration_s": 1.0,
        "edge": {
            "runner_refused": False,
            "throttle_events": 0,
            "witness_pauses": 0,
            "class_throttles": {},
            "cooldown_s": 0.0,
            "final_interval_s": 3.0,
            "halted_reason": None,
        },
        "fetches": [f.to_json() for f in fetches],
    }
    path.write_text(json.dumps(payload))
    return path


def test_a_run_already_recorded_is_not_processed_again(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ids = ["a", "b", "c"]
    stores = _stores_yml(tmp_path / "stores.yml", ids)
    day1 = D0 + timedelta(days=1)

    def run_once(at: datetime, price: str) -> int:
        shard = _shard_file(
            tmp_path / "fetch-1.json", at, [fetched(i, catalog(3, price), at) for i in ids]
        )
        cfg = RunConfig(stores=stores, data=tmp_path / "data", fetch_in=[shard], run_at=at)
        return run_mod.run(cfg)

    assert run_once(D0, "40.00") == EXIT_OK
    assert run_once(day1, "45.00") == EXIT_OK
    before = (tmp_path / "data" / "runs.jsonl").read_bytes()
    snapshot = (tmp_path / "data" / "latest" / "snapshot.csv").read_bytes()
    capsys.readouterr()
    # "Re-run failed jobs" on the run job: the same shard files, the same run.
    assert run_once(day1, "45.00") == EXIT_OK
    assert "already recorded" in capsys.readouterr().out
    assert (tmp_path / "data" / "runs.jsonl").read_bytes() == before
    assert (tmp_path / "data" / "latest" / "snapshot.csv").read_bytes() == snapshot
    runs = read_runs(tmp_path / "data")
    assert [r["run_id"] for r in runs] == ["20261201T061700Z", "20261202T061700Z"]
    assert sum(runs[-1]["events"].values()) == 9


def test_a_crashed_run_can_be_processed_again(tmp_path: Path) -> None:
    ids = ["a", "b"]
    stores = _stores_yml(tmp_path / "stores.yml", ids)
    data = tmp_path / "data"
    append_run(
        data,
        {"run_id": "20261201T061700Z", "started_at": outputs.iso(D0), "status": "crashed"},
    )
    shard = _shard_file(
        tmp_path / "fetch-1.json", D0, [fetched(i, catalog(2, "40.00"), D0) for i in ids]
    )
    cfg = RunConfig(stores=stores, data=data, fetch_in=[shard], run_at=D0)
    assert run_mod.run(cfg) == EXIT_OK
    assert [r["status"] for r in read_runs(data)] == ["crashed", "ok"]


# --- G-11 ---------------------------------------------------------------------------


def _start_yml(tmp_path: Path) -> Path:
    ids = [f"s{i:02d}" for i in range(30)]
    stores = _stores_yml(tmp_path / "stores.yml", ids)
    (tmp_path / "store-start.yml").write_text(
        "start_on:\n  2026-12-14:\n" + "".join(f"    - {i}\n" for i in ids[20:])
    )
    return stores


def test_every_shard_of_a_run_splits_the_store_list_of_its_start_date(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A run started on 13 Dec whose later shards run after midnight UTC still reads
    the 13 Dec list: no store twice, none left out (D-033, D-076)."""
    stores = _start_yml(tmp_path)
    run_at = datetime(2026, 12, 13, 23, 40, tzinfo=UTC)
    seen: dict[int, list[str]] = {}

    async def fake_fetch_all(
        to_read: list[Any], cfg: RunConfig, day: Any, edge: Any = None, client: Any = None
    ) -> list[StoreFetch]:
        return [fetched(s.id, catalog(1), run_at) for s in to_read]

    monkeypatch.setattr(run_mod, "fetch_all", fake_fetch_all)

    class Clock(datetime):
        current = run_at

        @classmethod
        def now(cls, tz: Any = None) -> Clock:
            return cls.fromtimestamp(cls.current.timestamp(), tz or UTC)

    monkeypatch.setattr("pricemon.stores.datetime", Clock)
    for k, wall in ((1, run_at), (2, run_at + timedelta(minutes=40))):
        Clock.current = wall  # shard 2 starts at 00:20 UTC on 14 Dec
        cfg = RunConfig(
            stores=stores, data=tmp_path / "data", shard=(k, 2), fetch_out=tmp_path / f"f{k}.json"
        )
        assert write_shard(cfg, run_at) == EXIT_OK
        seen[k] = json.loads((tmp_path / f"f{k}.json").read_text())["stores"]
    assert len(seen[1]) == len(seen[2]) == 10
    assert not set(seen[1]) & set(seen[2])
    listed_13 = {s.id for s in load_stores(stores, on=date(2026, 12, 13))}
    assert set(seen[1]) | set(seen[2]) == listed_13

    # The process step, also after midnight, lists the same 20 stores.
    Clock.current = run_at + timedelta(minutes=80)
    cfg = RunConfig(
        stores=stores,
        data=tmp_path / "data",
        fetch_in=[tmp_path / "f1.json", tmp_path / "f2.json"],
        run_at=run_at,
    )
    assert run_mod.run(cfg) == EXIT_OK
    (rec,) = read_runs(tmp_path / "data")
    assert (rec["stores_total"], rec["stores_ok"]) == (20, 20)
    assert rec["stores_not_updated"] == []


# --- G-12 ---------------------------------------------------------------------------


def test_a_crash_after_the_snapshot_write_leaves_the_data_as_it_was(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ids = ["a", "b"]
    cfg = RunConfig(stores=_stores_yml(tmp_path / "stores.yml", ids), data=tmp_path / "data")
    process(cfg, [fetched(i, catalog(3, "40.00"), D0) for i in ids], D0, time.monotonic())
    data = cfg.data
    watched = [
        data / "latest" / "snapshot.csv",
        data / "changes" / "2026" / "2026-12-01.csv",
        data / "pace.json",
        data / "currency.json",
    ]
    before = {p: p.read_bytes() for p in watched}
    later = D0 + timedelta(hours=6)  # the same UTC day: its change log already exists

    def boom(*_: Any, **__: Any) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(run_mod, "save_currency", boom)
    shard = _shard_file(
        tmp_path / "fetch-1.json", later, [fetched(i, catalog(3, "45.00"), later) for i in ids]
    )
    crashed = RunConfig(stores=cfg.stores, data=data, fetch_in=[shard], run_at=later)
    assert run_mod.run(crashed) == EXIT_CRASHED
    assert {p: p.read_bytes() for p in watched} == before
    runs = read_runs(data)
    assert [r["status"] for r in runs] == ["ok", "crashed"]
    assert "OSError" in runs[-1]["error"]

    # A crash on a day with no change log yet removes the file the run started.
    next_day = D0 + timedelta(days=1)
    shard = _shard_file(
        tmp_path / "fetch-1.json",
        next_day,
        [fetched(i, catalog(3, "45.00"), next_day) for i in ids],
    )
    crashed = RunConfig(stores=cfg.stores, data=data, fetch_in=[shard], run_at=next_day)
    assert run_mod.run(crashed) == EXIT_CRASHED
    assert not (data / "changes" / "2026" / "2026-12-02.csv").exists()
    assert {p: p.read_bytes() for p in watched} == before


def test_a_crash_whose_undo_fails_too_is_still_recorded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review L6: the disk is still full when the run puts its files back. The crash is
    recorded all the same, names what was not put back, and leaves no half-written
    copy for the data commit to pick up."""
    ids = ["a", "b"]
    cfg = RunConfig(stores=_stores_yml(tmp_path / "stores.yml", ids), data=tmp_path / "data")
    process(cfg, [fetched(i, catalog(3, "40.00"), D0) for i in ids], D0, time.monotonic())
    later = D0 + timedelta(hours=6)

    def boom(*_: Any, **__: Any) -> None:
        raise OSError("disk full")

    replace = Path.replace

    def full(self: Path, target: Any) -> Path:
        if self.name.endswith(".undo"):
            raise OSError("disk full")
        return replace(self, target)

    monkeypatch.setattr(run_mod, "save_currency", boom)
    monkeypatch.setattr(Path, "replace", full)
    shard = _shard_file(
        tmp_path / "fetch-1.json", later, [fetched(i, catalog(3, "45.00"), later) for i in ids]
    )
    crashed = RunConfig(stores=cfg.stores, data=cfg.data, fetch_in=[shard], run_at=later)
    assert run_mod.run(crashed) == EXIT_CRASHED
    last = read_runs(cfg.data)[-1]
    assert last["status"] == "crashed"
    assert "OSError: disk full" in last["error"]
    assert "not put back: snapshot.csv" in last["error"]
    assert [p.name for p in cfg.data.rglob("*.undo")] == []


# --- G-13 ---------------------------------------------------------------------------


def _record(day: int, published: list[str], missing: tuple[str, ...] = ()) -> dict[str, Any]:
    return {
        "run_id": f"r{day:02d}",
        "started_at": outputs.iso(D0 + timedelta(days=day)),
        "status": "partial" if missing else "ok",
        "published": published,
        "stores_not_updated": [{"store_id": s} for s in missing],
        "stores_resting": [],
    }


def test_a_new_store_that_fails_its_first_read_is_not_stale() -> None:
    old = ["a", "b", "c"]
    runs = [_record(d, old) for d in range(10)]
    runs.append(_record(10, old, missing=("new",)))
    health = store_health(runs, [*old, "new"])
    assert (health["new"].state, health["new"].missed_runs) == ("healthy", 1)
    # Three runs in a row from its first listing make it stale, as for any store.
    runs += [_record(d, old, missing=("new",)) for d in (11, 12)]
    health = store_health(runs, [*old, "new"])
    assert (health["new"].state, health["new"].missed_runs) == ("stale", 3)
    # A store the log has never seen has missed nothing yet.
    assert store_health(runs, [*old, "unseen"])["unseen"].missed_runs == 0


# --- G-16 ---------------------------------------------------------------------------


def test_the_run_log_and_status_are_written_whole_or_not_at_all(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = tmp_path / "data"
    first = {"run_id": "r1", "started_at": outputs.iso(D0), "status": "ok", "stores_total": 1}
    append_run(data, dict(first))
    write_status(data, outputs.build_status(read_runs(data), D0))
    log, status = data / "runs.jsonl", data / "status.json"
    before = (log.read_bytes(), status.read_bytes())
    real_replace = Path.replace

    def torn(self: Path, target: Any) -> Any:
        raise OSError("no space left on device")

    monkeypatch.setattr(Path, "replace", torn)
    second = {"run_id": "r2", "started_at": outputs.iso(D0), "status": "ok", "stores_total": 1}
    with pytest.raises(OSError, match="no space"):
        append_run(data, dict(second))
    with pytest.raises(OSError, match="no space"):
        outputs.amend_last_run(data, {"feed_written": False})
    with pytest.raises(OSError, match="no space"):
        write_status(data, outputs.build_status(read_runs(data), D0 + timedelta(days=1)))
    assert (log.read_bytes(), status.read_bytes()) == before
    assert [p.name for p in data.iterdir() if p.name.startswith(".")] == []
    monkeypatch.setattr(Path, "replace", real_replace)
    append_run(data, dict(second))
    assert [r["run_id"] for r in read_runs(data)] == ["r1", "r2"]
