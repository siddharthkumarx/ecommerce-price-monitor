"""The daily list keeps itself clean (D-084 Part B): the trial lane, the bench and the
swap, day by day on a fake clock. The trial's reads go through the daily run's own read
path against fixture shops (pricemon.battle.fakeshop, virtual time)."""

from __future__ import annotations

import asyncio
import hashlib
import json
from collections.abc import Iterator, Sequence
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
import yaml

from pricemon import lineup, trial
from pricemon.battle.fakeshop import FakeShops, ShopSpec, VirtualClock, load_specs
from pricemon.display import load_display
from pricemon.stores import load_stores, unlisted_ids

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures" / "battle" / "stores.yml"
DAY1 = date(2026, 12, 13)
CATS = ("apparel", "audio", "beauty", "coffee_tea", "fitness")


def _specs(*names: str) -> list[ShopSpec]:
    return [s for s in load_specs(FIXTURES) if s.host.split(".")[0] in names]


def _trial_store(spec: ShopSpec, sid: str, name: str) -> dict[str, Any]:
    return {
        "id": sid,
        "name": name,
        "category": spec.category,
        "host": spec.host,
        "recon_products": spec.products,
        "recon_variants": spec.products * spec.variants_per_product,
        "terms": "no_ban",
        "terms_checked": DAY1.isoformat(),
        "origin": "seed",
        "state": trial.ON_TRIAL,
        "added_on": DAY1.isoformat(),
        "reads": [],
    }


def _read(specs: list[ShopSpec], stores: list[dict[str, Any]], day: date) -> list[dict[str, Any]]:
    """One trial read through the daily run's read path, on virtual time."""
    clock = VirtualClock()
    client = httpx.AsyncClient(transport=httpx.MockTransport(FakeShops(specs)))
    coro = trial.read_due(stores, day, client=client, sleep=clock.sleep, clock=clock.clock)
    return asyncio.run(clock.drive(coro))


def _listed(n: int = 151) -> list[dict[str, Any]]:
    return [
        {
            "id": f"store-{i:03d}-x",
            "name": f"Listed {i}",
            "category": CATS[i % len(CATS)],
            "host": f"listed-{i}.example",
            "terms": "no_ban",
        }
        for i in range(n)
    ]


def _run(day: date, not_updated: Sequence[dict[str, Any]] = (), **kw: Any) -> dict[str, Any]:
    return {
        "run_id": f"{day:%Y%m%d}T061712Z",
        "started_at": f"{day.isoformat()}T06:17:12Z",
        "status": "partial" if not_updated else "ok",
        "stores_not_updated": list(not_updated),
        "edge": {
            "class_throttles": {"catalog": 0, "witness": 0},
            "halted_reason": None,
            "runner_refused": False,
        },
        **kw,
    }


def _miss(sid: str, reason: str = "retries exhausted: http 429") -> dict[str, Any]:
    return {"store_id": sid, "status": "failed", "reason": reason, "last_ok_at": None}


def _days(start: date, n: int) -> Iterator[date]:
    for k in range(n):
        yield start + timedelta(days=k)


# -- the clean read -----------------------------------------------------------------


def test_a_clean_trial_read_is_read_checked_and_proven_with_nothing_refused() -> None:
    specs = _specs(
        "plain-coffee", "catalog-429", "moved-host", "js-mismatch", "cad-store", "challenge"
    )
    stores = [_trial_store(s, s.host.split(".")[0], s.host) for s in specs]
    got = {r["id"]: trial.clean(r) for r in _read(specs, stores, DAY1)}
    assert got["plain-coffee"] == (True, "clean")
    assert got["catalog-429"][0] is False  # 429 at our pace, retried
    assert got["moved-host"][0] is False  # a redirect to another host
    assert got["js-mismatch"][0] is False  # the second source disagreed
    assert got["cad-store"][0] is False  # not US dollars
    assert got["challenge"][0] is False  # a block


def test_one_unclean_read_starts_the_streak_again() -> None:
    s = {"reads": [{"on": "x", "clean": True}] * 4 + [{"on": "y", "clean": False}]}
    assert trial.streak(s) == 0
    s["reads"].append({"on": "z", "clean": True})
    assert trial.streak(s) == 1


# -- a graduate joins on day 6 --------------------------------------------------------


