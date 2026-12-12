"""The battle survey: F1's Terms check first, recon features for no_ban stores only, the
merge into the vault's list, and the vault writes (docs/battle.md, "The survey")."""

from __future__ import annotations

import asyncio
import json
import subprocess
from datetime import date
from pathlib import Path
from typing import Any

import httpx
import pytest
import yaml

from pricemon.battle import storelist, survey, vault
from pricemon.battle.fakeshop import FakeShops, ShopSpec, VirtualClock
from pricemon.polite import EdgeGuard

DAY = date(2026, 12, 12)


def test_due_candidates_have_no_reading_or_one_older_than_90_days() -> None:
    cands: list[dict[str, Any]] = [
        {"host": "a.example"},
        {"host": "b.example", "f1_terms": {"result": "ban", "checked": "2026-12-01"}},
        {"host": "c.example", "f1_terms": {"result": "no_ban", "checked": "2026-08-01"}},
    ]
    assert [c["host"] for c in survey.due(cands, DAY)] == ["a.example", "c.example"]
    assert survey.plan(cands, DAY) == 1
    many: list[dict[str, Any]] = [{"host": f"s{i}.ex"} for i in range(survey.PER_SHARD * 30)]
    assert survey.plan(many, DAY) == survey.MAX_SHARDS


def test_a_host_is_in_one_stable_shard() -> None:
    assert survey.shard_of("www.a.example", 7) == survey.shard_of("A.example", 7)
    assert {survey.shard_of(f"s{i}.example", 7) for i in range(200)} == set(range(1, 8))


def _survey(specs: list[ShopSpec]) -> list[dict[str, Any]]:
    clock = VirtualClock()
    client = httpx.AsyncClient(transport=httpx.MockTransport(FakeShops(specs)))
    edge = EdgeGuard(interval_s=4.0, jitter_s=2.0, sleep=clock.sleep, clock=clock.clock)
    cands = [{"host": s.host, "category": s.category} for s in specs]
    rows, _ = asyncio.run(clock.drive(survey.read(cands, DAY, client=client, edge=edge)))
    return sorted(rows, key=lambda r: r["host"])


def test_terms_first_then_features_for_no_ban_stores_only() -> None:
    specs = [
        ShopSpec(host="open.example", category="pet", products=30, meta_currency="CAD"),
        ShopSpec(host="template.example", products=30, terms="ban"),
        ShopSpec(host="headless.example", catalog="404", terms="404"),
    ]
    by = {r["host"].split(".")[0]: r for r in _survey(specs)}
    assert by["open"]["terms"]["result"] == "no_ban"
    assert by["open"]["terms"]["checked"] == "2026-12-12"
    assert by["open"]["features"]["products"] == 30
    assert by["open"]["features"]["meta_currency"] == "CAD"
    assert by["open"]["features"]["products_json"] is True
    assert by["template"]["terms"]["result"] == "ban"
    assert "features" not in by["template"]  # no catalog read for a ban
    assert by["headless"]["terms"]["result"] == "none_found"
    assert "features" not in by["headless"]
    assert by["template"]["requests"] == 2  # robots.txt and the Terms page, nothing more
    spec_paths = specs[1].requests
    assert "/products.json" not in spec_paths


def _vault(tmp_path: Path) -> Path:
    folder = tmp_path / "f1"
    folder.mkdir()
    old = storelist.BattleStore(
        host="was-open.example",
        category="pet",
        tier="T1",
        tier_why="",
        terms=storelist.Terms("no_ban", "2026-08-01", "recon-005"),
        features={"products": 10, "products_json": True},
    )
    stays = storelist.BattleStore(
        host="slow.example",
        category="pet",
        tier="T1",
        tier_why="",
        terms=storelist.Terms("no_ban", "2026-12-01", "recon-012"),
        features={"products": 10, "products_json": True},
    )
    storelist.save(folder, [old, stays], date(2026, 12, 9), ["test"])
    (folder / vault.CANDIDATES_FILE).write_text(
        yaml.safe_dump({"candidates": [{"host": "was-open.example", "sources": ["f1 recon"]}]})
    )
    vault.write_jsonl(
        folder / "2026-12-05" / "stores.jsonl", [{"id": stays.id, "outcome": "rate_limited"}]
    )
    return folder


