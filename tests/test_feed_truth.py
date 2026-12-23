"""F1 feed truth (outside check of run 20261211T061717Z, 11 Dec 2026; D-082, D-083).

An outside checker opened 30 feed rows as a shopper and found two gaps: a store that
moved to another address kept its old rows as current stock, and products sold only to
approved wholesale customers sat in the public data as public prices with stock. Store
names are kept out of this file: stores are named by category.
"""

from __future__ import annotations

import asyncio
import json
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest

from pricemon.alert import needs_alert, render
from pricemon.feed import build_feed
from pricemon.fetch import HOST_OUTSIDE_CONFIG, StoreFetch, fetch_store
from pricemon.history import Version
from pricemon.moved import (
    MOVED_FILE,
    Moved,
    answer,
    detect,
    load_moved,
    mark,
    moved_ids,
    moved_notes,
    rebuild,
    redirected,
    refresh_host,
    save_moved,
    unconfirmed,
)
from pricemon.moved import main as moved_main
from pricemon.normalize import slim_product
from pricemon.outputs import build_status, read_runs
from pricemon.polite import PoliteConfig
from pricemon.run import EXIT_HELD, EXIT_OK, RunConfig, process
from pricemon.stores import load_stores
from pricemon.trade import page_says_trade_only, product_reason, row_reason, split
from tests.fakes import session_for
from tests.test_fetch import DAY, STORE, shop
from tests.test_outputs import catalog, fetched, product

FIXTURES = Path(__file__).parent / "fixtures" / "feed_truth"
DAY0 = datetime(2026, 12, 9, 6, 17, tzinfo=UTC)


def _repo(tmp_path: Path, hosts: dict[str, str]) -> RunConfig:
    """A store list in ``config/`` and a data folder beside it, as in the repository."""
    (tmp_path / "config").mkdir(exist_ok=True)
    (tmp_path / "data").mkdir(exist_ok=True)
    _write_hosts(tmp_path, hosts)
    return RunConfig(stores=tmp_path / "config" / "stores.yml", data=tmp_path / "data")


def _write_hosts(tmp_path: Path, hosts: dict[str, str]) -> None:
    lines = ["stores:"]
    for sid, host in hosts.items():
        category = sid.removesuffix("-store").replace("-", "_")
        lines += [
            f"  - id: {sid}",
            f'    name: "{sid}"',
            f"    category: {category}",
            f"    host: {host}",
            "    terms: no_ban",
        ]
    (tmp_path / "config" / "stores.yml").write_text("\n".join(lines) + "\n")


def _fetch(sid: str, products: list[dict[str, Any]], at: datetime) -> StoreFetch:
    f = fetched(sid, products, at)
    f.host = f.served_host = f"{sid}.example"
    f.request_log = [(0.0, "robots.txt", "200"), (3.0, "products.json", "200")]
    return f


def _snapshot_rows(cfg: RunConfig) -> list[str]:
    return (cfg.data / "latest" / "snapshot.csv").read_text().splitlines()[1:]


# -- what a request shows -----------------------------------------------------------
def test_an_answer_from_another_host_is_logged_with_that_host() -> None:
    req = "https://apparel.example/products/pant.js?country=US"
    assert answer(200, req, "https://new-apparel.example/products/pant.js", "product .js") == (
        "200 via new-apparel.example"
    )
    assert answer(200, req, req, "product .js") == "200"
    # www. and the bare host are one address; D-067 still tells them apart for robots.txt.
    assert answer(200, req, "https://www.apparel.example/products/pant.js", "product .js") == (
        "200"
    )
    page = "https://apparel.example/products/pant?country=US"
    refresh = '<head><meta http-equiv="refresh" content="0; url=https://new-apparel.example/x">'
    assert answer(200, page, page, "product page", refresh) == "200 via new-apparel.example"
    assert answer(200, page, page, "product page", refresh.replace("https://new-", "/")) == "200"
    assert answer(429, req, "https://new-apparel.example/x", "product .js") == (
        "429 via new-apparel.example"
    )
    assert refresh_host("<meta name='x'>") is None
    assert redirected([(1.0, "robots.txt", "200 via other.example")]) is None
    two_pages = [[1.0, "product page", "200 via other.example"]] * 2
    assert redirected(two_pages) == ("product page", "other.example")


