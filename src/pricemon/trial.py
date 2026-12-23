"""The trial lane (owner order of 12 Dec 2026, D-084 Part B): a store joins the public
daily list only after 5 clean trial reads in a row.

A trial read is the daily run's own read path in dry run (``pricemon.battle.runner``:
``run.fetch_all`` with robots.txt, the daily pace and every retry rule, empty memories so
the US-dollar proof and the second source are read every time), once a day, after the
public run of the day has published, on its own job and runner (``trial.yml``). It writes
nothing public: no feed, no ``data/``, no ``runs.jsonl``.

A read is clean when the store was read and checked (the outcome ``ok``) with no retry,
no 429, 401 or 403 answer, no deferred or refused second source, no hold (a redirect to
another host is one), no flag, dollars proven that day and the product ``.js`` read and
matched. Anything else ends the streak.

The trial list and every per-store result live only in the private vault
(``steadydata-battles``, ``f1/trial/``, deploy key ``BATTLE_VAULT_KEY``). The public
repository gets counts only (``data/lineup.json``, written by the daily run), and a
store's name only on the day it joins. At most ``MAX_ON_TRIAL`` stores are on trial at
once; a benched store waits for a place.
"""

from __future__ import annotations

import argparse
import asyncio
import io
import json
from collections.abc import Iterable, Mapping, Sequence
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

STATE_FILE = "state.json"
READS_DIR = "reads"
CLEAN_READS = 5
MAX_ON_TRIAL = 20
STALE_DAYS = 2  # a graduate's last clean read is at most this old when it joins

ON_TRIAL, WAITING, JOINED, DROPPED = "trial", "waiting", "joined", "dropped"


def read_state(vault: Path) -> dict[str, Any]:
    path = vault / STATE_FILE
    state: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(state.get("stores"), list):
        raise ValueError("trial state without a store list")
    return state


