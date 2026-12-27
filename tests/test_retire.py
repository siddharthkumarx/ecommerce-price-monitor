from __future__ import annotations

import csv
import json
import re
import time
from pathlib import Path

from pricemon.outputs import read_runs
from pricemon.retire import _hide_run, hide_store, leftovers, main, name_words
from pricemon.run import RunConfig, process
from pricemon.stores import load_retired
from tests.test_outputs import DAY1, DAY2, catalog, fetched

STORES = (
    "stores:\n"
    '  - {id: alphacorp, name: "Alphacorp", category: outdoor, host: www.alphacorp.example, '
    "terms: no_ban}\n"
    "  - {id: beta, name: Beta, category: audio, host: beta.example, terms: no_ban}\n"
)


def _alpha(price: str) -> list[dict[str, object]]:
    items = catalog(4, price)
    for p in items:
        p["title"] = f"Alphacorp {p['title']}"
        p["handle"] = f"alpha-tent-{p['id']}"
    return items


def _published(tmp_path: Path) -> tuple[Path, Path]:
    stores = tmp_path / "stores.yml"
    stores.write_text(STORES)
    cfg = RunConfig(stores=stores, data=tmp_path / "data")
    process(
        cfg,
        [fetched("alphacorp", _alpha("50.00"), DAY1), fetched("beta", catalog(3), DAY1)],
        DAY1,
        time.monotonic(),
    )
    process(
        cfg,
        [fetched("alphacorp", _alpha("40.00"), DAY2), fetched("beta", catalog(3), DAY2)],
        DAY2,
        time.monotonic(),
    )
    return stores, cfg.data


def test_hide_store_keys_every_data_file_by_number_without_the_name(tmp_path: Path) -> None:
    _, data = _published(tmp_path)
    words = name_words("alphacorp", "Alphacorp", "www.alphacorp.example")
    assert leftovers(data, words)
    changed = hide_store(data, "alphacorp", "store-309", words)
    assert data / "runs.jsonl" in changed
    assert leftovers(data, words) == []
    with (data / "latest" / "snapshot.csv").open() as fh:
        rows = [r for r in csv.DictReader(fh) if r["store_id"] == "store-309"]
    assert len(rows) == 4
    assert {r["handle"] for r in rows} == {""}
    assert rows[0]["product_title"].startswith("Product ")
    # Idempotent: a second pass changes nothing.
    assert hide_store(data, "alphacorp", "store-309", words) == []


def test_retire_hide_name_adds_the_retired_entry_and_the_next_run_closes_its_rows(
    tmp_path: Path,
) -> None:
    stores, data = _published(tmp_path)
    retired = tmp_path / "retired.yml"
    retired.write_text("retired:\n")
    code = main(
        [
            "--id", "alphacorp", "--reason", "Terms of Service ban robots (terms-001)",
            "--hide-name", "--on", "2026-11-06", "--stores", str(stores),
            "--retired", str(retired), "--data", str(data),
        ]
    )  # fmt: skip
    assert code == 0
    (entry,) = load_retired(retired)
    assert (entry.id, entry.name, entry.reason) == (
        "store-309",
        "Store #309",
        "Terms of Service ban robots (terms-001)",
    )
    # The list without the store, the retired entry with it: the next run closes its rows.
    stores.write_text(
        "stores:\n  - {id: beta, name: Beta, category: audio, host: beta.example, "
        "terms: no_ban}\n" + retired.read_text()
    )
    day3 = DAY2.replace(day=6)
    cfg = RunConfig(stores=stores, data=data)
    code, rec = process(cfg, [fetched("beta", catalog(3), day3)], day3, time.monotonic())
    assert rec["retired_rows_closed"] == 4
    assert rec["events"]["removed"] == 0
    words = name_words("alphacorp", "Alphacorp", "www.alphacorp.example")
    assert leftovers(data, words) == []
    history = (data / "changes" / "2026" / "2026-11-05.csv").read_text()
    assert "store-309" in history  # the history stays, by number
    assert json.loads((data / "runs.jsonl").read_text().splitlines()[0])["stores_total"] == 2


def test_name_words_cover_a_bracketed_name_and_the_host() -> None:
    words = name_words("soundcore-us", "Soundcore (US)", "us.soundcore.com")
    assert {"Soundcore", "soundcore", "soundcore-us"} <= words
    assert "us" not in words
    words = name_words("bluelounge", "Bluelounge", "shopadvantus.com")
    assert "advantus" in words
    assert "Equator" in name_words("equator-coffees", "Equator Coffees", "equatorcoffees.com")


