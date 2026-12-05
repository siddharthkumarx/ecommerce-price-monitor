"""US-dollar proof memory, committed in ``data/currency.json`` (D-060, INC-015).

    python -m pricemon.currency --seed --data data   # one-off, from data/runs.jsonl

Prices are only published as US dollars when a product page requested with
``country=US`` showed USD (JSON-LD ``priceCurrency`` or ``Shopify.currency``, D-006).
Until INC-015 every run read one product page per store for that, and product pages
are the requests Shopify rate-limits first. Now a store's proof is remembered:

* **Proven once,** then **re-proven weekly**, on the store's own weekday (a stable
  hash of its id, so about a seventh of the stores read a page each day).
* A proof is valid for ``PROOF_DAYS`` days. A re-proof that cannot be read (the page
  is rate-limited) leaves the store published on its still-valid proof and is tried
  again on the next run; once the proof is older than ``PROOF_DAYS`` the store is held
  (not published, last good rows kept) until a page shows USD again.
* **Change signals** make the stored proof unusable for the run, so the page is read
  at once: the store answered on another host than the one its proof was read on, or
  most of its prices moved at once (``fetch.SHIFT_SHARE``), as a currency switch would
  look. Neither costs a request: both come from the robots.txt and catalog reads.
* A page that shows another currency replaces the proof: the store is held (per-store
  ``currency`` hold) and its page is read again on every run until it shows USD.

The state is read by every shard (from the commit the run started on) and written by
the process step, which commits it with the rest of ``data/``. Only the stores'
pages update it; no other source can prove US dollars.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from pricemon.fetch import CurrencyPlan, StoreFetch

STATE_FILE = "currency.json"
PROOF_DAYS = 7
WEEKDAYS = 7


@dataclass
class Proof:
    """The latest product-page currency reading of one store."""

    proven_at: str  # UTC ISO of the run that read it
    currencies: list[str]
    host: str = ""
    handle: str | None = None
    run_id: str | None = None

    @property
    def usd(self) -> bool:
        return self.currencies == ["USD"]

    @property
    def day(self) -> date:
        return _parse(self.proven_at).date()


def slot_weekday(store_id: str) -> int:
    """The store's weekly re-proof day (0 = Monday), stable across runs."""
    digest = hashlib.sha256(f"currency|{store_id}".encode()).hexdigest()
    return int(digest, 16) % WEEKDAYS


def last_slot_day(store_id: str, day: date) -> date:
    """The latest re-proof day of the store on or before ``day``."""
    return day - timedelta(days=(day.weekday() - slot_weekday(store_id)) % WEEKDAYS)


@dataclass
class CurrencyState:
    stores: dict[str, Proof] = field(default_factory=dict)

    def valid(self, store_id: str, day: date) -> Proof | None:
        """The store's USD proof if it is still valid on ``day``."""
        proof = self.stores.get(store_id)
        if proof is None or not proof.usd:
            return None
        age = (day - proof.day).days
        return proof if 0 <= age <= PROOF_DAYS else None

    def due(self, store_id: str, day: date) -> str | None:
        """Why the store's product page must be read on ``day``; None if not due."""
        proof = self.stores.get(store_id)
        if proof is None:
            return "never proven"
        if not proof.usd:
            return f"last page showed {', '.join(proof.currencies) or 'no currency'}"
        if self.valid(store_id, day) is None:
            return f"proof of {proof.day.isoformat()} expired"
        if proof.day < last_slot_day(store_id, day):
            return "weekly re-proof"
        return None

    def plan(
        self, store_id: str, day: date, prev_prices: Mapping[int, int] | None = None
    ) -> CurrencyPlan:
        proof = self.valid(store_id, day)
        stored = self.stores.get(store_id)
        return CurrencyPlan(
            due=self.due(store_id, day),
            proof=proof.day.isoformat() if proof else None,
            proof_host=(stored.host or None) if stored else None,
            prev_prices=prev_prices,
        )

    def to_json(self) -> dict[str, Any]:
        return {sid: asdict(p) for sid, p in sorted(self.stores.items())}


