"""The check after the daily run (D-090): what it calls green, yellow and red, and why.

The numbers are those of the real run of 22 Dec 2026 (155 of 158 stores, 3 not updated),
and the held run of 1 Dec 2026."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
import yaml

from pricemon import afterrun
from pricemon.afterrun import DASHBOARD, HOME, LIVE, OTHERS, PAGES, check, look, main
from pricemon.schedule import AFTERRUN_CRONS, CRONS

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "afterrun.yml"

RUN: dict[str, Any] = {
    "run_id": "20261222T061715Z",
    "started_at": "2026-12-22T06:17:15Z",
    "status": "partial",
    "stores_ok": 155,
    "stores_total": 158,
    "stores_published": 155,
    "rows_published": 106573,
    "rows_live": 107665,
    "hold_reasons": [],
    "stores_not_updated": [
        {
            "store_id": "nugget",
            "reason": "held by a check: nugget: rows fell from 281 to 181",
            "last_ok_at": "2026-12-21T06:40:00Z",
        }
    ],
}
BEFORE: dict[str, Any] = {"run_id": "20261221T061709Z", "started_at": "2026-12-21T06:17:09Z"}
TEXT = "Prices and stock of real US stores, read once a day and checked. " * 6


def at(hour: int, minute: int = 0, day: int = 22) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=UTC)


def site(
    at: str = "2026-12-22T06:53:15Z", ok: str = "155", rows: str = "107,665", extra: str = ""
) -> str:
    return (
        f'<html data-feed-at="{at}"><body><p>{TEXT}</p><b data-m="stores_ok">{ok}</b> of '
        f'<b data-m="stores_total">158</b>, <b data-m="rows_live">{rows}</b> rows{extra}'
        "</body></html>"
    )


def dash(when: str = "22 Dec 2026, 06:17 UTC", stores: str = "155 of 158 stores") -> str:
    return f"<html><body><p>{TEXT}</p><p>Run of {when}</p><p>{stores}</p></body></html>"


def pages(**changed: str | None) -> dict[str, str | None]:
    plain = f"<html><body><p>{TEXT}</p></body></html>"
    names = {"home": HOME, "live": LIVE, "dashboard": DASHBOARD, "other": OTHERS[0]}
    found: dict[str, str | None] = {HOME: site(), LIVE: site(), DASHBOARD: dash()}
    found |= dict.fromkeys(OTHERS, plain)
    return found | {names[key]: html for key, html in changed.items()}


def judge(run: dict[str, Any] | None = None, **kw: Any) -> afterrun.Report:
    last = {**RUN, **(run or {})}
    feed = kw.pop("feed", {"last_run": deepcopy(last)})
    return check(
        {"last_run": last}, feed, kw.pop("before", BEFORE), kw.pop("now", at(7, 1)), kw.pop("pages")
    )


# ---- the verdict ----


def test_the_real_day_of_22_december_is_green_with_its_numbers() -> None:
    report = judge(pages=pages())
    assert (report.verdict, report.reasons) == ("GREEN", [])
    assert report.numbers.endswith("155 of 158 stores published, 106,573 rows, 107,665 live.")
    assert any(n.startswith("not updated today, first day: nugget") for n in report.notes)


def test_before_the_run_is_due_nothing_is_judged_and_after_it_a_missing_run_is_red() -> None:
    early = judge(now=at(5, day=23), pages=pages())
    assert (early.verdict, early.reasons) == ("NOT DUE", [])
    late = judge(now=at(7, 31, day=23), pages=pages())
    assert late.verdict == "RED"
    assert "slot 2026-12-23T06:17Z" in late.reasons[0]  # the value the gate accepts late


def test_the_held_run_of_1_december_is_red_with_its_reason_and_no_hand_restart() -> None:
    held = {
        "run_id": "20261201T061714Z",
        "started_at": "2026-12-01T06:17:14Z",
        "status": "held",
        "stores_published": 0,
        "hold_reasons": ["pebblebee: rows fell from 61 to 12"],
    }
    now = datetime(2026, 12, 1, 7, tzinfo=UTC)
    report = judge(held, now=now, feed={"last_run": BEFORE}, pages=pages())
    assert (report.verdict, len(report.reasons)) == ("RED", 1)
    assert report.notes == ["the feed and the site keep the last good run"]  # nothing to wait for
    assert "pebblebee: rows fell from 61 to 12" in report.reasons[0]
    assert "Do not start it again by hand" in report.reasons[0]


@pytest.mark.parametrize(
    ("published", "listed", "verdict"),
    [
        # 160 listed, the size the limits were made for: 150 and 140, as before
        (150, 160, "GREEN"),
        (149, 160, "YELLOW"),
        (140, 160, "YELLOW"),
        (139, 160, "RED"),
        # 154 listed since 28 Dec 2026 (D-097): the same share, 15 of 16 and 7 of 8 (D-098)
        (145, 154, "GREEN"),
        (144, 154, "YELLOW"),
        (143, 154, "YELLOW"),  # the run of 28 Dec stays a yellow day
        (135, 154, "YELLOW"),
        (134, 154, "RED"),
        # a longer list never asks for less than its share
        (187, 200, "YELLOW"),
        (174, 200, "RED"),
    ],
)
def test_the_floor_of_stores_is_a_share_of_the_list(
    published: int, listed: int, verdict: str
) -> None:
    run = {"stores_published": published, "stores_ok": published, "stores_total": listed}
    page = dash(stores=f"{published} of {listed} stores")
    home = site(ok=str(published)).replace(">158<", f">{listed}<")
    shown = pages(dashboard=page, home=home, live=home)
    assert judge(run, pages=shown).verdict == verdict


def test_a_list_that_breaks_down_in_a_day_is_red_though_all_its_stores_were_read() -> None:
    run = {"stores_published": 30, "stores_ok": 30, "stores_total": 30}
    home = site(ok="30").replace(">158<", ">30<")
    shown = pages(dashboard=dash(stores="30 of 30 stores"), home=home, live=home)
    before = {**BEFORE, "stores_total": 158}
    assert judge(run, before=before, pages=shown).verdict == "RED"


@pytest.mark.parametrize("listed", [None, 0, "many"])
def test_a_run_without_the_size_of_its_list_keeps_the_old_limits(listed: object) -> None:
    assert afterrun.floors(listed) == (150, 140)


def test_no_rows_is_red() -> None:
    assert judge({"rows_published": 0}, pages=pages()).verdict == "RED"


def test_a_store_missing_two_runs_in_a_row_is_yellow() -> None:
    gone = [{"store_id": "nugget", "reason": "http 404", "last_ok_at": "2026-12-20T06:40:00Z"}]
    report = judge({"stores_not_updated": gone}, pages=pages())
    assert (report.verdict, len(report.reasons)) == ("YELLOW", 1)
    assert "two runs in a row: nugget (http 404)" in report.reasons[0]
    never = [{"store_id": "nugget", "reason": "http 404", "last_ok_at": None}]
    assert judge({"stores_not_updated": never}, pages=pages()).verdict == "YELLOW"


def test_a_feed_of_another_run_or_with_another_number_is_red() -> None:
    old = judge(feed={"last_run": BEFORE}, pages=pages())
    assert "holds run 20261221T061709Z, not this run" in old.reasons[0]
    other = judge(feed={"last_run": {**RUN, "stores_published": 158}}, pages=pages())
    assert other.reasons == ["RED: feed says stores_published 158, the run 155"]


# ---- the pages ----


def test_a_site_behind_is_a_note_in_the_morning_and_yellow_after_1230() -> None:
    behind = pages(home=site(at="2026-12-21T06:53:54Z", ok="158", rows="107,831"))
    assert judge(pages=behind).verdict == "GREEN"
    late = judge(pages=behind, now=at(12, 30))
    assert late.verdict == "YELLOW"
    assert "still shows the data of 21 Dec 06:53 UTC" in late.reasons[0]


@pytest.mark.parametrize(
    ("home", "said"),
    [
        (site(ok="158"), "shows stores_ok 158, the run has 155"),
        (site(ok=""), "stores_ok is empty"),
        (site(extra="<p>NaN stores</p>"), "shows NaN"),
        (site(extra="<p><span>Infinity</span></p>"), "shows Infinity"),
        ("<html><body>moved</body></html>", "carries no data time"),
    ],
)
def test_a_page_with_a_wrong_or_empty_number_is_red(home: str, said: str) -> None:
    report = judge(pages=pages(home=home))
    assert report.verdict == "RED"
    assert any(said in r for r in report.reasons)


def test_what_a_visitor_does_not_see_or_a_product_name_is_no_fault() -> None:
    """Real pages of 18 to 21 Dec: an empty number inside a hidden part, and a product
    called Infinity."""
    extra = (
        '<span hidden>API <b data-m="ss_jsonld_checked"></b></span><script>var a = NaN</script>'
        "<br><a>Infinity 2.0 Long Sleeve T-Shirt</a>"
    )
    assert judge(pages=pages(live=site(extra=extra))).verdict == "GREEN"


def test_a_dashboard_of_another_run_or_count_is_red() -> None:
    assert judge(pages=pages(dashboard=dash(stores="158 of 158 stores"))).verdict == "RED"
    old = pages(dashboard=dash(when="21 Dec 2026, 06:17 UTC"))
    assert judge(pages=old).verdict == "GREEN"  # still being published
    assert judge(pages=old, now=at(12, 30)).verdict == "RED"


def test_an_unread_page_is_said_and_never_called_fine() -> None:
    report = judge(pages=pages(home=None))
    assert report.verdict == "GREEN"
    assert f"not read: {HOME}" in report.notes
    assert not any(n.startswith(f"{HOME} shows") for n in report.notes)
    assert judge(pages=dict.fromkeys(PAGES)).verdict == "YELLOW"


def test_a_broken_product_page_is_yellow() -> None:
    assert judge(pages=pages(other="<html><body>404</body></html>")).verdict == "YELLOW"


# ---- waiting, the marker, the command ----


def test_it_waits_for_the_site_and_reads_only_what_is_behind() -> None:
    old = site(at="2026-12-21T06:53:54Z")
    seen: list[str] = []
    slept: list[float] = []

    def read(url: str) -> str | None:
        seen.append(url)
        return old if url == HOME and len(slept) < 2 else pages()[url]

    report = look(
        {"last_run": RUN}, {"last_run": RUN}, BEFORE, 1500, lambda: at(7, 5), read, slept.append
    )
    assert report.verdict == "GREEN"
    assert not any("still shows" in n for n in report.notes)
    assert slept == [240, 240]
    assert seen == [*PAGES, HOME, HOME]


def test_it_stops_waiting_when_the_time_is_used_up() -> None:
    old = site(at="2026-12-21T06:53:54Z")
    slept: list[float] = []
    report = look(
        {"last_run": RUN},
        {"last_run": RUN},
        BEFORE,
        500,
        lambda: at(12, 40),
        lambda url: pages(home=old)[url],
        slept.append,
    )
    assert (report.verdict, slept) == ("YELLOW", [240, 240])


def test_the_same_finding_has_the_same_marker_only_on_the_same_day() -> None:
    one = judge({"stores_published": 149}, pages=None)
    again = judge({"stores_published": 149}, pages=None, now=at(9))
    other = judge({"stores_published": 148}, pages=None)
    assert one.marker == again.marker != other.marker
    assert one.marker in one.markdown()


def _data(folder: Path, run: dict[str, Any]) -> Path:
    (folder / "public").mkdir(parents=True)
    (folder / "status.json").write_text(json.dumps({"last_run": run}))
    (folder / "public" / "feed.json").write_text(json.dumps({"last_run": run}))
    (folder / "runs.jsonl").write_text("\n".join(json.dumps(r) for r in (BEFORE, run)) + "\n")
    return folder


def test_the_command_writes_both_files_and_ends_1_only_on_red(tmp_path: Path) -> None:
    out, js = tmp_path / "after.md", tmp_path / "after.json"
    common = ["--now", "2026-12-22T07:01:00Z", "--out", str(out), "--json", str(js)]
    good = _data(tmp_path / "good", RUN)
    assert main(["--data", str(good), *common]) == 0
    assert json.loads(js.read_text())["verdict"] == "GREEN"
    assert out.read_text().startswith("After-run check: GREEN, 2026-12-22\n")
    bad = _data(tmp_path / "bad", {**RUN, "status": "crashed"})
    assert main(["--data", str(bad), *common]) == 1
    assert json.loads(js.read_text())["verdict"] == "RED"


# ---- the workflow ----


def _workflow() -> dict[Any, Any]:
    loaded: dict[Any, Any] = yaml.safe_load(WORKFLOW.read_text())
    return loaded


def test_the_workflow_follows_the_daily_run_and_its_own_lines_are_no_run_slots() -> None:
    on = _workflow()[True]  # PyYAML reads the key `on` as True
    assert tuple(s["cron"] for s in on["schedule"]) == AFTERRUN_CRONS
    assert not set(AFTERRUN_CRONS) & set(CRONS)
    assert on["workflow_run"] == {
        "workflows": ["daily"],
        "types": ["completed"],
        "branches": ["main"],
    }


def test_the_workflow_starts_no_run_of_the_monitor_and_reads_no_store() -> None:
    text = WORKFLOW.read_text()
    assert "daily.yml -R" not in text
    assert "pricemon.run" not in text
    assert "git push" not in text


def test_a_check_that_fails_itself_is_red_not_silent(tmp_path: Path) -> None:
    """The check step on a folder with no data: it writes a RED report by itself."""
    step = next(s for s in _workflow()["jobs"]["check"]["steps"] if s.get("id") == "check")
    shutil.copytree(ROOT / "src" / "pricemon", tmp_path / "src" / "pricemon")
    done = subprocess.run(
        ["/bin/bash", "-e", "-c", step["run"]],
        cwd=tmp_path,
        env={
            "PATH": f"{Path(sys.executable).parent}:/usr/bin:/bin",
            "GITHUB_OUTPUT": str(tmp_path / "output"),
            "GITHUB_STEP_SUMMARY": str(tmp_path / "summary"),
        },
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr  # the last step ends the job red, after the issue
    assert "verdict=RED" in (tmp_path / "output").read_text()
    assert "nothing was judged" in (tmp_path / "summary").read_text()


ISSUE_GH = """#!/bin/bash
echo "$*" >> calls
case "$1 $2" in
  "issue list") cat open 2>/dev/null || true ;;
  "issue view") cat body ;;
