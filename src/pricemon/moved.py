"""Stores that moved to another address (D-082).

    python -m pricemon.moved --mark <store-id> --reason "<evidence>"
    python -m pricemon.moved --clear <store-id>
    python -m pricemon.moved --rebuild [--catalog work/fetch-1.json ...]

A store moved when its catalog or its product pages now answer from another host, or
when none of the options the data holds for it are in its catalog any more. Its old
rows are not its stock any more, so they must never be shown as current:

* the daily run marks it ``moved`` (the store's status in the run's detail file, and a
  note in the run log that the alert repeats for HQ), and closes its open rows that day
  without change events, as for a retired store;
* ``data/moved.json`` keeps it moved; it is not read and not counted as listed while
  its host in ``config/stores.yml`` is still the old one;
* it comes back only when its new address is set in ``config/stores.yml`` by hand, or,
  when a person finds it still at its address (its catalog changed in place), with
  ``--clear``: the next run reads it and its rows start again, counted as a new
  starting point.

``--mark`` records a move seen by a person (an outside check, the owner) with its
evidence. ``--rebuild`` applies this rule and the trade-only rule (D-083) to the
committed snapshot at once, then rewrites the status and the public feed: for the day a
move or the rule itself is found, instead of waiting for the next run.

A row whose state is older than its store's last successful read is never published as
current (:func:`unconfirmed`): a store read and published in a run keeps only the rows
that read saw, and a moved or retired store keeps none.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import tempfile
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass, replace
from datetime import UTC, date, datetime
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import urlsplit

import yaml

MOVED_FILE = "moved.json"
STATUS = "moved"
# A store's options all gone from its catalog counts as a move only from this many
# options in the data (the size from which the batch guard judges a store, D-062).
MIN_IDS = 20
# The request kinds whose answer from another host is a move (pricemon.polite.request_kind).
MOVE_KINDS = ("products.json", "product .js", "product page")
_VIA = re.compile(r"^(\d{3}) via (\S+)$")
_NOTE = re.compile(r"^(?P<sid>[^\s:]+): moved, (?P<rest>.*)$")
ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Moved:
    """One moved store: the host it moved from (its configured host then), the day it
    was marked, why, the run (or ``by hand``) that marked it, and the day a person
    found it still at its address and cleared it (``--clear``: read again there)."""

    host: str
    since: str
    reason: str
    marked_by: str
    cleared: str = ""


def site(host: str) -> str:
    """A host without its case and a leading ``www.``: ``www.a.com`` and ``a.com`` are
    one address (the configured host check of D-067 still tells them apart)."""
    h = host.strip().lower().rstrip(".")
    return h[4:] if h.startswith("www.") else h


def other_host(requested: str, final: str) -> bool:
    return bool(final) and site(requested) != site(final)


# -- what a request shows ---------------------------------------------------------


class _MetaRefresh(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.target: str | None = None
        self.noscript = 0

    def handle_endtag(self, tag: str) -> None:
        if tag == "noscript" and self.noscript:
            self.noscript -= 1

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "noscript":
            # A refresh for browsers without scripts ("enable JavaScript") is no move.
            self.noscript += 1
            return
        if tag != "meta" or self.target is not None or self.noscript:
            return
        a = {k.lower(): (v or "") for k, v in attrs}
        if a.get("http-equiv", "").lower() != "refresh":
            return
        m = re.search(r"url\s*=\s*['\"]?([^'\";\s]+)", a.get("content", ""), re.IGNORECASE)
        if m:
            self.target = m.group(1)


def refresh_host(html: str) -> str | None:
    """The host a page's ``<meta http-equiv="refresh">`` sends the shopper to, when it
    names one (a relative target stays on the store)."""
    parser = _MetaRefresh()
    try:
        parser.feed(html[:200_000])
    except Exception:  # an HTML parser error is no evidence either way
        return None
    target = parser.target or ""
    return urlsplit(target).hostname if target.startswith(("http://", "https://", "//")) else None


def answer(status: int, requested_url: str, final_url: str, kind: str, html: str = "") -> str:
    """The request log's answer for one response: the status code, and ``via <host>``
    when the answer came from another host, by an HTTP redirect or, for a product page,
    a refresh tag."""
    requested = urlsplit(requested_url).hostname or ""
    final = urlsplit(final_url).hostname or ""
    if other_host(requested, final):
        return f"{status} via {final}"
    if kind == "product page" and status == 200 and html:
        target = refresh_host(html)
        if target and other_host(requested, target):
            return f"{status} via {target}"
    return str(status)


def redirected(request_log: Iterable[Iterable[Any]]) -> tuple[str, str] | None:
    """(request kind, host) when one kind of catalog or product request answered from
    another host every time, from a store's request log; else None.

    Only a 200 answer counts: a block or challenge page served from another host (a
    403 via a bot wall) is a block, never a move. Every answer of that kind must have
    come from the same other host, and product pages need two such answers: one page
    sent to a marketplace or an app is not the store moving."""
    answers: dict[str, list[str]] = {}
    for entry in request_log:
        _, kind, ans = [*list(entry), None, None, None][:3]
        if kind in MOVE_KINDS:
            answers.setdefault(str(kind), []).append(str(ans or ""))
    for kind in MOVE_KINDS:
        got = answers.get(kind) or []
        hosts = set()
        for ans in got:
            m = _VIA.match(ans)
            if not m or m.group(1) != "200":
                break
            hosts.add(m.group(2))
        else:
            if len(hosts) == 1 and len(got) >= (2 if kind == "product page" else 1):
                return kind, hosts.pop()
    return None


class _Fetch(Protocol):
    @property
    def status(self) -> str: ...
    @property
    def reason(self) -> str | None: ...
    @property
    def served_host(self) -> str: ...
    @property
    def request_log(self) -> list[tuple[float, str, str]]: ...
    @property
    def products(self) -> list[dict[str, Any]]: ...


def mark_moved(f: Any, why: str) -> None:
    """Give a store read in this run the status ``moved`` and its reason. The status is
    not yet one of ``StoreFetch.status``'s values (``pricemon.fetch`` belongs to the
    f1-battle-1 branch until it is merged; merge point: add ``"moved"`` there)."""
    f.status, f.reason = STATUS, f"moved: {why}"


def detect(
    f: _Fetch, configured_host: str, held_ids: set[int], *, outside_config: str
) -> str | None:
    """Why the store ``f`` read has moved, or None. ``held_ids``: the variant ids the
    data holds for it; ``outside_config``: the reason prefix of a store whose robots.txt
    answered from another host (D-067)."""
    if (f.reason or "").startswith(outside_config) and other_host(configured_host, f.served_host):
        return f"its address answers from {f.served_host}"
    hit = redirected(f.request_log)
    if hit:
        kind, host = hit
        what = {"products.json": "its catalog", "product .js": "its product data"}.get(
            kind, "its product pages"
        )
        return f"{what} redirect to {host}"
    if f.status == "ok" and len(held_ids) >= MIN_IDS:
        now = {
            int(v["id"])
            for p in f.products
            for v in p.get("variants") or []
            if isinstance(v.get("id"), int) and not isinstance(v.get("id"), bool)
        }
        if now and not (now & held_ids):
            return f"none of the {len(held_ids)} options the data held are in its catalog"
    return None


# -- the state file ---------------------------------------------------------------


def load_moved(data: Path) -> dict[str, Moved]:
    path = data / MOVED_FILE
    if not path.exists():
        return {}
    raw = json.loads(path.read_text(encoding="utf-8"))
    return {
        str(sid): Moved(
            host=str(e["host"]),
            since=str(e["since"]),
            reason=str(e["reason"]),
            marked_by=str(e.get("marked_by") or ""),
            cleared=str(e.get("cleared") or ""),
        )
        for sid, e in (raw.get("stores") or {}).items()
    }


def save_moved(data: Path, state: Mapping[str, Moved], now: datetime) -> Path | None:
    """Write ``data/moved.json`` (removed when no store is moved and it existed)."""
    path = data / MOVED_FILE
    if not state:
        if path.exists():
            path.unlink()
            return path
        return None
    doc = {
        "updated_at": now.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "note": (
            "Stores that moved to another address (D-082): not read, not listed and "
            "with no live rows while config/stores.yml still gives this host; back "
            "once their new address is set there by hand, or once a person clears "
            "a store that stayed at its address."
        ),
        "stores": {sid: asdict(state[sid]) for sid in sorted(state)},
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".moved-", suffix=".json", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(doc, indent=2, sort_keys=True) + "\n")
        Path(tmp).chmod(0o644)
        Path(tmp).replace(path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return path


def configured_hosts(stores_path: Path) -> dict[str, str]:
    """Every listed store's host in ``config/stores.yml``, started or not."""
    if not stores_path.exists():
        return {}
    from pricemon.lineup import lineup_path, load_lineup

    raw = yaml.safe_load(stores_path.read_text(encoding="utf-8")) or {}
    lineup = load_lineup(lineup_path(stores_path))
    stores = list(raw.get("stores") or []) + list(lineup.get("joined") or [])
    return {str(s["id"]): str(s.get("host") or "") for s in stores}