def test_a_graduate_joins_the_public_list_on_day_6_and_is_named_only_then() -> None:
    spec = _specs("plain-coffee")
    state = {"stores": [_trial_store(spec[0], "plain-coffee-co", "Plain Coffee Co")]}
    listed = _listed()
    public: dict[str, Any] = lineup.empty()
    runs: list[dict[str, Any]] = []
    for day in _days(DAY1, 6):
        # 06:17 UTC: the daily run's lineup job, then the run itself.
        public = lineup.decide(
            day,
            listed,
            public,
            runs,
            trial.graduates(state, day),
            trial=trial.public_counts(state),
        )
        text = lineup.dump(public)
        runs.append(_run(day))
        if day < DAY1 + timedelta(days=5):
            assert public["today"]["joined"] == []
            assert "Plain Coffee" not in text
            assert "plain-coffee" not in text
            assert public["trial"]["on_trial"] == 1
        # After the public run: the trial reads, through the daily run's read path.
        trial.record_reads(state, day, _read(spec, trial.due(state, day), day))
    assert DAY1 + timedelta(days=5) == date(2026, 12, 18)  # day 6
    assert public["today"] == {
        "on": "2026-12-18",
        "listed": 152,
        "benched": [],
        "joined": [{"id": "plain-coffee-co"}],
    }
    joined = public["joined"][0]
    assert (joined["name"], joined["host"], joined["joined_on"]) == (
        "Plain Coffee Co",
        "plain-coffee.example",
        "2026-12-18",
    )
    assert public["journal"][-1]["action"] == "joined"
    assert public["trial"]["graduates_waiting"] == 0


def test_a_graduate_needs_five_reads_in_a_row_each_on_its_own_day() -> None:
    s = _trial_store(_specs("plain-coffee")[0], "p", "P")
    state = {"stores": [s]}
    for day in _days(DAY1, 4):
        trial.record_reads(
            state,
            day,
            [
                {
                    "id": "p",
                    "outcome": "ok",
                    "currency_check": "proven today",
                    "answers": {"product .js": {"200": 1}},
                }
            ],
        )
        # The same day again counts nothing.
        trial.record_reads(state, day, [{"id": "p", "outcome": "rate_limited"}])
    assert trial.streak(s) == 4
    assert trial.graduates(state, DAY1 + timedelta(days=4)) == []


# -- bench and swap -----------------------------------------------------------------


def test_two_own_misses_bench_a_store_and_a_graduate_of_its_category_takes_its_place() -> None:
    listed = _listed()
    sid = listed[0]["id"]  # apparel
    runs = [_run(DAY1, [_miss(sid)]), _run(DAY1 + timedelta(days=1), [_miss(sid)])]
    grads = [
        {
            "id": "beauty-grad",
            "name": "B",
            "category": "beauty",
            "host": "b.example",
            "terms": "no_ban",
            "terms_checked": "2026-12-10",
            "clean_reads": 9,
            "streak": 9,
        },
        {
            "id": "apparel-grad",
            "name": "A",
            "category": "apparel",
            "host": "a.example",
            "terms": "no_ban",
            "terms_checked": "2026-12-10",
            "clean_reads": 5,
            "streak": 5,
        },
    ]
    day = DAY1 + timedelta(days=2)
    new = lineup.decide(day, listed, lineup.empty(), runs, grads)
    assert new["today"]["benched"] == [{"id": sid, "why": "rate-limited"}]
    assert {"id": "apparel-grad", "replaces": sid} in new["today"]["joined"]
    # The other graduate fills a free place (up to the budgets of D-080).
    assert {"id": "beauty-grad"} in new["today"]["joined"]
    ids = {s["id"] for s in lineup.merged_stores(listed, new)}
    assert sid not in ids
    assert {"apparel-grad", "beauty-grad"} <= ids
    assert new["today"]["listed"] == 152
    assert [e["action"] for e in new["journal"]] == ["benched", "joined", "joined"]
    # Run once a day: the same day again changes nothing.
    assert lineup.decide(day, listed, new, runs, grads) == new


