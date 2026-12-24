# Storm 1223: 60 days of the daily run against 160 stores that misbehave

**Continue here:** everything is done: Stages A to D, EXTRA 1 to 4, the gate, the
reviewer's 20 days (eight faults fixed, INC-029 to INC-036) and the last storm on the
fixed code. Left for Siddharth: the 26 decisions at the end, and the merge.

Branch `storm-1223`, from `origin/main` at dd6307b. No request to any store was made: every
store here is made up and answers from `tests/storm/edge.py`.

| | Code before (dd6307b) | Code now |
| --- | --- | --- |
| Days played, store-days | 60 and 10,176 | 60 and 10,260 |
| Store-days published with a wrong number | 202 | 2 |
| Days lost | 23 | 2 |
| Troubles nobody was told about | 0 | 0 |
| Good store-days held without need | 1,239 | 4,482 (the list rule, not a new hold: see Stage C) |
| Good store-days published | 4,125 | 4,305 |

Both columns were played again at the last commit, after the reviewer's finds were fixed.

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

*This is the table as it was committed before any change (`adc3499`), measured with the
first harness. The harness and the judge grew stricter afterwards; the same code under the
final harness is the "before" column of Stage C.*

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

## Stage C: the fixes, and the storm before and after

Nineteen faults, each with its incident, its fix and its test (`docs/incidents.md`). The
first eleven were found by the storm, the last eight by the reviewer (see "The gate"):

| | What the public would have seen | Fix |
| --- | --- | --- |
| INC-018 | A run that crashed on a full disk published half of itself | A crashed run leaves none of its files; `daily.yml` checks the run is whole before it commits |
| INC-019 | A catalog priced for another visitor was published as dollars | A catalog whose prices moved away from its product page is held |
| INC-020 | A variant id used again for another product became a price change | One option removed and one new |
| INC-021 | An option listed without a price was "removed", then "new" | It keeps its last good row, for 7 days at most |
| INC-022 | A store taken off the list could never come back | It keeps the date of its Terms reading |
| INC-023 | The monthly dataset stopped once a store was off the list | Such a store is part of the release |
| INC-024 | Two stores in another currency stopped the whole run, day after day | Only the stores the check points to are held; every store's page is read for three days |
| INC-025 | A store cleared after a move came back as "new products" | It stays a fresh start until a run publishes it |
| INC-026 | All prices of a small store times 100 were published | The price check also holds a store with under 10 prices |
| INC-027 | A store back after two weeks was quarantined before its first read | Only days on the list count |
| INC-028 | A catalog that said it was a day old was published as today's read | An `Age` header of 20 hours or more: not read today |
| INC-029 | "Re-run failed jobs" on yesterday's dead run put yesterday's catalog back | A run that started before a published run is not processed |
| INC-030 | A disk full after the run's record left status or feed a day behind | The record is taken back with the files; the workflow checks the status shows the record |
| INC-031 | A small store's empty catalog, another shop at its address, or half its prices times 100 were published | An emptied catalog is held at any size; all ids new is held for a day; two wild prices hold a store under 10 |
| INC-032 | A day-old catalog that said so in another form was read as today's | Every form of `Age`, and the answer's `Date` |
| INC-033 | One catalog page answered by another shop was published between the store's own | A catalog answered from more than one address is not read |
| INC-034 | A catalog in another money was published when the page shows no price to compare | Held when the "was" prices moved along with the prices |
| INC-035 | A "was" price only the catalog had became sale starts | A difference in the "was" price blocks the store that day (D-079, switched on) |
| INC-036 | A hand step pushed while a run worked was mixed into the run's files | The run is not pushed when its data files changed under it; the retry runs the day again |

Both columns below are the storm at full size (160 stores, seed 1223, 60 days, 630 store
episodes and 95 machine troubles) with the harness and the judge as they are now: "before" plays the code of `dd6307b`
(`STORM_CODE` and `PYTHONPATH` set to a checkout of it), "now" plays this branch.

