"""The clock of the storm: time moves only when the test moves it.

:class:`StormClock` holds one wall time and one monotonic time that advance together.
:func:`storm_time` puts every ``pricemon`` module on that clock for the length of a
``with`` block:

* ``datetime.now()`` and ``time.monotonic()`` in the modules answer from the clock;
* ``asyncio.run`` runs on an event loop whose time is the clock's: a task that sleeps
  moves the clock forward instead of waiting, so a 37-minute run takes a second;
* the reader's pace keepers (``EdgeGuard``, ``StoreSession``) use the clock and a seeded
  random source, so the same seed gives the same run to the tenth of a second.

Nothing here weakens the pace: every wait the reader asks for is taken, in storm time.
"""

from __future__ import annotations

import asyncio
import contextlib
import importlib
import pickle
import pkgutil
import random
import selectors
import sys
import time as real_time
import types
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta, tzinfo
from typing import Any

import yaml

import pricemon

REAL_DATETIME = datetime


class StormClock:
    def __init__(self, start: datetime) -> None:
        self.wall = start.astimezone(UTC)
        self.mono = 1000.0

    def now(self) -> datetime:
        return self.wall

    def monotonic(self) -> float:
        return self.mono

    def advance(self, seconds: float) -> None:
        if seconds > 0:
            self.mono += seconds
            self.wall += timedelta(seconds=seconds)

    def set(self, when: datetime) -> None:
        """Move forward to ``when``; a time already passed is left alone."""
        self.advance((when.astimezone(UTC) - self.wall).total_seconds())


_CLOCK: StormClock | None = None


def current() -> StormClock:
    if _CLOCK is None:
        raise RuntimeError("the storm clock is not running")
    return _CLOCK


class _Meta(type):
    def __instancecheck__(cls, instance: object) -> bool:
        return isinstance(instance, REAL_DATETIME)

    def __subclasscheck__(cls, subclass: type) -> bool:
        return issubclass(subclass, REAL_DATETIME)


class StormDatetime(REAL_DATETIME, metaclass=_Meta):
    """``datetime`` as the patched modules see it: every value it makes is a plain
    ``datetime``; only "now" comes from the storm clock."""

    def __new__(cls, *args: Any, **kwargs: Any) -> Any:
        return REAL_DATETIME(*args, **kwargs)

    @classmethod
    def now(cls, tz: tzinfo | None = None) -> Any:
        moment = current().now()
        return moment.astimezone(tz) if tz is not None else moment.replace(tzinfo=None)

    @classmethod
    def utcnow(cls) -> Any:
        return current().now().replace(tzinfo=None)

    @classmethod
    def fromisoformat(cls, text: str) -> Any:
        return REAL_DATETIME.fromisoformat(text)

    @classmethod
    def strptime(cls, text: str, fmt: str) -> Any:
        return REAL_DATETIME.strptime(text, fmt)

    @classmethod
    def fromtimestamp(cls, stamp: float, tz: tzinfo | None = None) -> Any:
        return REAL_DATETIME.fromtimestamp(stamp, tz)

    @classmethod
    def combine(cls, *args: Any, **kwargs: Any) -> Any:
        return REAL_DATETIME.combine(*args, **kwargs)


class _Time(types.ModuleType):
    """The ``time`` module as the patched modules see it."""

    def __init__(self) -> None:
        super().__init__("time")

    def __getattr__(self, name: str) -> Any:
        return getattr(real_time, name)

    @staticmethod
    def monotonic() -> float:
        return current().monotonic()

    @staticmethod
    def time() -> float:
        return current().now().timestamp()

    @staticmethod
    def sleep(seconds: float) -> None:
        current().advance(seconds)


class LoopStuck(RuntimeError):
    """The event loop would wait for ever: nothing is scheduled and nothing can arrive."""


class _Selector:
    """Wraps the real selector: a wait with a timeout moves the storm clock instead."""

    def __init__(self, clock: StormClock) -> None:
        self._clock = clock
        self._inner = selectors.DefaultSelector()

    def select(self, timeout: float | None = None) -> list[tuple[selectors.SelectorKey, int]]:
        events = self._inner.select(0)
        if events:
            return events
        if timeout is None:
            raise LoopStuck("the storm loop has nothing to wait for")
        self._clock.advance(timeout)
        return []

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)


class StormLoop(asyncio.SelectorEventLoop):
    def __init__(self, clock: StormClock) -> None:
        super().__init__(selector=_Selector(clock))  # type: ignore[arg-type]
        self._storm = clock

    def time(self) -> float:
        return self._storm.monotonic()


class _Policy(asyncio.DefaultEventLoopPolicy):
    def __init__(self, clock: StormClock) -> None:
        super().__init__()
        self._storm = clock

    def new_event_loop(self) -> asyncio.AbstractEventLoop:
        return StormLoop(self._storm)


def import_all() -> None:
    """Import every pricemon module, so none is first imported (unpatched) mid-storm."""
    for info in pkgutil.walk_packages(pricemon.__path__, "pricemon."):
        with contextlib.suppress(ImportError):
            importlib.import_module(info.name)


@contextlib.contextmanager
def storm_time(clock: StormClock, seed: int, client_factory: Any) -> Iterator[StormClock]:
    """Run the block on the storm clock. ``client_factory()`` makes the reader's HTTP
    client (the fake edge)."""
    global _CLOCK
    import_all()
    import pricemon.polite as polite
    import pricemon.run as run_mod

    counter = iter(range(10**9))

    class Guard(polite.EdgeGuard):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            kwargs.setdefault("clock", clock.monotonic)
            kwargs.setdefault("rng", random.Random(f"{seed}|guard|{next(counter)}"))
            super().__init__(*args, **kwargs)

    class Session(polite.StoreSession):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            kwargs.setdefault("clock", clock.monotonic)
            kwargs.setdefault("rng", random.Random(f"{seed}|session|{next(counter)}"))
            super().__init__(*args, **kwargs)

    undo: list[tuple[Any, str, Any]] = []

    def put(obj: Any, name: str, value: Any) -> None:
        undo.append((obj, name, getattr(obj, name)))
        setattr(obj, name, value)

    shim = _Time()
    for name, module in list(sys.modules.items()):
        if module is None or not (name == "pricemon" or name.startswith("pricemon.")):
            continue
        if getattr(module, "datetime", None) is REAL_DATETIME:
            put(module, "datetime", StormDatetime)
        if getattr(module, "time", None) is real_time:
            put(module, "time", shim)
    put(run_mod, "EdgeGuard", Guard)
    put(run_mod, "StoreSession", Session)
    put(run_mod, "make_client", client_factory)
    # One process plays what the workflow runs as hundreds: each of them reads the store
    # list anew, and parsing that YAML was more than half of the storm's time. The same
    # text gives the same answer here, as a copy of its own each time.
    parsed: dict[str, bytes] = {}
    parse = yaml.safe_load

    def safe_load(stream: Any) -> Any:
        if not isinstance(stream, str):
            return parse(stream)
        if stream not in parsed:
            parsed[stream] = pickle.dumps(parse(stream))
        return pickle.loads(parsed[stream])

    put(yaml, "safe_load", safe_load)
    previous_policy = asyncio.get_event_loop_policy()
    previous_clock = _CLOCK
    asyncio.set_event_loop_policy(_Policy(clock))
    _CLOCK = clock
    try:
        yield clock
    finally:
        _CLOCK = previous_clock
        asyncio.set_event_loop_policy(previous_policy)
        for obj, name, value in reversed(undo):
            setattr(obj, name, value)
