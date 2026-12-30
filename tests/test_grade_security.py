"""Grade review of 9 Dec 2026 (docs/reviews/2026-12-09-grade.md), security.

G-02: a store's own text (product title, option name, handle) never becomes Markdown
on the README: no link, no heading, no HTML, no broken table.
G-14, G-15, G-18, G-19, G-20: the workflows (permissions, credentials, the pinned
tool, code scanning, the secrets SECURITY.md names, retries).
"""

from __future__ import annotations

import re
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import cmarkgfm
import markdown
import pytest
import yaml

from pricemon.alert import render as render_alert
from pricemon.display import Display, md_code, md_text
from pricemon.readme import ROOT, context, render
from pricemon.run import RunConfig, process
from pricemon.stores import Store
from tests.test_outputs import fetched, product

D0 = datetime(2026, 12, 1, 6, 17, tzinfo=UTC)
EVIL_TITLE = (
    "Tote bag](https://evil.example/x) <img src=x onerror=alert(1)> **bold** `code` "
    "[again _under_ ~~gone~~ $x$ see https://evil.example/plain and www.evil.example"
)
EVIL_VARIANT = "Red\n\n# Injected heading\n\n[click](https://evil.example/v) | cell"
EVIL_HANDLE = "x) [y](https://evil.example/h"


def _readme_with_a_hostile_store(tmp_path: Path) -> str:
    stores = tmp_path / "stores.yml"
    stores.write_text(
        "stores:\n  - {id: a, name: Store A, category: audio, host: a.example, terms: no_ban}\n"
    )
    cfg = RunConfig(stores=stores, data=tmp_path / "data")

    def cat(price: str) -> list[dict[str, object]]:
        p = product(1, [(10, price, "80.00", True)])
        p["title"], p["handle"] = EVIL_TITLE, EVIL_HANDLE
        p["variants"][0]["title"] = EVIL_VARIANT
        return [p]

    day1 = D0 + timedelta(days=1)
    process(cfg, [fetched("a", cat("40.00"), D0)], D0, time.monotonic())
    process(cfg, [fetched("a", cat("30.00"), day1)], day1, time.monotonic())
    ctx = context(cfg.data, cfg.stores, ROOT / "config" / "public.yml", day1 + timedelta(hours=1))
    return render(ROOT / "templates" / "README.md.j2", ctx)


def test_store_text_cannot_write_markdown_on_the_readme(tmp_path: Path) -> None:
    text = _readme_with_a_hostile_store(tmp_path)
    # The move is shown by store category; no text or link of the store reaches the page.
    assert "| Audio | Price down (-25.0%) | $40.00 | $30.00 |" in text
    for hostile in ("Free gift]", "onerror", "Injected", "evil.example", "a.example", "Store A"):
        assert hostile not in text, hostile
    # No line of the README starts with the injected heading, and no table row is cut.
    assert not any(line.lstrip().startswith("# Injected") for line in text.splitlines())
    rows = [line for line in text.splitlines() if line.startswith("| Audio |")]
    assert rows
    assert all(line.rstrip().endswith("|") for line in rows)
    html = markdown.markdown(text, extensions=["tables"])
    for markup in ("<img src=x", "<h1>Injected", "<strong>bold</strong>", "<code>code</code>"):
        assert markup not in html, markup


def test_md_text_escapes_and_keeps_one_line() -> None:
    assert md_text("Tee [Final Sale] *new* a_b <30 | x ~y~ `z` \\") == (
        "Tee \\[Final Sale\\] \\*new\\* a\\_b \\<30 \\| x \\~y\\~ \\`z\\` \\\\"
    )
    assert md_text("line one\n\n# two\r\nthree") == "line one # two three"
    # A bare address is text, not a link GitHub would make clickable.
    assert md_text("see https://evil.example and WWW.evil.example") == (
        "see https\\://evil.example and WWW\\.evil.example"
    )
    assert md_text("$5 off $10") == "\\$5 off \\$10"
    assert md_text("mail a@evil.example") == "mail a@\u2060evil.example"
    # Ordinary names are untouched.
    for name in ("Sheets & Giggles", "Pa'lante Packs", "P.L.A.Y. Pet Lifestyle and You (2-pack)"):
        assert md_text(name) == name


