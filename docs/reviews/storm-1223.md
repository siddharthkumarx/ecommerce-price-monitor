# Storm 1223: 60 days of the daily run against 160 stores that misbehave

**Continue here:** Stages A, B and D are done; Stage C is done as far as INC-018 to
INC-028 (`docs/incidents.md`, D-092), each with its test, all pushed. EXTRA 1 is done
(`tests/test_storm_replay.py`); EXTRA 2 is done (`tests/storm/guards_off.py`: 31 of 35
guards show their loss in the 14 days, the other 4 say why not; its table goes into this
file). Open, in this order: (1) the before and after table at full size:
`uv run python -m tests.storm --days 60 --out DIR` on this code and, for "before", with
`STORM_CODE=<a checkout of dd6307b> PYTHONPATH=<it>/src`, then
`python tests/storm/judge.py --storm DIR`; write both into this file; (2) EXTRA 3: the
run's time (`--calm --days 3 --slow 3`: three times slower answers add under half a minute
to a run, the pace sets the time); (3) EXTRA 4: `docs/reliability.md` and
`tests/test_reliability_page.py`; (4) the gate, one fresh reviewer with 20 bad days, his
findings fixed with tests; (5) merge the newest `origin/main` (main's data files win), the
gate again, the last commit "DONE storm-1223: ...".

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

## Stage B: the baseline, before any change

The storm at full size (160 stores, 109,845 rows on the first day, seed 1223) on the code
of `dd6307b`, judged by `tests/storm/judge.py`. 60 days took 18 minutes.

| What | Count |
| --- | --- |
| **Wrong number public**: store-days with a wrong row or event | **233** |
| - wrong values and events in them | 18,614 (13,247 events missing, 3,455 events that did not happen, 1,386 prices, 510 "was" prices, 9 stock values, 7 rows of no product) |
| - rows missing from a published store | 217 |
| - wrong totals (feed, status.json, README, dashboard) | 0 |
| - wrong store-days with no word to the owner | 210 |
| **Day lost** (no published run) | **2** (30 Dec, 7 Jan) |
| - days published late (after 08:17 UTC) | 19 |
| - days published with under 150 stores | 56 |
| - monthly dataset releases not built | 2 of 2 |
| **Trouble nobody was told about** (a store not updated and named nowhere, a store stale three days, a lost, late or thin day or a page on old numbers, with no word to the owner) | **0** |
| **Good store held without need** (store-days) | **4,847**, 55.7 % of 8,708 good store-days |
| - of them: benched 4,731, marked moved 55, rows fell 23, rows rose 17, dollars never proven 19, other 2 | |
| - good store-days lost to the machine (shard, runner), counted apart | 73 |

10,260 store-days were played (171 stores a day on average: the 160 and the stores of the
trial that joined), 3,839 of them published. The schedule numbers of `status.json` equal
a recount from the run log on every day (60 due, 39 on time, 19 late, 2 missed). The owner
got 193 signals: 74 run alerts, 72 after-run checks, 24 red jobs, 12 weekly checks, 11
watchdog starts.

**Which troubles met.** All 35 store troubles were played on a store that was read. Of the
595 pairs of store troubles the plan holds, 308 met on a store that was read that day: the
other 287 were planned on a store that had been taken off the list by then and never came
back (see the bench below). All 84 pairs of machine troubles that can meet shared a day,
and 444 of the 490 meetings of a machine trouble with a store trouble happened on a store
that was read. The storm after the fixes has to play all 595: an episode whose store is
off the list will move to a store that is on it.

### What the baseline found

Wrong numbers, in the order they are fixed:

1. **A run that crashed on a full disk published half of itself (188 of the 233
   store-days fall on the four days after such a crash).** On 30 Dec, 30 Jan, 12 Feb and
   15 Feb the pipeline wrote the new snapshot,
   could not write the rest, could not put its files back and could not write its crash
   record. The later steps of the job then committed the new snapshot under the message of
   the run before, with no change log and no record. The next run found the new prices
   already in the data and published no change for them: 121 store-days were wrong on
   31 Dec alone.
2. **A variant id used again for another product** was published as a price, sale and
   stock change between the two products (9 store-days, up to 333 false events a day).
3. **A catalog priced for this visitor only** (the page still in dollars at rate 1) was
   published as dollars: 507 wrong prices and 529 false events of one store on 31 Dec.
4. **An option listed with a price of 0, with no price or with text** left the data as
   "removed" and came back as "new" (15 to 67 rows a day of the stores it hit), though the
   store listed it all the time.
5. **The monthly dataset was not built** on 1 Jan and 1 Feb: the release stops when a
   store with change events is neither listed nor retired, and a store taken off the list
   by the two-miss rule is neither.

Lost and late days: both lost days are days on which nothing started until 23:46 and that
one run died (a full disk on 30 Dec, a runner that stopped before the commit on 7 Jan); no
later run of the day could exist. The 19 late days are the machine's: a start that came
late or not at all. The watchdog's first look is at 08:47, after the on-time window ends
at 08:17, so a day it rescues is always late.

Needless holds: 4,731 of the 4,847 store-days are stores taken off the list after two
missed runs (the owner's rule of D-084) that never came back. 156 stores were taken off in
60 days and 12 joined; on the last day 16 stores were listed, 20 were on the trial and 136
waited for a place. A store taken off the list carries no date of its Terms reading, and a
store joins only with a reading of at most 30 days, so none of them could ever join again;
nothing told the owner. The storm is much denser than real days (156 two-day troubles in
60 days; the real list has had none since the rule began on 12 Dec), so the size of the
number is the storm's, the one-way door is the code's.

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

