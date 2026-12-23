"""D-086 (owner's order, 13 Dec 2026): uncertain stores leave F1; simple stores refill it.

Uncertain: a listed store that, in the last 14 runs, had a 429, a block, a hold, a move or
redirect, a currency doubt or a miss of its own (a run-wide incident counts for no store).
Four were retired on 13 Dec 2026. Eleven stores that read clean in both runs of the weekly
battle of 10 Dec 2026, with no rate limit or block anywhere in F1's own records, joined
the list the same day through ``data/lineup.json`` (``via: battle``): 158 listed.
"""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import yaml

from pricemon import lineup
from pricemon.battle import leaks
from pricemon.stores import CATEGORY_TITLES, load_retired, load_stores
from pricemon.termsread import READ_FILE, due, read_on_all
from pricemon.uncertain import load, signals, uncertain
from tests import frozen_list

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config" / "stores.yml"
DAY = date(2026, 12, 13)
LAST_RUN = "20261213T061709Z"  # the newest run when the order was carried out
RETIRED = {
    "saint-frank-coffee": "hold",
    "albany-park": "currency",
    "gir": "currency",
    "onsen": "currency",
}
JOINED = {
    "mem-tea-imports": "coffee_tea",
    "the-citizenry": "home_kitchen",
    "riley-home": "home_kitchen",
    "earth-runners": "apparel",
    "lems-shoes": "apparel",
    "taos-footwear": "apparel",
    "freda-salvador": "apparel",
    "rad-power-bikes": "outdoor",
    "priority-bicycles": "outdoor",
    "quest-outfitters": "outdoor",
    "gill-marine": "outdoor",
}


# -- the rule, on the runs of 2 to 13 Dec 2026 ------------------------------------


def test_the_four_retired_stores_are_exactly_the_uncertain_ones_of_the_last_14_runs(
    tmp_path: Path,
) -> None:
    runs, details = load(ROOT / "data", 14, until=LAST_RUN)
    assert len(runs) == 14
    assert runs[-1]["run_id"] == LAST_RUN
    before = [s["id"] for s in yaml.safe_load(CONFIG.read_text("utf-8"))["stores"]] + list(RETIRED)
    found = uncertain(runs, details, before)
    assert {sid: sorted(k) for sid, k in found.items()} == {
        sid: [kind] for sid, kind in RETIRED.items()
    }
    # After the retirements no listed store is uncertain (the joined ones were not
    # listed in those runs).
    listed = [s.id for s in load_stores(frozen_list.config(tmp_path), DAY)]
    assert uncertain(runs, details, listed) == {}
    retired = {r.id: r for r in load_retired(CONFIG)}
    for sid in RETIRED:
        assert retired[sid].retired_on == DAY
        assert "uncertain (D-086)" in retired[sid].reason
        assert retired[sid].name
        assert not retired[sid].name.startswith("Store #")


def test_a_run_wide_incident_counts_for_no_store() -> None:
    runs, details = load(ROOT / "data", 14, until=LAST_RUN)
    incident = [r for r in runs if not lineup.countable(r)]
    assert [r["run_id"][:8] for r in incident] == ["20261203", "20261205", "20261205", "20261206"]
    every = [s["store_id"] for r in incident for s in details[r["run_id"]]["stores"]]
    assert uncertain(incident, details, every) == {}


