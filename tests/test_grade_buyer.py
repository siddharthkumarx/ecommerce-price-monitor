"""Grade review of 9 Dec 2026 (docs/reviews/2026-12-09-grade.md), buyer surface.

G-27, G-29: every published column and field is in the data dictionary, and the
dictionary is true of the committed data.
G-26, G-33, G-34, G-35: the dashboard's structured data, landmarks, chart marks and
licence line.
"""

from __future__ import annotations

import csv
import html as html_lib
import json
import re
import tomllib
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
import yaml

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
from pricemon.outputs import parse_iso
from pricemon.owner import screenshot_day, weekly_text
from pricemon.readme import context, render, screenshot_date
from pricemon.site import IN_PART_NOTE, build, chart, in_part, ld_json
from pricemon.stores import load_stores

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


D087_STATUS = {"last_run.held_label", "last_run.next_run_at"}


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
    # And nothing is described that the file does not hold; a status.json written before
    # D-087 (the next run writes it) lacks the two fields D-087 added.
    later = set() if "last_run.next_run_at" in paths else D087_STATUS
    assert sorted(set(names(STATUS_FIELDS)) - paths - later) == []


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


# --- the dashboard (G-26, G-33, G-34, G-35) ------------------------------------------


@pytest.fixture(scope="module")
def page(tmp_path_factory: pytest.TempPathFactory) -> str:
    """The dashboard built from the committed data, at the end of its latest run."""
    last = _runs()[-1]
    now = datetime.fromisoformat(last["finished_at"].replace("Z", "+00:00"))
    out = tmp_path_factory.mktemp("site")
    return build(DATA, ROOT / "config" / "stores.yml", out, now=now).read_text()


def _ld(page: str) -> dict[str, dict[str, Any]]:
    blocks = re.findall(r'<script type="application/ld\+json">(.*?)</script>', page, re.S)
    assert len(blocks) == 1
    graph = json.loads(blocks[0])["@graph"]
    return {node["@type"]: node for node in graph}


def test_the_dashboard_describes_the_dataset_and_the_code_to_machines(page: str) -> None:
    """G-26: schema.org Dataset and SoftwareSourceCode, every value from the data."""
    nodes = _ld(page)
    runs = _runs()
    good = [r for r in runs if r["status"] in ("ok", "partial")]
    # The page names the stores listed on the day it is built (load_stores, today), less a
    # store that moved to another address and is not read until its new one is set (D-082).
    stores = load_stores(ROOT / "config" / "stores.yml", skip_moved=True)
    dataset = nodes["Dataset"]
    assert f"{len(stores)} US" in dataset["description"]
    first, last = good[0]["started_at"][:10], good[-1]["started_at"][:10]
    assert dataset["temporalCoverage"] == f"{first}/{last}"
    assert dataset["dateModified"] == good[-1]["finished_at"]
    assert dataset["license"] == "https://creativecommons.org/licenses/by-nc/4.0/"
    assert dataset["isAccessibleForFree"] is True
    # The home of decision 9 (D-079); the page itself is one of its sameAs.
    assert dataset["url"] == "https://steadydata.co/live-data/"
    assert "https://monitor.steadydata.co/" in dataset["sameAs"]
    for key in ("name", "creator", "publisher", "keywords", "variableMeasured", "sameAs"):
        assert dataset[key], key
    measured = {v["name"] for v in dataset["variableMeasured"]}
    assert {"price_cents", "compare_at_cents", "available"} <= measured
    # Every download named is one file that exists in the repository, in the format it
    # says; the folders of files are parts of the dataset, not downloads (review L7).
    raw = "https://raw.githubusercontent.com/siddharthkumarx/ecommerce-price-monitor/main/"
    assert {d["encodingFormat"] for d in dataset["distribution"]} == {
        "text/csv",
        "application/json",
    }
    for download in dataset["distribution"]:
        assert download["contentUrl"].startswith(raw)
        assert (ROOT / download["contentUrl"].removeprefix(raw)).is_file()
    parts = {p["encodingFormat"]: p["url"] for p in dataset["hasPart"]}
    assert parts["application/vnd.apache.parquet"].endswith("/releases")
    assert parts["text/csv"].endswith("/tree/main/data/changes")
    # The second-source sentence is true on a day a store was not checked (review M5).
    assert (
        "published only after one of its products matched a second source"
        in (dataset["description"])
    )
    assert "every day" not in dataset["description"]
    # The match can be up to 7 days old (D-070), and the description says so.
    assert "that day or in the 7 days before" in dataset["description"]
    # Google asks for a description of 50 characters or more (second review L7).
    assert all(len(p["description"]) >= 50 for p in dataset["hasPart"])
    assert len(dataset["description"]) >= 50
    code = nodes["SoftwareSourceCode"]
    assert code["codeRepository"] == "https://github.com/siddharthkumarx/ecommerce-price-monitor"
    assert code["programmingLanguage"] == "Python"
    assert code["license"] == "https://polyformproject.org/licenses/noncommercial/1.0.0/"
    assert nodes["Organization"]["name"] == "SteadyData"
    # A data block, not a script that runs: the page still has no JavaScript.
    assert re.findall(r"<script(?![^>]*application/ld\+json)", page) == []


