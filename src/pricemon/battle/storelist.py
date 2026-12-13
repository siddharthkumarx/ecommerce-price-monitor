"""The battle store list and its five difficulty tiers (docs/battle.md, "The store list").

    python -m pricemon.battle.storelist build --vault DIR [--other DIR] --counts FILE
    python -m pricemon.battle.storelist counts --vault DIR --out proof/stores.json

The list lives in the vault (``f1/stores.yml``); the public repository keeps only its
counts per tier and category (``proof/stores.json``). A store enters only with a Terms
reading of ``no_ban`` from F1's own Terms pipeline (``pricemon.terms`` through recon,
the Terms check or the battle survey), kept with its date, and only on Shopify evidence
(``/products.json`` answered with a catalog when it was read).

Tiers, first match wins, from recorded evidence only:

* ``T5`` hard: answered 429 at our pace (a recon retry, a daily run, the survey), or a
  password or closed storefront, a headless front, ``/products.json`` switched off;
* ``T4`` other markets and currencies: the shop's country is not the US, or its
  currency (``/meta.json``) or the product page's currency is not US dollars;
* ``T2`` big catalogs: 2,000 products or more (deep paging);
* ``T3`` variants, sales and "was" prices: at least 3 variants per product, a variant
  count at recon's cap, or at least 30 % of variants on sale;
* ``T1`` small plain stores: the rest.

The command prints counts only; the list itself names stores and stays private.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
from collections import Counter
from dataclasses import asdict, dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import yaml

from pricemon.battle import vault

ROOT = Path(__file__).resolve().parents[3]
TIERS = ("T1", "T2", "T3", "T4", "T5")
TIER_TITLES = {
    "T1": "small plain stores",
    "T2": "big catalogs",
    "T3": "variants, sales and was prices",
    "T4": "other markets and currencies",
    "T5": "hard stores",
}
TARGET_STORES = 1000
MIN_PER_TIER = 150
BIG_PRODUCTS = 2000
VARIANTS_PER_PRODUCT = 3.0
SALE_SHARE = 0.30
OTHER = "other"
F1_CATEGORIES = (
    "apparel",
    "audio",
    "beauty",
    "coffee_tea",
    "fitness",
    "home_kitchen",
    "outdoor",
    "pet",
    "tech_accessories",
    "toys_kids",
)
# Candidate kinds of other battle folders mapped to F1's categories (anything else: other).
KIND_CATEGORY = {
    "apparel": "apparel",
    "fashion": "apparel",
    "footwear": "apparel",
    "sneakers": "apparel",
    "audio": "audio",
    "music gear": "audio",
    "beauty": "beauty",
    "coffee": "coffee_tea",
    "tea": "coffee_tea",
    "coffee gear": "coffee_tea",
    "fitness": "fitness",
    "home": "home_kitchen",
    "kitchen": "home_kitchen",
    "home kitchen": "home_kitchen",
    "outdoor": "outdoor",
    "pet": "pet",
    "tech accessories": "tech_accessories",
    "electronics": "tech_accessories",
    "toys kids": "toys_kids",
    "toys and kids": "toys_kids",
}
F1_TERMS_BY = "F1 Terms pipeline (pricemon.terms)"
# Kinds of other battle folders' sites that are no store (documentation, news, data,
# jobs, practice sites, ...): left out of the pool, the survey would only find them not
# to be Shopify stores.
_NOT_A_STORE = re.compile(
    r"\b(?:docs?|documentation|blog|data|datasets?|jobs?|careers?|positions|news|magazine|"
    r"newspaper|tabloid|airline|airport|university|telecom|club|league|federation|team|"
    r"broadcaster|radio|library|registry|directory|marketplace|gallery|changelog|examples|"
    r"guides|events?|listings?|portal|practice|demo|test|research|statistics|government|"
    r"bank|insurer|insurance|hotel|travel|rail|ticketing|cinema|restaurant|delivery|"
    r"estate|classifieds|podcast|newsletter|essays|journal|stories|hub|community|network|"
    r"site|company|publisher|reviews|scores|stats|streaming|olympics|comparison|agency|"
    r"lab|deals|search|database|api|sdk|framework|extension|plugin|addon|package|"
    r"operator|provider|theme|templates?|engine|wiki|whiteboard|metasearch|recipe|"
    r"articles|archive|software|developer|component|maker|tool site|q&a)\b",
    re.IGNORECASE,
)


# What another battle folder recorded about a site that makes it no candidate for F1's
# survey: a bot defence, a refused read, a store on another platform, no store platform.
_REFUSED = re.compile(
    r"\b(?:http (?:401|402|403|429)|challenge|captcha|unreachable|refused|"
    r"platform not recognised|platform unknown)\b",
    re.IGNORECASE,
)
OTHER_PLATFORMS = ("woocommerce", "bigcommerce", "magento")


def refusals(others: list[Path]) -> dict[str, str]:
    """Hosts the other battle folders recorded as protected, refusing, on another store
    platform or on none (bare host -> why). The survey leaves them out: a block is a
    result, never asked again, and F1 reads Shopify stores only."""
    out: dict[str, str] = {}
    for folder in others:
        for name in ("sites.yaml", "candidates.yaml"):
            p = folder / name
            if not p.is_file():
                continue
            raw = yaml.safe_load(p.read_text("utf-8")) or {}
            for key in ("sites", "skipped", "candidates"):
                for c in raw.get(key) or []:
                    if not isinstance(c, dict) or not c.get("host"):
                        continue
                    why = None
                    if c.get("tier") == "protected" or c.get("edge"):
                        why = "a bot defence"
                    elif str(c.get("category") or "").lower() in OTHER_PLATFORMS:
                        why = "another store platform"
                    elif _REFUSED.search(str(c.get("reason") or "")):
                        why = "a refused read or no store platform"
                    if why:
                        out.setdefault(bare(str(c["host"])), f"{folder.name}: {why}")
    return out


def store_like(kind: str | None) -> bool:
    """Whether another battle folder's site kind can be a store."""
    return bool(kind) and not _NOT_A_STORE.search(str(kind))