| What | Code before (dd6307b) | Code now |
| --- | --- | --- |
| Store-days played / published | 10,176 / 4,174 | 10,260 / 4,354 |
| **Wrong number public**: store-days with a wrong row or event | **202** | **2** |
| - wrong values and events in them | 14,031 | 6 |
| - rows missing from a published store | 279 | 3 |
| - wrong totals (feed, status.json, README, dashboard) | 4 | 0 |
| - wrong store-days with no word to the owner | 190 | 2 |
| Published from a catalog the store served a day old, as today's read: store-days | 17 | 13 |
| - values in them that were not the day's | 1,177 | 673 |
| **Day lost** (no published run) | **23** | **2** |
| - of them held whole by a check | 21 | 0 |
| - days published late (after 08:17 UTC) | 10 | 20 |
| - days published with under 150 stores | 35 | 56 |
| - monthly dataset releases not built | 2 of 2 | 0 of 2 |
| **Trouble nobody was told about** | **0** | **0** |
| Store-days with no trouble of the store's own ("good") / of them published | 9,143 / 4,125 | 9,244 / 4,305 |
| **Good store held without need**, on days with a published run | **1,239** of 5,626 (22.0 %) | **4,482** of 8,922 (50.2 %) |
| - good store-days lost to the machine (shard, runner), counted apart | 262 | 135 |
| Rows kept at their last good value, said in the run record (INC-021) | 0 | 297 |
| Store-days held by the day-old rule (INC-028, INC-032) | 0 | 22 |
| Pairs of store troubles that met on a store that was read | 585 of 595 | 589 of 595 |

**Why "before" differs from the Stage B table above.** That table was measured with the
first harness, in which an episode planned on a store that had left the list was never
played (287 of the 595 pairs) and nobody read Terms again. Since then an episode moves to
a store that is on the list, the made-up owner reads Terms once a week, and the judge
counts more (a "was" price below the price, a price in another currency at the same
number, day-old values, the starting-point count on every day). The old code met far more
of the troubles this way: its run was held whole on 21 days, which the first table could
not show.

**What is still wrong after the fixes, and why it stays:**

1. **2 store-days, 6 values** (31 Dec and 1 Jan, one store): the run of 31 Dec started
   at 23:46, and while it read that store's catalog pages the day changed and a product
   left the catalog. The products after it moved up one place, so one of them fell
   between two pages and was reported as removed, then as new the day after. Paging by
   page number has this hole for any product removed in the seconds a store is read.
2. **13 store-days published from a day-old catalog that did not say so** (673 values):
   the one product checked against the store that day had not changed. With an `Age` or
   a `Date` that says so such a catalog is no longer read (INC-028, INC-032); without
   them only a wider second check would tell, and that is more requests per store.
3. **2 days lost** (30 Dec, 7 Jan): nothing started until 23:46 and that one run died. No
   later run of the day can exist.

