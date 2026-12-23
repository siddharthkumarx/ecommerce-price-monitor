"""docs/reliability.md: one page for a buyer, in the words every public text keeps to."""

from __future__ import annotations

import re
from pathlib import Path

from pricemon import wording

ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / "docs" / "reliability.md"
REVIEW = ROOT / "docs" / "reviews" / "storm-1223.md"


def test_the_page_keeps_to_the_wording_rule() -> None:
    wording.check(PAGE.read_text(encoding="utf-8"), "docs/reliability.md")


def test_the_page_is_one_page() -> None:
    text = PAGE.read_text(encoding="utf-8")
    words = [w for w in text.split() if re.search(r"[A-Za-z0-9]", w)]
    assert len(words) <= 780, len(words)
    assert len(text.splitlines()) <= 80


def test_every_number_of_the_storm_on_the_page_is_in_the_review() -> None:
    """The page claims nothing beyond the storm: each count of its storm section stands
    in the review's table of the same storm."""
    text = PAGE.read_text(encoding="utf-8")
    section = text.split("## What 60 played days showed", 1)[1].split("\n## ", 1)[0]
    review = REVIEW.read_text(encoding="utf-8")
    counts = set(re.findall(r"\d[\d,]*", section))
    assert counts, "the section has no numbers"
    missing = sorted(
        n for n in counts if not re.search(rf"(?<![\d,]){re.escape(n)}(?![\d])", review)
    )
    assert not missing, missing


def test_the_method_page_links_to_it() -> None:
    assert "(reliability.md)" in (ROOT / "docs" / "method.md").read_text(encoding="utf-8")
