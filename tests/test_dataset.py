"""The monthly dataset release for Hugging Face and Kaggle (pricemon.dataset)."""

from __future__ import annotations

import csv
import hashlib
import json
import re
import subprocess
import sys
from datetime import date
from pathlib import Path
from typing import Any

import duckdb
import pytest
import yaml

from pricemon.dataset import (
    DICTIONARY,
    ExportError,
    build,
    last_finished_month,
    load_public,
    main,
    size_category,
)

ROOT = Path(__file__).resolve().parents[1]
PUBLIC = ROOT / "config" / "public.yml"
TODAY = date(2026, 12, 3)
CHANGES_HEADER = (
    "observed_at,store_id,product_id,variant_id,handle,product_title,variant_title,event,"
    "old_price_cents,new_price_cents,old_compare_at_cents,new_compare_at_cents,price_change_pct"
)
SNAPSHOT_HEADER = (
    "store_id,product_id,variant_id,handle,product_title,variant_title,price_cents,"
    "compare_at_cents,available,valid_from"
)
STORES_YML = """\
stores:
  - id: alpha
    name: "Alpha"
    category: audio
    host: alpha.example
    terms: no_ban
  - id: beta
    name: "Beta"
    category: pet
    host: www.beta.example
    terms: none_found
retired:
  - id: store-005
    name: "Store #5"
    category: audio
    retired_on: 2026-11-28
    reason: "Terms ban robots"
"""
SNAPSHOT = [
    "alpha,1,11,tee,Tee,Small,2240,2800,true,2026-11-29T06:17:00Z",
    "beta,2,21,bowl,Bowl,Default Title,1500,,false,2026-11-04T08:46:55Z",
    "store-005,3,31,,Earbuds,Black,5999,,true,2026-11-20T15:30:59Z",
    # A store taken out of the data after the month ended: left out of the release.
    "gamma,4,41,mug,Mug,Default Title,900,,true,2026-11-10T06:17:00Z",
]


def _day(data: Path, day: str, *rows: str) -> Path:
    path = data / "changes" / day[:4] / f"{day}.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(CHANGES_HEADER + "\n" + "".join(r + "\n" for r in rows), encoding="utf-8")
    return path


@pytest.fixture
def repo(tmp_path: Path) -> dict[str, Path]:
    data = tmp_path / "data"
    _day(data, "2026-10-30", "2026-10-30T06:17:00Z,alpha,1,11,tee,Tee,Small,new,,2800,,,")
    _day(
        data,
        "2026-11-04",
        "2026-11-04T08:46:55Z,beta,2,21,bowl,Bowl,Default Title,new,,1500,,,",
        '2026-11-04T08:46:55Z,store-005,3,31,,"Earbuds, Black",Black,new,,5999,,,',
    )
    _day(
        data,
        "2026-11-29",
        "2026-11-29T06:17:00Z,alpha,1,11,tee,Tee,Small,price_down,2800,2240,,2800,-20.0",
        "2026-11-29T06:17:00Z,beta,2,21,bowl,Bowl,Default Title,out_of_stock,1500,1500,,,",
    )
    # December is not part of the November release.
    _day(data, "2026-12-02", "2026-12-02T06:17:00Z,alpha,1,11,tee,Tee,Small,removed,2240,,2800,,")
    (data / "LICENSE").write_text("Attribution-NonCommercial 4.0 International\n")
    runs = [
        {
            "status": "ok",
            "started_at": "2026-11-29T06:17:00Z",
            "finished_at": "2026-11-29T06:50:00Z",
        },
        {
            "status": "held",
            "started_at": "2026-11-30T06:17:00Z",
            "finished_at": "2026-11-30T06:40:00Z",
        },
        {
            "status": "ok",
            "started_at": "2026-12-02T06:17:00Z",
            "finished_at": "2026-12-02T06:50:00Z",
        },
    ]
    (data / "runs.jsonl").write_text("".join(json.dumps(r) + "\n" for r in runs))
    stores = tmp_path / "stores.yml"
    stores.write_text(STORES_YML, encoding="utf-8")
    snapshot = tmp_path / "snapshot-src.csv"
    snapshot.write_text(SNAPSHOT_HEADER + "\n" + "\n".join(SNAPSHOT) + "\n", encoding="utf-8")
    return {"data": data, "stores": stores, "snapshot": snapshot, "out": tmp_path / "out"}


