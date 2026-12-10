"""The battle runner on fixture stores: F1's own collector path, in dry run, every outcome
named, counts only in the log (docs/battle.md, "The read", "Outcomes")."""

from __future__ import annotations

import asyncio
import json
import re
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest

from pricemon.battle import outcomes, runner, storelist
from pricemon.battle.fakeshop import FakeShops, ShopSpec, VirtualClock, load_specs
from pricemon.fetch import FetchStatus, StoreFetch, WitnessResult

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures" / "battle" / "stores.yml"
DAY = date(2026, 12, 9)
EXPECTED = {
    "plain-coffee": "ok",
    "plain-audio-crawl-delay": "ok",
    "plain-robots-404": "ok",
    "big-outdoor": "ok",
    "huge-catalog": "partial",
    "variants-apparel": "ok",
    "sale-beauty": "ok",
    "cad-store": "wrong_currency",
    "eur-store": "wrong_currency",
    "markets-usd-page": "wrong_currency",
    "eur-shop-usd-page": "ok",
    "spirits-titles": "held",
    "catalog-429": "rate_limited",
    "catalog-429-page3": "rate_limited",
    "retry-after-long": "rate_limited",
    "password-store": "closed",
    "closed-402": "closed",
    "headless-404": "no_products_json",
    "headless-html": "no_products_json",
    "broken-page2": "parse_error",
    "challenge": "blocked",
    "redirect-loop": "closed",
    "moved-host": "held",
    "robots-503": "closed",
    "js-404": "held",
    "js-mismatch": "held",
    "page-no-currency": "held",
    "js-429": "rate_limited",
    "odd-values": "held",
}


def _read(specs: list[ShopSpec], budget_s: float = runner.BUDGET_S) -> runner.ShardResult:
    stores = runner.fixture_stores(specs)
    clock = VirtualClock()
    client = httpx.AsyncClient(transport=httpx.MockTransport(FakeShops(specs)))
    coro = runner.read_shard(
        stores, DAY, budget_s=budget_s, client=client, sleep=clock.sleep, clock=clock.clock
    )
    return asyncio.run(clock.drive(coro))


@pytest.fixture(scope="module")
def fixture_run() -> dict[str, dict[str, Any]]:
    res = _read(load_specs(FIXTURES))
    return {r["host"].split(".")[0]: r for r in res.results}


def test_every_fixture_store_gets_the_outcome_its_recorded_features_call_for(
    fixture_run: dict[str, dict[str, Any]],
) -> None:
    assert {k: v["outcome"] for k, v in fixture_run.items()} == EXPECTED


def test_details_name_the_check_that_decided(fixture_run: dict[str, dict[str, Any]]) -> None:
    detail = {k: v["detail"] for k, v in fixture_run.items()}
    assert detail["password-store"] == "password page"
    assert detail["closed-402"] == "http 402"
    assert detail["moved-host"] == "host outside config"
    assert detail["js-404"] == "second source not on the storefront"
    assert detail["js-mismatch"] == "second source disagreed"
    assert detail["page-no-currency"] == "currency not proven"
    assert detail["odd-values"] == "guard hold"
    assert detail["spirits-titles"] == "content screen"
    # The titles that fired go to the private row, for the run's review queue.
    assert "alcohol" in fixture_run["spirits-titles"]["content_flags"]
    assert detail["huge-catalog"] == "more than 40 catalog pages"
    assert detail["cad-store"] == "page currency CAD"
    assert detail["challenge"] == "cloudflare challenge"


