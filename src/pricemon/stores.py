"""The monitored store list (config/stores.yml, generated from recon evidence).

``stores`` are the stores every run reads. ``retired`` are stores that left the
list on purpose (``config/retired.yml``, copied into stores.yml by
``python -m pricemon.sources --stores-yml``): no run reads them any more, their
history stays in ``data/`` as written, and every public surface shows them as
"retired on <date>", never as sold out or removed.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import yaml

from pricemon.lineup import benched_ids, lineup_path, load_lineup, merged_stores
from pricemon.moved import moved_ids

# Display titles of the category ids, in display order.
CATEGORY_TITLES = {
    "audio": "Audio",
    "apparel": "Apparel",
    "beauty": "Beauty",
    "home_kitchen": "Home & kitchen",
    "outdoor": "Outdoor",
    "coffee_tea": "Coffee & tea",
    "fitness": "Fitness",
    "pet": "Pet",
    "tech_accessories": "Tech accessories",
    "toys_kids": "Toys & kids",
}
# Terms of Service field from recon (pricemon.terms).
TERMS_VALUES = ("ban", "no_ban", "none_found")


def category_title(category: str) -> str:
    return CATEGORY_TITLES.get(category, category.replace("_", " ").capitalize())


@dataclass(frozen=True)
class Store:
    id: str
    name: str
    category: str
    host: str
    terms: str  # no_ban | none_found: load_stores refuses a missing value or ban (D-042)
    screen_reviewed: frozenset[str] = frozenset()

    @property
    def base_url(self) -> str:
        return f"https://{self.host}"


@dataclass(frozen=True)
class RetiredStore:
    id: str
    name: str
    category: str
    retired_on: date
    reason: str = ""

    @property
    def label(self) -> str:
        return f"retired on {self.retired_on.day} {self.retired_on:%b %Y}"


def _raw(path: Path) -> dict[str, Any]:
    """The YAML file; for a store list, the stores as the daily list has them today:
    ``data/lineup.json`` benches and adds stores (D-084), and ``listed_ids`` keeps every
    id the list knows (benched ones too) for the start dates."""
    loaded = dict(yaml.safe_load(path.read_text(encoding="utf-8")) or {})
    if "stores" in loaded:
        lineup = load_lineup(lineup_path(path))
        stores = list(loaded.get("stores") or [])
        loaded["listed_ids"] = {str(s.get("id")) for s in stores} | {
            str(j["id"]) for j in lineup.get("joined") or []
        }
        loaded["stores"] = merged_stores(stores, lineup)
        loaded["joined_on"] = {
            str(j["id"]): str(j["joined_on"])
            for j in lineup.get("joined") or []
            if j.get("joined_on")
        }
    return loaded


def load_stores(path: Path, on: date | None = None, *, skip_moved: bool = False) -> list[Store]:
    """The listed stores read ``on`` that day (today by default: a store whose start
    date in ``config/store-start.yml`` is later is not listed yet, D-076); raises on a
    store without a terms value or with ``ban`` (D-042). A store that moved to another
    address and is still listed at its old host (``data/moved.json``, D-082) keeps its
    place in the list (its terms reading and the budgets count it) and is left out with
    ``skip_moved``: the run, the feed and the README skip it until its new address is set
    by hand."""
    raw = _raw(path)
    missing = [str(s.get("id")) for s in raw["stores"] if not s.get("terms")]
    if missing:
        raise ValueError(f"stores without a terms value in {path}: {missing}")
    stores = [
        Store(
            id=str(s["id"]),
            name=str(s["name"]),
            category=str(s["category"]),
            host=str(s["host"]),
            screen_reviewed=frozenset(str(t) for t in s.get("screen_reviewed") or []),
            terms=str(s["terms"]),
        )
        for s in raw["stores"]
    ]
    ids = [s.id for s in stores]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate store ids in stores.yml")
    bad = sorted({s.terms for s in stores} - set(TERMS_VALUES))
    if bad:
        raise ValueError(f"unknown terms values in stores.yml: {bad}")
    banned = [s.id for s in stores if s.terms == "ban"]
    if banned:
        raise ValueError(f"stores whose terms ban robots are listed (D-036): {banned}")
    retired = {r.id for r in load_retired(path)}
    if retired & set(ids):
        raise ValueError(f"stores both monitored and retired: {sorted(retired & set(ids))}")
    start = load_start_dates(path.parent / STORE_START_FILE, set(raw.get("listed_ids") or ids))
    today = on or datetime.now(UTC).date()
    moved = moved_ids(path) if skip_moved else set()
    # A store that joined through data/lineup.json is listed from its join day (D-086).
    for sid, on_day in (raw.get("joined_on") or {}).items():
        start.setdefault(sid, date.fromisoformat(on_day))
    return [s for s in stores if start.get(s.id, today) <= today and s.id not in moved]


STORE_START_FILE = "store-start.yml"


def load_start_dates(path: Path, listed: set[str]) -> dict[str, date]:
    """When listed stores are first read (``config/store-start.yml``, D-076): a store
    whose date is later than today is not listed yet, so a large addition enters in
    groups. A key that is not a date, or an unknown store, is refused: the dates are set
    when the addition is merged."""
    if not path.exists():
        return {}
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    out: dict[str, date] = {}
    for key, ids in (raw.get("start_on") or {}).items():
        if not isinstance(key, date):
            try:
                key = date.fromisoformat(str(key))
            except ValueError:
                raise ValueError(
                    f"{path}: start date {key!r} is not a date; set the dates before merging"
                ) from None
        for sid in ids or []:
            if str(sid) not in listed:
                raise ValueError(f"{path}: {sid} is not in the store list")
            out[str(sid)] = key
    return out


STORE_PACE_FILE = "store-pace.yml"


def load_min_delays(path: Path) -> dict[str, float]:
    """Per-store minimum gaps between requests (``config/store-pace.yml``, D-071): store
    id -> seconds. Empty when the file is absent. A gap that is not a positive number
    is refused."""
    if not path.exists():
        return {}
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    out: dict[str, float] = {}
    for sid, value in (raw.get("min_delay_s") or {}).items():
        if isinstance(value, bool) or not isinstance(value, int | float) or value <= 0:
            raise ValueError(f"{path}: min_delay_s for {sid} must be a positive number")
        out[str(sid)] = float(value)
    return out


def load_retired(path: Path) -> list[RetiredStore]:
    """The ``retired`` list of stores.yml (or of config/retired.yml); empty when absent."""
    if not path.exists():
        return []
    out: list[RetiredStore] = []
    for r in _raw(path).get("retired") or []:
        on = r["retired_on"]
        out.append(
            RetiredStore(
                id=str(r["id"]),
                name=str(r["name"]),
                category=str(r["category"]),
                retired_on=on if isinstance(on, date) else date.fromisoformat(str(on)),
                reason=str(r.get("reason") or ""),
            )
        )
    return out


def unlisted_ids(path: Path, ids: set[str]) -> list[str]:
    """Those of ``ids`` that are neither listed nor retired in the store list."""
    raw = _raw(path)
    known = {str(s["id"]) for s in raw.get("stores") or []} | set(raw.get("listed_ids") or ())
    known |= benched_ids(load_lineup(lineup_path(path)))
    known |= {r.id for r in load_retired(path)}
    return sorted(ids - known)