def test_a_block_a_stray_page_or_a_noscript_refresh_is_not_a_move() -> None:
    """Fresh review of 11 Dec: a bot wall on another host is a block (a warning, never a
    move); one product page sent to a marketplace is not the store; a refresh meant for
    browsers without scripts is not a redirect."""
    wall = answer(403, "https://a.example/products.json", "https://wall.example/c", "products.json")
    assert wall == "403 via wall.example"
    assert redirected([(1.0, "products.json", wall)]) is None
    one_page = [(1.0, "products.json", "200"), (5.0, "product page", "200 via market.example")]
    assert redirected(one_page) is None
    mixed = [(1.0, "products.json", "200 via b.example"), (4.0, "products.json", "200")]
    assert redirected(mixed) is None
    split = [(1.0, "product page", "200 via b.example"), (4.0, "product page", "200 via c.example")]
    assert redirected(split) is None
    assert redirected([(1.0, "products.json", "200 via b.example")] * 3) == (
        "products.json",
        "b.example",
    )
    noscript = (
        '<noscript><meta http-equiv="refresh" content="0; url=https://js.example/"></noscript>'
    )
    assert refresh_host(noscript) is None
    assert refresh_host(
        noscript + '<meta http-equiv="refresh" content="0; url=https://n.example">'
    ) == ("n.example")


def _moving_shop(path_part: str, to: str = "new-shop.example") -> Any:
    inner = shop()

    def moves(path: str) -> bool:
        if path_part == ".js":
            return path.startswith("/products/") and path.endswith(".js")
        return path == path_part

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "shop.example" and moves(request.url.path):
            target = request.url.copy_with(host=to)
            return httpx.Response(301, headers={"Location": str(target)})
        return inner(request)

    return handler


def _read(handler: Any) -> StoreFetch:
    session, _, _ = session_for(
        handler, base_url=STORE.base_url, config=PoliteConfig(delay_s=1, jitter_s=0)
    )
    return asyncio.run(fetch_store(session, STORE, DAY))


@pytest.mark.parametrize(
    ("path_part", "kind", "what"),
    [
        (".js", "product .js", "its product data"),
        ("/products.json", "products.json", "its catalog"),
    ],
)
def test_a_redirect_to_another_host_marks_the_store_moved(
    path_part: str, kind: str, what: str
) -> None:
    out = _read(_moving_shop(path_part))
    assert next(k for _, k, a in out.request_log if a == "200 via new-shop.example") == kind
    why = detect(out, STORE.host, set(), outside_config=HOST_OUTSIDE_CONFIG)
    assert why == f"{what} redirect to new-shop.example"


def test_a_product_page_that_sends_shoppers_elsewhere_marks_the_store_moved() -> None:
    def mutate(path: str, body: str) -> str:
        if path.startswith("/products/") and not path.endswith(".js"):
            tag = '<meta http-equiv="refresh" content="0;URL=\'https://new-shop.example/p\'">'
            return body.replace("<head>", "<head>" + tag, 1)
        return body

    out = _read(shop(mutate))
    pages = [e for e in out.request_log if e[1] == "product page"]
    assert pages
    assert all(a == "200 via new-shop.example" for _, _, a in pages)
    # One page read is not enough (it may be one product sent elsewhere); two are.
    if len(pages) == 1:
        assert detect(out, STORE.host, set(), outside_config=HOST_OUTSIDE_CONFIG) is None
        out.request_log.append(pages[0])
    why = detect(out, STORE.host, set(), outside_config=HOST_OUTSIDE_CONFIG)
    assert why == "its product pages redirect to new-shop.example"


def test_a_store_address_on_another_domain_is_moved_and_www_only_is_not() -> None:
    f = StoreFetch(store_id="apparel-store", host="apparel.example", observed_at=DAY0)
    f.status, f.reason = "failed", f"{HOST_OUTSIDE_CONFIG} (served from new.example, ...)"
    f.served_host = "new.example"
    assert detect(f, "apparel.example", set(), outside_config=HOST_OUTSIDE_CONFIG) == (
        "its address answers from new.example"
    )
    f.served_host = "www.apparel.example"  # D-067: not read, last good rows kept, no move
    assert detect(f, "apparel.example", set(), outside_config=HOST_OUTSIDE_CONFIG) is None


