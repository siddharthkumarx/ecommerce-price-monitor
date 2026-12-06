"""The owner's answers of 6 Dec 2026 that change configuration, not code: darc-sport
retired (D-076), the 90 % floor kept until the 157 stores are stable (D-075), the
commit-message exempt list with e12d6ea as its only entry (D-074)."""

from __future__ import annotations

from pathlib import Path

from pricemon.outputs import STORES_OK_SHARE
from pricemon.schedule import COMPLETE_SHARE, shard_plan
from pricemon.stores import load_retired, load_stores

ROOT = Path(__file__).resolve().parents[1]


def test_darc_sport_is_retired_with_its_reason_and_history_kept() -> None:
    listed = {s.id for s in load_stores(ROOT / "config" / "stores.yml")}
    assert "darc-sport" not in listed
    retired = {r.id: r for r in load_retired(ROOT / "config" / "retired.yml")}
    darc = retired["darc-sport"]
    assert darc.name == "Darc Sport"  # retired by name: its history stays in data/
    assert darc.label == "retired on 6 Dec 2026"
    assert "the fifth page answered 429" in darc.reason
    assert "D-076" in darc.reason
    # The generated list carries the same retired entry.
    copied = {r.id for r in load_retired(ROOT / "config" / "stores.yml")}
    assert "darc-sport" in copied
    # 116 stores: still two shards of at most 60 (D-033).
    assert len(listed) == 116
    assert shard_plan(len(listed)) == [1, 2]


def test_the_floor_stays_at_90_percent() -> None:
    # 95 % only after the 157 stores are stable, by a later decision (D-075).
    assert COMPLETE_SHARE == 0.90
    assert STORES_OK_SHARE == COMPLETE_SHARE


def test_the_exempt_list_holds_e12d6ea_only() -> None:
    lines = (ROOT / ".githooks" / "exempt-commits").read_text().splitlines()
    ids = [x.strip() for x in lines if x.strip() and not x.lstrip().startswith("#")]
    assert ids == ["e12d6ea6e95d8a975a9faae0bb8b39f0a04884a7"]
