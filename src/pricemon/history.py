"""SCD2 price history with DuckDB.

State between runs is the set of **open versions** (``valid_to IS NULL``),
committed as ``data/latest/snapshot.csv``. Each run:

1. loads the snapshot into DuckDB (``prev``) and the run's observations (``obs``);
2. full-outer-joins them for the stores fetched completely in this run;
3. keeps unchanged versions (titles refreshed in place), closes changed and
   removed versions at the run time, opens versions for changed and new variants;
4. carries over the open versions of every store not fetched completely, except
   retired stores (``config/retired.yml``): their open versions are closed at the
   run time without change events, so a retired store never shows as sold out or
   removed (D-031);
5. writes the new snapshot. The change events are the history (``data/changes``);
   GitHub Releases mirror them as immutable per-day Parquet files (D-047,
   ``pricemon.releases``).

Tracked attributes: ``price_cents``, ``compare_at_cents``, ``available``.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import duckdb
import pyarrow as pa

from pricemon.changes import ChangeEvent, Ident, State, diff
from pricemon.models import VariantRow

VERSION_SCHEMA = pa.schema(
    [
        ("store_id", pa.string()),
        ("product_id", pa.int64()),
        ("variant_id", pa.int64()),
        ("handle", pa.string()),
        ("product_title", pa.string()),
        ("variant_title", pa.string()),
        ("price_cents", pa.int64()),
        ("compare_at_cents", pa.int64()),
        ("available", pa.bool_()),
        ("valid_from", pa.timestamp("us", tz="UTC")),
        ("valid_to", pa.timestamp("us", tz="UTC")),
    ]
)
SNAPSHOT_COLUMNS = [f.name for f in VERSION_SCHEMA if f.name != "valid_to"]

# SQL is built only from these constants; values and paths go in as parameters.
_PREV_DDL = """
CREATE OR REPLACE TABLE prev (
    store_id VARCHAR, product_id BIGINT, variant_id BIGINT, handle VARCHAR,
    product_title VARCHAR, variant_title VARCHAR, price_cents BIGINT,
    compare_at_cents BIGINT, available BOOLEAN, valid_from TIMESTAMPTZ,
    valid_to TIMESTAMPTZ
)
"""
_PREV_LOAD = """
INSERT INTO prev
SELECT *, NULL::TIMESTAMPTZ FROM read_csv(?, header = true, columns = {
    'store_id': 'VARCHAR', 'product_id': 'BIGINT', 'variant_id': 'BIGINT',
    'handle': 'VARCHAR', 'product_title': 'VARCHAR', 'variant_title': 'VARCHAR',
    'price_cents': 'BIGINT', 'compare_at_cents': 'BIGINT', 'available': 'BOOLEAN',
    'valid_from': 'TIMESTAMPTZ'
})
"""
_CARRIED = """
SELECT store_id, product_id, variant_id, handle, product_title, variant_title,
       price_cents, compare_at_cents, available, epoch_us(valid_from)
FROM prev WHERE store_id NOT IN (SELECT store_id FROM complete)
  AND store_id NOT IN (SELECT store_id FROM retired)
"""
_RETIRED = """
SELECT store_id, product_id, variant_id, handle, product_title, variant_title,
       price_cents, compare_at_cents, available, epoch_us(valid_from)
FROM prev WHERE store_id IN (SELECT store_id FROM retired)
  AND store_id NOT IN (SELECT store_id FROM complete)
"""
_CARRIED_COLUMNS = [c for c in SNAPSHOT_COLUMNS if c != "valid_from"]
_SNAPSHOT_SELECT = """
SELECT store_id, product_id, variant_id, handle, product_title, variant_title,
       price_cents, compare_at_cents, available,
       strftime(valid_from, '%Y-%m-%dT%H:%M:%SZ') AS valid_from
