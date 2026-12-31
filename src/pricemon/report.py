"""Facts about the latest real run, for the README, the visuals and the dataset card.

Everything here is read from the committed outputs of real runs
(``data/runs.jsonl``, ``data/status.json`` inputs, ``data/latest/snapshot.csv``,
``data/changes/``) and ``config/stores.yml``. Nothing is typed by hand.
"""

from __future__ import annotations

import csv
from collections import Counter, defaultdict
from collections.abc import Collection
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pricemon.display import Display, load_display
from pricemon.feed import stale_reason
from pricemon.guard import SUSPICIOUS_HIGH, SUSPICIOUS_LOW
from pricemon.outputs import (
    build_status,
    parse_iso,
    published_counts,
    published_ids,
    read_runs,
    rows_split,
    store_summary,
)
from pricemon.stores import CATEGORY_TITLES, RetiredStore, Store, category_title

ROOT = Path(__file__).resolve().parents[2]
EVENT_WORDS = {
    "price_down": "Price down",
    "price_up": "Price up",
    "discount_start": "Sale started",
    "discount_end": "Sale ended",
    "out_of_stock": "Sold out",
    "back_in_stock": "Back in stock",
    "new": "New product",
    "removed": "Removed",
}
GOOD = ("ok", "partial")


def usd(cents: int | str | None) -> str:
    if cents in (None, ""):
        return ""
    return f"${int(str(cents)) / 100:,.2f}"


@dataclass
class SampleRow:
    store: str
    category: str
    product: str
    variant: str
    price: str
    compare_at: str
    discount_pct: int | None
    in_stock: bool
    url: str
    raw: dict[str, str]


@dataclass
class Change:
    store: str
    product: str
    variant: str
    events: list[str]
    old_price: str
    new_price: str
    pct: float | None
    url: str


@dataclass
class CategoryRow:
    title: str
    count: int
    names: list[str]


@dataclass
class Facts:
    now: datetime
    stores: list[Store]
    status: dict[str, Any]
    run: dict[str, Any] | None
    display: Display = field(default_factory=lambda: Display([]))
    snapshot_rows: int = 0
    categories: dict[str, int] = field(default_factory=dict)
    in_stock_share: float | None = None
    discounted_share: float | None = None
    sample: list[SampleRow] = field(default_factory=list)
    changes: list[Change] = field(default_factory=list)
    change_counts: dict[str, int] = field(default_factory=dict)
    # Price moves left out of ``changes`` as placeholders (D-079); the data keeps them.
    changes_left_out: int = 0
    first_run: bool = False
    quality: dict[str, Any] = field(default_factory=dict)
    # What the latest published run read itself (D-065): its stores and their live
    # rows; the other live rows are kept from earlier runs.
    stores_published: int = 0
    stores_covered: int = 0
    rows_published: int = 0
    rows_carried: int = 0

    @property
    def complete_read(self) -> bool:
        """The latest published run updated every store it covered."""
        return bool(self.stores_covered) and self.stores_published >= self.stores_covered

    @property
    def live_text(self) -> str:
        """The live prices and what the latest published run read of them (D-065), from
        real fields only: never "the run recorded" the whole live table."""
        live = f"{self.snapshot_rows:,} prices live"
        if not self.run:
            return live
        if self.complete_read and not self.rows_carried:
            return f"{live}, all read by the run of {self.run_date}"
        return (
            f"{live}; {self.rows_published:,} of them read by the run of {self.run_date} from "
            f"{self.stores_published} of {self.stores_covered} stores, "
            f"{self.rows_carried:,} kept from earlier runs"
        )

    @property
    def retired(self) -> list[RetiredStore]:
        return self.display.retired

    @property
    def store_table(self) -> list[CategoryRow]:
        """One row per category: the stores as every public surface names them."""
        order = {c: i for i, c in enumerate(CATEGORY_TITLES)}
        cats = sorted({s.category for s in self.stores}, key=lambda c: (order.get(c, 99), c))
        rows = []
        for c in cats:
            members = [s for s in self.stores if s.category == c]
            named = sorted((self.display.name(s.id) for s in members), key=str.lower)
            rows.append(CategoryRow(category_title(c), len(members), named))
        return rows

    @property
    def run_date(self) -> str:
        return parse_iso(self.run["started_at"]).strftime("%-d %B %Y") if self.run else ""

    @property
    def run_time(self) -> str:
        return parse_iso(self.run["started_at"]).strftime("%H:%M UTC") if self.run else ""