def test_all_held_options_gone_is_a_move_and_a_partial_change_is_not() -> None:
    held = {i * 10 for i in range(1, 31)}
    f = _fetch(
        "apparel-store",
        [product(900 + i, [(9000 + i, "5.00", None, True)]) for i in range(30)],
        DAY0,
    )
    assert detect(f, "apparel-store.example", held, outside_config=HOST_OUTSIDE_CONFIG) == (
        "none of the 30 options the data held are in its catalog"
    )
    f.products = catalog(1) + f.products  # one option still there: the guard decides
    assert detect(f, "apparel-store.example", held, outside_config=HOST_OUTSIDE_CONFIG) is None
    small = {10, 20}  # under 20 options: too small to call a move
    f.products = f.products[1:]
    assert detect(f, "apparel-store.example", small, outside_config=HOST_OUTSIDE_CONFIG) is None


# -- the daily run -----------------------------------------------------------------
def _go(
    cfg: RunConfig, day: int, stores: dict[str, list[dict[str, Any]]], **logs: list[Any]
) -> tuple[int, dict[str, Any]]:
    at = DAY0 + timedelta(days=day)
    fetches = []
    for sid, products in stores.items():
        f = _fetch(sid, products, at)
        if sid.replace("-", "_") in logs:
            f.request_log += logs[sid.replace("-", "_")]
        fetches.append(f)
    return process(cfg, fetches, at, time.monotonic())


def test_a_moved_store_leaves_the_feed_that_day_and_comes_back_only_by_hand(
    tmp_path: Path,
) -> None:
    hosts = {"apparel-store": "apparel-store.example", "audio-store": "audio-store.example"}
    cfg = _repo(tmp_path, hosts)
    _go(cfg, 0, {"apparel-store": catalog(44), "audio-store": catalog(300)})
    assert len(_snapshot_rows(cfg)) == 344

    redirect = [(6.0, "product page", "200 via new-apparel.example")] * 2
    code, rec = _go(
        cfg, 1, {"apparel-store": catalog(44), "audio-store": catalog(300)}, apparel_store=redirect
    )
    # Its rows left the live data that day, without change events; the run is ok.
    assert (code, rec["status"], rec["published"]) == (EXIT_OK, "ok", ["audio-store"])
    assert (rec["rows_live"], len(_snapshot_rows(cfg))) == (300, 300)
    assert all(line.startswith("audio-store,") for line in _snapshot_rows(cfg))
    assert not any(rec["events"].values())
    assert rec["retired_rows_closed"] == 0
    assert rec["stores_total"] == 1
    assert rec["stores_not_updated"] == []
    report = next(s for s in rec["stores"] if s["store_id"] == "apparel-store")
    assert report["status"] == "moved"
    assert report["reason"] == "moved: its product pages redirect to new-apparel.example"
    # The run log marks it and the alert names it for HQ.
    assert moved_notes(rec) == [
        (
            "apparel-store",
            "its product pages redirect to new-apparel.example; its 44 rows left the live "
            "data on 2026-12-10, and it is read again once its new address is set in "
            "config/stores.yml",
        )
    ]
    assert needs_alert(code, rec)
    assert "- moved `apparel-store`: its product pages redirect to new-apparel.example" in (
        render(code, rec, None)
    )
    # It stays moved: not listed, not read, not counted, in the feed too.
    state = load_moved(cfg.data)
    assert state["apparel-store"] == Moved(
        host="apparel-store.example",
        since="2026-12-10",
        reason="its product pages redirect to new-apparel.example",
        marked_by="20261210T061700Z",
    )
    assert [s.id for s in load_stores(cfg.stores, skip_moved=True)] == ["audio-store"]
    assert [s.id for s in load_stores(cfg.stores)] == list(hosts)
    runs = read_runs(cfg.data)
    now = DAY0 + timedelta(days=1, hours=1)
    feed = build_feed(runs, build_status(runs, now), now, cfg.stores, tmp_path / "none.yml")
    assert feed is not None
    assert feed["monitor"]["stores_total"] == 1
    assert feed["monitor"]["stores_by_category"] == {"audio": 1}

    # A run the next day does not read it (load_stores leaves it out).
    code, rec = _go(cfg, 2, {"audio-store": catalog(300)})
    assert (rec["rows_live"], rec["notes"], rec["stores_total"]) == (300, [], 1)

    # The owner sets its new address by hand: it is read there, a new starting point.
    _write_hosts(tmp_path, {**hosts, "apparel-store": "new-apparel.example"})
    assert moved_ids(cfg.stores) == set()
    code, rec = _go(cfg, 3, {"apparel-store": catalog(40), "audio-store": catalog(300)})
    assert rec["notes"] == [
        "apparel-store: back at its new address new-apparel.example; its rows start again as new"
    ]
    assert rec["stores_added"] == ["apparel-store"]
    assert rec["baseline_rows"] == 40
    assert rec["rows_live"] == 340
    assert not (cfg.data / MOVED_FILE).exists()


