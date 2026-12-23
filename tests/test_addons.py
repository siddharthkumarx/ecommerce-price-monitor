"""D-091: add-ons, fees, donations and test listings never enter the public data.

Every title below was live in the data of run 20261223T061713Z (23 Dec 2026).
"""

from __future__ import annotations

import csv
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from pricemon import moved
from pricemon.addons import (
    product_reason,
    shop_products,
    split,
    title_reason,
)
from pricemon.fetch import new_variant_ids
from pricemon.run import EXIT_OK, process
from tests.test_feed_truth import _fetch, _repo, _snapshot_rows
from tests.test_outputs import catalog, product

ADD_ONS = [
    "Extend Shipping Protection Plan",
    "Extend Protection Plan",
    "Extend Protection Plan with Accident Coverage - Portable Audio",
    "Worry-Free Purchase",
    "ShipInsure Package Protection",
    "Shipping Protection by Route",
    "BACKED Shipping Protection",
    "Route Package Protection",
    "Mulberry Protection",
    "Extended Warranty",
    "Warranty Claim",
    "2 Year Product Repair under $1,000.00 (ACC + PREPAID)",
]
CHARGES = [
    "Service Fee",
    "Price Difference",
    "Donation to charity",
    "Donation to The Alliance for Period Supplies",
    "Carbon Neutral Order",
    "Upgrade Fee",
    "Minimum Denim Service Fee",
    "ShippingCharge",
    "Misc shipping charge",
    "Shipping Charges From Taioku",
    "$25 Repair Fee",
]
NOT_FOR_SALE = [
    "mtest",
    "0726 Test",
    "test 5",
    "Test Item",
    "TEST assortment",
    "Shogun test product",
    "Test Product, Orders Cancel",
    "BUNDLES TEST: Mini MagLock Filters",
    "DIFTG v2 INTERNAL USE ONLY",
    "FREE GIFT: Mini Beauty Sleep Treatment ($24 value)",
    "Black Reserve Body &amp; Hair Cleanser 3 oz - Free Gift",
]
SHOP = [
    "Gift Card",
    "Digital Gift Card",
    "Bella Luna Mulberry Mansion",
    "Overnight Repair Mask",
    "Hair Repair Serum",
    "Tire Repair Kit",
    "Car Repair Set",
    "Full Service Mechanic Hat",
    "Warranty Repair: Backpack Zipper",
    "Screen Protection Film",
    "Sun Protection Hat",
    "Ear Protection Muffs",
    "Rain Protection Order Kit",
    "Water Test Kit",
    "Hearing Test Track Tee",
    "Tested Tough Boots",
    "Coffee Tasting Box",
    "The Free Gift Wrap Set",
    "Gift Box - Free Gift Wrapping",
    "Coffee Fee Fi Fo Mug",
    "200W Solar Panel with Extended Warranty",
    "Studio Headphones + 2-Year Protection Plan",
    "E-Bike incl. Extended Warranty",
    "Protection Plan Journal",
    "Package Protection Bag",
    "Parcel Protection Lockbox",
    "Shipping Insurance Sticker Roll",
    "Bike Shipping Protection Foam Kit",
    "Extended Warranty Mug",
    "Donation Tote",
    "Donate Life Bracelet",
    "Price Adjustment Bracelet",
    "Carbon Neutral Shipping Box",
    "Entry Fee Tee",
    "No Fee",
    "Free Gift Bag",
    "Internal Use Only Mug",
    "Do Not Order Sign",
    "Bundles Test Kit",
    "Beta Test Tee",
    "Pregnancy Test 5",
    "Internal Frame Pack 60L",
    "Do Not Disturb Sleep Set",
    "Carbon Fiber Fork",
    "Tea Sample",
    "Mystery Box",
    "A2e",
    "",
]


@pytest.mark.parametrize("title", ADD_ONS)
def test_cart_add_ons_are_named(title: str) -> None:
    assert title_reason(title) == "cart add-on"


@pytest.mark.parametrize("title", CHARGES)
def test_fees_and_donations_are_named(title: str) -> None:
    assert title_reason(title) == "fee, charge or donation"


@pytest.mark.parametrize("title", NOT_FOR_SALE)
def test_listings_not_for_sale_are_named(title: str) -> None:
    assert title_reason(title) == "test, internal or free-gift listing"


@pytest.mark.parametrize("title", SHOP)
def test_products_a_shopper_buys_stay(title: str) -> None:
    assert title_reason(title) is None


def test_the_product_type_of_an_add_on_app_is_enough_and_must_be_the_whole_type() -> None:
    base = {"id": 1, "title": "Peace of Mind", "variants": []}
    assert product_reason({**base, "product_type": "Shipping  Protection"}) == "cart add-on"
    assert product_reason({**base, "product_type": "Warranty"}) == "cart add-on"
    assert product_reason({**base, "product_type": "Sun Protection"}) is None
    assert product_reason({**base, "product_type": None}) is None
    assert product_reason({"id": 1}) is None


