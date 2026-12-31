"""The dashboard's daily charts: capped scale, days with nothing published, store
coverage steps and partial days, and the rule line under the price chart."""

from __future__ import annotations

import re
from typing import Any

from pricemon.site import (
    CSS,
    HELD,
    NO_RUN,
    axis_days,
    chart,
    range_css,
    rise_rule,
    scale,
    steps,
)

PRICE = ("price_up", "Price rises", "look"), ("price_down", "Price drops", "good")
KEYS = ("price_up", "price_down", "discount_start", "discount_end", "back_in_stock", "out_of_stock")


def day(
    date: str, up: int = 0, down: int = 0, published: int = 117, total: int = 117, **more: int
) -> dict[str, Any]:
    row: dict[str, Any] = dict.fromkeys(KEYS, 0)
    row.update(
        date=date, price_up=up, price_down=down, stores_published=published, stores_total=total
    )
    row.update(more)
    return row


def _price_chart(rows: list[dict[str, Any]], **kw: Any) -> str:
    return chart("c-price", "Price drops and rises per day", rows, *PRICE, **kw)


def _cols(html: str, direction: str) -> list[str]:
    half = re.search(rf'<div class="half {direction}".*?</div>', html)
    assert half
    return re.findall(r'<span class="col[^"]*" style="[^"]*" title="[^"]*"[^>]*>', half.group(0))


# -- 8: the scale stops at the second-busiest day when the busiest is an outlier ----------
def test_an_outlier_day_is_cut_at_the_second_busiest_day() -> None:
    rows = [
        day("2026-12-01", 100, 280),
        day("2026-12-02", 6115, 351),
        day("2026-12-03", 1508, 206),
        day("2026-12-04", 2144, 106),
    ]
    assert scale(rows, "price_up", "price_down") == (2144, True)
    html = _price_chart(rows)
    up = _cols(html, "up")
    cut = next(c for c in up if 'style="--i:1;' in c)
    assert "--h7d:100.0%;--h1m:100.0%;--hall:100.0%" in cut
    assert "2 Dec: 6,115 price rises" in cut
    assert "bar cut where the scale stops" in cut
    assert 'class="bar look nz c7d c1m call"' in html  # the break mark, in every range
    # Its real number as its label, with the day and the series in words (D-084).
    assert (
        '<span class="sr-only">2 Dec: </span>6,115<span class="sr-only"> price rises</span>' in html
    )
    assert "--h7d:70.3%" in html  # 1,508 of 2,144: the other days keep their real heights
    assert "The scale stops at 2,144" in html
    # The numbers table is unchanged: the real counts, no cut.
    table = html[html.index("<details>") :]
    assert ">6,115<" in table
    assert "cut" not in table


def test_no_cap_unless_the_busiest_day_is_more_than_2_5_times_the_second() -> None:
    rows = [day("2026-12-02", 500, 10), day("2026-12-03", 200, 10)]
    assert scale(rows, "price_up", "price_down") == (500, False)  # exactly 2.5: not capped
    html = _price_chart(rows)
    assert " c7d" not in html
    assert "where the scale stops" not in html
    assert "--h7d:100.0%" in html
    assert "--h7d:40.0%" in html
    assert scale([day("2026-12-02", 501), day("2026-12-03", 200)], "price_up", "price_down") == (
        200,
        True,
    )
    assert scale([day("2026-12-02", 9)], "price_up", "price_down") == (9, False)


# -- 9: a day with nothing published stays on the axis --------------------------------
def test_a_held_day_is_an_empty_column_not_skipped() -> None:
    rows = [day("2026-11-30", 100, 280), day("2026-12-02", 600, 351)]
    html = _price_chart(rows, gaps={"2026-12-01": HELD})
    for direction in ("up", "down"):
        cols = _cols(html, direction)
        assert len(cols) == 3
        assert cols[1] == (
            '<span class="col empty" style="--i:1" title="1 Dec: held: nothing published" '
            'aria-hidden="true">'
        )
    # The numbers table holds the published days only.
    table = html[html.index("<details>") :]
    assert "1 Dec" not in table
    assert "30 Nov" in table
    assert "2 Dec" in table


