"""Polite HTTP access to a single store.

Rules enforced here (docs/decisions.md D-003, docs/incidents.md INC-001 and INC-004):

* robots.txt is fetched first and every request is checked against it
  (RFC 9309 semantics via Protego, including ``*`` and ``$`` wildcards).
* Requests to one store are spaced by a base delay plus random jitter; a larger
  ``Crawl-delay`` from robots.txt wins.
* Retries happen only for HTTP 429, HTTP 5xx and network errors, with
  exponential backoff. ``Retry-After`` is honoured; if it asks for longer than
  ``max_retry_after_s`` the store is stopped instead of waiting.
* A block or challenge page stops the store for the rest of the run: every
  later call raises :class:`StoreStopped` without touching the network.
"""

from __future__ import annotations

import asyncio
import email.utils
import random
import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Literal
from urllib.parse import urlencode, urlsplit

import httpx
from protego import Protego

from pricemon.moved import answer as moved_answer
from pricemon.signing import BOT_NAME, Signer

USER_AGENT = "ecommerce-price-monitor/0.1 (+https://steadydata.co/bot)"
ROBOTS_AGENT = "ecommerce-price-monitor"
ROBOTS_AGENTS = (ROBOTS_AGENT, BOT_NAME)

Expect = Literal["json", "html", "text"]

# Markers that only appear on challenge / interstitial pages, never on a normal
# storefront page. Checked against the first 32 KiB of the body, lower-cased.
# Deliberately excludes passive bot-management scripts that ship on normal pages
# (for example Cloudflare's /cdn-cgi/challenge-platform/scripts/jsd/main.js).
_CHALLENGE_MARKERS: tuple[tuple[str, str], ...] = (
    ("window._cf_chl_opt", "cloudflare challenge"),
    ("<title>just a moment...</title>", "cloudflare challenge"),
    ("<title>attention required! | cloudflare</title>", "cloudflare block"),
    ("px-captcha", "perimeterx captcha"),
    ("captcha-delivery.com", "datadome captcha"),
    ("_incapsula_resource", "imperva challenge"),
    ("sgcaptcha", "siteground captcha"),
)
_BLOCK_PATHS: tuple[tuple[str, str], ...] = (
    ("/challenge", "shopify bot challenge"),
    ("/password", "storefront password page"),
)