def test_store_text_cannot_leave_the_structured_data_block() -> None:
    assert ld_json({"name": "</script><script>alert(1)</script>"}).count("</script>") == 0


def test_the_whole_page_is_inside_landmarks(page: str) -> None:
    """G-33: main held only the six key figures, and the top bar was in no landmark."""
    body = page[page.index("<body>") :]
    assert body.count("<main") == 1
    main = body[body.index("<main") : body.index("</main>")]
    for anchor in ('id="trend-h"', 'id="stores-h"', 'id="recent-h"', 'id="runs-h"', 'id="cta-h"'):
        assert anchor in main, anchor
    header = body[body.index("<header") : body.index("</header>")]
    assert 'class="topbar"' in header
    assert "<h1>" in header
    # Nothing but the skip link sits outside header, main and footer.
    outside = re.sub(r"<(header|main|footer)\b.*?</\1>", "", body, flags=re.S)
    assert re.sub(r"<[^>]+>|\s", "", outside) == "Skiptothefigures"
    assert '<a class="skip" href="#main">' in body


def test_the_tinted_band_has_room_above_and_below() -> None:
    """G-33: ``.wrap{padding:0 16px}`` took the vertical padding from the one tinted
    section; the charts sat 1 px from its edges."""
    css = (ROOT / "src" / "pricemon" / "site_assets" / "style.css").read_text()
    assert re.search(r"\.band\s*>\s*\.wrap\{[^}]*padding-block:32px", css)


def _day(date: str, published: int, total: int) -> dict[str, Any]:
    counts = dict.fromkeys(
        (
            "price_up",
            "price_down",
            "discount_start",
            "discount_end",
            "out_of_stock",
            "back_in_stock",
        ),
        5,
    )
    return {"date": date, **counts, "stores_published": published, "stores_total": total}


def test_only_a_day_delivered_in_part_is_marked_and_the_chart_says_so() -> None:
    """G-34: every day with one resting store was drawn at half strength, with the
    reason only in a tooltip. Made-up days: the committed ones leave the 60-day window."""
    css = (ROOT / "src" / "pricemon" / "site_assets" / "style.css").read_text()
    assert ".bar.part{opacity" not in css
    rows = [
        _day("2026-12-03", 59, 117),  # half the stores: delivered in part
        _day("2026-12-04", 116, 117),  # one store resting: a complete day
        _day("2026-12-05", 105, 117),  # 89.7 %: in part
        _day("2026-12-06", 106, 117),  # 90.6 %: complete
        _day("2026-12-07", 117, 117),
    ]
    assert [in_part(r) for r in rows] == [True, False, True, False, False]
    up, down = ("price_up", "Price rises", "look"), ("price_down", "Price drops", "good")
    html = chart("c", "Price drops and rises per day", rows, up, down)
    cols = re.findall(r'<span class="col"[^>]*title="([^"]*)"[^>]*><span class="([^"]*)"', html)
    assert len(cols) == 10  # five days, two halves
    for title, cls in cols:
        marked = "part" in cls.split()
        assert marked == title.startswith(("3 Dec", "5 Dec")), title
        assert marked == title.endswith("delivered in part"), title
    assert any("116 of 117 stores updated" in title for title, _ in cols)
    assert not any("stores updated" in title for title, _ in cols if title.startswith("7 Dec"))
    assert IN_PART_NOTE in html
    assert (
        IN_PART_NOTE == "Striped bars: days delivered in part (under 90 % of the stores updated)."
    )
    # No day in part, no note.
    assert "Striped" not in chart("c", "Price drops and rises per day", rows[3:], up, down)