def test_md_code_cannot_leave_its_code_span() -> None:
    assert md_code("a`b`c\nd | e") == "a'b'c d \\| e"
    assert md_code("") == ""


def test_store_text_is_text_in_the_alert_issue_too() -> None:
    """Review L10: a reason can carry a handle (".js mismatch") into the run-alert
    issue, which is Markdown; an error text can carry anything."""
    record = {
        "run_id": "r1",
        "status": "partial",
        "stores_ok": 1,
        "stores_total": 2,
        "error": "ValueError: bad `value` | here",
        "stores_not_updated": [
            {
                "store_id": "b",
                "status": "mismatch",
                "reason": "x](https://evil.example) @someone <b>: .js mismatch",
                "last_ok_at": None,
            }
        ],
    }
    text = render_alert(2, record, None)
    assert "](https://evil.example)" not in text
    assert "@someone" not in text  # no mention is sent from an alert
    assert "<b>" not in text
    # Outside a table a "|" needs no escape, and one would show (second review L3).
    assert "`ValueError: bad 'value' | here`" in text


def test_what_a_hold_quotes_from_a_store_is_text_in_the_alert() -> None:
    """Second review L2: a hold message quotes the currency codes a store's page
    shows, which are the store's text."""
    record = {
        "run_id": "r1",
        "status": "held",
        "stores_ok": 0,
        "stores_total": 2,
        "guard": {"holds": [{"key": "currency", "message": "currency proof shows ['<B>', '@AB']"}]},
    }
    text = render_alert(3, record, None)
    html = cmarkgfm.github_flavored_markdown_to_html(text)
    assert "<b>" not in html.lower()
    assert "@AB" not in text  # no mention


# What GitHub's own Markdown engine may make of a store's text, in the three places
# it is shown: a table cell and a link label on the README, a line of the run alert.
_BEFORE = ["", " ", "_", "*", "~", "(", "[", '"', "'", "-", ".", ",", ":", "/", "a", "1", "é"]
_BEFORE += ["<", ">", "|", "`", "\\", "#", "&", "$"]
_HOSTILE = [
    "www.evil.example",
    "WWW.evil.example/x",
    "http://evil.example",
    "https://evil.example/a?b=c",
    "ftp://evil.example",
    "mailto:a@evil.example",
    "xmpp:a@evil.example/x",
    "a@evil.example",
    "<https://evil.example>",
    "<a@evil.example>",
    "[x](https://evil.example)",
    "![x](https://evil.example/i.png)",
    "[x]: https://evil.example",
    "<b>bold</b>",
    "<img src=x onerror=alert(1)>",
    "&#x3c;script&#x3e;",
    "**b**",
    "__b__",
    "~~s~~",
    "`c`",
    "| a | b |",
    "# h",
    "> q",
]
_OWN_TAGS = {"table", "thead", "tbody", "tr", "th", "td", "ul", "li", "p", "code", "a"}


def test_store_text_stays_text_in_githubs_own_markdown_engine() -> None:
    """G-02 and the second review's H1: "_www.evil.example" passed a word-boundary
    rule and GitHub made it a link. Every hostile text, after every character that can
    stand before it, is rendered with cmark-gfm (the engine GitHub uses): the only
    link is the monitor's own, there is one cell, and no tag but the page's own."""
    bad: list[tuple[Any, ...]] = []
    for before in _BEFORE:
        for hostile in _HOSTILE:
            for raw in (f"Gift {before}{hostile}", f"{before}{hostile} tail"):
                cell = md_text(raw)
                pages = (
                    f"| Product |\n|---|\n| {cell} |\n",
                    f"[{cell}](https://ok.example/p)\n",
                    f"- not updated `s` (mismatch): {cell}\n",
                )
                for page in pages:
                    html = cmarkgfm.github_flavored_markdown_to_html(page)
                    links = set(re.findall(r'<a [^>]*href="([^"]*)"', html))
                    tags = set(re.findall(r"</?([a-zA-Z][a-zA-Z0-9]*)", html))
                    if links - {"https://ok.example/p"} or tags - _OWN_TAGS:
                        bad.append((raw, cell, sorted(links), sorted(tags - _OWN_TAGS)))
                    if page.startswith("|") and html.count("<td") != 1:
                        bad.append((raw, cell, "cells", html.count("<td")))
    assert bad == []
    # The case that was missed, by name.
    html = cmarkgfm.github_flavored_markdown_to_html(md_text("Gift card _www.evil.example"))
    assert "<a " not in html
    assert "www.evil.example" in html  # still readable


