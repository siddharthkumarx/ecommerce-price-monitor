"""An error inside a private read never reaches the public job log (D-081, D-084 Part B).

The battle, its survey and the trial lane send the collector's lines to the vault's
private log. An error raised during the read used to escape that redirect: Python
printed its traceback, text included, to the job log of a public repository, and an
error's text can hold a host, a store id or a URL. Now the traceback goes to the private
log and the job log names the error's type only.
"""

from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any

import pytest

from pricemon import lineup, trial
from pricemon.battle import runner, vault
from pricemon.battle.vault import PrivateFailure, quiet
from tests.test_lineup_trial import DAY1, _listed, _repo, _run, _specs, _trial_store

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures" / "battle" / "stores.yml"
SECRET = "hidden-roastery.example/products/x"


def _boom(*_a: Any, **_k: Any) -> Any:
    raise KeyError(SECRET)


def test_quiet_keeps_the_text_of_an_error_private(capsys: pytest.CaptureFixture[str]) -> None:
    log = io.StringIO()

    def read() -> None:
        with quiet(log):
            print("reading", SECRET)
            _boom()

    with pytest.raises(PrivateFailure) as caught:
        read()
    assert str(caught.value) == "KeyError"
    assert caught.value.__suppress_context__
    printed = capsys.readouterr()
    assert SECRET not in printed.out + printed.err
    assert log.getvalue().count(SECRET) >= 2  # the collector's line and the traceback


def test_a_broken_battle_shard_logs_its_type_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(runner, "read_shard", _boom)
    out = tmp_path / "out"
    assert runner.main(["--fixtures", str(FIXTURES), "--out", str(out), "--day", "2026-12-09"]) == 1
    printed = capsys.readouterr()
    log = printed.out + printed.err
    assert SECRET not in log
    assert ".example" not in log
    assert "KeyError" in log
    assert SECRET in (out / "shard-1.log").read_text(encoding="utf-8")


def test_a_broken_trial_read_logs_its_type_only_and_records_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    path = _repo(tmp_path, _listed(3), lineup.empty())
    data = tmp_path / "data"
    (data / "runs.jsonl").write_text(json.dumps(_run(DAY1)) + "\n", encoding="utf-8")
    folder = tmp_path / "vault" / "f1" / "trial"
    (spec,) = _specs("plain-coffee")
    trial.write_state(folder, {"stores": [_trial_store(spec, "plain-coffee-co", "Plain")]})
    before = trial.read_state(folder)
    monkeypatch.setattr(trial, "read_due", _boom)
    args = ["--vault", str(folder), "--data", str(data), "--stores", str(path)]
    assert trial.main([*args, "--on", DAY1.isoformat()]) == 1
    printed = capsys.readouterr()
    log = printed.out + printed.err
    assert SECRET not in log
    assert ".example" not in log
    assert "KeyError" in log
    assert trial.read_state(folder) == before  # no clean read gained or lost
    private = folder / trial.READS_DIR / f"{DAY1.isoformat()}.log"
    assert SECRET in private.read_text(encoding="utf-8")


def test_every_private_read_goes_through_quiet() -> None:
    """No module of the battle or the trial redirects the collector by hand any more."""
    for path in [
        *sorted((ROOT / "src" / "pricemon" / "battle").glob("*.py")),
        ROOT / "src" / "pricemon" / "trial.py",
    ]:
        text = path.read_text(encoding="utf-8")
        if path.name == "vault.py":
            continue
        assert "redirect_stderr" not in text, path.name
    assert vault.quiet is quiet
