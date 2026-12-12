"""D-067, review R-05 (5 Dec 2026): the same shop, the whole catalog.

A store could change shop, lose half its catalog or grow five times unnoticed: a
robots.txt redirect rewrote the store's host and only asked for a new US-dollar proof;
nothing compared today's variant ids with the last good ones (another shop on the same
address published as a mass of "removed" and "new"); only a drop over 50 % held a
store (lady-white-co: 1,501 to 766 rows in three days), and growth was never checked
(darc-sport: 247 to 1,225 products in one run). Now a host outside the config fails the
store, an id overlap under 50 % or a count move over 20 % holds it, and the alert names
it; the same new catalog read again in the next run is accepted. Since D-082 a catalog
with none of the ids held is a moved store, not a hold.
"""

from __future__ import annotations

import asyncio
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx

from pricemon.alert import needs_alert, render
from pricemon.feed import stale
from pricemon.fetch import HOST_OUTSIDE_CONFIG, fetch_store
from pricemon.guard import IDENTITY_SAMPLE, Hold, check_batch, same_shrink, shrink_note
from pricemon.models import VariantRow
from pricemon.pace import rate_limit_failure
from pricemon.polite import PoliteConfig
from pricemon.run import EXIT_OK, EXIT_PARTIAL, RunConfig, process
from tests.fakes import ROBOTS_SHOPIFY, session_for
from tests.test_fetch import DAY, STORE, shop
from tests.test_fetch import run as run_fetch
from tests.test_outputs import catalog, fetched, product

DAY0 = datetime(2026, 12, 1, 6, 17, tzinfo=UTC)


# -- a host outside the config -------------------------------------------------------
def _redirected(to: str) -> tuple[Any, list[httpx.Request]]:
    inner = shop()

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "shop.example" and request.url.path == "/robots.txt":
            return httpx.Response(301, headers={"Location": f"https://{to}/robots.txt"})
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text=ROBOTS_SHOPIFY)
        return inner(request)

    session, _, seen = session_for(
        handler, base_url=STORE.base_url, config=PoliteConfig(delay_s=1, jitter_s=0)
    )
    return asyncio.run(fetch_store(session, STORE, DAY)), seen


def test_a_store_served_from_another_host_is_not_read() -> None:
    out, seen = _redirected("other-shop.example")
    assert out.status == "failed"
    assert out.reason == (
        f"{HOST_OUTSIDE_CONFIG} (served from other-shop.example, configured shop.example)"
    )
    # Nothing past robots.txt was asked of the other host; nothing is published.
    assert [r.url.path for r in seen] == ["/robots.txt", "/robots.txt"]
    assert out.products == []
    assert not out.complete
    # Not a rate limit: the pace memory and rests do not count it.
    assert not rate_limit_failure(out)


def test_even_a_www_redirect_is_outside_the_config() -> None:
    """The config names the host; a move to www. is changed there after a look."""
    out, _ = _redirected("www.shop.example")
    assert out.status == "failed"
    assert out.reason is not None
    assert out.reason.startswith(HOST_OUTSIDE_CONFIG)


def test_the_configured_host_reads_as_before() -> None:
    out, _ = run_fetch(shop())
    assert out.status == "ok", out.reason


def test_a_host_outside_the_config_raises_the_alert_and_reads_as_host_changed() -> None:
    reason = f"{HOST_OUTSIDE_CONFIG} (served from other.example, configured a.example)"
    record = {
        "run_id": "r",
        "started_at": "2026-12-05T06:17:00Z",
        "status": "ok",
        "stores_total": 20,
        "stores_ok": 19,
        "stores_not_updated": [
            {"store_id": "a", "status": "failed", "reason": reason,
             "last_ok_at": "2026-12-04T06:17:00Z"},
        ],
    }  # fmt: skip
    assert needs_alert(2, record)  # 95 % published: the host alone raises it
    assert f"- not updated `a` (failed): {reason}" in render(2, record, None)
    assert stale(record)["by_reason"] == {"host changed": 1}


# -- the guard: identity and count moves ----------------------------------------------
def _rows(ids: range | list[int]) -> list[VariantRow]:
    out = []
    for vid in ids:
        out.append(
            VariantRow(
                store_id="a",
                product_id=vid + 1,
                variant_id=vid + 1,
                handle=f"p{vid}",
                product_title="P",
                variant_title="Default",
                price_cents=5000,
                compare_at_cents=None,
                availability="in_stock",
                observed_at=DAY0,
            )
        )
    return out