def still_moved(state: Mapping[str, Moved], hosts: Mapping[str, str]) -> set[str]:
    """The stores still moved: listed, still at the host they moved from, not cleared."""
    return {
        sid
        for sid, m in state.items()
        if sid in hosts and site(hosts[sid]) == site(m.host) and not m.cleared
    }


def state_path(stores_path: Path) -> Path:
    """``data/moved.json`` of the repository that holds ``config/stores.yml``."""
    return stores_path.resolve().parent.parent / "data" / MOVED_FILE


def moved_ids(stores_path: Path) -> set[str]:
    """The stores of this store list that are moved now (none without a state file)."""
    path = state_path(stores_path)
    if not path.exists():
        return set()
    return still_moved(load_moved(path.parent), configured_hosts(stores_path))


# -- the run log ------------------------------------------------------------------


def note(sid: str, m: Moved, rows: int | None = None) -> str:
    left = f"its {rows} rows" if rows is not None else "its rows"
    return (
        f"{sid}: moved, {m.reason}; {left} left the live data on {m.since}, and it is "
        "read again once its new address is set in config/stores.yml"
    )


def back_note(sid: str, host: str, *, cleared: bool = False) -> str:
    where = f"its address {host}, cleared by hand" if cleared else f"its new address {host}"
    return f"{sid}: back at {where}; its rows start again as new"


