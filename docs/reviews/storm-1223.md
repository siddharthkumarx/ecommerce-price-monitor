# Storm 1223: 60 days of the daily run against 160 stores that misbehave

**Continue here:** Stage A is built (tests/storm/). Next: run the full-size baseline
(`uv run python -m tests.storm --days 60 --out <dir>`, then `python tests/storm/judge.py
--storm <dir>`), commit its table below as Stage B, then Stage C fixes in the order wrong
numbers, silence, lost days, needless holds.

Branch `storm-1223`, from `origin/main` at dd6307b. No request to any store was made: every
store here is made up and answers from `tests/storm/edge.py`.

## Stage A: the storm

`tests/storm/` plays the daily run for 60 days, 24 Dec 2026 to 21 Feb 2027, against 160
made-up stores (and 12 more that wait on the trial), on a clock the test sets.

| File | What it is |
| --- | --- |
| `shape.json`, `make_shape.py` | The size of the 160 stores of the last good snapshot in `data/latest` (rows, products, share on sale and in stock, three price points, category), numbers only, in a shuffled order. No store name, host or product is kept. |
| `world.py` | The stores and their truth: every product, price, "was" price and stock value of every day, and the 35 store troubles. |
| `edge.py` | The stand-in edge: `robots.txt`, the catalog in pages of 250, the product `.js` and the product page of each store, bent by its troubles. Answers take storm time. |
| `clock.py` | The clock: `datetime.now()`, `time.monotonic()` and the event loop of every `pricemon` module run on it. A 37-minute run takes seconds; every wait the reader asks for is taken, in storm time. |
| `machine.py` | GitHub Actions in one process: the jobs of `daily.yml` (slot, lineup, fetch per shard, run, site, pages), the retry and watchdog looks, the after-run check, the monthly dataset, the trial lane's state and a weekly visit of the owner, against a temporary git remote. The commit step is the workflow's own bash, run for real. 14 machine troubles. |
| `plan.py` | Which trouble hits which store on which day, from the seed 1223. |
| `judge.py` | The separate program that compares what the public saw with the truth. Standard library only; it shares no code with `src/pricemon` or with the storm. |
| `test_storm_workflows.py` | Holds every command the machine runs against the workflow file it comes from. |
| `test_storm_plan.py` | Holds the plan: every pair, the same in every process. |

The real path runs each day: the gate (`pricemon.schedule gate`), the lineup, the shards
one after the other (`pricemon.run --shard`), the process step with every guard
(`pricemon.run --fetch-in`), the dashboard, the README and visuals, the commit and push,
the alert, the after-run check (`pricemon.afterrun --pages`).

### The troubles

Store troubles (35, in 12 groups). T = the store really changes, what it serves is true;
G = what it serves is not its truth; A = it cannot be read.

| Group | Troubles |
| --- | --- |
| sale | `sale_start` T, `sale_end` T, `sale_flip` T (on, off, on, off over four days) |
| old price below the new one | `was_below` T |
| times 100 | `x100` G, `div100` G (everywhere, or in the catalog only) |
| currency | `currency_all` G (the shop turns to another currency), `currency_geo` G (only for this visitor: everywhere, on the page only, or in the catalog only) |
| address | `moved_domain` A, `redirect_other` A (for good, or for two days), `password` A, `closed` A |
| catalog size | `doubles` T, `halves` T, `empties` T (two days), `comes_back` T (half gone for three days) |
| ids | `pid_anew` T, `vid_anew` T, `id_reused` T (a variant id now names another product) |
| two handles | `two_handles` T |
| answers | `h429` A, `h503` A, `challenge200` A, `html_json` A, `cut_json` A, `slow60` A |
| day-old feed | `stale_feed` G (with or without an `Age` header) |
| price shape | `price_text` G, `price_comma` G, `price_zero` G, `price_null` G |
| not products | `test_listing` T, `addon` T, `gift_card` T, `wholesale` T |

Machine troubles (14, in 10 groups): `shard_dies`, `shard_never_starts`; `run_late`,
`run_twice`, `run_not_at_all`; `two_runs`; `push_race`; `artifact_missing`; `disk_full`;
`stop_before_commit`, `pages_fail`; `site_refresh_fails`; `afterrun_fails`; `midnight`
(nothing starts until 23:46, so the run crosses midnight; on 31 Dec it crosses the year).
A trouble of one run is used up by the run it hits: a retry that day is clean.

### Every pair at least once

- Store troubles: all 595 pairs of the 35 troubles, each as one episode (one store, one
  day, both troubles), and each trouble once alone: 630 episodes, at most four per store,
  14 days apart. Behind a trouble that blocks the store, the other trouble lasts one day
  longer than the block, so the reader meets it.
- Machine troubles: 84 of the 91 pairs, two or three troubles on each of 33 days. Seven
  pairs cannot meet in one day (`plan.CANNOT_MEET` says why for each: a start cannot be
  both late and missing, a run that stops before the commit builds no page, and the
  midnight day is its own kind of late start).
- Store with machine: each of the 35 store troubles is under way on at least one day of
  each of the 14 machine troubles (490 pairs).
- The first day, 24 Dec, is calm: it is the starting point.