def _prev(ids: range | list[int]) -> dict[int, Any]:
    from pricemon.guard import PrevVersion

    return {vid + 1: PrevVersion(5000) for vid in ids}


def test_identity_counts_the_smaller_catalog() -> None:
    # Shrank to a third, all of it known: a rows drop, not another shop.
    keys = check_batch({"a": _rows(range(100))}, {"a": _prev(range(300))}, {}, {}).keys
    assert keys == ["rows_drop:a"]
    # Grew five times, the old ids all there: growth, not another shop.
    keys = check_batch({"a": _rows(range(500))}, {"a": _prev(range(100))}, {}, {}).keys
    assert keys == ["rows_rise:a"]
    # Same count, 60 of 100 ids kept: the same shop.
    keys = check_batch({"a": _rows(range(40, 140))}, {"a": _prev(range(100))}, {}, {}).keys
    assert keys == []
    # Same count, 40 of 100 ids kept: held.
    result = check_batch({"a": _rows(range(60, 160))}, {"a": _prev(range(100))}, {}, {})
    assert result.keys == ["identity:a"]
    hold = result.holds[0]
    assert hold.message == (
        "a: only 40 of 100 variant ids match the last good catalog (40%): another shop at "
        "this address, or a rebuilt catalog"
    )
    assert hold.ids_sample == tuple(range(61, 61 + IDENTITY_SAMPLE))
    assert hold.to_json()["ids_sample"] == list(range(61, 61 + IDENTITY_SAMPLE))
    assert result.held_stores == {"a": [hold.message]}


def test_count_moves_hold_over_20_percent_either_way_from_20_rows_up() -> None:
    def keys(before: int, now: int) -> list[str]:
        return check_batch({"a": _rows(range(now))}, {"a": _prev(range(before))}, {}, {}).keys

    assert keys(100, 80) == []  # -20 %: not over
    assert keys(100, 79) == ["rows_drop:a"]
    assert keys(100, 120) == []
    assert keys(100, 121) == ["rows_rise:a"]
    assert keys(19, 50) == []  # under 20 rows before: too small to judge
    assert keys(0, 500) == []  # a store read for the first time is a baseline


def test_a_repeat_accepts_only_the_same_count_or_the_same_new_catalog() -> None:
    sample = tuple(range(1000, 1025))
    prev = [{"key": "identity:a", "message": "m", "rows_now": 30, "ids_sample": list(sample)}]
    assert same_shrink([Hold("identity:a", "m", 30, 30, sample)], prev)
    other = tuple(range(5000, 5025))
    assert not same_shrink([Hold("identity:a", "m", 30, 30, other)], prev)
    assert not same_shrink([Hold("identity:a", "m", 30, 30, sample)], [])
    # A rise is not accepted by its count any more (D-084, tests/test_rise_backed.py).
    assert shrink_note(Hold("rows_rise:a", "m", 30, 150)) == (
        "a: catalog grew from 30 to 150, backed by the same new variant ids two runs in a "
        "row and a second-source match on a new product"
    )
    assert shrink_note(Hold("identity:a", "m", 30, 30, sample)) == (
        "a: a new catalog of 30 rows (variant ids changed), the same two runs in a row"
    )


# -- the pipeline -----------------------------------------------------------------------
def _other_shop(n: int, first: int = 100_000) -> list[dict[str, Any]]:
    """Another shop's catalog: the same size, none of the variant ids."""
    return [product(first + i, [(first + i, "50.00", None, True)]) for i in range(1, n + 1)]


def _go(cfg: RunConfig, day: int, a: list[dict[str, Any]]) -> tuple[int, dict[str, Any]]:
    at = DAY0 + timedelta(days=day)
    fetches = [fetched("a", a, at), fetched("b", catalog(300), at)]
    return process(cfg, fetches, at, time.monotonic())


def _rebuilt(n: int, keep: int) -> list[dict[str, Any]]:
    """A rebuilt catalog of ``n`` options keeping the first ``keep`` of the old ids."""
    return catalog(keep) + _other_shop(n - keep)


