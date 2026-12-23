"""Batch guard: decide whether a run's data is trustworthy enough to publish.

A held run keeps the last good data live (docs/architecture.md, "Validation and
batch guard"; docs/decisions.md D-006, D-008). Every hold reason has a stable
``key``. Only a rows-drop or rows-rise hold that repeats for the same reason, with
the same count, or an identity hold that repeats with the same new catalog, in the
next run is accepted as a real change (a store's catalog really shrank, grew or was
rebuilt, D-056, D-067) and noted in the run record; every other hold repeats until
the cause is fixed (D-041).

A rows-rise hold is different (D-084): a repeat at the same count is not enough. The
rise publishes when it is backed: the next run reads the same new variant ids again
(the held run keeps a sample of them) and its second-source check (product ``.js``)
matched a product that holds one of the new ids, with US dollars proven. A rise the
second source does not back keeps holding; it is noted as ``rows_rise_confirmed``.

Per-store holds (D-062): a hold about one store (``currency:<id>``, ``rejects:<id>``,
``rows_drop:<id>``, ``rows_rise:<id>``, ``identity:<id>``, ``suspicious:<id>``) holds
that store only; it keeps its last good rows and the other stores publish. The same-shop
and whole-catalog checks (D-067): a store's row count moving by more than 20 % either
way, or its variant ids overlapping the last good ones by less than half (another shop
on the same address, or a rebuilt catalog), holds it until the next run sees the same
catalog again. The run-wide checks (``*:run``) look at the stores
that would publish, and still hold the whole run: a price move or row drop across
them, non-USD prices on ``CURRENCY_RUN_STORES`` stores or more (the runner's location,
D-006), or store holds on more than ``STORE_HOLDS_RUN_SHARE`` of the stores read (a
cause unlikely to be one store's).

A run-wide check holds the stores it points to, not the run (D-087): the stores whose
own figures fail it (their non-USD pages or US dollars not proven today, their own
rows drop, suspicious share or unexplained share over the run-wide limit, their store
holds) keep their last good rows, and the stores that passed every check publish. The
stores that publish then pass every run-wide check themselves, at the same limits. The
whole run stops only for a proven run-wide fault: a run-wide check, or the store holds
together, pointing to more than ``RUN_FAULT_SHARE`` of the stores read (the parser or
the currency check failing across most stores).
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from pricemon.models import VariantRow

RUN_ROWS_DROP = 0.20
# A store's row count moving by more than this share, down or up, holds that store
# (D-067; a drop over 50 % before it). Repeated at the same count it is accepted.
STORE_ROWS_DROP = 0.20
STORE_ROWS_RISE = 0.20
STORE_ROWS_MIN = 20
# Same shop (D-067): the share of the smaller catalog's variant ids found in the other
# (the last good one or this run's). Under this share the store is held: a store that
# only shrank or grew keeps its old ids, another shop or a rebuilt catalog does not.
IDENTITY_MIN_SHARE = 0.50
# The lowest variant ids of the catalog read, kept in an identity hold: the next run
# accepts the change only when it reads the same new catalog (the same lowest ids).
IDENTITY_SAMPLE = 25
# The lowest new variant ids of a catalog that rose, kept in its rows-rise hold: the
# next run backs the rise only when it reads all of them again (D-084). Ids only.
RISE_SAMPLE = 25
SUSPICIOUS_LOW = 0.2
SUSPICIOUS_HIGH = 5.0
RUN_SUSPICIOUS_SHARE = 0.05
STORE_SUSPICIOUS_SHARE = 0.20
STORE_SUSPICIOUS_MIN = 10
# A store with fewer matched prices than that is held when more than this share of them
# moved by such a factor (INC-026): all the prices of a small store times or divided by
# 100 were published before, because no check counted under 10 prices. Two or more such
# rows also hold it under the share of the larger stores: three of seven prices times 100
# were published (INC-031). One wild row of several is still the store's statement.
SMALL_SUSPICIOUS_SHARE = 0.5
SMALL_SUSPICIOUS_ROWS = 2
MASS_CHANGE_SHARE = 0.90
RUN_MATCHED_MIN = 200
REJECT_SHARE = 0.02
# Non-USD prices on this many stores in one run hold the run (D-006, D-062).
CURRENCY_RUN_STORES = 2
# Store holds on more than this share of the stores read hold the run (D-062).
STORE_HOLDS_RUN_SHARE = 0.20
STORE_HOLDS_RUN_MIN = 3
# A run-wide check stops the whole run only when it points to more than this share of
# the stores read (D-087); below it, those stores keep their last good rows.
RUN_FAULT_SHARE = 0.50
RUN_SUFFIX = ":run"


@dataclass(frozen=True)
class PrevVersion:
    """The fields of a previous open version the guard needs."""

    price_cents: int
    compare_at_cents: int | None = None

    @property
    def discounted(self) -> bool:
        return self.compare_at_cents is not None and self.compare_at_cents > self.price_cents


def _sale_explains(old: PrevVersion, row: VariantRow) -> bool:
    """Whether a sale explains a price change: it sets a compare-at price, and its end
    removes it. A row on sale before and after whose "was" price moved as well is not
    explained by its sale: its list price changed, as when every amount of a catalog is
    converted to another currency (storm-1223, D-092)."""
    if not (row.discounted or old.discounted):
        return False
    return not (row.discounted and old.discounted and row.compare_at_cents != old.compare_at_cents)


@dataclass(frozen=True)
class Hold:
    key: str
    message: str
    # Rows-drop and rows-rise holds: the row counts before and now (D-056, D-067).
    rows_before: int | None = None
    rows_now: int | None = None
    # Identity holds: the lowest variant ids of the catalog read (D-067).
    ids_sample: tuple[int, ...] | None = None
    # Rows-rise holds: the lowest new variant ids and how many are new (D-084).
    new_ids: tuple[int, ...] | None = None
    new_count: int | None = None

    def to_json(self) -> dict[str, object]:
        out: dict[str, object] = {"key": self.key, "message": self.message}
        if self.rows_before is not None:
            out["rows_before"], out["rows_now"] = self.rows_before, self.rows_now
        if self.ids_sample is not None:
            out["ids_sample"] = list(self.ids_sample)
        if self.new_ids is not None:
            out["new_ids"], out["new_count"] = list(self.new_ids), self.new_count
        return out


@dataclass
class StoreGuardStats:
    rows_before: int
    rows_now: int
    matched: int = 0
    price_changed: int = 0
    unexplained: int = 0
    suspicious: int = 0


def hold_store(key: str) -> str | None:
    """The store a hold key is about; None for a run-wide key."""
    if key.endswith(RUN_SUFFIX):
        return None
    return key.split(":", 1)[1] if ":" in key else None


@dataclass
class GuardResult:
    # Every hold found, store and run-wide (the run record's ``guard.holds``).
    holds: list[Hold] = field(default_factory=list)
    # Store rows-drop holds accepted as a real shrink (they repeat with the same lower
    # count, D-056): that store publishes, with a note.
    accepted: list[Hold] = field(default_factory=list)
    # Rows rises backed by the same new ids and a second-source match (D-084): the run
    # record's ``rows_rise_confirmed``.
    rise_confirmed: list[dict[str, object]] = field(default_factory=list)
    stores: dict[str, StoreGuardStats] = field(default_factory=dict)
    # Stores a run-wide check points to (D-087), with why: they keep their last good
    # rows like a store hold; the run still publishes the stores that passed.
    contained: dict[str, list[str]] = field(default_factory=dict)
    # Each run-wide hold that held no whole run, and the stores it pointed to (D-087).
    contained_by: dict[str, list[str]] = field(default_factory=dict)
    # The run-wide holds that are a proven run-wide fault (D-087): they hold the run.
    faults: list[Hold] = field(default_factory=list)
    # The stores read (complete or showing a non-USD page): the base of the shares.
    read: int = 0
    matched: int = 0
    price_changed: int = 0
    unexplained: int = 0
    suspicious: int = 0

    @property
    def held(self) -> bool:
        """Whether any hold was found (a store's or the run's)."""
        return bool(self.holds)

    @property
    def keys(self) -> list[str]:
        return sorted(h.key for h in self.holds)

    @property
    def run_holds(self) -> list[Hold]:
        return [h for h in self.holds if hold_store(h.key) is None]

    @property
    def own_held(self) -> dict[str, list[str]]:
        """Stores held this run by their own checks (not accepted), with the messages."""
        accepted = {h.key for h in self.accepted}
        out: dict[str, list[str]] = {}
        for h in self.holds:
            store = hold_store(h.key)
            if store is not None and h.key not in accepted:
                out.setdefault(store, []).append(h.message)
        return out

    @property
    def held_stores(self) -> dict[str, list[str]]:
        """Stores held this run (not accepted), with their hold messages: by their own
        checks, or pointed to by a run-wide check that held no whole run (D-087)."""
        out = self.own_held
        for store, why in self.contained.items():
            out.setdefault(store, []).extend(why)
        return out


def _suspicious(old: int, new: int) -> bool:
    ratio = new / old
    return ratio < SUSPICIOUS_LOW or ratio > SUSPICIOUS_HIGH


def check_batch(
    current: Mapping[str, list[VariantRow]],
    previous: Mapping[str, Mapping[int, PrevVersion]],
    rejected: Mapping[str, int],
    non_usd: Mapping[str, list[str]],
    previous_holds: Sequence[Mapping[str, object]] = (),
    witnessed: Mapping[str, set[int]] | None = None,
    proven_today: set[str] | None = None,
) -> GuardResult:
    """Compare complete store fetches with the last good open versions.

    ``current``: rows per store for stores fetched completely in this run.
    ``previous``: last good open versions per store, keyed by variant id.
    ``rejected``: rows rejected by validation per store.
    ``non_usd``: currencies other than USD seen in a store's currency proof.
    ``previous_holds``: the holds of the previous run record (per-store acceptance of
    a repeated shrink, D-056).
    ``witnessed``: per store, the product ids whose ``.js`` was read and matched today,
    for stores whose US-dollar prices are proven for this run (D-084).
    ``proven_today``: the stores whose US dollars a product page of this run proved;
    None when not known (then only the non-USD stores are pointed to by ``currency:run``).
    """
    result = GuardResult(read=len(set(current) | set(non_usd)))
    for store_id, currencies in sorted(non_usd.items()):
        result.holds.append(
            Hold(f"currency:{store_id}", f"{store_id}: currency proof shows {currencies}")
        )
    if len(non_usd) >= CURRENCY_RUN_STORES:
        result.holds.append(
            Hold(
                "currency:run",
                f"{len(non_usd)} stores show non-USD prices: the runner's location or a "
                "shared setting, not one store",
            )
        )

    for store_id, rows in sorted(current.items()):
        prev = previous.get(store_id, {})
        stats = StoreGuardStats(rows_before=len(prev), rows_now=len(rows))
        result.stores[store_id] = stats

        n_rejected = rejected.get(store_id, 0)
        seen = len(rows) + n_rejected
        if seen and n_rejected / seen > REJECT_SHARE:
            result.holds.append(
                Hold(
                    f"rejects:{store_id}",
                    f"{store_id}: validation rejected {n_rejected} of {seen} rows",
                )
            )

        # A store under 20 rows is not held for a smaller catalog (a few products are a
        # large share of it), but no store's rows all go at one read: an empty catalog is
        # held at any size, and is never accepted (INC-031, R-15).
        emptied = bool(stats.rows_before) and not stats.rows_now
        if emptied or (
            stats.rows_before >= STORE_ROWS_MIN
            and stats.rows_now < stats.rows_before * (1 - STORE_ROWS_DROP)
        ):
            result.holds.append(
                Hold(
                    f"rows_drop:{store_id}",
                    f"{store_id}: rows fell from {stats.rows_before} to {stats.rows_now}",
                    stats.rows_before,
                    stats.rows_now,
                )
            )
        if stats.rows_before >= STORE_ROWS_MIN and stats.rows_now > stats.rows_before * (
            1 + STORE_ROWS_RISE
        ):
            new = sorted({r.variant_id for r in rows} - set(prev))
            result.holds.append(
                Hold(
                    f"rows_rise:{store_id}",
                    f"{store_id}: rows rose from {stats.rows_before} to {stats.rows_now}",
                    stats.rows_before,
                    stats.rows_now,
                    new_ids=tuple(new[:RISE_SAMPLE]),
                    new_count=len(new),
                )
            )
        identity = _identity_hold(store_id, set(prev), {r.variant_id for r in rows})
        if identity is not None:
            result.holds.append(identity)

        for row in rows:
            old = prev.get(row.variant_id)
            if old is None:
                continue
            stats.matched += 1
            if row.price_cents != old.price_cents:
                stats.price_changed += 1
                if not _sale_explains(old, row):
                    stats.unexplained += 1
                if _suspicious(old.price_cents, row.price_cents):
                    stats.suspicious += 1
        result.matched += stats.matched
        result.price_changed += stats.price_changed
        result.unexplained += stats.unexplained
        result.suspicious += stats.suspicious
        share = stats.suspicious / stats.matched if stats.matched else 0.0
        if share > STORE_SUSPICIOUS_SHARE and (
            stats.matched >= STORE_SUSPICIOUS_MIN
            or stats.suspicious >= SMALL_SUSPICIOUS_ROWS
            or share > SMALL_SUSPICIOUS_SHARE
        ):
            result.holds.append(
                Hold(
                    f"suspicious:{store_id}",
                    f"{store_id}: {stats.suspicious} of {stats.matched} prices moved below "
                    f"{SUSPICIOUS_LOW}x or above {SUSPICIOUS_HIGH}x",
                )
            )

    result.accepted, result.rise_confirmed = accepted_holds(
        result.holds, previous_holds, current, previous, witnessed or {}
    )
    held = set(result.own_held)
    if len(held) >= STORE_HOLDS_RUN_MIN and len(held) > STORE_HOLDS_RUN_SHARE * len(current):
        result.holds.append(
            Hold(
                "store_holds:run",
                f"{len(held)} of {len(current)} stores read were held by a check: a cause "
                "unlikely to be one store's",
            )
        )
    _check_run(result, {s: st for s, st in result.stores.items() if s not in held})
    _contain(result, set(non_usd), proven_today)
    return result


def _points_to(
    hold: Hold, result: GuardResult, held: set[str], non_usd: set[str], proven: set[str] | None
) -> dict[str, str]:
    """The stores a run-wide hold points to, with why (D-087): the stores whose own
    figures fail it. Stores already held by their own checks are left out (they are
    held anyway), except for ``store_holds:run``, which is about them."""
    kind = hold.key.split(":", 1)[0]
    out: dict[str, str] = {}
    if kind == "store_holds":
        return dict.fromkeys(sorted(held), hold.message)
    if kind == "currency":
        for sid in sorted(non_usd):
            out[sid] = hold.message
        if proven is not None:
            for sid in sorted(set(result.stores) - proven - held - non_usd):
                out[sid] = f"{sid}: US dollars not proven by this run while {hold.message}"
        return out
    for sid, st in sorted(result.stores.items()):
        if sid in held:
            continue
        if (
            kind == "rows_drop"
            and st.rows_before
            and st.rows_now < st.rows_before * (1 - RUN_ROWS_DROP)
        ):
            out[sid] = (
                f"{sid}: rows fell from {st.rows_before} to {st.rows_now}, part of a run-wide "
                "rows drop"
            )
        elif (
            kind == "suspicious"
            and st.matched
            and st.suspicious / st.matched > RUN_SUSPICIOUS_SHARE
        ):
            out[sid] = (
                f"{sid}: {st.suspicious} of {st.matched} prices moved by a suspicious factor, "
                "part of a run-wide check"
            )
        elif (
            kind == "mass_change" and st.matched and st.unexplained / st.matched > MASS_CHANGE_SHARE
        ):
            out[sid] = (
                f"{sid}: {st.unexplained} of {st.matched} prices changed without a compare-at "
                "price, part of a run-wide check"
            )
    return out


def _contain(result: GuardResult, non_usd: set[str], proven: set[str] | None) -> None:
    """Each run-wide hold holds the stores it points to; it holds the whole run only
    for a proven run-wide fault: more than ``RUN_FAULT_SHARE`` of the stores read
    pointed to by one check, or held by any check together (D-087). The stores left
    to publish are checked again with every run-wide check, at the same limits; one
    that still fails there makes the hold a fault."""
    run_holds = result.run_holds
    if not run_holds:
        return
    read = max(result.read, 1)
    own = set(result.own_held)
    pointed: dict[str, list[str]] = {}
    by: dict[str, list[str]] = {}
    for hold in run_holds:
        stores = _points_to(hold, result, own, non_usd, proven)
        by[hold.key] = sorted(stores)
        # The currency check fails on the stores showing non-USD pages; a store whose
        # dollars were not proven today is held, but is not a failure of the check.
        failing = len(non_usd) if hold.key.startswith("currency:") else len(stores)
        if failing > RUN_FAULT_SHARE * read:
            result.faults.append(hold)
        for sid, why in stores.items():
            if sid not in own:
                pointed.setdefault(sid, []).append(why)
    if not result.faults:
        if len(own | set(pointed)) > RUN_FAULT_SHARE * read:
            result.faults = list(run_holds)
        else:
            rest = GuardResult()
            left = own | set(pointed)
            _check_run(rest, {s: st for s, st in result.stores.items() if s not in left})
            if rest.holds:
                result.faults = list(run_holds)
    if result.faults:
        return
    result.contained = pointed
    result.contained_by = by


def contained_notes(result: GuardResult) -> list[str]:
    """The run log's notes for run-wide holds that held only the stores they point to
    (D-087)."""
    messages = {h.key: h.message for h in result.run_holds}
    return [
        f"run-wide check {key} ({messages[key]}): the {len(stores)} stores it points to kept "
        "their last good data; the stores that passed every check were published (D-087)"
        for key, stores in sorted(result.contained_by.items())
    ]


def _identity_hold(store_id: str, before: set[int], now: set[int]) -> Hold | None:
    """An identity hold when under half of the smaller catalog's variant ids are in the
    other (D-067): a store that only shrank or grew keeps its ids. A store under 20 rows
    is held only when not one id of its last good catalog is left (INC-031): half of a
    small catalog changes on an ordinary day; all of it at once is another shop at the
    address or a rebuilt catalog, and like every identity hold it is accepted when the
    next run reads the same new catalog."""
    if not before or not now:
        return None
    smaller = min(len(before), len(now))
    kept = len(before & now)
    if kept >= IDENTITY_MIN_SHARE * smaller or (kept and len(before) < STORE_ROWS_MIN):
        return None
    return Hold(
        f"identity:{store_id}",
        f"{store_id}: only {kept} of {smaller} variant ids match the last good catalog "
        f"({kept / smaller:.0%}): another shop at this address, or a rebuilt catalog",
        len(before),
        len(now),
        tuple(sorted(now)[:IDENTITY_SAMPLE]),
    )


def _check_run(result: GuardResult, stores: Mapping[str, StoreGuardStats]) -> None:
    """The run-wide checks, over the stores that would publish (D-062)."""
    before = sum(s.rows_before for s in stores.values())
    now = sum(s.rows_now for s in stores.values())
    matched = sum(s.matched for s in stores.values())
    suspicious = sum(s.suspicious for s in stores.values())
    unexplained = sum(s.unexplained for s in stores.values())
    if before and now < before * (1 - RUN_ROWS_DROP):
        result.holds.append(
            Hold("rows_drop:run", f"run rows fell from {before} to {now}", before, now)
        )
    if matched >= RUN_MATCHED_MIN:
        if suspicious / matched > RUN_SUSPICIOUS_SHARE:
            result.holds.append(
                Hold(
                    "suspicious:run",
                    f"{suspicious} of {matched} matched prices moved by a suspicious factor",
                )
            )
        if unexplained / matched > MASS_CHANGE_SHARE:
            result.holds.append(
                Hold(
                    "mass_change:run",
                    f"{unexplained} of {matched} matched prices changed without a compare-at price",
                )
            )


# Hold keys a repeat may accept: a store or the run really shrank (D-041). A
# currency, suspicious-price, reject or mass-change hold is never accepted by
# repeating: CAD prices on two days in a row are still not US dollars.
REPEATABLE_PREFIX = "rows_drop:"
# Store holds a repeat may accept (D-056, D-067): the store's catalog really shrank,
# grew, or was rebuilt, and the next run read the same catalog again.
STORE_REPEATABLE = ("rows_drop:", "rows_rise:", "identity:")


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
    """Every hold of this run repeats one of the previous run: a rows drop or rise with
    the same count, an identity hold with the same new catalog (at least half of the
    same lowest variant ids, D-067). A one-off change, or a move to another count or
    catalog, is not accepted."""
    before = {str(h.get("key")): h for h in previous_holds}
    for hold in current:
        prev = before.get(hold.key)
        if prev is None or hold.rows_now is None:
            return False
        if hold.rows_now == 0:
            return False  # an empty catalog is never accepted, repeated or not (R-15)
        if hold.ids_sample is not None:
            sample = prev.get("ids_sample")
            if not isinstance(sample, list) or not hold.ids_sample:
                return False
            shared = len(set(hold.ids_sample) & {int(x) for x in sample})
            if shared < IDENTITY_MIN_SHARE * len(hold.ids_sample):
                return False
            continue
        prev_now = _rows_now(prev)
        if prev_now is None:
            return False
        if abs(hold.rows_now - prev_now) > max(1.0, SAME_COUNT_SHARE * prev_now):
            return False
    return bool(current)


def rise_backed(
    hold: Hold,
    previous_holds: Sequence[Mapping[str, object]],
    rows: Sequence[VariantRow],
    prev: Mapping[int, object],
    witnessed: set[int],
) -> dict[str, object] | None:
    """Whether a rows rise is backed (D-084), and how: the previous run held the same
    store for a rise and kept its new variant ids; every one of them is read again now;
    and today's ``.js`` check matched a product holding one of today's new ids, with US
    dollars proven (``witnessed``). None when it is not backed: the store keeps holding.
    The count may differ from the held run's (a store adding products every day is
    still backed); an empty catalog never is."""
    if not hold.key.startswith("rows_rise:") or not hold.rows_now:
        return None
    prev_hold = next((h for h in previous_holds if str(h.get("key")) == hold.key), None)
    sample = (prev_hold or {}).get("new_ids")
    if not isinstance(sample, list) or not sample:
        return None
    now_ids = {r.variant_id for r in rows}
    if not {int(x) for x in sample} <= now_ids:
        return None
    new_products = {r.product_id for r in rows if r.variant_id not in prev}
    checked = sorted(witnessed & new_products)
    if not checked:
        return None
    return {
        "store_id": hold.key.split(":", 1)[1],
        "rows_before": hold.rows_before,
        "rows_now": hold.rows_now,
        "new_ids_seen_again": len(sample),
        "second_source_product": checked[0],
    }


def accepted_holds(
    holds: list[Hold],
    previous_holds: Sequence[Mapping[str, object]],
    current: Mapping[str, Sequence[VariantRow]],
    previous: Mapping[str, Mapping[int, object]],
    witnessed: Mapping[str, set[int]],
) -> tuple[list[Hold], list[dict[str, object]]]:
    """Store holds accepted this run, and the rises among them that were backed. A store
    publishes when every hold it has is accepted: a rows drop or a new catalog that
    repeats the previous run's (``same_shrink``, D-056, D-067), a rows rise that is
    backed (``rise_backed``, D-084)."""
    by_store: dict[str, list[Hold]] = {}
    for h in holds:
        store = hold_store(h.key)
        if store is not None:
            by_store.setdefault(store, []).append(h)
    out: list[Hold] = []
    confirmed: list[dict[str, object]] = []
    for store, store_holds in sorted(by_store.items()):
        if not all(h.key.startswith(STORE_REPEATABLE) for h in store_holds):
            continue
        backed: list[dict[str, object]] = []
        ok = True
        for h in store_holds:
            if h.key.startswith("rows_rise:"):
                how = rise_backed(
                    h,
                    previous_holds,
                    current.get(store, []),
                    previous.get(store, {}),
                    witnessed.get(store, set()),
                )
                ok = how is not None
                if how is not None:
                    backed.append(how)
            else:
                ok = same_shrink([h], previous_holds)
            if not ok:
                break
        if ok:
            out += store_holds
            confirmed += backed
    return out, confirmed


def shrink_note(hold: Hold) -> str:
    """The plain note an accepted shrink, growth or new catalog leaves in the run
    record."""
    kind, name = hold.key.split(":", 1)
    if name == "run":
        return f"run: catalogs shrank from {hold.rows_before} to {hold.rows_now} rows"
    if kind == "rows_rise":
        return (
            f"{name}: catalog grew from {hold.rows_before} to {hold.rows_now}, backed by the "
            "same new variant ids two runs in a row and a second-source match on a new product"
        )
    if kind == "identity":
        return (
            f"{name}: a new catalog of {hold.rows_now} rows (variant ids changed), the "
            "same two runs in a row"
        )
    return f"{name}: catalog shrank from {hold.rows_before} to {hold.rows_now}"