_OWN_429 = re.compile(r"retries exhausted: http 429|http 429, Retry-After \d+s too long")


def bare(host: str | None) -> str:
    h = (host or "").strip().lower().rstrip(".")
    return h.removeprefix("www.")


def store_id(host: str) -> str:
    """A stable private id for a battle store (never its name): ``b-`` and 10 hex."""
    return "b-" + hashlib.sha256(bare(host).encode()).hexdigest()[:10]


@dataclass
class Terms:
    result: str  # no_ban only on the list; ban or none_found for skipped candidates
    checked: str  # YYYY-MM-DD of the reading
    run: str  # the run that read it (recon-005, terms-002, survey-2026-12-12, ...)
    page: str | None = None
    by: str = F1_TERMS_BY


@dataclass
class BattleStore:
    host: str
    category: str
    tier: str
    tier_why: str
    terms: Terms
    features: dict[str, Any] = field(default_factory=dict)
    evidence: list[str] = field(default_factory=list)

    @property
    def id(self) -> str:
        return store_id(self.host)

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, **asdict(self)}

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> BattleStore:
        return cls(
            host=str(raw["host"]),
            category=str(raw.get("category") or OTHER),
            tier=str(raw["tier"]),
            tier_why=str(raw.get("tier_why") or ""),
            terms=Terms(**raw["terms"]),
            features=dict(raw.get("features") or {}),
            evidence=list(raw.get("evidence") or []),
        )


