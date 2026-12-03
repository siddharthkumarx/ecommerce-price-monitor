"""Batch guard: decide whether a run's data is trustworthy enough to publish.

A held run keeps the last good data live (docs/architecture.md, "Validation and
batch guard"; docs/decisions.md D-006, D-008). Every hold reason has a stable
``key``. Only a rows-drop hold that repeats for the same reason, with the same lower
count, in the next run is accepted as a real change (a store's catalog really
shrank, D-056) and noted in the run record; every other hold repeats until the
cause is fixed (D-041).
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from pricemon.models import VariantRow

RUN_ROWS_DROP = 0.20
STORE_ROWS_DROP = 0.50
STORE_ROWS_MIN = 20
SUSPICIOUS_LOW = 0.2
SUSPICIOUS_HIGH = 5.0
RUN_SUSPICIOUS_SHARE = 0.05
STORE_SUSPICIOUS_SHARE = 0.20
STORE_SUSPICIOUS_MIN = 10
MASS_CHANGE_SHARE = 0.90
RUN_MATCHED_MIN = 200
REJECT_SHARE = 0.02


@dataclass(frozen=True)
class PrevVersion:
    """The fields of a previous open version the guard needs."""

    price_cents: int
    compare_at_cents: int | None = None

    @property
    def discounted(self) -> bool:
        return self.compare_at_cents is not None and self.compare_at_cents > self.price_cents


@dataclass(frozen=True)
class Hold:
    key: str
    message: str
    # Rows-drop holds: the row counts before and now (D-056).
    rows_before: int | None = None
    rows_now: int | None = None

    def to_json(self) -> dict[str, object]:
        out: dict[str, object] = {"key": self.key, "message": self.message}
        if self.rows_before is not None:
            out["rows_before"], out["rows_now"] = self.rows_before, self.rows_now
        return out


@dataclass
class StoreGuardStats:
    rows_before: int
    rows_now: int
    matched: int = 0
    price_changed: int = 0
    unexplained: int = 0
    suspicious: int = 0


@dataclass
class GuardResult:
    holds: list[Hold] = field(default_factory=list)
    stores: dict[str, StoreGuardStats] = field(default_factory=dict)
    matched: int = 0
    price_changed: int = 0
    unexplained: int = 0
    suspicious: int = 0

    @property
    def held(self) -> bool:
        return bool(self.holds)

    @property
    def keys(self) -> list[str]:
        return sorted(h.key for h in self.holds)


def _suspicious(old: int, new: int) -> bool:
    ratio = new / old
    return ratio < SUSPICIOUS_LOW or ratio > SUSPICIOUS_HIGH


def check_batch(
    current: Mapping[str, list[VariantRow]],
    previous: Mapping[str, Mapping[int, PrevVersion]],
    rejected: Mapping[str, int],
    non_usd: Mapping[str, list[str]],
) -> GuardResult:
    """Compare complete store fetches with the last good open versions.

    ``current``: rows per store for stores fetched completely in this run.
    ``previous``: last good open versions per store, keyed by variant id.
    ``rejected``: rows rejected by validation per store.
    ``non_usd``: currencies other than USD seen in a store's currency proof.
    """
    result = GuardResult()
    for store_id, currencies in sorted(non_usd.items()):
        result.holds.append(
            Hold(f"currency:{store_id}", f"{store_id}: currency proof shows {currencies}")
        )

    before_total = now_total = 0
    for store_id, rows in sorted(current.items()):
        prev = previous.get(store_id, {})
        stats = StoreGuardStats(rows_before=len(prev), rows_now=len(rows))
        result.stores[store_id] = stats
        before_total += len(prev)
        now_total += len(rows)

        n_rejected = rejected.get(store_id, 0)
        seen = len(rows) + n_rejected
        if seen and n_rejected / seen > REJECT_SHARE:
            result.holds.append(
                Hold(
                    f"rejects:{store_id}",
                    f"{store_id}: validation rejected {n_rejected} of {seen} rows",
                )
            )

        if stats.rows_before >= STORE_ROWS_MIN and stats.rows_now < stats.rows_before * (
            1 - STORE_ROWS_DROP
        ):
            result.holds.append(
                Hold(
                    f"rows_drop:{store_id}",
                    f"{store_id}: rows fell from {stats.rows_before} to {stats.rows_now}",
                    stats.rows_before,
                    stats.rows_now,
                )
            )

        for row in rows:
            old = prev.get(row.variant_id)
            if old is None:
                continue
            stats.matched += 1
            if row.price_cents != old.price_cents:
                stats.price_changed += 1
                # A sale sets a compare-at price (and its end removes it): explained.
                if not (row.discounted or old.discounted):
                    stats.unexplained += 1
                if _suspicious(old.price_cents, row.price_cents):
                    stats.suspicious += 1
        result.matched += stats.matched
        result.price_changed += stats.price_changed
        result.unexplained += stats.unexplained
        result.suspicious += stats.suspicious
        if (
            stats.matched >= STORE_SUSPICIOUS_MIN
            and stats.suspicious / stats.matched > STORE_SUSPICIOUS_SHARE
        ):
            result.holds.append(
                Hold(
                    f"suspicious:{store_id}",
                    f"{store_id}: {stats.suspicious} of {stats.matched} prices moved below "
                    f"{SUSPICIOUS_LOW}x or above {SUSPICIOUS_HIGH}x",
                )
            )

    if before_total and now_total < before_total * (1 - RUN_ROWS_DROP):
        result.holds.append(
            Hold(
                "rows_drop:run",
                f"run rows fell from {before_total} to {now_total}",
                before_total,
                now_total,
            )
        )
    if result.matched >= RUN_MATCHED_MIN:
        if result.suspicious / result.matched > RUN_SUSPICIOUS_SHARE:
            result.holds.append(
                Hold(
                    "suspicious:run",
                    f"{result.suspicious} of {result.matched} matched prices moved by a "
                    "suspicious factor",
                )
            )
        if result.unexplained / result.matched > MASS_CHANGE_SHARE:
            result.holds.append(
                Hold(
                    "mass_change:run",
                    f"{result.unexplained} of {result.matched} matched prices changed "
                    "without a compare-at price",
                )
            )
    return result


# Hold keys a repeat may accept: a store or the run really shrank (D-041). A
# currency, suspicious-price, reject or mass-change hold is never accepted by
# repeating: CAD prices on two days in a row are still not US dollars.
REPEATABLE_PREFIX = "rows_drop:"


def accept_repeat(
    current_keys: list[str], previous_status: str | None, previous_keys: list[str]
) -> bool:
    """A rows-drop hold is accepted when the previous run was held for the same (or
    wider) reasons; any other hold key is never accepted (D-041)."""
    return (
        bool(current_keys)
        and all(k.startswith(REPEATABLE_PREFIX) for k in current_keys)
        and previous_status == "held"
        and set(current_keys) <= set(previous_keys)
    )


# "The same lower count" (D-056): equal within 10 %, at least 1 row, so a catalog
# that shrank from 61 to 12 and then to 11 is one shrink, not two glitches.
SAME_COUNT_SHARE = 0.10
_FELL = re.compile(r"rows fell from (\d+) to (\d+)")


def _rows_now(hold: Mapping[str, object]) -> int | None:
    value = hold.get("rows_now")
    if isinstance(value, int):
        return value
    found = _FELL.search(str(hold.get("message") or ""))  # records before D-056
    return int(found.group(2)) if found else None


def same_shrink(current: list[Hold], previous_holds: Sequence[Mapping[str, object]]) -> bool:
    """Every rows-drop hold of this run repeats one of the previous run with the same
    lower count. A one-off drop, or a drop to another count, is not a shrink."""
    before = {str(h.get("key")): _rows_now(h) for h in previous_holds}
    for hold in current:
        if hold.rows_now is None:
            return False
        prev = before.get(hold.key)
        if prev is None:
            return False
        if abs(hold.rows_now - prev) > max(1.0, SAME_COUNT_SHARE * prev):
            return False
    return bool(current)


def shrink_note(hold: Hold) -> str:
    """The plain note an accepted shrink leaves in the run record."""
    name = hold.key.removeprefix(REPEATABLE_PREFIX)
    if name == "run":
        return f"run: catalogs shrank from {hold.rows_before} to {hold.rows_now} rows"
    return f"{name}: catalog shrank from {hold.rows_before} to {hold.rows_now}"
