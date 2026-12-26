"""Which trouble hits which store on which day, from a fixed seed.

Every pair of two store troubles is one episode: one store, one day, both troubles (630
episodes with the 35 troubles alone). Machine troubles come two or three to a day on
about half of the days, so that every pair of machine troubles that can meet does, and
every store trouble is under way on at least one day of every machine trouble.

:func:`coverage` says which pairs the plan holds; ``test_storm_plan.py`` keeps it whole.
"""

from __future__ import annotations

import itertools
import random
from dataclasses import dataclass, field
from typing import Any

from tests.storm.machine import MACHINE_TROUBLES
from tests.storm.world import DAYS, LISTED, TROUBLES, Episode

# Machine troubles that cannot meet in one day, and why.
CANNOT_MEET: dict[frozenset[str], str] = {
    frozenset(pair): why
    for pair, why in [
        (("run_late", "run_twice"), "one day's start is late or doubled, not both"),
        (("run_late", "run_not_at_all"), "a start that never comes is not late"),
        (("run_twice", "run_not_at_all"), "a start that never comes is not doubled"),
        (("midnight", "run_late"), "the midnight day is the late start, at 23:46"),
        (("midnight", "run_twice"), "nothing starts on the midnight day until 23:46"),
        (("midnight", "run_not_at_all"), "the midnight day has its one start at 23:46"),
        (("stop_before_commit", "pages_fail"), "a run that stops before the commit builds no page"),
    ]
}
BLOCKING = ("h429", "h503", "challenge200", "html_json", "cut_json", "slow60", "password", "closed")
YEAR_END = 7  # 31 Dec 2026, the day index whose run crosses the year


@dataclass
class Plan:
    episodes: list[Episode] = field(default_factory=list)
    machine: dict[int, dict[str, dict[str, Any]]] = field(default_factory=dict)


def _params(rng: random.Random, names: tuple[str, ...]) -> dict[str, dict[str, Any]]:
    """What the plan fixes about an episode's troubles, so pairs mean what they say."""
    out: dict[str, dict[str, Any]] = {name: {} for name in names}
    blocks = 0
    for name in names:
        if name in ("h429", "h503", "slow60"):
            out[name]["passing"] = rng.random() < 0.35
            if not out[name]["passing"]:
                blocks = max(blocks, TROUBLES[name][2])
        elif name in BLOCKING:
            blocks = max(blocks, TROUBLES[name][2])
        elif name == "redirect_other":
            out[name]["gone"] = rng.random() < 0.3
    for name in names:
        # Behind a block, the other trouble lasts until the store can be read again.
        if blocks and name not in BLOCKING and TROUBLES[name][2] <= blocks:
            out[name]["extra_days"] = blocks + 1 - TROUBLES[name][2]
    return out


def store_episodes(seed: int, days: int = DAYS, stores: int = LISTED) -> list[Episode]:
    rng = random.Random(f"{seed}|plan|stores")
    names = list(TROUBLES)
    combos: list[tuple[str, ...]] = [(n,) for n in names] + list(itertools.combinations(names, 2))
    rng.shuffle(combos)
    gap = 14
    slots = [
        (no, base + gap * j)
        for no in range(1, stores + 1)
        for base in [1 + (no * 5 + rng.randrange(gap)) % gap]
        for j in range(4)
        if base + gap * j < days
    ]
    rng.shuffle(slots)
    per_store: dict[int, list[int]] = {}
    for no, day in slots:
        per_store.setdefault(no, []).append(day)
    for held in per_store.values():
        held.sort()
    # A shop that moves or goes for good does so once, in its last episode.
    last_only = [c for c in combos if "moved_domain" in c or "redirect_other" in c]
    rest = [c for c in combos if c not in set(last_only)]
    taken: dict[int, list[tuple[int, tuple[str, ...]]]] = {no: [] for no in per_store}
    order = sorted(per_store, key=lambda no: rng.random())
    for combo, no in zip(last_only, order, strict=False):
        taken[no].append((per_store[no].pop(), combo))
    free = [(no, day) for no, held in per_store.items() for day in held]
    rng.shuffle(free)
    if len(free) < len(rest) or len(order) < len(last_only):
        raise ValueError("more episodes than store days")
    for combo, (no, day) in zip(rest, free, strict=False):
        taken[no].append((day, combo))
    episodes = []
    for no, mine in sorted(taken.items()):
        for day, combo in sorted(mine):
            episodes.append(Episode(day, f"storm-{no:03d}", combo, _params(rng, combo)))
    return episodes