def assign_tier(f: dict[str, Any]) -> tuple[str, str]:
    """(tier, why) from a store's recorded features; first match wins."""
    if f.get("rate_limited"):
        return "T5", "answered 429 at our pace"
    if f.get("closed"):
        return "T5", "password or closed storefront"
    if f.get("products_json") is False:
        return "T5", "/products.json switched off or a headless front"
    page = set(f.get("page_currency") or [])
    country, currency = f.get("meta_country"), f.get("meta_currency")
    if (country and country != "US") or (currency and currency != "USD") or page - {"USD"}:
        return "T4", "other market or currency"
    products = int(f.get("products") or 0)
    if products >= BIG_PRODUCTS:
        return "T2", f"{BIG_PRODUCTS:,}+ products"
    variants = int(f.get("variants") or 0)
    if f.get("variants_capped") or (products and variants >= VARIANTS_PER_PRODUCT * products):
        return "T3", "many variants per product"
    sale = f.get("sale_share")
    if isinstance(sale, int | float) and sale >= SALE_SHARE:
        return "T3", "many variants on sale"
    return "T1", "small plain store"


# -- evidence ------------------------------------------------------------------------


def _day(meta: dict[str, Any]) -> str:
    return str(meta.get("started_utc") or meta.get("finished_utc") or "")[:10]


def recon_features(x: dict[str, Any]) -> dict[str, Any]:
    """The tier features recon recorded for one store (no product content)."""
    shown = set(x.get("jsonld_currency") or [])
    if x.get("shopify_currency"):
        shown.add(str(x["shopify_currency"]))
    return {
        "products": x.get("products"),
        "variants": x.get("variants"),
        "variants_capped": bool(x.get("variants_capped")),
        "meta_country": x.get("meta_country"),
        "meta_currency": x.get("meta_currency"),
        "page_currency": sorted(shown),
        "rate_limited": any(str(c).startswith("http 429") for c in x.get("retry_causes") or []),
        "products_json": bool(x.get("shopify")),
        "crawl_delay_s": x.get("crawl_delay_s"),
    }


@dataclass
class Evidence:
    """Every F1 reading of a host, from the committed public evidence."""

    readings: dict[str, dict[str, Any]] = field(default_factory=dict)  # bare host -> latest
    daily_429: Counter[str] = field(default_factory=Counter)  # bare host -> failed runs
    sale_share: dict[str, float] = field(default_factory=dict)  # bare host -> share
    daily_hosts: set[str] = field(default_factory=set)


def load_evidence(root: Path = ROOT) -> Evidence:
    ev = Evidence()
    runs: list[tuple[str, str, dict[str, Any], dict[str, Any]]] = []
    for pattern in ("recon-*/recon.json", "terms-*/terms.json"):
        for f in (root / "checks/results").glob(pattern):
            d = json.loads(f.read_text("utf-8"))
            runs += [(_day(d["meta"]), f.parent.name, d["meta"], x) for x in d["results"]]
    for day, run_id, _meta, x in sorted(runs, key=lambda r: (r[0], r[1])):
        host = bare(x.get("host") or x.get("domain"))
        if not host:
            continue
        cur = dict(ev.readings.get(host) or {})
        if x.get("check") == "terms":
            if x.get("terms"):  # a Terms check updates the reading, recon keeps the features
                cur.update(
                    terms=x["terms"], terms_page=x.get("terms_page"), _terms_day=day, _run=run_id
                )
        else:
            cur.update(x)
            cur["_features"] = recon_features(x)
            if x.get("terms"):
                cur["_terms_day"], cur["_run"] = day, run_id
        cur["_host"] = x.get("host") or cur.get("_host") or host
        cur.setdefault("_category", x.get("category"))
        ev.readings[host] = cur
    listed = yaml.safe_load((root / "config/stores.yml").read_text("utf-8"))["stores"]
    hosts = {s["id"]: bare(s["host"]) for s in listed}
    ev.daily_hosts = set(hosts.values())
    for f in (root / "data/runs").glob("*/*.json"):
        d = json.loads(f.read_text("utf-8"))
        for s in d.get("stores") or []:
            # The store's own catalog refused our pace (a run-wide halt or a refused
            # runner is the runner's limit, not the store's: INC-015, D-064).
            reason = str(s.get("reason") or "")
            if _OWN_429.match(reason) or reason.startswith("resting (rate-limited)"):
                ev.daily_429[bare(s.get("host"))] += 1
    snap = root / "data/latest/snapshot.csv"
    if snap.exists():
        on_sale: Counter[str] = Counter()
        total: Counter[str] = Counter()
        with snap.open(encoding="utf-8", newline="") as fh:
            for row in csv.DictReader(fh):
                h = hosts.get(row["store_id"])
                if not h:
                    continue
                total[h] += 1
                cmp, price = row.get("compare_at_cents"), row.get("price_cents")
                if cmp and price and int(cmp) > int(price):
                    on_sale[h] += 1
        ev.sale_share = {h: round(on_sale[h] / n, 3) for h, n in total.items() if n}
    return ev


