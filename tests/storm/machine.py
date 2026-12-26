"""The machine of the storm: GitHub Actions, played in one process.

Each job of ``daily.yml`` (slot, lineup, fetch per shard, run, site, pages), the retry
and watchdog looks and the after-run check run here with the commands the workflow files
give them (``tests/storm/test_storm_workflows.py`` holds each command against its
workflow file), on the storm clock, against a temporary git remote. The commit step is
the workflow's own bash, taken from the file and run for real.

What the owner would be told (the run-alert issue, a red job, the watchdog's issue, the
after-run verdict, a quarantine proposal) is kept in :attr:`Machine.signals`; the judge
reads it from ``signals.jsonl``.
"""

from __future__ import annotations

import contextlib
import errno
import hashlib
import io
import json
import os
import pathlib
import random
import re
import shutil
import subprocess
import tempfile
import traceback
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any

import yaml

from tests.storm.clock import StormClock, storm_time
from tests.storm.edge import Edge, ShardKilled
from tests.storm.world import FIRST_DAY, Shop, World

REPO = Path(__file__).resolve().parents[2]
# The code the storm plays: this repository, or another checkout of it (STORM_CODE, with
# PYTHONPATH on its src) for the storm's "before" table. Workflows and templates are its.
CODE = Path(os.environ.get("STORM_CODE") or REPO).resolve()
WORKFLOWS = CODE / ".github" / "workflows"
BOT = ("github-actions[bot]", "41898282+github-actions[bot]@users.noreply.github.com")
STEP_LIMIT_S = 41 * 60  # "Read this shard's stores" and "Run pipeline": timeout-minutes: 41
JOB_LIMIT_S = 45 * 60

# The machine troubles: name -> family.
MACHINE_TROUBLES: dict[str, str] = {
    "shard_dies": "shard",
    "shard_never_starts": "shard",
    "run_late": "start",
    "run_twice": "start",
    "run_not_at_all": "start",
    "two_runs": "two_runs",
    "push_race": "push_race",
    "artifact_missing": "artifact",
    "disk_full": "disk_full",
    "stop_before_commit": "stop_feed_pages",
    "pages_fail": "stop_feed_pages",
    "site_refresh_fails": "site_refresh",
    "afterrun_fails": "afterrun",
    "midnight": "midnight",
}
MACHINE_FAMILIES = tuple(dict.fromkeys(MACHINE_TROUBLES.values()))


def outside() -> str:
    """A fingerprint of the files of this repository a run could write: the storm must
    leave every one of them as it found it."""
    digest = hashlib.sha256()
    for name in ("config", "data", "assets", "site", "README.md", "work"):
        path = REPO / name
        files = sorted(p for p in path.rglob("*") if p.is_file()) if path.is_dir() else [path]
        for item in files:
            if item.is_file():
                digest.update(str(item.relative_to(REPO)).encode())
                digest.update(str(item.stat().st_size).encode())
                digest.update(str(item.stat().st_mtime_ns).encode())
    return digest.hexdigest()


def step_script(step_id: str) -> str | None:
    """The bash of a step of the ``run`` job, as ``daily.yml`` has it; None without it."""
    workflow = yaml.safe_load((WORKFLOWS / "daily.yml").read_text(encoding="utf-8"))
    for step in workflow["jobs"]["run"]["steps"]:
        if step.get("id") == step_id:
            return str(step["run"])
    return None


def commit_script() -> str:
    """The bash of the ``Commit data`` step, as ``daily.yml`` has it."""
    script = step_script("commit")
    if script is None:
        raise LookupError("daily.yml has no step with the id commit")
    return script


@dataclass
class DailyRun:
    """One run of the daily workflow, as the Actions page would list it."""

    number: int
    created: datetime
    event: str
    slot: str = ""
    by: str = ""
    ran: bool = False
    reason: str = ""
    run_at: str = ""
    code: str = ""
    commit: str = ""
    pushed: bool = False
    published: bool = False
    red: bool = False
    ended: datetime | None = None
    shards: dict[str, str] = field(default_factory=dict)
    reads: dict[str, str] = field(default_factory=dict)
    fetch_s: dict[str, float] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    @property
    def title(self) -> str:
        return f"daily, {self.by}" if self.by else "daily"


@dataclass(order=True)
class Event:
    at: datetime
    seq: int
    kind: str = field(compare=False)
    data: dict[str, Any] = field(default_factory=dict, compare=False)