def moved_notes(record: Mapping[str, Any]) -> list[tuple[str, str]]:
    """(store id, what happened) for every store a run marked moved."""
    out: list[tuple[str, str]] = []
    for n in record.get("notes") or []:
        m = _NOTE.match(str(n))
        if m:
            out.append((m.group("sid"), m.group("rest")))
    return out


# -- the freshness rule -----------------------------------------------------------


class _Row(Protocol):
    @property
    def store_id(self) -> str: ...
    @property
    def variant_id(self) -> int: ...


def unconfirmed[R: _Row](
    rows: Iterable[R], seen: Mapping[str, set[int]], gone: set[str]
) -> list[R]:
    """The rows that may not be published as current: rows of a ``gone`` store (moved
    or retired), and rows of a store read and published now (``seen``: its variant ids
    in that read) that the read did not see. Their state is older than the store's last
    successful read."""
    return [
        r
        for r in rows
        if r.store_id in gone or (r.store_id in seen and r.variant_id not in seen[r.store_id])
    ]


# -- by hand ----------------------------------------------------------------------


def mark(stores_path: Path, data: Path, sid: str, reason: str, on: date) -> Moved:
    """Record a move seen by a person; the store must be listed."""
    hosts = configured_hosts(stores_path)
    if sid not in hosts:
        raise ValueError(f"{sid} is not in {stores_path}")
    state = load_moved(data)
    entry = Moved(host=hosts[sid], since=on.isoformat(), reason=reason, marked_by="by hand")
    state[sid] = entry
    save_moved(data, state, datetime.now(UTC))
    return entry


