"""Signed requests as SteadyDataBot (D-096)."""

from __future__ import annotations

import asyncio
import base64
import json
import pickle
import re
from datetime import UTC, date, datetime
from pathlib import Path

import httpx
import pytest
import yaml
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from pricemon import run as run_mod
from pricemon import signcheck
from pricemon.checks import run_request
from pricemon.polite import USER_AGENT, PoliteConfig, RobotsInfo, make_client
from pricemon.run import RunConfig, daily_signer, fetch_all
from pricemon.signing import (
    BOT_USER_AGENT,
    KEY_ENV,
    Signer,
    SigningError,
    in_signed_half,
    private_key,
    signer_from_env,
)
from pricemon.stores import Store, load_stores
from tests.fakes import ROBOTS_SHOPIFY, FakeTime, session_for

# The published example key of RFC 8037, appendix A: not a secret, and its thumbprint is
# in the RFC.
SEED = "nWGxne_9WmC6hEr0kuwsxERJxWl7MmkZcDusAxyuf2A"
PUBLIC = "11qYAYKxCrfVS_7TyWQHOg7hcvPapiMlrwIaaPcHURo"
THUMBPRINT = "kPrK_qmxVWaYVA9wwBF6Iuo3vVzz7TxHCTwXBygrS4k"
WORKFLOWS = Path(".github/workflows")


def signer() -> Signer:
    return Signer(private_key(SEED), clock=lambda: 1_798_000_000.9, nonce=lambda: "bm9uY2U=")


def verified(request: httpx.Request) -> bool:
    """RFC 9421, written out again: rebuild the signature base and check it."""
    label, params = request.headers["signature-input"].split("=", 1)
    assert label == "sig1"
    assert params.startswith('("@authority" "signature-agent");')
    base = (
        f'"@authority": {request.headers["host"]}\n'
        f'"signature-agent": {request.headers["signature-agent"]}\n'
        f'"@signature-params": {params}'
    )
    found = re.fullmatch(r"sig1=:([A-Za-z0-9+/=]+):", request.headers["signature"])
    assert found
    Ed25519PublicKey.from_public_bytes(signer().public_key).verify(
        base64.b64decode(found[1]), base.encode("ascii")
    )
    return True


def test_the_key_id_is_the_rfc_thumbprint_from_either_form_of_the_key() -> None:
    jwk = json.dumps({"kty": "OKP", "crv": "Ed25519", "d": SEED, "x": PUBLIC})
    standard = base64.b64encode(base64.urlsafe_b64decode(SEED + "=")).decode()
    for text in (SEED, f"  {standard}\n", jwk):
        assert Signer(private_key(text)).keyid == THUMBPRINT


def test_the_three_headers_and_the_signature() -> None:
    headers = signer().headers("Shop.Example:8443")
    assert headers["Signature-Agent"] == '"https://steadydata.co"'
    assert headers["Signature-Input"] == (
        'sig1=("@authority" "signature-agent");created=1798000000;'
        f'keyid="{THUMBPRINT}";alg="ed25519";expires=1798000060;nonce="bm9uY2U=";'
        'tag="web-bot-auth"'
    )
    request = httpx.Request("GET", "https://shop.example:8443/x", headers=headers)
    assert verified(request)


@pytest.mark.parametrize("bad", ["not base64 !", "c2hvcnQ=", "{", '{"kty":"RSA","d":"SECRETPART"}'])
def test_a_bad_key_is_named_without_showing_it(bad: str) -> None:
    with pytest.raises(SigningError) as caught:
        private_key(bad)
    assert bad not in str(caught.value)
    assert "SECRETPART" not in repr(caught.value)
    assert caught.value.__cause__ is None


def test_a_signer_never_shows_or_hands_over_its_key() -> None:
    s = signer()
    assert repr(s) == f"Signer(keyid='{THUMBPRINT}')"
    with pytest.raises(TypeError):
        pickle.dumps(s)


def test_no_key_is_no_signer() -> None:
    assert signer_from_env({}) is None
    assert signer_from_env({KEY_ENV: " \n"}) is None  # an unset secret arrives empty
    made = signer_from_env({KEY_ENV: SEED})
    assert made is not None
    assert made.keyid == THUMBPRINT


def fetch_through(client: httpx.AsyncClient, url: str) -> list[httpx.Request]:
    """The requests as they leave the client, a redirect to another host followed."""
    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(httpx.Request(request.method, request.url, headers=dict(request.headers)))
        if request.url.host == "shop.example":
            return httpx.Response(301, headers={"Location": "https://www.shop.example/x"})
        return httpx.Response(200, text="ok")

    client._transport = httpx.MockTransport(answer)
    client._mounts = {}

    async def go() -> None:
        async with client:
            await client.get(url)

    asyncio.run(go())
    return seen


def test_every_hop_is_signed_for_its_own_host() -> None:
    first, second = fetch_through(make_client(signer=signer()), "https://shop.example/x")
    assert (first.headers["host"], second.headers["host"]) == ("shop.example", "www.shop.example")
    assert verified(first)
    assert verified(second)
    assert first.headers["signature"] != second.headers["signature"]
    assert {first.headers["user-agent"], second.headers["user-agent"]} == {BOT_USER_AGENT}


