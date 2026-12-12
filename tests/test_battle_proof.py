"""The battle's numbers and the public proof/ folder: aggregates only, Wilson intervals,
generated never typed, the picture on the canvas with reduced motion (docs/battle.md)."""

from __future__ import annotations

import csv
import io
import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from pricemon import wording
from pricemon.battle import actions, leaks, metrics, proof
from pricemon.battle.outcomes import OUTCOMES
from pricemon.battle.storelist import TIERS

ROOT = Path(__file__).resolve().parents[1]
HOSTLIKE = re.compile(r"\b[a-z0-9-]+\.(?:example|com|co|net|shop|store)\b")


def _row(i: int, tier: str, outcome: str, **kw: Any) -> dict[str, Any]:
    return {
        "id": f"b-{i:010x}",
        "host": f"store{i}.example",
        "tier": tier,
        "category": "coffee_tea" if i % 2 else "apparel",
        "outcome": outcome,
        "detail": "",
        "reason": None if outcome == "ok" else "retries exhausted: http 429",
        "rows": 10 if outcome == "ok" else 0,
        "requests": 4 + i % 3,
        "time_s": 20.0 + i,
        "flags": [],
        **kw,
    }


def _rows() -> list[dict[str, Any]]:
    rows = [_row(i, TIERS[i % 5], "ok") for i in range(40)]
    rows += [_row(100 + i, "T5", "rate_limited") for i in range(6)]
    rows.append(_row(200, "T2", "partial"))
    rows.append(_row(201, "T1", "not_reached", requests=0))
    rows.append(
        _row(202, "T4", "ok", flags=[{"kind": "currency_suspect", "why": "shop currency GBP"}])
    )
    rows.append(_row(203, "T3", "crash", flags=[{"kind": "crash", "why": "unexpected error"}]))
    return rows


# -- metrics ------------------------------------------------------------------------------


def test_wilson_intervals() -> None:
    assert metrics.wilson(0, 0) is None
    low, high = metrics.wilson(5, 10) or (0, 0)
    assert round(low, 3) == 0.237
    assert round(high, 3) == 0.763
    assert metrics.wilson(0, 10)[0] == 0.0  # type: ignore[index]
    assert 0 < metrics.wilson(0, 10)[1] < 0.31  # type: ignore[index]
    assert 0.69 < metrics.wilson(10, 10)[0] < 1  # type: ignore[index]
    r = metrics.rate(9, 12)
    assert r["k"] == 9
    assert r["n"] == 12
    assert r["rate"] == 0.75
    assert r["low95"] < 0.75 < r["high95"]


def test_aggregate_counts_tiers_and_categories_and_names_no_store() -> None:
    rows = _rows()
    m = metrics.aggregate(rows, [{"shards": 3, "run_holds": ["currency:run"]}], run_id="r", day="d")
    assert m["stores_read"] == len(rows)
    assert m["stores_reached"] == len(rows) - 1  # not_reached is not counted
    assert m["outcomes"]["ok"] == 41
    assert m["ok"]["n"] == len(rows) - 1
    assert m["crash"]["k"] == 1
    assert m["bugs"] == 1
    assert m["review"] == 1
    assert m["flags"] == {"crash": 1, "currency_suspect": 1}
    assert set(m["tiers"]) == set(TIERS)
    assert m["tiers"]["T5"]["outcomes"]["rate_limited"] == 6
    assert m["tiers"]["T1"]["reached"] == m["tiers"]["T1"]["stores"] - 1
    assert sum(g["stores"] for g in m["categories"].values()) == len(rows)
    assert m["shards"] == {"planned": 3, "reported": 1}
    assert m["run_holds"] == {"currency:run": 1}
    text = json.dumps(m)
    assert not HOSTLIKE.search(text)
    assert "b-0000000" not in text
    assert "retries exhausted" not in text


def test_the_private_record_keeps_every_flagged_store() -> None:
    rows = _rows()
    private = metrics.private_record(metrics.aggregate(rows, [], run_id="r", day="d"), rows)
    assert {f["host"] for f in private["flagged"]} == {"store202.example", "store203.example"}
    assert private["outcome_details"]["ok"] == 41
    assert private["review_content_screen"] == []