def test_a_move_seen_by_a_person_is_marked_by_hand(tmp_path: Path) -> None:
    cfg = _repo(tmp_path, {"apparel-store": "apparel-store.example"})
    entry = mark(
        cfg.stores, cfg.data, "apparel-store", "outside check: pages redirect", DAY0.date()
    )
    assert entry.marked_by == "by hand"
    assert entry.host == "apparel-store.example"
    assert moved_ids(cfg.stores) == {"apparel-store"}
    with pytest.raises(ValueError, match="not in"):
        mark(cfg.stores, cfg.data, "toys-store", "x", DAY0.date())
    save_moved(cfg.data, {}, DAY0)
    assert not (cfg.data / MOVED_FILE).exists()


# -- freshness ---------------------------------------------------------------------
def test_a_held_run_still_takes_a_moved_stores_rows_out(tmp_path: Path) -> None:
    """Fresh review of 11 Dec: a held run publishes nothing, but a store found moved
    that day leaves the live data all the same; a store back at its new address on a
    held day stays moved until a run publishes it, from nothing."""
    hosts = {
        "apparel-store": "apparel-store.example",
        "audio-store": "audio-store.example",
        "beauty-store": "beauty-store.example",
    }
    cfg = _repo(tmp_path, hosts)
    day0 = {"apparel-store": catalog(44), "audio-store": catalog(30), "beauty-store": catalog(30)}
    _go(cfg, 0, day0)
    at = DAY0 + timedelta(days=1)
    fetches = [_fetch(sid, products, at) for sid, products in day0.items()]
    fetches[0].request_log = [
        (0.0, "robots.txt", "200"),
        (3.0, "products.json", "200 via new-apparel.example"),
    ]
    for f in fetches[1:]:  # two stores in another currency: the whole run is held
        f.witnesses = fetched(f.store_id, [], at, currency="CAD").witnesses
    code, rec = process(cfg, fetches, at, time.monotonic())
    assert (code, rec["status"]) == (EXIT_HELD, "held")
    assert not any(line.startswith("apparel-store,") for line in _snapshot_rows(cfg))
    assert len(_snapshot_rows(cfg)) == 60
    assert rec["notes"][-1] == (
        "held run: 44 rows of moved stores, trade-only products or add-ons "
        "left the live data anyway (D-082, D-083, D-091)"
    )
    assert set(load_moved(cfg.data)) == {"apparel-store"}

    # Its new address is set, but the next run is held again: it stays in the state.
    _write_hosts(tmp_path, {**hosts, "apparel-store": "new-apparel.example"})
    at = DAY0 + timedelta(days=2)
    fetches = [_fetch(sid, products, at) for sid, products in day0.items()]
    for f in fetches[1:]:
        f.witnesses = fetched(f.store_id, [], at, currency="CAD").witnesses
    code, rec = process(cfg, fetches, at, time.monotonic())
    assert code == EXIT_HELD
    assert set(load_moved(cfg.data)) == {"apparel-store"}
    # The first published run then starts it again from nothing.
    code, rec = _go(cfg, 3, day0)
    assert rec["stores_added"] == ["apparel-store"]
    assert rec["baseline_rows"] == 44
    assert not (cfg.data / MOVED_FILE).exists()