def test_rows_time_and_requests_are_recorded(fixture_run: dict[str, dict[str, Any]]) -> None:
    big = fixture_run["big-outdoor"]
    assert big["rows"] == 2147
    assert big["pages"] == 9
    assert big["requests"] == 12  # robots.txt, 9 catalog pages, .js, the product page
    assert big["answers"]["products.json"] == {"200": 9}
    assert big["time_s"] > 0
    assert fixture_run["variants-apparel"]["rows"] == 80 * 12
    assert fixture_run["catalog-429"]["rows"] == 0
    # 4 tries, then the daily run's late retry pass: 2 more after its cooldown (D-056),
    # when the shard still has time and the edge is not refusing several stores.
    late = fixture_run["catalog-429"]["late_retry"]
    tries = 6 if late.startswith("failed again") else 4
    assert late.startswith(("failed again", "skipped"))
    assert fixture_run["catalog-429"]["answers"]["products.json"] == {"429": tries}


def test_no_fixture_store_is_flagged_since_inc017(
    fixture_run: dict[str, dict[str, Any]],
) -> None:
    flagged = {k: [f["kind"] for f in v["flags"]] for k, v in fixture_run.items() if v["flags"]}
    assert flagged == {}  # the case the flag watched for is held since INC-017
    assert fixture_run["markets-usd-page"]["theme_rates"] == ["1.3290906"]
    assert fixture_run["markets-usd-page"]["jsonld_ratio"] == 1.329
    assert fixture_run["eur-shop-usd-page"]["jsonld_ratio"] is None


def test_the_read_is_the_daily_runs_own_fetch_all(monkeypatch: pytest.MonkeyPatch) -> None:
    import pricemon.run

    seen: list[int] = []
    real = pricemon.run.fetch_all
    assert runner.fetch_all is real  # type: ignore[attr-defined]

    async def spy(*args: Any, **kwargs: Any) -> list[StoreFetch]:
        seen.append(len(args[0]))
        return await real(*args, **kwargs)

    monkeypatch.setattr(runner, "fetch_all", spy)
    specs = [s for s in load_specs(FIXTURES) if s.host.startswith("plain-coffee")]
    res = _read(specs)
    assert seen == [1]
    assert runner.fetch_all is spy  # type: ignore[attr-defined]
    assert res.results[0]["outcome"] == "ok"
    assert res.results[0]["currency_check"] == "proven today"  # first day: the page is read


def test_a_shard_that_breaks_is_a_crash_for_every_store_named_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def broken(*args: Any, **kwargs: Any) -> list[StoreFetch]:
        raise KeyError("store text must not be quoted")

    monkeypatch.setattr(runner, "fetch_all", broken)
    specs = load_specs(FIXTURES)[:3]
    res = _read(specs)
    assert {r["outcome"] for r in res.results} == {"crash"}
    reason = res.results[0]["reason"]
    assert reason.startswith("unexpected error in the shard: KeyError")
    assert "store text" not in reason
    assert all(r["flags"][0]["kind"] == "crash" for r in res.results)


def test_a_store_that_breaks_validation_is_a_crash_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    real = runner.normalize_products  # type: ignore[attr-defined]

    def picky(store_id: str, products: list[dict[str, Any]], at: datetime) -> Any:
        if len(products) == 40:
            raise TypeError("boom")
        return real(store_id, products, at)

    monkeypatch.setattr(runner, "normalize_products", picky)
    specs = [s for s in load_specs(FIXTURES) if s.host.split(".")[0] in ("plain-coffee", "js-404")]
    by = {r["host"].split(".")[0]: r for r in _read(specs).results}
    assert by["plain-coffee"]["outcome"] == "crash"
    assert "while validating: TypeError" in by["plain-coffee"]["reason"]
    assert by["js-404"]["outcome"] == "held"


def test_a_store_the_budget_never_reached_is_not_reached() -> None:
    specs = load_specs(FIXTURES)[:8]
    res = _read(specs, budget_s=20)
    got = {r["outcome"] for r in res.results}
    assert "not_reached" in got


