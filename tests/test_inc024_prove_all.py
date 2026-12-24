"""INC-024 (storm-1223): two stores showing another currency stopped the whole run.

Two stores with a non-USD product page in one run point to the runner's location (D-006),
and then only a page read by that run vouches for a store (D-087). Since D-060 a store's
page is read once a week, so on any day most stores have no page of that run, and more
than half of the stores pointed to is a fault: the whole run was held, again on the retry
and on the next days, until the two stores left the list. In the storm that was 20 of 60
days without new data.

Now a store whose page did not prove US dollars makes every store's page due on the next
runs, for as long as it shows that. A second such store then meets stores that were all
proven by the run: the two are held and the others publish. The check itself is unchanged:
a run in which most pages show another currency is still held whole."""

from __future__ import annotations

import asyncio
import time
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx
import yaml

from pricemon.battle.fakeshop import FakeShops, ShopSpec, VirtualClock
from pricemon.currency import DOUBT_DAYS, CurrencyState, Proof, load_currency, slot_weekday
from pricemon.fetch import StoreFetch, WitnessResult, fetch_store
from pricemon.polite import PoliteConfig, StoreSession
from pricemon.run import EXIT_HELD, EXIT_PARTIAL, RunConfig, process
from pricemon.stores import Store

DAY = date(2027, 1, 6)
STORES = [f"shop-{n:02d}" for n in range(1, 13)]


def _at(day: date, hour: int = 6) -> datetime:
    return datetime(day.year, day.month, day.day, hour, 17, tzinfo=UTC)


def _proof(day: date, currencies: list[str] | None = None) -> Proof:
    return Proof(proven_at=_at(day).isoformat(), currencies=currencies or ["USD"], page="match")


def _quiet_day(store: str, after: date) -> date:
    """A day after ``after`` that is not the store's weekly re-proof day, nor the day after."""
    day = after + timedelta(days=1)
    while day.weekday() == slot_weekday(store):
        day += timedelta(days=1)
    return day


def test_a_page_in_another_currency_makes_every_store_s_page_due() -> None:
    day = _quiet_day("a", DAY)
    state = CurrencyState(
        stores={"a": _proof(day - timedelta(days=1)), "b": _proof(day - timedelta(days=1))}
    )
    assert state.due("a", day) is None
    state.stores["b"] = _proof(day - timedelta(days=1), ["EUR"])
    assert state.doubted(day) == ["b"]
    assert state.due("a", day) == "the last page of b did not prove US dollars: every page is read"
    assert state.due("b", day) == "last page showed EUR"  # its own reason, as before
    # A converted page (INC-017) and a catalog away from its page (INC-019) count as well.
    for seen in (["USD (converted)"], ["USD (not the catalog's prices)"]):
        state.stores["b"] = _proof(day - timedelta(days=1), seen)
        assert state.due("a", day) is not None
    # A reading nobody renewed for DOUBT_DAYS days asks for nothing any more.
    state.stores["b"] = _proof(day - timedelta(days=DOUBT_DAYS + 1), ["EUR"])
    assert state.doubted(day) == []
    # Back in US dollars: the weekly rhythm again.
    state.stores["b"] = _proof(day - timedelta(days=1))
    assert state.due("a", day) is None


def _read(state: CurrencyState, day: date) -> tuple[StoreFetch, list[str]]:
    """Read shop "a" with the plan the memory gives; the paths it asked for."""
    spec = ShopSpec(host="a.example", products=12)
    shops = FakeShops([spec])
    asked: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        asked.append(request.url.path)
        return shops(request)

    clock = VirtualClock()
    session = StoreSession(
        client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
        base_url="https://a.example",
        config=PoliteConfig(delay_s=4.0, jitter_s=0.0),
        sleep=clock.sleep,
        clock=clock.clock,
    )
    store = Store(id="a", name="a", category="other", host="a.example", terms="no_ban")
    fetch = asyncio.run(clock.drive(fetch_store(session, store, day, state.plan("a", day))))
    return fetch, asked


def _pages(asked: list[str]) -> int:
    return sum(1 for path in asked if path.startswith("/products/") and not path.endswith(".js"))


def test_the_reader_reads_the_page_of_a_proven_store_while_another_is_in_doubt() -> None:
    day = _quiet_day("a", DAY)
    state = CurrencyState(stores={"a": _proof(day - timedelta(days=1))})
    calm, asked = _read(state, day)
    assert (calm.status, calm.currency_check) == ("ok", f"proven {day - timedelta(days=1)}")
    assert _pages(asked) == 0
    state.stores["b"] = _proof(day - timedelta(days=1), ["EUR"])
    doubt, asked = _read(state, day)
    assert (doubt.status, doubt.currency_check) == ("ok", "proven today")
    assert _pages(asked) == 1  # one request more for the store, at its usual pace