FROM open_arrow
ORDER BY store_id, product_id, variant_id, valid_from
"""


EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


def from_epoch_us(value: int) -> datetime:
    """DuckDB TIMESTAMPTZ as epoch microseconds to an aware UTC datetime (no pytz needed)."""
    return EPOCH + timedelta(microseconds=int(value))


@dataclass(frozen=True)
class Version:
    store_id: str
    product_id: int
    variant_id: int
    handle: str
    product_title: str
    variant_title: str
    price_cents: int
    compare_at_cents: int | None
    available: bool
    valid_from: datetime
    valid_to: datetime | None = None

    @property
    def state(self) -> State:
        return State(self.price_cents, self.compare_at_cents, self.available)


@dataclass
class MergeResult:
    open_versions: list[Version]
    closed_versions: list[Version]
    events: list[ChangeEvent] = field(default_factory=list)
    # Open versions of retired stores closed in this run (no events).
    retired_closed: int = 0


def connect() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(":memory:")
    con.execute("SET TimeZone = 'UTC'")
    return con


def _versions_table(versions: Iterable[Version]) -> pa.Table:
    rows = [v.__dict__ for v in versions]
    return pa.Table.from_pylist(rows, schema=VERSION_SCHEMA)


def load_snapshot(con: duckdb.DuckDBPyConnection, path: Path | None) -> None:
    """Create table ``prev`` from the committed snapshot (empty when there is none)."""
    con.execute(_PREV_DDL)
    if path is not None and path.exists():
        con.execute(_PREV_LOAD, [str(path)])


def previous_versions(
    con: duckdb.DuckDBPyConnection,
) -> dict[str, dict[int, tuple[int, int | None]]]:
    """``{store_id: {variant_id: (price_cents, compare_at_cents)}}`` of the open versions."""
    out: dict[str, dict[int, tuple[int, int | None]]] = {}
    rows = con.execute(
        "SELECT store_id, variant_id, price_cents, compare_at_cents FROM prev"
    ).fetchall()
    for store_id, variant_id, price, compare in rows:
        out.setdefault(store_id, {})[int(variant_id)] = (
            int(price),
            None if compare is None else int(compare),
        )
    return out


def prev_products(con: duckdb.DuckDBPyConnection) -> list[tuple[str, int, str, str]]:
    """``(store_id, product_id, handle, product_title)`` of every product in ``prev``."""
    rows = con.execute(
        "SELECT DISTINCT store_id, product_id, handle, product_title FROM prev"
    ).fetchall()
    return [(str(s), int(p), str(h or ""), str(t or "")) for s, p, h, t in rows]


_PREV_ALL = """
SELECT store_id, product_id, variant_id, handle, product_title, variant_title,
       price_cents, compare_at_cents, available, epoch_us(valid_from)
