"""A dry run of the second run's workflows (D-104): the jobs of ``retry.yml`` and
``watchdog.yml`` as they stand in the files, their conditions and their shell steps, with a
clock of its own, a ``gh`` that only writes down what it is asked and a ``sleep`` that only
moves the clock. Nothing here reaches GitHub or a store."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"
PYTHON = '#!/bin/sh\nexec "{python}" "$@" --now "$(cat "$SIM/clock")"\n'
SLEEP = """#!{python}
import datetime as d, os, pathlib, sys
clock = pathlib.Path(os.environ["SIM"], "clock")
now = d.datetime.fromisoformat(clock.read_text().replace("Z", "+00:00"))
clock.write_text((now + d.timedelta(seconds=int(sys.argv[1]))).strftime("%Y-%m-%dT%H:%M:%SZ"))
"""
DATE = """#!{python}
import datetime as d, os, pathlib, sys
clock = pathlib.Path(os.environ["SIM"], "clock").read_text()
now = d.datetime.fromisoformat(clock.replace("Z", "+00:00"))
print(now.strftime(sys.argv[-1].lstrip("+")))
"""
GH = """#!{python}
import json, os, pathlib, re, sys
sim, a = pathlib.Path(os.environ["SIM"]), sys.argv[1:]
runs = json.loads((sim / "daily.json").read_text())
if a[0] == "api" and "status=" in a[1]:
    status = re.search(r"status=(\\w+)", a[1]).group(1)
    print(sum(r["status"] == status for r in runs))
elif a[0] == "api":
    day = re.search(r"created=>=([\\d-]+)", a[1]).group(1)
    print(sum(r["title"].endswith(", retry") and r["at"][:10] >= day for r in runs))
elif a[:2] == ["workflow", "run"]:
    got = dict(x.split("=", 1) for x in a if re.match(r"^\\w+=", x))
    with open(sim / "started.jsonl", "a") as f:
        f.write(json.dumps({"workflow": a[2], **got, "at": (sim / "clock").read_text()}) + "\\n")
elif a[0] not in ("label", "issue"):
    sys.exit("unexpected gh " + " ".join(a))
"""


def load(name: str) -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))
    return data


def stamp(t: datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


class _Obj:
    """``a.b.c`` of a workflow expression; a name that is not there is ""."""

    def __init__(self, data: Any) -> None:
        self.data = data

    def get(self, path: str) -> Any:
        got: Any = self.data
        for part in path.split("."):
            got = got.get(part) if isinstance(got, dict) else None
        return "" if got is None else got


def ends(text: str, tail: str) -> bool:
    return text.lower().endswith(tail.lower())


def evaluate(text: str, context: dict[str, Any], failed: bool = False) -> Any:
    """The small part of GitHub's expressions that these two files use."""
    names = _Obj(context)
    found: dict[str, Any] = {}

    def value(m: re.Match[str]) -> str:
        key = f"v{len(found)}"
        found[key] = names.get(m.group(0))
        return key

    parts = re.split(r"('[^']*')", text)  # what stands in quotes is text
    for i in range(0, len(parts), 2):
        p = parts[i].replace("endsWith(", "ends(").replace("&&", " and ").replace("||", " or ")
        p = p.replace("!cancelled()", " True ").replace("always()", " True ")
        p = re.sub(r"!(?!=)", " not ", p)
        parts[i] = re.sub(r"\b(?:github|needs|inputs|steps|env)(?:\.[\w-]+)+", value, p)
    source = "".join(parts).strip()
    return eval(source, {"__builtins__": {}}, {**found, "true": True, "false": False, "ends": ends})


def fill(value: Any, context: dict[str, Any]) -> str:
    def one(m: re.Match[str]) -> str:
        got = evaluate(m.group(1), context)
        return str(got).lower() if isinstance(got, bool) else str(got or "")

    return re.sub(r"\$\{\{(.*?)\}\}", one, str(value))