def test_the_merge_adds_no_ban_stores_drops_bans_and_moves_hard_stores(tmp_path: Path) -> None:
    folder = _vault(tmp_path)
    rows: list[dict[str, Any]] = [
        {"host": "was-open.example", "terms": {"result": "ban", "checked": "2026-12-12"}},
        {
            "host": "new.example",
            "served_host": "www.new.example",
            "category": "audio",
            "terms": {"result": "no_ban", "checked": "2026-12-12", "page": "/policies/x"},
            "features": {"products": 2500, "variants": 2600, "products_json": True},
        },
        {
            "host": "notshop.example",
            "terms": {"result": "no_ban", "checked": "2026-12-12"},
            "features": {"products_json": False},
        },
        {"host": "gone.example", "terms": None},
    ]
    counts = survey.merge(folder, rows, DAY, "survey-2026-12-12")
    assert counts == {"ban": 1, "no_ban": 2, "not_shopify": 1, "unread": 1, "listed": 2}
    stores = {s.host: s for s in storelist.load(folder)}
    assert set(stores) == {"www.new.example", "slow.example"}
    assert stores["www.new.example"].tier == "T2"
    assert stores["www.new.example"].terms.run == "survey-2026-12-12"
    assert stores["slow.example"].tier == "T5"  # the latest battle saw it answer 429
    cands = yaml.safe_load((folder / vault.CANDIDATES_FILE).read_text())["candidates"]
    by = {c["host"]: c for c in cands}
    assert by["was-open.example"]["f1_terms"] == {"result": "ban", "checked": "2026-12-12"}
    assert by["new.example"]["f1_terms"]["result"] == "no_ban"


def test_the_survey_commands_fail_closed_without_the_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("BATTLE_VAULT_KEY", raising=False)
    monkeypatch.setenv("BATTLE_VAULT_DIR", str(_vault(tmp_path)))
    for argv in (["plan"], ["read", "--shard", "1/1", "--out", str(tmp_path / "o")]):
        with pytest.raises(SystemExit, match="BATTLE_VAULT_KEY missing"):
            survey.main(argv)
    assert not (tmp_path / "o").exists()


def test_the_survey_commands_print_counts_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = _vault(tmp_path)
    monkeypatch.setenv("BATTLE_VAULT_KEY", "k")
    monkeypatch.setenv("BATTLE_VAULT_DIR", str(folder))

    async def fake_read(cands: list[dict[str, Any]], day: date, **_: Any) -> Any:
        print("a store line that names was-open.example")  # the collector's own output
        rows = [{"host": c["host"], "terms": {"result": "ban", "checked": "x"}} for c in cands]
        return rows, EdgeGuard()

    monkeypatch.setattr(survey, "read", fake_read)
    assert survey.main(["--day", "2026-12-12", "plan"]) == 0
    assert (
        survey.main(["--day", "2026-12-12", "read", "--shard", "1/1", "--out", str(tmp_path / "o")])
        == 0
    )
    counts = tmp_path / "counts.json"
    args = ["--day", "2026-12-12", "merge", "--in", str(tmp_path / "o"), "--date", "2026-12-12"]
    assert survey.main([*args, "--counts", str(counts)]) == 0
    out = capsys.readouterr().out
    assert "was-open" not in out
    assert "shards=[1]" in out
    assert "was-open.example" in (tmp_path / "o" / "survey-1.log").read_text()
    assert json.loads(counts.read_text())["stores"] == 1
    assert (folder / "survey" / "2026-12-12" / "survey-2026-12-12.jsonl").is_file()
    # A second survey the same day keeps the first one's results.
    assert survey.main([*args, "--counts", str(counts)]) == 0
    assert (folder / "survey" / "2026-12-12" / "survey-2026-12-12-r2.jsonl").is_file()
    assert "survey-2026-12-12-r2" in capsys.readouterr().out