def test_without_a_signer_a_request_is_as_before() -> None:
    for request in fetch_through(make_client(), "https://shop.example/x"):
        assert request.headers["user-agent"] == USER_AGENT
        assert not [name for name in request.headers if name.startswith("signature")]


def robots(text: str) -> RobotsInfo:
    session, _, _ = session_for(lambda _: httpx.Response(200, text=text))
    return asyncio.run(session.load_robots())


def test_a_store_can_shut_out_either_name() -> None:
    url = "https://shop.example/products.json"
    for name in ("SteadyDataBot", "ecommerce-price-monitor"):
        info = robots(f"User-agent: {name}\nDisallow: /\n\nUser-agent: *\nDisallow: /cart\n")
        assert not info.allows(url)
    assert robots("User-agent: OtherBot\nDisallow: /\n").allows(url)


def test_the_longer_crawl_delay_of_the_two_names_counts() -> None:
    text = "User-agent: SteadyDataBot\nCrawl-delay: 9\n\nUser-agent: *\nCrawl-delay: 2\n"
    assert robots(text).crawl_delay_s == 9.0
    assert robots("User-agent: *\nDisallow: /cart\n").crawl_delay_s is None


def test_the_daily_run_reads_with_the_signer_it_is_given(monkeypatch: pytest.MonkeyPatch) -> None:
    given: list[object] = []

    def client(**kw: object) -> httpx.AsyncClient:
        given.append(kw.get("signer"))
        return httpx.AsyncClient(
            transport=httpx.MockTransport(lambda _: httpx.Response(403, text=""))
        )

    monkeypatch.setattr(run_mod, "make_client", client)
    store = Store("shop", "Shop", "audio", "shop.example", "no_ban")
    pace = PoliteConfig(delay_s=0.0, jitter_s=0.0, max_attempts=1)
    s = signer()
    for wanted in (None, s):
        cfg = RunConfig(Path("x"), Path("x"), polite=pace, edge_interval_s=0.0, edge_jitter_s=0.0)
        cfg.signer = wanted
        asyncio.run(fetch_all([store], cfg, date(2026, 12, 28)))
    assert given == [None, s, None]  # with a key: one signed client beside the plain one


def test_each_store_is_read_whole_in_its_own_half(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, set[bool]] = {}

    def answer(request: httpx.Request) -> httpx.Response:
        seen.setdefault(request.url.host, set()).add("signature" in request.headers)
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text=ROBOTS_SHOPIFY)
        return httpx.Response(429, headers={"Retry-After": "0"}, text="slow down")

    real = make_client

    def client(**kw: Signer) -> httpx.AsyncClient:
        made = real(signer=kw.get("signer"))
        made._transport, made._mounts = httpx.MockTransport(answer), {}
        return made

    monkeypatch.setattr(run_mod, "make_client", client)
    stores = [Store(f"s{i}", f"S{i}", "audio", f"s{i}.example", "no_ban") for i in range(8)]
    pace = PoliteConfig(delay_s=0.0, jitter_s=0.0, max_attempts=1)
    cfg = RunConfig(Path("x"), Path("x"), polite=pace, edge_interval_s=0.0, edge_jitter_s=0.0)
    cfg.signer, cfg.budget_s = signer(), 60.0  # too short for a late pass
    asyncio.run(fetch_all(stores, cfg, date(2026, 12, 28)))
    assert seen == {s.host: {in_signed_half(s.id)} for s in stores}
    assert {in_signed_half(s.id) for s in stores} == {True, False}


def test_the_two_halves_are_alike() -> None:
    ids = [s.id for s in load_stores(Path("config/stores.yml"))]
    signed = sum(map(in_signed_half, ids))
    assert abs(2 * signed - len(ids)) <= len(ids) * 0.2


