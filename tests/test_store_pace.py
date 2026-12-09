"""D-071: a per-store minimum gap between requests (config/store-pace.yml). A store
that refuses its catalog paging at the normal pace is read slower, never faster; the
pace memory can only make it slower still."""

from __future__ import annotations

from pathlib import Path

import pytest

from pricemon.run import RunConfig, polite_for
from pricemon.stores import STORE_PACE_FILE, load_min_delays, load_stores

ROOT = Path(__file__).resolve().parents[1]


def _cfg(tmp_path: Path, **kw: object) -> RunConfig:
    return RunConfig(stores=tmp_path / "stores.yml", data=tmp_path / "data", **kw)  # type: ignore[arg-type]


def test_a_minimum_gap_slows_only_its_store(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path, min_delays={"slow": 75.0})
    base = polite_for(cfg, "other")
    slow = polite_for(cfg, "slow")
    assert base == cfg.polite
    assert slow.delay_s == 75.0
    # The retry backoff is stretched by the same factor.
    assert slow.backoff_base_s == pytest.approx(cfg.polite.backoff_base_s * 75.0 / 4.0)


def test_the_slower_of_the_gap_and_the_pace_memory_wins(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path, min_delays={"a": 10.0, "b": 75.0}, store_delays={"a": 32.0, "b": 32.0})
    assert polite_for(cfg, "a").delay_s == 32.0
    assert polite_for(cfg, "b").delay_s == 75.0


def test_a_gap_below_the_run_pace_never_makes_a_store_faster(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path, min_delays={"a": 1.0})
    assert polite_for(cfg, "a") == cfg.polite


def test_the_file_is_optional_and_checked(tmp_path: Path) -> None:
    path = tmp_path / STORE_PACE_FILE
    assert load_min_delays(path) == {}
    path.write_text("min_delay_s:\n  a: 75\n  b: 12.5\n")
    assert load_min_delays(path) == {"a": 75.0, "b": 12.5}
    for bad in ("0", "-5", "fast", "true"):
        path.write_text(f"min_delay_s:\n  a: {bad}\n")
        with pytest.raises(ValueError, match="positive number"):
            load_min_delays(path)


def test_the_committed_file_names_listed_stores_only() -> None:
    gaps = load_min_delays(ROOT / "config" / STORE_PACE_FILE)
    listed = {s.id for s in load_stores(ROOT / "config" / "stores.yml")}
    assert set(gaps) <= listed
    # darc-sport (75 s) was retired on 9 Dec 2026 for chronic 429s (D-080); the file
    # stays, empty, and is still read.
    assert (ROOT / "config" / STORE_PACE_FILE).exists()
    assert "darc-sport" not in gaps
