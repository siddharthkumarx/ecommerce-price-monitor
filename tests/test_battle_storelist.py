"""The battle store list: tiers from recorded features, no_ban only, public counts only
(docs/battle.md, "The store list"), and the vault failing closed."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any

import pytest

from pricemon.battle import storelist, vault
from pricemon.battle.storelist import TIERS, assign_tier

ROOT = Path(__file__).resolve().parents[1]
HOSTLIKE = re.compile(r"[a-z0-9-]+\.(?:com|co|net|org|io|shop|store|us|ca|uk|de|au|tech)\b")


@pytest.mark.parametrize(
    ("features", "tier"),
    [
        ({"products": 40, "variants": 40}, "T1"),
        ({"products": 2147, "variants": 2300}, "T2"),
        ({"products": 50, "variants": 600}, "T3"),
        ({"products": 900, "variants": 3001, "variants_capped": True}, "T3"),
        ({"products": 40, "variants": 40, "sale_share": 0.6}, "T3"),
        ({"products": 40, "meta_country": "CA", "meta_currency": "CAD"}, "T4"),
        ({"products": 40, "meta_country": "NL", "meta_currency": "EUR"}, "T4"),
        ({"products": 40, "page_currency": ["GBP"]}, "T4"),
        ({"products": 40, "rate_limited": True, "meta_currency": "CAD"}, "T5"),
        ({"closed": True}, "T5"),
        ({"products_json": False}, "T5"),
    ],
)
def test_tiers_follow_the_recorded_features_first_match_wins(
    features: dict[str, Any], tier: str
) -> None:
    assert assign_tier(features)[0] == tier


def test_a_store_id_is_stable_and_names_no_store() -> None:
    a = storelist.store_id("www.shop.example")
    assert a == storelist.store_id("SHOP.example.")
    assert re.fullmatch(r"b-[0-9a-f]{10}", a)
    assert "shop" not in a


def test_the_list_from_f1_evidence_is_no_ban_only_each_with_its_date() -> None:
    ev = storelist.load_evidence(ROOT)
    stores = storelist.from_evidence(ev)
    assert len(stores) >= 150
    assert {s.terms.result for s in stores} == {"no_ban"}
    assert all(re.fullmatch(r"\d{4}-\d{2}-\d{2}", s.terms.checked) for s in stores)
    assert all(s.terms.run.startswith(("recon-", "terms-")) for s in stores)
    assert all(s.tier in TIERS for s in stores)
    assert len({s.id for s in stores}) == len(stores)
    # A store the daily runs saw answer 429 to its own catalog is a hard store.
    hard = [s for s in stores if any(e.startswith("daily runs: 429") for e in s.evidence)]
    assert hard
    assert all(s.tier == "T5" for s in hard)
    # Every store whose latest F1 reading is ban or none_found stays out.
    readings = {h: r for h, r in ev.readings.items() if r.get("terms") in ("ban", "none_found")}
    listed = {storelist.bare(s.host) for s in stores}
    assert not listed & set(readings)


def test_the_public_counts_name_no_store() -> None:
    stores = storelist.from_evidence(storelist.load_evidence(ROOT))
    data = storelist.counts(stores, "2026-12-09")
    text = json.dumps(data)
    assert not HOSTLIKE.search(text)
    assert sum(data["tiers"].values()) == data["stores"] == len(stores)
    assert sum(data["categories"].values()) == data["stores"]
    for t in TIERS:
        assert sum(data["by_tier_category"][t].values()) == data["tiers"][t]


def test_the_committed_store_counts_are_consistent_and_name_no_store() -> None:
    data = json.loads((ROOT / "proof" / "stores.json").read_text("utf-8"))
    assert not HOSTLIKE.search(json.dumps(data))
    assert sum(data["tiers"].values()) == data["stores"]
    assert sum(data["categories"].values()) == data["stores"]
    assert data["min_per_tier"] == 150
    assert data["target_stores"] == 1000
    assert set(data["tiers"]) == set(TIERS)


def test_the_candidate_pool_joins_sources_without_duplicates(tmp_path: Path) -> None:
    other = tmp_path / "otherbattle"
    other.mkdir()
    (other / "candidates.yaml").write_text(
        "candidates:\n"
        "  - {host: www.newshop.example, kind: coffee}\n"
        "  - {host: newshop.example, kind: store}\n"
        "  - {host: practice.example, kind: practice, tier: practice}\n"
    )
    ev = storelist.load_evidence(ROOT)
    pool = storelist.candidate_pool(ROOT, ev, [other])
    hosts = [c["host"] for c in pool]
    assert len(hosts) == len(set(hosts))
    entry = next(c for c in pool if c["host"] == "newshop.example")
    assert entry["category"] == "coffee_tea"
    assert entry["sources"] == ["otherbattle"]
    assert "practice.example" not in hosts
    read = [c for c in pool if "f1_terms" in c]
    assert read
    assert all(c["f1_terms"]["result"] in ("ban", "no_ban", "none_found") for c in read)


def test_save_and_load_keep_every_field(tmp_path: Path) -> None:
    stores = storelist.from_evidence(storelist.load_evidence(ROOT))[:5]
    from datetime import date

    storelist.save(tmp_path, stores, date(2026, 12, 9), ["test"])
    again = storelist.load(tmp_path)
    assert [s.to_dict() for s in again] == [
        s.to_dict() for s in sorted(stores, key=lambda s: (s.tier, s.id))
    ]


def test_the_storelist_command_prints_counts_only(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "counts.json"
    assert storelist.main(["build", "--vault", str(tmp_path / "f1"), "--counts", str(out)]) == 0
    printed = capsys.readouterr().out
    assert not HOSTLIKE.search(printed)
    assert (tmp_path / "f1" / "stores.yml").is_file()
    assert (tmp_path / "f1" / "candidates.yml").is_file()
    assert storelist.main(["counts", "--vault", str(tmp_path / "f1"), "--out", str(out)]) == 0
    assert json.loads(out.read_text())["stores"] >= 150


# -- the vault fails closed ------------------------------------------------------------


def test_no_key_no_vault(tmp_path: Path) -> None:
    (tmp_path / "stores.yml").write_text("stores: []\n")
    with pytest.raises(vault.VaultMissing, match="BATTLE_VAULT_KEY missing"):
        vault.require({"BATTLE_VAULT_DIR": str(tmp_path)})
    with pytest.raises(vault.VaultMissing, match="BATTLE_VAULT_KEY missing"):
        vault.require({"BATTLE_VAULT_KEY": "  ", "BATTLE_VAULT_DIR": str(tmp_path)})


def test_a_key_without_the_vault_or_its_list_stops_too(tmp_path: Path) -> None:
    with pytest.raises(vault.VaultMissing, match="vault folder not found"):
        vault.require({"BATTLE_VAULT_KEY": "k"})
    with pytest.raises(vault.VaultMissing, match="vault folder not found"):
        vault.require({"BATTLE_VAULT_KEY": "k", "BATTLE_VAULT_DIR": str(tmp_path / "nope")})
    with pytest.raises(vault.VaultMissing, match="no store list"):
        vault.require({"BATTLE_VAULT_KEY": "k", "BATTLE_VAULT_DIR": str(tmp_path)})
    (tmp_path / "stores.yml").write_text("stores: []\n")
    env = {"BATTLE_VAULT_KEY": "k", "BATTLE_VAULT_DIR": str(tmp_path)}
    assert vault.require(env) == tmp_path


def _git_runner(push_ok: list[bool], staged: bool = True) -> tuple[Any, list[list[str]]]:
    calls: list[list[str]] = []

    def run(cmd: list[str], **_: Any) -> subprocess.CompletedProcess[str]:
        calls.append(cmd[1:])
        code = 0
        if cmd[1] == "diff":
            code = 1 if staged else 0
        if cmd[1] == "push":
            code = 0 if push_ok.pop(0) else 1
        return subprocess.CompletedProcess(cmd, code, "", "")

    return run, calls


def test_the_vault_push_rebases_and_retries_then_succeeds(tmp_path: Path) -> None:
    run, calls = _git_runner([False, True])
    vault.push(tmp_path, "staging: shard 1", sleep=lambda s: None, run=run)
    verbs = [c[0] for c in calls]
    assert verbs == ["add", "diff", "commit", "push", "pull", "push"]


def test_a_vault_push_that_keeps_failing_publishes_nothing(tmp_path: Path) -> None:
    run, calls = _git_runner([False] * 12)
    with pytest.raises(SystemExit, match="nothing is published"):
        vault.push(tmp_path, "results", sleep=lambda s: None, run=run)
    # 12 tries, spread: 20 shards push at about the same time (survey-2026-12-10).
    assert sum(1 for c in calls if c[0] == "push") == 12


def test_nothing_to_commit_pushes_nothing(tmp_path: Path) -> None:
    run, calls = _git_runner([], staged=False)
    vault.push(tmp_path, "results", sleep=lambda s: None, run=run)
    assert [c[0] for c in calls] == ["add", "diff"]


def test_jsonl_round_trip(tmp_path: Path) -> None:
    rows: list[dict[str, Any]] = [{"a": 1}, {"b": [1, 2]}]
    vault.write_jsonl(tmp_path / "x" / "r.jsonl", rows)
    assert vault.read_jsonl(tmp_path / "x" / "r.jsonl") == rows
    vault.write_json(tmp_path / "y.json", {"k": 1})
    assert json.loads((tmp_path / "y.json").read_text()) == {"k": 1}