def test_one_own_miss_or_a_published_run_between_benches_no_one() -> None:
    listed = _listed()
    sid = listed[0]["id"]
    one = [_run(DAY1), _run(DAY1 + timedelta(days=1), [_miss(sid)])]
    assert lineup.to_bench([s["id"] for s in listed], one) == {}
    gap = [_run(DAY1, [_miss(sid)]), _run(DAY1 + timedelta(days=1))]
    assert lineup.to_bench([s["id"] for s in listed], gap) == {}


@pytest.mark.parametrize(
    "incident",
    [
        {"status": "held"},
        {"status": "failed"},
        {"edge": {"class_throttles": {"catalog": 1, "witness": 0}}},
        {"edge": {"halted_reason": "run halted: time budget reached"}},
        {"edge": {"runner_refused": True}},
        {"shards": [{"shard": [1, 3], "runner_refused": True}]},
    ],
    ids=["held", "failed", "edge-throttled", "halted", "runner-refused", "shard-refused"],
)
def test_a_run_wide_incident_benches_nobody(incident: dict[str, Any]) -> None:
    listed = _listed()
    every = [_miss(s["id"]) for s in listed]
    runs = [_run(DAY1, every), _run(DAY1 + timedelta(days=1), every, **incident)]
    new = lineup.decide(DAY1 + timedelta(days=2), listed, lineup.empty(), runs, [])
    assert new["today"]["benched"] == []
    assert new["today"]["listed"] == 151


@pytest.mark.parametrize(
    "reason",
    [
        "not read: the run halted in an earlier shard",
        "not read: its shard did not finish",
        "not read: the runner was refused (catalog)",
        "resting (new store group) until 17 Dec 2026",
        "run halted: time budget reached",
    ],
)
def test_a_store_the_run_did_not_reach_is_not_its_own_miss(reason: str) -> None:
    listed = _listed()
    sid = listed[3]["id"]
    runs = [_run(DAY1, [_miss(sid, reason)]), _run(DAY1 + timedelta(days=1), [_miss(sid, reason)])]
    assert lineup.to_bench([s["id"] for s in listed], runs) == {}


def test_own_reasons_are_said_in_plain_words() -> None:
    sid = "s"
    words = {
        "retries exhausted: http 429": "rate-limited",
        "blocked: cloudflare challenge": "blocked",
        "currency not proven: no proof": "dollars not proven",
        "not read: host outside config (served from x)": "served from another address",
    }
    for reason, word in words.items():
        assert lineup.own_misses(_run(DAY1, [_miss(sid, reason)])) == {sid: word}
    held = {"store_id": sid, "status": "held", "reason": "held by a check: rows rose"}
    assert lineup.own_misses(_run(DAY1, [held])) == {sid: "held by a check"}
    moved = {sid: {"marked_by": "20261212T061712Z", "cleared": ""}}
    assert lineup.own_misses(_run(DAY1), moved) == {sid: "moved to another address"}


def test_the_list_never_drops_under_150_while_graduates_exist_else_the_run_says_so() -> None:
    listed = _listed(151)
    misses = [_miss(s["id"]) for s in listed[:3]]
    runs = [_run(DAY1, misses), _run(DAY1 + timedelta(days=1), misses)]
    day = DAY1 + timedelta(days=2)
    grad = {
        "id": "g",
        "name": "G",
        "category": "audio",
        "host": "g.example",
        "terms": "no_ban",
        "terms_checked": "2026-12-10",
        "clean_reads": 5,
        "streak": 5,
    }
    with_one = lineup.decide(day, listed, lineup.empty(), runs, [grad])
    assert with_one["today"]["listed"] == 149
    assert "under 150, and no trial graduate is ready" in with_one["today"]["alert"]
    none = lineup.decide(day, listed, lineup.empty(), runs, [], vault_read=False)
    assert none["today"]["alert"].endswith("(the trial vault was not read)")
    assert none["today"]["note"] == "the trial vault was not read: no store joined"


def test_a_graduate_with_an_old_terms_reading_waits() -> None:
    grad = {
        "id": "g",
        "name": "G",
        "category": "audio",
        "host": "g.example",
        "terms": "no_ban",
        "terms_checked": "2026-11-01",
        "clean_reads": 5,
        "streak": 5,
    }
    new = lineup.decide(DAY1, _listed(), lineup.empty(), [], [grad])
    assert new["today"]["joined"] == []


# -- the public list after a bench ---------------------------------------------------


