"""INC-036 (storm-1223, found by its reviewer): a hand step pushed while a run works.

The owner's documented hand step (``pricemon.moved --mark``, ``--rebuild``) takes a
store's rows out of the snapshot and pushes. When that push lands between the run job's
checkout and its "Commit data" step, the step's ``git pull --rebase -X theirs`` merged
the two line by line: a snapshot with the hand step's rows gone and the run's other rows
changed, next to the run's status, feed and README, which counted the rows that were no
longer there. Nothing said so until the next run.

Now the data files the run wrote come through the rebase exactly as the run wrote them,
or the run is not pushed: the step fails, the alert goes out, and the retry runs the day
again on the new state. The step is run here as ``daily.yml`` has it, in a small
repository with a remote."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml

WORKFLOW = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "daily.yml"
SNAPSHOT = "data/latest/snapshot.csv"
ROWS = [f"store-{s},{v},{1000 + v}" for s in (1, 2, 3) for v in range(1, 21)]


def _script() -> str:
    loaded: dict[str, Any] = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    return str(next(s for s in loaded["jobs"]["run"]["steps"] if s.get("id") == "commit")["run"])


def _env(tmp: Path, **more: str) -> dict[str, str]:
    return os.environ | {
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.invalid",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.invalid",
        "PATH": f"{tmp / 'bin'}:{os.environ.get('PATH', '')}",
        **more,
    }


def _git(tmp: Path, repo: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", *args], cwd=repo, env=_env(tmp), capture_output=True, text=True, check=True
    )
    return done.stdout.strip()


def _write(repo: Path, rows: list[str], run_id: str, *, readme: str = "") -> None:
    (repo / "data" / "latest").mkdir(parents=True, exist_ok=True)
    (repo / "assets").mkdir(exist_ok=True)
    (repo / SNAPSHOT).write_text("store_id,variant_id,price_cents\n" + "\n".join(rows) + "\n")
    (repo / "data" / "runs.jsonl").write_text(f'{{"run_id": "{run_id}", "status": "ok"}}\n')
    (repo / "data" / "status.json").write_text(
        f'{{"run_id": "{run_id}", "rows_live": {len(rows)}}}\n'
    )
    (repo / "README.md").write_text(f"{len(rows)} prices live.\n{readme}")
    (repo / "assets" / "hero.svg").write_text("<svg/>\n")


@pytest.fixture
def world(tmp_path: Path) -> tuple[Path, Path, Path]:
    """(the run job's checkout, the owner's checkout, the remote): main holds yesterday."""
    (tmp_path / "bin").mkdir()
    sleeper = tmp_path / "bin" / "sleep"
    sleeper.write_text("#!/bin/sh\nexit 0\n")  # the step's waits take no time here
    sleeper.chmod(0o755)
    remote, seed = tmp_path / "remote.git", tmp_path / "seed"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(remote)], check=True)
    seed.mkdir()
    _git(tmp_path, seed, "init", "-q", "-b", "main")
    _write(seed, ROWS, "20270104T061700Z")
    (seed / "data" / "moved.json").write_text('{"stores": {}}\n')
    (seed / "notes.md").write_text("notes\n")
    _git(tmp_path, seed, "add", "-A")
    _git(tmp_path, seed, "commit", "-q", "-m", "data: run 20270104T061700Z (ok)")
    _git(tmp_path, seed, "remote", "add", "origin", str(remote))
    _git(tmp_path, seed, "push", "-q", "origin", "main")
    runner, owner = tmp_path / "runner", tmp_path / "owner"
    for clone in (runner, owner):
        subprocess.run(["git", "clone", "-q", str(remote), str(clone)], check=True)
    # The run of today: store-1's prices changed, every other row as it was.
    today = [r if not r.startswith("store-1,") else r[:-4] + "2999" for r in ROWS]
    _write(runner, today, "20270105T061700Z")
    return runner, owner, remote


def _owner_pushes(tmp: Path, owner: Path, message: str) -> None:
    _git(tmp, owner, "add", "-A")
    _git(tmp, owner, "commit", "-q", "-m", message)
    _git(tmp, owner, "push", "-q", "origin", "main")


def _commit_step(tmp: Path, runner: Path) -> tuple[int, str, str]:
    output = tmp / "github_output"
    output.write_text("")
    done = subprocess.run(
        ["bash", "-e", "-o", "pipefail", "-c", _script()],
        cwd=runner,
        env=_env(tmp, BRANCH="main", GITHUB_OUTPUT=str(output)),
        capture_output=True,
        text=True,
        check=False,
    )
    return done.returncode, output.read_text(), done.stdout + done.stderr


def _on_main(tmp: Path, remote: Path, path: str) -> str:
    return _git(tmp, remote, "show", f"main:{path}")


def test_a_hand_step_on_the_snapshot_during_the_run_is_not_mixed_into_it(
    tmp_path: Path, world: tuple[Path, Path, Path]
) -> None:
    runner, owner, remote = world
    # The hand step: store-3 is marked as moved and its rows leave the snapshot.
    kept = [r for r in ROWS if not r.startswith("store-3,")]
    (owner / SNAPSHOT).write_text("store_id,variant_id,price_cents\n" + "\n".join(kept) + "\n")
    (owner / "data" / "moved.json").write_text('{"stores": {"store-3": {}}}\n')
    _owner_pushes(tmp_path, owner, "data: store-3 marked moved by hand")
    hand = _git(tmp_path, remote, "rev-parse", "main")

    code, output, said = _commit_step(tmp_path, runner)
    assert code == 1
    assert "pushed=true" not in output
    assert "another commit changed data files of this run while it worked" in said
    # Main is the hand step's commit, whole: its snapshot, its mark, yesterday's status.
    assert _git(tmp_path, remote, "rev-parse", "main") == hand
    assert _on_main(tmp_path, remote, SNAPSHOT).count("\n") == len(kept)
    assert "20270104T061700Z" in _on_main(tmp_path, remote, "data/runs.jsonl")


def test_without_the_check_the_two_would_have_been_mixed(
    tmp_path: Path, world: tuple[Path, Path, Path]
) -> None:
    """What the step did before: the proof that the fixture is the reviewer's day."""
    runner, owner, _ = world
    kept = [r for r in ROWS if not r.startswith("store-3,")]
    (owner / SNAPSHOT).write_text("store_id,variant_id,price_cents\n" + "\n".join(kept) + "\n")
    _owner_pushes(tmp_path, owner, "data: store-3 marked moved by hand")
    _git(tmp_path, runner, "add", "-A")
    _git(tmp_path, runner, "commit", "-q", "-m", "data: run 20270105T061700Z (ok)")
    _git(tmp_path, runner, "pull", "-q", "--rebase", "-X", "theirs", "origin", "main")
    mixed = (runner / SNAPSHOT).read_text()
    assert mixed.count("\n") - 1 == 40  # the hand step's rows are gone
    assert "store-1,1,2999" in mixed  # and the run's prices are in
    assert '"rows_live": 60' in (runner / "data" / "status.json").read_text()  # 60, it says