def _build(repo: dict[str, Path], month: str = "2026-11") -> Any:
    snap = repo["snapshot"]
    return build(
        month,
        repo["out"],
        repo["data"],
        repo["stores"],
        PUBLIC,
        month_snapshot=lambda m, work: snap if m == month else None,
        today=TODAY,
    )


def _rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def _card(release: Any) -> tuple[dict[str, Any], str]:
    text = (release.huggingface / "README.md").read_text(encoding="utf-8")
    _, front, body = text.split("---\n", 2)
    meta = yaml.safe_load(front)
    assert isinstance(meta, dict)
    return meta, body


def test_a_release_holds_every_month_up_to_its_own_and_nothing_after(
    repo: dict[str, Path],
) -> None:
    release = _build(repo)
    names = sorted(p.name for p in release.huggingface.iterdir())
    assert names == [
        "LICENSE",
        "README.md",
        "changes-2026-10.csv",
        "changes-2026-10.parquet",
        "changes-2026-11.csv",
        "changes-2026-11.parquet",
        "data_dictionary.csv",
        "release.json",
        "snapshot.csv",
        "snapshot.parquet",
        "stores.csv",
        "stores.parquet",
    ]
    kaggle = sorted(p.name for p in release.kaggle.iterdir())
    assert kaggle == sorted([*(n for n in names if n != "README.md"), "dataset-metadata.json"])
    assert not (repo["out"] / "files").exists()
    assert not (repo["out"] / "src").exists()
    m = release.manifest
    assert m["rows"] == {"changes": 5, "snapshot": 3, "stores": 3}
    assert m["coverage"] == {
        "first_observed_at": "2026-10-30T06:17:00Z",
        "last_observed_at": "2026-11-29T06:17:00Z",
        "end": "2026-12-01",
    }
    # The month-end snapshot is the state after the last published run of the month.
    assert m["snapshot"] == {"as_of": "2026-11-29T06:50:00Z", "rows_left_out": 1}


def test_csv_rows_are_the_committed_rows_and_parquet_is_typed(repo: dict[str, Path]) -> None:
    release = _build(repo)
    src = _rows(repo["data"] / "changes" / "2026" / "2026-11-04.csv")
    src += _rows(repo["data"] / "changes" / "2026" / "2026-11-29.csv")
    out = _rows(release.huggingface / "changes-2026-11.csv")
    assert sorted(map(sorted, (r.items() for r in out))) == sorted(
        map(sorted, (r.items() for r in src))
    )
    assert next(r for r in out if r["store_id"] == "store-005")["product_title"] == "Earbuds, Black"
    con = duckdb.connect()
    con.execute("SET TimeZone = 'UTC'")
    row = con.execute(
        "SELECT typeof(observed_at), typeof(variant_id), typeof(price_change_pct), "
        "new_price_cents FROM read_parquet(?) WHERE event = 'price_down'",
        [str(release.huggingface / "changes-2026-11.parquet")],
    ).fetchone()
    assert row == ("TIMESTAMP WITH TIME ZONE", "BIGINT", "DOUBLE", 2240)
    snap = _rows(release.huggingface / "snapshot.csv")
    assert [r["store_id"] for r in snap] == ["alpha", "beta", "store-005"]
    assert snap[0]["valid_from"] == "2026-11-29T06:17:00Z"
    assert snap[1]["compare_at_cents"] == ""
    assert snap[1]["available"] == "false"
    n = con.execute(
        "SELECT count(*) FROM read_parquet(?) WHERE available",
        [str(release.huggingface / "snapshot.parquet")],
    ).fetchone()
    assert n == (2,)


def test_columns_follow_the_data_dictionary(repo: dict[str, Path]) -> None:
    release = _build(repo)
    for table, stem in (
        ("changes", "changes-2026-11"),
        ("snapshot", "snapshot"),
        ("stores", "stores"),
    ):
        with (release.huggingface / f"{stem}.csv").open(encoding="utf-8") as f:
            header = next(csv.reader(f))
        assert header == [name for name, *_ in DICTIONARY[table]]
    rows = _rows(release.huggingface / "data_dictionary.csv")
    assert {(r["table"], r["field"]) for r in rows} == {
        (t, name) for t, fields in DICTIONARY.items() for name, *_ in fields
    }
    # Never images or descriptions (the content policy of data/).
    for fields in DICTIONARY.values():
        for name, *_ in fields:
            assert not re.search(r"image|body|description|html", name)