def test_the_vault_push_command_copies_commits_and_pushes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def git(*args: str, cwd: Path = tmp_path) -> str:
        return subprocess.run(
            ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
        ).stdout

    git("init", "-q", "--bare", "remote.git")
    git("clone", "-q", str(tmp_path / "remote.git"), "clone")
    clone = tmp_path / "clone"
    git("config", "user.name", "t", cwd=clone)
    git("config", "user.email", "t@t.invalid", cwd=clone)
    git("config", "commit.gpgsign", "false", cwd=clone)
    git("commit", "-q", "--allow-empty", "-m", "start", cwd=clone)
    git("push", "-q", "origin", "HEAD", cwd=clone)
    src = tmp_path / "shard"
    src.mkdir()
    (src / "shard-1.jsonl").write_text("{}\n")
    argv = ["push", "--repo", str(clone), "--message", "staging: run 1 shard 1"]
    argv += ["--copy", str(src), "f1/staging/1/shard-1"]
    monkeypatch.delenv("BATTLE_VAULT_KEY", raising=False)
    with pytest.raises(SystemExit, match="BATTLE_VAULT_KEY missing"):
        vault.main(argv)
    monkeypatch.setenv("BATTLE_VAULT_KEY", "k")
    assert vault.main(argv) == 0
    log = git("log", "--name-only", "--format=%s", "HEAD", cwd=tmp_path / "remote.git")
    assert "staging: run 1 shard 1" in log
    assert "f1/staging/1/shard-1/shard-1.jsonl" in log
    assert (
        vault.main(
            ["push", "--repo", str(clone), "--message", "results", "--remove", "f1/staging/1"]
        )
        == 0
    )
    log = git("log", "-1", "--stat", "--format=%s", "HEAD", cwd=tmp_path / "remote.git")
    assert "results" in log


@pytest.mark.parametrize(
    ("reason", "kind"),
    [
        (None, None),
        ("run halted: time budget reached", None),
        ("run halted: 4 stores answered challenge pages within 120s", None),
        ("robots.txt unreachable: retries exhausted: network error: ConnectError", "unreachable"),
        ("blocked: cloudflare challenge", "blocked"),
        ("blocked: http 403 (robots.txt)", "blocked"),
        ("retries exhausted: http 429", "rate_limited"),
        ("retries exhausted: http 502", "unreachable"),
    ],
)
def test_a_candidate_s_own_stop_is_recorded_a_halt_is_not(
    reason: str | None, kind: str | None
) -> None:
    assert survey.stop_class(reason) == kind


def test_a_refusing_candidate_is_recorded_and_not_asked_again_for_90_days(tmp_path: Path) -> None:
    folder = _vault(tmp_path)
    rows: list[dict[str, Any]] = [
        {"host": "walled.example", "terms": None, "stopped_reason": "blocked: datadome captcha"},
        {
            "host": "late.example",
            "terms": None,
            "stopped_reason": "run halted: time budget reached",
        },
        {
            # Terms read no_ban, then the budget ended in its recon: no tier, still due.
            "host": "cut.example",
            "terms": {"result": "no_ban", "checked": "2026-12-12"},
            "features": {"products_json": False},
            "stopped_reason": "run halted: time budget reached",
        },
        {
            "host": "cutblock.example",
            "terms": {"result": "no_ban", "checked": "2026-12-12"},
            "features": {"products_json": False},
            "stopped_reason": "blocked: http 403",
        },
    ]
    counts = survey.merge(folder, rows, DAY, "survey-2026-12-12")
    assert counts["stopped_blocked"] == 1
    assert counts["unread"] == 1
    assert counts["features_cut"] == 2
    assert "not_shopify" not in counts
    cands = yaml.safe_load((folder / vault.CANDIDATES_FILE).read_text())["candidates"]
    due = {c["host"] for c in survey.due(cands, DAY)}
    assert "walled.example" not in due
    assert "cutblock.example" not in due
    assert {"late.example", "cut.example"} <= due
    later = date(2027, 3, 13)  # 91 days on, every one is due again
    assert {"walled.example", "cutblock.example"} <= {c["host"] for c in survey.due(cands, later)}


def test_what_other_battle_folders_recorded_keeps_a_site_out_of_the_survey(tmp_path: Path) -> None:
    other = tmp_path / "otherbattle"
    other.mkdir()
    (other / "sites.yaml").write_text(
        yaml.safe_dump(
            {
                "sites": [
                    {"host": "shield.example", "tier": "protected"},
                    {"host": "cdnwall.example", "tier": "platform", "edge": "cloudflare"},
                    {"host": "woo.example", "tier": "platform", "category": "woocommerce"},
                    {"host": "fine.example", "tier": "platform", "category": "shopify"},
                ],
                "skipped": [
                    {
                        "host": "www.no403.example",
                        "reason": "home http 403, store platform unknown",
                    },
                    {"host": "full.example", "reason": "not selected: the platform tier was full"},
                ],
            }
        )
    )
    skip = storelist.refusals([other])
    assert set(skip) == {"shield.example", "cdnwall.example", "woo.example", "no403.example"}
    cands = [{"host": h} for h in ("fine.example", "full.example", "www.shield.example")]
    assert [c["host"] for c in survey.due(cands, DAY, skip)] == ["fine.example", "full.example"]
    assert survey.other_folders(tmp_path / "f1") == [other]
