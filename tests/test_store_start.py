"""D-076 (review S-4): a large addition enters in groups. A store whose start date in
config/store-start.yml is later than the day is not listed yet; a date left unset is
refused, so a merge cannot forget it."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from pricemon.stores import STORE_START_FILE, load_stores

LIST = (
    "stores:\n"
    "  - {id: a, name: A, category: audio, host: a.example, terms: no_ban}\n"
    "  - {id: b, name: B, category: audio, host: b.example, terms: no_ban}\n"
    "  - {id: c, name: C, category: audio, host: c.example, terms: no_ban}\n"
)


def _ids(path: Path, on: date) -> list[str]:
    return [s.id for s in load_stores(path, on)]


def test_groups_enter_on_their_dates(tmp_path: Path) -> None:
    stores = tmp_path / "stores.yml"
    stores.write_text(LIST)
    assert _ids(stores, date(2026, 12, 6)) == ["a", "b", "c"]  # no file: every store
    (tmp_path / STORE_START_FILE).write_text("start_on:\n  2026-12-10: [b]\n  2026-12-17: [c]\n")
    assert _ids(stores, date(2026, 12, 9)) == ["a"]
    assert _ids(stores, date(2026, 12, 10)) == ["a", "b"]
    assert _ids(stores, date(2026, 12, 17)) == ["a", "b", "c"]


def test_an_unset_date_or_an_unknown_store_is_refused(tmp_path: Path) -> None:
    stores = tmp_path / "stores.yml"
    stores.write_text(LIST)
    start = tmp_path / STORE_START_FILE
    start.write_text("start_on:\n  group-1: [b]\n")
    with pytest.raises(ValueError, match="set the dates before merging"):
        load_stores(stores, date(2026, 12, 6))
    start.write_text("start_on:\n  2026-12-10: [zzz]\n")
    with pytest.raises(ValueError, match="zzz is not in the store list"):
        load_stores(stores, date(2026, 12, 6))