def test_a_trade_only_product_is_counted_once_as_trade_only() -> None:
    trade = {"id": 1, "handle": "x-wholesale", "title": "Shipping Protection", "variants": []}
    addon = {"id": 2, "handle": "x", "title": "Shipping Protection", "variants": []}
    kept = {"id": 3, "handle": "y", "title": "Canister", "variants": []}
    assert split([trade, addon, kept]) == ([kept], [trade], [addon])
    assert shop_products([trade, addon, kept]) == [kept]


def _addon(pid: int, title: str, n: int) -> dict[str, object]:
    raw = product(pid, [(pid * 1000 + i, f"{i + 1}.00", None, True) for i in range(n)])
    return raw | {"title": title, "handle": f"add-on-{pid}"}


def test_add_ons_leave_the_live_data_without_events_and_without_a_hold(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The first run under the rule: 30 rows of products and 76 rows of a shipping
    protection are live. The protection leaves (70 % of the store's rows) with no change
    event and no hold, and the next run does not bring it back."""
    cfg = _repo(tmp_path, {"shop": "shop.example"})
    at = datetime(2026, 12, 23, 6, 17, 13, tzinfo=UTC)
    products = [
        *catalog(30),
        _addon(900, "Shipping Protection by Route", 76),
        _addon(901, "Service Fee", 2),
    ]
    with monkeypatch.context() as before:  # a day before the rule
        before.setattr("pricemon.run.split", lambda ps: (list(ps), [], []))
        before.setattr("pricemon.run.shop_products", list)
        before.setattr("pricemon.run.title_reason", lambda _: None)
        code, rec = process(cfg, [_fetch("shop", products, at)], at, time.monotonic())
    assert (code, rec["rows_live"]) == (EXIT_OK, 108)

    at += timedelta(days=1)
    code, rec = process(cfg, [_fetch("shop", products, at)], at, time.monotonic())
    assert (code, rec["guard"]["holds"], rec["published"]) == (EXIT_OK, [], ["shop"])
    assert not any(rec["events"].values())
    assert rec["rows_live"] == rec["rows_observed"] == 30
    assert not any("protection" in r.lower() for r in _snapshot_rows(cfg))
    assert rec["notes"] == [
        "add-ons: 78 options of 2 items left out (protection plans, fees, donations, test "
        "listings: nothing a shopper compares, D-091); 78 rows left the live data"
    ]

    at += timedelta(days=1)
    code, rec = process(cfg, [_fetch("shop", products, at)], at, time.monotonic())
    assert (code, rec["rows_live"]) == (EXIT_OK, 30)
    assert not any(rec["events"].values())
    assert rec["notes"] == [
        "add-ons: 78 options of 2 items left out (protection plans, fees, donations, test "
        "listings: nothing a shopper compares, D-091)"
    ]


def test_a_new_add_on_is_no_new_variant_to_back_a_rise_with() -> None:
    products = [*catalog(2), _addon(900, "Route Package Protection", 76)]
    live = {int(v["id"]): 1 for p in products[:2] for v in p["variants"]}
    assert new_variant_ids(products, live) == set()


def test_the_rebuild_by_hand_takes_the_add_ons_out(tmp_path: Path) -> None:
    """Rows of a store that is not read, by their title alone."""
    cfg = _repo(tmp_path, {"shop": "shop.example"})
    at = datetime(2026, 12, 23, 6, 17, 13, tzinfo=UTC)
    process(cfg, [_fetch("shop", catalog(3), at)], at, time.monotonic())
    snap = cfg.data / "latest" / "snapshot.csv"
    with snap.open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    rows[0] |= {"product_title": "Extend Protection Plan"}
    rows[1] |= {"product_title": "Donation to charity"}
    with snap.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, rows[0].keys(), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    done = moved.rebuild_snapshot(snap, set(), {})
    assert (done.addon_rows, done.addon_products, done.trade_rows) == (2, 2, 0)
    assert (done.rows_before, done.rows_after) == (3, 1)


def test_no_add_on_is_left_in_the_living_data() -> None:
    """From the first run after the rule, the committed snapshot holds none."""
    root = Path(__file__).resolve().parents[1]
    runs = (root / "data" / "runs.jsonl").read_text(encoding="utf-8").splitlines()
    if not any('"add-ons: ' in line for line in runs[-3:]):
        pytest.skip("no run under D-091 yet")
    with (root / "data" / "latest" / "snapshot.csv").open(newline="", encoding="utf-8") as f:
        left = [
            (r["store_id"], r["product_title"])
            for r in csv.DictReader(f)
            if title_reason(r["product_title"])
        ]
    assert left == []
