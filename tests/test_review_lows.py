"""Review findings R-15 and R-17 (lifetime review of 5 Dec 2026)."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pytest

from pricemon.currency import load_currency
from pricemon.fetch import CurrencyPlan, StoreFetch, WitnessResult, _currency_decided
from pricemon.guard import Hold, same_shrink
from pricemon.pace import load_pace
from tests.test_fetch import DAY


def test_a_repeated_drop_to_zero_rows_is_never_accepted() -> None:
    zero = Hold("rows_drop:a", "a: rows fell from 40 to 0", rows_before=40, rows_now=0)
    assert not same_shrink([zero], [zero.to_json()])
    low = Hold("rows_drop:a", "a: rows fell from 40 to 12", rows_before=40, rows_now=12)
    assert same_shrink([low], [low.to_json()])


def test_a_page_in_another_currency_is_not_called_proven() -> None:
    out = StoreFetch(
        store_id="a", host="a.example", observed_at=datetime(DAY.year, DAY.month, DAY.day)
    )
    out.witnesses = [WitnessResult(product_id=1, handle="h", currencies=["CAD"])]
    assert _currency_decided(out, CurrencyPlan(due="weekly re-proof"), None, "weekly", False)
    assert out.currency_check == "read today: CAD"
    out.witnesses[0].currencies = ["USD"]
    _currency_decided(out, CurrencyPlan(due="weekly re-proof"), None, "weekly", False)
    assert out.currency_check == "proven today"


@pytest.mark.parametrize("name", ["pace.json", "currency.json"])
def test_an_unreadable_state_file_says_so(
    tmp_path: Path, name: str, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / name).write_text("{not json")
    if name == "pace.json":
        assert load_pace(tmp_path).stores == {}
    else:
        assert load_currency(tmp_path).stores == {}
    assert f"warning: {tmp_path / name} unreadable" in capsys.readouterr().err
    # Absent is not unreadable: no warning.
    (tmp_path / name).unlink()
    (load_pace if name == "pace.json" else load_currency)(tmp_path)
    assert capsys.readouterr().err == ""
