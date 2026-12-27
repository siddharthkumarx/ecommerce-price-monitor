"""The store list as D-086 left it on 13 Dec 2026.

The daily run moves ``data/lineup.json`` on by itself (graduates join, stores are benched,
D-084), so a test that states what one owner decision did reads the list of that day, not
the living one. ``config/stores.yml`` changes only by hand and stays the real file, plus
the stores that left it since (``fixtures/lineup/left-since.yml``, D-097).
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
LINEUP = Path(__file__).parent / "fixtures" / "lineup" / "2026-12-13.json"
LEFT = LINEUP.parent / "left-since.yml"


def _left() -> dict[str, Any]:
    raw: dict[str, Any] = yaml.safe_load(LEFT.read_text(encoding="utf-8"))
    return raw


def stores() -> dict[str, Any]:
    """``config/stores.yml`` with the stores that left it since."""
    raw: dict[str, Any] = yaml.safe_load(
        (ROOT / "config" / "stores.yml").read_text(encoding="utf-8")
    )
    return raw | {"stores": [*raw["stores"], *_left()["stores"]]}


def _start_dates() -> dict[Any, Any]:
    raw = yaml.safe_load((ROOT / "config" / "store-start.yml").read_text(encoding="utf-8"))
    for day, ids in _left()["start_on"].items():
        key = next(k for k in raw["start_on"] if str(k) == day)
        raw["start_on"][key] = [*raw["start_on"][key], *ids]
    return dict(raw)


def lineup() -> dict[str, Any]:
    raw: dict[str, Any] = json.loads(LINEUP.read_text(encoding="utf-8"))
    return raw


def config(tmp_path: Path) -> Path:
    """``stores.yml`` of a copy of the repository's config with that day's lineup."""
    root = tmp_path / "list-2026-12-13"
    if not root.exists():
        shutil.copytree(ROOT / "config", root / "config")
        for name, raw in (("stores.yml", stores()), ("store-start.yml", _start_dates())):
            (root / "config" / name).write_text(yaml.safe_dump(raw, sort_keys=False))
        (root / "data").mkdir()
        shutil.copy(LINEUP, root / "data" / "lineup.json")
    return root / "config" / "stores.yml"