def test_another_shop_at_the_address_is_marked_moved_and_named_in_the_alert(
    tmp_path: Path,
) -> None:
    """None of the options the data held are in the catalog: the store moved (D-082, which
    replaced D-067's identity hold for this case). Its rows leave the live data that day,
    without change events, and it stays out until its new address is set by hand."""
    cfg = RunConfig(stores=tmp_path / "stores.yml", data=tmp_path / "data")
    _go(cfg, 0, catalog(30))
    code, rec = _go(cfg, 1, _other_shop(30))
    assert (code, rec["status"]) == (EXIT_OK, "ok")
    assert rec["guard"]["holds"] == []
    assert rec["published"] == ["b"]
    assert rec["stores_total"] == 1  # a moved store is not counted as listed
    assert rec["stores_not_updated"] == []
    assert rec["events"].get("removed", 0) == 0  # nothing of the other shop published
    assert rec["rows_live"] == 300  # its 30 rows left the live data
    assert rec["notes"] == [
        "a: moved, none of the 30 options the data held are in its catalog; its 30 rows left "
        "the live data on 2026-12-02, and it is read again once its new address is set in "
        "config/stores.yml"
    ]
    assert needs_alert(code, rec)
    text = render(code, rec, None)
    assert "- moved `a`: none of the 30 options the data held are in its catalog" in text
    # Another catalog again the next day: still moved, nothing of it published.
    code, rec = _go(cfg, 2, _other_shop(30, first=200_000))
    assert (rec["published"], rec["rows_live"], rec["notes"]) == (["b"], 300, [])


def test_the_same_rebuilt_catalog_read_again_is_accepted(tmp_path: Path) -> None:
    """Under half of the ids kept (D-067): held once, accepted when read again."""
    cfg = RunConfig(stores=tmp_path / "stores.yml", data=tmp_path / "data")
    _go(cfg, 0, catalog(30))
    code, rec = _go(cfg, 1, _rebuilt(30, keep=10))
    assert (code, rec["guard"]["held_stores"]) == (EXIT_PARTIAL, ["a"])
    assert [h["key"] for h in rec["guard"]["holds"]] == ["identity:a"]
    text = render(code, rec, None)
    assert "- hold `identity:a`: a: only 10 of 30 variant ids match the last good catalog" in text
    code, rec = _go(cfg, 2, _rebuilt(30, keep=10))
    assert (code, rec["status"]) == (EXIT_OK, "ok")
    assert rec["notes"] == [
        "a: a new catalog of 30 rows (variant ids changed), the same two runs in a row"
    ]
    assert rec["published"] == ["a", "b"]
    assert rec["events"]["removed"] == 20
    code, rec = _go(cfg, 3, _rebuilt(30, keep=10))
    assert (code, rec["guard"]["holds"], rec["notes"]) == (EXIT_OK, [], [])


def test_growth_is_held_once_and_accepted_when_backed(tmp_path: Path) -> None:
    """darc-sport, 3 Dec: 247 to 1,225 products in one run. Since D-084 the repeat must
    read the same new ids and match a new product through the second source."""
    cfg = RunConfig(stores=tmp_path / "stores.yml", data=tmp_path / "data")
    _go(cfg, 0, catalog(30))
    code, rec = _go(cfg, 1, catalog(150))
    assert [h["key"] for h in rec["guard"]["holds"]] == ["rows_rise:a"]
    assert rec["guard"]["holds"][0]["message"] == "a: rows rose from 30 to 150"
    assert rec["events"].get("new", 0) == 0  # the 120 new rows wait a day
    at = DAY0 + timedelta(days=2)
    a = fetched("a", catalog(150), at)
    a.currency_check = "proven today"
    a.witnesses[0].product_id = 100  # a new product (ids 31..150 are new)
    code, rec = process(cfg, [a, fetched("b", catalog(300), at)], at, time.monotonic())
    assert (code, rec["status"]) == (EXIT_OK, "ok")
    assert rec["notes"] == [shrink_note(Hold("rows_rise:a", "m", 30, 150))]
    assert rec["events"]["new"] == 120


def test_a_drop_of_a_third_now_holds_the_store(tmp_path: Path) -> None:
    """lady-white-co: 1,501 to 982 rows (minus 35 %) published without a question."""
    cfg = RunConfig(stores=tmp_path / "stores.yml", data=tmp_path / "data")
    _go(cfg, 0, catalog(30))
    code, rec = _go(cfg, 1, catalog(20))
    assert [h["key"] for h in rec["guard"]["holds"]] == ["rows_drop:a"]
    assert rec["guard"]["held_stores"] == ["a"]
    code, rec = _go(cfg, 2, catalog(20))
    assert (code, rec["notes"]) == (EXIT_OK, ["a: catalog shrank from 30 to 20"])