def write_state(vault: Path, state: Mapping[str, Any]) -> None:
    vault.mkdir(parents=True, exist_ok=True)
    (vault / STATE_FILE).write_text(
        json.dumps(state, indent=1, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8"
    )


# -- one read ---------------------------------------------------------------------

BAD_CODES = ("429", "401", "403")


def clean(result: Mapping[str, Any]) -> tuple[bool, str]:
    """Whether one trial read is clean, and if not, why (plain words, private)."""
    if result.get("outcome") != "ok":
        return False, str(result.get("outcome") or "not read")
    if int(result.get("retries") or 0):
        return False, "retried"
    answers = result.get("answers") or {}
    if any(code in BAD_CODES for kinds in answers.values() for code in kinds):
        return False, "429, 401 or 403 answer"
    if result.get("witness_deferred") or result.get("late_retry"):
        return False, "second source deferred"
    if result.get("holds") or result.get("flags"):
        return False, "held or flagged"
    if result.get("currency_check") != "proven today":
        return False, "dollars not proven today"
    if int(result.get("jsonld_disagrees") or 0):
        return False, "second source disagreed"
    if not int((answers.get("product .js") or {}).get("200") or 0):
        return False, "second source not read"
    return True, "clean"


def streak(store: Mapping[str, Any]) -> int:
    """Clean reads in a row, the newest last; one read a day counts."""
    n = 0
    for r in reversed(store.get("reads") or []):
        if not r.get("clean"):
            break
        n += 1
    return n


def record_reads(
    state: dict[str, Any], day: date, results: Iterable[Mapping[str, Any]]
) -> dict[str, Any]:
    """Add one day's trial results (by store id) to the state; a second read the same
    day replaces nothing."""
    by_id = {str(s["id"]): s for s in state["stores"]}
    on = day.isoformat()
    for res in results:
        s = by_id.get(str(res.get("id")))
        if s is None or any(r.get("on") == on for r in s.get("reads") or []):
            continue
        ok, why = clean(res)
        s.setdefault("reads", []).append({"on": on, "clean": ok, "why": why})
    state["updated"] = on
    return state


# -- the list -----------------------------------------------------------------------


def due(state: Mapping[str, Any], day: date) -> list[dict[str, Any]]:
    """The stores to read today: on trial, not read today."""
    on = day.isoformat()
    return [
        dict(s)
        for s in state["stores"]
        if s.get("state") == ON_TRIAL and not any(r.get("on") == on for r in s.get("reads") or [])
    ]


def sync(
    state: dict[str, Any],
    listed: set[str],
    benched: Iterable[Mapping[str, Any]],
    day: date,
) -> dict[str, Any]:
    """Bring the state in line with the public list: a store that joined leaves the
    trial; a store the daily run benched comes back to it (its streak starts again);
    waiting stores take free places, at most ``MAX_ON_TRIAL`` on trial."""
    by_id = {str(s["id"]): s for s in state["stores"]}
    for s in state["stores"]:
        if str(s["id"]) in listed and s.get("state") in (ON_TRIAL, WAITING):
            s["state"], s["joined_on"] = JOINED, day.isoformat()
    for b in benched:
        sid = str(b["id"])
        s = by_id.get(sid)
        if s is not None and s.get("state") in (ON_TRIAL, WAITING):
            continue
        if s is not None and s.get("benched_on") == b.get("benched_on"):
            continue  # this bench was taken in already
        if s is None:
            s = {k: b[k] for k in b if k not in ("benched_on", "why")}
            s["origin"] = "benched"
            state["stores"].append(s)
            by_id[sid] = s
        elif str(b.get("terms_checked") or "") > str(s.get("terms_checked") or ""):
            s["terms_checked"] = b["terms_checked"]  # read again while it was listed
        s.update(
            {
                "state": WAITING,
                "benched_on": b.get("benched_on"),
                "reads": [],
                "added_on": day.isoformat(),
            }
        )
    on_trial = sum(1 for s in state["stores"] if s.get("state") == ON_TRIAL)
    for s in sorted(state["stores"], key=lambda x: str(x.get("added_on") or "")):
        if on_trial >= MAX_ON_TRIAL:
            break
        if s.get("state") == WAITING:
            s["state"] = ON_TRIAL
            on_trial += 1
    return state


def graduates(state: Mapping[str, Any], day: date) -> list[dict[str, Any]]:
    """The stores on trial with ``CLEAN_READS`` clean reads in a row, the last one at
    most ``STALE_DAYS`` old: ready to join the public list ``day``."""
    out = []
    for s in state["stores"]:
        if s.get("state") != ON_TRIAL or streak(s) < CLEAN_READS:
            continue
        last = date.fromisoformat(str(s["reads"][-1]["on"]))
        if last >= day or (day - last).days > STALE_DAYS:
            continue
        clean_reads = sum(1 for r in s.get("reads") or [] if r.get("clean"))
        out.append(dict(s) | {"streak": streak(s), "clean_reads": clean_reads})
    return out


def public_counts(state: Mapping[str, Any]) -> dict[str, Any]:
    """What the public repository may show of the trial: counts only."""
    stores = state["stores"]
    return {
        "on_trial": sum(1 for s in stores if s.get("state") == ON_TRIAL),
        "waiting": sum(1 for s in stores if s.get("state") == WAITING),
        "read_on": state.get("updated"),
    }


# -- the trial job ------------------------------------------------------------------


def _battle_store(s: Mapping[str, Any]) -> Any:
    from pricemon.battle.storelist import BattleStore, Terms

    return BattleStore(
        host=str(s["host"]),
        category=str(s["category"]),
        tier="trial",
        tier_why="trial lane",
        terms=Terms(
            result=str(s.get("terms") or "no_ban"),
            checked=str(s.get("terms_checked") or ""),
            run=str(s.get("terms_run") or ""),
            page=s.get("terms_page"),
            by="F1 Terms pipeline (pricemon.terms)",
        ),
        features=dict(s.get("features") or {}),
    )


async def read_due(
    stores: Sequence[Mapping[str, Any]], day: date, **kwargs: Any
) -> list[dict[str, Any]]:
    """Read the due stores once with the battle's dry-run read (the daily run's read
    path); results by the trial store id."""
    from pricemon.battle import runner

    battle = [_battle_store(s) for s in stores]
    res = await runner.read_shard(battle, day, **kwargs)
    by_battle = {b.id: str(s["id"]) for b, s in zip(battle, stores, strict=True)}
    return [r | {"id": by_battle[str(r["id"])]} for r in res.results]


def published_today(runs_path: Path, day: date) -> bool:
    """Whether the public run of ``day`` is over (the trial reads after it, never
    before or during it)."""
    if not runs_path.exists():
        return False
    lines = [x for x in runs_path.read_text(encoding="utf-8").splitlines() if x.strip()]
    if not lines:
        return False
    last = json.loads(lines[-1])
    return str(last.get("started_at") or "")[:10] == day.isoformat()


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="The trial lane's daily read (D-084)")
    p.add_argument("--vault", type=Path, required=True, help="the vault's f1/trial folder")
    p.add_argument("--data", type=Path, default=Path("data"))
    p.add_argument("--stores", type=Path, default=Path("config/stores.yml"))
    p.add_argument("--on", type=date.fromisoformat, default=datetime.now(UTC).date())
    a = p.parse_args(argv)
    from pricemon.lineup import LINEUP_FILE, load_lineup
    from pricemon.stores import load_stores

    if not published_today(a.data / "runs.jsonl", a.on):
        print("trial: the public run of today is not over; nothing read")
        return 0
    state = read_state(a.vault)
    listed = {s.id for s in load_stores(a.stores, date.max)}
    lineup = load_lineup(a.data / LINEUP_FILE)
    sync(state, listed, lineup.get("benched") or [], a.on)
    todo = due(state, a.on)
    # The collector's per-store lines go to the vault's private log, never to the job log
    # (the log of a public repository's job is public).
    from pricemon.battle.vault import PrivateFailure, quiet

    log = io.StringIO()
    reads = a.vault / READS_DIR / f"{a.on.isoformat()}.jsonl"
    reads.parent.mkdir(parents=True, exist_ok=True)
    try:
        with quiet(log):
            results = asyncio.run(read_due(todo, a.on)) if todo else []
    except PrivateFailure as exc:
        # Nothing is recorded: no store gains or loses a clean read on a broken read.
        reads.with_suffix(".log").write_text(log.getvalue(), "utf-8")
        print(f"trial: the read broke ({exc}); the traceback is in the vault's private log")
        return 1
    record_reads(state, a.on, results)
    write_state(a.vault, state)
    reads.write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in results), "utf-8")
    reads.with_suffix(".log").write_text(log.getvalue(), "utf-8")
    counts = public_counts(state)
    n_clean = sum(1 for r in results if clean(r)[0])
    tomorrow = a.on + timedelta(days=1)
    # Counts only: the job log of a public repository is public.
    print(
        f"trial: read {len(results)}, clean {n_clean}, on trial {counts['on_trial']}, "
        f"waiting {counts['waiting']}, ready to join {len(graduates(state, tomorrow))}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