def test_the_command_logs_counts_only_and_writes_only_its_out_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    out = tmp_path / "out"
    assert runner.main(["--fixtures", str(FIXTURES), "--out", str(out), "--day", "2026-12-09"]) == 0
    printed = capsys.readouterr()
    log = printed.out + printed.err
    summary = json.loads(printed.out)
    assert summary["stores"] == len(EXPECTED)
    assert ".example" not in log
    assert not re.search(r"\bb-[0-9a-f]{10}\b", log)  # no store id either
    assert "retries exhausted" not in log  # no reason
    assert sorted(p.name for p in tmp_path.iterdir()) == ["out"]  # no data/, no feed
    assert sorted(p.name for p in out.iterdir()) == ["shard-1.json", "shard-1.jsonl", "shard-1.log"]
    # The collector's own per-store lines went to the private log.
    assert re.search(r"\bb-[0-9a-f]{10}\b", (out / "shard-1.log").read_text())


def test_the_vault_read_fails_closed_without_the_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("BATTLE_VAULT_KEY", raising=False)
    monkeypatch.setenv("BATTLE_VAULT_DIR", str(tmp_path))
    with pytest.raises(SystemExit, match="BATTLE_VAULT_KEY missing"):
        runner.main(["--shard", "1/2", "--out", str(tmp_path / "out")])
    assert not (tmp_path / "out").exists()


# -- shards ------------------------------------------------------------------------------


def _stores(n: int) -> list[storelist.BattleStore]:
    return [
        storelist.BattleStore(
            host=f"s{i}.example",
            category="other",
            tier="T1",
            tier_why="",
            terms=storelist.Terms("no_ban", "2026-12-09", "x"),
            features={"products": (i * 97) % 3000},
        )
        for i in range(n)
    ]


def test_shards_take_every_store_once_and_are_about_equal() -> None:
    stores = _stores(200)
    n = runner.shard_count(stores)
    shards = runner.plan_shards(stores, n)
    ids = [s.id for sh in shards for s in sh]
    assert sorted(ids) == sorted(s.id for s in stores)
    loads = [sum(runner.expected_requests(s) for s in sh) for sh in shards]
    assert max(loads) <= runner.SHARD_REQUESTS + max(runner.expected_requests(s) for s in stores)
    assert max(loads) - min(loads) <= max(runner.expected_requests(s) for s in stores)
    assert runner.plan_shards(list(reversed(stores)), n) == shards  # the same list, same shards


def test_the_shard_argument_is_checked() -> None:
    with pytest.raises(SystemExit):
        runner.main(["--shard", "3/2", "--out", "x"])


# -- outcome rules -----------------------------------------------------------------------


def _fetch(status: FetchStatus = "failed", reason: str | None = None, **kw: Any) -> StoreFetch:
    at = datetime.now(UTC)
    return StoreFetch(store_id="b-0", host="h", observed_at=at, status=status, reason=reason, **kw)


@pytest.mark.parametrize(
    ("reason", "outcome"),
    [
        ("unexpected error: TypeError at fetch.py:1", "crash"),
        ("not read: the runner was refused (5 stores)", "rate_limited"),
        ("run halted: the runner was refused (5 stores)", "rate_limited"),
        ("run halted: 4 stores answered challenge pages within 120s", "blocked"),
        ("blocked: shopify bot challenge", "blocked"),
        ("blocked: http 403 (robots.txt)", "blocked"),
        ("retries exhausted: http 429", "rate_limited"),
        ("http 429, Retry-After 3600s too long", "rate_limited"),
        (
            "no second-source check: product pages rate-limited (product .js, http 429)",
            "rate_limited",
        ),
        ("robots.txt unreachable: retries exhausted: http 503", "closed"),
        ("robots.txt unreachable: retries exhausted: network error: ConnectError", "closed"),
        ("http error: TooManyRedirects", "closed"),
        ("/products.json page 1: http 402, not a catalog", "closed"),
        ("robots.txt disallows https://h/products.json?limit=250&page=1", "no_products_json"),
        ("robots.txt disallows https://h/products/x.js?country=US", "held"),
        ("/products.json page 1: http 404, not a catalog", "no_products_json"),
        ("/products.json page 3: http 200, not a catalog", "parse_error"),
        ("/products.json page 3: http 500, not a catalog", "partial"),
        ("/products.json has more than 40 pages", "partial"),
        ("not read: host outside config (served from a, configured b)", "held"),
        (
            "no second-source check: the sampled products are not on the storefront (http 404)",
            "held",
        ),
    ],
)
def test_each_collector_reason_maps_to_one_outcome(reason: str, outcome: str) -> None:
    assert outcomes.classify(_fetch(reason=reason))[0] == outcome