def test_a_store_that_stayed_at_its_address_is_cleared_by_hand(tmp_path: Path) -> None:
    """Fresh review of 11 Dec: all held options gone on the same host marks the store
    moved, and only a person can clear it (``--clear``); it starts again from nothing."""
    hosts = {"apparel-store": "apparel-store.example", "audio-store": "audio-store.example"}
    cfg = _repo(tmp_path, hosts)
    _go(cfg, 0, {"apparel-store": catalog(30), "audio-store": catalog(30)})
    renamed = [product(900 + i, [(9000 + i, "5.00", None, True)]) for i in range(30)]
    code, rec = _go(cfg, 1, {"apparel-store": renamed, "audio-store": catalog(30)})
    assert moved_notes(rec)[0][1].startswith("none of the 30 options the data held")
    assert "moved.main --clear" not in render(code, rec, None)
    assert "`python -m pricemon.moved --clear apparel-store`" in render(code, rec, None)
    assert moved_ids(cfg.stores) == {"apparel-store"}
    args = ["--stores", str(cfg.stores), "--data", str(cfg.data), "--on", "2026-12-11"]
    assert moved_main(["--clear", "apparel-store", *args]) == 0
    assert load_moved(cfg.data)["apparel-store"].cleared == "2026-12-11"
    assert moved_ids(cfg.stores) == set()
    code, rec = _go(cfg, 2, {"apparel-store": renamed, "audio-store": catalog(30)})
    assert rec["notes"] == [
        "apparel-store: back at its address apparel-store.example, cleared by hand; its rows "
        "start again as new"
    ]
    assert (rec["stores_added"], rec["baseline_rows"]) == (["apparel-store"], 30)
    assert not (cfg.data / MOVED_FILE).exists()
    with pytest.raises(SystemExit):
        moved_main(["--clear", "audio-store", *args])  # not moved


def _v(store: str, vid: int, since: datetime) -> Version:
    return Version(store, vid, vid, f"p{vid}", "P", "Default", 7800, None, True, since)


def test_a_row_older_than_its_stores_last_successful_read_is_never_current() -> None:
    old = datetime(2026, 11, 4, 8, 46, 55, tzinfo=UTC)
    rows = [_v("apparel-store", 1, old), _v("apparel-store", 2, old), _v("audio-store", 3, old)]
    # apparel-store was read and published today and saw only option 1; audio-store
    # was not read today (its rows are carried, named as not updated); outdoor-store moved.
    seen = {"apparel-store": {1}}
    assert unconfirmed(rows, seen, set()) == [rows[1]]
    assert unconfirmed(rows, seen, {"audio-store"}) == [rows[1], rows[2]]
    assert unconfirmed(rows, {}, set()) == []


def test_old_rows_of_a_store_read_today_never_survive_the_run(tmp_path: Path) -> None:
    """The committed snapshot holds rows of 4 Nov; today's successful read of the store has
    other option ids (the products were split by colour): no row of 4 Nov stays live.
    Since INC-031 a catalog with not one option of the last good one is held for a day,
    as another shop at the address would look the same; the same catalog read again the
    next day is the store's (D-067)."""
    cfg = _repo(tmp_path, {"apparel-store": "apparel-store.example"})
    snap = cfg.data / "latest" / "snapshot.csv"
    snap.parent.mkdir(parents=True)
    snap.write_text((FIXTURES / "snapshot_since_nov4.csv").read_text())
    split_by_colour = [product(70 + i, [(7000 + i, "78.00", None, i % 2 == 0)]) for i in range(5)]
    first = datetime(2026, 12, 10, 6, 17, 17, tzinfo=UTC)
    _code, held = process(
        cfg, [_fetch("apparel-store", split_by_colour, first)], first, time.monotonic()
    )
    assert held["guard"]["held_stores"] == ["apparel-store"]
    assert held["guard"]["keys"] == ["identity:apparel-store"]
    assert len(_snapshot_rows(cfg)) == 4  # the last good rows, named as not updated
    at = datetime(2026, 12, 11, 6, 17, 17, tzinfo=UTC)
    _code, rec = process(cfg, [_fetch("apparel-store", split_by_colour, at)], at, time.monotonic())
    rows = _snapshot_rows(cfg)
    assert len(rows) == 5
    assert not any("2026-11-04" in r for r in rows)
    assert rec["events"]["removed"] == 4
    assert rec["events"]["new"] == 5


