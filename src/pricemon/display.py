"""How a store is named and linked on public surfaces (README, dashboard, feed, media).

Every listed store is shown by name: no store whose terms ban robots is ever listed
(``stores.load_stores`` refuses one, D-042), so there is nothing to hide (D-046).
Retired stores are labelled "retired on <date>"; one retired because its Terms ban
robots carries a number for a name ("Store #17") and its data was keyed by that
number once, when it was retired (``pricemon.retire``, D-044).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote

from pricemon.lineup import lineup_path, load_lineup
from pricemon.stores import RetiredStore, Store, load_retired, load_stores


@dataclass
class Display:
    """Names and links of the listed and retired stores."""

    stores: list[Store]
    retired: list[RetiredStore] = field(default_factory=list)
    # Listed stores that moved and wait for their new address (D-082): not shown.
    moved: list[Store] = field(default_factory=list)
    # Stores benched by the daily run (D-084 Part B): off the list, back on the trial;
    # their history keeps their name.
    benched: list[Store] = field(default_factory=list)

    def __post_init__(self) -> None:
        self._by_id = {s.id: s for s in self.stores}
        self._benched = {s.id: s for s in self.benched}
        self._retired = {r.id: r for r in self.retired}

    @property
    def left_count(self) -> int:
        """The stores that left the list since the first run: retired, and moved while
        still listed at their old address (D-082), and benched (D-084)."""
        return len(self.retired) + len(self.moved) + len(self.benched)

    @property
    def public_ids(self) -> set[str]:
        """The keys public data may hold: listed stores and retired stores."""
        return set(self._by_id) | set(self._retired) | set(self._benched)

    def store(self, store_id: str) -> Store | None:
        return self._by_id.get(store_id)

    def retired_store(self, store_id: str) -> RetiredStore | None:
        return self._retired.get(store_id)

    def name(self, store_id: str) -> str:
        if store_id in self._by_id:
            return self._by_id[store_id].name
        if store_id in self._retired:
            return self._retired[store_id].name
        if store_id in self._benched:
            return self._benched[store_id].name
        return store_id

    def host(self, store_id: str) -> str:
        """The store's host, or "" for a store that is not listed (retired, unknown)."""
        s = self._by_id.get(store_id)
        return s.host if s else ""

    def store_url(self, store_id: str) -> str:
        host = self.host(store_id)
        return f"https://{host}" if host else ""

    def product_url(self, store_id: str, handle: str) -> str:
        """The product's page. The handle is the store's text: percent-encoded, it can
        only ever be one path segment of the store's own address (G-02)."""
        host = self.host(store_id)
        if not (host and handle):
            return ""
        return f"https://{host}/products/{quote(handle, safe='-_.~')}"


def load_display(stores_path: Path) -> Display:
    if not stores_path.exists():
        return Display([], load_retired(stores_path))
    listed = load_stores(stores_path)
    stores = load_stores(stores_path, skip_moved=True)
    shown = {s.id for s in stores}
    benched = [
        Store(
            id=str(b["id"]),
            name=str(b.get("name") or b["id"]),
            category=str(b.get("category") or ""),
            host=str(b.get("host") or ""),
            terms=str(b.get("terms") or "no_ban"),
        )
        for b in load_lineup(lineup_path(stores_path)).get("benched") or []
    ]
    return Display(
        stores, load_retired(stores_path), [s for s in listed if s.id not in shown], benched
    )


# Characters that mean something to GitHub's Markdown inside a table cell or a link
# label. A product or option name is the store's text: it is shown as text, whatever
# it holds (grade review G-02).
_MD_SPECIAL = re.compile(r"([\\`*_\[\]<>|~$])")
# Every "www.", not only one at a word boundary: GitHub links "_www.x.example" too
# (grade review, second fresh review H1).
_WWW = re.compile(r"(?i)(www)\.")


def md_text(value: object) -> str:
    """Text for a Markdown table cell or link label: on one line, every character
    Markdown would read (emphasis, links, code, HTML, a cell border, maths) escaped,
    and a bare web address left as text, not made into a link."""
    text = _MD_SPECIAL.sub(r"\\\1", " ".join(str(value).split()))
    text = _WWW.sub(r"\1\\.", text.replace("://", "\\://"))
    # GitHub links anything shaped like an e-mail address after it has read the
    # escapes; only an invisible word joiner after the "@" keeps it text.
    return text.replace("@", "@\u2060")


def md_code(value: object, cell: bool = True) -> str:
    """Text for a code span: on one line, no backtick to end the span and, in a table
    cell (the default), no cell border. Outside a table a ``|`` is left as it is: an
    escape would show."""
    text = " ".join(str(value).split()).replace("`", "'")
    return text.replace("|", "\\|") if cell else text