**Late days, thin days and needless holds are higher in the second column, and the cause
is not a new hold.** The old code published on 37 of the 60 days, this code on 58: the 21
days it adds are days of trouble, and a day that publishes at all can be late (the
watchdog's first look is at 08:47, after the on-time window) or thin. Of the good
store-days of all 60 days, 4,125 of 9,143 were public before and 4,305 of 9,244 now.

The needless holds are the list rule (D-084), not the checks: a store with two missed
days of its own leaves the list and comes back through the trial (20 places, five clean
reads, Terms read in the last 30 days). The storm gives every store about four troubles
in 60 days, and most last two days. This code takes more stores off the list than the old
one (341 against 212) for two reasons: the old code held the whole run on 21 days, and a
day held whole is nobody's miss; and where it stopped the run for two stores in another
currency, this code holds those stores, which is a miss of their own (150 stores left as
"held by a check", against 54). At most four stores a day can pass the trial, so the list
shrinks: 19 stores are listed on the last day.

| | Before | Now |
| --- | --- | --- |
| Stores that left the list in 60 days (the lineup record's own journal) | 212 | 341 |
| - of them with no trouble of their own on that day or the three before | 45 (43 quarantined, INC-027) | 2 |
| Stores that joined or came back | 128 | 200 |
| Stores listed on the last day | 76 | 19 |
| Good store-days not public: off the list (benched) | 915 | 3,790 |
| - marked as moved, waiting for the weekly look | 149 | 602 |
| - quarantined | 108 | 0 |
| - held by an old check (rows fell or rose) | 59 | 86 |
| - other (dollars not proven, a day-old answer, not on the list) | 8 | 4 |
| - of all these, held by a hold this branch added | 0 | 2 at most, of 8,922 (the limit of the order is 3 in 100) |

So the storm's fourth column is the cost of the two-miss rule at a density of trouble no
real week has had: the real list has lost no store to it since the rule began on 12 Dec.
The rule was not changed (see Decisions).

At one eighth of the stores' size (`--scale 8`), which plays in four minutes: 0 wrong
store-days, 2 days lost, 0 silent. With nobody reading Terms again (`--no-survey`, the
real state: the Terms readings are of 27 Nov to 10 Dec): the same 2 wrong store-days, 3
days lost, 0 silent, and the list runs empty: 160 stores on the first day, 78 on 15 Jan, 8
on 28 Jan, none from 11 Feb (172 left, 12 joined; 2,529 store-days published against 4,354
with a weekly Terms reading). Both were played at the last commit.

## Stage D: the numbers already published

`scripts/recount.py` counts every published number again from the raw run files
(`data/runs.jsonl`, the 64 detail files under `data/runs/`, the 49 change logs under
`data/changes/`, `data/latest/snapshot.csv`). It uses the standard library only and no
line of `src/pricemon`; its rules are written from the public text. `tests/test_recount.py`
runs it in the normal suite, so a number on the page that the raw files do not give fails
the build from now on.

State of 23 Dec 2026 (run 20261223T061713Z): **65 claims, 0 differ** (66 with the claim added below).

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

Four things the recount had to learn, none of them a wrong number:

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
4. **A store held by a check keeps its last good rows** (found on 24 Dec, the first run
   after this branch: one store's rows rose from 1,740 to 2,602). `rows_today` in
   `status.json` is what the run read itself, 105,940, next to 107,680 rows live; and the
   second source had been asked for all 160 stores, the held one too.

**One number could not be proven and left the page.** "1,211 free gifts and $0 items left
out" (README) is the run record's own count: the run keeps no list of the items it leaves
out, so nothing in the raw files can count them again. The same holds for the dataset
card's "$0 variants left out: 1,211" and "stale compare-at prices ignored: 7,612". The
templates no longer state these three counts (the rule stays in words, the counts stay in
`runs.jsonl` as `free_variants` and `compare_at_ignored`); the pages change with the first
run after a merge. `tests/test_readme.py` holds it. The recount gained one claim instead:
"0 rows set aside" against the detail file's list of rejected rows. It now says
**66 claims, 0 differ**.

## EXTRA 1: 14 days in the normal suite

`tests/test_storm_replay.py` plays 24 Dec 2026 to 6 Jan 2027 on 64 stores at one fortieth
of their size, through the same path, with the judge after every day. Its plan
(`tests.storm.plan.replay`) holds every trouble that was ever published wrong (INC-006,
007, 009, 011, 012, 016 to 028, D-082, D-083, D-091), the other store troubles once each,
and the days the guard-off experiment added. It asserts: no wrong number public, no day
lost, nothing silent, no day-old value, every one of the 35 store troubles played on a
store that was read, the machine troubles bit, every check did its work on its day, a
store taken off the list came back, the repository is as it was found. It plays in under
40 seconds here; the test fails at 60.

**Not in the 14 days:** the eight faults the reviewer found (INC-029 to INC-036). Their
troubles are not among the storm's 35: a re-run of a dead run of the past, a disk that
fills at one given write, a hand step pushed during the run, a catalog page from another
shop, a page without a price, the forms of `Age` and `Date`. Each is held by its own test
on the real code (named under its incident in `docs/incidents.md`), and the reviewer's
own plays of them were run again on the fixed code (see "The gate"). Bringing them into
the storm's plan is open (Decision 26).

## EXTRA 2: each guard switched off in turn

`uv run python -m tests.storm.guards_off --out DIR` copies the code once, switches one
guard off in the copy (one edit of one line or block, listed in the file), plays the 14
days of the suite on it and lets the judge compare. The storm plays the same days every
time, so any difference in the judge's table is that guard's. A guard that stands behind
another one is also played with the one in front of it off, and with both off. 36 guards,
47 plays, 8 minutes; played again at the last commit.

| Guard switched off | What it is there for | What the 14 days showed |
| --- | --- | --- |
| `currency-store` | a store whose product page shows another currency is held (D-006) | wrong store days 0 -> 9 |
| `currency-run` | two stores in another currency: every store without a page of this run is held (D-087) | wrong store days 0 -> 1 |
| `page-converted` | a product page converted to another currency proves nothing (INC-017) | **not noticed** (store-days published 643 -> 643, held without need 53 -> 53): without it the store is held just the same, for the other currency its page shows (D-006); it decides what the proof memory keeps, not what is public |
| `catalog-for-another-visitor` | a catalog whose prices moved away from its product page is held (INC-019) | behind `was-prices-moved-along`: with both off, wrong store days 0 -> 2: since INC-034 the second check holds the same catalog when it has three "was" prices |
| `was-prices-moved-along` | a catalog whose prices and "was" prices moved by one factor, with no page that shows them, is held (INC-034) | behind `catalog-for-another-visitor`: with both off, wrong store days 0 -> 2: in the 14 days the store's page shows a price, so the first check holds it; the case of a page without a price is tests/test_inc034_price_list_in_other_money.py |
| `change-signal` | prices that move together send the reader to the product page (D-060, INC-026) | wrong store days 0 -> 8 |
| `weekly-page-read` | every store's product page is read once a week (D-060) | wrong store days 0 -> 3 |
| `prove-all-after-a-doubt` | after a page that did not prove dollars, every store's page is read (INC-024) | wrong store days 0 -> 2; lost days 0 -> 1 |
| `rejects` | a store with more than 2 in 100 rows rejected is held | behind `kept-rows`: with both off, wrong store days 1 -> 4 |
| `rows-drop` | a store whose rows fall by more than a fifth is held | wrong store days 0 -> 2 |
| `rows-rise` | a store whose rows rise by more than a fifth is held until backed (D-084) | behind `rise-checks-a-new-product`: with both off, wrong store days 0 -> 2 |
| `rise-checks-a-new-product` | a catalog that rose has one of its new products checked against its own .js (D-084) | no wrong number: store-days published 643 -> 636, good store-days held without need 53 -> 60 |
| `identity` | a store whose option ids are mostly new is held | behind `moved-by-ids`: with both off, wrong store-days on 2027-01-04: 0 -> 1 |
| `price-factor` | a store whose prices moved by more than 5 times is held | wrong store days 0 -> 6 |
| `price-factor-small-store` | the same for a store with under 10 matched prices (INC-026, INC-031) | wrong store days 0 -> 2 |
| `many-stores-held` | many stores held at once hold the run (store_holds:run) | wrong store days 0 -> 23 |
| `run-rows-drop` | the run's rows falling by a fifth hold the run (rows_drop:run) | behind `rows-drop`: with both off, wrong store days 2 -> 59: at a second read of such a day each store's shrink is a repeat and accepted, and this check is the one that holds the run (tests/test_models_normalize_guard.py) |
| `run-price-factor` | many prices of the run moving by a factor hold it (suspicious:run) | wrong store days 0 -> 48 |
| `run-mass-change` | nearly every price changing without a sale holds the run (mass_change:run) | behind `change-signal`: with both off, wrong store days 8 -> 124 |
| `second-source` | a catalog that disagrees with the product's own .js blocks the store (D-019) | values a day behind 0 -> 60 |
| `reused-id` | a variant id that names another product is a removal and a new option (INC-020) | wrong store days 0 -> 1 |
| `kept-rows` | an option listed without a price keeps its last good row (INC-021) | wrong store days 0 -> 1 |
| `trade-only` | products sold only to trade customers stay out (D-083) | wrong store days 0 -> 11 |
| `add-ons` | add-ons, fees and test listings stay out (D-091) | wrong store days 0 -> 4 |
| `moved-by-ids` | a store none of whose options the data knows is marked as moved (D-082) | wrong store days 0 -> 3 |
| `cleared-store-waits` | a store cleared after a move stays a fresh start until it is published (INC-025) | wrong totals 0 -> 1 |
| `freshness` | no row older than its store's last read stays live (D-082) | **not noticed** (store-days published 643 -> 643, held without need 53 -> 53): a second look after the merge: it stops the run when a row older than its store's last read stayed live, which the merge itself never left in the 14 days |
| `stale-compare-at` | an old price below the price is not a sale (normalize) | no wrong number: store-days published 643 -> 634, good store-days held without need 53 -> 62: without it such a row fails the row model's own rule (a 'was' price is never below the price), the store has too many rejected rows and is held: its loss shows as good stores held, not as a wrong number |
| `challenge-page` | a challenge or block page stops the store for the run (polite) | **not noticed** (store-days published 643 -> 643, held without need 53 -> 53): a rule of manners, not of numbers: without it the store still fails as 'not a catalog', after more requests to a shop that asked us to stop |
| `day-old-answer` | a catalog answer that says it is a day old is not read today (INC-028) | values a day behind 0 -> 53 |
| `whole-run` | a run that crashed leaves none of its files behind (INC-018, daily.yml) | wrong store days 0 -> 24 |
| `back-on-the-list` | only days on the list count towards quarantine (INC-027) | **not noticed** (store-days published 643 -> 643, held without need 53 -> 53): a store has to be off the list for two weeks before it comes back, which 14 days cannot hold. The 60 days at one eighth of the size (--sixty) show its loss: store-days published 4,356 -> 3,479, good store-days held without need 4,518 -> 5,716 |
| `bench-return` | a store taken off the list keeps the date of its Terms reading (INC-022) | no wrong number: store-days published 643 -> 628, good store-days held without need 53 -> 52 |
| `watchdog` | a slot nobody started is started by the watchdog (INC-007) | wrong store days 0 -> 62; wrong totals 0 -> 3; lost days 0 -> 13; silent 0 -> 7 |
| `retry` | a held or half run is run once more the same day (D-087) | lost days 0 -> 1 |
| `alert` | a failed, held or thin run raises an alert (alert.needs_alert) | silent 0 -> 1 |

**Result: 31 of the 35 show their loss in the 14 days.** 23 on their own as a wrong
number, a day-old value, a lost day or a silent trouble; 5 behind another guard (with the
one in front switched off, their loss is a wrong number); 3 as fewer store-days published
and no wrong number. The other 4 cannot show in a public number of 14 days, and the table
says why: one decides what the proof memory keeps, one is a second look that only a bug in
the merge would trip, one is a rule of manners towards the shop, and one needs a store
that was off the list for two weeks (the 60 days show it: 877 store-days fewer).

The first table of this experiment had 19 guards that nobody noticed. What gave them their
day:

- **New days in the 14** (`tests/storm/plan.py`): a part of the prices of 24 stores times
  100 at once (the run-wide price check); every catalog priced for a visitor from abroad,
  read twice; three stores in another currency at the same numbers, one of them not due
  for its page (the run-wide currency check); a catalog that ends early for one morning
  (the rows check); a day-old catalog behind a cache that holds the product's own answer
  too (the `Age` header, INC-028); a catalog that lists every product twice under ids
  that are no product (the rise check); a store marked as moved by a held run and cleared
  that evening (INC-025); and a last day on which every catalog ends early (many stores
  held at once, and the run's own row count).
- **A stricter judge**: a public "was" price below the price is wrong; a price that
  equals the truth while the shop is not in dollars is wrong; the starting-point count of
  the feed is recounted on every day, not only on days with one run.
- **One change to a check.** With the change signal off, the day every catalog was
  priced for a visitor from abroad went public (120 wrong store-days): the run-wide check
  "nearly every price changed with no sale" counted a row on sale before and after as
  explained by its sale, and the storm's stores have many rows on sale. A row on sale
  whose "was" price moved with its price is not explained by a sale any more
  (`guard._sale_explains`). On the recorded runs this holds nobody: the check needs 90 in
  100 prices of a run to change, and the most that ever changed is 11.5 in 100.

**Played again after the reviewer's fixes**, two guards were not noticed any more, each
because a new check now stands beside it: the catalog priced for another visitor (INC-019)
is also held by the "was" prices that moved along (INC-034), and a small store's prices
times 100 (INC-026) by the two-wild-prices rule (INC-031). The new check is in the table
with its pair, and the small-store row switches both parts off. Of the reviewer's eight
fixes this is the only one the experiment switches off (Decision 26).

**What the experiment showed and this branch did not change** (see Decisions):

- Under a fifth of one store's prices may move by 100 times and are published as that
  store's prices, when under 5 in 100 of the run's prices do. On the recorded runs 10 rows
  in 61 published runs ever moved by 5 times or more.
- A catalog that is short by under a fifth is published, and its missing products are
  reported as removed. Only when most stores are short at once is the run held.
- A rows drop or a catalog of new ids that repeats at the next read is accepted as the
  store's statement, also 90 minutes later (D-041, D-056).

## EXTRA 3: where the 37 minutes go

**The real run** (`data/runs.jsonl`, the 14 runs of 10 to 23 Dec): 2,171 seconds at the
median, 2,439 at most. On 23 Dec: 2,202 seconds, 555 requests.

- 2,114 seconds (96 %) are the three shards reading one after the other (714, 678, 722).
  The other 88 are three job starts, the processing and the commit.
- Inside a shard the time is requests times pace. The run sends one request every 3
  seconds plus up to 1.5 (3.75 on average, D-020 and D-033), and 185 requests times 3.75
  is 694 seconds. Five stores are open at once, so an answer arrives while the next
  request waits its turn: how long a store takes to answer hardly counts.

**How far from the limits** (`daily.yml`: 38 minutes of requests per shard, 41 for the
step, 45 for the job):

| A shard | Seconds | Of its 38 minutes |
| --- | --- | --- |
| Normal day, real (median of 42) | 678 | 30 % |
| Normal day in the storm (median of 133) | 721 | 32 % |
| A day every store's product page is read (the first day; after a doubt, INC-024) | 850 to 894 | 39 % |
| The slowest of the storm's 60 days | 1,298 | 57 % |
| The slowest real one (9 Dec, two shards, six rate limits) | 1,291 | 57 % |

**A day when every store answers three times slower**, measured in the storm
(`uv run python -m tests.storm --calm --days 3 --slow 3 --out DIR`, full size). The real
run records when each request was sent, not how long its answer took, so the storm's
answer times are an assumption: 0.15 to 0.6 seconds for a small answer, and 0.35 seconds
plus 1.2 milliseconds per option for a catalog page (0.67 seconds at the median, 5.9 for
the largest page). The reader waits 30 seconds for one answer; the stand-in edge keeps
that limit.

| Answers | Run, day 1 (every page read) | Day 2 | Day 3 | Stores published |
| --- | --- | --- | --- | --- |
| as they are | 2,808 s | 2,248 s | 2,297 s | 160 of 160 |
| 3 times slower | 2,823 s | 2,260 s | 2,318 s | 160 of 160 |
| 8 times slower | 2,964 s | 2,322 s | 2,320 s | 157 of 160 on days 1 and 2 |
| 20 times slower | 3,215 s | 2,747 s | 2,056 s | 136 of 160 on days 1 and 2 |

Three times slower costs 12 to 21 seconds a run, and every store is published on time. The
storm's normal day (2,248 seconds, 557 requests) is the real one (2,171 and 555).

What gives on a slower day is not the clock but the 30 seconds for one answer. From 5
times slower on, the largest catalog page of the largest store no longer arrives: at 8
times 3 stores, at 20 times 24 stores are "not updated" with the reason (retries used up,
no answer in time), the others are published on time, and the longest shard is 1,065
seconds, under half of its 38 minutes. No day is lost. After two such days in a row those
stores leave the list by the two-miss rule (Decision 3).

**What does use up the budget** is more requests or a slower pace: a shard would need
over 600 requests at today's pace (it has about 190), or the gap between requests would
have to grow more than threefold after rate limits. Then the budget ends the shard in
order: no new request starts, the stores not read are named with that reason and the
others are published. That is a day in part, not a lost one. The step limit behind it is not
reached: the longest wait that can begin before the budget ends is 120 seconds (a store
that asks for more is stopped) and one answer of 30, under the three minutes between the
two limits. In the storm's 60 days no store was stopped by the budget.

**Fixed: nothing.** No measured day is lost to the clock, and at three times slower no
store is. Two things about time are the owner's to decide (Decisions 5 and 6): the
watchdog's first look comes after the on-time window, and the last retry look is at
10:13 UTC.

## EXTRA 4: one page for a buyer

`docs/reliability.md`, linked from `docs/method.md`. Its numbers are the "now" column of
the table above and nothing else; `tests/test_reliability_page.py` holds it to the wording
rule, to one page, and to this file's numbers.

## The gate

`uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy`, `uv run pytest` and
actionlint on `daily.yml` (the one workflow this branch changes) pass at the last commit.
actionlint prints two notes on the old alert step (SC2016), the same as on `main`.

Then one fresh reviewer, who had seen none of this work, read the code as an outsider in a
copy of the branch at `5bce03f`, wrote down 20 bad days of his own before he tried any,
and played each one against the real path. He changed no file under `src/`. No review of
his review was made; his finds were fixed, each with a test, and his own plays were run
again on the fixed code.

| | His bad day | On the code he was given | Now |
| --- | --- | --- | --- |
| 1 | A store of 15 options answers `{"products": []}` | Published with no rows: 15 `removed`, then 15 `new` | Held, never accepted (INC-031) |
| 2 | Another shop answers at a small store's address | 13 foreign rows published under its name | Held the first day; from the second day published, as D-067 says for any rebuilt catalog (INC-031; Decision 21) |
| 3 | A store under 10 options, 3 of 6 or 7 prices times 100 | Published as three price rises | Held (INC-031) |
| 4 | Catalog and `.js` in another money, a page in dollars that shows no price a program can compare | Every row published times 1.35 | Held, when the catalog has 3 or more "was" prices (INC-034; Decision 22) |
| 5 | The same on a shop whose page never shows the catalog's prices | Published | Held (INC-034) |
| 6 | Page 2 of 3 of a catalog redirected to another shop | 250 foreign options published between the store's own | Not read that day (INC-033) |
| 7 | A day-old catalog that says so as "86400, 17", "86400.0", "+86400", or only by its `Date` | Published as today's read | Not read that day (INC-032) |
| 8 | Prices as floats, exponents, other digits, with underscores | Read right or rejected | The same |
| 9 | A "was" price in the catalog that the product `.js` does not have, on 60 options | 60 sale starts that did not happen | Not published that day: the switch-on rule of D-079 is switched on (INC-035) |
| 10 | The same variant id twice in one page | The first copy kept (D-037), said | The same |
| 11 | A product split in two, its options keep their ids | One option removed and one new each, as INC-020 defines it | The same: not a fault |
| 12 | Titles with quotes, line breaks, NUL, "NULL" | Round trip right | The same |
| 13 | Odd bodies, status 203, 206, 304, `variants: null` | Not read, said | The same |
| 14 | Other encodings, a byte order mark, a false gzip header | Read right or not read, said | The same |
| 15 | `robots.txt` changes for a day | Obeyed, said | The same |
| 16 | `available` as null, text, 1 or 0, missing | Kept or rejected by the rule | The same |
| 17 | A first run in part, the retry held whole | Right, with the right label | The same |
| 18 | The owner's hand step (`moved --mark`, `--rebuild`) pushed while the run works | Snapshot of 3,870 rows next to a status, feed and README of 3,930 | The run is not pushed; the retry runs the day again (INC-036) |
| 19 | The disk fills at each write of the process step in turn | Full after the record: status or feed a day behind all day, the alert untrue | The record is taken back, the files go back, the day is run again (INC-030) |
| 20 | "Re-run failed jobs" on yesterday's dead run after today's run published | Yesterday's catalog back, 56 changes the wrong way round, published again the day after | A run of the past is not processed (INC-029) |

His plays again, on the code he was given and on the code now (the same plans, the same
judge):

| His plan | Wrong store-days before | Now |
| --- | --- | --- |
| Days 1 to 5, 7, 9, 11, 12, 16 on 64 stores, 6 days | 13, and 4 store-days from a day-old catalog | 3 (two are day 2's second day and its end, one is day 11), and none day-old |
| Day 4 on 12 shops at once | 4 (the two shops with no price on the page, two days each) | 0 |
| Day 19, the disk full at each of 16 points of the process step | wrong totals at 8 of them (the 5th to the 12th write) | 0 at those 8 and at the two beside them |
| Day 20 in three forms | 56 changes the wrong way round in the first | 0 in all three |

What he found and this branch did not fix is under Decisions 21 to 26.

**The merge of `origin/main`.** At the last commit (23 Dec 2026, 21:00 UTC) `main` had not
moved since `dd6307b`, so there was nothing to merge. This branch changes no file under
`data/` and none under `checks/`. The run of 24 Dec will add a commit to `main` before
this branch is merged; it touches only `data/`, the README and the pages, where `main`
wins. On every push of this branch `ci` and `codeql` ran, and `visuals` once (the README
template changed); nothing else started.

## Decisions for Siddharth

Taken on the side that holds data back or changes less. Each can be turned by you.

1. **Three counts left the page** (Stage D): the free-items count of the README and the
   dataset card's two counts of things left out. Nothing in the raw files can count them
   again. One line each brings them back.
2. **Terms have to be read again, or no store can join or come back.** A store joins or
   returns only with a Terms reading of the last 30 days. The real readings are of 27 Nov
   to 10 Dec, so they run out between 27 Dec and 9 Jan. The rule was not changed (it is a
   terms rule). With nobody reading Terms the storm's list ran empty in seven weeks; real
   days are far calmer, but the door closes all the same.
3. **The two-miss rule, the 20 trial places and the five clean reads stay.** They are why
   half of the storm's good store-days were not public. No hold of this branch is behind
   that number.
4. **Small faults under the limits are published as the store's own numbers**: under a
   fifth of one store's prices times 100 (and under 5 in 100 of the run), or a catalog
   short by under a fifth. Waiting for a second read before a 5 times move or a removal is
   public would cost little (10 such rows in 61 real runs) but changes what a published
   date means. Not built.
5. **The watchdog's first look (08:47 UTC) is after the on-time window (08:17).** A day it
   rescues always counts as late. Not changed.
6. **The last retry look is at 10:13 UTC.** A run that ends in part after that gets no
   retry that day. Not changed.
7. **INC-028 trusts the `Age` header.** Nobody knows how often real stores send one of 20
   hours or more; the first runs after a merge show it as "catalog answer a day old", and
   `catalog_age_s` is recorded from now on. Two such days are two misses of the store.
8. **A day-old catalog without that header is published** unless the one product checked
   that day changed (15 store-days in 60). A wider check is more requests per store. Not
   built.
9. **A product removed in the seconds its store is read** can make the next product
   vanish for a day (2 store-days in 60). The cure changes how catalog pages are asked
   for. Not built.
10. **A day on which nothing starts until 23:46 and that run dies is lost** (2 of 60).
11. **A held day is "held", not "missed"**, in the schedule numbers, as today.
12. **A short catalog or new ids seen twice in a row are accepted as the store's
    statement** (D-041, D-056), also 90 minutes later. Kept.
13. **A catalog whose ids are all new is "moved"** and comes back only by your hand step.
14. **`rejects` still holds a whole store** although INC-021 would keep its rows.
15. **INC-021**: a row without a price keeps its last good value for 7 days; a new option
    listed without a price is left out until it shows one.
16. **INC-024**: after a doubt every store's page is read for three days: one more request
    per store, about three minutes per shard, inside the pace.
17. **INC-026**: a store with under 10 comparable prices is held when half of them move 5
    times.
18. **The mass-change check is tighter**: a sale whose "was" price moved too explains
    nothing. It holds nobody on the recorded runs.
19. **`daily.yml` has one new step** (`whole`): live with a merge. `ci` and `codeql` ran on
    every push of this branch (they read no store); nothing else started.
20. **Not played**: 7 pairs of machine troubles cannot meet in one day; 6 pairs of store
    troubles never met on a store that was read.
21. **Another shop at a small store's address is published from its second day** (the
    reviewer's day 2). Under 20 options, "all ids new" was decided earlier not to be a
    move; it is now held for one day (INC-031) and then taken as the store's rebuilt
    catalog, like every such catalog under D-067. Holding it until your hand step would
    also hold a small shop that made its options anew. One listed store is that small.
22. **A converted catalog is still published when the page shows no price and the
    catalog has under 3 "was" prices** (INC-034 covers the rest). 13 of the 160 listed
    stores have a product page with no price a program can compare; 4 of them have under
    3 "was" prices today. A second source of price on such pages needs a look at real
    pages, which this branch may not request.
23. **The "was" price check now blocks** (INC-035): your own rule of 9 Dec (D-079), whose
    condition the recorded runs meet (15 published runs, 2,262 checks, no difference). If
    you wanted to switch it on yourself, it is one line in `fetch._witness_js`.
24. **A hand step on `data/` pushed while the run works costs that run** (INC-036): it is
    not pushed, the retry publishes about two hours late. A run log emptied or cut by a
    commit from outside the run (a bad merge) is still carried on with: the counts of
    runs would restart with no word. A check that the status names a run the log holds
    would catch it; not built, no run can cause it.
25. **The `Date` rule of INC-032** is as unmeasured as the `Age` rule (Decision 7): a store
    whose answers carry a date 20 hours old is not read and counts a miss.
26. **The reviewer's eight troubles are not in the storm's plan.** The checks added for
    them (INC-029 to INC-036) have their own tests, but the 14 days do not play them and
    the guard-off experiment switches off only one of them (INC-034). Adding them changes
    the plan of every pair, so the 60 days would have to be played and counted again.