def from_evidence(ev: Evidence) -> list[BattleStore]:
    """The stores whose latest F1 Terms reading is ``no_ban``, with their tiers."""
    out: list[BattleStore] = []
    for host, r in sorted(ev.readings.items()):
        if r.get("terms") != "no_ban" or not r.get("_features", {}).get("products_json"):
            continue
        feats = dict(r["_features"])
        evidence = [str(r.get("_run"))]
        if ev.daily_429.get(host):
            feats["rate_limited"] = True
            evidence.append(f"daily runs: 429 in {ev.daily_429[host]}")
        if host in ev.sale_share:
            feats["sale_share"] = ev.sale_share[host]
        if host in ev.daily_hosts:
            evidence.append("daily list")
        tier, why = assign_tier(feats)
        cat = str(r.get("_category") or OTHER)
        out.append(
            BattleStore(
                host=str(r["_host"]),
                category=cat if cat in F1_CATEGORIES else OTHER,
                tier=tier,
                tier_why=why,
                terms=Terms(
                    result="no_ban",
                    checked=str(r.get("_terms_day")),
                    run=str(r.get("_run")),
                    page=r.get("terms_page"),
                ),
                features=feats,
                evidence=evidence,
            )
        )
    return out


def candidate_pool(root: Path, ev: Evidence, others: list[Path]) -> list[dict[str, Any]]:
    """Every host the battle could survey: F1's candidates, its recon results and the
    candidates and sites of other battle folders of the vault, deduplicated, with the
    latest F1 Terms reading where there is one."""
    pool: dict[str, dict[str, Any]] = {}

    def add(host: str | None, category: str | None, source: str) -> None:
        h = bare(host)
        if not h or "." not in h:
            return
        entry = pool.setdefault(h, {"host": h, "category": OTHER, "sources": []})
        cat = KIND_CATEGORY.get(str(category or "").replace("_", " ").lower(), category)
        if entry["category"] == OTHER and cat in F1_CATEGORIES:
            entry["category"] = cat
        if source not in entry["sources"]:
            entry["sources"].append(source)

    cands = yaml.safe_load((root / "checks/candidates.yml").read_text("utf-8"))["categories"]
    for cat, rows in cands.items():
        for c in rows or []:
            add(c.get("domain"), cat, "f1 candidates")
    for host, r in ev.readings.items():
        add(r.get("_host") or host, r.get("_category"), "f1 recon")
    for folder in others:
        for name in ("candidates.yaml", "sites.yaml"):
            p = folder / name
            if not p.is_file():
                continue
            raw = yaml.safe_load(p.read_text("utf-8")) or {}
            for key in ("candidates", "sites", "skipped"):
                for c in raw.get(key) or []:
                    kind = c.get("kind") or c.get("category") if isinstance(c, dict) else None
                    if store_like(kind) and c.get("tier") != "practice":
                        add(c.get("host"), str(kind).split(",")[-1].strip(), folder.name)
    for h, entry in pool.items():
        reading = ev.readings.get(h)
        if reading and reading.get("terms"):
            entry["f1_terms"] = {"result": reading["terms"], "checked": reading.get("_terms_day")}
        entry["sources"].sort()
    return [pool[h] for h in sorted(pool)]