@dataclass
class Machine:
    """One UTC day on GitHub: the run log on main, the daily runs, and the clock."""

    folder: Path
    now: datetime
    runs: list[dict[str, Any]] = field(default_factory=list)
    daily: list[dict[str, Any]] = field(default_factory=list)
    # What happens on main or on GitHub at a time: called once when the clock passes it.
    events: list[tuple[datetime, Any]] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.bin = self.folder / "bin"
        self.bin.mkdir()
        (self.folder / "data").mkdir()
        (self.folder / "src").symlink_to(ROOT / "src")
        for name, text in {"python3": PYTHON, "sleep": SLEEP, "date": DATE, "gh": GH}.items():
            tool = self.bin / name
            tool.write_text(text.replace("{python}", sys.executable))
            tool.chmod(0o755)

    def _write(self) -> None:
        for when, act in [e for e in self.events if e[0] <= self.now]:
            self.events.remove((when, act))
            act(self)
        (self.folder / "clock").write_text(stamp(self.now))
        (self.folder / "daily.json").write_text(json.dumps(self.daily))
        (self.folder / "data" / "runs.jsonl").write_text(
            "".join(json.dumps(r) + "\n" for r in self.runs)
        )

    def started(self) -> list[dict[str, str]]:
        log = self.folder / "started.jsonl"
        return [json.loads(x) for x in log.read_text().splitlines()] if log.exists() else []

    def _step(self, script: str, env: dict[str, str]) -> tuple[bool, dict[str, str]]:
        self._write()
        out = self.folder / "output"
        out.write_text("")
        got = subprocess.run(
            ["bash", "-e", "-c", script],
            cwd=self.folder,
            env={
                "PATH": f"{self.bin}:{os.environ['PATH']}",
                "SIM": str(self.folder),
                "GITHUB_OUTPUT": str(out),
                "GITHUB_STEP_SUMMARY": str(self.folder / "summary"),
                "GITHUB_REPOSITORY": "o/r",
                **env,
            },
            capture_output=True,
            text=True,
        )
        self.now = datetime.fromisoformat(
            (self.folder / "clock").read_text().replace("Z", "+00:00")
        ).astimezone(UTC)
        pairs = [x.split("=", 1) for x in out.read_text().splitlines() if "=" in x]
        return got.returncode == 0, {p[0]: p[1] for p in pairs}

    def run(
        self,
        name: str,
        github: dict[str, Any],
        inputs: dict[str, str] | None = None,
        broken: tuple[str, ...] = (),
    ) -> dict[str, str]:
        """Runs a workflow's jobs in their order; ``broken`` jobs fail in their first
        second. Returns the result of each job."""
        wf = load(name)
        gh = {"token": "t", "event": {"repository": {"default_branch": "main"}}, **github}
        gh["event"] = {"repository": {"default_branch": "main"}, **gh["event"]}
        context: dict[str, Any] = {"github": gh, "inputs": inputs or {}, "needs": {}}
        base = {k: fill(v, context) for k, v in (wf.get("env") or {}).items()}
        for job_name, job in wf["jobs"].items():
            wanted = job.get("needs") or []
            wanted = [wanted] if isinstance(wanted, str) else wanted
            results = [context["needs"][n]["result"] for n in wanted if n in context["needs"]]
            rule = re.sub(r"^\$\{\{|\}\}$", "", str(job.get("if", "")).strip()).strip()
            free = "cancelled()" in rule or "always()" in rule
            goes = (free or all(r == "success" for r in results)) and (
                not rule or bool(evaluate(rule, context))
            )
            if not goes:
                context["needs"][job_name] = {"result": "skipped", "outputs": {}}
                continue
            if job_name in broken:
                context["needs"][job_name] = {"result": "failure", "outputs": {}}
                self.now += timedelta(seconds=10)
                continue
            context["steps"], ok = {}, True
            env = {**base, **{k: fill(v, context) for k, v in (job.get("env") or {}).items()}}
            for step in job["steps"]:
                if "run" not in step:
                    continue
                if step.get("if") and not evaluate(str(step["if"]), context):
                    continue
                own = {k: fill(v, context) for k, v in (step.get("env") or {}).items()}
                ok, outputs = self._step(fill(step["run"], context), {**env, **own})
                context["steps"][step.get("id", "")] = {"outputs": outputs}
                if not ok:
                    break
            context["needs"][job_name] = {
                "result": "success" if ok else "failure",
                "outputs": {k: fill(v, context) for k, v in (job.get("outputs") or {}).items()},
            }
            self.now += timedelta(seconds=20)  # the next machine takes a moment
        return {k: v["result"] for k, v in context["needs"].items()}

    def daily_ended(self, title: str = "daily, slot auto", **kw: Any) -> dict[str, str]:
        """GitHub's event at the end of a daily run."""
        event = {"workflow_run": {"display_title": title, "updated_at": stamp(self.now)}}
        return self.run("retry.yml", {"event_name": "workflow_run", "event": event}, **kw)

    def retries(self) -> list[str]:
        """The times at which a second run was started."""
        return [s["at"] for s in self.started() if s.get("by") == "retry"]
