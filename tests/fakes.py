"""Test doubles: a fake clock/sleep pair and a scripted HTTP transport."""

from __future__ import annotations

import asyncio
import random
from collections.abc import Callable, Coroutine
from dataclasses import dataclass, field
from typing import Any, TypeVar

import httpx

from pricemon.polite import PoliteConfig, StoreSession

Handler = Callable[[httpx.Request], httpx.Response]
T = TypeVar("T")


@dataclass
class FakeTime:
    now: float = 1000.0
    sleeps: list[float] = field(default_factory=list)

    def clock(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


def session_for(
    handler: Handler, base_url: str = "https://shop.example", config: PoliteConfig | None = None
) -> tuple[StoreSession, FakeTime, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def record(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return handler(request)

    client = httpx.AsyncClient(transport=httpx.MockTransport(record), follow_redirects=True)
    fake = FakeTime()
    session = StoreSession(
        client=client,
        base_url=base_url,
        config=config or PoliteConfig(delay_s=3.0, jitter_s=0.0),
        sleep=fake.sleep,
        clock=fake.clock,
        rng=random.Random(7),
    )
    return session, fake, seen


ROBOTS_SHOPIFY = """\
User-agent: *
Disallow: /admin
Disallow: /cart
Disallow: /checkout
Disallow: /collections/*sort_by*
Disallow: /search
Disallow: /products/*-remote

User-agent: Nutch
Disallow: /
"""


@dataclass
class VirtualClock:
    """A virtual clock whose sleeps interleave like a real event loop: every sleeping
    task wakes in the order of its wake time (FakeTime runs one task to its end before
    the next, the worst case for interleaving)."""

    now: float = 1000.0
    _waiters: list[tuple[float, int, asyncio.Future[None]]] = field(default_factory=list)
    _seq: int = 0

    def clock(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        fut: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        self._seq += 1
        self._waiters.append((self.now + max(0.0, seconds), self._seq, fut))
        await fut

    async def drive(self, main: Coroutine[Any, Any, T]) -> T:
        """Run ``main``, waking the earliest sleeper whenever every task waits."""
        task = asyncio.ensure_future(main)
        while not task.done():
            for _ in range(50):
                await asyncio.sleep(0)
            if self._waiters and not task.done():
                self._waiters.sort(key=lambda w: (w[0], w[1]))
                at, _, fut = self._waiters.pop(0)
                self.now = max(self.now, at)
                fut.set_result(None)
        return task.result()