def _repo(tmp_path: Path, stores: list[dict[str, Any]], lu: dict[str, Any]) -> Path:
    (tmp_path / "config").mkdir()
    (tmp_path / "data").mkdir()
    path = tmp_path / "config" / "stores.yml"
    path.write_text(yaml.safe_dump({"stores": stores}), encoding="utf-8")
    (tmp_path / "data" / lineup.LINEUP_FILE).write_text(lineup.dump(lu), encoding="utf-8")
    return path


def test_a_benched_store_leaves_every_list_and_keeps_its_name_in_history(tmp_path: Path) -> None:
    listed = _listed(4)
    sid = listed[0]["id"]
    runs = [_run(DAY1, [_miss(sid)]), _run(DAY1 + timedelta(days=1), [_miss(sid)])]
    lu = lineup.decide(DAY1 + timedelta(days=2), listed, lineup.empty(), runs, [])
    path = _repo(tmp_path, listed, lu)
    assert sid not in {s.id for s in load_stores(path, date.max)}
    assert unlisted_ids(path, {sid}) == []  # its rows in the snapshot are known
    display = load_display(path)
    assert display.left_count == 1
    assert display.name(sid) == "Listed 0"
    assert display.store(sid) is None


def test_a_benched_store_goes_back_to_the_trial_and_can_return(tmp_path: Path) -> None:
    spec = _specs("plain-coffee")[0]
    entry = {
        "id": "back",
        "name": "Back",
        "category": spec.category,
        "host": spec.host,
        "terms": "no_ban",
        "terms_checked": DAY1.isoformat(),
        "benched_on": "2026-12-13",
        "why": "rate-limited",
    }
    state: dict[str, Any] = {"stores": []}
    trial.sync(state, set(), [entry], DAY1)
    assert state["stores"][0]["state"] == trial.ON_TRIAL
    assert state["stores"][0]["origin"] == "benched"
    for day in _days(DAY1, 5):
        trial.record_reads(state, day, _read([spec], trial.due(state, day), day))
    grads = trial.graduates(state, DAY1 + timedelta(days=5))
    assert [g["id"] for g in grads] == ["back"]
    listed = _listed()
    lu = lineup.empty() | {"benched": [entry]}
    new = lineup.decide(DAY1 + timedelta(days=5), [*listed, entry], lu, [], grads)
    assert new["benched"] == []
    assert any(s["id"] == "back" for s in lineup.merged_stores([*listed, entry], new))


def test_at_most_20_stores_are_on_trial_and_the_rest_wait() -> None:
    state: dict[str, Any] = {
        "stores": [
            {"id": f"t{i}", "state": trial.ON_TRIAL, "added_on": "2026-12-12"} for i in range(19)
        ]
    }
    benched = [
        {"id": f"b{i}", "host": f"b{i}.example", "category": "pet", "benched_on": "2026-12-13"}
        for i in range(3)
    ]
    trial.sync(state, set(), benched, DAY1)
    counts = trial.public_counts(state)
    assert (counts["on_trial"], counts["waiting"]) == (20, 2)


# -- the trial never touches the public run -----------------------------------------


