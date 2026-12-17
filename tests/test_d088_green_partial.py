"""D-088: red on the Actions page means nothing was published; FX-1213-02: the site refresh.

IDEA-1213-01: a partial run (some stores held, data published) ended red, so red no
longer meant broken. Now the daily job ends red only when nothing was published, and a
run that published with an alert ends green with a warning; every other surface (the
run-alert issue, the run record, status.json, the badges, the data commit line) still
says partial. Every reader of the run's end reads the run log, not the colour: the
watchdog, the same-day retry (D-087) and the gate.

FX-1213-02: steadydata.co's own refresh schedule fires hours late, so after a run that
published and pushed its data to main, the daily workflow starts the site's
``refresh.yml`` once, with SITE_DISPATCH_TOKEN; no secret or a refused call is a notice.
"""

from __future__ import annotations

import json
import os
import stat
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
import yaml

from pricemon.alert import conclusion, main, needs_alert
from pricemon.readme import ROOT
from pricemon.schedule import check_slot, gate, retry_decision

WORKFLOWS = ROOT / ".github" / "workflows"
DAILY = WORKFLOWS / "daily.yml"
SITE_CALL = "gh workflow run refresh.yml -R siddharthkumarx/steadydata-site --ref main"
CALLED = f"{SITE_CALL} token=t0k"


def _wf(path: Path = DAILY) -> dict[str, Any]:
    data = yaml.safe_load(path.read_text())
    assert isinstance(data, dict)
    return data


def _step(job: str, name: str) -> dict[str, Any]:
    steps: list[dict[str, Any]] = _wf()["jobs"][job]["steps"]
    return next(s for s in steps if s.get("name") == name)


def _record(status: str = "partial", **extra: Any) -> dict[str, Any]:
    rec: dict[str, Any] = {
        "run_id": "20261215T061715Z",
        "status": status,
        "stores_ok": 157,
        "stores_total": 158,
        "guard": {"held_stores": ["a-store"], "keys": ["rows_drop:a-store"]},
        "feed": {"written": True, "bytes": 16806},
    }
    rec.update(extra)
    return rec


# --- what is published ----------------------------------------------------------------


def test_a_partial_run_that_published_is_green_and_still_says_partial() -> None:
    published, line = conclusion(2, "success", _record())
    assert published
    assert line == "run 20261215T061715Z (partial): 157 of 158 stores published, 1 held by a check"
    # The alert is raised exactly as before: the owner still hears of the held store.
    assert needs_alert(2, _record())


def test_an_ok_run_with_an_alert_is_green_too() -> None:
    rec = _record("ok", stores_ok=158, guard={})
    assert conclusion(0, "success", rec) == (
        True,
        "run 20261215T061715Z (ok): 158 of 158 stores published",
    )


@pytest.mark.parametrize(
    ("code", "commit", "record", "why"),
    [
        (3, "success", _record("held"), "nothing was published"),  # held
        (1, "success", _record("crashed"), "nothing was published"),  # crashed
        (None, "success", _record(), "did not finish"),  # the step did not finish
        (2, "success", None, "nothing was published"),  # no record
        (2, "failure", _record(), "data commit did not complete"),
        (2, "skipped", _record(), "data commit did not complete"),
        (2, "", _record(), "data commit did not complete"),
        (2, "success", _record(feed={"error": "OSError: disk"}), "feed was not written"),
        # The exit code and the record disagree: fail closed.
        (0, "success", _record("held"), "ended held"),
    ],
)
def test_red_means_nothing_was_published(
    code: int | None, commit: str, record: dict[str, Any] | None, why: str
) -> None:
    published, line = conclusion(code, commit, record)
    assert not published
    assert why in line


def test_the_real_partial_run_of_15_dec_ends_green(tmp_path: Path) -> None:
    """The run IDEA-1213-01 is about: a store held by its rows drop, the rest published."""
    runs = [json.loads(x) for x in (ROOT / "data" / "runs.jsonl").read_text().splitlines()]
    rec = next(r for r in runs if r["run_id"] == "20261215T061715Z")
    assert rec["status"] == "partial"
    assert rec["guard"]["held_stores"]
    assert needs_alert(2, rec)  # the alert issue still gets its comment
    published, line = conclusion(2, "success", rec)
    assert published
    assert "(partial)" in line
    assert "held by a check" in line


