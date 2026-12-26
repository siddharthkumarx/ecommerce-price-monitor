"""The storm's machine runs the workflows' commands, not its own idea of them: every
command line it mirrors is held here against the workflow file it comes from. A workflow
that changes a command fails this test until ``tests/storm/machine.py`` follows."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from tests.storm import machine

WORKFLOWS = Path(__file__).resolve().parents[2] / ".github" / "workflows"

MIRRORED = {
    "daily.yml": [
        "python3 -m pricemon.schedule shards --stores config/stores.yml > plan.txt",
        'python3 -m pricemon.schedule gate --event "$EVENT"',
        '--cron "$SCHEDULE" --slot "$SLOT" --by "$BY" --runs data/runs.jsonl > gate.txt',
        'if [ "$SLOT" = "check" ] || [ "$BY" = "retry" ]; then echo "run=false" > gate.txt',
        'sleep "$wait_s"',
        "python -m pricemon.lineup --stores config/stores.yml --data data",
        '--on "${RUN_AT:0:10}" --vault vault-repo/f1/trial',
        "python3 -m pricemon.schedule shards --stores config/stores.yml",
        "--lineup data/lineup.json",
        "printf '%s\\n' \"$LINEUP\" > data/lineup.json",
        "python -m pricemon.run --stores config/stores.yml",
        '--shard "$SHARD/$TOTAL" --run-at "$RUN_AT"',
        '--fetch-out "work/fetch-$SHARD.json"',
        '--edge-from "${prev[@]}" work/prev/none.json',
        "args=(--stores config/stores.yml --data data)",
        'args+=(--run-at "$RUN_AT" --fetch-in "${shards[@]}" work/shards/none.json)',
        'python -m pricemon.run "${args[@]}"',
        "python -m pricemon.site --data data --stores config/stores.yml --out site",
        "python -m pricemon.visuals --data data --stores config/stores.yml --out assets",
        "python -m pricemon.readme",
        'python -m pricemon.alert --data data --code "$CODE" --conclusion "$COMMIT"',
        "--out alert.md --proposals quarantine-proposals",
        "Step `%s` did not complete; data was not committed.",
        'python -m pricemon.owner --data data --today "$today" $weekly --token-out token.md',
        "sleep 320",
    ],
    "retry.yml": ["python3 -m pricemon.schedule retry --runs data/runs.jsonl --due"],
    "watchdog.yml": ["python3 -m pricemon.schedule check --runs data/runs.jsonl"],
    "afterrun.yml": [
        "python3 -m pricemon.afterrun --data data --pages --face --wait 1500",
        "--json after.json --out after.md",
        "The check itself failed: nothing was judged.",
    ],
    "dataset.yml": ['python -m pricemon.dataset --month "$MONTH" --out work/dataset'],
}


@pytest.mark.parametrize("name", sorted(MIRRORED))
def test_the_machine_mirrors_the_workflow_commands(name: str) -> None:
    text = " ".join((WORKFLOWS / name).read_text(encoding="utf-8").replace("\\\n", " ").split())
    missing = [line for line in MIRRORED[name] if " ".join(line.split()) not in text]
    assert not missing, f"{name} no longer has: {missing}"


def _daily() -> dict[str, Any]:
    loaded: dict[str, Any] = yaml.safe_load((WORKFLOWS / "daily.yml").read_text(encoding="utf-8"))
    return loaded


def test_the_limits_the_machine_enforces_are_the_workflows() -> None:
    jobs = _daily()["jobs"]
    read = next(s for s in jobs["fetch"]["steps"] if s.get("name") == "Read this shard's stores")
    assert read["timeout-minutes"] * 60 == machine.STEP_LIMIT_S
    assert jobs["fetch"]["timeout-minutes"] * 60 == machine.JOB_LIMIT_S
    assert jobs["fetch"]["strategy"]["max-parallel"] == 1
    assert jobs["fetch"]["strategy"]["fail-fast"] is False
    assert _daily()["concurrency"] == {"group": "daily", "cancel-in-progress": False}


def test_the_commit_step_is_taken_from_the_workflow() -> None:
    script = machine.commit_script()
    assert "git add data README.md assets/*.svg" in script
    pull, push = 'git pull --rebase -X theirs origin "$BRANCH"', 'git push origin "HEAD:$BRANCH"'
    assert script.index(pull) < script.index(push)
    # The steps after the pipeline run whatever the step before them did.
    steps = {s.get("id") or s.get("name"): s for s in _daily()["jobs"]["run"]["steps"]}
    for key in ("Build dashboard", "Render README and visuals", "commit", "published"):
        assert steps[key]["if"].startswith("always() && steps.run.outputs.code != ''"), key
    assert steps["alert"]["if"] == "always()"


def test_the_step_after_the_pipeline_is_taken_from_the_workflow_too() -> None:
    """INC-018: the machine runs the workflow's own text of the step that puts back the
    files of a run without a record, between the pipeline and every step that publishes."""
    script = machine.step_script("whole")
    assert script is not None
    assert "data/runs.jsonl" in script
    names = [s.get("id") or s.get("name") for s in _daily()["jobs"]["run"]["steps"]]
    assert names.index("run") + 1 == names.index("whole")
    assert machine.step_script("no such step") is None
