"""The daily list keeps itself clean (owner order of 12 Dec 2026, D-084 Part B).

The public list is ``config/stores.yml`` (regenerated from recon evidence) changed by
``data/lineup.json``, which only the daily run writes:

- **benched**: a listed store not published on the last 2 runs in a row for a reason of
  its own (a 429, a block, a move, a hold not cleared, dollars not proven, a rest or a
  quarantine) leaves the list at the next run. Its history stays in the data; it goes
  back to the trial lane and can return after 5 clean trial reads.
- **joined**: a trial graduate (5 clean trial reads in a row, ``pricemon.trial``) takes a
  benched store's place the same run: one of the same category, else the most reliable
  one. A graduate also fills a free place up to ``MAX_LISTED`` (158 to 160 listed, so 150
  or more publish on a day 2 or 3 stores miss, D-086), categories with the fewest stores
  first. Its name is public from that run on. A store that read clean in both reads of a
  weekly battle may join straight away, by hand (``via: battle``, with its evidence,
  D-086); every other store comes through the trial.

Run-wide incidents never bench anyone: a run that was held or failed as a whole, a run
whose edge throttled a request class, halted or was refused, and a store not reached by
the run (time budget, an unfinished shard, a new store group's rest) count for no store.
Both of the last 2 runs must be countable, so a run-wide day between two misses breaks
the pair.

Standard library only: the workflow's lineup job and ``pricemon.stores`` read it.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from datetime import date
from pathlib import Path
from typing import Any

LINEUP_FILE = "lineup.json"
MIN_LISTED = 150
MAX_LISTED = 160  # the buffer of D-086; budgets in tests/test_grade_budgets.py (STORES)
MISSES_TO_BENCH = 2
JOIN_TERMS_DAYS = 30
STORE_KEYS = (
    "id",
    "name",
    "category",
    "host",
    "recon_variants",
    "recon_products",
    "terms",
    "screen_reviewed",
)

# Reasons that say the run, not the store, left it unpublished.
RUN_WIDE = (
    "run halted",
    "runner was refused",
    "time budget",
    "shard did not finish",
    "new store group",
    "the edge is still answering",
)
RATE = ("429", "rate-limited", "rate limit", "retry-after")


def empty() -> dict[str, Any]:
    return {"version": 1, "joined": [], "benched": [], "journal": [], "trial": {}, "today": {}}


def lineup_path(stores_path: Path) -> Path:
    """``data/lineup.json`` of the repository that holds ``config/stores.yml``."""
    return stores_path.resolve().parent.parent / "data" / LINEUP_FILE


def load_lineup(path: Path) -> dict[str, Any]:
    out = empty()
    if path.exists():
        out.update(json.loads(path.read_text(encoding="utf-8")))
    return out


def dump(lineup: Mapping[str, Any]) -> str:
    return json.dumps(lineup, indent=1, sort_keys=True, ensure_ascii=False) + "\n"


def store_entry(raw: Mapping[str, Any]) -> dict[str, Any]:
    return {k: raw[k] for k in STORE_KEYS if raw.get(k) not in (None, "", [])}


def merged_stores(
    raw_stores: Iterable[Mapping[str, Any]], lineup: Mapping[str, Any]
) -> list[dict[str, Any]]:
    """The listed stores: ``config/stores.yml`` less the benched, plus the joined."""
    benched = {str(b["id"]) for b in lineup.get("benched") or []}
    out = [dict(s) for s in raw_stores if str(s.get("id")) not in benched]
    ids = {str(s.get("id")) for s in out} | benched
    for j in lineup.get("joined") or []:
        if str(j["id"]) not in ids:
            out.append(store_entry(j))
            ids.add(str(j["id"]))
    return out


def benched_ids(lineup: Mapping[str, Any]) -> set[str]:
    return {str(b["id"]) for b in lineup.get("benched") or []}


# -- whose miss -------------------------------------------------------------------


def countable(run: Mapping[str, Any]) -> bool:
    """Whether a run can count a store's miss as its own: it published (in full or in
    part) and its edge was not throttled, halted or refused as a whole."""
    if run.get("status") not in ("ok", "partial"):
        return False
    edge = run.get("edge") or {}
    if edge.get("halted_reason") or edge.get("runner_refused"):
        return False
    if any(int(v or 0) for v in (edge.get("class_throttles") or {}).values()):
        return False
    return not any(s.get("runner_refused") for s in run.get("shards") or [])


def own_reason(entry: Mapping[str, Any]) -> str | None:
    """The store's own reason for not being published, in plain words; None when the
    run, not the store, left it out."""
    status = str(entry.get("status") or "")
    reason = str(entry.get("reason") or "").lower()
    if any(m in reason for m in RUN_WIDE):
        return None
    if status == "held":
        return "held by a check"
    if status in ("resting", "quarantined"):
        return status
    if any(m in reason for m in RATE):
        return "rate-limited"
    if "block" in reason or "challenge" in reason or "captcha" in reason:
        return "blocked"
    if "currency" in reason:
        return "dollars not proven"
    if "host outside config" in reason:
        return "served from another address"
    return "failed"


def own_misses(
    run: Mapping[str, Any], moved: Mapping[str, Mapping[str, Any]] | None = None
) -> dict[str, str]:
    """Store id -> its own reason, for every listed store this run did not publish
    through no fault of the run. Empty for a run that does not count."""
    if not countable(run):
        return {}
    out: dict[str, str] = {}
    for entry in list(run.get("stores_not_updated") or []) + list(run.get("stores_resting") or []):
        sid = str(entry.get("store_id") or "")
        why = own_reason(entry)
        if sid and why and sid not in out:
            out[sid] = why
    run_id = str(run.get("run_id") or "")
    for sid, m in (moved or {}).items():
        if not m.get("cleared") and str(m.get("marked_by") or "") <= run_id:
            out.setdefault(sid, "moved to another address")
    return out


def day_runs(runs: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """The last run of each UTC day, oldest first (D-087: a retry and the run it retried
    are one day)."""
    by_day: dict[str, Mapping[str, Any]] = {}
    for r in runs:
        by_day[str(r.get("started_at") or r.get("run_id") or "")[:10]] = r
    return [by_day[d] for d in sorted(by_day)]


def to_bench(
    listed: Iterable[str],
    runs: Sequence[Mapping[str, Any]],
    moved: Mapping[str, Mapping[str, Any]] | None = None,
) -> dict[str, str]:
    """The listed stores that missed the last ``MISSES_TO_BENCH`` runs for reasons of
    their own (store id -> the latest reason). A run that does not count benches no one.
    One run a UTC day counts, the day's last: a same-day retry (D-087) makes one day's
    word, never a second miss."""
    last = day_runs(runs)[-MISSES_TO_BENCH:]
    if len(last) < MISSES_TO_BENCH or not all(countable(r) for r in last):
        return {}
    misses = [own_misses(r, moved) for r in last]
    return {sid: misses[-1][sid] for sid in sorted(listed) if all(sid in m for m in misses)}


# -- the decision -----------------------------------------------------------------


def _reliability(g: Mapping[str, Any]) -> tuple[int, int, str]:
    return (-int(g.get("clean_reads") or 0), -int(g.get("streak") or 0), str(g["id"]))


def decide(
    today: date,
    raw_stores: Sequence[Mapping[str, Any]],
    lineup: Mapping[str, Any],
    runs: Sequence[Mapping[str, Any]],
    graduates: Sequence[Mapping[str, Any]],
    *,
    moved: Mapping[str, Mapping[str, Any]] | None = None,
    retired: Iterable[str] = (),
    trial: Mapping[str, Any] | None = None,
    vault_read: bool = True,
    terms_read: Mapping[str, date] | None = None,
) -> dict[str, Any]:
    """Today's lineup: who is benched, who joins, and the public counts. Run once a day
    (a second call the same day changes nothing). ``terms_read``: when each listed
    store's Terms were last read (``config/terms-read.yml``): a store taken off the list
    keeps that date, so the rule for joining can be applied to it when it comes back
    from the trial."""
    new = json.loads(json.dumps(empty() | dict(lineup)))
    if (new.get("today") or {}).get("on") == today.isoformat():
        return dict(new)
    listed = merged_stores(raw_stores, new)
    by_id = {str(s["id"]): s for s in listed}
    bench = to_bench(by_id, runs, moved)
    retired = set(retired)
    ready = [
        dict(g) for g in graduates if str(g["id"]) not in by_id and str(g["id"]) not in retired
    ]
    pool = [g for g in ready if _terms_fresh(g, today)]
    # Graduates kept out by nothing but the age of their Terms reading: said in the
    # public counts and to the owner, so a list that only shrinks is seen (INC-022).
    terms_due = len(ready) - len(pool)
    read_on = _terms_dates(new, terms_read)
    pool.sort(key=_reliability)
    joins: list[dict[str, Any]] = []
    benched: list[dict[str, Any]] = []
    for sid in sorted(bench, key=lambda s: (str(by_id[s].get("category")), s)):
        s = by_id[sid]
        benched.append(
            store_entry(s)
            | ({"terms_checked": read_on[sid]} if sid in read_on else {})
            | {"benched_on": today.isoformat(), "why": bench[sid]}
        )
        pick = next((g for g in pool if g.get("category") == s.get("category")), None)
        pick = pick or (pool[0] if pool else None)
        if pick is not None:
            pool.remove(pick)
            joins.append(pick | {"replaces": sid})
    count = len(listed) - len(benched) + len(joins)
    per_cat = Counter(str(s.get("category")) for s in listed if str(s["id"]) not in bench)
    per_cat.update(str(j.get("category")) for j in joins)
    while count < MAX_LISTED and pool:
        pool.sort(key=lambda g: (per_cat[str(g.get("category"))], *_reliability(g)))
        pick = pool.pop(0)
        joins.append(pick)
        per_cat[str(pick.get("category"))] += 1
        count += 1
    on = today.isoformat()
    bench_ids = {b["id"] for b in benched}
    join_ids = {str(j["id"]) for j in joins}
    raw_ids = {str(s.get("id")) for s in raw_stores}
    new["benched"] = [b for b in new["benched"] if str(b["id"]) not in join_ids] + benched
    new["joined"] = [j for j in new["joined"] if str(j["id"]) not in bench_ids]
    new["joined"] += [
        store_entry(j) | {"joined_on": on, "terms_checked": j.get("terms_checked")}
        for j in joins
        if str(j["id"]) not in raw_ids
    ]
    for b in benched:
        new["journal"].append(
            {
                "on": on,
                "action": "benched",
                "id": b["id"],
                "category": b.get("category"),
                "why": b["why"],
            }
        )
    for j in joins:
        entry = {
            "on": on,
            "action": "joined",
            "id": str(j["id"]),
            "name": j.get("name"),
            "category": j.get("category"),
        }
        if j.get("replaces"):
            entry["replaces"] = j["replaces"]
        new["journal"].append(entry)
    alert = None
    if count < MIN_LISTED and not pool:
        alert = f"{count} stores listed, under {MIN_LISTED}, and no trial graduate is ready" + (
            "" if vault_read else " (the trial vault was not read)"
        )
    new["trial"] = dict(trial or {}) | {"graduates_waiting": len(pool), "terms_due": terms_due}
    new["today"] = {
        "on": on,
        "listed": count,
        "benched": [{"id": b["id"], "why": b["why"]} for b in benched],
        "joined": [
            {"id": str(j["id"]), **({"replaces": j["replaces"]} if j.get("replaces") else {})}
            for j in joins
        ],
        **({"alert": alert} if alert else {}),
        **({} if vault_read else {"note": "the trial vault was not read: no store joined"}),
    }
    return dict(new)


def _terms_dates(
    lineup: Mapping[str, Any], terms_read: Mapping[str, date] | None
) -> dict[str, str]:
    """Store id -> the day (ISO) its Terms were last read: the record of the listed
    stores, else the date a store joined with."""
    out = {
        str(j["id"]): str(j["terms_checked"])
        for j in lineup.get("joined") or []
        if j.get("terms_checked")
    }
    out.update({str(sid): day.isoformat() for sid, day in (terms_read or {}).items()})
    return out


def _terms_fresh(g: Mapping[str, Any], today: date) -> bool:
    try:
        checked = date.fromisoformat(str(g.get("terms_checked")))
    except ValueError:
        return False
    return g.get("terms") == "no_ban" and (today - checked).days <= JOIN_TERMS_DAYS


# -- public text --------------------------------------------------------------------

CLEAN_TITLE = "How the store list stays clean"


def _day(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.day} {d:%b %Y}"


def clean_list_text(lineup: Mapping[str, Any]) -> list[str]:
    """The section "How the store list stays clean" for buyers: the rules, then what
    they did, every number from ``data/lineup.json`` (D-084)."""
    trial = lineup.get("trial") or {}
    on_trial = trial.get("on_trial")
    out = [
        "A store joins the daily list only after clean reads at our usual pace, with no "
        "rate limit, retry or block, US dollars proven and a second source matching its "
        "prices: 5 trial reads in a row, or both reads of a weekly battle for a store with "
        "no rate limit or block on record."
        + (
            f" {on_trial} {'store is' if on_trial == 1 else 'stores are'} on trial now."
            if isinstance(on_trial, int)
            else ""
        ),
        "A listed store that is not published on 2 runs in a row for a reason of its own "
        "(a rate limit, a block, a move, a check it does not pass) leaves the list at the "
        "next run, and a trial graduate takes its place in the same run. A problem of the "
        "whole run never takes a store off the list.",
        "Only stores whose Terms of Service do not ban robots are read; robots.txt is always "
        "obeyed; no store is read faster than our pace or through a proxy.",
    ]
    journal = list(lineup.get("journal") or [])
    if journal:
        joins = [e for e in journal if e.get("action") == "joined"]
        battle = sum(1 for e in joins if e.get("via") == "battle")
        trial = len(joins) - battle
        # Taken off: benched by the rule above, or retired by hand as uncertain (D-086).
        benched = sum(1 for e in journal if e.get("action") in ("benched", "retired"))
        since = _day(min(str(e["on"]) for e in journal))
        came = f"{trial} {'store' if trial == 1 else 'stores'} joined from the trial"
        if battle:
            came += f", {battle} after both reads of a weekly battle,"
        out.append(
            f"Since {since}: {came} and {benched} "
            f"{'was' if benched == 1 else 'were'} taken off the list."
        )
    else:
        out.append("No store has joined from the trial or been taken off the list yet.")
    return out


# -- the workflow's lineup job ------------------------------------------------------


def _runs(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Today's lineup of the daily list (D-084)")
    p.add_argument("--stores", type=Path, default=Path("config/stores.yml"))
    p.add_argument("--data", type=Path, default=Path("data"))
    p.add_argument("--on", type=date.fromisoformat, required=True)
    p.add_argument("--vault", type=Path, help="the vault's f1/trial folder (optional)")
    a = p.parse_args(argv)
    import yaml  # the project's dependency; the job installs the project

    from pricemon.termsread import READ_FILE, load_read_on
    from pricemon.trial import graduates, public_counts, read_state

    raw = yaml.safe_load(a.stores.read_text(encoding="utf-8")) or {}
    path = a.data / LINEUP_FILE
    lineup = load_lineup(path)
    moved_raw = a.data / "moved.json"
    moved = json.loads(moved_raw.read_text("utf-8")).get("stores", {}) if moved_raw.exists() else {}
    retired = [str(r["id"]) for r in raw.get("retired") or []]
    grads: list[dict[str, Any]] = []
    counts: dict[str, Any] = {}
    vault_read = False
    if a.vault and (a.vault / "state.json").exists():
        try:
            state = read_state(a.vault)
            grads = graduates(state, a.on)
            counts = public_counts(state)
            vault_read = True
        except (OSError, ValueError, KeyError) as exc:
            print(f"trial vault not read: {type(exc).__name__}", file=sys.stderr)
    try:
        terms_read = load_read_on(a.stores.parent / READ_FILE)
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        print(f"terms record not read: {type(exc).__name__}", file=sys.stderr)
        terms_read = {}
    new = decide(
        a.on,
        list(raw.get("stores") or []),
        lineup,
        _runs(a.data / "runs.jsonl"),
        grads,
        moved=moved,
        retired=retired,
        trial=counts,
        vault_read=vault_read,
        terms_read=terms_read,
    )
    path.write_text(dump(new), encoding="utf-8")
    today = new["today"]
    # Counts and the public ids only: a graduate's name is public from today, its host is
    # in data/lineup.json; nothing of the trial list is printed.
    print(
        f"listed={today['listed']} benched={len(today['benched'])} joined={len(today['joined'])} "
        f"on_trial={counts.get('on_trial', 'unknown')} vault_read={str(vault_read).lower()}"
    )
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with Path(out).open("a", encoding="utf-8") as fh:
            fh.write(f"lineup={json.dumps(new, separators=(',', ':'), ensure_ascii=False)}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
