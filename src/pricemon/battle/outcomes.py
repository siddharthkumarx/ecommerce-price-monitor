"""One store's battle outcome, and the checks that flag a bug (docs/battle.md, "Outcomes").

The collector's own result (``StoreFetch``: status, reason, request log) and the
process step's per-store checks (validation, the batch guard's store holds) decide the
outcome; nothing here reads a page. First match wins:

==================  ===============================================================
``crash``           an "unexpected error" in the collector or in validation, or an
                    exception in the battle's own code around it
``ok``              read and checked: the daily run would publish it
``wrong_currency``  read, then held by the guard: the product page showed another
                    currency (D-006)
``held``            read, then held by a check: second source disagreed or missing,
                    currency not proven, content screen, host outside config, robots
                    disallowing the second source, a validation or guard hold
``rate_limited``    429 at our pace (retries out, a Retry-After too long, the second
                    source refused, the runner refused)
``blocked``         a challenge, captcha, 401 or 403 page, or the challenge breaker
``closed``          a password page, 402, or a storefront that does not answer
                    (robots.txt unreachable, a redirect loop)
``no_products_json``  ``/products.json`` refused by robots.txt, missing, or not a
                    catalog on page 1 (switched off, a headless front)
``parse_error``     a later catalog page answered 200 with something that is not a
                    catalog
``partial``         the catalog read in part: a later page failed, more than 40 pages,
                    or the shard's time budget ended inside the store
``not_reached``     the shard's time budget ended before the store's first request
==================  ===============================================================

Flags are the bugs the battle looks for; every one is written to the vault with the
store, and counted in public by kind and tier:

* ``crash`` (bug): see above.
* ``unclassified`` (bug): a collector reason no rule above knows (a new failure the
  battle, the alert and the run record cannot name).
* ``unfinished`` (bug): a store left waiting for a deferred check after the shard.
* ``published_non_usd`` (bug): published while the page read showed another currency.
* ``currency_suspect`` (review): published, the shop's own currency (its survey) is not
  US dollars, and the page's JSON-LD prices disagree with the catalog.
* ``catalog_cut`` (review): published with under half the products the survey counted.
* ``empty_published`` (review): published with no priced row.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable
from typing import Any

from pricemon.fetch import CONVERTED, HOST_OUTSIDE_CONFIG, RUNNER_REFUSED, UNEXPECTED, StoreFetch

OUTCOMES = (
    "ok",
    "partial",
    "rate_limited",
    "blocked",
    "closed",
    "no_products_json",
    "parse_error",
    "wrong_currency",
    "held",
    "crash",
    "not_reached",
)
# Outcomes that are a result of the store, not of the battle's own capacity.
REACHED = tuple(o for o in OUTCOMES if o != "not_reached")
BUG_FLAGS = ("crash", "unclassified", "unfinished", "published_non_usd")
REVIEW_FLAGS = ("currency_suspect", "catalog_cut", "empty_published")
FLAGS = BUG_FLAGS + REVIEW_FLAGS

_PAGE = re.compile(r"^/products\.json page (\d+): http (\d+), not a catalog")
_RATE = re.compile(r"\bhttp 429\b|Retry-After|rate-limited|edge throttling")


def _rule(reason: str, f: StoreFetch) -> tuple[str, str]:
    """(outcome, detail) for a failed store, from its reason; ("", "") when no rule
    knows it."""
    if reason.startswith(UNEXPECTED):
        return "crash", "unexpected error"
    if reason.startswith(RUNNER_REFUSED) or "the runner was refused" in reason:
        return "rate_limited", "runner refused (catalog 429 from 5 stores in a row)"
    if "time budget" in reason:
        return (
            ("partial", "time budget ended in the store")
            if f.requests
            else (
                "not_reached",
                "time budget",
            )
        )
    if reason.startswith("blocked: storefront password page"):
        return "closed", "password page"
    if "stores answered challenge pages" in reason:
        return "blocked", "challenge breaker"
    if reason.startswith("blocked"):
        return "blocked", reason.split(" (", 1)[0].removeprefix("blocked: ")
    if re.search(r"\bhttp 402\b", reason):
        return "closed", "http 402"
    if _RATE.search(reason):
        return "rate_limited", "429"
    if reason.startswith("robots.txt unreachable"):
        return "closed", "robots.txt unreachable"
    if reason.startswith("http error"):
        return "closed", reason.removeprefix("http error: ")
    if reason.startswith("robots.txt disallows"):
        if "/products.json" in reason:
            return "no_products_json", "robots.txt disallows /products.json"
        return "held", "robots.txt disallows the second source"
    m = _PAGE.match(reason)
    if m:
        page, code = int(m.group(1)), m.group(2)
        if page == 1:
            return "no_products_json", f"page 1: http {code}"
        return ("parse_error" if code == "200" else "partial"), f"page {page}: http {code}"
    if "has more than" in reason and "pages" in reason:
        return "partial", "more than 40 catalog pages"
    if reason.startswith(HOST_OUTSIDE_CONFIG):
        return "held", "host outside config"
    if reason.startswith("no second-source check"):
        return "held", "second source not on the storefront"
    if reason.startswith("retries exhausted"):
        # A 5xx or a network error that outlasted its retries: where it stopped decides.
        kinds = [k for _, k, _ in f.request_log]
        if not kinds or kinds[-1] == "robots.txt":
            return "closed", "robots.txt unreachable"
        if kinds[-1] == "products.json":
            return ("partial" if f.pages > 1 else "no_products_json"), "catalog unreachable"
        return "held", "second source unreachable"
    return "", ""


def classify(f: StoreFetch, holds: Iterable[str] = ()) -> tuple[str, str]:
    """(outcome, detail) of one store after the shard and the process step's checks."""
    holds = list(holds)
    if f.status == "ok":
        currency = [h for h in holds if "currency proof shows" in h]
        if currency:
            return "wrong_currency", "page currency " + ", ".join(sorted(f.currencies))
        if holds:
            return "held", "guard hold"
        return "ok", f.currency_check or ""
    if f.status == "held":
        if (f.reason or "").startswith("held by a check"):
            return "held", "guard hold"
        if CONVERTED in (f.reason or ""):
            return "wrong_currency", "converted page, catalog in the shop's currency"
        return "held", "currency not proven"
    if f.status == "mismatch":
        return "held", "second source disagreed"
    if f.status == "excluded":
        return "held", "content screen"
    if f.status in ("resting", "quarantined"):
        return "held", f.status
    return _rule(f.reason or "", f)


