"""D-076 (review S-4): a large addition enters in groups. A store whose start date in
config/store-start.yml is later than the day is not listed yet; a date left unset is
refused, so a merge cannot forget it."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from pricemon.stores import STORE_START_FILE, load_retired, load_stores
from tests import frozen_list

CONFIG = Path(__file__).resolve().parents[1] / "config" / "stores.yml"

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


def test_the_batch_enters_on_10_and_11_dec_at_154_stores(tmp_path: Path) -> None:
    """The committed config (owner, 9 Dec 2026, D-080: 150+ now, lifetime-working stores
    only): jones-natural-chews (D-079), takeya and darc-sport (chronic 429s) retired on
    9 Dec; 114 stores until 9 Dec, group 1 (19) from 10 Dec, group 2 (21) from 11 Dec:
    154 stores, the public list at 150 or more."""
    config = frozen_list.config(tmp_path)
    retired = {r.id: r.retired_on for r in load_retired(CONFIG)}
    for sid in ("jones-natural-chews", "takeya", "darc-sport"):
        assert retired[sid] == date(2026, 12, 9)

    def listed(on: date) -> int:
        return len(load_stores(config, on))

    # D-084 (12 Dec 2026): advanced-elements (group 2), assault-fitness and
    # richer-poorer (group 0, moved) retired: 112, 131 and 151 today.
    for sid in ("advanced-elements", "assault-fitness", "richer-poorer"):
        assert retired[sid] == date(2026, 12, 12)
    # D-086 (13 Dec 2026): four uncertain stores retired (albany-park, gir and onsen of
    # group 0, saint-frank-coffee of group 1) and eleven joined through data/lineup.json
    # after two clean battle reads, listed from their join day: 109, 127, 147, then 158.
    for sid in ("saint-frank-coffee", "albany-park", "gir", "onsen"):
        assert retired[sid] == date(2026, 12, 13)
    assert listed(date(2026, 12, 8)) == 109
    assert listed(date(2026, 12, 9)) == 109
    assert listed(date(2026, 12, 10)) == 127
    assert listed(date(2026, 12, 11)) == 147
    assert listed(date(2026, 12, 12)) == 147
    assert listed(date(2026, 12, 13)) == 158
    assert listed(date(2027, 1, 1)) == 158
    # broadsheet-coffee (Terms not found) waits for group 2.
    ids10 = {s.id for s in load_stores(config, date(2026, 12, 10))}
    assert "broadsheet-coffee" not in ids10
    assert "autodromo" in ids10


def test_no_public_text_claims_150_plus_before_the_claim_rule() -> None:
    """D-080: nothing says "150+" until 3 runs in a row read at least 95 % of the listed
    stores; counts come from the feed. The social preview rounds down to hundreds, so
    154 stores still show "100+"."""
    root = Path(__file__).resolve().parents[1]
    public = [
        root / "README.md",
        root / "data" / "README.md",
        root / "CITATION.cff",
        root / "scripts" / "render_media.cjs",
        *sorted((root / "templates").glob("*.j2")),
        *sorted((root / "dataset").glob("*.j2")),
        *sorted((root / "src" / "pricemon").glob("*.py")),
        *sorted((root / "assets").glob("*.svg")),
    ]
    for path in public:
        text = path.read_text(encoding="utf-8")
        assert "150+" not in text, path
        assert "150 +" not in text, path
    media = (root / "scripts" / "render_media.cjs").read_text(encoding="utf-8")
    assert "Math.floor(n / 100) * 100" in media