def test_a_day_without_any_run_and_a_held_day_after_the_last_row() -> None:
    rows = [day("2026-11-30"), day("2026-12-02")]
    days = axis_days(rows, {"2026-12-04": HELD, "2026-11-01": HELD})
    assert [d["date"] for d in days] == [
        "2026-11-30",
        "2026-12-01",
        "2026-12-02",
        "2026-12-03",
        "2026-12-04",
    ]
    assert [d.get("gap") for d in days] == [None, NO_RUN, None, NO_RUN, HELD]


# -- 10: coverage steps and partial days ------------------------------------------------
def test_store_counts_are_listed_where_they_change_and_days_in_part_are_striped() -> None:
    """D-084: a step up or down is listed as text under the plot (no label positioned
    on it), with the stores that day's last run read."""
    rows = [
        day("2026-11-26", 1, 1, 7, 7),
        day("2026-11-27", 1, 10, 71, 71),
        day("2026-11-28", 65, 111, 115, 117),
        day("2026-11-29", 3, 7, 117, 117),
        day("2026-11-30", 3, 7, 60, 110),  # a step down; under 90 %: in part
    ]
    days = axis_days(rows)
    assert steps(days) == [(1, "27 Nov: 71"), (2, "28 Nov: 117"), (4, "30 Nov: 110")]
    html = _price_chart(rows)
    assert '<div class="steps"><b>Stores on the list:</b><ul>' in html
    assert "<li>27 Nov: 71</li><li>28 Nov: 117</li><li>30 Nov: 110</li>" in html
    assert 'class="step"' not in html
    assert "step-label" not in html
    up = _cols(html, "up")
    # 115 of 117 is said, and is a complete day (90 % or more): not marked (G-34).
    assert "28 Nov: 65 price rises; 115 of 117 stores updated" in up[2]
    assert "in part" not in up[2]
    assert "stores updated" not in up[3]  # 117 of 117
    assert "30 Nov: 3 price rises; 60 of 110 stores updated, delivered in part" in up[4]
    assert 'class="bar look nz part"' in html
    assert html.count(' part"></span>') == 2  # 30 Nov, both halves
    assert "Striped bars: days delivered in part" in html
    # Counts are never rescaled or estimated: the partial day's numbers are its own.
    assert ">65<" in html[html.index("<details>") :]


def test_no_store_list_when_the_store_count_never_changes() -> None:
    html = _price_chart([day("2026-12-02", 5), day("2026-12-03", 6)])
    assert 'class="steps' not in html
    assert "part" not in html  # no striped bar, no note about one


# -- 11: the rule line under the price chart --------------------------------------------
def test_the_rule_line_for_the_day_with_the_most_price_rises() -> None:
    rows = [
        day("2026-12-02", 6115, 351, discount_end=5824),
        day("2026-12-08", 2144, 106, discount_end=1980),
    ]
    line = "2 Dec: 5,824 sales ended and 6,115 prices rose."
    assert rise_rule(rows) == line
    # Shown in the ranges that hold its day (2 Dec is 6 days before 8 Dec: all three).
    assert f'<p class="rule rn o7d o1m oall">{line}</p>' in _price_chart(rows, rule=rise_rule(rows))
    # Exactly half still counts; fewer does not.
    assert rise_rule([day("2026-12-02", 100, discount_end=50)]) == (
        "2 Dec: 50 sales ended and 100 prices rose."
    )
    assert rise_rule([day("2026-12-02", 100, discount_end=49)]) == ""
    assert rise_rule([day("2026-12-02", 0)]) == ""
    assert rise_rule([]) == ""
    assert 'class="rule' not in _price_chart([day("2026-12-02", 100, discount_end=49)])


