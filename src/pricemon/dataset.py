"""The monthly dataset release for Hugging Face and Kaggle, built from committed data.

    python -m pricemon.dataset [--month YYYY-MM] [--out work/dataset]
    python dataset/export.py ...            (the same command)

One release covers everything up to the end of one finished UTC month (default: the
last finished month):

* ``changes-YYYY-MM.csv`` / ``.parquet``: every change event of that month, one file
  per month from the first run on (``data/changes/``), so each release holds the full
  history and the files of past months never change.
* ``snapshot.csv`` / ``.parquet``: every product option live at the end of the month,
  the committed ``data/latest/snapshot.csv`` of the last commit of the month (git).
* ``stores.csv`` / ``.parquet``: the stores, listed, benched and retired, with their
  category.
* ``data_dictionary.csv``, ``LICENSE`` (CC BY-NC 4.0, the licence of ``data/``) and
  ``release.json`` (month, coverage, row counts, SHA-256 of every file).

Content policy, as for ``data/``: a fixed list of columns (prices, sale prices, stock,
product names and ids, never images or descriptions); change events of a store that
is neither listed nor retired stop the build; snapshot rows of such a store (taken
out of the data, or renamed under a number, after the month ended) are left out.

The output folder holds ``huggingface/`` (the files plus the dataset card
``README.md``) and ``kaggle/`` (the same files plus ``dataset-metadata.json``), ready
for ``.github/workflows/dataset.yml`` to upload. Nothing here uploads anything.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import shutil
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import duckdb
import yaml
from jinja2 import Environment, FileSystemLoader, StrictUndefined

from pricemon import HOME, NAME
from pricemon.lineup import lineup_path, load_lineup
from pricemon.moved import moved_ids
from pricemon.releases import EVENT_COLUMNS, SNAPSHOT_COLUMNS, git_month_snapshot
from pricemon.stores import category_title, load_retired, load_stores

ROOT = Path(__file__).resolve().parents[2]
TEMPLATES = ROOT / "dataset"

EVENTS = (
    "price_down",
    "price_up",
    "discount_start",
    "discount_end",
    "out_of_stock",
    "back_in_stock",
    "new",
    "removed",
)
STORE_COLUMNS = {
    "store_id": "VARCHAR",
    "store_name": "VARCHAR",
    "category": "VARCHAR",
    "category_title": "VARCHAR",
    "status": "VARCHAR",
    "retired_on": "DATE",
    "website": "VARCHAR",
}

# One data dictionary for every surface: data_dictionary.csv, the dataset card and
# the Kaggle column schema. (field, type, Kaggle type, meaning)
Field = tuple[str, str, str, str]
DICTIONARY: dict[str, list[Field]] = {
    "changes": [
        ("observed_at", "UTC timestamp", "datetime", "Start of the run that saw the change"),
        ("store_id", "text", "string", "Store id (see the stores table)"),
        ("product_id", "integer", "integer", "The store's product id"),
        ("variant_id", "integer", "integer", "The store's id for this product option"),
        (
            "handle",
            "text",
            "string",
            "Last part of the product address (website/products/handle); empty for a "
            "store shown under a number",
        ),
        ("product_title", "text", "string", "Product name as shown by the store"),
        (
            "variant_title",
            "text",
            "string",
            "Option name (Default Title when the product has one option)",
        ),
        ("event", "text", "string", "One of: " + ", ".join(EVENTS)),
        ("old_price_cents", "integer or empty", "integer", "Price before, US cents"),
        ("new_price_cents", "integer or empty", "integer", "Price after, US cents"),
        ("old_compare_at_cents", "integer or empty", "integer", '"Was" price before, US cents'),
        ("new_compare_at_cents", "integer or empty", "integer", '"Was" price after, US cents'),
        (
            "price_change_pct",
            "number or empty",
            "numeric",
            "Price change in percent, for price_down and price_up",
        ),
    ],
    "snapshot": [
        ("store_id", "text", "string", "Store id (see the stores table)"),
        ("product_id", "integer", "integer", "The store's product id"),
        ("variant_id", "integer", "integer", "The store's id for this product option"),
        (
            "handle",
            "text",
            "string",
            "Last part of the product address (website/products/handle); empty for a "
            "store shown under a number",
        ),
        ("product_title", "text", "string", "Product name as shown by the store"),
        (
            "variant_title",
            "text",
            "string",
            "Option name (Default Title when the product has one option)",
        ),
        ("price_cents", "integer", "integer", "Price in US cents"),
        (
            "compare_at_cents",
            "integer or empty",
            "integer",
            'The store\'s "was" (compare-at) price in US cents, when it gives one; on sale '
            "only when above the price (a value equal to the price is not a sale)",
        ),
        ("available", "true/false", "boolean", "In stock"),
        (
            "valid_from",
            "UTC timestamp",
            "datetime",
            'Start of the run that first saw this price, "was" price and stock state',
        ),
    ],
    "stores": [
        ("store_id", "text", "string", "Store id, as used in the other tables"),
        ("store_name", "text", "string", 'Store name ("Store #N" when shown under a number)'),
        ("category", "text", "string", "Category id"),
        ("category_title", "text", "string", "Category name"),
        (
            "status",
            "text",
            "string",
            "active (monitored daily), moved (moved to another address: not read until its "
            "new address is checked), benched (taken off the daily list after two missed "
            "runs; it comes back after clean trial reads) or retired (no longer read)",
        ),
        ("retired_on", "date or empty", "datetime", "Day the store was retired"),
        ("website", "text", "url", "Store website; empty for retired stores"),
    ],
}
TABLE_TEXT = {
    "changes": "Every price, sale and stock change, one row per change, one file per month",
    "snapshot": "Every product option live at the end of the release month",
    "stores": "The stores in the data: name, category, active, moved, benched or retired",
}
SIZE_BUCKETS = [
    (1_000, "n<1K"),
    (10_000, "1K<n<10K"),
    (100_000, "10K<n<100K"),
    (1_000_000, "100K<n<1M"),
    (10_000_000, "1M<n<10M"),
    (100_000_000, "10M<n<100M"),
]
REPO_ID = re.compile(r"[A-Za-z0-9][\w.-]*/[\w.-]+")
KAGGLE_ID = re.compile(r"[a-z0-9][a-z0-9-]*/[a-z0-9][a-z0-9-]{2,49}")


class ExportError(ValueError):
    """The committed data breaks a rule of the release; nothing is published."""


@dataclass(frozen=True)
class Release:
    month: str
    out: Path
    manifest: dict[str, Any]

    @property
    def huggingface(self) -> Path:
        return self.out / "huggingface"

    @property
    def kaggle(self) -> Path:
        return self.out / "kaggle"


def last_finished_month(today: date) -> str:
    first = today.replace(day=1)
    return f"{first.year - (first.month == 1)}-{(first.month - 2) % 12 + 1:02d}"


def next_month_start(month: str) -> date:
    y, m = (int(x) for x in month.split("-"))
    return date(y + (m == 12), m % 12 + 1, 1)


def size_category(rows: int) -> str:
    return next((label for limit, label in SIZE_BUCKETS if rows < limit), "n>100M")


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _check_header(path: Path, columns: dict[str, str]) -> None:
    with path.open(encoding="utf-8", newline="") as f:
        header = next(csv.reader(f), [])
    if header != list(columns):
        raise ExportError(f"{path}: columns {header} are not {list(columns)}")


def _read(con: duckdb.DuckDBPyConnection, paths: list[Path], columns: dict[str, str]) -> str:
    """A temp table of ``paths`` with typed columns; returns its name."""
    for p in paths:
        _check_header(p, columns)
    cols = "{" + ", ".join(f"'{k}': '{v}'" for k, v in columns.items()) + "}"
    name = f"t{len(con.sql('SHOW TABLES').fetchall())}"
    # Column types come from the constants above; paths are bound as a parameter.
    con.execute(
        f"CREATE TEMP TABLE {name} AS SELECT * FROM read_csv(?, header = true, "  # noqa: S608
        f"columns = {cols})",
        [[str(p) for p in paths]],
    )
    return name


def _write(
    con: duckdb.DuckDBPyConnection,
    table: str,
    columns: dict[str, str],
    order: str,
    out: Path,
    stem: str,
) -> tuple[Path, Path]:
    """``table`` as ``stem.parquet`` (typed) and ``stem.csv`` (ISO UTC times)."""
    out.mkdir(parents=True, exist_ok=True)
    select = ", ".join(columns)
    as_text = ", ".join(
        f"strftime({c}, '%Y-%m-%dT%H:%M:%SZ') AS {c}" if t == "TIMESTAMPTZ" else c
        for c, t in columns.items()
    )
    parquet, csv_path = out / f"{stem}.parquet", out / f"{stem}.csv"
    pq, cv = (str(p).replace("'", "''") for p in (parquet, csv_path))
    # Table and column names are this module's constants, never input.
    con.execute(
        f"COPY (SELECT {select} FROM {table} ORDER BY {order}) TO '{pq}' "  # noqa: S608
        "(FORMAT parquet, COMPRESSION zstd)"
    )
    con.execute(
        f"COPY (SELECT {as_text} FROM {table} ORDER BY {order}) TO '{cv}' "  # noqa: S608
        "(FORMAT csv, HEADER true)"
    )
    return parquet, csv_path


def _count(con: duckdb.DuckDBPyConnection, sql: str) -> int:
    row = con.execute(sql).fetchone()
    return int(row[0]) if row else 0


def _check_changes(con: duckdb.DuckDBPyConnection, table: str, known: set[str]) -> None:
    rows = con.execute(f"SELECT DISTINCT store_id FROM {table}").fetchall()  # noqa: S608
    ids = {str(r[0]) for r in rows}
    unknown = sorted(ids - known)
    if unknown:
        raise ExportError(f"change events of stores neither listed nor retired: {unknown}")
    events = ", ".join(f"'{e}'" for e in EVENTS)
    bad = _count(
        con,
        f"SELECT count(*) FROM {table} WHERE event IS NULL OR event NOT IN ({events}) "  # noqa: S608
        "OR observed_at IS NULL OR variant_id IS NULL",
    )
    if bad:
        raise ExportError(f"{bad} change events without a known event, time or variant")


def _clean_snapshot(con: duckdb.DuckDBPyConnection, table: str, known: set[str]) -> int:
    """Leave out rows of stores no longer listed or retired; check the rest. Returns
    the number of rows left out."""
    con.execute("CREATE OR REPLACE TEMP TABLE known_stores (store_id VARCHAR)")
    if known:
        con.executemany("INSERT INTO known_stores VALUES (?)", [[k] for k in sorted(known)])
    gone = "store_id NOT IN (SELECT store_id FROM known_stores)"
    dropped = _count(con, f"SELECT count(*) FROM {table} WHERE {gone}")  # noqa: S608
    con.execute(f"DELETE FROM {table} WHERE {gone}")  # noqa: S608
    dup = _count(
        con,
        f"SELECT count(*) FROM (SELECT store_id, variant_id FROM {table} "  # noqa: S608
        "GROUP BY ALL HAVING count(*) > 1)",
    )
    if dup:
        raise ExportError(f"{dup} product options appear twice in the month-end snapshot")
    bad = _count(
        con,
        f"SELECT count(*) FROM {table} WHERE price_cents IS NULL OR price_cents <= 0 "  # noqa: S608
        "OR (compare_at_cents IS NOT NULL AND compare_at_cents < price_cents) "
        "OR available IS NULL OR valid_from IS NULL",
    )
    if bad:
        raise ExportError(f"{bad} snapshot rows break the row rules (price, sale price, stock)")
    return dropped


def _stores(stores_yml: Path, today: date | None = None) -> list[dict[str, Any]]:
    # A moved store's history stays in the release; it is not counted as monitored
    # until its new address is set by hand (D-082).
    moved = moved_ids(stores_yml)
    rows: list[dict[str, Any]] = [
        {
            "store_id": s.id,
            "store_name": s.name,
            "category": s.category,
            "category_title": category_title(s.category),
            "status": "moved" if s.id in moved else "active",
            "retired_on": None,
            "website": s.base_url,
        }
        # The list of the release's own day: a store that joined before it is listed.
        for s in load_stores(stores_yml, on=today)
    ]
    rows += [
        {
            "store_id": r.id,
            "store_name": r.name,
            "category": r.category,
            "category_title": category_title(r.category),
            "status": "retired",
            "retired_on": r.retired_on.isoformat(),
            "website": None,
        }
        for r in load_retired(stores_yml)
    ]
    # A store the two-miss rule took off the daily list (D-084 Part B) is neither listed
    # nor retired: its history stays in the release, as a moved store's does (INC-023).
    known = {str(r["store_id"]) for r in rows}
    for b in load_lineup(lineup_path(stores_yml)).get("benched") or []:
        if str(b["id"]) in known:
            continue
        category = str(b.get("category") or "")
        rows.append(
            {
                "store_id": str(b["id"]),
                "store_name": str(b.get("name") or b["id"]),
                "category": category,
                "category_title": category_title(category),
                "status": "benched",
                "retired_on": None,
                "website": f"https://{b['host']}" if b.get("host") else None,
            }
        )
    return sorted(rows, key=lambda r: str(r["store_id"]))


def _snapshot_time(data: Path, end: date) -> str | None:
    """Finish time of the last published (ok or partial) run that started before
    ``end``: the time of the month-end snapshot."""
    path = data / "runs.jsonl"
    if not path.exists():
        return None
    cutoff = f"{end.isoformat()}T00:00:00Z"
    best: str | None = None
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        run = json.loads(line)
        started = str(run.get("started_at") or "")
        if run.get("status") in ("ok", "partial") and started and started < cutoff:
            finished = str(run.get("finished_at") or started)
            best = max(best or finished, finished)
    return best


def _long_date(day: str) -> str:
    d = date.fromisoformat(day[:10])
    return f"{d.day} {d:%B %Y}"


def _card_context(
    month: str,
    manifest: dict[str, Any],
    stores: list[dict[str, Any]],
    public: dict[str, Any],
) -> dict[str, Any]:
    active = [s for s in stores if s["status"] == "active"]
    by_cat = Counter(str(s["category_title"]) for s in active)
    y, m = (int(x) for x in month.split("-"))
    repo = f"https://github.com/{public['repo']}"
    return {
        "m": manifest,
        "month_title": f"{date(y, m, 1):%B %Y}",
        "first_day": _long_date(manifest["coverage"]["first_observed_at"]),
        "last_day": _long_date(manifest["coverage"]["last_observed_at"]),
        "snapshot_day": _long_date(manifest["snapshot"]["as_of"] or manifest["coverage"]["end"]),
        "categories": sorted(by_cat.items()),
        "stores_active": len(active),
        "stores_retired": sum(1 for s in stores if s["status"] == "retired"),
        "dictionary": DICTIONARY,
        "table_text": TABLE_TEXT,
        "repo": repo,
        "repo_name": public["repo"],
        "insights": public["insights"],
        "dashboard": public["dashboard"],
        "name": NAME,
        "home": HOME,
        "company": public["company"],
        "company_site": public["company_site"],
        "contact": public["contact"],
        "email": public["email"],
        "author": f"{public['owner']}, Founder, {public['company']}",
        "owner": public["owner"],
        "hf_repo": public["huggingface_dataset"],
        "kaggle_id": public["kaggle_dataset"],
        "year": y,
    }


def _render(ctx: dict[str, Any], site: str) -> str:
    env = Environment(
        loader=FileSystemLoader(TEMPLATES),
        undefined=StrictUndefined,
        keep_trailing_newline=True,
        trim_blocks=True,
        lstrip_blocks=True,
        autoescape=False,  # noqa: S701 - Markdown, not HTML
    )
    return env.get_template("card.md.j2").render(**ctx, site=site)


def huggingface_card(ctx: dict[str, Any]) -> str:
    """The Hugging Face dataset card: YAML metadata, then the shared description."""
    m = ctx["m"]
    meta = {
        "pretty_name": NAME,
        "license": "cc-by-nc-4.0",
        "language": ["en"],
        "tags": [
            "e-commerce",
            "prices",
            "pricing",
            "retail",
            "shopify",
            "time-series",
            "tabular",
            "steadydata",
        ],
        "task_categories": ["time-series-forecasting", "tabular-regression"],
        "size_categories": [size_category(m["rows"]["changes"] + m["rows"]["snapshot"])],
        "annotations_creators": ["no-annotation"],
        "source_datasets": ["original"],
        "configs": [
            {
                "config_name": "changes",
                "data_files": [{"split": "train", "path": "changes-*.parquet"}],
                "default": True,
            },
            {
                "config_name": "snapshot",
                "data_files": [{"split": "train", "path": "snapshot.parquet"}],
            },
            {"config_name": "stores", "data_files": [{"split": "train", "path": "stores.parquet"}]},
        ],
    }
    front = yaml.safe_dump(meta, sort_keys=False, allow_unicode=True)
    return f"---\n{front}---\n\n{_render(ctx, 'huggingface')}"


def kaggle_metadata(ctx: dict[str, Any], files: list[str]) -> dict[str, Any]:
    """``dataset-metadata.json`` for the Kaggle CLI (title 6-50, subtitle 20-80)."""

    def schema(table: str) -> dict[str, Any]:
        return {
            "fields": [{"name": n, "description": d, "type": k} for n, _, k, d in DICTIONARY[table]]
        }

    resources: list[dict[str, Any]] = []
    for name in files:
        table = "changes" if name.startswith("changes-") else Path(name).stem
        if table not in DICTIONARY:
            continue
        resources.append({"path": name, "description": TABLE_TEXT[table], "schema": schema(table)})
    stores = ctx["stores_active"]
    return {
        "title": "US Online Store Prices, Daily (SteadyData)",
        "subtitle": f"Daily prices, sales and stock of {stores} US online stores",
        "id": ctx["kaggle_id"],
        "licenses": [{"name": "CC-BY-NC-4.0"}],
        "keywords": [
            "business",
            "retail and shopping",
            "e-commerce services",
            "time series analysis",
            "tabular",
        ],
        "description": _render(ctx, "kaggle"),
        "resources": resources,
    }


def _link(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        dst.unlink()
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


def load_public(path: Path) -> dict[str, Any]:
    public = dict(yaml.safe_load(path.read_text(encoding="utf-8")) or {})
    hf, kg = str(public.get("huggingface_dataset", "")), str(public.get("kaggle_dataset", ""))
    if not REPO_ID.fullmatch(hf):
        raise ExportError(f"huggingface_dataset in {path} is not <owner>/<name>: {hf!r}")
    if not KAGGLE_ID.fullmatch(kg):
        raise ExportError(f"kaggle_dataset in {path} is not <owner>/<slug>: {kg!r}")
    if not str(public.get("insights", "")).startswith("https://"):
        raise ExportError(f"insights in {path} must be an https link")
    return public


def build(
    month: str,
    out: Path,
    data: Path = ROOT / "data",
    stores_yml: Path = ROOT / "config" / "stores.yml",
    public_path: Path = ROOT / "config" / "public.yml",
    month_snapshot: Callable[[str, Path], Path | None] = git_month_snapshot,
    today: date | None = None,
) -> Release:
    """Build the release of ``month`` (YYYY-MM, finished) into ``out``."""
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", month):
        raise ExportError(f"month must be YYYY-MM: {month!r}")
    today = today or datetime.now(UTC).date()
    if month >= f"{today:%Y-%m}":
        raise ExportError(f"{month} is not over yet (today is {today.isoformat()})")
    public = load_public(public_path)
    end = next_month_start(month)
    stores = _stores(stores_yml, today)
    known = {str(s["store_id"]) for s in stores}

    days: dict[str, list[Path]] = {}
    for path in sorted((data / "changes").glob("*/*.csv")):
        day = date.fromisoformat(path.stem)
        if day < end:
            days.setdefault(f"{day:%Y-%m}", []).append(path)
    if month not in days:
        raise ExportError(f"no change log for {month} in {data / 'changes'}")

    if out.exists():
        shutil.rmtree(out)
    files_dir = out / "files"
    con = duckdb.connect()
    con.execute("SET TimeZone = 'UTC'")
    files: list[Path] = []
    rows_changes = 0
    first_seen: str | None = None
    last_seen: str | None = None
    for mm, paths in sorted(days.items()):
        table = _read(con, paths, EVENT_COLUMNS)
        _check_changes(con, table, known)
        rows_changes += _count(con, f"SELECT count(*) FROM {table}")  # noqa: S608
        lo, hi = con.execute(
            f"SELECT strftime(min(observed_at), '%Y-%m-%dT%H:%M:%SZ'), "  # noqa: S608
            f"strftime(max(observed_at), '%Y-%m-%dT%H:%M:%SZ') FROM {table}"
        ).fetchone() or (None, None)
        first_seen = first_seen or lo
        last_seen = hi or last_seen
        files += _write(
            con,
            table,
            EVENT_COLUMNS,
            "observed_at, store_id, variant_id, event",
            files_dir,
            f"changes-{mm}",
        )

    if first_seen is None or last_seen is None or not last_seen.startswith(month):
        raise ExportError(f"no change events in {month}")
    source = month_snapshot(month, out / "src")
    if source is None:
        raise ExportError(f"no committed snapshot before the end of {month}")
    snap = _read(con, [source], SNAPSHOT_COLUMNS)
    dropped = _clean_snapshot(con, snap, known)
    rows_snapshot = _count(con, f"SELECT count(*) FROM {snap}")  # noqa: S608
    files += _write(con, snap, SNAPSHOT_COLUMNS, "store_id, variant_id", files_dir, "snapshot")
    if (out / "src").exists():
        shutil.rmtree(out / "src")

    stores_csv = out / "stores-src.csv"
    with stores_csv.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(STORE_COLUMNS))
        w.writeheader()
        w.writerows(stores)
    st = _read(con, [stores_csv], STORE_COLUMNS)
    files += _write(con, st, STORE_COLUMNS, "store_id", files_dir, "stores")
    stores_csv.unlink()

    dictionary = files_dir / "data_dictionary.csv"
    with dictionary.open("w", encoding="utf-8", newline="") as f:
        w2 = csv.writer(f)
        w2.writerow(["table", "field", "type", "meaning"])
        for table_name, fields in DICTIONARY.items():
            for name, kind, _, meaning in fields:
                w2.writerow([table_name, name, kind, meaning])
    shutil.copyfile(data / "LICENSE", files_dir / "LICENSE")
    files += [dictionary, files_dir / "LICENSE"]

    manifest: dict[str, Any] = {
        "release": month,
        "built_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "licence": "CC BY-NC 4.0",
        "source": f"https://github.com/{public['repo']}",
        "coverage": {
            "first_observed_at": first_seen,
            "last_observed_at": last_seen,
            "end": end.isoformat(),
        },
        "snapshot": {"as_of": _snapshot_time(data, end), "rows_left_out": dropped},
        "rows": {"changes": rows_changes, "snapshot": rows_snapshot, "stores": len(stores)},
        "files": {
            p.name: {"bytes": p.stat().st_size, "sha256": _sha256(p)}
            for p in sorted(files, key=lambda p: p.name)
        },
    }
    (files_dir / "release.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    names = sorted(p.name for p in files_dir.iterdir())

    ctx = _card_context(month, manifest, stores, public)
    release = Release(month, out, manifest)
    for name in names:
        _link(files_dir / name, release.huggingface / name)
        _link(files_dir / name, release.kaggle / name)
    shutil.rmtree(files_dir)
    (release.huggingface / "README.md").write_text(huggingface_card(ctx), encoding="utf-8")
    (release.kaggle / "dataset-metadata.json").write_text(
        json.dumps(kaggle_metadata(ctx, names), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return release


def main(
    argv: list[str] | None = None,
    month_snapshot: Callable[[str, Path], Path | None] = git_month_snapshot,
) -> int:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--month", default="", help="YYYY-MM; empty = the last finished month")
    p.add_argument("--today", type=date.fromisoformat, help="UTC date (default: now)")
    p.add_argument("--data", type=Path, default=ROOT / "data")
    p.add_argument("--stores", type=Path, default=ROOT / "config" / "stores.yml")
    p.add_argument("--public", type=Path, default=ROOT / "config" / "public.yml")
    p.add_argument("--out", type=Path, default=ROOT / "work" / "dataset")
    p.add_argument("--github-output", type=Path, help="append key=value lines for the workflow")
    a = p.parse_args(argv)
    today = a.today or datetime.now(UTC).date()
    month = a.month.strip() or last_finished_month(today)
    try:
        release = build(
            month, a.out / month, a.data, a.stores, a.public, month_snapshot, today=today
        )
    except ExportError as e:
        print(f"dataset release {month} not built: {e}")
        return 1
    m = release.manifest
    print(
        f"dataset release {month}: {m['rows']['changes']:,} change events, "
        f"{m['rows']['snapshot']:,} snapshot rows ({m['snapshot']['rows_left_out']} left out), "
        f"{m['rows']['stores']} stores -> {release.out}"
    )
    if a.github_output:
        public = load_public(a.public)
        with a.github_output.open("a", encoding="utf-8") as f:
            f.write(f"month={month}\n")
            f.write(f"huggingface_dir={release.huggingface}\n")
            f.write(f"kaggle_dir={release.kaggle}\n")
            f.write(f"huggingface_repo={public['huggingface_dataset']}\n")
            f.write(f"kaggle_dataset={public['kaggle_dataset']}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