def test_each_kind_of_doubt_is_seen() -> None:
    ok = {"status": "ok", "request_log": [[0, "products.json", "200"]], "retries": 0}
    assert signals(ok) == []
    assert signals(ok | {"request_log": [[0, "products.json", "429"]]}) == ["429"]
    assert signals(ok | {"retries": 1, "retry_causes": ["http 503"]}) == ["retry"]
    assert "block" in signals(ok | {"request_log": [[0, "robots.txt", "403"]]})
    assert "block" in signals(ok | {"status": "failed", "reason": "blocked: cloudflare challenge"})
    assert signals(ok | {"status": "held", "reason": "held by a check: x"}) == ["hold"]
    assert "move" in signals(ok | {"status": "moved", "reason": "moved to another address"})
    assert "move" in signals(ok | {"status": "failed", "reason": "host outside config"})
    assert signals(ok | {"currency_signal": "prices moved on 9 of 10 variants"}) == ["currency"]
    assert signals(ok | {"currencies": ["CAD"]}) == ["currency"]
    assert "second source deferred" in signals(ok | {"js_memory": "2026-12-01"})
    assert "not published" in signals(ok | {"status": "failed", "reason": "empty catalog"})


# -- the refill -------------------------------------------------------------------


def test_eleven_stores_joined_after_two_clean_battle_reads(tmp_path: Path) -> None:
    lu = frozen_list.lineup()
    joined = {j["id"]: j for j in lu["joined"]}
    assert {sid: j["category"] for sid, j in joined.items()} == JOINED
    listed = {s.id: s for s in load_stores(frozen_list.config(tmp_path), DAY)}
    hosts = [s.host for s in listed.values()]
    assert len(hosts) == len(set(hosts))
    retired = {r.id for r in load_retired(CONFIG)}
    for sid, j in joined.items():
        assert sid in listed
        assert sid not in retired
        assert j["category"] in CATEGORY_TITLES
        assert j["via"] == "battle"
        assert j["joined_on"] == DAY.isoformat()
        assert j["evidence"].startswith("battle-2026-12-10 and battle-2026-12-10-r2: ok, no retry")
        assert j["terms"] == "no_ban"
        assert (DAY - date.fromisoformat(j["terms_checked"])).days <= lineup.JOIN_TERMS_DAYS
        assert 30 <= j["recon_variants"] <= 5000
    gone = [e for e in lu["journal"] if e["action"] == "retired"]
    assert {e["id"]: e["why"].split(":")[0] for e in gone} == dict.fromkeys(
        RETIRED, "uncertain (D-086)"
    )
    entries = [e for e in lu["journal"] if e["action"] == "joined"]
    assert {e["id"] for e in entries} == set(JOINED)
    assert all(e["via"] == "battle" and e["on"] == DAY.isoformat() for e in entries)


def test_158_listed_and_every_category_kept(tmp_path: Path) -> None:
    stores = load_stores(frozen_list.config(tmp_path), DAY + timedelta(days=1))
    assert len(stores) == 158
    assert lineup.MIN_LISTED + 8 == 158 <= lineup.MAX_LISTED == 160
    per_cat: dict[str, int] = {}
    for s in stores:
        per_cat[s.category] = per_cat.get(s.category, 0) + 1
    assert set(per_cat) == set(CATEGORY_TITLES)
    assert min(per_cat.values()) >= 9
    # Before its join day a joined store is not listed: the history of the list holds.
    assert len(load_stores(frozen_list.config(tmp_path), date(2026, 12, 12))) == 147


def test_the_joined_stores_carry_their_terms_date() -> None:
    read_on = read_on_all(ROOT / "config" / READ_FILE, CONFIG)
    listed = [s.id for s in load_stores(CONFIG, date.max)]
    assert set(listed) <= set(read_on)
    assert due(read_on, listed, DAY) == []


def test_the_battle_leak_check_knows_the_stores_that_joined() -> None:
    public = leaks.f1_public_hosts(ROOT)
    living = lineup.load_lineup(ROOT / "data" / lineup.LINEUP_FILE)
    assert living["joined"]
    for j in living["joined"]:
        assert j["host"] in public


def test_the_public_text_says_how_they_joined() -> None:
    text = " ".join(lineup.clean_list_text(frozen_list.lineup()))
    assert "both reads of a weekly battle" in text
    assert (
        "Since 13 Dec 2026: 0 stores joined from the trial, 11 after both reads of a weekly "
        "battle, and 4 were taken off the list." in text
    )