def test_a_broken_key_never_costs_a_day(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv(KEY_ENV, "SECRETPART")
    assert daily_signer() is None
    out = capsys.readouterr().out
    assert out.startswith("::warning::requests are not signed: ")
    assert "SECRETPART" not in out
    monkeypatch.setenv(KEY_ENV, SEED)
    made = daily_signer()
    assert made is not None
    assert capsys.readouterr().out == f"half of the stores signed: {THUMBPRINT}\n"
    monkeypatch.delenv(KEY_ENV)
    assert daily_signer() is None


def test_only_the_steps_that_read_stores_get_the_key() -> None:
    holders = []
    for path in sorted(WORKFLOWS.glob("*.yml")):
        flow = yaml.safe_load(path.read_text(encoding="utf-8"))
        assert KEY_ENV not in (flow.get("env") or {})
        for name, job in flow["jobs"].items():
            assert KEY_ENV not in (job.get("env") or {})
            for step in job.get("steps", []):
                if KEY_ENV in (step.get("env") or {}):
                    assert step["env"][KEY_ENV] == "${{ secrets.STEADYDATA_WBA_PRIVATE_KEY }}"
                    holders.append((path.name, name, step["name"]))
                assert KEY_ENV not in str(step.get("run", ""))
    assert holders == [
        ("checks.yml", "run", "Run check"),
        ("daily.yml", "fetch", "Read this shard's stores"),
    ]


# -- the live check ------------------------------------------------------------------


def shop(pages: int, unsigned_limit: int) -> httpx.MockTransport:
    """A store with ``pages`` catalog pages that refuses an unsigned reader after
    ``unsigned_limit`` requests, as Shopify's limit does."""
    count = {"unsigned": 0}

    def answer(request: httpx.Request) -> httpx.Response:
        if "signature" not in request.headers:
            count["unsigned"] += 1
            if count["unsigned"] > unsigned_limit:
                return httpx.Response(429, headers={"Retry-After": "60"}, text="slow down")
        path = request.url.path
        if path == "/robots.txt":
            return httpx.Response(200, text=ROBOTS_SHOPIFY)
        if path == "/products.json":
            n = 250 if int(request.url.params["page"]) < pages else 3
            return httpx.Response(200, json={"products": [{"handle": "tee"}] * n})
        return httpx.Response(200, text="{}")

    return httpx.MockTransport(answer)


def compared(transport: httpx.MockTransport) -> tuple[list[signcheck.ReadLog], FakeTime]:
    fake = FakeTime()

    def client_for(s: Signer | None) -> httpx.AsyncClient:
        client = make_client(signer=s)
        client._transport, client._mounts = transport, {}
        return client

    logs = asyncio.run(
        signcheck.compare(
            [Store("shop", "Shop", "audio", "shop.example", "no_ban")],
            signer(),
            PoliteConfig(delay_s=4.0, jitter_s=0.0, max_attempts=1),
            interval_s=3.0,
            jitter_s=0.0,
            wait_s=600.0,
            client_for=client_for,
            sleep=fake.sleep,
        )
    )
    return logs, fake


def test_the_check_shows_a_limit_that_only_unsigned_readers_meet() -> None:
    logs, fake = compared(shop(pages=4, unsigned_limit=3))
    unsigned, signed = logs
    assert (unsigned.whole, unsigned.pages) == (False, 2)
    assert unsigned.stopped == "retries exhausted: http 429"
    assert [a for _, _, a in unsigned.requests] == ["200", "200", "200", "429"]  # not retried
    assert (signed.whole, signed.pages, signed.products) == (True, 4, 753)
    assert len(signed.requests) == 7
    assert 600.0 in fake.sleeps
    assert signcheck.summary(logs) == {
        "unsigned": {"stores": 1, "read_whole": 0, "requests": 4, "answered_429": 1},
        "signed": {"stores": 1, "read_whole": 1, "requests": 7, "answered_429": 0},
    }


def test_the_check_says_when_signing_changes_nothing() -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text=ROBOTS_SHOPIFY)
        return httpx.Response(429, headers={"Retry-After": "60"}, text="slow down")

    logs, _ = compared(httpx.MockTransport(refuse))
    assert [x.whole for x in logs] == [False, False]
    assert signcheck.summary(logs)["signed"]["answered_429"] == 1


def test_the_check_asks_no_store_without_a_key(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def never(*_: object, **__: object) -> None:
        raise AssertionError("a store was asked")

    monkeypatch.setattr(signcheck, "compare", never)
    monkeypatch.setattr("pricemon.checks.RESULTS_DIR", tmp_path / "results")
    for value in ("", "SECRETPART"):
        monkeypatch.setenv(KEY_ENV, value)
        assert run_request(Path("checks/request.yml")) == 2
    assert "SECRETPART" not in capsys.readouterr().err
    assert not (tmp_path / "results").exists()  # so the same request can run again


def test_the_check_writes_counts_and_no_key(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    asked: list[object] = []

    async def compare(
        stores: list[Store], s: Signer, config: PoliteConfig, **kw: float
    ) -> list[signcheck.ReadLog]:
        asked.extend([*(x.id for x in stores), config.max_attempts, config.delay_s, kw["wait_s"]])
        return [
            signcheck.ReadLog("linsoul", False, stopped="retries exhausted: http 429"),
            signcheck.ReadLog("linsoul", True, 4, 803, True, None, [(1.0, "robots.txt", "200")]),
        ]

    monkeypatch.setattr(signcheck, "compare", compare)
    monkeypatch.setattr("pricemon.checks.RESULTS_DIR", tmp_path)
    monkeypatch.setenv(KEY_ENV, SEED)
    request = tmp_path / "request.yml"
    request.write_text("id: signed-x\ncheck: signed\nonly: [linsoul]\ndelay_s: 1\n")
    assert run_request(request) == 0
    assert asked == ["linsoul", 1, 4.0, 300.0]  # never faster than the daily pace
    text = (tmp_path / "signed-x" / "signed.md").read_text()
    data = json.loads((tmp_path / "signed-x" / "signed.json").read_text())
    assert "| signed | 1 | 1 | 1 | 0 |" in text
    assert data["meta"]["keyid"] == THUMBPRINT
    assert SEED not in text + json.dumps(data)
    assert datetime.fromisoformat(data["meta"]["finished_utc"]).tzinfo == UTC