def test_the_time_budget_splits_reached_from_not_reached() -> None:
    assert outcomes.classify(_fetch(reason="run halted: time budget reached"))[0] == "not_reached"
    began = _fetch(reason="run halted: time budget reached", requests=3)
    assert outcomes.classify(began)[0] == "partial"


def test_retries_exhausted_on_a_5xx_is_decided_by_where_it_stopped() -> None:
    def at(kind: str, pages: int = 1) -> str:
        f = _fetch(reason="retries exhausted: http 502", pages=pages)
        f.request_log = [(0.0, "robots.txt", "200"), (1.0, kind, "502")]
        return outcomes.classify(f)[0]

    assert at("products.json") == "no_products_json"
    assert at("products.json", pages=3) == "partial"
    assert at("product .js") == "held"
    assert outcomes.classify(_fetch(reason="retries exhausted: http 502"))[0] == "closed"


def test_statuses_after_a_read() -> None:
    ok = _fetch("ok")
    assert outcomes.classify(ok) == ("ok", "")
    assert outcomes.classify(ok, ["b-0: currency proof shows ['CAD']"])[0] == "wrong_currency"
    assert outcomes.classify(ok, ["b-0: validation rejected 3 of 10 rows"]) == (
        "held",
        "guard hold",
    )
    assert outcomes.classify(_fetch("mismatch"))[0] == "held"
    assert outcomes.classify(_fetch("excluded"))[1] == "content screen"
    assert outcomes.classify(_fetch("held", "currency not proven: no proof"))[1] == (
        "currency not proven"
    )
    assert outcomes.classify(_fetch("resting"))[0] == "held"


def test_a_reason_no_rule_knows_is_flagged_unclassified() -> None:
    f = _fetch(reason="something new")
    outcome, _ = outcomes.classify(f)
    assert outcome == ""
    assert outcomes.flags(f, outcome, 0, {}) == [
        {"kind": "unclassified", "why": "failed: something new"}
    ]


def test_flags_for_wrong_decisions() -> None:
    f = _fetch("ok")
    f.witnesses = [WitnessResult(product_id=1, handle="h", currencies=["CAD"])]
    f.products = [{"id": 1}] * 10
    kinds = [x["kind"] for x in outcomes.flags(f, "ok", 0, {"products": 400})]
    assert kinds == ["published_non_usd", "catalog_cut", "empty_published"]
    f.witness_pending = True
    assert outcomes.flags(f, "held", 0, {})[0]["kind"] == "unfinished"
    g = _fetch("ok")
    g.jsonld_disagrees = ["h: variant 1: JSON-LD 100 vs catalog 79 cents"]
    assert [x["kind"] for x in outcomes.flags(g, "ok", 5, {"meta_currency": "GBP"})] == [
        "currency_suspect"
    ]
    assert outcomes.flags(g, "ok", 5, {"meta_currency": "USD"}) == []


def test_stores_known_to_answer_429_are_spread_over_the_shards() -> None:
    stores = _stores(100)
    for s in stores[:12]:
        s.features["rate_limited"] = True
    shards = runner.plan_shards(stores, 4)
    per_shard = [sum(1 for s in sh if s.features.get("rate_limited")) for sh in shards]
    assert per_shard == [3, 3, 3, 3]
    assert sorted(s.id for sh in shards for s in sh) == sorted(s.id for s in stores)