def machine_days(seed: int, days: int = DAYS) -> dict[int, dict[str, dict[str, Any]]]:
    rng = random.Random(f"{seed}|plan|machine")
    names = list(MACHINE_TROUBLES)
    todo = {
        frozenset(p) for p in itertools.combinations(names, 2) if frozenset(p) not in CANNOT_MEET
    }
    groups: list[set[str]] = []
    while todo:
        # Greedy: the three troubles that cover the most pairs still open.
        best: tuple[int, tuple[str, ...]] = (0, ())
        candidates = list(itertools.combinations(names, 3))
        rng.shuffle(candidates)
        for trio in candidates:
            pairs = {frozenset(p) for p in itertools.combinations(trio, 2)}
            if pairs & set(CANNOT_MEET):
                continue
            gain = len(pairs & todo)
            if gain > best[0]:
                best = (gain, trio)
        if best[0] <= 1:
            pair = min(sorted(p) for p in todo)  # never by a set's own order
            groups.append(set(pair))
            todo.discard(frozenset(pair))
            continue
        groups.append(set(best[1]))
        todo -= {frozenset(p) for p in itertools.combinations(best[1], 2)}
    midnight = [g for g in groups if "midnight" in g]
    others = [g for g in groups if "midnight" not in g]
    rng.shuffle(others)
    open_days = [d for d in range(1, days) if d != YEAR_END]
    # Midnight days first: the year's end, then days with a calm day after them.
    spread = sorted(rng.sample(open_days, k=min(len(open_days), len(others) + len(midnight) - 1)))
    out: dict[int, dict[str, dict[str, Any]]] = {}
    if midnight:
        out[YEAR_END] = _machine_params(rng, midnight[0])
    for group, day in zip([*midnight[1:], *others], spread, strict=False):
        out[day] = _machine_params(rng, group)
    return out


