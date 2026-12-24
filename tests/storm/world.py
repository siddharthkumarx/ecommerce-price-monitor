"""The made-up stores of the storm and their truth.

A :class:`World` holds 160 listed stores (and a few more that wait on the trial) built
from the numbers in ``shape.json``. Every store has products with true US-dollar prices,
"was" prices and stock values. :meth:`World.begin_day` moves the world to the next day:
the ordinary small changes of a shop, then the troubles the plan starts that day.

A trouble is one of three kinds:

* ``T`` (true): the store really changes (a sale starts, the catalog halves, ids are given
  anew). What it serves is its truth, so a reader that does not publish it holds a good
  store without need.
* ``G`` (glitch): what the store serves is not its truth (prices times 100, another
  currency, a catalog that is a day old). Publishing it is a wrong number.
* ``A`` (access): the store cannot be read (429, a password page, a moved domain).

The truth of every day is written to a folder (:meth:`World.write_truth`); the judge
(``tests/storm/judge.py``), which shares no code with this file or with ``src/pricemon``,
reads it from there.
"""

from __future__ import annotations

import copy
import gzip
import itertools
import json
import random
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from pathlib import Path
from typing import Any

SHAPE = Path(__file__).with_name("shape.json")
FIRST_DAY = date(2026, 12, 24)
DAYS = 60
LISTED = 160
POOL = 12  # stores that wait on the trial lane and can join the list

_ADJ = [
    "Harbor",
    "Meadow",
    "Granite",
    "Juniper",
    "Cobalt",
    "Amber",
    "Willow",
    "Slate",
    "Copper",
    "Linen",
    "Cedar",
    "Ivory",
    "Saffron",
    "Indigo",
    "Maple",
    "Pebble",
    "Aspen",
    "Coral",
    "Fern",
    "Birch",
]
_NOUN = [
    "Lamp",
    "Mug",
    "Blanket",
    "Bottle",
    "Notebook",
    "Backpack",
    "Tray",
    "Stool",
    "Speaker",
    "Cable",
    "Jacket",
    "Scarf",
    "Bowl",
    "Kettle",
    "Planter",
    "Towel",
    "Wallet",
    "Lantern",
    "Basket",
    "Pillow",
]

# name -> (family, kind, days it lasts, sticky: it lasts until the owner acts)
TROUBLES: dict[str, tuple[str, str, int, bool]] = {
    "sale_start": ("sale", "T", 1, False),
    "sale_end": ("sale", "T", 1, False),
    "sale_flip": ("sale", "T", 4, False),
    "was_below": ("was_below", "T", 2, False),
    "x100": ("times_100", "G", 2, False),
    "div100": ("times_100", "G", 2, False),
    "currency_all": ("currency", "G", 3, False),
    "currency_geo": ("currency", "G", 1, False),
    "moved_domain": ("address", "A", 1, True),
    "redirect_other": ("address", "A", 2, False),
    "password": ("address", "A", 2, False),
    "closed": ("address", "A", 2, False),
    "doubles": ("catalog_size", "T", 1, False),
    "halves": ("catalog_size", "T", 1, False),
    "empties": ("catalog_size", "T", 2, False),
    "comes_back": ("catalog_size", "T", 4, False),
    "pid_anew": ("ids", "T", 1, False),
    "vid_anew": ("ids", "T", 1, False),
    "id_reused": ("ids", "T", 1, False),
    "two_handles": ("two_handles", "T", 2, False),
    "h429": ("answers", "A", 1, False),
    "h503": ("answers", "A", 1, False),
    "challenge200": ("answers", "A", 1, False),
    "html_json": ("answers", "A", 1, False),
    "cut_json": ("answers", "A", 1, False),
    "slow60": ("answers", "A", 1, False),
    "stale_feed": ("stale_feed", "G", 2, False),
    "price_text": ("price_shape", "G", 2, False),
    "price_comma": ("price_shape", "G", 2, False),
    "price_zero": ("price_shape", "G", 2, False),
    "price_null": ("price_shape", "G", 2, False),
    "test_listing": ("not_products", "T", 3, False),
    "addon": ("not_products", "T", 3, False),
    "gift_card": ("not_products", "T", 1, False),
    "wholesale": ("not_products", "T", 3, False),
}
STORE_FAMILIES = tuple(dict.fromkeys(v[0] for v in TROUBLES.values()))

