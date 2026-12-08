"""README and dataset card rendering, internal links, and the generated visuals."""

from __future__ import annotations

import re
import time
from pathlib import Path

import pytest

from pricemon.readme import ROOT, context, render
from pricemon.report import collect
from pricemon.run import RunConfig, process
from pricemon.visuals import hero, hero_square, maintenance, pipeline
from tests.test_outputs import DAY1, DAY2, catalog, fetched

SECTIONS = [
    "# Shopify price monitor",
    "## What you get",
    "### What changed today",
    "## Why you can trust this data",
    "## How it works",
    "## What broke and how I fixed it",
    "## Who uses data like this",
    "## Want this for your own stores?",
    "## FAQ",
    "## Data dictionary",
    "<summary><strong>For engineers</strong></summary>",
    "## Data use and compliance",
    "## License",
]


def _stores(path: Path) -> Path:
    path.write_text(
        "stores:\n"
        '  - {id: a, name: "Alpha | Co", category: outdoor, host: alpha.example, terms: no_ban}\n'
        "  - {id: b, name: Beta, category: audio, host: beta.example, terms: no_ban}\n"
    )
    return path


@pytest.fixture
def two_runs(tmp_path: Path) -> tuple[Path, Path]:
    stores = _stores(tmp_path / "stores.yml")
    cfg = RunConfig(stores=stores, data=tmp_path / "data")
    process(
        cfg,
        [fetched("a", catalog(30), DAY1), fetched("b", catalog(4), DAY1)],
        DAY1,
        time.monotonic(),
    )
    sale = catalog(30, "40.00", "50.00")
    process(cfg, [fetched("a", sale, DAY2), fetched("b", catalog(4), DAY2)], DAY2, time.monotonic())
    return cfg.data, stores


def test_readme_renders_clean_and_in_order(two_runs: tuple[Path, Path]) -> None:
    data, stores = two_runs
    ctx = context(data, stores, ROOT / "config" / "public.yml")
    text = render(ROOT / "templates" / "README.md.j2", ctx)
    for bad in ("{{", "{%", "{#", "<!--", "TODO", "TBD", "placeholder", "lorem"):
        assert bad not in text, bad
    positions = [text.index(s) for s in SECTIONS]
    assert positions == sorted(positions)
    assert "Alpha \\| Co" in text  # table cells escaped
    assert "30 price drops, 30 sales started" in text  # What changed today, from the run
    assert all(alt.strip() for alt in re.findall(r'alt="([^"]*)"', text))
    assert "hello@steadydata.co" in text
    assert "hello@siddharthkumar.com" not in text
    assert "due runs so far were delivered" in text
    assert "From the next run on, each run is started on time" in text
    assert "## Want this for your own stores?" in text
    assert "**[Get a free sample](https://steadydata.co/contact/)**" in text
    # The offer is steadydata.co's own offer (no other sample size, no freelancer line).
    offer = (
        "Send 1-3 competitor links and get up to 1,000 rows and a sample change report "
        "within 48 hours"
    )
    assert f"- **Free sample first:** {offer}." in text
    assert "Plans from $99 a month: https://steadydata.co/pricing/" in text
    for stale in ("20-50", "20\u201350", "freelancer", "Freelancer"):
        assert stale not in text, stale
    assert "founder of SteadyData" not in text  # capital F
    assert text.rstrip().endswith(
        "Built and maintained by Siddharth Kumar, Founder of SteadyData · "
        "[steadydata.co](https://steadydata.co) · [siddharthkumar.com](https://siddharthkumar.com)"
    )


def test_dataset_card_renders(two_runs: tuple[Path, Path]) -> None:
    data, stores = two_runs
    ctx = context(data, stores, ROOT / "config" / "public.yml")
    text = render(ROOT / "templates" / "DATASET_CARD.md.j2", ctx)
    assert text.startswith("---\npretty_name:")
    assert "license: cc-by-nc-4.0" in text
    assert "{{" not in text


def test_first_run_says_so(tmp_path: Path) -> None:
    stores = _stores(tmp_path / "stores.yml")
    cfg = RunConfig(stores=stores, data=tmp_path / "data")
    process(cfg, [fetched("a", catalog(3), DAY1)], DAY1, time.monotonic())
    text = render(
        ROOT / "templates" / "README.md.j2",
        context(cfg.data, stores, ROOT / "config" / "public.yml"),
    )
    assert "was the first one: it recorded 3 prices" in text


