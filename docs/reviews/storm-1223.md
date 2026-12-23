# Storm 1223: 60 days of the daily run against 160 stores that misbehave

**Continue here:** Stage A (tests/storm/) and Stage D (scripts/recount.py) are done. Next:
the full-size baseline (`uv run python -m tests.storm --days 60 --out <dir>`, then `python
tests/storm/judge.py --storm <dir>`), commit its table below as Stage B, then Stage C fixes
in the order wrong numbers, silence, lost days, needless holds.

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

## Stage D: the numbers already published

`scripts/recount.py` counts every published number again from the raw run files
(`data/runs.jsonl`, the 64 detail files under `data/runs/`, the 49 change logs under
`data/changes/`, `data/latest/snapshot.csv`). It uses the standard library only and no
line of `src/pricemon`; its rules are written from the public text. `tests/test_recount.py`
runs it in the normal suite, so a number on the page that the raw files do not give fails
the build from now on.

State of 23 Dec 2026 (run 20261223T061713Z): **65 claims, 0 differ.**

| Claim | Published | Recount |
| --- | --- | --- |
| Runs recorded / that published / held | 64 / 62 / 2 | 64 / 62 / 2 |
| Runs due | 56 | 56 (50 days at 06:17 UTC and the 6 extra Black Friday times of 26 and 27 Nov) |
| Delivered / complete / in part / held / missed | 55 / 47 / 8 / 1 / 0 | 55 / 47 / 8 / 1 / 0 |
| Started on time since the trigger took over (22 Nov) | 38 of 38 | 38 of 38 |
| Missed since 22 Nov | 0 | 0 |
| Delivered late (all before 22 Nov) | 18 | 18 |
| Stores published, latest run | 160 of 160 | 160 of 160 |
| Rows live | 109,845 | 109,845 rows in the snapshot, each a different product option |
| Price drops, all 49 days of the feed | 10,799 | 10,799 lines in the change logs |
| Price rises | 15,206 | 15,206 |
| Sales started / ended | 7,800 / 12,388 | 7,800 / 12,388 |
| Sold out / back in stock | 7,463 / 6,735 | 7,463 / 6,735 |
| New product options, starting points included | 133,218 | 133,218 |
| Product options removed | 5,875 | 5,875 |
| The eight change counts of the latest run (README) | 1,178, 101, 564, 5, 208, 654, 368, 467 | the same |
| Second source, dollars proven, page requests and minutes (README, latest run) | 160 of 160; 16 and 144; 555 in 36.7 | the same, from the run's detail file |

Every one of the 62 published runs has the change counts in its record that its change log
holds, day by day, and every day of the feed has the rows, stores and counts of its runs.

Three things the recount had to learn, none of them a wrong number:

1. **A day's stores are the different stores its runs published together**, not the last
   run's count (27 Nov, 28 Nov and 5 Dec had several runs). The feed's table has no line
   for 4 Nov (the starting point) and a line without changes for 1 Dec (held).
2. **"24 stores left the list"** counts the entries of `config/retired.yml`. 22 of them
   have published history; 2 left before their first published read (9 and 12 Dec). The
   sentence after it, "their history stays in the data", is true of the 22.
3. **Rows can leave the snapshot without a "removed" line**, by rules that are written
   down: the 19,270 rows of the 22 stores that left (closed without events, so a retired
   store never shows as sold out), 301 rows of trade-only products and add-ons in 4 listed
   stores (D-083, D-091), and the rows of 2 stores that were taken off and put back on
   28 Nov. So the change logs alone do not rebuild the snapshot; the snapshot is right.

One number has no second count: "1,211 free gifts and $0 items left out" is the run
record's own count; the detail file does not hold it per store. It is left on the page
(see Decisions).

