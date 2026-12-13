"""Terms upkeep (D-075, review R-08, S-7): when each store's Terms were last read, and
which are due again.

    python -m pricemon.termsread --seed                  # config/terms-read.yml from checks/results
    python -m pricemon.termsread --due --today 2026-12-06 [--request checks/request.yml]
    python -m pricemon.termsread --changes checks/results/terms-003 [--out terms-change.md]

A store's ``terms`` value (D-036, D-040) comes from a reading of its Terms page in a
recon or terms check. ``config/terms-read.yml`` keeps the date of each listed store's
latest reading. A store is due again ``REREAD_DAYS`` days after it. The checks
workflow is started by hand only (D-051): the weekly owner check counts the stores due
(``pricemon.owner``), ``--due --request`` writes the terms check for them, and after the
check ``--changes`` names every store whose reading differs from ``config/stores.yml``
(the checks workflow opens one ``terms-change`` issue). Nothing is retired
automatically: the owner reviews, as in D-055.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Iterable
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import yaml

from pricemon.lineup import lineup_path, load_lineup
from pricemon.sources import store_slug
from pricemon.stores import load_stores

READ_FILE = "terms-read.yml"
REREAD_DAYS = 90
TERMS_VALUES = ("ban", "no_ban", "none_found")


def _check_files(results: Path) -> list[Path]:
    return sorted(
        [*results.glob("*/recon.json"), *results.glob("*/terms.json")],
        key=lambda p: _started(json.loads(p.read_text(encoding="utf-8"))) or "",
    )


def _started(payload: dict[str, Any]) -> str | None:
    meta = payload.get("meta") or {}
    value = meta.get("started_utc") or meta.get("finished_utc")
    return str(value) if value else None


def readings(results: Path) -> dict[str, tuple[date, str, str]]:
    """Each store's latest Terms reading in the committed check results: store id ->
    (date, value, check id). Only readings that produced a value count."""
    out: dict[str, tuple[date, str, str]] = {}
    for path in _check_files(results):
        payload = json.loads(path.read_text(encoding="utf-8"))
        started = _started(payload)
        if not started:
            continue
        day = datetime.fromisoformat(started.replace("Z", "+00:00")).date()
        check_id = str((payload.get("meta") or {}).get("id") or path.parent.name)
        for r in payload.get("results") or []:
            value = r.get("terms")
            if value in TERMS_VALUES and r.get("store"):
                out[store_slug(str(r["store"]))] = (day, str(value), check_id)
    return out


def load_read_on(path: Path) -> dict[str, date]:
    """Store id -> date of its latest Terms reading; empty when the file is absent."""
    if not path.exists():
        return {}
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    out: dict[str, date] = {}
    for sid, value in (raw.get("read_on") or {}).items():
        out[str(sid)] = value if isinstance(value, date) else date.fromisoformat(str(value))
    return out


def due(read_on: dict[str, date], listed: Iterable[str], today: date) -> list[str]:
    """Listed stores whose Terms were never read or were read ``REREAD_DAYS`` days ago or
    more, oldest first."""
    limit = today - timedelta(days=REREAD_DAYS)
    out = [sid for sid in listed if sid not in read_on or read_on[sid] <= limit]
    return sorted(out, key=lambda s: (read_on.get(s, date.min), s))


def joined_read_on(stores_path: Path) -> dict[str, date]:
    """Store id -> the date of the Terms reading a store joined with, for the stores that
    joined the daily list through ``data/lineup.json`` (D-084, D-086): their reading is
    in the battle's or the trial's record, not in ``checks/results``."""
    out: dict[str, date] = {}
    for entry in load_lineup(lineup_path(stores_path)).get("joined") or []:
        try:
            out[str(entry["id"])] = date.fromisoformat(str(entry.get("terms_checked")))
        except (KeyError, ValueError):
            continue
    return out


def read_on_all(read_path: Path, stores_path: Path) -> dict[str, date]:
    """Every dated store: ``config/terms-read.yml``, then the joined stores' dates for
    the stores it does not hold."""
    return joined_read_on(stores_path) | load_read_on(read_path)


def terms_due_count(read_path: Path, stores_path: Path, today: date) -> int | None:
    """How many listed stores are due a Terms re-read; None without the record."""
    if not read_path.exists() or not stores_path.exists():
        return None
    listed = [s.id for s in load_stores(stores_path, date.max)]  # started or not (D-076)
    return len(due(read_on_all(read_path, stores_path), listed, today))


def render_read_on(read: dict[str, tuple[date, str, str]], listed: Iterable[str]) -> str:
    lines = [
        "# When each listed store's Terms were last read (D-075), from checks/results.",
        "# Generated by `python -m pricemon.termsread --seed`; a store is due again",
        f"# {REREAD_DAYS} days after its date (weekly owner check, D-074).",
        "read_on:",
    ]
    for sid in sorted(listed):
        if sid in read:
            day, value, check = read[sid]
            lines.append(f"  {sid}: {day.isoformat()}  # {check}: {value}")
    return "\n".join(lines) + "\n"


def request_for(stores_path: Path, ids: list[str], today: date) -> str:
    """A terms check request (checks/request.yml) for the due stores, by name."""
    names = {s.id: s.name for s in load_stores(stores_path, date.max)}
    lines = [
        "# Live check request. Started by hand only (D-051): Run workflow on",
        "# .github/workflows/checks.yml for the branch; results are committed to",
        "# checks/results/<id>/.",
        f"# The {REREAD_DAYS}-day Terms re-read (D-075) of the stores due on {today.isoformat()}.",
        f"id: terms-{today:%Y%m%d}",
        "check: terms",
        "only:",
        *(f"  - {json.dumps(names[sid])}" for sid in ids if sid in names),
    ]
    return "\n".join(lines) + "\n"


def changes(results_dir: Path, stores_path: Path) -> list[str]:
    """Listed stores whose reading in ``results_dir`` differs from their ``terms`` value."""
    listed = {s.id: s for s in load_stores(stores_path, date.max)}
    out: list[str] = []
    for path in [*results_dir.glob("recon.json"), *results_dir.glob("terms.json")]:
        payload = json.loads(path.read_text(encoding="utf-8"))
        for r in payload.get("results") or []:
            sid = store_slug(str(r.get("store") or ""))
            value = r.get("terms")
            if sid in listed and value in TERMS_VALUES and value != listed[sid].terms:
                sentence = r.get("terms_sentence")
                out.append(
                    f"- `{sid}`: {listed[sid].terms} -> **{value}**"
                    + (f" ({sentence})" if sentence else "")
                )
    return out


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("--config", type=Path, default=Path("config"))
    p.add_argument("--results", type=Path, default=Path("checks/results"))
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--seed", action="store_true", help="write config/terms-read.yml")
    mode.add_argument("--due", action="store_true", help="list the stores due a re-read")
    mode.add_argument("--changes", type=Path, help="a check's results directory")
    p.add_argument("--today", type=date.fromisoformat, default=datetime.now().date())
    p.add_argument("--request", type=Path, help="with --due: write the terms check request")
    p.add_argument("--out", type=Path, help="with --changes: write the issue body here")
    a = p.parse_args(argv)
    stores_path = a.config / "stores.yml"
    # Every listed store, started or not (config/store-start.yml, D-076).
    listed = [s.id for s in load_stores(stores_path, date.max)]
    if a.seed:
        path = a.config / READ_FILE
        path.write_text(render_read_on(readings(a.results), listed), encoding="utf-8")
        dated = read_on_all(path, stores_path)
        print(f"{path}: {sum(1 for i in listed if i in dated)} of {len(listed)} stores dated")
        return 0
    if a.due:
        ids = due(read_on_all(a.config / READ_FILE, stores_path), listed, a.today)
        print(f"{len(ids)} stores due a Terms re-read: {', '.join(ids) or 'none'}")
        if a.request is not None and ids:
            a.request.write_text(request_for(stores_path, ids, a.today), encoding="utf-8")
            print(f"request written to {a.request}")
        return 0
    found = changes(a.changes, stores_path)
    print(f"{len(found)} stores read differently from config/stores.yml")
    if found and a.out is not None:
        a.out.write_text(
            f"The Terms check `{a.changes.name}` read these listed stores differently from "
            "config/stores.yml (D-075):\n\n"
            + "\n".join(found)
            + "\n\nNothing changed automatically. Review each page by hand (as D-055); a "
            "real ban means retiring the store with `--hide-name` (D-044).\n",
            encoding="utf-8",
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