def test_retired_stores_are_one_sentence_and_a_folded_list(tmp_path: Path) -> None:
    stores = _stores(tmp_path / "stores.yml")
    with stores.open("a") as fh:
        fh.write(
            "retired:\n"
            "  - {id: old1, name: Old One, category: audio, retired_on: 2026-11-27}\n"
            "  - {id: old2, name: Old Two, category: audio, retired_on: 2026-12-02}\n"
        )
    cfg = RunConfig(stores=stores, data=tmp_path / "data")
    process(cfg, [fetched("a", catalog(3), DAY1)], DAY1, time.monotonic())
    text = render(
        ROOT / "templates" / "README.md.j2",
        context(cfg.data, stores, ROOT / "config" / "public.yml"),
    )
    section = text[text.index("## Stores in the monitor") : text.index("## Why you can trust")]
    assert "2 stores have been retired, the newest on 2 Dec 2026; their history stays" in section
    folded = section[section.index("<details>") : section.index("</details>")]
    assert "- Old One (retired on 27 Nov 2026)" in folded
    assert "- Old Two (retired on 2 Dec 2026)" in folded
    assert section.count("Old One") == 1  # named only inside the folded list
    assert "is no longer read" not in section


# -- visuals --------------------------------------------------------------------------
def _font_sizes(svg: str) -> list[float]:
    return [float(x) for x in re.findall(r'font-size="([\d.]+)"', svg)]


def test_visuals_follow_the_rules(two_runs: tuple[Path, Path]) -> None:
    data, stores = two_runs
    f = collect(data, stores)
    visuals = {"hero": hero(f), "pipeline": pipeline(), "maintenance": maintenance(f)}
    square = hero_square(f)
    for v in [*visuals.values(), square]:
        for svg in (v.render(), v.render(animated=False)):
            assert len(svg.encode()) < 1_000_000
            assert "<script" not in svg
            assert not re.search(r'(?:href|src|url\()\s*=?\s*"?https?:', svg)  # no external loads
            assert "<title" in svg
            assert "<desc" in svg
        animated, still = v.render(), v.render(animated=False)
        assert " 9s infinite" in animated
        assert "prefers-reduced-motion" in animated
        assert "!important" in animated.split("prefers-reduced-motion", 1)[1]  # final state forced
        assert "@keyframes" not in still
    # Phone-readable: headings >= 36 px, everything else >= 30 px (EXAMPLE label excepted).
    for name, v in visuals.items():
        sizes = [
            float(size)
            for size, text in re.findall(r'font-size="([\d.]+)"[^>]*>([^<]*)<', v.render())
            if text != "EXAMPLE"
        ]
        assert min(sizes) >= 30, name
        assert max(sizes) >= 36, name
    assert min(_font_sizes(square.render())) >= 40
    assert "EXAMPLE" in visuals["maintenance"].render()  # drawn timeline is labelled


def test_row_labels_are_short() -> None:
    from pricemon.visuals import row_label

    assert row_label("Big Agnes", "Fly Creek HV 1 Carbon Footprint", 21) == "Big Agnes · Fly Creek"
    assert len(row_label("A very long store name indeed", "Product", 20)) <= 20
    assert row_label("Year & Day", "All Day & Night Dip Dishes", 22) == "Year & Day · All Day"


# -- internal links -------------------------------------------------------------------
def _slug(heading: str) -> str:
    s = heading.strip().lower()
    s = re.sub(r"[^\w\- ]", "", s)
    return s.replace(" ", "-")


def _anchors(path: Path) -> set[str]:
    heads = re.findall(r"^#{1,6} (.+)$", path.read_text(encoding="utf-8"), flags=re.M)
    return {_slug(h) for h in heads}


MARKDOWN = [
    p
    for p in ROOT.rglob("*.md")
    # Tool caches write a README.md of their own: not this repository's documents.
    if not any(
        part in {".venv", "node_modules", ".git", "results"} or part.endswith("_cache")
        for part in p.parts
    )
]


@pytest.mark.parametrize("path", MARKDOWN, ids=lambda p: str(p.relative_to(ROOT)))
def test_internal_links_resolve(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    links = re.findall(r"\]\(([^)\s]+)\)", text) + re.findall(r'src="([^"]+)"', text)
    for link in links:
        if re.match(r"^(https?:|mailto:)", link):
            continue
        target, _, anchor = link.partition("#")
        dest = (path.parent / target).resolve() if target else path
        assert dest.exists(), f"{path.name}: broken link {link}"
        if anchor and dest.suffix == ".md":
            assert anchor in _anchors(dest), f"{path.name}: missing anchor {link}"