def clear(stores_path: Path, data: Path, sid: str, on: date) -> Moved:
    """A person checked a moved store and found it still at its address (its catalog
    changed in place): the next run reads it there again, from nothing."""
    if sid not in configured_hosts(stores_path):
        raise ValueError(f"{sid} is not in {stores_path}")
    state = load_moved(data)
    if sid not in state:
        raise ValueError(f"{sid} is not moved")
    state[sid] = entry = replace(state[sid], cleared=on.isoformat())
    save_moved(data, state, datetime.now(UTC))
    return entry


def _catalog_products(paths: Iterable[Path]) -> dict[str, list[dict[str, Any]]]:
    """The products of each store in the run's shard files (``--fetch-out``)."""
    out: dict[str, list[dict[str, Any]]] = {}
    for path in paths:
        doc = json.loads(path.read_text(encoding="utf-8"))
        for f in doc.get("fetches") or []:
            out.setdefault(str(f["store_id"]), []).extend(f.get("products") or [])
    return out


@dataclass
class Rebuilt:
    moved_rows: dict[str, int]
    trade_rows: int
    trade_products: int
    rows_before: int
    rows_after: int
    addon_rows: int = 0
    addon_products: int = 0


def rebuild_snapshot(
    snapshot: Path, gone: set[str], catalogs: Mapping[str, list[dict[str, Any]]]
) -> Rebuilt:
    """Drop the rows of moved stores, the trade-only rows and the add-ons, fees and test
    listings (D-091) from the snapshot file
    (no change events: these rows were never the stores' public stock). The file is
    written as the daily run writes it, so the rows kept are unchanged byte for byte."""
    from pricemon import addons
    from pricemon.history import (
        connect,
        drop_products,
        load_snapshot,
        prev_products,
        prev_rows,
        write_snapshot,
    )
    from pricemon.trade import product_reason, row_reason

    if not snapshot.exists():
        return Rebuilt(moved_rows={}, trade_rows=0, trade_products=0, rows_before=0, rows_after=0)
    con = connect()
    load_snapshot(con, snapshot)
    rows = prev_rows(con)
    moved_rows: dict[str, int] = {}
    for r in rows:
        if r.store_id in gone:
            moved_rows[r.store_id] = moved_rows.get(r.store_id, 0) + 1
    trade = {
        (sid, int(p["id"]))
        for sid, ps in catalogs.items()
        for p in ps
        if sid not in gone and product_reason(p)
    }
    trade |= {(s, p) for s, p, h, t in prev_products(con) if s not in gone and row_reason(h, t)}
    present = {(r.store_id, r.product_id) for r in rows}
    trade &= present
    trade_rows = drop_products(con, trade)
    others = {
        (sid, int(p["id"]))
        for sid, ps in catalogs.items()
        for p in ps
        if sid not in gone and addons.product_reason(p)
    }
    others |= {
        (s, p) for s, p, _, t in prev_products(con) if s not in gone and addons.title_reason(t)
    }
    others = (others & present) - trade
    addon_rows = drop_products(con, others)
    keep = [r for r in prev_rows(con) if r.store_id not in gone]
    write_snapshot(con, keep, snapshot)
    return Rebuilt(
        moved_rows=moved_rows,
        trade_rows=trade_rows,
        trade_products=len(trade),
        rows_before=len(rows),
        rows_after=len(keep),
        addon_rows=addon_rows,
        addon_products=len(others),
    )