# -- files ---------------------------------------------------------------------------


def load(folder: Path) -> list[BattleStore]:
    raw = yaml.safe_load((folder / vault.STORES_FILE).read_text("utf-8")) or {}
    return [BattleStore.from_dict(s) for s in raw.get("stores") or []]


def save(folder: Path, stores: list[BattleStore], built: date, sources: list[str]) -> Path:
    path = folder / vault.STORES_FILE
    doc = {
        "version": 1,
        "built": built.isoformat(),
        "rule": "no_ban Terms readings from F1's own Terms pipeline only, with their dates",
        "sources": sources,
        "stores": [s.to_dict() for s in sorted(stores, key=lambda s: (s.tier, s.id))],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "# The F1 battle store list (private; docs/battle.md). Built by\n"
        "# python -m pricemon.battle.storelist; never copied into a public file.\n"
        + yaml.safe_dump(doc, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )
    return path


def counts(stores: list[BattleStore], built: str) -> dict[str, Any]:
    """The public part of the store list: counts per tier and category, nothing else."""
    tiers = Counter(s.tier for s in stores)
    cats = Counter(s.category for s in stores)
    by: dict[str, dict[str, int]] = {t: {} for t in TIERS}
    for s in stores:
        by[s.tier][s.category] = by[s.tier].get(s.category, 0) + 1
    return {
        "built": built,
        "rule": "Terms read no_ban by F1's own Terms pipeline, each with its date",
        "stores": len(stores),
        "target_stores": TARGET_STORES,
        "min_per_tier": MIN_PER_TIER,
        "tiers": {t: tiers.get(t, 0) for t in TIERS},
        "tier_titles": TIER_TITLES,
        "categories": dict(sorted(cats.items())),
        "by_tier_category": {t: dict(sorted(by[t].items())) for t in TIERS},
        "terms_checked_from": min((s.terms.checked for s in stores), default=None),
        "terms_checked_to": max((s.terms.checked for s in stores), default=None),
    }


def write_counts(path: Path, data: dict[str, Any]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, sort_keys=False) + "\n", encoding="utf-8")
    return path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="build the list from F1's committed evidence")
    b.add_argument("--vault", type=Path, required=True, help="the vault's f1 folder")
    b.add_argument("--other", type=Path, action="append", default=[], help="other battle folders")
    b.add_argument("--counts", type=Path, help="write the public counts here")
    b.add_argument("--built", default=datetime.now(UTC).date().isoformat())
    c = sub.add_parser("counts", help="write the public counts of the vault's list")
    c.add_argument("--vault", type=Path, required=True)
    c.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.cmd == "build":
        ev = load_evidence(ROOT)
        stores = from_evidence(ev)
        built = date.fromisoformat(args.built)
        save(args.vault, stores, built, ["checks/results (recon, terms)", "data/runs"])
        pool = candidate_pool(ROOT, ev, args.other)
        (args.vault / vault.CANDIDATES_FILE).write_text(
            "# The F1 battle candidate pool (private; docs/battle.md).\n"
            + yaml.safe_dump({"built": args.built, "candidates": pool}, sort_keys=False),
            encoding="utf-8",
        )
        data = counts(stores, args.built)
        if args.counts:
            write_counts(args.counts, data)
        print(f"store list: {len(stores)} stores; tiers {data['tiers']}; candidates {len(pool)}")
        return 0
    stores = load(args.vault)
    raw = yaml.safe_load((args.vault / vault.STORES_FILE).read_text("utf-8")) or {}
    write_counts(args.out, counts(stores, str(raw.get("built"))))
    print(f"store list counts: {len(stores)} stores")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
