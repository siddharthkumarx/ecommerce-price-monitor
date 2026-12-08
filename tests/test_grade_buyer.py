"""Grade review of 9 Dec 2026 (docs/reviews/2026-12-09-grade.md), buyer surface.

G-27, G-29: every published column and field is in the data dictionary, and the
dictionary is true of the committed data.
"""

from __future__ import annotations

import csv
import json
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from pricemon.dictionary import (
    CHANGE_FIELDS,
    DETAIL_FIELDS,
    RUN_FIELDS,
    SNAPSHOT_FIELDS,
    STATE_FILES,
    STATUS_FIELDS,
    WITNESS_FIELDS,
    names,
)
from pricemon.readme import context, render

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"


def _header(path: Path) -> list[str]:
    with path.open(encoding="utf-8", newline="") as fh:
        return next(csv.reader(fh))


def _runs() -> list[dict[str, Any]]:
    lines = (DATA / "runs.jsonl").read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


@pytest.fixture(scope="module")
def rendered() -> dict[str, str]:
    """The README and the dataset card rendered from the committed data, in memory (the
    files themselves are written by the daily run only)."""
    last = _runs()[-1]
    now = datetime.fromisoformat(last["finished_at"].replace("Z", "+00:00"))
    ctx = context(DATA, ROOT / "config" / "stores.yml", ROOT / "config" / "public.yml", now)
    return {
        "readme": render(ROOT / "templates" / "README.md.j2", ctx),
        "card": render(ROOT / "templates" / "DATASET_CARD.md.j2", ctx),
    }


def test_the_dictionary_names_every_snapshot_and_change_column() -> None:
    assert names(SNAPSHOT_FIELDS) == _header(DATA / "latest" / "snapshot.csv")
    for path in sorted((DATA / "changes").glob("*/*.csv")):
        assert names(CHANGE_FIELDS) == _header(path), path.name


def test_the_dictionary_names_every_run_log_and_status_field() -> None:
    documented = set(names(RUN_FIELDS))
    seen = {key for run in _runs() for key in run}
    assert sorted(seen - documented) == []
    status = json.loads((DATA / "status.json").read_text())
    paths = set()
    for key, value in status.items():
        if key in ("schedule", "last_run"):
            paths |= {f"{key}.{sub}" for sub in value}
        else:
            paths.add(key)
    assert sorted(paths - set(names(STATUS_FIELDS))) == []
    # And nothing is described that the file does not hold.
    assert sorted(set(names(STATUS_FIELDS)) - paths) == []


def test_the_dictionary_names_every_field_of_the_detail_files() -> None:
    top, store, witness = set(), set(), set()
    for path in sorted((DATA / "runs").glob("*/*.json")):
        detail = json.loads(path.read_text())
        top |= set(detail)
        for report in detail.get("stores") or []:
            store |= set(report)
            for w in report.get("witnesses") or []:
                witness |= set(w)
    assert sorted(top - set(names(RUN_FIELDS)) - {"request_detail_dropped"}) == []
    assert sorted(store - set(names(DETAIL_FIELDS))) == []
    assert sorted(witness - set(names(WITNESS_FIELDS))) == []


def test_the_state_files_are_described_with_their_fields() -> None:
    text = " ".join(meaning for _, _, meaning in STATE_FILES)
    for badge in sorted((DATA / "badges").glob("*.json")):
        assert f"`{badge.stem}`" in text, badge.name
        assert set(json.loads(badge.read_text())) == {"schemaVersion", "label", "message", "color"}
    for name in ("currency.json", "pace.json"):
        state = json.loads((DATA / name).read_text())
        keys = set(state)
        for value in state.values():
            if isinstance(value, dict):
                for entry in value.values():
                    keys |= set(entry)
        missing = sorted(k for k in keys if f"`{k}`" not in text and f"`{k}.<id>`" not in text)
        assert missing == [], name


def _feed_paths(node: Any, prefix: str = "") -> set[str]:
    """Key paths of the feed; a list of objects is ``key[]``. Maps keyed by data (a
    category id, a reason, a state) count as one field."""
    keyed_by_data = (
        "monitor.stores_by_category",
        "last_run.stale.by_reason",
        "last_run.stale.last_published",
        "last_run.health",
    )
    out: set[str] = set()
    for key, value in node.items():
        path = f"{prefix}{key}"
        if prefix or not isinstance(value, dict | list):
            out.add(path)  # the six top-level sections are headings, not fields
        if path in keyed_by_data:
            continue
        if isinstance(value, dict):
            out |= _feed_paths(value, f"{path}.")
        elif isinstance(value, list) and value and isinstance(value[0], dict):
            for entry in value:
                out |= _feed_paths(entry, f"{path}[].")
    return out


def test_the_card_names_every_field_of_the_feed(rendered: dict[str, str]) -> None:
    feed = json.loads((DATA / "public" / "feed.json").read_text())
    card = rendered["card"]
    missing = []
    for path in sorted(_feed_paths(feed)):
        leaf = path.rsplit(".", 1)[-1]
        if f"`{path}`" not in card and f"`{leaf}`" not in card:
            missing.append(path)
    assert missing == []
    assert "`schedule.held`" in card  # added by this review (G-31)


def test_the_rendered_pages_carry_the_whole_dictionary(rendered: dict[str, str]) -> None:
    readme, card = rendered["readme"], rendered["card"]
    for name in names(SNAPSHOT_FIELDS) + names(CHANGE_FIELDS):
        assert f"| `{name}` |" in readme, name
    for group in (RUN_FIELDS, STATUS_FIELDS, DETAIL_FIELDS, WITNESS_FIELDS, STATE_FILES):
        for name in names(group):
            assert f"| `{name}` |" in card, name
    for text in (readme, card):
        assert "{{" not in text
        assert "{%" not in text


def test_the_was_price_is_described_as_the_data_holds_it(rendered: dict[str, str]) -> None:
    """G-29: "when on sale, else empty" was wrong for a fifth of the rows."""
    with (DATA / "latest" / "snapshot.csv").open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    equal = sum(1 for r in rows if r["compare_at_cents"] == r["price_cents"])
    below = sum(
        1
        for r in rows
        if r["compare_at_cents"] and int(r["compare_at_cents"]) < int(r["price_cents"])
    )
    assert equal > 0  # the case the old sentence denied
    assert below == 0  # the case the new sentence rules out
    for text in rendered.values():
        assert "when on sale, else empty" not in text
    meaning = {n: m for n, _, m in SNAPSHOT_FIELDS}["compare_at_cents"]
    assert "on sale only when this is above `price_cents`" in meaning
    assert "equal to the price" in meaning


def test_the_pages_say_what_the_change_log_does_not_hold(rendered: dict[str, str]) -> None:
    """G-07: the change log was called the full history; it holds no event for a change
    of only the "was" price and no stock state for a new row."""
    for text in rendered.values():
        assert 'only the "was" price' in text
        assert "does not say whether" in text
    assert "newest 10" in rendered["card"]  # the capped slot lists (G-09)
    architecture = (ROOT / "docs" / "architecture.md").read_text()
    assert "every version starts with an event" not in architecture