def test_the_metrics_command_writes_public_and_private_apart(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    src = tmp_path / "staging" / "shard-1"
    src.mkdir(parents=True)
    rows = _rows()
    (src / "shard-1.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows + rows[:2]))
    (src / "shard-1.json").write_text(json.dumps({"shards": 1, "run_holds": []}))
    acts = tmp_path / "actions.json"
    acts.write_text(json.dumps({"minutes": 12.5}))
    args = ["--in", str(tmp_path / "staging"), "--id", "battle-2026-12-12", "--date", "2026-12-12"]
    args += ["--public", str(tmp_path / "pub"), "--private", str(tmp_path / "vault" / "d")]
    assert metrics.main([*args, "--actions", str(acts), "--listed", "60"]) == 0
    public = json.loads((tmp_path / "pub" / "battle-2026-12-12.json").read_text())
    assert public["stores_read"] == len(rows)  # a store read twice counts once
    assert public["stores_listed"] == 60
    assert public["actions"] == {"minutes": 12.5}
    assert not HOSTLIKE.search((tmp_path / "pub" / "battle-2026-12-12.json").read_text())
    assert (tmp_path / "vault" / "d" / "stores.jsonl").read_text().count("\n") == len(rows)
    assert "store202.example" in (tmp_path / "vault" / "d" / "metrics.json").read_text()
    assert not HOSTLIKE.search(capsys.readouterr().out)
    # A re-run the same day keeps the first run's results and writes its own folder.
    first = (tmp_path / "vault" / "d" / "stores.jsonl").read_text()
    args[3] = "battle-2026-12-12-r2"
    assert metrics.main([*args, "--listed", "60"]) == 0
    assert (tmp_path / "vault" / "d" / "stores.jsonl").read_text() == first
    assert (tmp_path / "vault" / "d" / "battle-2026-12-12-r2" / "stores.jsonl").is_file()


def test_no_shard_no_publication(tmp_path: Path) -> None:
    args = ["--in", str(tmp_path), "--id", "x", "--date", "2026-12-12"]
    args += ["--public", str(tmp_path / "pub"), "--private", str(tmp_path / "priv")]
    assert metrics.main(args) == 2
    assert not (tmp_path / "pub").exists()


def test_a_run_that_reaches_too_few_stores_is_held(tmp_path: Path) -> None:
    src = tmp_path / "staging"
    src.mkdir()
    rows = _rows()  # 49 of 50 reached
    (src / "shard-1.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    args = ["--in", str(src), "--id", "x", "--date", "2026-12-12"]
    args += ["--public", str(tmp_path / "pub"), "--private", str(tmp_path / "priv")]
    assert metrics.main([*args, "--listed", "71"]) == 2  # 49 of 71 is under 70 %
    assert not (tmp_path / "pub").exists()
    assert not (tmp_path / "priv").exists()
    assert metrics.main([*args, "--listed", "70"]) == 0


def test_actions_minutes_from_the_jobs() -> None:
    def job(name: str, start: str, end: str | None, push: str | None = None) -> dict[str, Any]:
        steps = [{"name": actions.PUSH_STEP, "conclusion": push}] if push else []
        return {"name": name, "started_at": start, "completed_at": end, "steps": steps}

    jobs = [
        job("plan", "2026-12-12T20:23:00Z", "2026-12-12T20:25:00Z"),
        job("read (1)", "2026-12-12T20:25:00Z", "2026-12-12T20:50:30Z", "success"),
        job("read (2)", "2026-12-12T20:25:00Z", "2026-12-12T20:41:00Z", "failure"),
        job("publish", "2026-12-12T20:51:00Z", None),
        {"name": "read (3)", "started_at": None},
    ]
    now = datetime(2026, 12, 12, 20, 55, tzinfo=UTC)
    s = actions.summarise(jobs, now)
    assert s["jobs"] == 4
    assert s["minutes"] == round(2 + 25.5 + 16 + 4, 1)
    assert s["billable_minutes"] == 2 + 26 + 16 + 4
    assert s["longest_read_minutes"] == 25.5
    assert s["within_limit"] is True
    assert s["shards_pushed"] == 1
    assert s["shards_not_pushed"] == 2


# -- proof --------------------------------------------------------------------------------


def _write_run(folder: Path, run_id: str, day: str) -> dict[str, Any]:
    m = metrics.aggregate(_rows(), [{"shards": 2}], run_id=run_id, day=day, listed=60)
    m["actions"] = {"minutes": 180.4}
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{run_id}.json").write_text(json.dumps(m))
    return m


def test_the_committed_proof_folder_is_what_the_generator_writes() -> None:
    assert proof.main(["--check"]) == 0


def test_proof_with_runs(tmp_path: Path) -> None:
    (tmp_path / "stores.json").write_text((ROOT / "proof" / "stores.json").read_text())
    _write_run(tmp_path / "runs", "battle-2026-12-12", "2026-12-12")
    _write_run(tmp_path / "runs", "battle-2026-12-12-r2", "2026-12-12")
    assert proof.main(["--proof", str(tmp_path)]) == 0
    readme = (tmp_path / "README.md").read_text()
    assert "## Runs" in readme
    assert "## Newest run: 12 Dec 2026" in readme
    assert "(runs/battle-2026-12-12-r2.json)" in readme
    assert re.search(r"\| \d+(\.\d+)?% \(41 of 49; \d+(\.\d+)?% to \d+(\.\d+)?%\) \|", readme)
    assert not wording.banned_words(readme)
    assert not HOSTLIKE.search(readme)
    rows = list(csv.DictReader(io.StringIO((tmp_path / "history.csv").read_text())))
    assert len(rows) == 2
    assert list(rows[0]) == proof.COLUMNS
    assert rows[1]["run"] == "battle-2026-12-12-r2"
    assert rows[0]["outcome_rate_limited"] == "6"
    assert rows[0]["actions_minutes"] == "180.4"
    assert {f"outcome_{o}" for o in OUTCOMES} <= set(rows[0])
    svg = (tmp_path / "trend.svg").read_text()
    assert svg.count("<polyline") == 5  # one line per tier
    assert proof.main(["--proof", str(tmp_path), "--check"]) == 0
    (tmp_path / "history.csv").write_text("typed by hand\n")
    assert proof.main(["--proof", str(tmp_path), "--check"]) == 1


@pytest.mark.parametrize("with_runs", [False, True])
def test_the_picture_sits_on_the_canvas_and_stops_for_reduced_motion(
    tmp_path: Path, with_runs: bool
) -> None:
    st = json.loads((ROOT / "proof" / "stores.json").read_text())
    runs = [_write_run(tmp_path, "battle-2026-12-12", "2026-12-12")] if with_runs else []
    svg = proof.trend_svg(runs, st)
    rects = re.findall(r"<rect\b[^>]*>", svg)
    assert 'fill="#F3F8F7"' in rects[0]  # the outermost background is the canvas
    assert 'x="0" y="0"' in rects[0]
    card = rects[1]
    assert 'fill="#FFFFFF"' in card
    assert 'stroke="#E2EAE8"' in card
    assert 'rx="14"' in card
    css = re.search(r"<style>(.*)</style>", svg, re.S)
    assert css
    style = css.group(1)
    media = style[style.index("@media (prefers-reduced-motion:reduce)") :]
    assert "animation:none!important" in media
    # The resting state is the final frame: no animated element starts hidden.
    assert "stroke-dashoffset:0" in style.split("@keyframes")[0]
    assert "opacity:0" not in style
    assert "<script" not in svg
    assert "@import" not in svg
    assert "url(" not in svg
    title = re.search(r"<title[^>]*>(.*?)</title>", svg)
    assert title
    assert title.group(1).startswith("F1 weekly battle")
    assert not wording.banned_words(re.sub(r"<[^>]+>", " ", svg))


def test_proof_names_no_store() -> None:
    """Every host in proof/ is a service the project uses (the Actions run link)."""
    for f in (ROOT / "proof").rglob("*"):
        if f.is_file():
            hosts = leaks.names_in(f.read_text())
            assert all(leaks.allowed(h) for h in hosts), f.name
