"""The live check ``check: signed`` (D-096): do signed requests get through where the
unsigned ones are refused?

A few listed stores are read twice on one runner, one request at a time and at the daily
pace: first unsigned, as the daily run reads them, then, after a wait, signed as
SteadyDataBot. Each read is robots.txt, the catalog pages, one product's ``.js`` and its
page. Nothing is retried: the first refusal ends that read. Unsigned goes first, so
whatever the first read used up counts against the signed one.

Only status codes, times and counts are kept. No price of this check reaches ``data/``,
so it is never a second read of a store that refused the day's run (D-087).
"""

from __future__ import annotations

import asyncio
import json
import sys
from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx

from pricemon.fetch import PAGE_LIMIT
from pricemon.pace import BASE_DELAY_S
from pricemon.polite import (
    USER_AGENT,
    EdgeGuard,
    PoliteConfig,
    RobotsDisallowed,
    StoreSession,
    StoreStopped,
    make_client,
)
from pricemon.signing import BOT_USER_AGENT, KEY_ENV, Signer, SigningError, signer_from_env
from pricemon.stores import Store, load_stores

WAIT_S = 300.0
MAX_CATALOG_PAGES = 8


@dataclass
class ReadLog:
    store: str
    signed: bool
    pages: int = 0
    products: int = 0
    whole: bool = False  # every catalog page, the .js and the product page answered
    stopped: str | None = None
    requests: list[tuple[float, str, str]] = field(default_factory=list)


async def read_once(session: StoreSession, store: Store, signed: bool) -> ReadLog:
    log = ReadLog(store.id, signed)
    try:
        await session.load_robots()
        handle = ""
        last = False
        while not last and log.pages < MAX_CATALOG_PAGES:
            page = log.pages + 1
            resp = await session.get("/products.json", {"limit": PAGE_LIMIT, "page": page})
            products = resp.json().get("products") if resp.status_code == 200 else None
            if not isinstance(products, list):
                raise StoreStopped(f"catalog page {page}: http {resp.status_code}, no catalog")
            log.pages = page
            log.products += len(products)
            handle = handle or next((str(p["handle"]) for p in products if p.get("handle")), "")
            last = len(products) < PAGE_LIMIT
        if handle:
            path = f"/products/{quote(handle)}"
            js = await session.get(f"{path}.js")
            page_answer = await session.get(path, expect="html")
            for what, resp in (("product .js", js), ("product page", page_answer)):
                if resp.status_code != 200:
                    raise StoreStopped(f"{what}: http {resp.status_code}")
        log.whole = bool(handle)
    except StoreStopped as exc:
        log.stopped = exc.reason
    except RobotsDisallowed:
        log.stopped = "robots.txt disallows"
    except (ValueError, AttributeError):
        log.stopped = "the answer was not JSON"
    log.requests = list(session.request_log)
    return log


async def compare(
    stores: list[Store],
    signer: Signer,
    config: PoliteConfig,
    *,
    interval_s: float,
    jitter_s: float,
    wait_s: float = WAIT_S,
    client_for: Callable[[Signer | None], httpx.AsyncClient] = lambda s: make_client(signer=s),
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> list[ReadLog]:
    logs: list[ReadLog] = []
    for arm in (None, signer):
        if arm is not None:
            await sleep(wait_s)
        # Its own guard: a pause the unsigned read earned never slows or helps the other.
        edge = EdgeGuard(interval_s=interval_s, jitter_s=jitter_s, sleep=sleep)
        async with client_for(arm) as client:
            for store in stores:
                session = StoreSession(client, store.base_url, config, edge=edge, sleep=sleep)
                logs.append(await read_once(session, store, arm is not None))
    return logs


def summary(logs: list[ReadLog]) -> dict[str, Any]:
    def arm(signed: bool) -> dict[str, int]:
        mine = [x for x in logs if x.signed is signed]
        answers = [a for x in mine for _, _, a in x.requests]
        return {
            "stores": len(mine),
            "read_whole": sum(x.whole for x in mine),
            "requests": len(answers),
            "answered_429": sum(a.startswith("429") for a in answers),
        }

    return {"unsigned": arm(False), "signed": arm(True)}


def render(meta: dict[str, Any], logs: list[ReadLog]) -> str:
    lines = [
        f"# Signed check `{meta['id']}`",
        "",
        f"- started: {meta['started_utc']}, finished: {meta['finished_utc']}",
        f"- run: {meta['run_url'] or 'local'}",
        f"- key id: {meta['keyid']}",
        "",
        "| arm | stores | read whole | requests | answered 429 |",
        "|---|---:|---:|---:|---:|",
    ]
    for name, a in meta["summary"].items():
        lines.append(
            f"| {name} | {a['stores']} | {a['read_whole']} | {a['requests']} "
            f"| {a['answered_429']} |"
        )
    lines += [
        "",
        "| store | arm | pages | products | result | answers |",
        "|---|---|---:|---:|---|---|",
    ]
    for x in logs:
        answers = ", ".join(a for _, _, a in x.requests)
        lines.append(
            f"| {x.store} | {'signed' if x.signed else 'unsigned'} | {x.pages} | {x.products} "
            f"| {'whole' if x.whole else x.stopped} | {answers} |"
        )
    return "\n".join(lines) + "\n"


def write_check(request: dict[str, Any], meta: dict[str, Any], out_dir: Path) -> int:
    """Run the check a request describes (``only``: ids of listed stores) and write
    ``signed.json`` and ``signed.md``. Without the key nothing is asked of any store."""
    try:
        signer = signer_from_env()
    except SigningError as exc:
        print(f"signed check: {exc}", file=sys.stderr)
        return 2
    if signer is None:
        print(f"signed check: {KEY_ENV} is not set, no store was asked", file=sys.stderr)
        return 2
    listed = {s.id: s for s in load_stores(Path(request.get("stores", "config/stores.yml")))}
    missing = [i for i in request["only"] if i not in listed]
    if missing:
        raise ValueError(f"'only' names stores that are not listed: {missing}")
    config = PoliteConfig(
        delay_s=max(BASE_DELAY_S, float(request.get("delay_s", BASE_DELAY_S))),
        jitter_s=float(request.get("jitter_s", 3.0)),
        max_attempts=1,
    )
    logs = asyncio.run(
        compare(
            [listed[i] for i in request["only"]],
            signer,
            config,
            interval_s=float(request.get("edge_interval_s", 3.0)),
            jitter_s=float(request.get("edge_jitter_s", 1.5)),
            wait_s=float(request.get("wait_s", WAIT_S)),
        )
    )
    meta |= {
        "finished_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "user_agent": f"{USER_AGENT} and {BOT_USER_AGENT}",
        "keyid": signer.keyid,
        "summary": summary(logs),
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    result = {"meta": meta, "results": [asdict(x) for x in logs]}
    (out_dir / "signed.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    (out_dir / "signed.md").write_text(render(meta, logs), encoding="utf-8")
    return 0