# -- a number is never printed over a bar, nor two numbers over each other (D-095) --------
def _labels(html: str, direction: str, rid: str) -> list[tuple[int, str, dict[str, float]]]:
    """(column, label classes, the column's and the label's heights) of one range."""
    half = re.search(rf'<div class="half {direction}".*?</div>', html)
    assert half
    out = []
    for i, style, body in re.findall(
        r'<span class="col[^"]*" style="--i:(\d+);([^"]*)"[^>]*>(.*?)(?=<span class="col|</div>)',
        half.group(0),
    ):
        val = re.search(r'<span class="val ([^"]*)"(?: style="([^"]*)")?>', body)
        if val and f"l{rid}" in val.group(1).split():
            sizes = {
                k: float(v)
                for k, v in re.findall(r"--(\w+):([\d.]+)%", style + ";" + (val.group(2) or ""))
            }
            out.append((int(i), val.group(1), sizes))
    return out


def test_the_last_days_number_never_stands_on_another_days_bar() -> None:
    """27 Dec 2026: "2,375" was printed across the taller bar of 26 Dec (3,194). Lifted
    onto that bar it would read as its number, so the sentence above the chart says it."""
    rows = [day(f"2026-12-{d:02d}", 1, 5) for d in range(1, 28)]
    rows[1]["price_up"], rows[17]["price_down"] = 6115, 3350
    rows[25]["price_down"], rows[26]["price_down"], rows[26]["price_up"] = 3194, 2375, 36
    html = _price_chart(rows)
    for rid in ("1m", "all"):
        assert [i for i, _, _ in _labels(html, "down", rid)] == [17]
        # "36" is wider than its bar too, and stands clear of the days beside it.
        peak, newest = _labels(html, "up", rid)
        assert (peak[0], newest[0]) == (1, 26)
        assert f"e{rid}" in newest[1].split()
        assert peak[2][f"t{rid}"] == peak[2][f"h{rid}"] == 100.0
    assert "<b>2,375 price drops</b>" in html
    # Seven wide columns: the busiest day is the day before, and only it has a number.
    assert [i for i, _, _ in _labels(html, "down", "7d")] == [25]


def test_a_number_is_lifted_over_a_slightly_taller_bar_beside_it() -> None:
    rows = [day(f"2026-12-{d:02d}", 1, 5) for d in range(1, 28)]
    rows[10]["price_down"], rows[25]["price_down"], rows[26]["price_down"] = 500, 240, 220
    newest = _labels(_price_chart(rows), "down", "1m")[-1]
    assert newest[0] == 26
    assert newest[2]["h1m"] == 44.0
    assert newest[2]["t1m"] == 48.0  # the bar of the day before
    # The page's CSS uses it, in every range.
    for rid in ("7d", "1m", "all"):
        assert f".val.l{rid}{{--t:var(--t{rid})}}" in range_css()
    assert ".half.down .val{top:calc(var(--t,var(--h)) + 4px)}" in CSS
    assert ".half.up .val{bottom:calc(var(--t,var(--h)) + 4px)}" in CSS


def test_two_numbers_never_stand_on_each_other() -> None:
    """The busiest day four days before the last one: in 60 narrow columns their numbers
    would overlap, so the last day's number is left to the sentence above the chart."""
    rows = [
        day(f"2026-{m:02d}-{d:02d}", 3, 5) for m, n in ((10, 31), (11, 30)) for d in range(1, n)
    ]
    rows[-5]["price_down"], rows[-1]["price_down"] = 3350, 2375
    html = _price_chart(rows)
    n = len(axis_days(rows))
    assert [i for i, _, _ in _labels(html, "down", "all")] == [n - 5]
    assert [i for i, _, _ in _labels(html, "down", "7d")] == [n - 5, n - 1]
    assert "<b>2,375 price drops</b>" in html