def _snapshot(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def _pick_sample(
    rows: list[dict[str, str]], stores: dict[str, Store], display: Display, n: int = 5
) -> list[SampleRow]:
    """Real rows that show what the data looks like: in stock, one per store and
    category, discounted ones first, deterministic."""

    def disc(r: dict[str, str]) -> int:
        if r["compare_at_cents"] and int(r["compare_at_cents"]) > int(r["price_cents"]):
            return round(100 * (1 - int(r["price_cents"]) / int(r["compare_at_cents"])))
        return 0

    # Ordinary sale prices first (10-50 % off, $10 or more): typical, not outliers.
    candidates = sorted(
        (r for r in rows if r["available"] == "true" and display.store(r["store_id"])),
        key=lambda r: (
            not (10 <= disc(r) <= 50 and int(r["price_cents"]) >= 1000),
            -disc(r),
            r["store_id"],
            r["product_title"],
            r["variant_id"],
        ),
    )
    out: list[SampleRow] = []
    seen_store: set[str] = set()
    seen_cat: set[str] = set()
    for strict in (True, False):
        for r in candidates:
            s = display.store(r["store_id"])
            assert s is not None
            if s.id in seen_store or (strict and s.category in seen_cat):
                continue
            d = disc(r)
            variant = "" if r["variant_title"] in ("", "Default Title") else r["variant_title"]
            out.append(
                SampleRow(
                    store=display.name(s.id),
                    category=category_title(s.category),
                    product=r["product_title"],
                    variant=variant,
                    price=usd(r["price_cents"]),
                    compare_at=usd(r["compare_at_cents"]) if d else "",
                    discount_pct=d or None,
                    in_stock=True,
                    url=display.product_url(s.id, r["handle"]),
                    raw=r,
                )
            )
            seen_store.add(s.id)
            seen_cat.add(s.category)
            if len(out) == n:
                return out
    return out


def placeholder_move(old_cents: str, new_cents: str) -> bool:
    """A price move of more than 5 times or under a fifth (what the guard calls
    suspicious): a placeholder price such as $99,999.00, not a real move. It stays out of
    the README's "biggest moves" table; the data keeps it (owner, 9 Dec 2026, D-079)."""
    if not old_cents or not new_cents or int(old_cents) <= 0:
        return False
    ratio = int(new_cents) / int(old_cents)
    return ratio < SUSPICIOUS_LOW or ratio > SUSPICIOUS_HIGH


def _changes(
    data: Path, run: dict[str, Any], display: Display
) -> tuple[list[Change], dict[str, int], int]:
    """The run's changes for the README, biggest price moves first, without placeholder
    moves (counted apart); and the run's event counts."""
    started = run["started_at"]
    path = data / "changes" / started[:4] / f"{started[:10]}.csv"
    if not path.exists():
        return [], {}, 0
    with path.open(encoding="utf-8") as fh:
        rows = [r for r in csv.DictReader(fh) if r["observed_at"] == started]
    counts = Counter(r["event"] for r in rows)
    grouped: dict[tuple[str, str], list[dict[str, str]]] = defaultdict(list)
    for r in rows:
        if r["event"] != "new":
            grouped[(r["store_id"], r["variant_id"])].append(r)
    changes: list[Change] = []
    left_out = 0
    for group in grouped.values():
        r = group[0]
        if any(placeholder_move(g["old_price_cents"], g["new_price_cents"]) for g in group):
            left_out += 1
            continue
        sid = r["store_id"]
        pct = next((float(g["price_change_pct"]) for g in group if g["price_change_pct"]), None)
        removed = all(g["event"] == "removed" for g in group)
        changes.append(
            Change(
                store=display.name(sid),
                product=r["product_title"],
                variant="" if r["variant_title"] in ("", "Default Title") else r["variant_title"],
                events=[EVENT_WORDS.get(g["event"], g["event"]) for g in group],
                old_price=usd(r["old_price_cents"]),
                new_price=usd(r["new_price_cents"]),
                pct=pct,
                # A removed product's page is gone from the store: no link.
                url="" if removed else display.product_url(sid, r["handle"]),
            )
        )
    # Biggest price moves first, then sales and stock flips.
    changes.sort(key=lambda c: (-(abs(c.pct) if c.pct is not None else -1), c.store, c.product))
    return changes, dict(counts), left_out


def _quality(run: dict[str, Any], live: Collection[str] | None = None) -> dict[str, Any]:
    # From the per-store reports, or from the slim run log line (D-066).
    summary = store_summary(run)
    js_checked, js_match = summary["js_checked"], summary["js_match"]
    # js_reused: stores published on a .js match from the last 7 days (D-070).
    js_reused = summary["js_reused"]
    # usd_reused: stores published on a USD proof from an earlier run (D-060).
    usd_stores, usd_reused = summary["usd_stores"], summary["usd_reused"]
    blocked = summary["blocked"]
    left = run.get("stores_not_updated") or []
    new = [e for e in left if e.get("last_ok_at", "?") is None]
    kept = [e for e in left if e not in new and (live is None or e["store_id"] in live)]
    return {
        "stores_total": run.get("stores_total", 0),
        "stores_ok": run.get("stores_ok", 0),
        "not_updated": run.get("stores_not_updated") or [],
        "rows_observed": run.get("rows_observed", 0),
        "rows_rejected": run.get("rows_rejected", 0),
        "free_variants": run.get("free_variants", 0),
        "compare_at_ignored": run.get("compare_at_ignored", 0),
        "js_checked": js_checked,
        "js_match": js_match,
        "js_reused": js_reused,
        "usd_stores": usd_stores,
        "usd_reused": usd_reused,
        "blocked": blocked,
        # Not updated because the store itself kept asking us to slow down, as the feed counts
        # it: a second source that said so, or a machine refused by everybody, is not one (D-100).
        "slowed": sum(
            1 for e in run.get("stores_not_updated") or [] if stale_reason(e) == "rate-limited"
        ),
        # A store that no run has read has no last good prices to keep, and one without a
        # live row shows none (D-105). ``live``: the stores in the snapshot.
        "kept": len(kept),
        "new": len(new),
        "blocked_new": sum(1 for e in new if stale_reason(e) == "blocked"),
        "slowed_new": sum(1 for e in new if stale_reason(e) == "rate-limited"),
        "held": run.get("status") == "held",
        "hold_reasons": [h["message"] for h in run.get("guard", {}).get("holds", [])],
        "requests": run.get("requests", 0),
        "stores_added": len(run.get("stores_added") or []),
        "baseline_rows": run.get("baseline_rows", 0),
        "throttle_events": (run.get("edge") or {}).get("throttle_events", 0),
        "duration_min": round((run.get("duration_s") or 0) / 60, 1),
        "status": run.get("status"),
        # Resting stores (D-056), named on the README like every listed store.
        "resting": [
            {
                "store_id": r["store_id"],
                "until": parse_iso(r["until"]).strftime("%-d %b %Y") if r.get("until") else "",
            }
            for r in run.get("stores_resting") or []
        ],
    }


def collect(
    data: Path, stores_path: Path, now: datetime | None = None, public_path: Path | None = None
) -> Facts:
    now = now or datetime.now(UTC)
    display = load_display(stores_path)
    stores = display.stores
    by_id = {s.id: s for s in stores}
    runs = read_runs(data)
    good = [r for r in runs if r["status"] in GOOD]
    run = good[-1] if good else None
    facts = Facts(now=now, stores=stores, status=build_status(runs, now), run=run, display=display)
    # Rows of monitored stores only: a retired store's rows leave the snapshot in its
    # first run after the retirement (history.merge), and are not live prices before.
    rows = [
        r
        for r in _snapshot(data / "latest" / "snapshot.csv")
        if display.store(r["store_id"]) is not None
    ]
    facts.snapshot_rows = len(rows)
    facts.categories = dict(Counter(s.category for s in stores))
    if rows:
        facts.in_stock_share = sum(r["available"] == "true" for r in rows) / len(rows)
        facts.discounted_share = sum(
            bool(r["compare_at_cents"]) and int(r["compare_at_cents"]) > int(r["price_cents"])
            for r in rows
        ) / len(rows)
    # The sample shows rows "from the run of <date>": only rows of stores that run
    # updated (D-065), never prices it kept from an earlier run.
    fresh = published_ids(run) if run else None
    facts.sample = _pick_sample(
        [r for r in rows if fresh is None or r["store_id"] in fresh], by_id, display
    )
    if run:
        counts = published_counts(run)
        facts.stores_published = int(counts["stores_published"])
        facts.stores_covered = int(run.get("stores_total") or 0)
        split = rows_split({**run, "rows_live": facts.snapshot_rows})
        facts.rows_published = split["rows_published"]
        facts.rows_carried = split["rows_carried"]
        facts.changes, facts.change_counts, facts.changes_left_out = _changes(data, run, display)
        events = run.get("events") or {}
        facts.first_run = bool(events) and {k for k, v in events.items() if v} <= {"new"}
        facts.quality = _quality(run, {r["store_id"] for r in rows})
        for r in facts.quality["resting"]:
            r["name"] = display.name(r["store_id"])
    return facts
