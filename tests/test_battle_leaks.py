"""No public file or artifact holds a battle host (docs/battle.md, "Public and private")."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pytest
import yaml

from pricemon.battle import leaks

ROOT = Path(__file__).resolve().parents[1]
# Names that look like real store hosts are built at run time, so this file itself names
# none (it is a battle file: the leak check reads its strings).
SHOP, STORE = "quiet-maker" + ".shop", "kiln" + ".store"
BATTLE_YML = ROOT / ".github" / "workflows" / "battle.yml"


def test_the_battle_files_name_no_host() -> None:
    files = [
        f for f in leaks.public_files() if leaks.is_battle_file(f.relative_to(ROOT).as_posix())
    ]
    assert any(f.name == "battle.md" for f in files)
    assert any(f.parent.name == "proof" for f in files)
    assert leaks.findings(files, set()) == []


def test_with_the_vault_no_public_file_names_a_vault_host() -> None:
    """Runs where the vault is checked out (BATTLE_VAULT_DIR), as in the workflow."""
    folder = os.environ.get("BATTLE_VAULT_DIR")
    if not folder or not Path(folder).is_dir():
        pytest.skip("the private vault is not checked out here")
    private = leaks.vault_hosts(Path(folder)) - leaks.f1_public_hosts()
    assert private
    assert leaks.findings(leaks.public_files(), private) == []


def test_a_vault_host_in_a_public_file_is_found_by_file_and_line_only(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    vault = tmp_path / "f1"
    vault.mkdir()
    (vault / "stores.yml").write_text(
        yaml.safe_dump({"stores": [{"host": "www." + SHOP, "tier": "T1"}]})
    )
    (vault / "candidates.yml").write_text(yaml.safe_dump({"candidates": [{"host": STORE}]}))
    private = leaks.vault_hosts(vault)
    assert {SHOP, "www." + SHOP, STORE} <= private
    notes = tmp_path / "notes.md"
    notes.write_text(f"line one\nwe read https://{SHOP}/products.json\n{STORE} too\n")
    assert leaks.findings([notes], private, root=tmp_path) == [
        ("notes.md", 2, "vault host"),
        ("notes.md", 3, "vault host"),
    ]
    monkeypatch.setattr(leaks, "public_files", lambda: [notes])
    monkeypatch.setattr(leaks, "f1_public_hosts", lambda: set())
    monkeypatch.setattr(leaks, "ROOT", tmp_path)
    monkeypatch.setattr(leaks.storelist, "ROOT", tmp_path)  # type: ignore[attr-defined]
    assert leaks.main(["--vault", str(vault)]) == 1
    out = capsys.readouterr().out
    assert "quiet-maker" not in out
    assert "kiln" not in out


def test_a_host_in_a_battle_file_is_found_but_code_attributes_and_reserved_names_are_not(
    tmp_path: Path,
) -> None:
    (tmp_path / "proof").mkdir()
    md = tmp_path / "proof" / "README.md"
    md.write_text(f"fine: steadydata.co, github.com, plain-coffee.example\nleak: {STORE}\n")
    code = tmp_path / "proof" / "x.py"
    attribute = "row" + ".store"  # code reading an attribute: no host
    code.write_text(
        f'{attribute} = c.domain  # a comment naming {STORE}\nURL = "https://x.test/"\n'
    )
    assert leaks.findings([md, code], set(), root=tmp_path) == [
        ("proof/README.md", 2, "host in a battle file"),
        ("proof/x.py", 1, "host in a battle file"),
    ]
    assert leaks.names_in("see docs/battle.md and fetch.py; pricemon.battle.vault") == set()
    assert leaks.allowed("shop.example")
    assert leaks.allowed("www.steadydata.co")
    assert not leaks.allowed(STORE)


def _workflow() -> dict[str, Any]:
    data = yaml.safe_load(BATTLE_YML.read_text())
    assert isinstance(data, dict)
    return data


def test_no_battle_job_uploads_an_artifact() -> None:
    text = BATTLE_YML.read_text()
    assert "upload-artifact" not in text
    assert "download-artifact" not in text


def test_every_battle_job_stops_without_the_key_before_anything_else() -> None:
    for name, job in _workflow()["jobs"].items():
        first = job["steps"][0]
        assert first["name"] == "Vault key present", name
        assert "secrets.BATTLE_VAULT_KEY" in first["env"]["KEY"], name
        assert "BATTLE_VAULT_KEY missing" in first["run"], name
        assert "exit 1" in first["run"], name


def test_only_the_jobs_that_push_keep_credentials_and_only_publish_can_write() -> None:
    wf = _workflow()
    assert wf["permissions"] == {}
    jobs = wf["jobs"]
    assert jobs["plan"]["permissions"] == {"contents": "read"}
    assert jobs["read"]["permissions"] == {"contents": "read"}
    assert jobs["publish"]["permissions"] == {"contents": "write", "actions": "read"}
    for name in ("plan", "read"):
        checkouts = [s for s in jobs[name]["steps"] if "actions/checkout" in s.get("uses", "")]
        public = [s for s in checkouts if "repository" not in s.get("with", {})]
        assert all(s["with"]["persist-credentials"] is False for s in public), name
    plan_vault = next(s for s in jobs["plan"]["steps"] if "repository" in s.get("with", {}))
    assert plan_vault["with"]["persist-credentials"] is False


def test_the_vault_is_written_before_anything_public() -> None:
    names = [s.get("name") for s in _workflow()["jobs"]["publish"]["steps"]]
    assert names.index("Push the results to the vault") < names.index("Commit the aggregates")
    commit = next(
        s
        for s in _workflow()["jobs"]["publish"]["steps"]
        if s.get("name") == "Commit the aggregates"
    )
    assert "pricemon.battle.leaks" in commit["run"]
    assert commit["run"].index("pricemon.battle.leaks") < commit["run"].index("git commit")
    assert "git add proof" in commit["run"]


def test_the_schedule_is_weekly_and_a_branch_push_starts_it_only_off_main() -> None:
    wf = _workflow()
    on: dict[str, Any] = wf["on"] if "on" in wf else wf[True]  # type: ignore[index]
    assert on["schedule"] == [{"cron": "23 20 * * 6"}]  # Saturday only
    assert "workflow_dispatch" in on
    assert on["push"]["branches"] == ["f1-battle-*"]
    assert on["push"]["paths"] == ["checks/battle-request.yml"]
    read = wf["jobs"]["read"]
    assert read["timeout-minutes"] <= 30
    assert read["strategy"]["max-parallel"] <= 20


def test_the_private_checkout_and_working_files_are_ignored() -> None:
    ignored = (ROOT / ".gitignore").read_text().splitlines()
    for entry in ("/vault-repo/", "/vault/", "/work/", "/battle-actions.json", "/plan.txt"):
        assert entry in ignored