# -- the whole run -------------------------------------------------------------------------
def _fetch(store: str, at: datetime, check: str, currency: str = "USD") -> StoreFetch:
    f = StoreFetch(store_id=store, host=f"{store}.example", observed_at=at)
    f.status = "ok"
    f.products = [
        {
            "id": v,
            "handle": f"p{v}",
            "title": f"Product {v}",
            "product_type": "Gear",
            "tags": [],
            "variants": [
                {
                    "id": v,
                    "title": "Default",
                    "price": "50.00",
                    "compare_at_price": None,
                    "available": True,
                }
            ],
        }
        for v in range(1, 31)
    ]
    page_read = check == "proven today" or currency != "USD"
    f.witnesses = [
        WitnessResult(
            product_id=1,
            handle="p1",
            js="match",
            jsonld="match" if page_read else "not due",
            currencies=[currency] if page_read else [],
        )
    ]
    f.currency_check = check if currency == "USD" else f"read today: {currency}"
    return f


def _cfg(tmp_path: Path) -> RunConfig:
    stores = [
        {"id": s, "name": s, "category": "audio", "host": f"{s}.example", "terms": "no_ban"}
        for s in STORES
    ]
    path = tmp_path / "stores.yml"
    path.write_text(yaml.safe_dump({"stores": stores}, sort_keys=False))
    return RunConfig(stores=path, data=tmp_path / "data")


def _run(cfg: RunConfig, at: datetime, cad: set[str]) -> tuple[int, dict[str, object]]:
    """One run as the memory plans it: a store's page is read when it is due."""
    state = load_currency(cfg.data)
    fetches = []
    for s in STORES:
        due = state.due(s, at.date())
        check = "proven today" if due else f"proven {state.stores[s].day}"
        fetches.append(_fetch(s, at, check, "CAD" if s in cad else "USD"))
    code, rec = process(cfg, fetches, at, time.monotonic())
    return code, rec


def _first_day(cfg: RunConfig) -> date:
    """All twelve proven on one day; the day after it is nobody's weekly day."""
    day = DAY
    while any((day + timedelta(days=1)).weekday() == slot_weekday(s) for s in STORES):
        day += timedelta(days=1)
    code, rec = _run(cfg, _at(day), set())
    assert (code, rec["status"]) == (0, "ok")
    return day


def test_two_stores_at_once_stop_one_run_and_the_retry_publishes(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path)
    day = _first_day(cfg) + timedelta(days=1)
    cad = {"shop-03", "shop-07"}
    # 06:17: nobody's page was due, two stores show CAD on theirs (their prices moved):
    # no page of this run vouches for the other ten, so the run is held, as before.
    code, rec = _run(cfg, _at(day), cad)
    assert (code, rec["status"]) == (EXIT_HELD, "held")
    assert rec["guard"]["faults"] == ["currency:run"]  # type: ignore[index]
    # The retry reads every page: the two are held, the ten that prove dollars publish.
    state = load_currency(cfg.data)
    assert state.doubted(day) == ["shop-03", "shop-07"]
    assert all(state.due(s, day) for s in STORES)
    code, rec = _run(cfg, _at(day, 8), cad)
    assert (code, rec["status"]) == (EXIT_PARTIAL, "partial")
    assert rec["guard"]["faults"] == []  # type: ignore[index]
    assert sorted(rec["guard"]["held_stores"]) == ["shop-03", "shop-07"]  # type: ignore[index]
    assert len(rec["published"]) == 10  # type: ignore[arg-type]
    notes = " ".join(rec["notes"])  # type: ignore[arg-type]
    assert "the last product page of 2 stores did not prove US dollars" in notes
    assert "shop-03, shop-07" in notes


def test_a_second_store_a_day_later_stops_nothing(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path)
    day = _first_day(cfg) + timedelta(days=1)
    code, rec = _run(cfg, _at(day), {"shop-03"})
    assert (code, rec["status"]) == (EXIT_PARTIAL, "partial")  # one store held, as before
    code, rec = _run(cfg, _at(day + timedelta(days=1)), {"shop-03", "shop-07"})
    assert (code, rec["status"]) == (EXIT_PARTIAL, "partial")
    assert rec["guard"]["faults"] == []  # type: ignore[index]
    assert rec["currency"]["proven_today"] == 10  # type: ignore[index]
    assert len(rec["published"]) == 10  # type: ignore[arg-type]


def test_most_pages_in_another_currency_still_hold_the_whole_run(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path)
    day = _first_day(cfg) + timedelta(days=1)
    _run(cfg, _at(day), {"shop-03"})
    code, rec = _run(cfg, _at(day + timedelta(days=1)), set(STORES[:8]))
    assert (code, rec["status"]) == (EXIT_HELD, "held")
    assert "currency:run" in rec["guard"]["faults"]  # type: ignore[index]