def rebuild(
    data: Path, stores_path: Path, catalogs: Iterable[Path], now: datetime
) -> tuple[Rebuilt, list[Path]]:
    """Apply D-082, D-083 and D-091 to the committed data: the snapshot, a note on the last run
    (its measured totals stay as they were), the status and the public feed."""
    from pricemon.feed import publish
    from pricemon.outputs import amend_last_run, build_status, read_runs, write_status

    gone = still_moved(load_moved(data), configured_hosts(stores_path))
    snapshot = data / "latest" / "snapshot.csv"
    if not snapshot.exists():
        return rebuild_snapshot(snapshot, gone, {}), []
    done = rebuild_snapshot(snapshot, gone, _catalog_products(catalogs))
    changed = [snapshot]
    runs = read_runs(data)
    if runs:
        state = load_moved(data)
        moved_now = [note(sid, state[sid], n) for sid, n in sorted(done.moved_rows.items())]
        bits = [
            f"{sid}: {n} rows left the live data (moved)"
            for sid, n in sorted(done.moved_rows.items())
        ]
        if done.trade_rows:
            bits.append(
                f"{done.trade_rows} rows of {done.trade_products} trade-only products left out"
            )
        if done.addon_rows:
            bits.append(
                f"{done.addon_rows} rows of add-ons, fees and test listings left out (D-091)"
            )
        if bits:
            text = (
                f"rebuilt by hand on {now:%Y-%m-%d} under D-082, D-083 and D-091: "
                + "; ".join(bits)
                + "; the run's measured totals are unchanged"
            )
            amend_last_run(data, {"notes": [*(runs[-1].get("notes") or []), *moved_now, text]})
            changed.append(data / "runs.jsonl")
        write_status(data, build_status(read_runs(data), now))
        changed.append(data / "status.json")
        feed = publish(data, now, stores_path)
        if feed:
            changed.append(feed)
    return done, changed


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--mark", metavar="STORE_ID", help="record a move seen by a person")
    mode.add_argument(
        "--clear", metavar="STORE_ID", help="a moved store found still at its address"
    )
    mode.add_argument("--rebuild", action="store_true", help="apply the rules to the data now")
    p.add_argument("--reason", help="the evidence of the move (required with --mark)")
    p.add_argument("--on", type=date.fromisoformat, default=datetime.now(UTC).date())
    p.add_argument("--catalog", type=Path, nargs="*", default=[], help="the run's shard files")
    p.add_argument("--stores", type=Path, default=ROOT / "config" / "stores.yml")
    p.add_argument("--data", type=Path, default=ROOT / "data")
    a = p.parse_args(argv)
    if a.mark:
        if not a.reason:
            p.error("--reason is required with --mark")
        try:
            entry = mark(a.stores, a.data, a.mark, a.reason, a.on)
        except ValueError as exc:
            p.error(str(exc))
        print(f"marked {a.mark} moved from {entry.host} on {entry.since}; run --rebuild next")
        return 0
    if a.clear:
        try:
            entry = clear(a.stores, a.data, a.clear, a.on)
        except ValueError as exc:
            p.error(str(exc))
        print(f"cleared {a.clear}: the next run reads it at {entry.host} again, from nothing")
        return 0
    done, changed = rebuild(a.data, a.stores, a.catalog, datetime.now(UTC).replace(microsecond=0))
    for sid, n in sorted(done.moved_rows.items()):
        print(f"{sid}: {n} rows left the live data (moved)")
    print(f"trade-only: {done.trade_rows} rows of {done.trade_products} products left out")
    print(f"add-ons: {done.addon_rows} rows of {done.addon_products} items left out")
    print(f"snapshot rows: {done.rows_before} -> {done.rows_after}")
    for path in changed:
        print(f"rewritten: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
