"""The battle survey: F1's own Terms check and recon features for candidates
(docs/battle.md, "The survey").

    python -m pricemon.battle.survey plan                     # shards=[1, ...] (counts only)
    python -m pricemon.battle.survey read --shard 3/20 --out DIR
    python -m pricemon.battle.survey merge --in DIR --date 2026-12-12 --counts proof/stores.json

Every command needs the vault (``BATTLE_VAULT_DIR``) and the key (fail closed).

``read``: for each candidate of the shard that is due (no F1 Terms reading, or one older
than 90 days, D-075), at the pace of F1's checks (``recon.read_terms_only``: robots.txt,
then the Terms search of D-043 with the fail-closed classifier of D-040 and D-075; 5 s +
3 s per store, 4 s + 2 s run-wide, a 429 pauses the run, 8 in a row halt it, INC-004,
INC-005). Only a ``no_ban`` store is read further, with F1's recon (``recon.recon_store``:
the catalog to the variant cap, the product ``.js``, the product page's currency,
``/meta.json``), for its tier. A candidate the shard's budget does not reach stays due
for the next survey. Results go to ``--out`` and from there to the vault.

``merge``: the shards' results join the vault's list (``f1/stores.yml``): a store read
``no_ban`` enters or stays with the new date and features; a store read ``ban`` or
``none_found`` leaves; a store the latest battle saw answer 429, closed or without a
catalog moves to T5. The candidates keep their latest reading. The public counts are
rewritten (``proof/stores.json``).
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import io
import json
import math
import re
import sys
import time
import zlib
from collections import Counter
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import yaml

from pricemon.battle import storelist, vault
from pricemon.polite import EdgeGuard, PoliteConfig, StoreSession, make_client
from pricemon.recon import Candidate, read_terms_only, recon_store

TERMS_DAYS = 90  # a reading is due again after 90 days (D-075)
# A candidate that blocked the survey, answered 429 or did not answer is recorded with
# that result and not asked again for as long: a block is a result, never retried.
SURVEY_DAYS = 90
BUDGET_S = 24 * 60
PER_SHARD = 70  # candidates a shard can reach at the checks pace in its budget
MAX_SHARDS = 20
CONCURRENCY = 4


def _recent(record: dict[str, Any] | None, day: date, days: int) -> bool:
    checked = (record or {}).get("checked")
    return bool(checked) and date.fromisoformat(str(checked)) >= day - timedelta(days=days)


def due(
    candidates: list[dict[str, Any]], day: date, skip: dict[str, str] | None = None
) -> list[dict[str, Any]]:
    """Candidates without an F1 Terms reading, or with one older than 90 days; not one the
    survey recorded as refusing in the last 90 days, nor one in ``skip`` (what the other
    battle folders recorded, ``storelist.refusals``)."""
    skip = skip or {}
    return [
        c
        for c in candidates
        if storelist.bare(c["host"]) not in skip
        and not _recent(c.get("f1_survey"), day, SURVEY_DAYS)
        and not _recent(c.get("f1_terms"), day, TERMS_DAYS)
    ]


def stop_class(reason: str | None) -> str | None:
    """What a candidate's own stop says (blocked, rate_limited, unreachable); None when the
    candidate was not reached or the run halted (the shard's budget or a breaker: not the
    candidate's answer)."""
    r = reason or ""
    if not r or r.startswith("run halted") or "(run halted" in r:
        return None
    if r.startswith("blocked"):
        return "blocked"
    if re.search(r"\bhttp 429\b|Retry-After", r):
        return "rate_limited"
    if re.search(r"unreachable|network error|http error|\bhttp 5\d\d\b", r):
        return "unreachable"
    return None


def other_folders(folder: Path) -> list[Path]:
    """The vault's other battle folders, next to ``f1``."""
    return sorted(
        p
        for p in folder.parent.iterdir()
        if p.is_dir() and p != folder and not p.name.startswith(".")
    )


def shard_of(host: str, n: int) -> int:
    """1-based shard of a host: CRC32, so a host is read by one shard only."""
    return zlib.crc32(storelist.bare(host).encode()) % n + 1


def plan(candidates: list[dict[str, Any]], day: date, skip: dict[str, str] | None = None) -> int:
    n_due = len(due(candidates, day, skip))
    return max(1, min(MAX_SHARDS, math.ceil(n_due / PER_SHARD)))


async def survey_one(session: StoreSession, cand: dict[str, Any], day: date) -> dict[str, Any]:
    """F1's Terms check, then F1's recon features for a no_ban store; no page is kept."""
    c = Candidate(store=cand["host"], domain=cand["host"], category=cand.get("category") or "")
    row = await read_terms_only(session, c)
    out: dict[str, Any] = {
        "host": cand["host"],
        "served_host": row["host"],
        "category": cand.get("category") or storelist.OTHER,
        "terms": None,
        "requests": row["requests"],
        "retry_causes": row["retry_causes"],
        "stopped_reason": row["stopped_reason"],
    }
    if row["terms"]:
        out["terms"] = {
            "result": row["terms"],
            "checked": day.isoformat(),
            "page": row["terms_page"],
            "source": row["terms_source"],
        }
    if row["terms"] != "no_ban":
        return out
    res = await recon_store(session, Candidate(c.store, row["host"] or c.domain, c.category))
    feats = storelist.recon_features(res.to_dict())
    feats["rate_limited"] = feats["rate_limited"] or any(
        str(x).startswith("http 429") for x in row["retry_causes"]
    )
    out.update(
        features=feats,
        served_host=res.host or out["served_host"],
        requests=session.requests_made,
        stopped_reason=res.stopped_reason,
    )
    return out


async def read(
    cands: list[dict[str, Any]],
    day: date,
    *,
    budget_s: float = BUDGET_S,
    client: httpx.AsyncClient | None = None,
    edge: EdgeGuard | None = None,
) -> tuple[list[dict[str, Any]], EdgeGuard]:
    edge = edge or EdgeGuard(interval_s=4.0, jitter_s=2.0, deadline=time.monotonic() + budget_s)
    config = PoliteConfig(delay_s=5.0, jitter_s=3.0)
    gate = asyncio.Semaphore(CONCURRENCY)
    rows: list[dict[str, Any]] = []
    async with contextlib.nullcontext(client) if client else make_client() as http:

        async def one(cand: dict[str, Any]) -> None:
            async with gate:
                if edge.halted_reason:
                    return  # not reached: due for the next survey
                session = StoreSession(
                    client=http,
                    base_url=f"https://{cand['host']}",
                    config=config,
                    edge=edge,
                    sleep=edge.sleep,
                    clock=edge.clock,
                )
                try:
                    rows.append(await survey_one(session, cand, day))
                except Exception as exc:  # one candidate never stops the survey
                    rows.append({"host": cand["host"], "terms": None, "error": type(exc).__name__})

        await asyncio.gather(*(one(c) for c in cands))
    return rows, edge


def _load_candidates(folder: Path) -> list[dict[str, Any]]:
    raw = yaml.safe_load((folder / vault.CANDIDATES_FILE).read_text("utf-8")) or {}
    return list(raw.get("candidates") or [])


def latest_battle(folder: Path) -> dict[str, str]:
    """Outcome per store id of the newest battle run in the vault (empty when none)."""
    runs = sorted(p for p in folder.glob("20*/stores.jsonl"))
    if not runs:
        return {}
    return {r["id"]: r["outcome"] for r in vault.read_jsonl(runs[-1])}


def merge(folder: Path, rows: list[dict[str, Any]], day: date, survey_id: str) -> dict[str, int]:
    """Apply a survey's readings to the vault's list and candidates; returns counts."""
    stores = {s.id: s for s in storelist.load(folder)}
    cands = {storelist.bare(c["host"]): c for c in _load_candidates(folder)}
    seen: Counter[str] = Counter()
    for r in rows:
        terms = r.get("terms")
        c = cands.setdefault(storelist.bare(r["host"]), {"host": r["host"], "sources": []})
        stop = stop_class(r.get("stopped_reason"))
        if not terms:
            if stop:
                c["f1_survey"] = {"result": stop, "checked": day.isoformat()}
            seen[f"stopped_{stop}" if stop else "unread"] += 1
            continue
        seen[terms["result"]] += 1
        host = r.get("served_host") or r["host"]
        sid = storelist.store_id(host)
        feats = dict(r.get("features") or {})
        if (
            terms["result"] == "no_ban"
            and not feats.get("products_json")
            and r.get("stopped_reason")
        ):
            # The recon was cut short: no tier, so not listed; the candidate stays due
            # unless the store itself refused (a block is a result).
            seen["features_cut"] += 1
            if stop:
                c["f1_survey"] = {"result": stop, "checked": day.isoformat()}
            continue
        c["f1_terms"] = {"result": terms["result"], "checked": terms["checked"]}
        if terms["result"] != "no_ban":
            stores.pop(sid, None)
            stores.pop(storelist.store_id(r["host"]), None)
            continue
        if not feats.get("products_json"):
            seen["not_shopify"] += 1
            stores.pop(sid, None)
            continue
        tier, why = storelist.assign_tier(feats)
        stores[sid] = storelist.BattleStore(
            host=host,
            category=r.get("category") or storelist.OTHER,
            tier=tier,
            tier_why=why,
            terms=storelist.Terms("no_ban", terms["checked"], survey_id, terms.get("page")),
            features=feats,
            evidence=[survey_id],
        )
    hard = {"rate_limited": "rate_limited", "closed": "closed", "no_products_json": "products_json"}
    for sid, outcome in latest_battle(folder).items():
        s = stores.get(sid)
        if s is None or outcome not in hard:
            continue
        key = hard[outcome]
        s.features[key] = key != "products_json"
        s.tier, s.tier_why = storelist.assign_tier(s.features)
        if "latest battle" not in s.evidence:
            s.evidence.append("latest battle")
    storelist.save(folder, list(stores.values()), day, [f"{survey_id} and earlier"])
    (folder / vault.CANDIDATES_FILE).write_text(
        "# The F1 battle candidate pool (private; docs/battle.md).\n"
        + yaml.safe_dump(
            {"built": day.isoformat(), "candidates": [cands[h] for h in sorted(cands)]},
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    seen["listed"] = len(stores)
    return dict(seen)


def _parse_shard(text: str) -> tuple[int, int]:
    k, _, n = text.partition("/")
    if not 1 <= int(k) <= int(n):
        raise argparse.ArgumentTypeError(f"shard {text} out of range")
    return int(k), int(n)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("plan")
    r = sub.add_parser("read")
    r.add_argument("--shard", type=_parse_shard, required=True)
    r.add_argument("--out", type=Path, required=True)
    r.add_argument("--budget-s", type=float, default=BUDGET_S)
    m = sub.add_parser("merge")
    m.add_argument("--in", dest="src", type=Path, required=True)
    m.add_argument("--date", required=True)
    m.add_argument("--counts", type=Path, required=True)
    parser.add_argument("--day", default=datetime.now(UTC).date().isoformat())
    args = parser.parse_args(argv)
    folder = vault.require()  # fail closed: no key, no vault, no store list
    day = date.fromisoformat(args.day)
    cands = _load_candidates(folder)
    skip = storelist.refusals(other_folders(folder))
    if args.cmd == "plan":
        n = plan(cands, day, skip)
        print(f"shards={json.dumps(list(range(1, n + 1)))}")
        print(f"candidates due: {len(due(cands, day, skip))} of {len(cands)}")
        return 0
    if args.cmd == "read":
        k, n = args.shard
        mine = [c for c in due(cands, day, skip) if shard_of(c["host"], n) == k]
        log = io.StringIO()
        try:
            with vault.quiet(log):
                rows, edge = asyncio.run(read(mine, day, budget_s=args.budget_s))
        except vault.PrivateFailure as exc:
            args.out.mkdir(parents=True, exist_ok=True)
            (args.out / f"survey-{k}.log").write_text(log.getvalue(), encoding="utf-8")
            print(f"survey shard {k}/{n} broke ({exc}); the traceback is in its private log")
            return 1
        vault.write_jsonl(args.out / f"survey-{k}.jsonl", rows)
        (args.out / f"survey-{k}.log").write_text(log.getvalue(), encoding="utf-8")
        results = Counter((r.get("terms") or {}).get("result", "unread") for r in rows)
        print(
            json.dumps(
                {
                    "shard": f"{k}/{n}",
                    "candidates": len(mine),
                    "reached": len(rows),
                    "terms": dict(sorted(results.items())),
                    "halted": bool(edge.halted_reason),
                },
                sort_keys=True,
            )
        )
        return 0
    rows = [row for p in sorted(args.src.rglob("survey-*.jsonl")) for row in vault.read_jsonl(p)]
    # A second survey on the same day gets its own id and file (survey-2026-12-10 wrote
    # over the first one's results; the vault's history still holds them).
    survey_id, n = f"survey-{args.date}", 2
    while (folder / "survey" / args.date / f"{survey_id}.jsonl").exists():
        survey_id, n = f"survey-{args.date}-r{n}", n + 1
    vault.write_jsonl(folder / "survey" / args.date / f"{survey_id}.jsonl", rows)
    counts = merge(folder, rows, date.fromisoformat(args.date), survey_id)
    raw = yaml.safe_load((folder / vault.STORES_FILE).read_text("utf-8")) or {}
    storelist.write_counts(args.counts, storelist.counts(storelist.load(folder), str(raw["built"])))
    print(json.dumps({"survey": survey_id, **dict(sorted(counts.items()))}, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