esac
"""


@pytest.mark.parametrize(
    ("verdict", "is_open", "body", "expected"),
    [
        ("NOT DUE", False, "", []),
        ("GREEN", False, "", []),
        ("GREEN", True, "", ["issue close"]),
        ("YELLOW", False, "", ["issue create"]),
        ("RED", True, "another day", ["issue comment"]),
        ("RED", True, "<!-- m1 -->", []),
    ],
)
def test_the_issue_is_opened_updated_and_closed_once(
    tmp_path: Path, verdict: str, is_open: bool, body: str, expected: list[str]
) -> None:
    step = next(
        s for s in _workflow()["jobs"]["check"]["steps"] if "after-run issue" in str(s.get("name"))
    )
    (tmp_path / "bin").mkdir()
    gh = tmp_path / "bin" / "gh"
    gh.write_text(ISSUE_GH)
    gh.chmod(0o755)
    (tmp_path / "after.md").write_text(f"After-run check: {verdict}, 2026-12-22\n\nnumbers\n")
    (tmp_path / "body").write_text(body)
    if is_open:
        (tmp_path / "open").write_text("7\n")
    done = subprocess.run(
        ["/bin/bash", "-e", "-c", step["run"]],
        cwd=tmp_path,
        env={
            "PATH": f"{tmp_path / 'bin'}:/usr/bin:/bin",
            "VERDICT": verdict,
            "MARKER": "<!-- m1 -->",
            "RUN_URL": "https://github.com/o/r/actions/runs/1",
            "GITHUB_REPOSITORY": "o/r",
        },
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    calls = (tmp_path / "calls").read_text().splitlines() if (tmp_path / "calls").exists() else []
    writes = [" ".join(c.split()[:2]) for c in calls]
    assert [w for w in writes if w in {"issue create", "issue comment", "issue close"}] == expected


MAIL_GH = """#!/bin/bash
echo "$*" >> calls
case "$1 $2" in
  "workflow run") exit "${REFUSED:-0}" ;;
  "run list") echo "$STATE" ;;
