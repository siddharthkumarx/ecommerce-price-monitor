"""Grade review of 9 Dec 2026 (docs/reviews/2026-12-09-grade.md), security.

G-02: a store's own text (product title, option name, handle) never becomes Markdown
on the README: no link, no heading, no HTML, no broken table.
"""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import markdown

from pricemon.display import Display
from pricemon.readme import ROOT, context, md_code, md_text, render
from pricemon.run import RunConfig, process
from pricemon.stores import Store
from tests.test_outputs import fetched, product

D0 = datetime(2026, 12, 1, 6, 17, tzinfo=UTC)
EVIL_TITLE = (
    "Free gift](https://evil.example/x) <img src=x onerror=alert(1)> **bold** `code` "
    "[again _under_ ~~gone~~ $x$ see https://evil.example/plain and www.evil.example"
)
EVIL_VARIANT = "Red\n\n# Injected heading\n\n[click](https://evil.example/v) | cell"
EVIL_HANDLE = "x) [y](https://evil.example/h"


def _readme_with_a_hostile_store(tmp_path: Path) -> str:
    stores = tmp_path / "stores.yml"
    stores.write_text(
        "stores:\n  - {id: a, name: Store A, category: audio, host: a.example, terms: no_ban}\n"
    )
    cfg = RunConfig(stores=stores, data=tmp_path / "data")

    def cat(price: str) -> list[dict[str, object]]:
        p = product(1, [(10, price, "80.00", True)])
        p["title"], p["handle"] = EVIL_TITLE, EVIL_HANDLE
        p["variants"][0]["title"] = EVIL_VARIANT
        return [p]

    day1 = D0 + timedelta(days=1)
    process(cfg, [fetched("a", cat("40.00"), D0)], D0, time.monotonic())
    process(cfg, [fetched("a", cat("30.00"), day1)], day1, time.monotonic())
    ctx = context(cfg.data, cfg.stores, ROOT / "config" / "public.yml", day1 + timedelta(hours=1))
    return render(ROOT / "templates" / "README.md.j2", ctx)


def test_store_text_cannot_write_markdown_on_the_readme(tmp_path: Path) -> None:
    text = _readme_with_a_hostile_store(tmp_path)
    assert "Free gift" in text  # the product is shown, as text
    # No line of the README starts with the injected heading, and no table row is cut.
    assert not any(line.lstrip().startswith("# Injected") for line in text.splitlines())
    rows = [line for line in text.splitlines() if "Free gift" in line and line.startswith("|")]
    assert rows
    assert all(line.rstrip().endswith("|") for line in rows)
    html = markdown.markdown(text, extensions=["tables"])
    # The only links into the hostile text are the monitor's own product links.
    assert 'href="https://evil.example' not in html
    for markup in ("<img src=x", "<h1>Injected", "<strong>bold</strong>", "<code>code</code>"):
        assert markup not in html, markup
    assert (
        'href="https://a.example/products/x%29%20%5By%5D%28https%3A%2F%2Fevil.example%2Fh"' in html
    )


def test_md_text_escapes_and_keeps_one_line() -> None:
    assert md_text("Tee [Final Sale] *new* a_b <30 | x ~y~ `z` \\") == (
        "Tee \\[Final Sale\\] \\*new\\* a\\_b \\<30 \\| x \\~y\\~ \\`z\\` \\\\"
    )
    assert md_text("line one\n\n# two\r\nthree") == "line one # two three"
    # A bare address is text, not a link GitHub would make clickable.
    assert md_text("see https://evil.example and WWW.evil.example") == (
        "see https\\://evil.example and WWW\\.evil.example"
    )
    assert md_text("$5 off $10") == "\\$5 off \\$10"
    assert md_text("mail a@evil.example") == "mail a@\u2060evil.example"
    # Ordinary names are untouched.
    for name in ("Sheets & Giggles", "Pa'lante Packs", "P.L.A.Y. Pet Lifestyle and You (2-pack)"):
        assert md_text(name) == name


def test_md_code_cannot_leave_its_code_span() -> None:
    assert md_code("a`b`c\nd | e") == "a'b'c d \\| e"
    assert md_code("") == ""


def test_a_handle_is_percent_encoded_in_links() -> None:
    store = Store(id="a", name="A", category="audio", host="a.example", terms="no_ban")
    display = Display([store])
    assert display.product_url("a", "plain-handle_1") == "https://a.example/products/plain-handle_1"
    assert display.product_url("a", "../../admin") == "https://a.example/products/..%2F..%2Fadmin"
    assert display.product_url("a", 'x" onmouseover="y') == (
        "https://a.example/products/x%22%20onmouseover%3D%22y"
    )
    assert display.product_url("a", "matcha-有機") == (
        "https://a.example/products/matcha-%E6%9C%89%E6%A9%9F"
    )
    assert display.product_url("a", "") == ""