def test_the_key_figure_accounts_for_every_slot(page: str) -> None:
    """G-34: "32 of 41 · 8 more in part" left one slot unexplained (held on 1 Dec)."""
    status = json.loads((DATA / "status.json").read_text())["schedule"]
    text = " ".join(html_lib.unescape(re.sub(r"<[^>]+>", " ", page)).split())
    assert f"{status['delivered_complete']} of {status['slots']}" in text
    assert f"{status['partial']} more in part · {status['held']} held" in text
    total = status["delivered_complete"] + status["partial"] + status["held"] + status["missed"]
    assert total == status["slots"]


def test_the_dashboard_names_the_licences_of_what_it_links(page: str) -> None:
    """G-35: the footer linked every data file and named no licence."""
    footer = page[page.index("<footer") :]
    assert "CC BY-NC 4.0" in footer
    assert "PolyForm Noncommercial 1.0.0" in footer
    assert "/blob/main/data/LICENSE" in footer


def test_no_file_calls_the_generated_pictures_mit() -> None:
    """G-35: assets/LICENSES.md said "MIT, like the code" eleven days after the code
    moved to PolyForm Noncommercial (D-032)."""
    text = (ROOT / "assets" / "LICENSES.md").read_text()
    assert "MIT, like the code" not in text
    assert "PolyForm Noncommercial" in text


def test_the_citation_gives_each_thing_its_own_licence() -> None:
    """G-28, G-35: CITATION.cff listed two licences for the software (in CFF a list
    means either one) and named no dataset."""
    cff = yaml.safe_load((ROOT / "CITATION.cff").read_text())
    assert cff["license"] == "PolyForm-Noncommercial-1.0.0"
    (data,) = [r for r in cff["references"] if r["type"] == "data"]
    assert data["license"] == "CC-BY-NC-4.0"
    assert data["url"].endswith("/tree/main/data")
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    assert project["license"] == cff["license"]
    assert project["version"] == cff["version"]


def test_the_readme_dates_its_dashboard_screenshot(rendered: dict[str, str]) -> None:
    """G-30: the README showed a screenshot of 27 Nov (71 stores, 38,317 prices) as
    "the live dashboard" beside text of 8 Dec. The picture is labelled with its run."""
    note = json.loads((ROOT / "assets" / "dashboard.json").read_text())
    day = parse_iso(note["started_at"]).strftime("%-d %B %Y")
    assert screenshot_date(ROOT / "assets") == day
    readme = rendered["readme"]
    assert f"The picture is a screenshot from the run of {day}" in readme
    assert 'alt="The live dashboard' not in readme
    # The run it shows is in the run log.
    assert note["run_id"] in {r["run_id"] for r in _runs()}
    assert screenshot_date(ROOT / "no-such-folder") == ""
    # The weekly owner check says how old the picture is.
    shot = screenshot_day(ROOT / "assets")
    assert shot == parse_iso(note["started_at"]).date()
    text = weekly_text(_runs(), shot + timedelta(days=9), {}, None, None, screenshot=shot)
    assert f"README screenshot: from the run of {shot:%-d %b %Y}, 9 days old" in text


def test_the_social_preview_names_no_count_that_goes_stale() -> None:
    script = (ROOT / "scripts" / "render_media.cjs").read_text()
    assert "${stores} US online stores" not in script
    assert "Math.floor(n / 100) * 100" in script
    # Nor a check the run log does not show for every store every day (review M5).
    assert "of every store each day" not in script
    assert "A store is published only after a second-source check" in script
    # A held day has no bar: the caption counts days with a published run.
    assert "days with a published run" in script


def test_a_store_listed_again_is_not_called_read_for_the_first_time() -> None:
    """Second review M4: ``stores_added`` also names a store listed again after it was
    retired, so no page says "for the first time", and the card gives one meaning."""
    readme = (ROOT / "templates" / "README.md.j2").read_text()
    card = (ROOT / "templates" / "DATASET_CARD.md.j2").read_text()
    today = readme.split("### What changed today")[1].split("\n## ")[0]
    assert "for the first time" not in today
    assert "joined the data in this run" in today
    assert "published for the first time" not in card
    meaning = "no run had published since they were listed"
    assert meaning in card
    assert meaning in {name: text for name, _, text in RUN_FIELDS}["stores_added"]
