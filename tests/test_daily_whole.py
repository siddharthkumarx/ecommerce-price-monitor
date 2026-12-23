"""INC-018: a run that left no whole record publishes none of its files. The step of
``daily.yml`` that puts them back is run here as the workflow has it, in a small
repository."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml

WORKFLOW = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "daily.yml"
RUN_AT = "2027-01-05T06:17:00Z"
RUN_ID = "20270105T061700Z"


def _steps() -> list[dict[str, Any]]:
    loaded = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    steps: list[dict[str, Any]] = loaded["jobs"]["run"]["steps"]
    return steps


def _script() -> str:
    return str(next(s for s in _steps() if s.get("id") == "whole")["run"])


def _git(repo: Path, *args: str) -> str:
    env = os.environ | {
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.invalid",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.invalid",
    }
    done = subprocess.run(
        ["git", *args], cwd=repo, env=env, capture_output=True, text=True, check=True
    )
    return done.stdout


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    data = tmp_path / "data"
    (data / "latest").mkdir(parents=True)
    (data / "badges").mkdir()
    (data / "latest" / "snapshot.csv").write_text("store_id,price\na,100\n", encoding="utf-8")
    (data / "runs.jsonl").write_text(
        json.dumps({"run_id": "20270104T061700Z", "status": "ok"}) + "\n", encoding="utf-8"
    )
    (data / "status.json").write_text(
        '{"runs_total": 1, "last_run": {"run_id": "20270104T061700Z"}}\n', encoding="utf-8"
    )
    (data / "badges" / "last-run.json").write_text('{"message": "4 Jan"}\n', encoding="utf-8")
    (data / "pace.json").write_text("{}\n", encoding="utf-8")
    (tmp_path / "README.md").write_text("old\n", encoding="utf-8")
    _git(tmp_path, "init", "-q", "-b", "main")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-q", "-m", "data: run 20270104T061700Z (ok)")
    return tmp_path


def _run_step(repo: Path) -> tuple[str, str]:
    output = repo.parent / (repo.name + "-output")
    output.write_text("", encoding="utf-8")
    done = subprocess.run(
        ["bash", "-e", "-o", "pipefail", "-c", _script()],
        cwd=repo,
        env=os.environ | {"RUN_AT": RUN_AT, "GITHUB_OUTPUT": str(output)},
        capture_output=True,
        text=True,
        check=True,
    )
    return output.read_text(encoding="utf-8").strip(), done.stdout


def _half_written(repo: Path) -> None:
    """What a run leaves that wrote the snapshot and then lost the disk."""
    data = repo / "data"
    (data / "latest" / "snapshot.csv").write_text("store_id,price\na,90\n", encoding="utf-8")
    (data / "changes" / "2027").mkdir(parents=True)
    (data / "changes" / "2027" / "2027-01-05.csv").write_text("half\n", encoding="utf-8")
    (data / "pace.json").write_text('{"a": 2}\n', encoding="utf-8")


def _record(repo: Path, record: dict[str, Any]) -> None:
    with (repo / "data" / "runs.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record) + "\n")
    status = {"runs_total": 2, "last_run": {k: record[k] for k in ("run_id", "status")}}
    (repo / "data" / "status.json").write_text(json.dumps(status) + "\n", encoding="utf-8")
    (repo / "data" / "badges" / "last-run.json").write_text('{"message": "5 Jan"}\n', "utf-8")


def test_a_run_that_died_before_its_record_leaves_nothing(repo: Path) -> None:
    _half_written(repo)
    state, out = _run_step(repo)
    assert state == "state=none"
    assert _git(repo, "status", "--porcelain", "--untracked-files=all") == ""
    assert (repo / "data" / "latest" / "snapshot.csv").read_text("utf-8").endswith("a,100\n")
    assert RUN_ID in out
    assert "::warning::" in out


def test_a_crash_that_could_not_put_its_files_back_keeps_only_its_record(repo: Path) -> None:
    _half_written(repo)
    _record(
        repo,
        {
            "run_id": RUN_ID,
            "status": "crashed",
            "error": "OSError: [Errno 28] No space left on device; not put back: snapshot.csv",
        },
    )
    state, _ = _run_step(repo)
    assert state == "state=torn"
    changed = sorted(_git(repo, "status", "--porcelain", "--untracked-files=all").split())
    assert changed == [
        "M",
        "M",
        "M",
        "data/badges/last-run.json",
        "data/runs.jsonl",
        "data/status.json",
    ]
    assert (repo / "data" / "latest" / "snapshot.csv").read_text("utf-8").endswith("a,100\n")
    assert not (repo / "data" / "changes" / "2027" / "2027-01-05.csv").exists()


@pytest.mark.parametrize(
    "record",
    [
        {"run_id": RUN_ID, "status": "ok"},
        {"run_id": RUN_ID, "status": "partial"},
        {"run_id": RUN_ID, "status": "held"},
        # A crash whose files went back: the record is committed as before.
        {"run_id": RUN_ID, "status": "crashed", "error": "ValueError: boom"},
    ],
)
def test_a_run_with_its_record_is_left_alone(repo: Path, record: dict[str, Any]) -> None:
    _half_written(repo)
    _record(repo, record)
    before = _git(repo, "status", "--porcelain", "--untracked-files=all")
    state, out = _run_step(repo)
    assert state == "state=whole"
    assert out == ""
    assert _git(repo, "status", "--porcelain", "--untracked-files=all") == before
    assert (repo / "data" / "latest" / "snapshot.csv").read_text("utf-8").endswith("a,90\n")


@pytest.mark.parametrize("status", ["ok", "crashed"])
def test_a_record_the_status_does_not_show_is_no_whole_run(repo: Path, status: str) -> None:
    """INC-030: the disk filled after the record and before the status. The run log says
    the run finished, the status still shows the run before: everything goes back, the
    record too, so the day counts as not run and is run again."""
    _half_written(repo)
    _record(repo, {"run_id": RUN_ID, "status": status, "error": "x; not put back: pace.json"})
    (repo / "data" / "status.json").write_text(
        '{"runs_total": 1, "last_run": {"run_id": "20270104T061700Z"}}\n', encoding="utf-8"
    )
    state, out = _run_step(repo)
    assert state == "state=none"
    assert "::warning::" in out
    assert _git(repo, "status", "--porcelain", "--untracked-files=all") == ""
    assert RUN_ID not in (repo / "data" / "runs.jsonl").read_text("utf-8")


def test_a_status_of_a_record_that_went_is_no_whole_run_either(repo: Path) -> None:
    """The status was written for the "ok" record, the disk filled at the badges, the
    record was taken back and a crash written down: the status still says "ok"."""
    _half_written(repo)
    _record(repo, {"run_id": RUN_ID, "status": "crashed", "error": "OSError: no space"})
    (repo / "data" / "status.json").write_text(
        json.dumps({"runs_total": 2, "last_run": {"run_id": RUN_ID, "status": "ok"}}) + "\n",
        encoding="utf-8",
    )
    state, _ = _run_step(repo)
    assert state == "state=none"
    assert _git(repo, "status", "--porcelain", "--untracked-files=all") == ""


def test_a_run_log_that_cannot_be_read_counts_as_no_record(repo: Path) -> None:
    _half_written(repo)
    with (repo / "data" / "runs.jsonl").open("a", encoding="utf-8") as handle:
        handle.write('{"run_id": "2027010')  # cut off in the middle of the line
    state, _ = _run_step(repo)
    assert state == "state=none"
    assert _git(repo, "status", "--porcelain", "--untracked-files=all") == ""


def test_the_step_runs_before_anything_is_drawn_or_committed() -> None:
    names = [str(s.get("id") or s.get("name")) for s in _steps()]
    at = names.index("whole")
    assert names.index("run") < at
    for later in ("Publish Google Sheet", "Build dashboard", "Render README and visuals", "commit"):
        assert at < names.index(later), later
    step = _steps()[at]
    assert step["if"] == "always() && steps.run.outputs.code != ''"
    assert step["env"] == {"RUN_AT": "${{ needs.slot.outputs.run_at }}"}