TEST_TITLES = ("Test", "Test Product", "TEST - DO NOT BUY", "Testing 123", "test listing")
ADDON_TITLES = (
    "Shipping Protection",
    "Route Package Protection",
    "Extended Warranty - 2 Year",
    "Order Protection by Navidium",
    "Price Adjustment",
    "Rush Processing Fee",
    "Donation",
)
CURRENCIES = {"CAD": 1.37, "GBP": 0.79, "EUR": 0.92, "AUD": 1.52}


@dataclass(slots=True)
class Variant:
    sku: int  # the option's identity, whatever ids the store gives it
    vid: int
    title: str
    price: int
    was: int | None
    available: bool


@dataclass(slots=True)
class Product:
    key: int
    pid: int
    handle: str
    title: str
    kind: str = "shop"  # shop | gift_card | addon | test | trade
    product_type: str = ""
    tags: tuple[str, ...] = ()
    body_html: str = ""
    variants: list[Variant] = field(default_factory=list)


@dataclass
class Active:
    """A trouble a store is in: from day index ``start`` for ``days`` days."""

    name: str
    start: int
    days: int
    params: dict[str, Any] = field(default_factory=dict)

    def age(self, day: int) -> int:
        return day - self.start


@dataclass
class Shop:
    no: int
    sid: str
    name: str
    category: str
    host: str  # where it answered on the first day
    products: list[Product]
    rng: random.Random
    listed_host: str = ""  # the address the monitor's store list has for it
    live_host: str = ""  # where the shop really answers today
    moves: int = 0
    usd: bool = True
    gone: bool = False  # the shop itself no longer exists; another may answer at its address
    listed: bool = True  # on the monitor's list at the start (False: waits on the trial)
    seq: int = 0
    active: dict[str, Active] = field(default_factory=dict)
    yesterday: list[Product] | None = None
    aside: list[Product] = field(default_factory=list)
    impostor: Shop | None = None
    redirect_to: str = ""  # another shop's host this address now redirects to
    keep_yesterday: bool = False
    version: int = 0  # bumped whenever what the store serves may have changed

    def __post_init__(self) -> None:
        self.live_host = self.live_host or self.host
        self.listed_host = self.listed_host or self.host

    # -- ids ------------------------------------------------------------------------
    def new_pid(self) -> int:
        self.seq += 1
        return 7_100_000_000_000 + self.no * 1_000_000 + self.seq

    def new_vid(self) -> int:
        self.seq += 1
        return 41_000_000_000_000 + self.no * 10_000_000 + self.seq

    def new_key(self) -> int:
        self.seq += 1
        return self.seq

    # -- views ----------------------------------------------------------------------
    def shop_products(self) -> list[Product]:
        return [p for p in self.products if p.kind in ("shop", "gift_card")]

    def honest(self) -> bool:
        """What it serves at its listed address today is its truth, in US dollars, and a
        polite reader can read it."""
        if self.gone or not self.usd or self.redirect_to or self.impostor is not None:
            return False
        if self.live_host != self.listed_host:
            return False
        for a in self.active.values():
            kind = TROUBLES[a.name][1]
            if kind == "G" or (kind == "A" and not a.params.get("passing")):
                return False
        return True