# -- trade-only products -----------------------------------------------------------
def _trade_fixture() -> list[dict[str, Any]]:
    return [slim_product(p) for p in json.loads((FIXTURES / "trade_only.json").read_text())]


def test_the_two_wholesale_only_products_of_the_check_are_recognised() -> None:
    a, b, retail = _trade_fixture()
    # Both handles end in "-wholesale" and both pages say approved wholesale customers only.
    assert a["trade_only_text"] is True
    assert b["trade_only_text"] is True
    assert product_reason(a) == "title says wholesale or trade only"
    assert product_reason(b) == "handle says wholesale or trade only"
    assert product_reason(retail) is None
    assert split([a, b, retail]) == ([retail], [a, b])
    # Only the answer is kept, never the description.
    assert "approved" not in json.dumps([a, b])


def test_trade_only_signals_and_what_is_not_one() -> None:
    base = {"id": 1, "handle": "house-blend-12-oz", "title": "House Blend", "variants": []}
    assert product_reason({**base, "tags": ["Wholesale-Only"]}) == "tagged trade or wholesale only"
    assert product_reason({**base, "tags": "coffee, trade only"}) == (
        "tagged trade or wholesale only"
    )
    assert product_reason({**base, "title": "WHOLESALE - House Blend"}) is not None
    assert product_reason({**base, "title": "House Blend (Trade-Only)"}) is not None
    # A plain "wholesale" tag is used on retail products too: not enough (D-083).
    assert product_reason({**base, "tags": ["wholesale", "fellow wholesale"]}) is None
    assert product_reason({**base, "tags": ["fair trade", "fair-trade-only"]}) is None
    assert product_reason({**base, "title": "Fair Trade Only Beans"}) is None
    assert row_reason("airtight-canister-wholesale", "Canister") is not None
    assert row_reason("wholesalers-guide", "Guide") is not None
    assert row_reason("fair-trade-organic-12-oz", "Mocha Java Fair Trade Organic") is None
    for text in (
        "<p>This item is sold only to approved trade customers.</p>",
        "<p>Available exclusively to registered wholesale accounts.</p>",
        "For <b>approved wholesale</b> customers only.",
        "Requires an approved wholesale account to order.",
        "Wholesale only &ndash; minimum order of 6.",
    ):
        assert page_says_trade_only(text), text
    others: tuple[str | None, ...] = (
        "",
        None,
        "<p>We buy fair trade only.</p>",
        "<p>Open a wholesale account to stock our tea in your cafe.</p>",
        "<p>Our trade partners roast this in Oakland.</p>",
    )
    for other in others:
        assert not page_says_trade_only(other), other


def test_trade_only_products_never_enter_the_feed(tmp_path: Path) -> None:
    """Rows of trade-only products already live leave without change events, the store
    is not held for the smaller catalog, and the next reads never publish them."""
    cfg = _repo(tmp_path, {"coffee-tea-store": "coffee-tea-store.example"})
    snap = cfg.data / "latest" / "snapshot.csv"
    snap.parent.mkdir(parents=True)
    snap.write_text((FIXTURES / "snapshot_coffee_tea.csv").read_text())
    retail = catalog(30)
    trade = [p for p in _trade_fixture() if product_reason(p)]
    at = datetime(2026, 12, 11, 6, 17, 17, tzinfo=UTC)
    code, rec = process(cfg, [_fetch("coffee-tea-store", retail + trade, at)], at, time.monotonic())
    assert (code, rec["guard"]["holds"]) == (EXIT_OK, [])
    assert rec["published"] == ["coffee-tea-store"]
    assert not any(rec["events"].values())
    assert rec["rows_live"] == rec["rows_observed"] == 30
    assert not any("wholesale" in r.lower() for r in _snapshot_rows(cfg))
    assert rec["notes"] == [
        "trade-only: 3 options of 2 products left out (sold only to trade or wholesale "
        "customers, D-083); 3 of their rows left the live data"
    ]
    code, rec = process(
        cfg,
        [_fetch("coffee-tea-store", retail + trade, at + timedelta(days=1))],
        at + timedelta(days=1),
        time.monotonic(),
    )
    assert not any(rec["events"].values())
    assert rec["rows_live"] == 30
    assert rec["notes"] == [
        "trade-only: 3 options of 2 products left out (sold only to trade or wholesale "
        "customers, D-083)"
    ]