FROM prev ORDER BY store_id, product_id, variant_id
"""


def prev_rows(con: duckdb.DuckDBPyConnection) -> list[Version]:
    """Every open version in ``prev``, as loaded (for a rewrite by hand)."""
    out: list[Version] = []
    for values in con.execute(_PREV_ALL).fetchall():
        r = dict(zip(_CARRIED_COLUMNS, values[:-1], strict=True))
        out.append(Version(**r, valid_from=from_epoch_us(values[-1])))
    return out


def drop_products(con: duckdb.DuckDBPyConnection, keys: Iterable[tuple[str, int]]) -> int:
    """Take products out of ``prev`` before the merge, so their rows leave the live data
    without change events (trade-only products, D-083). Returns the rows taken out."""
    keys = sorted(set(keys))
    if not keys:
        return 0
    before = int(con.execute("SELECT count(*) FROM prev").fetchone()[0])  # type: ignore[index]
    con.executemany(
        "DELETE FROM prev WHERE store_id = ? AND product_id = ?", [list(k) for k in keys]
    )
    after = int(con.execute("SELECT count(*) FROM prev").fetchone()[0])  # type: ignore[index]
    return before - after


def _obs_table(rows: Iterable[VariantRow]) -> pa.Table:
    data = [
        {
            "store_id": r.store_id,
            "product_id": r.product_id,
            "variant_id": r.variant_id,
            "handle": r.handle,
            "product_title": r.product_title,
            "variant_title": r.variant_title,
            "price_cents": r.price_cents,
            "compare_at_cents": r.compare_at_cents,
            "available": r.available,
        }
        for r in rows
    ]
    schema = pa.schema([f for f in VERSION_SCHEMA if f.name not in ("valid_from", "valid_to")])
    return pa.Table.from_pylist(data, schema=schema)


def _version(row: dict[str, Any], prefix: str, valid_from: datetime) -> Version:
    return Version(
        store_id=row["store_id"],
        product_id=int(row[f"{prefix}product_id"]),
        variant_id=int(row["variant_id"]),
        handle=row[f"{prefix}handle"],
        product_title=row[f"{prefix}product_title"],
        variant_title=row[f"{prefix}variant_title"],
        price_cents=int(row[f"{prefix}price_cents"]),
        compare_at_cents=(
            None
            if row[f"{prefix}compare_at_cents"] is None
            else int(row[f"{prefix}compare_at_cents"])
        ),
        available=bool(row[f"{prefix}available"]),
        valid_from=valid_from,
    )


def other_product(old: Version, new: Version) -> bool:
    """Whether a variant id names another product than it did (INC-020): another product
    id under another handle and another title. One of the three alone changes when a
    product is renamed, listed under a second handle or given a new id, and it stays the
    same product then."""
    return (
        old.product_id != new.product_id
        and old.handle != new.handle
        and old.product_title != new.product_title
    )


def _ident(v: Version) -> Ident:
    return Ident(v.store_id, v.product_id, v.variant_id, v.handle, v.product_title, v.variant_title)


def merge(
    con: duckdb.DuckDBPyConnection,
    rows: Iterable[VariantRow],
    complete_stores: set[str],
    run_at: datetime,
    retired: set[str] | frozenset[str] = frozenset(),
    keep: Collection[tuple[str, int]] = (),
) -> MergeResult:
    """SCD2 merge of the run's observations into ``prev``. See module docstring.

    ``keep``: (store id, variant id) of options a complete store still lists but gave no
    row for today (no price that can be read, INC-021): their open version stays as it
    is, with no event."""
    obs = _obs_table(rows)
    con.register("obs_arrow", obs)
    con.execute("CREATE OR REPLACE TABLE obs AS SELECT * FROM obs_arrow")
    con.unregister("obs_arrow")
    con.execute("CREATE OR REPLACE TABLE complete (store_id VARCHAR)")
    if complete_stores:
        con.executemany("INSERT INTO complete VALUES (?)", [[s] for s in sorted(complete_stores)])
    con.execute("CREATE OR REPLACE TABLE retired (store_id VARCHAR)")
    if retired:
        con.executemany("INSERT INTO retired VALUES (?)", [[s] for s in sorted(retired)])

    cur = con.execute(
        """
        SELECT
            coalesce(p.store_id, o.store_id) AS store_id,
            coalesce(p.variant_id, o.variant_id) AS variant_id,
            p.store_id IS NOT NULL AS has_prev,
            o.store_id IS NOT NULL AS has_obs,
            p.product_id AS p_product_id, p.handle AS p_handle,
            p.product_title AS p_product_title, p.variant_title AS p_variant_title,
            p.price_cents AS p_price_cents, p.compare_at_cents AS p_compare_at_cents,
            p.available AS p_available, epoch_us(p.valid_from) AS p_valid_from_us,
            o.product_id AS o_product_id, o.handle AS o_handle,
            o.product_title AS o_product_title, o.variant_title AS o_variant_title,
            o.price_cents AS o_price_cents, o.compare_at_cents AS o_compare_at_cents,
            o.available AS o_available
        FROM (SELECT * FROM prev WHERE store_id IN (SELECT store_id FROM complete)) AS p
        FULL OUTER JOIN obs AS o
            ON p.store_id = o.store_id AND p.variant_id = o.variant_id
        ORDER BY 1, 2
        """
    )
    names = [d[0] for d in cur.description]
    open_versions: list[Version] = []
    closed: list[Version] = []
    events: list[ChangeEvent] = []
    for values in cur.fetchall():
        row = dict(zip(names, values, strict=True))
        old = (
            _version(row, "p_", from_epoch_us(row["p_valid_from_us"])) if row["has_prev"] else None
        )
        new = _version(row, "o_", run_at) if row["has_obs"] else None
        if old is not None and new is None and (old.store_id, old.variant_id) in keep:
            open_versions.append(old)
            continue
        if old is not None and new is not None and other_product(old, new):
            # The variant id names another product today (INC-020): the old product's
            # option left and the new one's arrived. No price, sale or stock change is
            # read between two products.
            events += diff(_ident(old), old.state, None, run_at)
            events += diff(_ident(new), None, new.state, run_at)
            closed.append(replace(old, valid_to=run_at))
            open_versions.append(new)
            continue
        ident_src = new or old
        assert ident_src is not None
        events += diff(
            _ident(ident_src), old.state if old else None, new.state if new else None, run_at
        )
        if old is not None and new is not None and old.state == new.state:
            # Unchanged: keep the version, refresh identifying text in place.
            open_versions.append(replace(new, valid_from=old.valid_from))
            continue
        if old is not None:
            closed.append(replace(old, valid_to=run_at))
        if new is not None:
            open_versions.append(new)

    for values in con.execute(_CARRIED).fetchall():
        r = dict(zip(_CARRIED_COLUMNS, values[:-1], strict=True))
        open_versions.append(Version(**r, valid_from=from_epoch_us(values[-1])))
    retired_closed = 0
    for values in con.execute(_RETIRED).fetchall():
        r = dict(zip(_CARRIED_COLUMNS, values[:-1], strict=True))
        closed.append(Version(**r, valid_from=from_epoch_us(values[-1]), valid_to=run_at))
        retired_closed += 1
    open_versions.sort(key=lambda v: (v.store_id, v.product_id, v.variant_id))
    return MergeResult(
        open_versions=open_versions,
        closed_versions=closed,
        events=events,
        retired_closed=retired_closed,
    )


def write_snapshot(con: duckdb.DuckDBPyConnection, versions: list[Version], path: Path) -> None:
    """Write open versions as a deterministic CSV (sorted, UTC ISO timestamps)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    con.register("open_arrow", _versions_table(versions))
    try:
        con.sql(_SNAPSHOT_SELECT).write_csv(str(path), header=True)
    finally:
        con.unregister("open_arrow")