def test_stores_table_lists_active_and_retired_stores_without_a_hidden_website(
    repo: dict[str, Path],
) -> None:
    rows = _rows(_build(repo).huggingface / "stores.csv")
    assert rows == [
        {
            "store_id": "alpha",
            "store_name": "Alpha",
            "category": "audio",
            "category_title": "Audio",
            "status": "active",
            "retired_on": "",
            "website": "https://alpha.example",
        },
        {
            "store_id": "beta",
            "store_name": "Beta",
            "category": "pet",
            "category_title": "Pet",
            "status": "active",
            "retired_on": "",
            "website": "https://www.beta.example",
        },
        {
            "store_id": "store-005",
            "store_name": "Store #5",
            "category": "audio",
            "category_title": "Audio",
            "status": "retired",
            "retired_on": "2026-11-28",
            "website": "",
        },
    ]


def test_the_manifest_carries_the_hash_of_every_file(repo: dict[str, Path]) -> None:
    release = _build(repo)
    manifest = json.loads((release.huggingface / "release.json").read_text())
    assert manifest["release"] == "2026-11"
    assert manifest["licence"] == "CC BY-NC 4.0"
    for name, meta in manifest["files"].items():
        data = (release.huggingface / name).read_bytes()
        assert meta == {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
    assert set(manifest["files"]) == {
        p.name for p in release.huggingface.iterdir() if p.name not in ("README.md", "release.json")
    }


def test_change_events_of_an_unknown_store_stop_the_build(repo: dict[str, Path]) -> None:
    _day(repo["data"], "2026-11-15", "2026-11-15T06:17:00Z,gamma,4,41,mug,Mug,V,new,,900,,,")
    with pytest.raises(ExportError, match="neither listed nor retired: \\['gamma'\\]"):
        _build(repo)


@pytest.mark.parametrize(
    "row",
    [
        "2026-11-15T06:17:00Z,alpha,1,11,tee,Tee,Small,price_jump,2800,2900,,,3.6",
        ",alpha,1,11,tee,Tee,Small,new,,2800,,,",
        "2026-11-15T06:17:00Z,alpha,1,,tee,Tee,Small,new,,2800,,,",
    ],
    ids=["unknown event", "no time", "no variant"],
)
def test_broken_change_events_stop_the_build(repo: dict[str, Path], row: str) -> None:
    _day(repo["data"], "2026-11-15", row)
    with pytest.raises(ExportError, match="without a known event, time or variant"):
        _build(repo)


@pytest.mark.parametrize(
    ("row", "message"),
    [
        ("alpha,1,11,tee,Tee,Small,0,,true,2026-11-29T06:17:00Z", "row rules"),
        ("alpha,1,11,tee,Tee,Small,3000,2800,true,2026-11-29T06:17:00Z", "row rules"),
        ("alpha,1,11,tee,Tee,Small,2240,2800,,2026-11-29T06:17:00Z", "row rules"),
        ("beta,2,21,bowl,Bowl,Default Title,1500,,true,2026-11-04T08:46:55Z", "appear twice"),
    ],
    ids=["free", "was below price", "no stock state", "duplicate"],
)
def test_broken_snapshot_rows_stop_the_build(repo: dict[str, Path], row: str, message: str) -> None:
    rows = [*SNAPSHOT[1:], row] if message == "row rules" else [*SNAPSHOT, row]
    repo["snapshot"].write_text(SNAPSHOT_HEADER + "\n" + "\n".join(rows) + "\n")
    with pytest.raises(ExportError, match=message):
        _build(repo)


def test_a_file_with_other_columns_stops_the_build(repo: dict[str, Path]) -> None:
    path = repo["data"] / "changes" / "2026" / "2026-11-29.csv"
    path.write_text(CHANGES_HEADER + ",body_html\n")
    with pytest.raises(ExportError, match="columns"):
        _build(repo)


def test_only_a_finished_month_with_data_is_released(repo: dict[str, Path]) -> None:
    with pytest.raises(ExportError, match="not over yet"):
        _build(repo, "2026-12")
    with pytest.raises(ExportError, match="no change log for 2026-09"):
        _build(repo, "2026-09")
    with pytest.raises(ExportError, match="YYYY-MM"):
        _build(repo, "2026-13")
    assert last_finished_month(date(2026, 12, 3)) == "2026-11"
    assert last_finished_month(date(2027, 1, 1)) == "2026-12"
    assert last_finished_month(date(2027, 3, 31)) == "2027-02"


def test_the_huggingface_card_has_the_metadata_and_the_owner_links(repo: dict[str, Path]) -> None:
    meta, body = _card(_build(repo))
    # One name and one home (owner, 9 Dec 2026, D-079); "monitored daily" (decision 12).
    assert meta["pretty_name"] == "SteadyData Price Monitor"
    assert body.lstrip().startswith("# SteadyData Price Monitor\n")
    assert (
        "- **Home:** [https://steadydata.co/live-data/](https://steadydata.co/live-data/)" in body
    )
    assert "title = {SteadyData Price Monitor}," in body
    assert "monitored daily" in body
    assert "checked once a day" not in body
    assert "read every day" not in body
    assert meta["license"] == "cc-by-nc-4.0"
    assert "steadydata" in meta["tags"]
    assert "e-commerce" in meta["tags"]
    assert meta["task_categories"] == ["time-series-forecasting", "tabular-regression"]
    assert meta["size_categories"] == ["n<1K"]
    configs = {c["config_name"]: c for c in meta["configs"]}
    assert configs["changes"]["data_files"] == [{"split": "train", "path": "changes-*.parquet"}]
    assert configs["changes"]["default"] is True
    assert set(configs) == {"changes", "snapshot", "stores"}
    for text in (
        "SteadyData",
        "Siddharth Kumar, Founder, SteadyData",
        "https://steadydata.co/insights/",
        "https://github.com/siddharthkumarx/ecommerce-price-monitor",
        "## Method",
        "## Coverage",
        "## What is not covered",
        "## Update schedule",
        "CC BY-NC 4.0",
        'load_dataset("siddharthkumarx/us-online-store-prices", "changes"',
        "| Release | 2026-11 (November 2026) |",
        "| Change events | 5, from 30 October 2026 to 29 November 2026 |",
        "| Stores today | 2 monitored daily, 1 retired (their history stays) |",
    ):
        assert text in body, text
    for leftover in ("{{", "{%", "{#", "<handle>", "<store"):
        assert leftover not in body


def test_kaggle_metadata_is_valid_for_the_kaggle_cli(repo: dict[str, Path]) -> None:
    release = _build(repo)
    meta = json.loads((release.kaggle / "dataset-metadata.json").read_text())
    assert meta["id"] == "siddharthkumarx/us-online-store-prices"
    assert meta["licenses"] == [{"name": "CC-BY-NC-4.0"}]
    assert 6 <= len(meta["title"]) <= 50
    assert "SteadyData" in meta["title"]
    assert 20 <= len(meta["subtitle"]) <= 80
    for text in (
        "Siddharth Kumar, Founder, SteadyData",
        "https://steadydata.co/insights/",
        "https://github.com/siddharthkumarx/ecommerce-price-monitor",
        "## What is not covered",
        "## Update schedule",
        'pd.read_parquet("snapshot.parquet")',
    ):
        assert text in meta["description"], text
    assert "load_dataset" not in meta["description"]
    assert "{{" not in meta["description"]
    kinds = {"string", "integer", "numeric", "boolean", "datetime", "url"}
    for res in meta["resources"]:
        path = release.kaggle / res["path"]
        assert path.exists()
        fields = [f["name"] for f in res["schema"]["fields"]]
        if path.suffix == ".csv":  # Kaggle matches the fields to the columns in order
            with path.open(encoding="utf-8") as f:
                assert next(csv.reader(f)) == fields
        assert {f["type"] for f in res["schema"]["fields"]} <= kinds
    assert {r["path"] for r in meta["resources"]} >= {"snapshot.csv", "changes-2026-11.parquet"}


def test_size_category_buckets() -> None:
    assert size_category(999) == "n<1K"
    assert size_category(1_000) == "1K<n<10K"
    assert size_category(134_449) == "100K<n<1M"
    assert size_category(10**9) == "n>100M"


def test_public_config_names_valid_mirrors(tmp_path: Path) -> None:
    public = load_public(PUBLIC)
    assert public["insights"] == "https://steadydata.co/insights/"
    bad = tmp_path / "public.yml"
    for key, value in (
        ("huggingface_dataset", "no-owner"),
        ("kaggle_dataset", "Owner/Upper_Case"),
        ("insights", "http://steadydata.co/insights/"),
    ):
        bad.write_text(yaml.safe_dump({**public, key: value}))
        with pytest.raises(ExportError, match=key):
            load_public(bad)


def test_cli_writes_the_workflow_outputs_and_fails_cleanly(
    repo: dict[str, Path], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    gh = tmp_path / "github_output"
    common = ["--data", str(repo["data"]), "--stores", str(repo["stores"])]
    common += ["--out", str(repo["out"]), "--github-output", str(gh)]
    assert main([*common, "--today", "2026-12-03", "--month", "2026-12"]) == 1
    assert "dataset release 2026-12 not built: 2026-12 is not over yet" in capsys.readouterr().out
    assert not gh.exists()
    # The month-end snapshot comes from git in a real run; here from the fixture.
    snap = repo["snapshot"]
    assert main([*common, "--today", "2026-12-03"], month_snapshot=lambda m, w: snap) == 0
    lines = dict(line.split("=", 1) for line in gh.read_text().splitlines())
    assert lines["month"] == "2026-11"
    assert lines["huggingface_repo"] == "siddharthkumarx/us-online-store-prices"
    assert lines["kaggle_dataset"] == "siddharthkumarx/us-online-store-prices"
    assert Path(lines["huggingface_dir"]) == repo["out"] / "2026-11" / "huggingface"
    assert (Path(lines["kaggle_dir"]) / "dataset-metadata.json").exists()


def test_the_export_script_in_dataset_runs_the_same_command() -> None:
    out = subprocess.run(
        [sys.executable, str(ROOT / "dataset" / "export.py"), "--help"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert "monthly dataset release" in out


# The workflow (.github/workflows/dataset.yml)

WORKFLOW = ROOT / ".github" / "workflows" / "dataset.yml"


def _workflow() -> dict[Any, Any]:
    data = yaml.safe_load(WORKFLOW.read_text())
    assert isinstance(data, dict)
    return data


def test_workflow_runs_monthly_or_by_hand_with_read_only_permissions() -> None:
    wf = _workflow()
    on = wf["on" if "on" in wf else True]  # PyYAML reads `on` as True
    assert set(on) == {"schedule", "workflow_dispatch"}
    assert re.fullmatch(r"\d+ \d+ 1 \* \*", on["schedule"][0]["cron"])
    # Nothing for the workflow; its one job reads the repository only (G-19).
    assert wf["permissions"] == {}
    assert wf["jobs"]["release"]["permissions"] == {"contents": "read"}
    assert wf["concurrency"] == {"group": "dataset", "cancel-in-progress": False}


def test_uploads_are_off_until_their_secret_exists_and_run_from_main_only() -> None:
    steps = _workflow()["jobs"]["release"]["steps"]
    gate = steps[0]
    assert gate["id"] == "gate"
    assert gate["env"]["HF_TOKEN"] == "${{ secrets.HF_TOKEN }}"
    assert gate["env"]["KAGGLE_KEY"] == "${{ secrets.KAGGLE_KEY }}"
    assert "upload skipped: the repository secret HF_TOKEN is not set" in gate["run"]
    assert "upload skipped: the repository secret KAGGLE_KEY is not set" in gate["run"]
    assert "Dataset release is off" in gate["run"]
    by_name = {s.get("name"): s for s in steps}
    hf, kaggle = by_name["Upload to Hugging Face"], by_name["Upload to Kaggle"]
    assert hf["if"] == "steps.gate.outputs.hf == 'true' && github.ref == 'refs/heads/main'"
    assert kaggle["if"] == "steps.gate.outputs.kaggle == 'true' && github.ref == 'refs/heads/main'"
    for step in steps[1:]:
        if step is not hf and step is not kaggle:
            assert step["if"] == "steps.gate.outputs.build == 'true'", step
    # Each secret reaches only the gate and its own upload step.
    for step in steps:
        text = yaml.safe_dump(step)
        if "secrets.HF_TOKEN" in text:
            assert step in (gate, hf)
        if "secrets.KAGGLE_KEY" in text:
            assert step in (gate, kaggle)
    assert "--private" in hf["run"]
    assert "-t -r skip" in kaggle["run"]
    # Workflow inputs reach the shell through env, never inline.
    assert "${{ inputs" not in by_name["Build the release"]["run"]


def test_the_kaggle_upload_is_on_only_while_its_tool_is_in_the_lock() -> None:
    """D-101: the tool is out while it brings a package with an open advisory, and then the
    gate never opens the step, whatever secret is set."""
    gate = _workflow()["jobs"]["release"]["steps"][0]["run"]
    locked = 'name = "kaggle"' in (ROOT / "uv.lock").read_text(encoding="utf-8")
    assert ("kaggle=true" in gate) is locked


def test_no_token_is_committed_for_the_dataset_mirrors() -> None:
    tracked = subprocess.run(
        ["git", "ls-files", "-z"], cwd=ROOT, check=True, capture_output=True
    ).stdout.decode()
    pattern = re.compile(r"\bhf_[A-Za-z0-9]{30,}\b|\bKGAT_[A-Za-z0-9]{16,}\b")
    for name in tracked.split("\0"):
        path = ROOT / name
        if not name or not path.is_file() or path.stat().st_size > 2_000_000:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        assert not pattern.search(text), name


def test_a_month_without_change_events_is_refused(repo: dict[str, Path]) -> None:
    for name in ("2026-11-04.csv", "2026-11-29.csv"):
        (repo["data"] / "changes" / "2026" / name).write_text(CHANGES_HEADER + "\n")
    with pytest.raises(ExportError, match="no change events in 2026-11"):
        _build(repo)


def test_kaggle_creates_the_dataset_only_when_it_is_not_found() -> None:
    steps = _workflow()["jobs"]["release"]["steps"]
    run = next(s for s in steps if s.get("name") == "Upload to Kaggle")["run"]
    assert "grep -qiE '404|not found'" in run
    assert run.index("datasets version") < run.index("datasets create") < run.index("exit 1")


def test_a_store_taken_off_the_list_keeps_its_history_in_the_release(tmp_path: Path) -> None:
    """INC-023 (storm-1223): a store benched by the two-miss rule (data/lineup.json) is
    neither listed nor retired, and its change events stopped every later release."""
    data = tmp_path / "data"
    _day(data, "2026-11-04", "2026-11-04T08:46:55Z,alpha,1,11,tee,Tee,Small,new,,2800,,,")
    _day(data, "2026-11-10", "2026-11-10T06:17:00Z,gamma,4,41,mug,Mug,Default Title,new,,900,,,")
    (data / "LICENSE").write_text("Attribution-NonCommercial 4.0 International\n")
    (data / "runs.jsonl").write_text(
        json.dumps({"status": "ok", "started_at": "2026-11-29T06:17:00Z"}) + "\n"
    )
    stores = tmp_path / "config" / "stores.yml"
    stores.parent.mkdir()
    # gamma is still in stores.yml: the list a run reads leaves it out through the lineup.
    stores.write_text(
        STORES_YML.replace(
            "retired:",
            "  - id: gamma\n    name: Gamma\n    category: coffee_tea\n"
            "    host: gamma.example\n    terms: no_ban\nretired:",
        ),
        encoding="utf-8",
    )
    benched = {
        "id": "gamma",
        "name": "Gamma",
        "category": "coffee_tea",
        "host": "gamma.example",
        "terms": "no_ban",
        "benched_on": "2026-11-20",
        "why": "rate-limited",
    }
    (data / "lineup.json").write_text(json.dumps({"benched": [benched]}), encoding="utf-8")
    snapshot = tmp_path / "snapshot-src.csv"
    snapshot.write_text(SNAPSHOT_HEADER + "\n" + SNAPSHOT[0] + "\n", encoding="utf-8")
    release = build(
        "2026-11",
        tmp_path / "out",
        data,
        stores,
        PUBLIC,
        month_snapshot=lambda m, work: snapshot,
        today=TODAY,
    )
    by_id = {r["store_id"]: r for r in _rows(release.huggingface / "stores.csv")}
    assert by_id["gamma"] == {
        "store_id": "gamma",
        "store_name": "Gamma",
        "category": "coffee_tea",
        "category_title": "Coffee & tea",
        "status": "benched",
        "retired_on": "",
        "website": "https://gamma.example",
    }
    assert by_id["alpha"]["status"] == "active"
    events = _rows(release.huggingface / "changes-2026-11.csv")
    assert [e["store_id"] for e in events] == ["alpha", "gamma"]
    assert release.manifest["rows"] == {"changes": 2, "snapshot": 1, "stores": 4}