class Machine:
    def __init__(
        self,
        root: Path,
        world: World,
        seed: int = 1223,
        troubles: dict[int, dict[str, dict[str, Any]]] | None = None,
        owner_weekday: int | None = 0,
        say: Callable[[str], None] = print,
        survey: bool = True,
    ) -> None:
        self.root = root
        self.world = world
        self.seed = seed
        self.troubles = troubles or {}
        self.owner_weekday = owner_weekday
        # The weekly survey reads the Terms of the stores on the trial again (D-084: a
        # graduate with a reading over 30 days old "waits for the survey to read it
        # again"). False: nobody does, and a store off the list stays off after 30 days.
        self.survey = survey
        self.say = say
        self.clock = StormClock(datetime.combine(FIRST_DAY, time(0, 0), UTC))
        self.edge = Edge(world, self.clock, on_midnight=self._roll)
        self.remote = root / "remote.git"
        self.runner = root / "runner"
        self.owner = root / "owner"
        self.vault = root / "vault" / "f1" / "trial"
        self.artifacts = root / "artifacts"
        self.truth = root / "truth"
        self.logs = root / "logs"
        self.bin = root / "bin"
        self.signals: list[dict[str, Any]] = []
        self.runs: list[DailyRun] = []
        self.events: list[Event] = []
        self._seq = 0
        self.busy_until: datetime | None = None
        self.pages: list[tuple[datetime, str, str]] = []  # when, address, html
        self._markers: set[str] = set()
        self._quarantined: set[str] = set()
        self._commit = commit_script()
        # Since INC-018: the step that puts back the files of a run without a record.
        self._whole = step_script("whole")
        self.timeline: list[dict[str, Any]] = []
        self.datasets: list[dict[str, Any]] = []
        self._log: io.StringIO = io.StringIO()

    # -- git -----------------------------------------------------------------------------
    def _git(self, cwd: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["git", *args],
            cwd=cwd,
            env=self._env(),
            capture_output=True,
            text=True,
            check=check,
        )

    def _env(self, **more: str) -> dict[str, str]:
        stamp = self.clock.now().strftime("%Y-%m-%dT%H:%M:%S+00:00")
        return {
            "PATH": f"{self.bin}:{os.environ.get('PATH', '')}",
            "HOME": str(self.root),
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_AUTHOR_DATE": stamp,
            "GIT_COMMITTER_DATE": stamp,
            "GIT_TERMINAL_PROMPT": "0",
            "LC_ALL": "C",
            **more,
        }

    def setup(self) -> None:
        for folder in (self.artifacts, self.truth, self.logs, self.bin, self.vault):
            folder.mkdir(parents=True, exist_ok=True)
        # `sleep` in the commit step waits on the storm clock, not on the wall.
        sleeper = self.bin / "sleep"
        sleeper.write_text(f'#!/bin/sh\necho "$1" >> "{self.root}/slept"\n', encoding="utf-8")
        sleeper.chmod(0o755)
        self._git(self.root, "init", "-q", "--bare", "-b", "main", str(self.remote))
        hook = self.remote / "hooks" / "pre-receive"
        hook.write_text(
            "#!/bin/sh\n"
            f'f="{self.root}/reject"\n'
            'n="$(cat "$f" 2>/dev/null || echo 0)"\n'
            'if [ "$n" -gt 0 ]; then echo $((n - 1)) > "$f"; '
            'echo "storm: push refused" >&2; exit 1; fi\n',
            encoding="utf-8",
        )
        hook.chmod(0o755)
        seed = self.root / "seed"
        (seed / "config").mkdir(parents=True)
        (seed / "data").mkdir()
        (seed / "assets").mkdir()
        (seed / "data" / ".gitkeep").write_text("", encoding="utf-8")
        # The monthly release ships the data licence: the real file, as the repo has it.
        shutil.copy(REPO / "data" / "LICENSE", seed / "data" / "LICENSE")
        listed = [s for s in self.world.shops.values() if s.listed]
        (seed / "config" / "stores.yml").write_text(stores_yml(listed), encoding="utf-8")
        (seed / "config" / "store-pace.yml").write_text("min_delay_s: {}\n", encoding="utf-8")
        # When each listed store's Terms were read: 21 or 26 days before the first day, as
        # old as the real record is on 24 Dec 2026 (its dates are 27 Nov to 3 Dec).
        (seed / "config" / "terms-read.yml").write_text(
            "read_on:\n"
            + "".join(
                f"  {s.sid}: {FIRST_DAY - timedelta(days=21 if s.no % 4 == 0 else 26)}\n"
                for s in listed
            ),
            encoding="utf-8",
        )
        (seed / "README.md").write_text("# storm\n", encoding="utf-8")
        (seed / "notes.md").write_text("notes\n", encoding="utf-8")
        self._git(seed, "init", "-q", "-b", "main")
        self._identity(seed, "Storm Owner", "owner@storm.test")
        self._git(seed, "add", "-A")
        self._git(seed, "commit", "-q", "-m", "storm: the made-up store list")
        self._git(seed, "remote", "add", "origin", str(self.remote))
        self._git(seed, "push", "-q", "origin", "main")
        for clone, who in ((self.runner, BOT), (self.owner, ("Storm Owner", "owner@storm.test"))):
            self._git(self.root, "clone", "-q", str(self.remote), str(clone))
            self._identity(clone, *who)
        shutil.rmtree(seed)
        pool = [s for s in self.world.shops.values() if not s.listed]
        state = {
            "version": 1,
            "updated": None,
            "stores": [trial_entry(s, FIRST_DAY) for s in pool],
        }
        (self.vault / "state.json").write_text(json.dumps(state, indent=1), encoding="utf-8")

    def _identity(self, clone: Path, name: str, email: str) -> None:
        self._git(clone, "config", "user.name", name)
        self._git(clone, "config", "user.email", email)
        self._git(clone, "config", "commit.gpgsign", "false")

    def _checkout(self, ref: str) -> str:
        """A fresh checkout of ``ref`` in the runner, as ``actions/checkout`` leaves it."""
        self._git(self.runner, "fetch", "-q", "origin")
        self._git(self.runner, "rebase", "--abort", check=False)
        target = "origin/main" if ref == "main" else ref
        if ref == "main":
            self._git(self.runner, "checkout", "-q", "-f", "-B", "main", target)
        else:
            self._git(self.runner, "checkout", "-q", "-f", "--detach", target)
        self._git(self.runner, "clean", "-q", "-fdx")
        return self._git(self.runner, "rev-parse", "HEAD").stdout.strip()

    def head(self) -> str:
        return self._git(self.remote, "rev-parse", "main").stdout.strip()

    def show(self, sha: str, path: str) -> str | None:
        got = self._git(self.remote, "show", f"{sha}:{path}", check=False)
        return got.stdout if got.returncode == 0 else None

    # -- calling the modules ---------------------------------------------------------------
    def _call(
        self, main: Callable[[list[str]], int], argv: list[str], **env: str
    ) -> tuple[int, str]:
        """``python -m <module> <argv>``: the exit code and what it printed. An exception
        is a failed step (exit 1); a killed runner goes on up. Like every step of a
        workflow it runs in the runner's checkout: the shard step names no ``--data`` and
        reads the price, pace and currency memories from ``data`` there."""
        out = io.StringIO()
        saved = {k: os.environ.get(k) for k in env}
        os.environ.update(env)
        here = Path.cwd()
        if self.runner.is_dir():
            os.chdir(self.runner)
        try:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(self._log):
                try:
                    code = int(main(argv) or 0)
                except SystemExit as stop:
                    code = int(stop.code or 0) if not isinstance(stop.code, str) else 1
                except Exception:
                    traceback.print_exc(file=self._log)
                    code = 1
        finally:
            os.chdir(here)
            for key, value in saved.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value
        self._log.write(out.getvalue())
        return code, out.getvalue()

    @staticmethod
    def _pairs(text: str) -> dict[str, str]:
        return dict(line.split("=", 1) for line in text.splitlines() if "=" in line)

    # -- the calendar ----------------------------------------------------------------------
    def _roll(self, day: date) -> None:
        if day <= self.world.day:
            return
        self.world.begin_day(day, self._readable())
        self.world.write_truth(self.truth)

    def _readable(self) -> set[str] | None:
        """The stores of the last published run in the remote: the ones a trouble that
        starts today will meet a reader on. None before the first published run."""
        text = self.show(self.head(), "data/runs.jsonl") or ""
        for line in reversed(text.splitlines()):
            if not line.strip():
                continue
            run = json.loads(line)
            if run.get("status") in ("ok", "partial") and run.get("published"):
                return {str(sid) for sid in run["published"]}
        return None

    def _push(self, at: datetime, kind: str, **data: Any) -> None:
        self._seq += 1
        self.events.append(Event(at, self._seq, kind, data))
        self.events.sort()

    def _signal(self, channel: str, text: str, **more: Any) -> None:
        now = self.clock.now()
        self.signals.append(
            {"at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "channel": channel, "text": text} | more
        )

    def play(self, days: int) -> None:
        import pricemon.afterrun as afterrun

        before = outside()
        try:
            self._play(days, afterrun)
        finally:
            if outside() != before:
                raise RuntimeError("the storm changed a file of this repository")

    def _play(self, days: int, afterrun: Any) -> None:

        real_look = afterrun.look

        def look(status: Any, feed: Any, previous: Any, wait_s: int, clock: Any) -> Any:
            return real_look(
                status,
                feed,
                previous,
                wait_s,
                clock,
                read=self._read_page,
                sleep=self.clock.advance,
            )

        with storm_time(self.clock, self.seed, self.edge.client):
            afterrun.look = look
            try:
                for index in range(days):
                    self.day(index)
            finally:
                afterrun.look = real_look
        self.finish()

    def day(self, index: int) -> None:
        day = FIRST_DAY + timedelta(days=index)
        midnight = datetime.combine(day, time(0, 0), UTC)
        self.clock.set(midnight)
        self._roll(day)
        self._log = io.StringIO()
        # A trouble of one run is used up by the run it hits; a later run that day is clean.
        plan = dict(self.troubles.get(index, {}))
        planned = sorted(plan)
        rng = random.Random(f"{self.seed}|machine|{index}")
        self._schedule_day(midnight, plan, rng)
        end = midnight + timedelta(days=1)
        runs_before = len(self.runs)
        while self.events and self.events[0].at < end:
            event = self.events.pop(0)
            self._handle(event, plan, rng)
        (self.logs / f"{day.isoformat()}.log").write_text(self._log.getvalue(), encoding="utf-8")
        ran = [r for r in self.runs[runs_before:] if r.ran]
        last = ran[-1] if ran else None
        self.timeline.append(
            {
                "date": day.isoformat(),
                "troubles": planned,
                "head": self.head(),
                "runs": [
                    {
                        "number": r.number,
                        "event": r.event,
                        "by": r.by,
                        "ran": r.ran,
                        "reason": r.reason,
                        "run_at": r.run_at,
                        "code": r.code,
                        "commit": r.commit,
                        "published": r.published,
                        "red": r.red,
                        "ended": r.ended.strftime("%Y-%m-%dT%H:%M:%SZ") if r.ended else "",
                        "shards": r.shards,
                        "fetch_s": r.fetch_s,
                        "reads": r.reads,
                        "notes": r.notes,
                    }
                    for r in self.runs[runs_before:]
                ],
            }
        )
        self.say(
            f"{day} {','.join(planned) or '-':<34} "
            + (
                f"run {last.run_at[11:16]} code={last.code} commit={last.commit} "
                f"{sum(last.fetch_s.values()) / 60:.0f} min"
                if last
                else "NO RUN"
            )
        )

    def _schedule_day(self, midnight: datetime, plan: dict[str, Any], rng: random.Random) -> None:
        def at(hour: int, minute: int, late_min: tuple[int, int] = (0, 0)) -> datetime:
            late = rng.randint(*late_min) if late_min[1] else 0
            return midnight + timedelta(
                hours=hour, minutes=minute + late, seconds=rng.randint(0, 50)
            )

        dead = "midnight" in plan  # GitHub starts nothing all day until late evening
        no_trigger = dead or "run_late" in plan or "run_not_at_all" in plan
        if not no_trigger:
            self._push(at(6, 9, (0, 5)), "daily", event="workflow_dispatch", slot="auto")
            if "run_twice" in plan:
                self._push(at(6, 14), "daily", event="workflow_dispatch", slot="auto")
                self._push(at(6, 18), "daily", event="schedule", cron="17 6 * * *")
        if "run_late" in plan:
            late = plan["run_late"].get("at", (8, 5))
            self._push(at(*late), "daily", event="schedule", cron="17 6 * * *")
        elif dead:
            self._push(at(23, 46), "daily", event="schedule", cron="17 6 * * *")
        elif "run_not_at_all" not in plan:
            # The 06:17 schedule event itself: hours late on most days (INC-009).
            self._push(at(7, 30, (0, 150)), "daily", event="schedule", cron="17 6 * * *")
        if not dead:
            for hour, minute in ((8, 23), (9, 7), (10, 13)):
                self._push(at(hour, minute, (5, 45)), "retry_look")
            for hour, minute in ((8, 47), (16, 47)):
                self._push(at(hour, minute, (3, 30)), "watchdog")
            if "afterrun_fails" not in plan or plan["afterrun_fails"].get("shape") != "never":
                for hour, minute in ((0, 11), (7, 53), (12, 37)):
                    self._push(at(hour, minute, (20, 110)), "afterrun", cron=True)
        if "two_runs" in plan:
            self._push(at(14, 5), "daily", event="workflow_dispatch", slot="")
        if midnight.day == 1:
            self._push(at(10, 41, (10, 90)), "dataset")
        if self.owner_weekday is not None and midnight.weekday() == self.owner_weekday:
            self._push(at(17, 30), "owner_visit")

    def _handle(self, event: Event, plan: dict[str, Any], rng: random.Random) -> None:
        if self.busy_until is not None and event.at < self.busy_until:
            # It arrived while a daily run was going: the looks find the workflow busy;
            # a second start waits for the first (concurrency group `daily`).
            if event.kind == "daily":
                self._push(self.busy_until + timedelta(seconds=5), "daily", **event.data)
            elif event.kind in ("afterrun", "site_refresh", "trial", "owner_visit", "dataset"):
                self._push(self.busy_until + timedelta(seconds=30), event.kind, **event.data)
            return
        self.clock.set(event.at)
        if event.kind == "daily":
            self._daily(event.data, plan, rng)
        elif event.kind == "retry_look":
            self._retry_look()
        elif event.kind == "watchdog":
            self._watchdog()
        elif event.kind == "afterrun":
            self._afterrun(plan, event.data)
        elif event.kind == "site_refresh":
            self._site_refresh()
        elif event.kind == "trial":
            self._trial()
        elif event.kind == "owner_visit":
            self._owner_visit()
        elif event.kind == "dataset":
            self._dataset()

    # -- daily.yml ---------------------------------------------------------------------------
    def _daily(self, given: dict[str, Any], plan: dict[str, Any], rng: random.Random) -> None:
        import pricemon.alert as alert
        import pricemon.lineup as lineup
        import pricemon.owner as owner
        import pricemon.readme as readme
        import pricemon.run as run_mod
        import pricemon.schedule as schedule
        import pricemon.site as site
        import pricemon.visuals as visuals

        run = DailyRun(
            number=len(self.runs) + 1,
            created=self.clock.now(),
            event=str(given["event"]),
            slot=str(given.get("slot") or ""),
            by=str(given.get("by") or ""),
        )
        self.runs.append(run)
        work = self.runner
        stores = str(work / "config" / "stores.yml")
        data = str(work / "data")
        runs_file = str(work / "data" / "runs.jsonl")

        # job: slot
        self.clock.advance(18)
        sha = self._checkout("main")
        code, out = self._call(schedule.main, ["shards", "--stores", stores])
        shards: list[int] = json.loads(self._pairs(out)["shards"]) if code == 0 else [1, 2, 3, 4]
        code, out = self._call(
            schedule.main,
            [
                "gate",
                "--event",
                run.event,
                "--cron",
                str(given.get("cron") or ""),
                "--slot",
                run.slot,
                "--by",
                run.by,
                "--runs",
                runs_file,
            ],
        )
        gate = self._pairs(out)
        if code != 0:
            gate = {"run": "false" if run.slot == "check" or run.by == "retry" else "true"}
            gate["reason"] = "gate failed"
        run.reason = gate.get("reason", "")
        if gate.get("run") != "true":
            run.ended = self.clock.now()
            return
        self.clock.advance(float(gate.get("wait_s") or 0))
        run.ran = True
        run.run_at = self.clock.now().strftime("%Y-%m-%dT%H:%M:%SZ")
        slot = gate.get("slot", "")
        artifacts = self.artifacts / f"{run.number:04d}"
        artifacts.mkdir(parents=True, exist_ok=True)
        self.edge.reads = {}

        # job: lineup
        self.clock.advance(40)
        self._checkout(sha)
        output = self.root / "github_output"
        output.write_text("", encoding="utf-8")
        code, _ = self._call(
            lineup.main,
            [
                "--stores",
                stores,
                "--data",
                data,
                "--on",
                run.run_at[:10],
                "--vault",
                str(self.vault),
            ],
            GITHUB_OUTPUT=str(output),
        )
        lineup_json = ""
        if code == 0:
            lineup_json = self._pairs(output.read_text(encoding="utf-8")).get("lineup", "")
            code, out = self._call(
                schedule.main,
                ["shards", "--stores", stores, "--lineup", str(work / "data" / "lineup.json")],
            )
            if code == 0:
                shards = json.loads(self._pairs(out)["shards"])
        else:
            run.notes.append("lineup job failed: the committed list is read")

        # job: fetch, one shard after the other
        total = len(shards)
        never = plan.pop("shard_never_starts", {}).get("shard")
        dies = plan.pop("shard_dies", {})
        if dies.get("holding"):
            # The plan names stores, not a number: the one shard that reads them today.
            named = dies["holding"]
            named = [named] if isinstance(named, str) else list(named)
            reads = {sid: self._shard_of(str(sid), run, total) for sid in named}
            if len(set(reads.values())) != 1:
                raise RuntimeError(f"the plan wants one shard to read {reads} on {run.run_at}")
            dies = dies | {"shard": reads[named[0]]}
        for k in shards:
            self.clock.advance(35)
            name = f"fetch-{k}"
            if never in (k, "all"):
                run.shards[name] = "never started"
                continue
            self._checkout(sha)
            if lineup_json:
                (work / "data" / "lineup.json").write_text(lineup_json + "\n", encoding="utf-8")
            prev = sorted(str(p) for p in artifacts.glob("fetch-*.json"))
            target = work / "work" / f"{name}.json"
            target.parent.mkdir(parents=True, exist_ok=True)
            started = self.clock.monotonic()
            self.edge.kill_at = started + STEP_LIMIT_S
            if dies.get("shard") == k:
                self.edge.kill_at = started + float(dies.get("after_s", 240))
            try:
                code, _ = self._call(
                    run_mod.main,
                    [
                        "--stores",
                        stores,
                        "--shard",
                        f"{k}/{total}",
                        "--run-at",
                        run.run_at,
                        "--fetch-out",
                        str(target),
                        "--edge-from",
                        *prev,
                        str(work / "work" / "prev" / "none.json"),
                    ],
                )
                run.shards[name] = f"exit {code}"
            except ShardKilled:
                over = self.clock.monotonic() - started >= STEP_LIMIT_S
                run.shards[name] = "step timed out" if over else "runner died"
            finally:
                self.edge.kill_at = None
            run.fetch_s[name] = round(self.clock.monotonic() - started, 1)
            if target.exists():
                shutil.copy(target, artifacts / f"{name}.json")
        run.reads = dict(self.edge.reads)

        # job: run
        self.clock.advance(40)
        self._checkout("main")
        if lineup_json:
            (work / "data" / "lineup.json").write_text(lineup_json + "\n", encoding="utf-8")
        missing = plan.pop("artifact_missing", {})
        files = sorted(artifacts.glob("fetch-*.json"))
        if missing.get("shard") == "all":
            files = []
        elif missing:
            files = [f for f in files if f.name != f"fetch-{missing.get('shard')}.json"]
        if missing:
            run.notes.append(f"artifact missing: {missing.get('shard')}")
        (work / "work" / "shards").mkdir(parents=True, exist_ok=True)
        shard_args = []
        for f in files:
            shutil.copy(f, work / "work" / "shards" / f.name)
            shard_args.append(str(work / "work" / "shards" / f.name))
        env = {
            "DISPATCH_SLOT": (slot or run.slot) if run.slot else "",
            "DISPATCH_BY": run.by,
            "GITHUB_EVENT_NAME": run.event,
            "GITHUB_SHA": sha,
            "GITHUB_RUN_ID": str(run.number),
            "GITHUB_SERVER_URL": "https://github.test",
            "GITHUB_REPOSITORY": "storm/monitor",
        }
        disk = plan.pop("disk_full", None)
        with full_disk(int(disk.get("after", 3))) if disk else contextlib.nullcontext():
            code, _ = self._call(
                run_mod.main,
                [
                    "--stores",
                    stores,
                    "--data",
                    data,
                    "--run-at",
                    run.run_at,
                    "--fetch-in",
                    *shard_args,
                    str(work / "work" / "shards" / "none.json"),
                ],
                **env,
            )
        run.code = str(code)
        self.clock.advance(150)
        if plan.pop("stop_before_commit", None) is not None:
            # The runner is gone: no later step runs, nothing is committed, no alert.
            run.red, run.ended = True, self.clock.now()
            run.notes.append("the runner stopped after the pipeline step")
            self._signal(
                "job-red", "daily: the run job failed (the runner stopped)", run=run.number
            )
            self._after(run, plan)
            return
        failed_steps = []
        if self._whole is not None:
            # step: Put back the files of a run without a record (the workflow's own bash)
            output.write_text("", encoding="utf-8")
            put_back = subprocess.run(
                ["bash", "-e", "-o", "pipefail", "-c", self._whole],
                cwd=work,
                env=self._env(RUN_AT=run.run_at, GITHUB_OUTPUT=str(output)),
                capture_output=True,
                text=True,
                check=False,
            )
            self._log.write(put_back.stdout + put_back.stderr)
            if put_back.returncode != 0:
                failed_steps.append("Put back the files of a run without a record")
        site_out = work / "site"
        built, _ = self._call(
            site.main, ["--data", data, "--stores", stores, "--out", str(site_out)]
        )
        if plan.pop("pages_fail", None) is not None:
            built = 1
            shutil.rmtree(site_out, ignore_errors=True)
        if built != 0:
            failed_steps.append("Build dashboard")
        drawn, _ = self._call(
            visuals.main, ["--data", data, "--stores", stores, "--out", str(work / "assets")]
        )
        if drawn == 0:
            drawn, _ = self._call(
                readme.main,
                [
                    "--data",
                    data,
                    "--stores",
                    stores,
                    "--templates",
                    str(CODE / "templates"),
                    "--out",
                    str(work),
                ],
            )
        if drawn != 0:
            failed_steps.append("Render README and visuals")
        self.clock.advance(45)

        # step: Commit data (the workflow's own bash)
        race = plan.pop("push_race", None)
        if race:
            self._foreign_commit(str(race.get("shape", "notes")))
            (self.root / "reject").write_text(str(int(race.get("rejects", 0))), encoding="utf-8")
        output.write_text("", encoding="utf-8")
        (self.root / "slept").write_text("", encoding="utf-8")
        done = subprocess.run(
            ["bash", "-e", "-o", "pipefail", "-c", self._commit],
            cwd=work,
            env=self._env(BRANCH="main", GITHUB_OUTPUT=str(output)),
            capture_output=True,
            text=True,
            check=False,
        )
        (self.root / "reject").write_text("0", encoding="utf-8")
        self._log.write(done.stdout + done.stderr)
        slept = sum(float(x) for x in (self.root / "slept").read_text(encoding="utf-8").split())
        self.clock.advance(8 + slept)
        run.commit = "success" if done.returncode == 0 else "failure"
        run.pushed = "pushed=true" in output.read_text(encoding="utf-8")
        if run.commit == "failure":
            failed_steps.append("Commit data")

        # steps: Did this run publish? / Alert / Owner signals / Fail the job
        _, out = self._call(
            alert.main, ["--data", data, "--code", run.code, "--conclusion", run.commit]
        )
        concluded = self._pairs(out)
        run.published = concluded.get("published") == "true"
        alert_md = self.root / "alert.md"
        proposals = self.root / "quarantine-proposals"
        alert_md.unlink(missing_ok=True)
        shutil.rmtree(proposals, ignore_errors=True)
        code, _ = self._call(
            alert.main,
            [
                "--data",
                data,
                "--code",
                run.code,
                "--run-url",
                f"https://github.test/runs/{run.number}",
                "--out",
                str(alert_md),
                "--proposals",
                str(proposals),
                "--stores",
                stores,
            ],
        )
        if code != 0:
            alert_md.write_text("Alert script failed; see the workflow run.\n", encoding="utf-8")
        if run.commit == "failure":
            with alert_md.open("a", encoding="utf-8") as fh:
                fh.write("\nStep `commit` did not complete; data was not committed.\n")
        for proposal in sorted(proposals.glob("*.md")) if proposals.exists() else []:
            if proposal.stem not in self._quarantined:
                self._quarantined.add(proposal.stem)
                self._signal(
                    "quarantine",
                    proposal.read_text(encoding="utf-8"),
                    store=proposal.stem,
                    run=run.number,
                )
        raised = alert_md.exists()
        if raised:
            self._signal("run-alert", alert_md.read_text(encoding="utf-8"), run=run.number)
        today = self.clock.now().date()
        weekly = self.root / "weekly.md"
        weekly.unlink(missing_ok=True)
        argv = ["--data", data, "--config", str(work / "config"), "--today", today.isoformat()]
        if today.isoweekday() == 7:
            argv += ["--weekly-out", str(weekly)]
        self._call(owner.main, argv)
        if weekly.exists():
            self._signal("weekly-check", weekly.read_text(encoding="utf-8"), run=run.number)
        run.red = bool(failed_steps) or (raised and not run.published)
        if run.red:
            why = ", ".join(failed_steps) or concluded.get("line") or "nothing was published"
            self._signal("job-red", f"daily: the run job failed ({why})", run=run.number)
        self.clock.advance(20)
        run.ended = self.clock.now()

        # jobs: pages (the dashboard) and site (the refresh of the site)
        if built == 0 and (site_out / "index.html").exists():
            html = (site_out / "index.html").read_text(encoding="utf-8")
            self.pages.append((run.ended + timedelta(seconds=70), "dashboard", html))
        if run.published and run.pushed:
            if "site_refresh_fails" in plan:
                run.notes.append("the site refresh was refused")
            else:
                self._push(run.ended + timedelta(seconds=320 + 75), "site_refresh")
        self._after(run, plan)

    def _after(self, run: DailyRun, plan: dict[str, Any]) -> None:
        ended = run.ended or self.clock.now()
        self.busy_until = ended
        if "afterrun_fails" not in plan or plan["afterrun_fails"].get("shape") != "never":
            self._push(ended + timedelta(seconds=25), "afterrun", cron=False)
        self._push(ended + timedelta(seconds=90), "trial")

    def _foreign_commit(self, shape: str) -> None:
        """Someone else's commit lands on main while the run job works."""
        self._git(self.owner, "fetch", "-q", "origin")
        self._git(self.owner, "checkout", "-q", "-f", "-B", "main", "origin/main")
        target = self.owner / {"readme": "README.md", "data": "data/lineup.json"}.get(
            shape, "notes.md"
        )
        if shape == "data" and target.exists():
            state = json.loads(target.read_text(encoding="utf-8"))
            state["journal"] = [*(state.get("journal") or []), {"on": "storm", "what": "a note"}]
            target.write_text(json.dumps(state, indent=1) + "\n", encoding="utf-8")
        else:
            with target.open("a", encoding="utf-8") as fh:
                fh.write(f"\nA line of {self.clock.now():%Y-%m-%d %H:%M}.\n")
        self._git(self.owner, "add", "-A")
        self._git(self.owner, "commit", "-q", "-m", "docs: a note")
        self._git(self.owner, "push", "-q", "origin", "main")

    # -- retry.yml and watchdog.yml ------------------------------------------------------------
    def _busy(self, slot: str, by: str) -> bool:
        day = slot[:10]
        return any(
            r.by == by and r.created.strftime("%Y-%m-%d") >= day and r.event == "workflow_dispatch"
            for r in self.runs
        ) or any(e.kind == "daily" for e in self.events)

    def _retry_look(self) -> None:
        import pricemon.schedule as schedule

        self._checkout("main")
        code, out = self._call(
            schedule.main, ["retry", "--runs", str(self.runner / "data" / "runs.jsonl"), "--due"]
        )
        got = self._pairs(out)
        if code != 0 or got.get("retry") != "true":
            return
        if self._busy(got.get("slot", ""), "retry"):
            return
        self._push(
            self.clock.now() + timedelta(seconds=20),
            "daily",
            event="workflow_dispatch",
            slot=got["slot"],
            by="retry",
        )

    def _watchdog(self) -> None:
        import pricemon.schedule as schedule

        self._checkout("main")
        code, out = self._call(
            schedule.main, ["check", "--runs", str(self.runner / "data" / "runs.jsonl")]
        )
        got = self._pairs(out)
        if code != 0 or got.get("covered") != "false":
            return
        if any(e.kind == "daily" for e in self.events):
            return
        slot = got.get("slot", "")
        self._push(
            self.clock.now() + timedelta(seconds=20),
            "daily",
            event="workflow_dispatch",
            slot=slot,
            by="watchdog",
        )
        self._signal(
            "watchdog", f"Scheduled daily run missed: slot {slot}. The watchdog started it."
        )

    # -- afterrun.yml ----------------------------------------------------------------------------
    def _read_page(self, url: str) -> str | None:
        import pricemon.afterrun as afterrun

        now = self.clock.now()
        kind = "dashboard" if url == afterrun.DASHBOARD else "site" if url in afterrun.SITE else ""
        if not kind:
            return (
                "<html><body><main>"
                + "A page of the storm with enough words. " * 12
                + "</main></body></html>"
            )
        shown = [html for when, what, html in self.pages if what == kind and when <= now]
        return shown[-1] if shown else None

    def _afterrun(self, plan: dict[str, Any], given: dict[str, Any]) -> None:
        import pricemon.afterrun as afterrun

        self._checkout("main")
        if not (self.runner / "data" / "status.json").exists():
            return
        after_json = self.root / "after.json"
        after_md = self.root / "after.md"
        after_json.unlink(missing_ok=True)
        after_md.unlink(missing_ok=True)
        crashed = "afterrun_fails" in plan and plan["afterrun_fails"].get("shape") == "crash"
        code = 1
        if not crashed:
            code, _ = self._call(
                afterrun.main,
                [
                    "--data",
                    str(self.runner / "data"),
                    "--pages",
                    "--wait",
                    "1500",
                    "--json",
                    str(after_json),
                    "--out",
                    str(after_md),
                ],
            )
        if not after_json.exists() or not after_json.read_text(encoding="utf-8").strip():
            verdict, marker = "RED", f"<!-- after-run failed {self.clock.now():%Y-%m-%d} -->"
            text = "After-run check: RED\n\nThe check itself failed: nothing was judged."
        else:
            got = json.loads(after_json.read_text(encoding="utf-8"))
            verdict, marker = str(got["verdict"]), str(got["marker"])
            text = after_md.read_text(encoding="utf-8") if after_md.exists() else verdict
        if verdict in ("YELLOW", "RED") and marker not in self._markers:
            self._markers.add(marker)
            self._signal("after-run", text, verdict=verdict)
        self._log.write(f"after-run: {verdict} (exit {code})\n")

    def _site_refresh(self) -> None:
        """steadydata.co takes the feed committed on main: its pages carry the feed's time
        and the three numbers the after-run check reads."""
        feed_text = self.show(self.head(), "data/public/feed.json")
        if not feed_text:
            return
        last = json.loads(feed_text).get("last_run") or {}
        html = (
            f'<html><body><main data-feed-at="{last.get("started_at", "")}">'
            f'<p><span data-m="stores_ok">{last.get("stores_ok")}</span> of '
            f'<span data-m="stores_total">{last.get("stores_total")}</span> stores, '
            f'<span data-m="rows_live">{int(last.get("rows_live") or 0):,}</span> rows</p>'
            "</main></body></html>"
        )
        self.pages.append((self.clock.now(), "site", html))

    # -- dataset.yml: the monthly release, built from the committed data -------------------------
    def _dataset(self) -> None:
        import pricemon.dataset as dataset

        self._checkout("main")
        here = Path.cwd()
        os.chdir(self.runner)  # the release takes the month's last snapshot from git
        try:
            code, out = self._call(
                dataset.main,
                [
                    "--data",
                    str(self.runner / "data"),
                    "--stores",
                    str(self.runner / "config" / "stores.yml"),
                    "--out",
                    str(self.root / "dataset"),
                    "--today",
                    self.clock.now().date().isoformat(),
                ],
            )
        finally:
            os.chdir(here)
        entry: dict[str, Any] = {
            "on": self.clock.now().date().isoformat(),
            "code": code,
            "said": out.strip(),
        }
        manifest = self.root / "dataset" / "huggingface" / "release.json"
        if code == 0 and manifest.exists():
            entry["release"] = json.loads(manifest.read_text(encoding="utf-8"))
        else:
            self._signal("job-red", f"dataset: {out.strip()[:300]}")
        self.datasets.append(entry)

    # -- the trial lane (its state functions; the reads come from the world) ---------------------
    def _trial(self) -> None:
        import pricemon.lineup as lineup
        import pricemon.stores as stores_mod
        import pricemon.trial as trial

        self._checkout("main")
        day = self.clock.now().date()
        if not trial.published_today(self.runner / "data" / "runs.jsonl", day):
            return
        state = trial.read_state(self.vault)
        stores_path = self.runner / "config" / "stores.yml"
        listed = {s.id for s in stores_mod.load_stores(stores_path, date.max)}
        benched = lineup.load_lineup(self.runner / "data" / lineup.LINEUP_FILE).get("benched") or []
        trial.sync(state, listed, benched, day)
        results = []
        for entry in trial.due(state, day):
            shop = self.world.shops.get(str(entry["id"]))
            good = shop is not None and shop.honest() and not shop.active
            results.append(
                {
                    "id": entry["id"],
                    "outcome": "ok" if good else "failed",
                    "retries": 0,
                    "answers": {"product .js": {"200": 1}} if good else {},
                    "currency_check": "proven today" if good else None,
                }
            )
        trial.record_reads(state, day, results)
        trial.write_state(self.vault, state)

    # -- the owner's weekly visit ------------------------------------------------------------------
    def _shard_of(self, sid: str, run: DailyRun, total: int) -> int | None:
        """The shard of this run that reads the store, as the shard step splits them."""
        import pricemon.run as run_mod
        from pricemon.stores import load_stores

        day = datetime.fromisoformat(run.run_at.replace("Z", "+00:00")).date()
        here = Path.cwd()
        os.chdir(self.runner)
        try:
            listed = load_stores(Path("config/stores.yml"), on=day, skip_moved=True)
        finally:
            os.chdir(here)
        for k in range(1, total + 1):
            if any(s.id == sid for s in run_mod.shard_stores(listed, day, k, total)):
                return k
        return None

    def _owner_visit(self) -> None:
        """Once a week a person looks: a moved store gets its new address, a store found
        at its old address is cleared, a shop that is gone is retired. The documented
        hand steps (docs/maintainers.md), nothing else."""
        import pricemon.moved as moved
        import pricemon.retire as retire

        self._survey()
        self._git(self.owner, "fetch", "-q", "origin")
        self._git(self.owner, "checkout", "-q", "-f", "-B", "main", "origin/main")
        data = self.owner / "data"
        stores_path = self.owner / "config" / "stores.yml"
        if not (data / moved.MOVED_FILE).exists():
            return
        state = moved.load_moved(data)
        todo = sorted(moved.still_moved(state, moved.configured_hosts(stores_path)))
        done = []
        for sid in todo:
            shop = self.world.shops.get(sid)
            if shop is None:
                continue
            if shop.gone:
                code, _ = self._call(
                    retire.main,
                    [
                        "--id",
                        sid,
                        "--reason",
                        "the shop is gone",
                        "--stores",
                        str(stores_path),
                        "--retired",
                        str(self.owner / "config" / "retired.yml"),
                        "--data",
                        str(data),
                        "--on",
                        self.clock.now().date().isoformat(),
                    ],
                )
                done.append(f"{sid} retired ({code})")
            elif shop.live_host != shop.listed_host:
                for path in (stores_path, data / "lineup.json"):
                    if path.exists():
                        text = path.read_text(encoding="utf-8")
                        path.write_text(
                            text.replace(shop.listed_host, shop.live_host), encoding="utf-8"
                        )
                shop.listed_host = shop.live_host
                self.world.end_sticky(shop, "moved_domain")
                done.append(f"{sid} address set")
            elif shop.redirect_to or shop.impostor is not None:
                continue  # another shop still answers there: nothing to do yet
            else:
                code, _ = self._call(
                    moved.main,
                    [
                        "--clear",
                        sid,
                        "--stores",
                        str(stores_path),
                        "--data",
                        str(data),
                        "--on",
                        self.clock.now().date().isoformat(),
                    ],
                )
                done.append(f"{sid} cleared ({code})")
        if not done:
            return
        self._git(self.owner, "add", "-A")
        if self._git(self.owner, "diff", "--cached", "--quiet", check=False).returncode == 0:
            return
        self._git(self.owner, "commit", "-q", "-m", "stores: the weekly look at moved stores")
        self._git(self.owner, "push", "-q", "origin", "main")
        self._log.write("owner visit: " + "; ".join(done) + "\n")

    def _survey(self) -> None:
        """The weekly survey reads the Terms of every store on the trial again (they are
        made-up stores: no page bans a reader), so its reading is never over 7 days old."""
        import pricemon.trial as trial

        if not self.survey or not (self.vault / trial.STATE_FILE).exists():
            return
        state = trial.read_state(self.vault)
        today = self.clock.now().date().isoformat()
        read = 0
        for s in state["stores"]:
            if s.get("state") in (trial.ON_TRIAL, trial.WAITING):
                s["terms"], s["terms_checked"] = "no_ban", today
                read += 1
        trial.write_state(self.vault, state)
        self._log.write(f"survey: the Terms of {read} stores on the trial read again\n")

    def finish(self) -> None:
        (self.root / "episodes.json").write_text(
            json.dumps(
                {"moved": self.world.moved_episodes, "not_played": self.world.unplayed}, indent=1
            ),
            encoding="utf-8",
        )
        (self.root / "signals.jsonl").write_text(
            "".join(json.dumps(s) + "\n" for s in self.signals), encoding="utf-8"
        )
        (self.root / "timeline.json").write_text(
            json.dumps(self.timeline, indent=1), encoding="utf-8"
        )
        pages = [
            {"at": w.strftime("%Y-%m-%dT%H:%M:%SZ"), "page": k, "html": h} for w, k, h in self.pages
        ]
        (self.root / "pages.json").write_text(json.dumps(pages), encoding="utf-8")
        (self.root / "datasets.json").write_text(
            json.dumps(self.datasets, indent=1), encoding="utf-8"
        )


def stores_yml(shops: list[Shop]) -> str:
    lines = ["# The made-up stores of the storm.", "stores:"]
    for s in shops:
        spec: dict[str, Any] = s.spec  # type: ignore[attr-defined]
        lines += [
            f"  - id: {s.sid}",
            f'    name: "{s.name}"',
            f"    category: {s.category}",
            f"    host: {s.host}",
            f"    recon_variants: {spec['rows']}",
            f"    recon_products: {spec['products']}",
            "    terms: no_ban",
        ]
    return "\n".join(lines) + "\nretired: []\n"


def trial_entry(shop: Shop, day: date) -> dict[str, Any]:
    spec: dict[str, Any] = shop.spec  # type: ignore[attr-defined]
    return {
        "id": shop.sid,
        "name": shop.name,
        "category": shop.category,
        "host": shop.host,
        "recon_variants": spec["rows"],
        "recon_products": spec["products"],
        "terms": "no_ban",
        "terms_checked": day.isoformat(),
        "state": "waiting",
        "added_on": day.isoformat(),
        "reads": [],
        "evidence": "storm: a made-up store on the trial",
        "via": "storm",
    }


@contextlib.contextmanager
def full_disk(after: int) -> Iterator[None]:
    """The disk fills up: after ``after`` files were opened for writing, every further
    write fails with "No space left on device" until the step ends."""
    left = [after]
    real_mkstemp = tempfile.mkstemp
    real_open = pathlib.Path.open
    real_write_text = pathlib.Path.write_text

    def spend() -> None:
        if left[0] <= 0:
            raise OSError(errno.ENOSPC, "No space left on device")
        left[0] -= 1

    def mkstemp(*args: Any, **kwargs: Any) -> Any:
        spend()
        return real_mkstemp(*args, **kwargs)

    def open_(self: Path, mode: str = "r", *args: Any, **kwargs: Any) -> Any:
        if re.search("[wax+]", mode):
            spend()
        return real_open(self, mode, *args, **kwargs)

    def write_text(self: Path, *args: Any, **kwargs: Any) -> Any:
        spend()
        left[0] += 1  # write_text opens the file itself: one write, counted once
        return real_write_text(self, *args, **kwargs)

    tempfile.mkstemp = mkstemp
    pathlib.Path.open = open_  # type: ignore[method-assign]
    pathlib.Path.write_text = write_text  # type: ignore[method-assign]
    try:
        yield
    finally:
        tempfile.mkstemp = real_mkstemp
        pathlib.Path.open = real_open  # type: ignore[method-assign]
        pathlib.Path.write_text = real_write_text  # type: ignore[method-assign]