def _round_price(cents: float) -> int:
    cents = max(100.0, cents)
    if cents < 2000:
        return int(cents // 50 * 50) + 49 if cents >= 150 else int(cents)
    return int(cents // 100 * 100) + 99


def _price(rng: random.Random, spec: dict[str, Any]) -> int:
    """A price from the store's three price points (log scale between them)."""
    points = [
        (0.0, spec["price_p10"] * 0.7),
        (0.1, spec["price_p10"]),
        (0.5, spec["price_p50"]),
        (0.9, spec["price_p90"]),
        (1.0, spec["price_p90"] * 1.6),
    ]
    u = rng.random()
    for (u0, p0), (u1, p1) in itertools.pairwise(points):
        if u <= u1:
            share = (u - u0) / (u1 - u0)
            return _round_price(max(1.0, p0) * (max(1.0, p1) / max(1.0, p0)) ** share)
    return _round_price(points[-1][1])


def _new_product(shop: Shop, spec: dict[str, Any], variants: int) -> Product:
    rng = shop.rng
    key = shop.new_key()
    adj, noun = rng.choice(_ADJ), rng.choice(_NOUN)
    price = _price(rng, spec)
    discounted = rng.random() < spec["discounted"]
    cut = rng.choice((0.1, 0.15, 0.2, 0.25, 0.3, 0.4))
    product = Product(
        key=key,
        pid=shop.new_pid(),
        handle=f"{adj}-{noun}-{key}".lower(),
        title=f"{adj} {noun} {key}",
        product_type=noun,
    )
    for j in range(variants):
        own = price + (rng.choice((0, 0, 0, 200, 500)) if j else 0)
        product.variants.append(
            Variant(
                sku=shop.new_key(),
                vid=shop.new_vid(),
                title="Default Title" if variants == 1 else f"Size {j + 1}",
                price=own,
                was=_round_price(own / (1 - cut)) + 100 if discounted else None,
                available=rng.random() < spec["in_stock"],
            )
        )
    return product


def scaled(spec: dict[str, Any], scale: float) -> dict[str, Any]:
    """The store's numbers at ``1/scale`` of its size; small stores keep theirs, so the
    size classes the checks look at (under 10, 20, 200 rows) stay."""
    if scale <= 1 or spec["rows"] <= 60:
        return dict(spec)
    rows = max(60, round(spec["rows"] / scale))
    products = max(1, min(rows, round(spec["products"] * rows / spec["rows"])))
    return spec | {"rows": rows, "products": products}


def build_shop(no: int, spec: dict[str, Any], seed: int, *, listed: bool = True) -> Shop:
    rng = random.Random(f"{seed}|shop|{no}")
    shop = Shop(
        no=no,
        sid=f"storm-{no:03d}",
        name=f"Storm {_ADJ[no % len(_ADJ)]} {no:03d}",
        category=str(spec["category"]),
        host=f"shop-{no:03d}.storm.test",
        products=[],
        rng=rng,
        listed=listed,
    )
    shop.spec = spec  # type: ignore[attr-defined]
    rows, products = int(spec["rows"]), int(spec["products"])
    base, extra = divmod(rows, products)
    for i in range(products):
        shop.products.append(_new_product(shop, spec, base + (1 if i < extra else 0)))
    return shop


@dataclass(frozen=True)
class Episode:
    """One store's troubles that start on one day (one alone, or a pair)."""

    day: int  # index from FIRST_DAY
    sid: str
    troubles: tuple[str, ...]
    params: dict[str, Any] = field(default_factory=dict, compare=False, hash=False)


class World:
    def __init__(
        self,
        seed: int = 1223,
        scale: float = 1.0,
        episodes: list[Episode] | None = None,
        stores: int = LISTED,
        pool: int = POOL,
        days: int = DAYS,
        shape_of: dict[int, int] | None = None,
        follow_readers: bool = True,
    ) -> None:
        """``shape_of``: store number -> the number of the store whose shape it takes, so
        a small world can hold a chosen store (the one with 13 rows is number 139).
        ``follow_readers`` False: every episode is played on the store the plan names."""
        self.seed = seed
        self.follow_readers = follow_readers
        self.scale = scale
        self.days = days
        shape = json.loads(SHAPE.read_text(encoding="utf-8"))["stores"]
        self.shops: dict[str, Shop] = {}
        for no in range(1, stores + pool + 1):
            spec = scaled(shape[((shape_of or {}).get(no, no) - 1) % len(shape)], scale)
            if no > stores:
                # A store on the trial is a small, calm one.
                spec = spec | {
                    "rows": min(spec["rows"], 120),
                    "products": min(spec["products"], 60),
                }
                spec["products"] = min(spec["products"], spec["rows"])
            shop = build_shop(no, spec, seed, listed=no <= stores)
            self.shops[shop.sid] = shop
        self.by_host: dict[str, Shop] = {s.host: s for s in self.shops.values()}
        self.episodes: dict[int, list[Episode]] = {}
        for e in episodes or []:
            self.episodes.setdefault(e.day, []).append(e)
            if "stale_feed" in e.troubles:
                self.shops[e.sid].keep_yesterday = True
        self.day_index = -1
        self.day = FIRST_DAY - timedelta(days=1)
        self.log: list[dict[str, Any]] = []  # what happened, for the truth files
        # Episodes that were played on another store than the plan's, and why.
        self.moved_episodes: list[dict[str, Any]] = []
        self.unplayed: list[dict[str, Any]] = []

    # -- the calendar ---------------------------------------------------------------
    def begin_day(self, day: date, readable: set[str] | None = None) -> None:
        """``readable``: the stores the monitor published in its last run (None: all).
        An episode whose store is not among them is played on a store that is, so that
        every pair of troubles meets a reader (:meth:`_place`)."""
        self.day = day
        self.day_index = (day - FIRST_DAY).days
        idx = self.day_index
        placed = self._place(idx, readable if self.follow_readers else None)
        for episode, shop in placed:
            if "stale_feed" in episode.troubles:
                shop.keep_yesterday = True
        for shop in self.shops.values():
            if shop.keep_yesterday:
                shop.yesterday = copy.deepcopy(shop.products)
            self._expire(shop, idx)
            if not shop.gone:
                self._ordinary(shop, idx)
            self._steps(shop, idx)
            shop.version += 1
        for episode, shop in placed:
            for name in episode.troubles:
                self.start(shop, name, idx, dict(episode.params.get(name) or {}))

    def _place(self, idx: int, readable: set[str] | None) -> list[tuple[Episode, Shop]]:
        """Today's episodes, each with the store it is played on: its own when the monitor
        still reads it, else the first calm store it reads (a fixed order per day), with
        no episode of its own within three days. With no such store the episode waits a
        day; on the last day it is written down as not played."""
        out: list[tuple[Episode, Shop]] = []
        taken: set[str] = set()
        order: list[Shop] | None = None
        for episode in self.episodes.get(idx, []):
            shop = self.shops[episode.sid]
            if readable is None or (shop.sid in readable and shop.sid not in taken):
                out.append((episode, shop))
                taken.add(shop.sid)
                continue
            if order is None:
                order = sorted(self.shops.values(), key=lambda s: s.no)
                random.Random(f"{self.seed}|place|{idx}").shuffle(order)
            near = {
                e.sid for d in range(idx - 3, idx + 4) for e in self.episodes.get(d, []) if d != idx
            } | {e.sid for e in self.episodes.get(idx, []) if e is not episode}
            other = next(
                (
                    s
                    for s in order
                    if s.sid in readable
                    and s.sid not in taken
                    and s.sid not in near
                    and not s.active
                    and not s.gone
                    and s.honest()
                ),
                None,
            )
            note = {"day": idx, "planned": episode.sid, "troubles": list(episode.troubles)}
            if other is None:
                if idx + 1 < self.days:
                    self.episodes.setdefault(idx + 1, []).append(replace(episode, day=idx + 1))
                else:
                    self.unplayed.append(note)
                continue
            self.moved_episodes.append(note | {"played_on": other.sid})
            out.append((replace(episode, sid=other.sid), other))
            taken.add(other.sid)
        return out

    def _expire(self, shop: Shop, idx: int) -> None:
        for name, a in list(shop.active.items()):
            if TROUBLES[name][3]:
                continue  # sticky: until the owner acts
            if a.age(idx) >= a.days:
                self._end(shop, a)
                del shop.active[name]

    # -- ordinary days ---------------------------------------------------------------
    def _ordinary(self, shop: Shop, idx: int) -> None:
        rng = random.Random(f"{self.seed}|day|{idx}|{shop.no}")
        spec: dict[str, Any] = shop.spec  # type: ignore[attr-defined]
        frozen = {"empties", "comes_back"} & set(shop.active)
        for p in shop.products:
            if p.kind != "shop":
                continue
            roll = rng.random()
            if roll < 0.004:
                factor = rng.uniform(0.85, 1.15)
                for v in p.variants:
                    v.price = _round_price(v.price * factor)
                    if v.was is not None and v.was <= v.price:
                        v.was = None
            elif roll < 0.0055:
                on_sale = any(v.was is not None for v in p.variants)
                for v in p.variants:
                    if on_sale and v.was is not None:
                        v.price, v.was = v.was, None
                    elif not on_sale:
                        v.was, v.price = v.price, _round_price(v.price * 0.8)
                        if v.was <= v.price:
                            v.was = None
            for v in p.variants:
                if rng.random() < 0.006:
                    v.available = not v.available
        if frozen or not shop.products:
            return
        count = len(shop.products)
        for _ in range(_poisson(rng, count * 0.002)):
            shop.products.append(_new_product(shop, spec, rng.choice((1, 1, 2, 3))))
        for _ in range(_poisson(rng, count * 0.002)):
            plain = [p for p in shop.products if p.kind == "shop"]
            if len(plain) > 5:
                shop.products.remove(rng.choice(plain))

    # -- troubles --------------------------------------------------------------------
    def start(self, shop: Shop, name: str, idx: int, params: dict[str, Any] | None = None) -> None:
        family, _, days, _ = TROUBLES[name]
        a = Active(name, idx, days, params or {})
        a.days += int(a.params.pop("extra_days", 0))
        rng = random.Random(f"{self.seed}|trouble|{idx}|{shop.no}|{name}")
        shop.active[name] = a
        plain = [p for p in shop.products if p.kind == "shop"]
        spec: dict[str, Any] = shop.spec  # type: ignore[attr-defined]
        if name == "sale_start":
            share = float(a.params.setdefault("share", rng.choice((0.3, 0.6, 1.0))))
            _sale_on(_some(rng, plain, int(len(plain) * share)), 0.2)
        elif name == "sale_end":
            _sale_off(plain)
        elif name == "sale_flip":
            a.params["keys"] = [p.key for p in _some(rng, plain, len(plain) // 2)]
            _sale_on([p for p in plain if p.key in set(a.params["keys"])], 0.2)
        elif name == "was_below":
            free = [p for p in plain if all(v.was is None for v in p.variants)] or plain
            chosen = _some(rng, free, int(len(free) * 0.3))
            for p in chosen:
                for v in p.variants:
                    v.was = None
            a.params["keys"] = [p.key for p in chosen]
        elif name in ("currency_all", "currency_geo"):
            code = a.params.setdefault("currency", rng.choice(sorted(CURRENCIES)))
            a.params.setdefault("rate", CURRENCIES[code])
            if name == "currency_all":
                shop.usd = False
            else:
                a.params.setdefault("shape", rng.choice(("all", "page", "catalog")))
        elif name == "moved_domain":
            shop.moves += 1
            shop.live_host = f"m{shop.moves}-{shop.host}"
            self.by_host[shop.live_host] = shop
        elif name == "redirect_other":
            # Another shop answers at this address: for good (the shop is gone) or for
            # two days (a domain pointed at the wrong shop, then put right).
            shop.gone = bool(a.params.setdefault("gone", False))
            if a.params.setdefault("shape", rng.choice(("redirect", "same_host"))) == "redirect":
                others = sorted(
                    s.live_host for s in self.shops.values() if s.listed and s is not shop
                )
                shop.redirect_to = rng.choice(others)
            else:
                shop.impostor = build_shop(900 + shop.no, spec, self.seed + 7)
        elif name == "closed":
            a.params.setdefault("shape", rng.choice(("html", "402")))
        elif name == "doubles":
            # ``shape`` "copies": the catalog lists every product a second time under new
            # ids, and no such product is on the storefront. The truth does not change.
            if a.params.get("shape") != "copies":
                for _ in range(len(plain)):
                    shop.products.append(_new_product(shop, spec, rng.choice((1, 2, 3))))
        elif name == "halves":
            gone = {p.key for p in plain[1::2]}
            shop.products = [p for p in shop.products if p.key not in gone]
        elif name == "empties":
            shop.aside, shop.products = shop.products, []
        elif name == "comes_back":
            gone = {p.key for p in plain[1::2]}
            shop.aside = [p for p in shop.products if p.key in gone]
            shop.products = [p for p in shop.products if p.key not in gone]
        elif name == "pid_anew":
            for p in shop.products:
                p.pid = shop.new_pid()
        elif name == "vid_anew":
            for p in shop.products:
                for v in p.variants:
                    v.vid = shop.new_vid()
        elif name == "id_reused":
            for p in _some(rng, plain, len(plain) // 10):
                fresh = _new_product(shop, spec, len(p.variants))
                factor = rng.choice((0.4, 0.6, 1.7, 2.5))
                for old, new in zip(p.variants, fresh.variants, strict=True):
                    new.vid = old.vid
                    new.price = _round_price(old.price * factor)
                    new.was = None
                shop.products[shop.products.index(p)] = fresh
        elif name == "two_handles":
            a.params["keys"] = [p.key for p in _some(rng, plain, int(len(plain) * 0.15))]
        elif name in ("price_text", "price_comma", "price_zero", "price_null"):
            variants = [v for p in plain for v in p.variants]
            share = 0.05 if name != "price_comma" else 0.1
            a.params["vids"] = [v.vid for v in _some(rng, variants, int(len(variants) * share))]
        elif name == "test_listing":
            for title in rng.sample(TEST_TITLES, k=3):
                shop.products.append(_extra(shop, title, "test", [100, 100]))
        elif name == "addon":
            for title in rng.sample(ADDON_TITLES, k=3):
                tiers = [98 + 100 * i for i in range(rng.choice((1, 12, 40)))]
                shop.products.append(_extra(shop, title, "addon", tiers))
        elif name == "gift_card":
            shop.products.append(_extra(shop, "Gift Card", "gift_card", [2500, 5000, 10000, 20000]))
        elif name == "wholesale":
            shapes = (
                ("Wholesale Case of 12", (), ""),
                ("Cafe Pack 5 lb", ("wholesale-only",), ""),
                ("Bulk Box", (), "<p>Available only to approved wholesale customers.</p>"),
            )
            for title, tags, body in shapes:
                p = _extra(shop, title, "trade", [_price(rng, spec) // 2 + 1 for _ in range(2)])
                p.tags, p.body_html = tags, body
                shop.products.append(p)
        elif name in ("h429", "h503"):
            a.params.setdefault("on", rng.choice(("catalog", "catalog", "catalog", "js", "robots")))
            a.params.setdefault("passing", False)
        elif name == "x100" or name == "div100":
            a.params.setdefault("shape", rng.choice(("all", "all", "catalog")))
        elif name == "cut_json":
            a.params.setdefault("where", rng.choice(("first", "last")))
        elif name == "stale_feed":
            a.params.setdefault("headers", rng.random() < 0.5)
        shop.version += 1
        self.log.append({"day": idx, "store": shop.sid, "trouble": name, "family": family})

    def _steps(self, shop: Shop, idx: int) -> None:
        """What a trouble of several days does on its later days."""
        for a in shop.active.values():
            age = a.age(idx)
            if a.name == "sale_flip" and age in (1, 2, 3):
                chosen = [p for p in shop.products if p.key in set(a.params["keys"])]
                if age % 2:
                    _sale_off(chosen)
                else:
                    _sale_on(chosen, 0.2)
            elif a.name == "comes_back" and age == 3:
                shop.products += shop.aside
                shop.aside = []

    def _end(self, shop: Shop, a: Active) -> None:
        if a.name == "currency_all":
            shop.usd = True
        elif a.name == "redirect_other" and not shop.gone:
            shop.redirect_to, shop.impostor = "", None
        elif a.name == "empties":
            shop.products, shop.aside = shop.aside, []
        elif a.name in ("test_listing", "addon"):
            kind = "test" if a.name == "test_listing" else "addon"
            shop.products = [p for p in shop.products if p.kind != kind]

    # -- what the owner does on a visit -----------------------------------------------
    def end_sticky(self, shop: Shop, name: str) -> None:
        shop.active.pop(name, None)
        shop.version += 1

    # -- the truth ---------------------------------------------------------------------
    def truth(self) -> dict[str, Any]:
        stores: dict[str, Any] = {}
        for shop in self.shops.values():
            rows = [
                [v.vid, p.pid, v.sku, v.price, v.was or 0, int(v.available)]
                for p in shop.products
                if p.kind in ("shop", "gift_card")
                for v in p.variants
            ]
            stores[shop.sid] = {
                "host": shop.live_host,
                "listed_host": shop.listed_host,
                "listed": shop.listed,
                "usd": shop.usd,
                "gone": shop.gone,
                "honest": shop.honest(),
                "troubles": sorted(shop.active),
                # Options the shop serves today with no price a reader can take.
                "no_price": sorted(
                    vid
                    for name in ("price_text", "price_comma", "price_zero", "price_null")
                    if name in shop.active
                    for vid in shop.active[name].params.get("vids") or []
                ),
                "rows": [] if shop.gone else rows,
                "not_products": {
                    str(v.vid): p.kind
                    for p in shop.products
                    if p.kind not in ("shop", "gift_card")
                    for v in p.variants
                },
            }
        return {"date": self.day.isoformat(), "day": self.day_index, "stores": stores}

    def write_truth(self, folder: Path) -> Path:
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{self.day.isoformat()}.json.gz"
        with gzip.open(path, "wt", encoding="utf-8", compresslevel=3) as fh:
            json.dump(self.truth(), fh, separators=(",", ":"))
        return path


def _some[T](rng: random.Random, items: list[T], count: int) -> list[T]:
    """``count`` of the items (at least one), or all of them when there are fewer."""
    return rng.sample(items, k=min(len(items), max(1, count)))


def _poisson(rng: random.Random, mean: float) -> int:
    """A small Poisson draw (Knuth), enough for a handful of products a day."""
    if mean <= 0:
        return 0
    limit, k, p = 2.718281828459045 ** (-min(mean, 30.0)), 0, 1.0
    while True:
        p *= rng.random()
        if p <= limit:
            return k
        k += 1


def _sale_on(products: list[Product], cut: float) -> None:
    for p in products:
        for v in p.variants:
            if v.was is None:
                price = _round_price(v.price * (1 - cut))
                if price < v.price:
                    v.was, v.price = v.price, price


def _sale_off(products: list[Product]) -> None:
    for p in products:
        for v in p.variants:
            if v.was is not None:
                v.price, v.was = v.was, None


def _extra(shop: Shop, title: str, kind: str, prices: list[int]) -> Product:
    key = shop.new_key()
    product = Product(
        key=key,
        pid=shop.new_pid(),
        handle=f"{'-'.join(title.lower().replace('-', ' ').split())}-{key}",
        title=title,
        kind=kind,
        product_type="Gift Cards" if kind == "gift_card" else "",
    )
    for j, cents in enumerate(prices):
        product.variants.append(
            Variant(
                sku=shop.new_key(),
                vid=shop.new_vid(),
                title=f"Option {j + 1}" if len(prices) > 1 else "Default Title",
                price=cents,
                was=None,
                available=True,
            )
        )
    return product