def test_the_conclusion_cli_prints_two_lines(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    data = tmp_path / "data"
    data.mkdir()
    (data / "runs.jsonl").write_text(json.dumps(_record()) + "\n")
    out = tmp_path / "alert.md"
    assert (
        main(["--data", str(data), "--code", "2", "--conclusion", "success", "--out", str(out)])
        == 0
    )
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == "published=true"
    assert lines[1].startswith("line=run 20261215T061715Z (partial)")
    assert not out.exists()  # the conclusion writes no alert; the alert step does
    main(["--data", str(data), "--code", "3", "--conclusion", "success", "--out", str(out)])
    assert capsys.readouterr().out.splitlines()[0] == "published=false"


# --- the daily workflow --------------------------------------------------------------


def _bash(script: str, env: dict[str, str], tmp_path: Path) -> subprocess.CompletedProcess[str]:
    summary = tmp_path / "summary.md"
    full = {**os.environ, "GITHUB_STEP_SUMMARY": str(summary), **env}
    return subprocess.run(
        ["bash", "-e", "-o", "pipefail", "-c", script],
        env=full,
        capture_output=True,
        text=True,
        check=False,
    )


def test_the_job_fails_only_when_nothing_was_published(tmp_path: Path) -> None:
    step = _step("run", "Fail the job when nothing was published")
    assert step["if"] == "always() && steps.alert.outputs.raised == 'true'"
    assert step["env"]["PUBLISHED"] == "${{ steps.published.outputs.published }}"
    line = "run r (partial): 157 of 158 stores published, 1 held by a check"
    green = _bash(step["run"], {"PUBLISHED": "true", "LINE": line}, tmp_path)
    assert green.returncode == 0
    assert f"::warning::published with an alert, see the run-alert issue: {line}" in green.stdout
    assert line in (tmp_path / "summary.md").read_text()
    for published in ("false", ""):  # no answer is red (fail closed)
        red = _bash(step["run"], {"PUBLISHED": published, "LINE": ""}, tmp_path)
        assert red.returncode == 1
        assert "::error::daily run failed or was held" in red.stdout


def test_the_publish_check_reads_this_run_and_its_commit() -> None:
    step = _step("run", "Did this run publish?")
    assert step["id"] == "published"
    assert step["continue-on-error"] is True  # never a new way to fail the run
    assert step["env"] == {
        "CODE": "${{ steps.run.outputs.code }}",
        "COMMIT": "${{ steps.commit.outcome }}",
    }
    assert '--conclusion "$COMMIT"' in step["run"]
    names = [s.get("name") for s in _wf()["jobs"]["run"]["steps"]]
    assert names.index("Commit data") < names.index("Did this run publish?")
    assert names.index("Did this run publish?") < names.index(
        "Fail the job when nothing was published"
    )
    assert names[-1] == "Fail the job when nothing was published"
    outputs = _wf()["jobs"]["run"]["outputs"]
    assert outputs["published"] == "${{ steps.published.outputs.published }}"
    assert outputs["pushed"] == "${{ steps.commit.outputs.pushed }}"


def test_the_data_commit_line_still_says_partial() -> None:
    """The fleet digest reads "data: run <id> (partial)" from the commit line."""
    run = _step("run", "Commit data")["run"]
    assert 'git commit -m "data: run $run_id ($status)"' in run
    assert '["status"]' in run
    # `pushed` is set only once the push went through, never for "nothing to commit".
    assert run.index('echo "pushed=true"') > run.index('git push origin "HEAD:$BRANCH"')
    assert run.index('echo "nothing to commit"') < run.index('echo "pushed=true"')


def test_every_reader_of_the_run_s_end_reads_the_run_log_not_the_colour() -> None:
    """Listed in D-088: the watchdog, the same-day retry, the gate and the trial lane."""
    for name in ("watchdog.yml", "retry.yml", "trial.yml"):
        text = (WORKFLOWS / name).read_text()
        assert "conclusion" not in text, name
        assert "failure" not in text, name
    trial: dict[Any, Any] = _wf(WORKFLOWS / "trial.yml")
    assert trial[True]["workflow_run"]["types"] == ["completed"]  # any colour
    now = datetime(2026, 12, 15, 8, 47, tzinfo=UTC)
    partial = {
        "run_id": "20261215T061715Z",
        "status": "partial",
        "dispatch": {"slot": "2026-12-15T06:17:00Z", "by": "trigger"},
        "started_at": "2026-12-15T06:17:15Z",
        "finished_at": "2026-12-15T06:51:00Z",
        "stores_ok": 157,
        "stores_total": 158,
        "published": ["x"] * 157,
    }
    # The watchdog sees the slot covered, the gate sees it filled, the retry sees 157.
    assert check_slot([partial], now)["covered"] == "true"
    assert gate("schedule", [partial], now, cron="17 6 * * *")["run"] == "false"
    assert retry_decision([partial], "2026-12-15T06:17:00Z", now=now)["retry"] == "false"


# --- the site refresh (FX-1213-02) ---------------------------------------------------


def test_the_site_job_runs_after_a_run_that_published_on_main_only() -> None:
    job = _wf()["jobs"]["site"]
    assert job["needs"] == "run"
    cond = job["if"]
    for part in (
        "!cancelled()",
        "github.ref == 'refs/heads/main'",
        "needs.run.outputs.published == 'true'",
        "needs.run.outputs.pushed == 'true'",
    ):
        assert part in cond
    assert job["permissions"] == {"contents": "read"}
    assert job["timeout-minutes"] <= 10
    (step,) = job["steps"]
    assert step["continue-on-error"] is True
    assert step["env"] == {"SITE_DISPATCH_TOKEN": "${{ secrets.SITE_DISPATCH_TOKEN }}"}
    assert "secrets." not in step["run"]  # the token reaches the script as an env value only
    assert SITE_CALL in step["run"]
    # The site's workflow is started once: one call, no loop.
    assert step["run"].count("gh workflow run") == 1
    assert "for " not in step["run"]
    assert "while " not in step["run"]


def _fake_bin(tmp_path: Path, gh_exit: int) -> Path:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    log = tmp_path / "calls.txt"
    for name, body in (
        ("gh", f'echo "gh $* token=${{GH_TOKEN:-}}" >> "{log}"\nexit {gh_exit}\n'),
        ("sleep", f'echo "sleep $*" >> "{log}"\n'),
    ):
        path = bin_dir / name
        path.write_text("#!/bin/bash\n" + body)
        path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return bin_dir


@pytest.mark.parametrize(
    ("token", "gh_exit", "notice", "calls"),
    [
        ("", 0, "SITE_DISPATCH_TOKEN is not set", []),
        (
            "t0k",
            0,
            "steadydata.co refresh started",
            [
                "sleep 320",
                CALLED,
            ],
        ),
        (
            "t0k",
            1,
            "the site refresh was refused",
            [
                "sleep 320",
                CALLED,
            ],
        ),
    ],
)
def test_no_secret_or_a_refused_call_is_a_notice_and_never_fails(
    tmp_path: Path, token: str, gh_exit: int, notice: str, calls: list[str]
) -> None:
    (step,) = _wf()["jobs"]["site"]["steps"]
    bin_dir = _fake_bin(tmp_path, gh_exit)
    env = {"SITE_DISPATCH_TOKEN": token, "PATH": f"{bin_dir}:{os.environ['PATH']}"}
    done = _bash(step["run"], env, tmp_path)
    assert done.returncode == 0, done.stderr
    assert f"::notice::{notice}" in done.stdout
    log = tmp_path / "calls.txt"
    assert (log.read_text().splitlines() if log.exists() else []) == calls


def test_the_secret_and_the_owner_s_steps_are_documented() -> None:
    security = (ROOT / "SECURITY.md").read_text()
    assert "`SITE_DISPATCH_TOKEN`" in security
    assert "`steadydata-site` only" in security
    guide = (ROOT / "docs" / "maintainers.md").read_text()
    for needle in (
        "### Site refresh (FX-1213-02)",
        "`SITE_DISPATCH_TOKEN`",
        "Fine-grained tokens",
        "`steadydata-site` only",
        "Actions, Read and write",
        "New repository secret",
        "`::notice::`",
        "### Red and green on the Actions page (D-088)",
    ):
        assert needle in guide, needle
    decisions = (ROOT / "docs" / "decisions.md").read_text()
    assert "## D-088 " in decisions