def page_currencies(f: StoreFetch) -> list[str]:
    """Currencies the store's product page showed in this run (empty: no page read)."""
    return sorted(f.currencies)


def update_currency(state: CurrencyState, fetches: Iterable[StoreFetch], run_at: datetime) -> None:
    """Apply one run's product-page readings, in place. A store whose page was not read
    (or showed no currency) keeps its proof as it was."""
    stamp = _iso(run_at)
    run_id = run_at.strftime("%Y%m%dT%H%M%SZ")
    for f in fetches:
        seen = page_currencies(f)
        if not seen:
            continue  # no page read (proof not due, or the page was refused)
        state.stores[f.store_id] = Proof(
            proven_at=stamp,
            currencies=seen,
            host=f.served_host or f.host,
            handle=next((w.handle for w in f.witnesses if w.currencies or w.theme_currency), None),
            run_id=run_id,
        )


def keep_listed(state: CurrencyState, listed: set[str]) -> None:
    state.stores = {k: v for k, v in state.stores.items() if k in listed}


def seed_from_runs(runs: Iterable[Mapping[str, Any]]) -> CurrencyState:
    """The proof memory from the committed run log: for each store, the latest
    published run (ok or partial) in which it was read completely and its sampled
    product page showed exactly USD."""
    state = CurrencyState()
    for r in runs:
        if r.get("status") not in ("ok", "partial"):
            continue
        for s in r.get("stores") or []:
            if s.get("status") != "ok" or s.get("currencies") != ["USD"]:
                continue
            handle = next(
                (w.get("handle") for w in s.get("witnesses") or [] if w.get("currencies")), None
            )
            state.stores[str(s["store_id"])] = Proof(
                proven_at=str(r["started_at"]),
                currencies=["USD"],
                host=str(s.get("host") or ""),
                handle=handle,
                run_id=str(r.get("run_id") or ""),
            )
    return state


def load_prev_prices(snapshot: Path) -> dict[str, dict[int, int]]:
    """The live snapshot's prices: store id -> variant id -> cents (for the change
    signal). Empty when there is no snapshot."""
    out: dict[str, dict[int, int]] = {}
    if not snapshot.exists():
        return out
    with snapshot.open(encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            try:
                out.setdefault(row["store_id"], {})[int(row["variant_id"])] = int(
                    row["price_cents"]
                )
            except (KeyError, TypeError, ValueError):
                continue
    return out


def load_currency(data: Path) -> CurrencyState:
    """The committed proof memory; empty when missing or unreadable (every store's
    page is read, as before D-060)."""
    path = data / STATE_FILE
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        stores = {
            str(sid): Proof(**{k: v for k, v in p.items() if k in Proof.__annotations__})
            for sid, p in (raw.get("stores") or {}).items()
        }
    except (OSError, ValueError, TypeError, AttributeError):
        return CurrencyState()
    return CurrencyState(stores)


def save_currency(data: Path, state: CurrencyState, run_at: datetime | None = None) -> Path:
    path = data / STATE_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "updated_at": _iso(run_at) if run_at else None,
        "note": (
            "US-dollar proof per store (D-060): the latest product-page currency reading, "
            "written by every run; do not edit by hand."
        ),
        "stores": state.to_json(),
    }
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(path)
    return path


def _iso(t: datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def main(argv: list[str] | None = None) -> int:
    from pricemon.outputs import read_runs
    from pricemon.stores import load_stores

    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("--data", type=Path, default=Path("data"))
    p.add_argument("--stores", type=Path, default=Path("config/stores.yml"))
    p.add_argument("--seed", action="store_true", help="write the memory from runs.jsonl")
    a = p.parse_args(argv)
    if not a.seed:
        p.error("nothing to do: pass --seed")
    runs = read_runs(a.data, detail=True)  # the per-store reports (D-066)
    state = seed_from_runs(runs)
    if a.stores.exists():
        keep_listed(state, {s.id for s in load_stores(a.stores)})
    last = max((str(r["started_at"]) for r in runs if r.get("started_at")), default=None)
    save_currency(a.data, state, _parse(last) if last else None)
    print(f"{len(state.stores)} stores proven, written to {a.data / STATE_FILE}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