def test_a_commit_on_other_files_is_no_reason_to_hold_the_run_back(
    tmp_path: Path, world: tuple[Path, Path, Path]
) -> None:
    runner, owner, remote = world
    # A note, a data file the run did not write, and a line in the README.
    (owner / "notes.md").write_text("notes\nmore\n")
    (owner / "data" / "moved.json").write_text('{"stores": {"store-3": {}}}\n')
    (owner / "README.md").write_text("60 prices live.\nA line by hand.\n")
    _owner_pushes(tmp_path, owner, "docs: a note")

    code, output, said = _commit_step(tmp_path, runner)
    assert code == 0, said
    assert "pushed=true" in output
    assert "store-1,1,2999" in _on_main(tmp_path, remote, SNAPSHOT)
    assert _on_main(tmp_path, remote, SNAPSHOT).count("\n") == len(ROWS)
    assert "store-3" in _on_main(tmp_path, remote, "data/moved.json")  # the hand step stays
    assert _on_main(tmp_path, remote, "notes.md") == "notes\nmore"
    assert "20270105T061700Z" in _on_main(tmp_path, remote, "data/runs.jsonl")


def test_a_conflict_in_a_data_file_is_still_the_runs_to_win(
    tmp_path: Path, world: tuple[Path, Path, Path]
) -> None:
    """INC-006 as it was: both changed the same lines, the run's side is taken, and the
    file is the run's file whole."""
    runner, owner, remote = world
    (owner / "data" / "status.json").write_text('{"run_id": "by hand", "rows_live": 59}\n')
    _owner_pushes(tmp_path, owner, "data: a status by hand")

    code, output, said = _commit_step(tmp_path, runner)
    assert code == 0, said
    assert "pushed=true" in output
    assert _on_main(tmp_path, remote, "data/status.json") == (
        '{"run_id": "20270105T061700Z", "rows_live": 60}'
    )


def test_a_run_with_nobody_else_pushes_as_before(
    tmp_path: Path, world: tuple[Path, Path, Path]
) -> None:
    runner, _, remote = world
    code, output, said = _commit_step(tmp_path, runner)
    assert code == 0, said
    assert "pushed=true" in output
    assert _git(tmp_path, remote, "log", "-1", "--format=%s", "main") == (
        "data: run 20270105T061700Z (ok)"
    )