esac
"""


@pytest.mark.parametrize(
    ("env", "code", "said"),
    [
        ({"MAIL_REPO": ""}, 0, "not connected"),
        ({"STATE": "completed success"}, 0, "the daily mail is out"),
        ({"STATE": "completed failure"}, 1, "did not go out (completed failure)"),
        ({"STATE": "in_progress "}, 1, "had not ended after 10 minutes"),
        ({"REFUSED": "1"}, 1, "could not be started"),
    ],
)
def test_the_daily_mail_is_started_and_watched(
    tmp_path: Path, env: dict[str, str], code: int, said: str
) -> None:
    step = next(
        s for s in _workflow()["jobs"]["check"]["steps"] if "daily mail" in str(s.get("name"))
    )
    (tmp_path / "bin").mkdir()
    gh = tmp_path / "bin" / "gh"
    gh.write_text(MAIL_GH)
    gh.chmod(0o755)
    done = subprocess.run(
        ["/bin/bash", "-e", "-c", step["run"]],
        cwd=tmp_path,
        env={
            "PATH": f"{tmp_path / 'bin'}:/usr/bin:/bin",
            "MAIL_REPO": "o/mail",
            "GH_TOKEN": "t",
            "VERDICT": "GREEN",
            "PAUSE": "0",
            **env,
        },
        capture_output=True,
        text=True,
        check=False,
    )
    assert (done.returncode, said in done.stdout) == (code, True), done.stdout + done.stderr
    calls = (tmp_path / "calls").read_text() if (tmp_path / "calls").exists() else ""
    if env.get("MAIL_REPO") == "":
        assert calls == ""
    else:
        started = (
            "workflow run daily-mail.yml -R o/mail --ref main -f by=after-run -f verdict=GREEN"
        )
        assert calls.splitlines()[0] == started