# -- the rebuild by hand -----------------------------------------------------------
def test_the_rebuild_takes_moved_and_trade_only_rows_out_and_rewrites_the_feed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    hosts = {
        "apparel-store": "apparel-store.example",
        "coffee-tea-store": "coffee-tea-store.example",
    }
    cfg = _repo(tmp_path, hosts)
    trade = [p for p in _trade_fixture() if product_reason(p)]
    tagged = product(500, [(5000, "40.00", None, True)])
    _go(cfg, 0, {"apparel-store": catalog(44), "coffee-tea-store": catalog(30)})
    # A day before the rule: trade-only rows were published (the committed data of 11 Dec).
    snap = cfg.data / "latest" / "snapshot.csv"
    lines = snap.read_text().splitlines()
    lines += [
        "coffee-tea-store,800,8001,assam-breakfast-1-lb-wholesale,Assam Breakfast - 1 lb "
        "(Wholesale),Default Title,4400,,true,2026-12-09T06:17:00Z",
        "coffee-tea-store,500,5000,cold-brew-keg,Cold Brew Keg,Default Title,4000,,true,"
        "2026-12-09T06:17:00Z",
    ]
    snap.write_text("\n".join(lines) + "\n")
    shard = tmp_path / "fetch-1.json"
    shard.write_text(
        json.dumps(
            {
                "fetches": [
                    {
                        "store_id": "coffee-tea-store",
                        "products": [{**tagged, "tags": ["wholesale-only"]}, *trade],
                    }
                ]
            }
        )
    )
    assert (
        moved_main(
            [
                "--mark",
                "apparel-store",
                "--reason",
                "outside check: pages redirect",
                "--stores",
                str(cfg.stores),
                "--data",
                str(cfg.data),
            ]
        )
        == 0
    )
    assert (
        moved_main(
            [
                "--rebuild",
                "--catalog",
                str(shard),
                "--stores",
                str(cfg.stores),
                "--data",
                str(cfg.data),
            ]
        )
        == 0
    )
    out = capsys.readouterr().out
    assert "apparel-store: 44 rows left the live data (moved)" in out
    assert "trade-only: 2 rows of 2 products left out" in out
    assert "snapshot rows: 76 -> 30" in out
    rows = _snapshot_rows(cfg)
    assert len(rows) == 30
    assert all(r.startswith("coffee-tea-store,") for r in rows)
    last = read_runs(cfg.data)[-1]
    assert last["rows_live"] == 74  # the run's measured totals are unchanged
    assert last["notes"][0].startswith("apparel-store: moved, outside check: pages redirect;")
    assert last["notes"][1].startswith("rebuilt by hand on ")
    feed = json.loads((cfg.data / "public" / "feed.json").read_text())
    assert feed["monitor"]["stores_total"] == 1
    assert feed["monitor"]["stores_by_category"] == {"coffee_tea": 1}
    # The moved note of a rebuild is a store's; the rebuild line itself names none.
    assert [sid for sid, _ in moved_notes(last)] == ["apparel-store"]


def test_the_command_needs_a_reason_to_mark(tmp_path: Path) -> None:
    cfg = _repo(tmp_path, {"apparel-store": "apparel-store.example"})
    with pytest.raises(SystemExit):
        moved_main(["--mark", "apparel-store", "--stores", str(cfg.stores)])
    with pytest.raises(SystemExit):
        moved_main(
            [
                "--mark",
                "toys-store",
                "--reason",
                "x",
                "--stores",
                str(cfg.stores),
                "--data",
                str(cfg.data),
            ]
        )
    done, changed = rebuild(cfg.data, cfg.stores, [], DAY0)  # nothing committed yet
    assert (done.rows_before, done.rows_after, changed) == (0, 0, [])