def _hashes(root: Path) -> dict[str, str]:
    return {
        str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def test_the_trial_never_changes_the_public_run_status_timing_or_feed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    spec = _specs("plain-coffee")
    path = _repo(tmp_path, _listed(3), lineup.empty())
    data = tmp_path / "data"
    run = _run(DAY1)
    (data / "runs.jsonl").write_text(json.dumps(run) + "\n", encoding="utf-8")
    (data / "public").mkdir()
    (data / "public" / "feed.json").write_text('{"schema": "steadydata.feed/v1"}', "utf-8")
    (data / "status.json").write_text('{"last_run": {"status": "ok"}}', "utf-8")
    vault = tmp_path / "vault" / "f1" / "trial"
    trial.write_state(vault, {"stores": [_trial_store(spec[0], "plain-coffee-co", "Plain")]})
    real = trial.read_due

    def fake(stores: list[dict[str, Any]], day: date) -> Any:
        clock = VirtualClock()
        client = httpx.AsyncClient(transport=httpx.MockTransport(FakeShops(spec)))
        coro = real(stores, day, client=client, sleep=clock.sleep, clock=clock.clock)
        return clock.drive(coro)

    monkeypatch.setattr(trial, "read_due", fake)
    before = _hashes(tmp_path / "config") | _hashes(data)
    # Before the public run of the day is over, the trial reads nothing.
    args = ["--vault", str(vault), "--data", str(data), "--stores", str(path)]
    assert trial.main([*args, "--on", (DAY1 + timedelta(days=1)).isoformat()]) == 0
    assert trial.read_state(vault)["stores"][0]["reads"] == []
    assert "not over" in capsys.readouterr().out
    # After it, the trial reads; nothing public changes, the job log says counts only.
    assert trial.main([*args, "--on", DAY1.isoformat()]) == 0
    out = capsys.readouterr().out
    assert out.strip() == "trial: read 1, clean 1, on trial 1, waiting 0, ready to join 0"
    assert _hashes(tmp_path / "config") | _hashes(data) == before
    state = trial.read_state(vault)
    assert state["stores"][0]["reads"] == [{"on": "2026-12-13", "clean": True, "why": "clean"}]
    assert (vault / "reads" / "2026-12-13.jsonl").exists()
    assert "plain-coffee" not in out


def test_the_lineup_job_writes_counts_only_of_the_trial(tmp_path: Path) -> None:
    spec = _specs("plain-coffee")[0]
    path = _repo(tmp_path, _listed(151), lineup.empty())
    vault = tmp_path / "vault"
    secret = _trial_store(spec, "secret-store", "Secret Store")
    trial.write_state(vault, {"stores": [secret], "updated": "2026-12-12"})
    assert (
        lineup.main(
            [
                "--stores",
                str(path),
                "--data",
                str(tmp_path / "data"),
                "--on",
                DAY1.isoformat(),
                "--vault",
                str(vault),
            ]
        )
        == 0
    )
    text = (tmp_path / "data" / lineup.LINEUP_FILE).read_text("utf-8")
    assert "secret" not in text.lower()
    assert "plain-coffee" not in text
    assert json.loads(text)["trial"] == {
        "on_trial": 1,
        "waiting": 0,
        "read_on": "2026-12-12",
        "graduates_waiting": 0,
        "terms_due": 0,  # a count too (INC-022): graduates that wait for a Terms reading
    }


def test_without_the_vault_the_list_stays_and_the_run_goes_on(tmp_path: Path) -> None:
    path = _repo(tmp_path, _listed(151), lineup.empty())
    assert (
        lineup.main(
            [
                "--stores",
                str(path),
                "--data",
                str(tmp_path / "data"),
                "--on",
                DAY1.isoformat(),
                "--vault",
                str(tmp_path / "nowhere"),
            ]
        )
        == 0
    )
    today = json.loads((tmp_path / "data" / lineup.LINEUP_FILE).read_text("utf-8"))["today"]
    assert today["listed"] == 151
    assert today["note"] == "the trial vault was not read: no store joined"


def test_the_trial_job_is_apart_from_the_daily_run() -> None:
    wf = yaml.safe_load((ROOT / ".github" / "workflows" / "trial.yml").read_text())
    daily = yaml.safe_load((ROOT / ".github" / "workflows" / "daily.yml").read_text())
    assert wf["concurrency"]["group"] != daily["concurrency"]["group"]
    assert wf[True]["workflow_run"] == {"workflows": ["daily"], "types": ["completed"]}
    job = wf["jobs"]["read"]
    assert job["permissions"] == {"contents": "read"}
    runs = " ".join(str(s.get("run") or "") for s in job["steps"])
    assert "git push" not in runs
    assert "data/" not in runs
    assert "pricemon.battle.vault push" in runs


def test_the_public_text_comes_from_the_lineup() -> None:
    lu = lineup.empty() | {"trial": {"on_trial": 15}}
    text = " ".join(lineup.clean_list_text(lu))
    assert "15 stores are on trial now." in text
    assert "No store has joined from the trial" in text
    lu["journal"] = [
        {"on": "2026-12-18", "action": "joined", "id": "a"},
        {"on": "2026-12-20", "action": "benched", "id": "b"},
    ]
    assert "Since 18 Dec 2026: 1 store joined from the trial and 1 was taken off the list." in (
        " ".join(lineup.clean_list_text(lu))
    )
