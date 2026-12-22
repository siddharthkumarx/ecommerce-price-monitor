"""The owner's answers of 9 Dec 2026 to the grade review's decisions (D-079)."""

from __future__ import annotations

import json
import re
import struct
import time
from datetime import date, datetime
from pathlib import Path

import yaml

from pricemon import HOME, NAME
from pricemon.feed import build_feed
from pricemon.outputs import build_status, read_runs
from pricemon.readme import ROOT, context, render
from pricemon.report import collect, placeholder_move
from pricemon.run import RunConfig, process
from pricemon.site import build
from pricemon.stores import load_retired, load_stores
from tests.test_outputs import DAY1, DAY2, catalog, fetched, product

README = ROOT / "templates" / "README.md.j2"
PUBLIC = ROOT / "config" / "public.yml"


def _stores(path: Path) -> Path:
    path.write_text(
        "stores:\n"
        "  - {id: a, name: Alpha, category: outdoor, host: alpha.example, terms: no_ban}\n"
        "  - {id: b, name: Beta, category: audio, host: beta.example, terms: no_ban}\n"
    )
    return path


def test_a_placeholder_move_is_over_5_times_or_under_a_fifth() -> None:
    assert placeholder_move("5000", "9999900")  # $50.00 -> $99,999.00
    assert placeholder_move("5000", "999")  # under a fifth
    assert not placeholder_move("5000", "25000")  # exactly 5 times: a real move
    assert not placeholder_move("5000", "1000")  # exactly a fifth
    assert not placeholder_move("5000", "4000")
    assert not placeholder_move("", "4000")  # a new row has no price before
    assert not placeholder_move("0", "4000")


def test_placeholder_moves_stay_out_of_the_biggest_moves(tmp_path: Path) -> None:
    """Decision 8: a move of more than 5 times or under a fifth is left out of the
    README's "biggest moves" table and said in one sentence; the change log keeps it."""
    stores = _stores(tmp_path / "stores.yml")
    cfg = RunConfig(stores=stores, data=tmp_path / "data")
    process(cfg, [fetched("a", catalog(30), DAY1), fetched("b", catalog(4), DAY1)], DAY1, 0.0)
    day2 = catalog(30, "40.00")
    day2[0] = product(1, [(10, "99999.00", None, True)])  # a placeholder price
    process(
        cfg,
        [fetched("a", day2, DAY2), fetched("b", catalog(4), DAY2)],
        DAY2,
        time.monotonic(),
    )
    facts = collect(cfg.data, stores)
    assert facts.changes_left_out == 1
    assert all("$99,999.00" not in c.new_price for c in facts.changes)
    assert len(facts.changes) == 29
    changes_csv = next((cfg.data / "changes").glob("*/2026-11-05.csv")).read_text()
    assert "9999900" in changes_csv  # the data keeps it
    text = render(README, context(cfg.data, stores, PUBLIC))
    moves = text[text.index("The biggest moves:") : text.index("Every change is in the")]
    assert "$99,999.00" not in moves  # the live sample may still show the row as it is
    # One row per store category; the store and its product page are never named.
    assert "Alpha" not in moves
    assert "](" not in moves
    assert "| Price down (-20.0%) |" in moves
    assert "-20.0%" in moves
    assert (
        "1 price move of more than 5 times or under a fifth is left out of the biggest "
        "moves: most likely not a real selling price; the change log keeps it."
    ) in text


def test_jones_natural_chews_is_retired_with_its_reason() -> None:
    """Decision 1: retired by the retire tool, "no priced products" (every variant $0)."""
    stores_yml = ROOT / "config" / "stores.yml"
    (jones,) = [r for r in load_retired(stores_yml) if r.id == "jones-natural-chews"]
    assert jones.reason == "no priced products"
    assert jones.retired_on == date(2026, 12, 9)
    assert "jones-natural-chews" not in {s.id for s in load_stores(stores_yml, date(2026, 12, 9))}
    assert "jones-natural-chews:" not in (ROOT / "config" / "terms-read.yml").read_text()


def test_one_name_and_one_home(tmp_path: Path) -> None:
    """Decision 9 (G-37): "SteadyData Price Monitor", home https://steadydata.co/live-data/,
    in the page title, the manifest, the feed, the cards and CITATION.cff."""
    assert NAME == "SteadyData Price Monitor"
    assert HOME == "https://steadydata.co/live-data/"
    data, stores_yml = ROOT / "data", ROOT / "config" / "stores.yml"
    runs = read_runs(data)
    now = datetime.fromisoformat(runs[-1]["finished_at"].replace("Z", "+00:00"))
    page = build(data, stores_yml, tmp_path / "site", now=now).read_text()
    assert f"<title>{NAME}</title>" in page
    assert f'<meta property="og:title" content="{NAME}">' in page
    assert f'<meta name="twitter:title" content="{NAME}">' in page
    assert "Shopify price monitor" not in page
    manifest = json.loads((tmp_path / "site" / "site.webmanifest").read_text())
    assert manifest["name"] == NAME
    feed = build_feed(runs, build_status(runs, now), now, stores_yml, PUBLIC)
    assert feed is not None
    assert feed["monitor"]["title"] == NAME
    assert feed["monitor"]["home"] == HOME
    card = render(ROOT / "templates" / "DATASET_CARD.md.j2", context(data, stores_yml, PUBLIC))
    assert card.startswith(f"---\npretty_name: {NAME}\n")
    assert f"\n# {NAME}\n" in card
    assert f"Home: [{HOME}]({HOME})" in card
    cff = yaml.safe_load((ROOT / "CITATION.cff").read_text())
    assert cff["title"] == NAME
    assert cff["url"] == HOME


def test_monitored_daily_not_checked_every_day() -> None:
    """Decision 12: "monitored daily" wherever "checked every day" was said: the README's
    headline, the cards, the social preview's source."""
    for path in (
        "templates/README.md.j2",
        "templates/DATASET_CARD.md.j2",
        "dataset/card.md.j2",
        "scripts/render_media.cjs",
        "src/pricemon/dataset.py",
    ):
        text = (ROOT / path).read_text()
        for claim in ("checked every day", "read every day", "checked once a day", "· every day"):
            assert claim not in text, (path, claim)
    assert "US online stores, monitored daily and delivered" in (README).read_text()
    assert "· monitored daily</div>" in (ROOT / "scripts" / "render_media.cjs").read_text()


def test_the_page_picture_has_no_store_count() -> None:
    """Decision 7: og.png is rendered by scripts/render_media.cjs (og), with the name and
    the home and no count; the social preview says "100+", never a count that goes stale."""
    script = (ROOT / "scripts" / "render_media.cjs").read_text()
    start = script.index("async function og(")
    body = script[start : script.index("async function frames(")]
    assert "<h1>SteadyData Price Monitor</h1>" in body
    assert "steadydata.co/live-data" in body
    assert not re.search(r"\d+\+? (US )?(online )?stores", body)
    assert "storesLabel" not in body
    with (ROOT / "src" / "pricemon" / "site_assets" / "og.png").open("rb") as fh:
        head = fh.read(24)
    assert struct.unpack(">II", head[16:24]) == (1200, 630)
    assert "og src/pricemon/site_assets/fonts" in (ROOT / "scripts" / "make_media.sh").read_text()