def test_a_handle_is_percent_encoded_in_links() -> None:
    store = Store(id="a", name="A", category="audio", host="a.example", terms="no_ban")
    display = Display([store])
    assert display.product_url("a", "plain-handle_1") == "https://a.example/products/plain-handle_1"
    assert display.product_url("a", "../../admin") == "https://a.example/products/..%2F..%2Fadmin"
    assert display.product_url("a", 'x" onmouseover="y') == (
        "https://a.example/products/x%22%20onmouseover%3D%22y"
    )
    assert display.product_url("a", "matcha-有機") == (
        "https://a.example/products/matcha-%E6%9C%89%E6%A9%9F"
    )
    assert display.product_url("a", "") == ""


# --- workflows (G-14, G-15, G-18, G-19, G-20) ---------------------------------------

WORKFLOWS = sorted((ROOT / ".github" / "workflows").glob("*.yml"))
UV_VERSION = "0.13.13"


def _load(path: Path) -> dict[str, Any]:
    data = yaml.safe_load(path.read_text())
    assert isinstance(data, dict)
    return data


def _steps(path: Path) -> list[tuple[str, dict[str, Any], dict[str, Any]]]:
    return [(name, job, step) for name, job in _load(path)["jobs"].items() for step in job["steps"]]


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_a_workflow_grants_nothing_and_each_job_names_its_permissions(path: Path) -> None:
    """G-19: no token is wider than its job needs (checks.yml and watchdog.yml gave
    write permissions to the whole workflow)."""
    workflow = _load(path)
    assert workflow["permissions"] == {}, path.name
    for name, job in workflow["jobs"].items():
        assert isinstance(job.get("permissions"), dict), f"{path.name}:{name}"
        assert job["permissions"], f"{path.name}:{name} names no permission"


WRITERS = {
    # The only jobs that write: what they write, and nothing else.
    ("daily.yml", "run"): {"contents": "write", "issues": "write", "actions": "read"},
    ("daily.yml", "pages"): {"pages": "write", "id-token": "write"},
    ("checks.yml", "run"): {"contents": "write", "issues": "write", "actions": "read"},
    ("watchdog.yml", "check"): {"contents": "read", "actions": "write", "issues": "write"},
    # Keeps the after-run issue true (D-090); reads the monitor's own pages, no store.
    ("afterrun.yml", "check"): {"contents": "read", "issues": "write"},
    ("afterrun.yml", "second"): {"contents": "read", "issues": "write"},
    # Starts the one same-day retry of the daily run (D-087); reads no store.
    ("retry.yml", "retry"): {"contents": "read", "actions": "write"},
    ("codeql.yml", "analyze"): {"contents": "read", "security-events": "write"},
    # The battle commits proof/ (aggregates only) and reads its own jobs (D-081).
    ("battle.yml", "publish"): {"contents": "write", "actions": "read"},
}


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_only_the_named_jobs_hold_a_write_permission(path: Path) -> None:
    for name, job in _load(path)["jobs"].items():
        expected = WRITERS.get((path.name, name))
        if expected is None:
            assert "write" not in job["permissions"].values(), f"{path.name}:{name}"
        else:
            assert job["permissions"] == expected, f"{path.name}:{name}"


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_a_job_that_does_not_push_keeps_no_git_credentials(path: Path) -> None:
    """G-19: the checkout leaves the token on disk only where the job pushes. A checkout
    of another repository (the battle's private vault, D-081) keeps its key only where
    the job writes to that repository (``pricemon.battle.vault push``)."""
    for name, job in _load(path)["jobs"].items():
        runs = [str(s.get("run") or "") for s in job["steps"]]
        for step in job["steps"]:
            if "actions/checkout" not in str(step.get("uses") or ""):
                continue
            other_repo = bool((step.get("with") or {}).get("repository"))
            marker = "pricemon.battle.vault push" if other_repo else "git push"
            pushes = any(marker in r for r in runs)
            kept = (step.get("with") or {}).get("persist-credentials", True)
            assert kept is pushes, f"{path.name}:{name} persist-credentials"