def _machine_params(rng: random.Random, group: set[str]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for name in sorted(group):
        params: dict[str, Any] = {}
        if name in ("shard_dies", "shard_never_starts"):
            params["shard"] = rng.choice((1, 2, 3))
            if name == "shard_dies":
                params["after_s"] = rng.choice((90, 240, 600))
        elif name == "run_late":
            params["at"] = rng.choice(((7, 48), (8, 5), (8, 28)))
        elif name == "artifact_missing":
            params["shard"] = rng.choice((1, 2, 3, "all"))
        elif name == "disk_full":
            params["after"] = rng.choice((0, 1, 2, 4, 6, 9))
        elif name == "push_race":
            params["shape"] = rng.choice(("notes", "readme", "data"))
            params["rejects"] = rng.choice((0, 2, 9))
        elif name == "afterrun_fails":
            params["shape"] = rng.choice(("crash", "never"))
        out[name] = params
    if {"shard_dies", "shard_never_starts"} <= group:
        out["shard_never_starts"]["shard"] = out["shard_dies"]["shard"] % 3 + 1
    return out


def build(seed: int = 1223, days: int = DAYS, stores: int = LISTED) -> Plan:
    plan = Plan(store_episodes(seed, days, stores), machine_days(seed, days))
    _meet(plan, seed, days)
    return plan


# -- the short storm of the test suite ------------------------------------------------------
REPLAY_DAYS = 14  # 24 Dec 2026 to 6 Jan 2027
REPLAY_STORES = 64  # two shards
REPLAY_POOL = 2
REPLAY_SMALL = 7  # this store takes the shape of the one with 13 rows
# Three stores of the 14 days: the weekly page read of the first two falls on day 12, that
# of the third does not (``pricemon.currency.last_slot_day``).
REPLAY_SAME_NUMBERS = (43, 44, 47)
# Two stores that the shard of store 12 reads on the first Monday (28 Dec).
REPLAY_TURNED = (15, 52)
# Stores with no trouble of their own in the 14 days: on 2 Jan a part of each one's prices
# is shown times 100, under the limit of one store and over the limit of the run.
REPLAY_SOME_TIMES_100 = (1, 2, 3, 8, 14, 16, 40, 42, 46, 48, 50, 51, 53, 54, *range(55, 65))
REPLAY_SOME_SHARE = 0.15
# A store whose own trouble is long over on 4 Jan, for the catalog of listings that are no
# products; and the stores whose catalog ends at three products in five on the last day.
REPLAY_COPIES = 11
REPLAY_SHORT_MOST = 46
# A store with nothing on sale, so that a sale on everything changes every price.
REPLAY_DAY_OLD = 49
REPLAY_SHAPE = {REPLAY_SMALL: 139}

# day index -> (store number, troubles, what the plan fixes about them). Every trouble that
# was ever published wrong is here, with the incident or decision that found it, and the
# other store troubles once each.
_REPLAY_STORES: dict[int, list[tuple[int, tuple[str, ...], dict[str, dict[str, Any]]]]] = {
    1: [
        (2, ("sale_start",), {}),
        (3, ("was_below",), {}),  # an old price below the new one
        (4, ("id_reused",), {}),  # INC-020
        (5, ("price_zero",), {}),  # INC-021
        (6, ("price_null",), {}),  # INC-021
        (REPLAY_SMALL, ("halves",), {}),  # 13 rows -> 6: a small store for day 3
        (8, ("addon",), {}),  # D-091
        (9, ("wholesale",), {}),  # D-083
        (10, ("test_listing",), {}),  # D-091
        (11, ("gift_card",), {}),
    ],
    2: [
        (13, ("currency_geo",), {"currency_geo": {"shape": "catalog"}}),  # INC-019
        # INC-017: only the product page shows another currency, on the Saturday this
        # store's weekly page read is due.
        (41, ("currency_geo",), {"currency_geo": {"shape": "page"}}),
    ],
    3: [
        (REPLAY_SMALL, ("x100",), {}),  # INC-026
        (17, ("x100",), {}),
        (18, ("div100",), {}),
    ],
    4: [
        # Monday: the run marks it as moved (D-082), the weekly visit clears it that
        # evening, and Tuesday's first run loses the shard that reads it: INC-025.
        (12, ("vid_anew",), {}),
        (19, ("halves",), {}),
        (20, ("doubles",), {}),
        # Two stores turn to another currency at once, and the run that sees it is held
        # whole (D-087, INC-024). They are read by the same shard as the store above, and
        # that shard dies in the day's first run: so the second run is the one that is
        # held, it marks the store above as moved, and no run publishes between that and
        # the visit that clears it. That is the day INC-025 needs.
        *((no, ("currency_all",), {}) for no in REPLAY_TURNED),
    ],
    5: [(39, ("h503",), {"h503": {"passing": False}})],
    # The runner is taken for a visitor from abroad: every shop prices its catalog for
    # him, at a rate no price check of one store trips, while its product page stays as
    # it was. Nothing of that day may be public (the day of the run-wide checks).
    6: [
        (
            no,
            ("currency_geo",),
            {"currency_geo": {"shape": "catalog", "currency": "CAD", "rate": 1.35}},
        )
        for no in range(1, REPLAY_STORES + 1)
    ],
    7: [
        (21, ("price_text",), {}),  # INC-021
        (22, ("price_comma",), {}),
        (23, ("two_handles",), {}),
    ],
    8: [
        # Two catalogs a day old, on the day every price of the shop changed. The first
        # sits behind a cache that holds the product's own .js as well and says so in its
        # Age header: the header is the only thing that tells (INC-028). The second says
        # nothing, and the product's own .js is the only thing that tells (D-019).
        (
            24,
            ("sale_start", "stale_feed"),
            {"sale_start": {"share": 1.0}, "stale_feed": {"headers": True, "js": True}},
        ),
        (
            REPLAY_DAY_OLD,
            ("sale_start", "stale_feed"),
            {"sale_start": {"share": 1.0}, "stale_feed": {"headers": False, "extra_days": -1}},
        ),
    ],
    9: [
        (25, ("h429",), {"h429": {"passing": False}}),  # INC-012
        (26, ("challenge200",), {}),
        (27, ("cut_json",), {}),
        (28, ("html_json",), {}),
        # A catalog that is whole JSON but ends early, in the morning: three products in
        # five. The day has one run.
        (45, ("cut_json",), {"cut_json": {"where": "short", "until": 12, "passing": False}}),
        # A part of the prices of many shops is shown times 100, for one day. No shop has
        # enough of them for its own check; together they are more than 5 in 100 of the
        # run, and the run-wide check holds exactly these shops (D-087).
        *(
            (
                no,
                ("x100",),
                {"x100": {"share": REPLAY_SOME_SHARE, "shape": "all", "extra_days": -1}},
            )
            for no in REPLAY_SOME_TIMES_100
        ),
    ],
    10: [
        (29, ("empties",), {}),
        (30, ("comes_back",), {}),
        (31, ("pid_anew",), {}),
        (32, ("sale_flip",), {}),
        (33, ("sale_end",), {}),
    ],
    11: [
        # Another shop answers at the store's own address for two days.
        (34, ("redirect_other",), {"redirect_other": {"gone": False, "shape": "same_host"}}),
        (35, ("password",), {}),
        (36, ("closed",), {}),
        (37, ("moved_domain",), {}),
        (38, ("slow60",), {"slow60": {"passing": False}}),
        # The catalog lists every product twice, the second time under new ids that are
        # no product on the storefront: a rise nothing backs (D-084).
        (REPLAY_COPIES, ("doubles",), {"doubles": {"shape": "copies"}}),
    ],
    12: [
        # Three shops turn to another currency and keep their numbers, so no price moves.
        # Two have their weekly page read that day; the third is held only because two
        # stores at once make every unproven store suspect (D-087).
        # For one day: the last day has a trouble of its own.
        *(
            (
                no,
                ("currency_all",),
                {"currency_all": {"currency": "CAD", "rate": 1.0, "extra_days": -2}},
            )
            for no in REPLAY_SAME_NUMBERS
        ),
    ],
    # The last day: every shop's catalog ends early for our reader, most of them at three
    # products in five, the others at 17 in 20, which no check of one store minds. So
    # many stores held at once hold the whole run (store_holds:run), and nothing of that
    # day is public.
    13: [
        (
            no,
            ("cut_json",),
            {
                "cut_json": {
                    "where": "short",
                    "keep": 0.6 if no <= REPLAY_SHORT_MOST else 0.85,
                    "passing": False,
                }
            },
        )
        for no in range(1, REPLAY_STORES + 1)
    ],
}
_REPLAY_MACHINE: dict[int, dict[str, dict[str, Any]]] = {
    1: {"run_twice": {}},
    2: {"disk_full": {"after": 2}},  # INC-018
    3: {"run_not_at_all": {}},  # INC-007: the watchdog starts the day
    # INC-006, and the shard that reads the three stores of Monday dies in the first run.
    4: {
        "push_race": {"shape": "data", "rejects": 2},
        "shard_dies": {
            "holding": [f"storm-{no:03d}" for no in (12, *REPLAY_TURNED)],
            "after_s": 5,
        },
    },
    # INC-016: a half run with right totals; and the half that is missing holds the store
    # that was cleared the evening before, so the retry is the first run to publish it
    # (INC-025).
    5: {"shard_dies": {"holding": f"storm-{12:03d}", "after_s": 5}},
    6: {"two_runs": {}},  # the day every catalog is priced for a visitor from abroad
    7: {"midnight": {}},  # the run of 31 Dec starts at 23:46 and ends in 2027
    8: {"stop_before_commit": {}},  # the run stops between the feed and the pages
    9: {"run_late": {"at": (7, 48)}, "pages_fail": {}},  # INC-009, INC-011
    # No shard starts at all: a run with no shard file is a crash (D-033).
    10: {"shard_never_starts": {"shard": "all"}, "site_refresh_fails": {}},
    11: {"afterrun_fails": {"shape": "crash"}},
    13: {"artifact_missing": {"shard": "all"}},
}


def replay() -> Plan:
    """The 14 days of ``tests/test_storm_replay.py``."""
    episodes = [
        Episode(day, f"storm-{no:03d}", troubles, {name: {} for name in troubles} | params)
        for day, entries in sorted(_REPLAY_STORES.items())
        for no, troubles, params in entries
    ]
    return Plan(episodes, {day: dict(troubles) for day, troubles in _REPLAY_MACHINE.items()})


def active_days(plan: Plan, days: int = DAYS) -> dict[str, set[int]]:
    """The days each store trouble is under way on some store."""
    out: dict[str, set[int]] = {name: set() for name in TROUBLES}
    for e in plan.episodes:
        for name in e.troubles:
            length = TROUBLES[name][2] + int((e.params.get(name) or {}).get("extra_days", 0))
            out[name] |= {d for d in range(e.day, e.day + length) if d < days}
    return out


def _meet(plan: Plan, seed: int, days: int) -> None:
    """Move machine days until every store trouble meets every machine trouble."""
    rng = random.Random(f"{seed}|plan|meet")
    for _ in range(400):
        active = active_days(plan, days)
        missing = [
            (m, s)
            for m in MACHINE_TROUBLES
            for s in TROUBLES
            if not any(m in plan.machine.get(d, {}) for d in active[s])
        ]
        if not missing:
            return
        m, s = rng.choice(missing)
        free = [d for d in sorted(active[s]) if d not in plan.machine and d != YEAR_END and d > 0]
        mine = [d for d, group in plan.machine.items() if m in group and d != YEAR_END]
        if not free or not mine:
            continue
        plan.machine[rng.choice(free)] = plan.machine.pop(rng.choice(mine))
    raise ValueError("the plan does not bring every store trouble to every machine trouble")


def coverage(plan: Plan, days: int = DAYS) -> dict[str, Any]:
    names = list(TROUBLES)
    store_pairs = {
        frozenset(p) for e in plan.episodes for p in itertools.combinations(e.troubles, 2)
    }
    want_store = {frozenset(p) for p in itertools.combinations(names, 2)}
    machine_pairs = {
        frozenset(p) for group in plan.machine.values() for p in itertools.combinations(group, 2)
    }
    want_machine = {frozenset(p) for p in itertools.combinations(MACHINE_TROUBLES, 2)} - set(
        CANNOT_MEET
    )
    active = active_days(plan, days)
    cross = {
        (m, s)
        for m in MACHINE_TROUBLES
        for s in names
        if any(m in plan.machine.get(d, {}) for d in active[s])
    }
    return {
        "episodes": len(plan.episodes),
        "alone": sorted({e.troubles[0] for e in plan.episodes if len(e.troubles) == 1}),
        "store_pairs": len(store_pairs & want_store),
        "store_pairs_missing": sorted(tuple(sorted(p)) for p in want_store - store_pairs),
        "machine_pairs": len(machine_pairs & want_machine),
        "machine_pairs_missing": sorted(tuple(sorted(p)) for p in want_machine - machine_pairs),
        "machine_days": len(plan.machine),
        "cross": len(cross),
        "cross_missing": sorted(
            (m, s) for m in MACHINE_TROUBLES for s in names if (m, s) not in cross
        ),
        "cannot_meet": {" + ".join(sorted(k)): v for k, v in CANNOT_MEET.items()},
    }