def test_withdraw_takes_a_store_out_and_leaves_the_run_totals(tmp_path: Path) -> None:
    from pricemon.retire import withdraw_store

    _, data = _published(tmp_path)
    before = json.loads((data / "runs.jsonl").read_text().splitlines()[0])
    changed = withdraw_store(data, "alphacorp")
    assert data / "runs.jsonl" in changed
    assert "alphacorp" not in (data / "latest" / "snapshot.csv").read_text()
    after = json.loads((data / "runs.jsonl").read_text().splitlines()[0])
    assert after["stores_total"] == before["stores_total"]  # totals as measured (D-049)
    assert after["withdrawn_stores"] == 1
    # The per-store reports are in the run's detail file (D-066): rewritten too.
    detail = read_runs(data, detail=True)[0]
    assert [s["store_id"] for s in detail["stores"]] == ["beta"]
    assert data / after["detail"] in changed
    assert withdraw_store(data, "alphacorp") == []


def test_restore_keys_the_data_by_the_store_id_again(tmp_path: Path) -> None:
    stores, data = _published(tmp_path)
    retired = tmp_path / "retired.yml"
    retired.write_text("retired:\n  - id: jlab\n    name: JLab\n    category: audio\n")
    hide = ["--id", "alphacorp", "--reason", "Terms ban", "--hide-name", "--on", "2026-11-06"]
    paths = ["--stores", str(stores), "--retired", str(retired), "--data", str(data)]
    assert main(hide + paths) == 0
    assert "store-309" in retired.read_text()
    assert main(["--id", "alphacorp", "--restore", "store-309", *paths]) == 0
    assert "store-309" not in retired.read_text()
    assert "jlab" in retired.read_text()  # other entries untouched
    for path in data.rglob("*"):
        if path.is_file():
            assert "store-309" not in path.read_text(), path
    assert "alphacorp," in (data / "latest" / "snapshot.csv").read_text()


def test_an_id_in_a_list_that_no_rule_names_is_replaced_too() -> None:
    record = {
        "health": {"entered_stale": ["alphacorp"], "stale": [{"store_id": "alphacorp"}]},
        "lineup": {"joined": [{"id": "alphacorp"}, {"id": "beta"}]},
        "group_first_day": {"stores": ["alphacorp", "beta"]},
        "by_store": {"alphacorp": 3},
    }
    _hide_run(record, "alphacorp", "store-309", re.compile("alphacorp"))
    assert "alphacorp" not in json.dumps(record)
    assert record["group_first_day"] == {"stores": ["store-309", "beta"]}
    assert record["by_store"] == {"store-309": 3}


def _joined(tmp_path: Path) -> tuple[Path, Path]:
    """The same data, but alphacorp joined through data/lineup.json (D-084)."""
    stores, data = _published(tmp_path)
    alpha, beta = STORES.splitlines(keepends=True)[1:3], STORES.splitlines(keepends=True)[3:]
    assert "alphacorp" in alpha[0]
    stores.write_text("stores:\n" + "".join(beta))
    entry = {
        "id": "alphacorp",
        "name": "Alphacorp",
        "category": "outdoor",
        "host": "www.alphacorp.example",
        "terms": "no_ban",
        "joined_on": "2026-11-20",
        "terms_checked": "2026-11-10",
    }
    line = {"action": "joined", "id": "alphacorp", "name": "Alphacorp", "category": "outdoor"}
    raw = {"version": 1, "joined": [entry], "journal": [line | {"on": "2026-11-20"}]}
    today = {"on": "2026-11-26", "listed": 2, "benched": [], "joined": []}
    (data / "lineup.json").write_text(json.dumps(raw | {"today": today}))
    (tmp_path / "retired.yml").write_text("retired:\n")
    return stores, data


def _retire(tmp_path: Path, stores: Path, data: Path, *more: str) -> int:
    where = ["--stores", str(stores), "--retired", str(tmp_path / "retired.yml")]
    when = ["--data", str(data), "--on", "2026-11-26"]
    return main(["--id", "alphacorp", "--reason", "Terms changed", *where, *when, *more])


def test_a_store_that_joined_later_leaves_without_its_name(tmp_path: Path) -> None:
    stores, data = _joined(tmp_path)
    assert _retire(tmp_path, stores, data, "--hide-name") == 0
    assert leftovers(data, name_words("alphacorp", "Alphacorp", "www.alphacorp.example")) == []
    lineup = json.loads((data / "lineup.json").read_text())
    assert lineup["joined"] == []
    assert lineup["today"]["listed"] == 1
    assert [(x["action"], x["id"], x["name"]) for x in lineup["journal"]] == [
        ("joined", "store-309", "Store #309"),
        ("retired", "store-309", "Store #309"),
    ]
    assert load_retired(tmp_path / "retired.yml")[0].id == "store-309"


def test_a_store_that_joined_later_can_keep_its_name(tmp_path: Path) -> None:
    stores, data = _joined(tmp_path)
    assert _retire(tmp_path, stores, data) == 0
    lineup = json.loads((data / "lineup.json").read_text())
    assert lineup["joined"] == []
    assert lineup["journal"][-1] == {
        "action": "retired",
        "category": "outdoor",
        "id": "alphacorp",
        "name": "Alphacorp",
        "on": "2026-11-26",
    }