def test_uv_is_pinned_to_one_version_everywhere() -> None:
    """G-15: the tool that installs and runs the pipeline is a fixed version, the same
    in every workflow; a new uv release cannot change the 06:17 run."""
    seen = []
    for path in WORKFLOWS:
        for _, _, step in _steps(path):
            if "astral-sh/setup-uv" in str(step.get("uses") or ""):
                seen.append((path.name, (step.get("with") or {}).get("version")))
    assert len(seen) >= 6
    assert {v for _, v in seen} == {UV_VERSION}, seen
    # The maintainers' guide names the same version (how to move it is said there).
    assert f"uv {UV_VERSION}" in (ROOT / "docs" / "maintainers.md").read_text()


def test_a_code_scanning_workflow_covers_the_code_and_the_workflows() -> None:
    """G-18: static analysis (CodeQL) of the Python code and of the workflow files."""
    path = ROOT / ".github" / "workflows" / "codeql.yml"
    workflow: dict[Any, Any] = _load(path)
    job = workflow["jobs"]["analyze"]
    assert set(job["strategy"]["matrix"]["language"]) == {"python", "actions"}
    uses = [str(s.get("uses") or "") for s in job["steps"]]
    assert any(u.startswith("github/codeql-action/init@") for u in uses)
    assert any(u.startswith("github/codeql-action/analyze@") for u in uses)
    triggers = workflow["on" if "on" in workflow else True]  # PyYAML reads `on` as True
    assert {"push", "schedule"} <= set(triggers)


def test_security_md_names_every_secret_the_workflows_read() -> None:
    """G-20: SECURITY.md said the only secret is GOOGLE_SA_JSON; dataset.yml reads two
    more."""
    used = set()
    for path in WORKFLOWS:
        used |= set(re.findall(r"secrets\.([A-Z][A-Z0-9_]+)", path.read_text()))
    used.discard("GITHUB_TOKEN")
    assert {"GOOGLE_SA_JSON", "HF_TOKEN", "KAGGLE_KEY"} <= used
    text = (ROOT / "SECURITY.md").read_text()
    assert [s for s in sorted(used) if f"`{s}`" not in text] == []
    assert "only secret" not in text
    # The upload steps run on main only; the first step reads both on any branch to see
    # which is set, and the file says so (review L3).
    gate = next(
        s
        for _, _, s in _steps(ROOT / ".github" / "workflows" / "dataset.yml")
        if s.get("id") == "gate"
    )
    assert {"HF_TOKEN", "KAGGLE_KEY"} <= set(gate["env"])
    assert "on any branch" in text


def _sleeps(run: str) -> list[int]:
    found = re.search(r"for wait in ([\d ]+); do", run)
    return [int(x) for x in found.group(1).split()] if found else []


def test_the_data_commit_and_the_shard_download_outlast_a_short_outage() -> None:
    """G-14: the push gave up after 30 seconds and the shard download had one try, so a
    brief GitHub incident lost a day that had been read."""
    steps = {s.get("name"): s for _, _, s in _steps(ROOT / ".github" / "workflows" / "daily.yml")}
    waits = _sleeps(steps["Commit data"]["run"])
    assert len(waits) >= 8, waits
    assert sum(waits) >= 180, waits
    assert max(waits) <= 60, waits
    assert waits[-1] == 0, waits  # no wait after the last try (review L8)
    download = steps["Download the shards"]["run"]
    assert len(_sleeps(download)) >= 3
    assert "gh run download" in download
    checks = {s.get("name"): s for _, _, s in _steps(ROOT / ".github" / "workflows" / "checks.yml")}
    assert sum(_sleeps(checks["Commit results"]["run"])) >= 180
