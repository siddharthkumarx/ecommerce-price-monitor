"""The store list as D-086 left it on 13 Dec 2026.

The daily run moves ``data/lineup.json`` on by itself (graduates join, stores are benched,
D-084), so a test that states what one owner decision did reads the list of that day, not
the living one. ``config/stores.yml`` changes only by hand and stays the real file.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
LINEUP = Path(__file__).parent / "fixtures" / "lineup" / "2026-12-13.json"


def lineup() -> dict[str, Any]:
    raw: dict[str, Any] = json.loads(LINEUP.read_text(encoding="utf-8"))
    return raw


def config(tmp_path: Path) -> Path:
    """``stores.yml`` of a copy of the repository's config with that day's lineup."""
    root = tmp_path / "list-2026-12-13"
    if not root.exists():
        shutil.copytree(ROOT / "config", root / "config")
        (root / "data").mkdir()
        shutil.copy(LINEUP, root / "data" / "lineup.json")
    return root / "config" / "stores.yml"