def request_counts(f: StoreFetch) -> dict[str, dict[str, int]]:
    """Answers per request kind ("products.json": {"200": 3, "429": 1}), no URL."""
    out: dict[str, Counter[str]] = {}
    for _, kind, answer in f.request_log:
        out.setdefault(kind, Counter())[answer] += 1
    return {k: dict(sorted(v.items())) for k, v in sorted(out.items())}


def flags(f: StoreFetch, outcome: str, rows: int, features: dict[str, Any]) -> list[dict[str, str]]:
    """The bugs and review cases this store shows (empty for a clean result)."""
    out: list[dict[str, str]] = []

    def flag(kind: str, why: str) -> None:
        out.append({"kind": kind, "why": why})

    if outcome == "crash":
        flag("crash", f.reason or "exception")
    if outcome == "":
        flag("unclassified", f"{f.status}: {f.reason}")
    if f.witness_pending:
        flag("unfinished", "deferred check still pending after the shard")
    if outcome == "ok":
        shown = set(f.currencies)
        if shown and shown != {"USD"}:
            flag("published_non_usd", f"page showed {sorted(shown)}")
        own = features.get("meta_currency")
        if own and own != "USD" and f.jsonld_disagrees:
            flag("currency_suspect", f"shop currency {own}; JSON-LD prices differ")
        surveyed = int(features.get("products") or 0)
        if surveyed >= 250 and len(f.products) < surveyed / 2:
            flag("catalog_cut", f"{len(f.products)} products read, survey counted {surveyed}")
        if rows == 0:
            flag("empty_published", "no priced row")
    return out