def test_a_cleared_store_that_is_read_a_run_later_is_still_a_starting_point(
    tmp_path: Path,
) -> None:
    """INC-025 (storm-1223): a store cleared by hand left the moved state with the next
    published run, also when that run did not publish the store itself (its read failed).
    The run after it then published the whole catalog as new products: 98 of the day's
    "141 new" in the storm."""
    hosts = {"apparel-store": "apparel-store.example", "audio-store": "audio-store.example"}
    cfg = _repo(tmp_path, hosts)
    _go(cfg, 0, {"apparel-store": catalog(30), "audio-store": catalog(30)})
    renamed = [product(900 + i, [(9000 + i, "5.00", None, True)]) for i in range(30)]
    _go(cfg, 1, {"apparel-store": renamed, "audio-store": catalog(30)})
    args = ["--stores", str(cfg.stores), "--data", str(cfg.data), "--on", "2026-12-11"]
    assert moved_main(["--clear", "apparel-store", *args]) == 0
    # The run after the clearing publishes, but the store itself gives no answer.
    at = DAY0 + timedelta(days=2)
    failed = StoreFetch(store_id="apparel-store", host="apparel-store.example", observed_at=at)
    failed.status, failed.reason = "failed", "retries exhausted: http 503"
    _, rec = process(cfg, [failed, _fetch("audio-store", catalog(30), at)], at, time.monotonic())
    assert rec["status"] == "partial"
    assert rec["stores_added"] == []
    assert load_moved(cfg.data)["apparel-store"].cleared == "2026-12-11"  # still waiting
    assert moved_ids(cfg.stores) == set()  # and still read
    # The next run reads it: a starting point of 30 rows, no new products.
    _, rec = _go(cfg, 3, {"apparel-store": renamed, "audio-store": catalog(30)})
    assert (rec["stores_added"], rec["baseline_rows"]) == (["apparel-store"], 30)
    assert rec["events"]["new"] == 30
    assert not (cfg.data / MOVED_FILE).exists()
    feed = json.loads((cfg.data / "public" / "feed.json").read_text())
    day = feed["daily"][-1]
    assert (day["new"], day["baseline_rows"]) == (30, 30)


def test_a_store_marked_on_a_held_day_and_cleared_is_a_starting_point_a_run_later(
    tmp_path: Path,
) -> None:
    """INC-025, the path that put a wrong number out: the store was found moved by a run
    that was held, a person cleared it, the next run published without it and took it out
    of the state. For the run after that the last good run before had published the
    store, so its catalog went out as new products with ``baseline_rows`` 0."""
    hosts = {
        "apparel-store": "apparel-store.example",
        "audio-store": "audio-store.example",
        "beauty-store": "beauty-store.example",
    }
    cfg = _repo(tmp_path, hosts)
    calm = {"audio-store": catalog(30), "beauty-store": catalog(30)}
    _go(cfg, 0, {"apparel-store": catalog(30), **calm})
    renamed = [product(900 + i, [(9000 + i, "5.00", None, True)]) for i in range(30)]
    at = DAY0 + timedelta(days=1)
    fetches = [_fetch("apparel-store", renamed, at)]
    for sid, products in calm.items():  # two stores in another currency: the run is held
        f = _fetch(sid, products, at)
        f.witnesses = fetched(sid, [], at, currency="CAD").witnesses
        fetches.append(f)
    code, rec = process(cfg, fetches, at, time.monotonic())
    assert (code, rec["status"]) == (EXIT_HELD, "held")
    assert set(load_moved(cfg.data)) == {"apparel-store"}
    args = ["--stores", str(cfg.stores), "--data", str(cfg.data), "--on", "2026-12-11"]
    assert moved_main(["--clear", "apparel-store", *args]) == 0
    at = DAY0 + timedelta(days=2)
    failed = StoreFetch(store_id="apparel-store", host="apparel-store.example", observed_at=at)
    failed.status, failed.reason = "failed", "retries exhausted: http 503"
    _, rec = process(
        cfg, [failed, *(_fetch(sid, p, at) for sid, p in calm.items())], at, time.monotonic()
    )
    assert (rec["status"], rec["stores_added"]) == ("partial", [])
    _, rec = _go(cfg, 3, {"apparel-store": renamed, **calm})
    assert (rec["stores_added"], rec["baseline_rows"]) == (["apparel-store"], 30)
    feed = json.loads((cfg.data / "public" / "feed.json").read_text())
    assert (feed["daily"][-1]["new"], feed["daily"][-1]["baseline_rows"]) == (30, 30)
