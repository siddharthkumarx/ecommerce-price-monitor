"""INC-029 and INC-030, found by the reviewer of storm-1223.

INC-029: the job of a dead run, started again after a later run had finished, put the
older catalog back over the newer one and published the difference as changes.

INC-030: the disk filled after the run record was written and before the status was: the
run log said "ok" while the status and the feed still showed the run before.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import pytest

from pricemon import outputs
from pricemon import run as run_mod
from pricemon.outputs import drop_run_record, newer_run, read_runs
from pricemon.run import EXIT_CRASHED, EXIT_OK, RunConfig
from tests.test_grade_reliability import D0, _shard_file, _stores_yml
from tests.test_outputs import catalog, fetched

IDS = ["a", "b", "c"]


def _run(tmp: Path, at: datetime, price: str) -> int:
    stores = _stores_yml(tmp / "stores.yml", IDS)
    name = f"fetch-{at:%d%H%M}.json"
    shard = _shard_file(tmp / name, at, [fetched(i, catalog(3, price), at) for i in IDS])
    return run_mod.run(RunConfig(stores=stores, data=tmp / "data", fetch_in=[shard], run_at=at))


def _public(tmp: Path) -> dict[str, bytes]:
    data = tmp / "data"
    return {
        str(p.relative_to(data)): p.read_bytes()
        for p in sorted(data.rglob("*"))
        if p.is_file() and p.name != "pace.json"
    }


def test_a_run_of_the_past_is_not_processed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """25 Dec: a second run dies before its commit. 26 Dec: the daily run publishes new
    prices. Then somebody starts the dead job again: its shard files hold the prices of
    the 25th."""
    day1, day2 = D0 + timedelta(days=1), D0 + timedelta(days=2)
    dead = day1 + timedelta(hours=8)
    assert _run(tmp_path, D0, "40.00") == EXIT_OK
    assert _run(tmp_path, day1, "45.00") == EXIT_OK
    assert _run(tmp_path, day2, "50.00") == EXIT_OK
    before = _public(tmp_path)
    capsys.readouterr()
    assert _run(tmp_path, dead, "45.00") == EXIT_OK
    assert "a run of the past is not processed" in capsys.readouterr().out
    assert _public(tmp_path) == before
    runs = read_runs(tmp_path / "data")
    assert [r["started_at"] for r in runs] == sorted(r["started_at"] for r in runs)
    assert "5000" in (tmp_path / "data" / "latest" / "snapshot.csv").read_text("utf-8")


def test_the_same_day_counts_too_and_a_crashed_later_run_does_not(tmp_path: Path) -> None:
    day1 = D0 + timedelta(days=1)
    assert _run(tmp_path, D0, "40.00") == EXIT_OK
    assert _run(tmp_path, day1 + timedelta(hours=2), "45.00") == EXIT_OK
    data = tmp_path / "data"
    later = newer_run(data, day1)
    assert later is not None
    assert later["run_id"] == f"{day1 + timedelta(hours=2):%Y%m%dT%H%M%SZ}"
    assert newer_run(data, day1 + timedelta(hours=2)) is None
    assert newer_run(data, day1 + timedelta(hours=3)) is None
    # A crashed run published nothing: a run that started before it is still the newest
    # read there is, and is processed.
    with (data / "runs.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(
            '{"run_id":"20261203T100000Z","started_at":"2026-12-03T10:00:00Z","status":"crashed"}\n'
        )
    assert newer_run(data, D0 + timedelta(days=2)) is None


def test_a_record_without_its_status_is_a_crashed_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The disk is full from the moment the record is written."""
    day1 = D0 + timedelta(days=1)
    assert _run(tmp_path, D0, "40.00") == EXIT_OK
    data = tmp_path / "data"
    snapshot = (data / "latest" / "snapshot.csv").read_bytes()
    status = (data / "status.json").read_bytes()
    real = outputs.write_status
    calls = {"n": 0}

    def full_once(*args: object, **kwargs: object) -> None:
        calls["n"] += 1
        if calls["n"] == 1:
            raise OSError(28, "No space left on device")
        real(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(run_mod, "write_status", full_once)
    assert _run(tmp_path, day1, "45.00") == EXIT_CRASHED
    runs = read_runs(data)
    assert [(r["run_id"], r["status"]) for r in runs] == [
        ("20261201T061700Z", "ok"),
        ("20261202T061700Z", "crashed"),
    ]
    # Nothing of the run is public: the prices of the run before, and no change log.
    assert (data / "latest" / "snapshot.csv").read_bytes() == snapshot
    assert not (data / "changes" / "2026" / "2026-12-02.csv").exists()
    assert not (data / "runs" / "2026" / "20261202T061700Z.json").exists()
    assert (data / "status.json").read_bytes() != status  # the crash is written down
    # The day is not covered, so the next start of the day is processed.
    monkeypatch.setattr(run_mod, "write_status", real)
    assert _run(tmp_path, day1 + timedelta(hours=2), "45.00") == EXIT_OK
    assert "4500" in (data / "latest" / "snapshot.csv").read_text("utf-8")


def test_a_feed_that_could_not_be_written_and_could_not_be_said_is_a_crash(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    day1 = D0 + timedelta(days=1)
    assert _run(tmp_path, D0, "40.00") == EXIT_OK
    data = tmp_path / "data"
    snapshot = (data / "latest" / "snapshot.csv").read_bytes()

    def full(*args: object, **kwargs: object) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(run_mod, "write_feed_text", full)
    monkeypatch.setattr(run_mod, "amend_last_run", full)
    assert _run(tmp_path, day1, "45.00") == EXIT_CRASHED
    assert [r["status"] for r in read_runs(data)] == ["ok", "crashed"]
    assert (data / "latest" / "snapshot.csv").read_bytes() == snapshot


def test_only_the_last_line_of_that_run_is_dropped(tmp_path: Path) -> None:
    data = tmp_path / "data"
    data.mkdir()
    log = data / "runs.jsonl"
    log.write_text('{"run_id":"a","status":"ok"}\n{"run_id":"b","status":"ok"}\n', "utf-8")
    assert not drop_run_record(data, "a")
    assert log.read_text("utf-8").count("\n") == 2
    assert drop_run_record(data, "b")
    assert log.read_text("utf-8") == '{"run_id":"a","status":"ok"}\n'
    assert not drop_run_record(data, "b")
    assert not drop_run_record(tmp_path / "nowhere", "a")
