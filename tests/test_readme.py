"""README and dataset card rendering, internal links, and the generated visuals."""

from __future__ import annotations

import re
import time
from datetime import date
from pathlib import Path

import pytest

from pricemon import wording
from pricemon.outputs import parse_iso, read_runs
from pricemon.readme import ROOT, check_rendered, context, render
from pricemon.readme import main as readme_main
from pricemon.report import _quality, collect
from pricemon.run import RunConfig, process
from pricemon.visuals import (
    Incident,
    hero,
    hero_square,
    loop_facts,
    maintenance,
    pipeline,
    read_incident,
    visible_text,
)
from pricemon.wording import banned_words
from tests.test_outputs import DAY1, DAY2, catalog, fetched

SECTIONS = [
    "# Shopify price monitor",
    "## What you get",
    "### What changed today",
    "## Why you can trust this data",
    "## How it works",
    "## What broke and how I fixed it",
    "## Who uses data like this",
    "## Want this for your competitors?",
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
    # Stores by category, never by name or address (the list is config/stores.yml).
    for named in ("Alpha", "Beta", "alpha.example", "beta.example"):
        assert named not in text, named
    assert "| Outdoor | Price down, Sale started (-20.0%) |" in text
    assert "30 price drops, 30 sales started" in text  # What changed today, from the run
    assert all(alt.strip() for alt in re.findall(r'alt="([^"]*)"', text))
    assert "hello@steadydata.co" in text
    assert "hello@siddharthkumar.com" not in text
    assert "due runs so far were delivered" in text
    assert "From the next run on, each run is started on time" in text
    assert "## Want this for your competitors?" in text
    assert "**[Get a free sample](https://steadydata.co/contact/)**" in text
    # The offer is steadydata.co's own offer (no other sample size, no freelancer line).
    offer = (
        "Send one competitor link, or up to 3. Within 48 hours you see up to 20 of your products "
        "next to one competitor's, plus a change report of up to 1,000 rows"
    )
    assert f"- **Free sample first:** {offer}." in text
    # Prices are on steadydata.co, not in the README.
    for price in ("Plans from", "a month", "steadydata.co/pricing"):
        assert price not in text, price
    for stale in ("20-50", "20\u201350", "freelancer", "Freelancer"):
        assert stale not in text, stale
    assert "founder of SteadyData" not in text  # capital F
    assert text.rstrip().endswith(
        "Built and maintained by Siddharth Kumar, Founder of SteadyData · "
        "[steadydata.co](https://steadydata.co)"
    )


@pytest.mark.parametrize(
    ("blocked", "reasons", "says"),
    [
        (0, [], ", and no store turned us away."),
        (0, ["held by a check: rows fell from 230 to 157"], ", and no store turned us away."),
        (
            0,
            ["retries exhausted: http 429"],
            ", and 1 store asked us to slow down before its catalog was read: we stopped there, "
            "and the last good prices stayed live.",
        ),
        (
            2,
            ["retries exhausted: http 429"] * 8 + ["blocked: http 403"] * 2,
            ", and 2 stores blocked us (their last good prices stayed live); 8 stores asked us "
            "to slow down before their catalog was read: we stopped there, and the last good "
            "prices stayed live.",
        ),
    ],
)
def test_the_readme_says_who_turned_us_away(
    two_runs: tuple[Path, Path], blocked: int, reasons: list[str], says: str
) -> None:
    """30 Dec 2026: "no store blocked us", on a day when 8 stores had answered 429 (D-100)."""
    data, stores = two_runs
    ctx = context(data, stores, ROOT / "config" / "public.yml")
    late = [{"store_id": f"s{i}", "reason": r} for i, r in enumerate(reasons)]
    ctx["q"] = {
        **ctx["q"],
        **{k: v for k, v in _quality({"stores_not_updated": late}).items() if k == "slowed"},
        "blocked": blocked,
    }
    text = render(ROOT / "templates" / "README.md.j2", ctx)
    line = next(row for row in text.splitlines() if row.startswith("- **Collected politely.**"))
    assert line.endswith(says), line


def test_the_pages_show_no_count_the_raw_files_cannot_give(two_runs: tuple[Path, Path]) -> None:
    """storm-1223, stage D: the run keeps no list of the $0 items it leaves out or of the
    "was" prices it ignores, so nobody can count them again. The rule stays on the pages,
    the counts stay in the run record, and neither page states them as a number."""
    data, stores = two_runs
    ctx = context(data, stores, ROOT / "config" / "public.yml")
    readme = render(ROOT / "templates" / "README.md.j2", ctx)
    card = render(ROOT / "templates" / "DATASET_CARD.md.j2", ctx)
    assert re.search(r"Latest run: \d+ rows set aside, (not )?held\.", readme)
    assert not re.search(r"[\d,]+ free gifts", readme)
    assert "Free items are now left out on purpose" in readme
    assert not re.search(r"left out: [\d,]+", card)
    assert not re.search(r"ignored: [\d,]+", card)
    assert "`free_variants`, `compare_at_ignored`" in card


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


def test_stores_that_left_are_one_line_and_never_named(tmp_path: Path) -> None:
    """D-084: retired stores leave the README store table; one line counts them and
    links the decisions doc."""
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
    assert (
        "2 stores left the list since 4 Nov 2026; their history stays in the data ([why each "
        "left](https://github.com/siddharthkumarx/ecommerce-price-monitor/blob/main/"
        "docs/decisions.md))." in section
    )
    assert "Old One" not in section
    assert "Old Two" not in section
    assert "<details>" not in section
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
    # Phone-readable: headings >= 36 px, everything else >= 30 px.
    for name, v in visuals.items():
        sizes = [float(size) for size in re.findall(r'font-size="([\d.]+)"', v.render())]
        assert min(sizes) >= 30, name
        assert max(sizes) >= 36, name
    assert min(_font_sizes(square.render())) >= 40
    for v in [*visuals.values(), square]:
        assert "EXAMPLE" not in v.render()  # nothing is drawn from made-up data
        assert not banned_words(visible_text(v.render()))


def test_hero_names_stores_by_category_only(two_runs: tuple[Path, Path]) -> None:
    data, stores = two_runs
    f = collect(data, stores)
    assert f.sample
    for v in (hero(f), hero_square(f)):
        text = visible_text(v.render())
        for r in f.sample:
            assert r.store not in text  # "Alpha | Co", "Beta": never a store's name
            assert r.product not in text  # nor a product's name
            assert r.category in text


def test_row_labels_are_short() -> None:
    from pricemon.report import SampleRow
    from pricemon.visuals import row_label

    def row(category: str, was: str) -> SampleRow:
        return SampleRow(
            "Store", category, "Product", "", "$40.00", was, 20 if was else None, True, "", {}
        )

    assert row_label(row("Audio", "$50.00"), 30) == "Audio · was $50.00"
    assert row_label(row("Audio", ""), 30) == "Audio store"
    assert row_label(row("Home & kitchen", "$150.00"), 20) == "Home & kitchen store"
    assert len(row_label(row("Tech accessories", "$1,250.00"), 12)) <= 12


# -- maintenance loop: one real dated incident ----------------------------------------
def test_maintenance_loop_is_built_from_a_real_incident_and_real_runs() -> None:
    """The committed run log and docs/incidents.md: INC-015 names the run of 3 Dec
    (20261203T061709Z), which published 59 of 117 stores; the fix's first complete day
    is 6 Dec. Every dot is a real day with a run, none is drawn for a day to come."""
    incident = read_incident()
    assert incident == Incident("INC-015", date(2026, 12, 5), "20261203T061709Z")
    f = collect(ROOT / "data", ROOT / "config" / "stores.yml")
    runs = read_runs(ROOT / "data")
    lf = loop_facts(f, runs, incident)
    run_days = {parse_iso(r["started_at"]).date() for r in runs}
    assert [d.day for d in lf.days] == sorted(d for d in run_days if lf.start <= d <= lf.end)
    assert lf.start == date(2026, 11, 28)
    assert lf.hit is not None
    assert lf.hit.day == date(2026, 12, 3)
    assert (lf.hit.published, lf.hit.total, lf.hit.complete) == (59, 117, False)
    assert lf.fixed is not None
    assert lf.fixed.day == date(2026, 12, 6)
    svg = maintenance(f, runs).render(animated=False)
    text = visible_text(svg)
    assert "3 Dec: 59 of 117 stores updated." in text
    assert "Fix (INC-015): a refusal now slows only that store." in text
    assert "amber: fewer than 90 % of the stores updated" in text
    assert "Real incident INC-015: on 3 Dec 59 of 117 stores were updated" in text
    assert svg.count('class="dot ') == len(lf.days)
    assert "EXAMPLE" not in svg
    assert not banned_words(text)


def test_maintenance_loop_without_the_incident_run_draws_no_incident(
    two_runs: tuple[Path, Path],
) -> None:
    data, stores = two_runs
    f = collect(data, stores)
    v = maintenance(f, read_runs(data), Incident("INC-015", date(2026, 12, 5), "none"))
    text = visible_text(v.render())
    assert "stores updated." not in text
    assert "Fix (" not in text
    assert v.desc.startswith("Due daily runs delivered complete so far:")


# -- the owner's wording rule ---------------------------------------------------------
@pytest.mark.parametrize(
    "text",
    [
        "Example",
        "examples",
        "for example",
        "A sample from",
        "sampled products",
        "Samples",
        "illustrative",
        "synthetic data",
        "invented",
        "dummy",
        "a placeholder",
        "mock data",
        "demo data",
        "fake",
        "Lorem ipsum",
    ],
)
def test_wording_rule_bans(text: str) -> None:
    assert banned_words(f"Rows: {text}.")
    with pytest.raises(ValueError, match="banned word"):
        wording.check(text, "README.md")


@pytest.mark.parametrize(
    "text",
    [
        "Get a free sample",
        "Free samples first",
        "Real value (8 Dec 2026)",
        "such as",
        "`reject_examples`",
        "Real values are from the run of 8 December 2026",
    ],
)
def test_wording_rule_allows(text: str) -> None:
    assert banned_words(text) == []


def test_committed_templates_pass_the_wording_guard(two_runs: tuple[Path, Path]) -> None:
    data, stores = two_runs
    ctx = context(data, stores, ROOT / "config" / "public.yml")
    for name in ("README.md.j2", "DATASET_CARD.md.j2"):
        check_rendered(ROOT / "templates" / name, ctx)


def test_a_banned_word_fails_the_render_and_writes_nothing(
    two_runs: tuple[Path, Path], tmp_path: Path
) -> None:
    data, stores = two_runs
    templates = tmp_path / "templates"
    templates.mkdir()
    for name in ("README.md.j2", "DATASET_CARD.md.j2"):
        (templates / name).write_text((ROOT / "templates" / name).read_text())
    card = templates / "DATASET_CARD.md.j2"
    card.write_text(card.read_text() + "\nExamples are from the latest run.\n")
    out = tmp_path / "out"
    with pytest.raises(ValueError, match=r"DATASET_CARD\.md\.j2: banned word\(s\) .*Examples"):
        readme_main(
            [
                "--data",
                str(data),
                "--stores",
                str(stores),
                "--templates",
                str(templates),
                "--out",
                str(out),
            ]
        )
    assert not (out / "README.md").exists()  # checked before anything is written


def test_store_text_is_the_stores_own_and_not_checked(tmp_path: Path) -> None:
    template = tmp_path / "t.md.j2"
    template.write_text("| {{ name|md }} | [{{ title|md }}]({{ url }}) | `{{ v|mdcode }}` |\n")
    ctx = {
        "name": "Sample Shop",
        "title": "Free Example Kit",
        "url": "https://x.test/products/sample-pack",
        "v": "Sample Size",
    }
    check_rendered(template, ctx)  # no error: the store's own words
    template.write_text("A sample row: {{ name|md }}\n")
    with pytest.raises(ValueError, match="banned word"):
        check_rendered(template, ctx)


def test_committed_visuals_and_workflow_step_names_pass_the_wording_rule() -> None:
    for svg in sorted((ROOT / "assets").glob("*.svg")):
        assert not banned_words(visible_text(svg.read_text(encoding="utf-8"))), svg.name
    for wf in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
        names = re.findall(r"^\s*-?\s*name:\s*(.+)$", wf.read_text(encoding="utf-8"), re.M)
        assert names, wf.name
        assert not banned_words("\n".join(names)), wf.name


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
