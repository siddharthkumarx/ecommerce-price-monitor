"""Grade review of 9 Dec 2026 (docs/reviews/2026-12-09-grade.md), run reliability.

G-01: one malformed product must fail one store, never a shard or the run.
"""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from pricemon.alert import needs_alert, render
from pricemon.fetch import UNEXPECTED, fetch_store
from pricemon.history import connect, load_snapshot, merge
from pricemon.normalize import normalize_products, slim_product
from pricemon.polite import PoliteConfig
from pricemon.run import EXIT_PARTIAL, RunConfig, process
from pricemon.witness import price_to_cents
from tests.fakes import session_for
from tests.test_fetch import DAY, SHOP, STORE, shop
from tests.test_outputs import catalog, fetched

D0 = datetime(2026, 12, 1, 6, 17, tzinfo=UTC)
Mutation = Callable[[dict[str, Any]], None]


def _variant(**fields: Any) -> Mutation:
    def apply(data: dict[str, Any]) -> None:
        data["products"][0]["variants"][0].update(fields)

    return apply


def _products(**fields: Any) -> Mutation:
    def apply(data: dict[str, Any]) -> None:
        for p in data["products"]:
            p.update(fields)

    return apply


# Values a catalog answer can hold when a store, an app or a proxy in front of it is
# broken. Each one stopped a shard or the whole run before the fix.
MALFORMED: dict[str, Mutation] = {
    "variant id is a list": _variant(id=[1]),
    "variant id is an object": _variant(id={"a": 1}),
    "variant id over 63 bits": _variant(id=10**30),
    "available is an object": _variant(available={}),
    "available is a list": _variant(available=[]),
    "price is Infinity": _variant(price="Infinity"),
    "price is 1e400": _variant(price="1e400"),
    "price has 30 digits": _variant(price="9" * 30),
    "was price is Infinity": _variant(compare_at_price="Infinity"),
    "product id is text": _products(id="abc"),
    "product id is an object": _products(id={"x": 1}),
    "product id over 63 bits": _products(id=10**30),
    "tags are numbers": _products(tags=[1, 2]),
    "variants is a number": _products(variants=5),
}


def _mutated(change: Mutation) -> Callable[[str, str], str]:
    def mutate(path: str, body: str) -> str:
        if path != "/products.json":
            return body
        data = json.loads(body)
        if data.get("products"):
            change(data)
        return json.dumps(data)

    return mutate


# The cases whose one bad row is rejected by validation while the store's other rows
# stay (the fixture shop has 5 rows).
ONE_ROW_REJECTED = {
    "variant id is a list",
    "variant id is an object",
    "variant id over 63 bits",
    "available is an object",
    "available is a list",
    "price is Infinity",
    "price is 1e400",
    "price has 30 digits",
}


@pytest.mark.parametrize("name", sorted(MALFORMED))
def test_a_malformed_catalog_never_raises(name: str) -> None:
    session, _, _ = session_for(
        shop(_mutated(MALFORMED[name])),
        base_url=STORE.base_url,
        config=PoliteConfig(delay_s=1, jitter_s=0),
    )
    out = asyncio.run(fetch_store(session, STORE, DAY))
    assert out.status in ("ok", "failed", "mismatch"), out.reason
    assert not (out.reason or "").startswith(UNEXPECTED), out.reason
    rows, stats = normalize_products(STORE.id, out.products, datetime.now(UTC))
    con = connect()
    load_snapshot(con, None)
    merge(con, rows, {STORE.id}, datetime.now(UTC))
    if name in ONE_ROW_REJECTED:
        assert (stats.rows, stats.rejected) == (4, 1), name
    if name == "was price is Infinity":
        # The row stays (D-007); the unreadable "was" price is dropped and counted.
        clean = json.loads((SHOP / "products_page1.json").read_text())["products"]
        _, base = normalize_products(STORE.id, [slim_product(p) for p in clean], datetime.now(UTC))
        assert (stats.rows, stats.rejected) == (5, 0)
        assert stats.compare_at_ignored == base.compare_at_ignored + 1


def test_a_price_that_is_not_a_finite_amount_is_no_price() -> None:
    assert price_to_cents("Infinity") is None
    assert price_to_cents("-Infinity") is None
    assert price_to_cents("NaN") is None
    assert price_to_cents("1e400") is None
    assert price_to_cents("9" * 30) is None
    assert price_to_cents({"amount": "1.00"}) is None  # type: ignore[arg-type]
    assert price_to_cents("19.99") == 1999
    assert price_to_cents(19.99) == 1999
    assert price_to_cents("0.00") == 0


def test_an_unexpected_error_fails_that_store_only(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*_: Any, **__: Any) -> dict[str, list[str]]:
        raise RuntimeError("a bug nobody thought of, with <store text>")

    monkeypatch.setattr("pricemon.fetch.screen_content", boom)
    session, _, _ = session_for(
        shop(), base_url=STORE.base_url, config=PoliteConfig(delay_s=1, jitter_s=0)
    )
    out = asyncio.run(fetch_store(session, STORE, DAY))
    assert out.status == "failed"
    # The reason names the error type and where, never the store's own text.
    assert out.reason is not None
    assert out.reason.startswith(f"{UNEXPECTED}: RuntimeError at fetch.py:")
    assert "store text" not in out.reason
    assert out.products == []


def _stores_yml(path: Path, ids: list[str]) -> Path:
    path.write_text(
        "stores:\n"
        + "".join(
            f"  - {{id: {i}, name: Store {i}, category: home, host: {i}.example, terms: no_ban}}\n"
            for i in ids
        )
    )
    return path


def test_a_store_that_breaks_validation_fails_alone_and_is_alerted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ids = [f"s{i}" for i in range(12)]
    cfg = RunConfig(stores=_stores_yml(tmp_path / "stores.yml", ids), data=tmp_path / "data")

    def poisoned(store_id: str, products: list[dict[str, Any]], at: datetime) -> Any:
        if store_id == "s3":
            raise TypeError("unhashable type: 'list'")
        return normalize_products(store_id, products, at)

    monkeypatch.setattr("pricemon.run.normalize_products", poisoned)
    code, rec = process(
        cfg, [fetched(i, catalog(3, "40.00"), D0) for i in ids], D0, time.monotonic()
    )
    assert (code, rec["status"]) == (EXIT_PARTIAL, "partial")
    assert rec["stores_ok"] == 11
    assert sorted(rec["published"]) == sorted(i for i in ids if i != "s3")
    (entry,) = rec["stores_not_updated"]
    assert entry["store_id"] == "s3"
    assert entry["reason"].startswith(f"{UNEXPECTED} while validating: TypeError")
    # 11 of 12 is over 90 %, yet the owner hears of it: it is a bug, not a bad day.
    assert needs_alert(code, rec)
    assert "s3" in render(code, rec, None)