class StoreStopped(Exception):
    """The store is stopped for this run (block, challenge or exhausted retries)."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class WitnessDeferred(Exception):
    """This store's witness request (product .js or page) answered 429, or witness
    requests are cooling down after 429s from several stores (INC-015): the store's
    witness check waits for the end of the shard; its catalog is kept."""


# Witness requests: the second-source checks. Shopify can throttle these storefront
# pages while the catalog (/products.json) still answers (INC-014, INC-015).
WITNESS_KINDS = frozenset({"product .js", "product page"})
# Request classes for the store-scoped rules of the daily run (INC-015): a 429 is one
# store's answer unless CLASS_WIDE_HOSTS different stores answer 429 for the same class
# in a row, with no success of that class in between.
CATALOG, WITNESS = "catalog", "witness"
CLASS_WIDE_HOSTS = 3
# A refused runner (R-01, D-064): this many different stores in a row answer 429 to
# their catalog (/products.json; robots.txt answering 200 is no catalog success, the
# INC-005 pattern) with no catalog success in between. The runner's IP is refused, not
# the stores: the shard stops knocking, its unread stores are "not read: the runner was
# refused", and no store's pace or rest count changes. Stores slowed by the pace memory
# (D-056) are known to refuse on their own and never count towards it.
RUNNER_REFUSED_HOSTS = 5
RUNNER_REFUSED_HALT = "run halted: the runner was refused"
# Block reasons that are challenge or captcha pages: only these count towards the
# circuit breaker (INC-015). A plain 401/403 or a password page stops one store.
_CHALLENGES = frozenset(
    reason for _, reason in (*_CHALLENGE_MARKERS, ("/challenge", "shopify bot challenge"))
)


def request_class(kind: str) -> str:
    return WITNESS if kind in WITNESS_KINDS else CATALOG


def is_challenge(reason: str) -> bool:
    """Whether a stop reason is a challenge or captcha page (the breaker's signal)."""
    return any(c in reason for c in _CHALLENGES)


class WitnessThrottled(Exception):
    """A witness request still answered 429 after its retries (store-scoped mode):
    the store's second source is rate-limited for this run (INC-015)."""

    def __init__(self, kind: str) -> None:
        super().__init__(kind)
        self.kind = kind


class RobotsDisallowed(Exception):
    """robots.txt disallows the requested URL for our user agent."""


def detect_block(status: int, final_url: str, body_head: str) -> str | None:
    """Return a reason if the response is a block or challenge page, else ``None``."""
    path = urlsplit(final_url).path.rstrip("/")
    for prefix, reason in _BLOCK_PATHS:
        if path == prefix or path.startswith(prefix + "/"):
            return reason
    lowered = body_head[:32_768].lower()
    for marker, reason in _CHALLENGE_MARKERS:
        if marker in lowered:
            return reason
    if status in (401, 403):
        return f"http {status}"
    return None


def request_kind(url: str) -> str:
    """A coarse, content-free label for a request path, for retry diagnostics."""
    path = urlsplit(url).path
    if path == "/robots.txt":
        return "robots.txt"
    if path == "/products.json":
        return "products.json"
    if path.startswith("/products/") and path.endswith(".js"):
        return "product .js"
    if path.startswith("/products/"):
        return "product page"
    if path.startswith("/policies/"):
        return "terms page"
    return path.split("/")[1] if "/" in path[1:] else path


def parse_retry_after(value: str | None, now: datetime | None = None) -> float | None:
    """Parse a ``Retry-After`` header (delta-seconds or HTTP-date) into seconds."""
    if value is None:
        return None
    value = value.strip()
    if value.isdigit():
        return float(value)
    try:
        when = email.utils.parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    now = now or datetime.now(UTC)
    return max(0.0, (when - now).total_seconds())


@dataclass(frozen=True)
class PoliteConfig:
    delay_s: float = 3.0
    jitter_s: float = 2.0
    max_attempts: int = 4
    backoff_base_s: float = 2.0
    max_retry_after_s: float = 120.0
    country: str = "US"


@dataclass
class RobotsInfo:
    status: str = "not-fetched"  # ok | missing-4xx | unreachable | not-fetched
    http_status: int | None = None
    crawl_delay_s: float | None = None
    parser: Protego | None = None

    def allows(self, url: str) -> bool:
        if self.status == "missing-4xx":
            return True
        if self.status != "ok" or self.parser is None:
            return False
        # A store may shut out this project by its own name or the crawler's (D-096).
        return all(self.parser.can_fetch(url, name) for name in ROBOTS_AGENTS)


Sleep = Callable[[float], Awaitable[None]]


@dataclass
class EdgeGuard:
    """Run-wide pacing and circuit breaker shared by every store session.

    Shopify throttles per client IP across all shops on its edge, so per-store
    delays alone let the run as a whole go too fast (docs/incidents.md, INC-001).

    * ``deadline`` (monotonic seconds) is the run's time budget: once passed, no
      new request starts and sessions stop with ``run halted: time budget``;
    * ``succeeded()`` eases the interval back towards ``interval_s`` after
      ``ease_after`` successes in a row;
    * the circuit breaker halts the run when ``trip_after`` stores answered with a
      challenge or captcha page within ``window_s`` (INC-001; challenge pages only,
      INC-015).

    How a 429 is handled depends on ``store_scoped``:

    * ``store_scoped=True`` (the daily run, INC-015): a 429 is the answer of one store
      for one request class (catalog: robots.txt and ``/products.json``; witness:
      product ``.js`` and page). That store waits its own Retry-After; the rest of the
      run goes on at the normal pace. Only when ``CLASS_WIDE_HOSTS`` different stores
      answer 429 for the same class in a row (no success of that class in between) is
      the class throttled for this runner: catalog requests then pause run-wide for
      the Retry-After and the run-wide interval grows by ``backoff_factor`` (INC-004);
      witness requests cool down for the Retry-After, catalogs going on. A 429 never
      halts the run.
    * ``store_scoped=False`` (recon and checks): every 429 pauses every store for its
      Retry-After and slows the run-wide pace (INC-004), and ``max_consecutive_429``
      429s in a row halt the run instead of knocking (INC-005).
    """

    interval_s: float = 2.0
    jitter_s: float = 1.0
    trip_after: int = 4
    window_s: float = 120.0
    backoff_factor: float = 1.5
    max_interval_s: float = 12.0
    ease_after: int = 10
    max_consecutive_429: int = 8
    deadline: float | None = None
    sleep: Sleep = asyncio.sleep
    clock: Callable[[], float] = time.monotonic
    rng: random.Random = field(default_factory=random.Random)

    halted_reason: str | None = None
    t0: float = 0.0
    current_interval_s: float = 0.0
    throttle_events: int = 0
    cooldown_s: float = 0.0
    _next_at: float = 0.0
    _streak: int = 0
    # The daily run's store-scoped 429 rules (INC-015). Off for recon and checks.
    store_scoped: bool = False
    _consecutive_429: int = 0
    # Per request class: stores that answered 429 since the last success of the class.
    _class_hosts: dict[str, set[str]] = field(
        default_factory=lambda: {CATALOG: set(), WITNESS: set()}
    )
    # Witness requests cool down until this clock time after a class-wide throttle.
    _witness_until: float = 0.0
    # Class-wide throttles seen (store-scoped mode), by class.
    class_throttles: dict[str, int] = field(default_factory=lambda: {CATALOG: 0, WITNESS: 0})
    # Stores (not slowed by the pace memory) refused on their catalog since the last
    # catalog success: RUNNER_REFUSED_HOSTS of them stop the shard (R-01, D-064).
    _refused_hosts: set[str] = field(default_factory=set)
    runner_refused: bool = False
    _blocks: list[tuple[float, str]] = field(default_factory=list)
    _lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    def __post_init__(self) -> None:
        self.current_interval_s = self.current_interval_s or self.interval_s
        self.t0 = self.t0 or self.clock()

    @property
    def consecutive_429(self) -> int:
        """429s in a row with no success in between (recon and checks halt on these)."""
        return self._consecutive_429

    @property
    def witness_pauses(self) -> int:
        """Times the witness class was throttled for this runner (run record field)."""
        return self.class_throttles[WITNESS]

    def class_wide(self, cls: str) -> bool:
        """The class is refused by several stores in a row right now (INC-015)."""
        return len(self._class_hosts[cls]) >= CLASS_WIDE_HOSTS

    def witness_cooling(self) -> float:
        """Seconds left of the witness cooldown (0 when witness requests may go)."""
        return max(0.0, self._witness_until - self.clock())

    def reset_class(self, cls: str) -> None:
        """Forget the class's recent 429s: a retry pass after a cooldown looks afresh."""
        self._class_hosts[cls].clear()
        if cls == CATALOG:
            self._refused_hosts.clear()

    @property
    def recent_blocks(self) -> int:
        """Stores blocked within the breaker's window."""
        now = self.clock()
        return sum(1 for t, _ in self._blocks if now - t <= self.window_s)

    def check_deadline(self) -> None:
        if self.deadline is not None and self.clock() >= self.deadline and not self.halted_reason:
            self.halted_reason = "run halted: time budget reached"

    async def wait_turn(self) -> None:
        async with self._lock:
            # A cooldown set while this request waited (a 429 answered meanwhile)
            # still holds: wait again until the run-wide turn has really come (INC-015).
            while (wait := self._next_at - self.clock()) > 0:
                await self.sleep(wait)
            self._next_at = (
                self.clock() + self.current_interval_s + self.rng.uniform(0.0, self.jitter_s)
            )

    def _pause_run(self, retry_after_s: float) -> None:
        until = self.clock() + retry_after_s
        if until > self._next_at:
            self.cooldown_s += until - max(self._next_at, self.clock())
            self._next_at = until
        self.current_interval_s = min(
            self.max_interval_s, self.current_interval_s * self.backoff_factor
        )

    def throttled(
        self, retry_after_s: float, kind: str = "", host: str = "", *, own_limit: bool = False
    ) -> bool:
        """Record a 429. Returns whether it is part of a class-wide throttle (always
        True outside the store-scoped mode, where every 429 is run-wide).

        ``own_limit``: the store is known to refuse on its own (slowed by the pace
        memory, D-056); its 429 never counts towards a refused runner."""
        self.throttle_events += 1
        self._streak = 0
        if not self.store_scoped:
            # Recon and checks: every 429 pauses the run (INC-004); a long run of them
            # halts it (INC-005).
            self._consecutive_429 += 1
            if self._consecutive_429 >= self.max_consecutive_429 and self.halted_reason is None:
                self.halted_reason = (
                    f"run halted: edge throttling persisted ({self._consecutive_429} 429s in a row)"
                )
            self._pause_run(retry_after_s)
            return True
        cls = request_class(kind)
        self._class_hosts[cls].add(host)
        if cls == CATALOG and not own_limit:
            self._refused_hosts.add(host)
            if len(self._refused_hosts) >= RUNNER_REFUSED_HOSTS and self.halted_reason is None:
                # The INC-005 pattern: robots.txt answers, every catalog is refused. The
                # runner's IP is refused; knocking for the rest of the budget would only
                # blame every store (R-01, D-064).
                self.runner_refused = True
                self.halted_reason = (
                    f"{RUNNER_REFUSED_HALT} ({len(self._refused_hosts)} stores in a row "
                    "answered 429 to their catalog)"
                )
        if not self.class_wide(cls):
            return False  # one store's answer: only that store waits (INC-015)
        self.class_throttles[cls] += 1
        if cls == WITNESS:
            self._witness_until = max(self._witness_until, self.clock() + retry_after_s)
        else:
            self._pause_run(retry_after_s)
        return True

    def succeeded(self, kind: str = "") -> None:
        self._consecutive_429 = 0
        # robots.txt answering is no catalog success: a runner refused for the catalog
        # only still gets robots.txt (INC-005, R-01), so it never clears the streak.
        if kind != "robots.txt":
            cls = request_class(kind)
            self._class_hosts[cls].clear()
            if cls == CATALOG:
                self._refused_hosts.clear()
        self._streak += 1
        if self._streak >= self.ease_after and self.current_interval_s > self.interval_s:
            self.current_interval_s = max(
                self.interval_s, self.current_interval_s / self.backoff_factor
            )
            self._streak = 0

    def record_block(self, host: str) -> None:
        """A store answered with a challenge or captcha page (the breaker's signal)."""
        now = self.clock()
        self._blocks = [(t, h) for t, h in self._blocks if now - t <= self.window_s]
        self._blocks.append((now, host))
        hosts = {h for _, h in self._blocks}
        if len(hosts) >= self.trip_after and self.halted_reason is None:
            self.halted_reason = (
                f"run halted: {len(hosts)} stores answered challenge pages within "
                f"{self.window_s:.0f}s"
            )


@dataclass
class StoreSession:
    """Sequential, rate-limited access to one store."""

    client: httpx.AsyncClient
    base_url: str
    config: PoliteConfig = field(default_factory=PoliteConfig)
    sleep: Sleep = asyncio.sleep
    clock: Callable[[], float] = time.monotonic
    rng: random.Random = field(default_factory=random.Random)
    edge: EdgeGuard | None = None
    # Store-scoped mode (INC-015): a witness 429 defers this store's witness check to
    # the end of the shard instead of retrying in place. The deferred pass and the late
    # retry pass set it to False (they retry in place, bounded by their attempts).
    defer_witness: bool = True

    robots: RobotsInfo = field(default_factory=RobotsInfo)
    stopped_reason: str | None = None
    requests_made: int = 0
    retries_made: int = 0
    retry_causes: list[str] = field(default_factory=list)
    retry_details: list[str] = field(default_factory=list)
    request_log: list[tuple[float, str, str]] = field(default_factory=list)
    # 429s this store got while several stores were refused for the same class: the
    # runner's limit, not this store's (pace and resting ignore them, INC-015).
    class_wide_429s: int = 0
    # The store is slowed by the pace memory (D-056): its catalog 429s are its own and
    # never count towards a refused runner (D-064).
    known_slow: bool = False
    _next_at: float = 0.0

    def __post_init__(self) -> None:
        self.base_url = self.base_url.rstrip("/")

    @property
    def host(self) -> str:
        return urlsplit(self.base_url).netloc

    # -- pacing -----------------------------------------------------------
    def _gap(self) -> float:
        base = max(self.config.delay_s, self.robots.crawl_delay_s or 0.0)
        return base + self.rng.uniform(0.0, self.config.jitter_s)

    async def _wait_turn(self) -> None:
        wait = self._next_at - self.clock()
        if wait > 0:
            await self.sleep(wait)

    def _stop(self, reason: str) -> StoreStopped:
        self.stopped_reason = reason
        if self.edge is not None and reason.startswith("blocked") and is_challenge(reason):
            self.edge.record_block(self.host)
        return StoreStopped(reason)

    def _scoped(self) -> bool:
        return self.edge is not None and self.edge.store_scoped

    # -- low level ----------------------------------------------------------
    async def _send(
        self,
        url: str,
        accept: str,
        *,
        follow_redirects: bool = True,
        max_attempts: int | None = None,
    ) -> httpx.Response:
        """Send one GET with retry rules applied. Raises StoreStopped.

        ``max_attempts`` lowers the configured attempt count for one request (the
        recon's terms page has a budget of 2 requests per store).
        """
        last_problem = "no attempt"
        kind = request_kind(url)
        witness = kind in WITNESS_KINDS
        retry_after: float | None = None
        attempts = min(self.config.max_attempts, max_attempts or self.config.max_attempts)
        for attempt in range(1, attempts + 1):
            if self.edge is not None:
                self.edge.check_deadline()
                if self.edge.halted_reason:
                    raise self._stop(self.edge.halted_reason)
                if (
                    witness
                    and self._scoped()
                    and self.defer_witness
                    and self.edge.witness_cooling()
                ):
                    raise WitnessDeferred(kind)
            await self._wait_turn()
            if self.edge is not None:
                if witness and self._scoped():
                    if self.defer_witness and self.edge.witness_cooling():
                        # The class cooled down while this store waited its turn.
                        raise WitnessDeferred(kind)
                    while (cool := self.edge.witness_cooling()) > 0:
                        await self.sleep(cool)  # the deferred pass waits for the class
                    self.edge.check_deadline()
                    if self.edge.halted_reason:
                        raise self._stop(self.edge.halted_reason)
                await self.edge.wait_turn()
                # A halt (a refused runner, the breaker, the budget) set while this
                # request waited its run-wide turn stops it too (D-064).
                self.edge.check_deadline()
                if self.edge.halted_reason:
                    raise self._stop(self.edge.halted_reason)
            self.requests_made += 1
            t = round(self.clock() - (self.edge.t0 if self.edge is not None else 0.0), 1)
            try:
                resp = await self.client.get(
                    url, headers={"Accept": accept}, follow_redirects=follow_redirects
                )
            except httpx.TransportError as exc:
                last_problem = f"network error: {type(exc).__name__}"
                self.request_log.append((t, kind, last_problem))
                wait = self.config.backoff_base_s * 2 ** (attempt - 1)
            else:
                # "200 via <host>": the answer came from another host, by a redirect or
                # a product page's refresh tag; a store that moved (D-082).
                self.request_log.append((t, kind, _answer(resp, url, kind)))
                if resp.status_code != 429 and resp.status_code < 500:
                    self._next_at = self.clock() + self._gap()
                    if self.edge is not None:
                        self.edge.succeeded(kind)
                    return resp
                last_problem = f"http {resp.status_code}"
                # A challenge served with 429/503 is a block, not a rate limit: never retry it.
                body_reason = detect_block(resp.status_code, str(resp.url), resp.text)
                if body_reason and body_reason != f"http {resp.status_code}":
                    raise self._stop(f"blocked: {body_reason} ({last_problem})")
                retry_after = parse_retry_after(resp.headers.get("Retry-After"))
                if retry_after is not None and retry_after > self.config.max_retry_after_s:
                    raise self._stop(f"{last_problem}, Retry-After {retry_after:.0f}s too long")
                backoff = self.config.backoff_base_s * 2 ** (attempt - 1)
                wait = max(backoff, retry_after or 0.0)
                if resp.status_code == 429 and self.edge is not None:
                    if (
                        self.edge.throttled(wait, kind, self.host, own_limit=self.known_slow)
                        and self._scoped()
                    ):
                        self.class_wide_429s += 1
                    if witness and self._scoped() and self.defer_witness:
                        # One store's witness page refused us: that store waits for the
                        # end of the shard, no retry in place (INC-015).
                        self._next_at = self.clock() + wait
                        self.retry_causes.append(last_problem)
                        self.retry_details.append(
                            f"{last_problem} on {kind}, retry-after "
                            + ("-" if retry_after is None else f"{retry_after:g}s")
                            + ", deferred"
                        )
                        raise WitnessDeferred(kind)
            if attempt < attempts:
                self.retries_made += 1
                self.retry_causes.append(last_problem)
                ra = "-" if retry_after is None else f"{retry_after:g}s"
                self.retry_details.append(f"{last_problem} on {kind}, retry-after {ra}")
                self._next_at = self.clock() + wait + self.rng.uniform(0.0, self.config.jitter_s)
        if witness and last_problem == "http 429" and self._scoped():
            # A witness page still refused after its retries: the store's second source
            # is rate-limited, which is not a catalog rate limit (INC-015).
            raise WitnessThrottled(kind)
        raise self._stop(f"retries exhausted: {last_problem}")

    # -- public API ---------------------------------------------------------
    async def load_robots(self) -> RobotsInfo:
        """Fetch robots.txt (following redirects to the canonical host)."""
        url = f"{self.base_url}/robots.txt"
        try:
            resp = await self._send(url, "text/plain")
        except StoreStopped as exc:
            # RFC 9309 section 2.3.1.4: unreachable robots.txt means full disallow.
            self.robots = RobotsInfo(status="unreachable")
            if exc.reason.startswith(("blocked", "run halted")):
                self.stopped_reason = f"{exc.reason} (robots.txt)"
            else:
                self.stopped_reason = f"robots.txt unreachable: {exc.reason}"
            return self.robots
        final = urlsplit(str(resp.url))
        self.base_url = f"{final.scheme}://{final.netloc}"
        reason = detect_block(resp.status_code, str(resp.url), resp.text)
        if reason and reason not in ("http 401", "http 403"):
            self.robots = RobotsInfo(status="unreachable", http_status=resp.status_code)
            self._stop(f"blocked: {reason} (robots.txt)")
            return self.robots
        if 400 <= resp.status_code < 500:
            # RFC 9309 section 2.3.1.3: 4xx means no restrictions.
            self.robots = RobotsInfo(status="missing-4xx", http_status=resp.status_code)
            return self.robots
        parser = Protego.parse(resp.text)
        delays = [d for name in ROBOTS_AGENTS if (d := parser.crawl_delay(name)) is not None]
        delay = max(delays) if delays else None
        self.robots = RobotsInfo(
            status="ok",
            http_status=resp.status_code,
            crawl_delay_s=float(delay) if delay is not None else None,
            parser=parser,
        )
        # The gap after this request must respect a Crawl-delay we only just learnt.
        self._next_at = self.clock() + self._gap()
        return self.robots

    def url_for(self, path: str, params: Mapping[str, str | int] | None = None) -> str:
        query: dict[str, str | int] = dict(params or {})
        query["country"] = self.config.country
        return f"{self.base_url}{path}?{urlencode(query)}"

    def allowed(self, path: str, params: Mapping[str, str | int] | None = None) -> bool:
        return self.robots.allows(self.url_for(path, params))

    async def get(
        self,
        path: str,
        params: Mapping[str, str | int] | None = None,
        expect: Expect = "json",
        *,
        follow_redirects: bool = True,
        max_attempts: int | None = None,
    ) -> httpx.Response:
        """GET ``path`` with ``country`` added. Raises RobotsDisallowed / StoreStopped."""
        if self.stopped_reason:
            raise StoreStopped(self.stopped_reason)
        url = self.url_for(path, params)
        if not self.robots.allows(url):
            raise RobotsDisallowed(url)
        accept = {
            "json": "application/json",
            "html": "text/html,application/xhtml+xml",
            "text": "text/plain",
        }[expect]
        resp = await self._send(
            url, accept, follow_redirects=follow_redirects, max_attempts=max_attempts
        )
        reason = detect_block(resp.status_code, str(resp.url), resp.text)
        if reason:
            raise self._stop(f"blocked: {reason}")
        return resp


def _answer(resp: httpx.Response, url: str, kind: str) -> str:
    html = ""
    if kind == "product page" and resp.status_code == 200:
        html = resp.text
    return moved_answer(resp.status_code, url, str(resp.url), kind, html)


def make_client(timeout_s: float = 30.0, signer: Signer | None = None) -> httpx.AsyncClient:
    """The client of every store request; with a ``signer`` each request is signed as
    SteadyDataBot (D-096)."""
    return httpx.AsyncClient(
        headers={"User-Agent": USER_AGENT, "Accept-Language": "en-US,en;q=0.8"},
        timeout=httpx.Timeout(timeout_s),
        follow_redirects=True,
        max_redirects=5,
        limits=httpx.Limits(max_connections=32, max_keepalive_connections=16),
        event_hooks={"request": [signer.sign]} if signer is not None else {},
    )
