---
pretty_name: SteadyData Price Monitor
license: cc-by-nc-4.0
language:
- en
tags:
- e-commerce
- prices
- retail
- shopify
- time-series
- web-scraping
size_categories:
- 100K<n<1M
task_categories:
- tabular-classification
- time-series-forecasting
configs:
- config_name: latest
  data_files: latest/snapshot.csv
- config_name: changes
  data_files: changes/*/*.csv
---

# SteadyData Price Monitor

Daily prices, sale ("compare-at") prices and stock for every product option of 160 US direct-to-consumer brands on Shopify, monitored daily, with a change log and a monthly price history. Home: [https://steadydata.co/live-data/](https://steadydata.co/live-data/). Collected by [siddharthkumarx/ecommerce-price-monitor](https://github.com/siddharthkumarx/ecommerce-price-monitor); this card is re-rendered after every run.

## Dataset summary

- **Latest run:** 26 December 2026, 06:17 UTC, status `partial`, 149 of 160 stores updated.
- **Rows in the latest snapshot:** 107,623 product options: 84,475 read by the run of 26 December 2026 from 149 of 160 stores, 23,148 kept from earlier runs for the stores it did not update (each row's store shows when it was last read).
- **Stores by category:** apparel 17, audio 16, beauty 16, coffee_tea 21, fitness 13, home_kitchen 10, outdoor 22, pet 13, tech_accessories 15, toys_kids 17. The list and the evidence for every included and excluded store: [docs/sources.md](https://github.com/siddharthkumarx/ecommerce-price-monitor/blob/main/docs/sources.md).
- **Cadence:** one run a day at 06:17 UTC (plus 6 extra runs for Black Friday on 26 and 27 Nov 2026); 8 more runs were started on top, by hand or again after a failed one (67 runs for 59 due slots).

## Files

| File | Rows | Content |
|---|---|---|
| `latest/snapshot.csv` | one per product option | current price, compare-at price, stock, and since when |
| `changes/YYYY/YYYY-MM-DD.csv` | one per change | price up/down, sale start/end, sold out, back in stock, new, removed |
| `runs.jsonl` | one per run | run status, stores updated and published (`published`), live rows read and kept (`rows_published`, `rows_carried`), quality counts, request counts |
| `runs/YYYY/<run_id>.json` | one file per run | that run's per-store reports (status, reason, rows, second-source results; request detail kept 60 days) and the first rejected rows (`reject_examples`) |
| `public/feed.json` | one summary | the public feed: latest good run, its checks, totals, daily change counts |
| `status.json` | one summary | totals, the slot accounting and the latest run, whatever its status |
| `badges/*.json` | six small files | the numbers behind the README badges |
| `currency.json`, `pace.json` | one entry per store they hold | what the monitor remembers between runs: each store's US-dollar proof and latest second-source check; stores read slower or resting |
| `moved.json` | one entry per moved store (no file when none) | the stores that moved to another web address: the old address, since when and why; such a store is not read and its rows are not in the snapshot until its new address is set by hand |
| `events-YYYY-MM-DD.parquet` (release `history-YYYY-MM`) | one per change event | the day's change log as Parquet, written once after the day |
| `snapshot-YYYY-MM.parquet` (release `history-YYYY-MM`) | one per product option | the snapshot at the end of the month, written once |

Field definitions of `latest/snapshot.csv` and the change logs, with real values from the latest run: the data dictionary in the [README](https://github.com/siddharthkumarx/ecommerce-price-monitor#data-dictionary). Every other file: [Field reference](#field-reference) below.

What an event is: a price move, a sale starting or ending, a stock flip, an option seen for the first time or no longer listed. A change of only the "was" price that starts or ends no sale writes no event, and a `new` event does not say whether the option was in stock: the snapshot holds the "was" price and the stock of every live row, and each month-end snapshot keeps them for that day. The rows of a retired store leave the snapshot without `removed` events.

## Public feed

`public/feed.json` (schema `steadydata.feed/v1`) is a small summary for other sites to read: no product names, no prices. Every finished run rewrites it atomically at its end. A held run keeps the last good run's data in it, says so in `held_run` and keeps its day in `daily` (D-087): the feed never has an empty day. A crashed run never writes it, so the age of `generated_at` shows how stale the published data is. Fields are only ever added, never removed or renamed.

| Field | Meaning |
|---|---|
| `schema` | `steadydata.feed/v1` |
| `generated_at` | UTC time the feed was written |
| `monitor.id`, `title`, `home`, `repo`, `dashboard` | What this monitor is and where to see it: `title` is its one name, "SteadyData Price Monitor" (it said "Daily price monitor, N US online stores" before 9 Dec 2026), `home` its home page (added on 9 Dec 2026) |
| `monitor.first_run` | UTC start of the first good run |
| `monitor.stores_total`, `categories` | Stores monitored and their categories (`category_ids`: the ids in `config/stores.yml`) |
| `monitor.cadence`, `stores_by_category`, `stores_shown_without_name` | When a run is due, in words; stores per category id; always 0 (every listed store is shown by name) |
| `monitor.stores_retired`, `stores_retired_total` | The newest 20 retired stores, newest first (capped so the feed cannot outgrow its limit), each with `name`, `category`, `category_id`, `retired_on` and `label`, and how many stores are retired in all |
| `last_run.run_id`, `started_at`, `finished_at` | The latest good (ok or partial) run |
| `last_run.status` | `ok` (every store updated, apart from resting stores) or `partial` (some other stores kept their last good prices) |
| `last_run.stores_ok`, `stores_total` | Stores updated in that run, of all stores |
| `last_run.stores_resting`, `resting` | Stores resting after rate limits in 3 runs in a row, or with their new store group after a first day under 95 % read (D-080): not read for 7 days, their last good prices stay live; not counted in `stores_ok`. `stores_resting` counts them all; `resting` lists the 20 that have rested longest (earliest `since` first). Per store: `status` (`resting`), `reason` (`rate-limited` or `new store group`), `category`, `category_id`, `since`, `until` (UTC); no store names |
| `last_run.stores_published`, `stores_stale`, `stores_ok_share` | Added with F1-RELIABILITY (D-061): stores whose prices that run published (as `stores_ok`), stores whose live prices come from an earlier run (not updated, held by a check, resting), and the published share (0 to 1) |
| `last_run.stale` | Those older stores counted, never named: `stores`, `by_reason` (plain words such as `rate-limited`, `second source not checked`, `currency not proven`, `held by a check`, `resting (rate-limited)`, `resting (new store group)`, `quarantined`), `last_published` (`1 day`, `2 to 7 days`, `over 7 days`, `never`: how long before that run their live prices were read) and `oldest_last_ok_at` (UTC) |
| `last_run.health` | Listed stores per health state after that run (D-073): `healthy`, `slow` (read at a slower remembered pace or a minimum gap), `stale` (not published in the last 3 runs), `resting`, `quarantined` (not published for 14 days: read once a week, proposed to the owner for retirement); never named |
| `last_run.rows_live` | Product options in the published snapshot after that run |
| `last_run.run_url`, `requests`, `duration_s` | The GitHub Actions run, the requests it sent to stores, and its length in seconds |
| `last_run.stores_added`, `baseline_rows` | Stores that run published that no run had published since they were listed (new stores, and stores listed again), and their rows: `new` events that are a starting point, not changes |
| `last_run.rows_observed`, `rows_published`, `rows_carried` | Added with D-065: rows that run read, the live rows it read itself (stores it published), and the live rows kept from earlier runs for the stores it did not update (`rows_published` + `rows_carried` = `rows_live`) |
| `last_run.oldest_live_price_days` | Added with D-065: days between that run and the oldest read among the live prices (0 when every store with prices was updated) |
| `checks.rows_validated` | Catalog rows checked by row validation in that run (accepted plus rejected) |
| `checks.rows_rejected` | Rows that broke a validation rule and were set aside |
| `checks.held_back` | Rows read but not published because a check stopped them: stores whose `.js` re-read disagreed with `/products.json` or that a store check held (D-062), plus every row of a held run (so 0 or those stores' rows in a published feed) |
| `checks.second_source_checks` | Second-source re-reads of the product picked for the day that were compared: one `.js` re-read per store every run, and one product-page JSON-LD re-read for a store whose US-dollar proof was due (at least weekly, D-060; a page without offers is not counted); split in `checks.second_source`. A store whose `.js` was refused (HTTP 429) is not counted here: it was published on its exact `.js` match of the last 7 days, counted in `checks.second_source.js_reused` (D-070) |
| `checks.second_source_matches` | Those comparisons that agreed exactly |
| `checks.second_source` | The same split by source: `js_checked`, `js_matches`, `js_reused`, `jsonld_checked`, `jsonld_matches` |
| `checks.rows_compared_with_last_run`, `suspicious_price_moves`, `guard_holds` | The batch guard: rows matched with the last good data, prices that moved below 0.2x or above 5x, hold reasons raised |
| `totals.days_running` | Days from the first good run to today, inclusive |
| `totals.runs_total`, `runs_good`, `runs_held` | All runs, ok or partial runs, held runs |
| `schedule.slots`, `delivered`, `missed`, `schedule.held` | Due run slots so far, those that got a good (ok or partial) run, late or not, those with no run, and those whose only runs were held (`delivered` + `held` + `missed` = `slots`) |
| `schedule.delivered_complete`, `partial`, `complete_share` | Added with D-065: delivered slots whose run published at least `complete_share` (0.9) of the stores it covered, and delivered slots below it (`delivered_complete` + `partial` = `delivered`) |
| `schedule.on_time_since` | The first slot started by the on-time trigger (UTC), or empty before it; on-time counts start there |
| `schedule.on_time_slots`, `on_time`, `on_time_pct` | Slots from `on_time_since` on, those whose first run (good or held) started within `on_time_window_h` hours (on time is about the schedule only, D-057, so a held slot can also count in `held`), and their share in percent (empty before the first such slot) |
| `schedule.note` | How the slots before the on-time trigger went, in one sentence |
| `daily[]` | Up to 60 UTC dates, oldest first: `date`, `runs` (good runs that started that day), `rows_live` (after the day's last good run) and the change counts `price_down`, `price_up`, `discount_start`, `discount_end`, `out_of_stock`, `back_in_stock`, `new`, `removed`, summed over the day's runs; added with D-065, `stores_published` (stores updated by the day's good runs together: the stores whose changes the counts hold) and `stores_total` (stores those runs covered), so a partial day is visible. The first run is the baseline (every row `new`) and is left out; on a day a store joins the data (a new store, or one listed again), `new` includes its rows, counted apart in `baseline_rows`. `rows_live` of the days before 27 Nov 2026 is approximate: those runs' totals were reduced by an estimate when 18 stores were withdrawn (the change logs are exact) |
| `daily[].held`, `last_good_data`, `label` | Added with D-087, only on a day whose runs were all held: `held` is true, the change counts are 0 and `stores_published` 0, `rows_live` is the last good run's, `last_good_data` is that run's date and `label` reads "Held for a check · last good data <date> · next run <time>" |
| `held_run` | Added with D-087: null, or when the newest run was held, `run_id`, `started_at`, `label`, `last_good_run_id`, `last_good_data` (the date of the data the feed shows), `next_run_at` (UTC) and `checks` (the run-wide checks that held it) |
| `daily_rows_dropped` | Added with D-065: the oldest `daily[]` rows left out to keep the feed within 25,000 bytes (0 unless it had to shrink; at least 7 days always stay) |

## Field reference

`runs.jsonl`, one line per run. `runs/YYYY/<run_id>.json` holds that run's `run_id`, `started_at`, `stores` (one report per store, below) and `reject_examples`, and `request_detail_dropped` once its request detail was dropped after 60 days.

| Field | Type | Meaning |
|---|---|---|
| `run_id` | text | The run's UTC start as an id, `YYYYMMDDTHHMMSSZ` |
| `started_at` | UTC time | Start of the run (of its first shard) |
| `finished_at` | UTC time | End of the process step |
| `duration_s` | number | Seconds from `started_at` to the end of the process step |
| `status` | text | `ok` (every store published, apart from resting and quarantined ones), `partial` (some stores kept their last good prices), `held` (nothing published), `crashed` |
| `trigger` | text | The event that started it: `schedule`, `workflow_dispatch` or `local` |
| `dispatch` | object | Only for a dispatch that named its slot: `slot` (UTC) and `by` (`trigger`: the on-time trigger; `watchdog`) |
| `git_sha` | text | Commit the run started from |
| `run_url` | text | The GitHub Actions run |
| `version` | text | Package version |
| `stores_total` | integer | Stores the run covered |
| `stores_ok` | integer | Stores read completely and not held by a store check; the stores published, except in a held run, which published none |
| `published` | list of text | Ids of the stores whose rows the run published |
| `stores_not_updated` | list of objects | Stores that kept their last good rows: `store_id`, `status` (`failed`, `mismatch`, `excluded`, `held`, `quarantined`), `reason`, `last_ok_at` (start of the last run that published the store) and `health` (`quarantined`, when it is) |
| `stores_resting` | list of objects | Stores not read because they rest after rate limits in 3 runs in a row (or with their new store group, D-080): `store_id`, `status`, `reason`, `since`, `until`, `new` (the rest started with this run), `last_ok_at` |
| `health` | object | Store health after the run: `counts` per state (healthy, slow, stale, resting, quarantined), the `stale` and `quarantined` stores (`store_id`, `missed_runs`, `days_unpublished`, `last_ok_at`), and `entered_stale`, `entered_quarantine` |
| `rows_observed` | integer | Rows the run read and validated |
| `rows_live` | integer | Rows in the snapshot after the run |
| `rows_published` | integer | Live rows the run read itself (the stores it published) |
| `rows_carried` | integer | Live rows kept from earlier runs (`rows_live` less the above) |
| `rows_rejected` | integer | Rows that broke a validation rule and were set aside |
| `reject_examples` | object | Up to 5 reject messages per store (in the detail file) |
| `duplicate_variants` | integer | Options listed twice in one catalog; the first is kept |
| `compare_at_ignored` | integer | "Was" prices below the price, or not an amount, dropped (the row stays) |
| `free_variants` | integer | $0 options (free gifts) left out on purpose |
| `rows_kept` | integer | Live rows kept as they were: their option is listed with no price that can be read ($0 or no amount); for 7 days at most, then the row leaves as removed |
| `retired_rows_closed` | integer | Rows of retired stores taken out of the snapshot |
| `stores_added` | list of text | Stores this run published that no run had published since they were listed (new stores, and stores listed again) |
| `baseline_rows` | integer | `new` events of those stores: a starting point, not changes |
| `events` | object | Change events of the run by type |
| `requests` | integer | Requests sent to stores |
| `retries` | integer | Requests sent again after a 429, a 5xx or a network error |
| `retry_causes` | object | Those retries by cause |
| `late_retries` | object | Stores read once more at the end of a shard: `tried`, `recovered` |
| `witness_deferred` | object | Second-source checks put off to the end of a shard: `deferred`, `recovered` |
| `js_memory` | integer | Stores published on a product `.js` match of the last 7 days |
| `currency` | object | US-dollar proofs: `proven_today`, `proof_reused` (a proof of the last 7 days), `not_proven`, `signals` (a change signal asked for a new proof) |
| `edge` | object | The run-wide pace: `runner_refused`, `throttle_events` (429 answers), `witness_pauses`, `class_throttles`, `cooldown_s`, `final_interval_s`, `halted_reason` |
| `shards` | list of objects | The sequential shards: `shard` ([k, n]), `stores`, `duration_s`, `requests`, `runner_refused` |
| `guard` | object | The batch guard: `keys` and `holds` (`key`, `message`, and for a count or identity hold `rows_before`, `rows_now`, `ids_sample`; for a rows rise `new_ids`, the lowest new variant ids, and `new_count`, D-084), `accepted_after_repeat`, `held_stores`, `matched` (rows compared with the last good data), `price_changed`, `unexplained`, `suspicious`; added with D-087, `contained` (each run-wide hold that held only the stores it points to, with those stores) and `faults` (the run-wide holds that were a proven run-wide fault and held the run) |
| `notes` | list of text | Plain notes, such as an accepted catalog shrink |
| `group_first_day` | object | Only on a new store group's first day (D-080): `first_day`, `stores` (the group), `read` of `counted` stores that were not resting or quarantined, `share`, `rested` (the group, when under 95 % were read: it rests 7 days), `note` |
| `lineup` | object | Only when the daily list changed this run, or could not keep 150 stores (D-084): `on` (the day), `listed` (stores on the list), `benched` (each `id` and `why`: not published on the last 2 runs for a reason of its own), `joined` (each `id`, with `replaces` when it took a benched store's place), `alert` (under 150 stores and no trial graduate ready), `note` (the trial vault was not read) |
| `rows_rise_confirmed` | list of objects | Only when a store's rows rise was backed and published this run (D-084): `store_id`, `rows_before`, `rows_now`, `new_ids_seen_again` (the held run's new variant ids, all read again), `second_source_product` (the new product whose `.js` matched, US dollars proven) |
| `pace` | object | `slower_next_run`: stores read slower next run, with their delay (s) |
| `next_run` | object | When the next run is due (D-087): `at` (UTC) and `why` (`retry`: the one same-day retry, about 90 minutes after this run; `daily`: the next daily slot) |
| `feed` | object | The public feed of this run (every finished run writes it, a held run too, D-087): `written`, `bytes`, `daily_rows_dropped`, or `why` / `error` when it was not written |
| `feed_written` | true/false | Whether the run wrote the public feed |
| `summary` | object | Counts over the per-store reports: `js_checked`, `js_match`, `js_compare_at_diffs` ("was" prices that differed in the product `.js`: a mismatch, the store is not published that day), `js_reused`, `jsonld_checked`, `jsonld_match`, `usd_stores`, `usd_reused`, `blocked`, `variants_held_back`, `variants_held` |
| `run_log` | object | `bytes` (this file with this line), `detail_bytes`, `alert_bytes` (30 MB) |
| `detail` | text | Path of the run's detail file under `data/` |
| `stores` | list of objects | The per-store reports (in the detail file) |
| `error` | text | Only for a crashed run: the error |
| `withdrawn_stores` | integer | Only in runs before 28 Nov 2026: stores later taken out of this record by hand |
| `parquet_rows` | integer | Only in runs up to 28 Nov 2026: rows of the monthly Parquet file of that time |

`status.json`, rewritten by every run:

| Field | Type | Meaning |
|---|---|---|
| `generated_at` | UTC time | When the file was written |
| `first_run` | UTC time | Start of the first good (ok or partial) run |
| `days_running` | integer | Days from the first good run to the day written, inclusive |
| `runs_total` | integer | All runs in the run log |
| `runs_good` | integer | ok or partial runs |
| `runs_held` | integer | Held runs |
| `missed_runs` | integer | Due slots with no run at all (`schedule.missed`) |
| `missed_slots` | list of UTC times | Those slots, the newest 10 |
| `rows_today` | integer | Live rows read by today's last good run itself |
| `stores_read_today` | integer | Stores that run published |
| `stores_listed` | integer | Stores the latest run covered |
| `schedule.on_time_window_h` | integer | Hours after a slot that still count as on time |
| `schedule.slots` | integer | Due slots so far (06:17 UTC each day, and 6 extra in 2026) |
| `schedule.delivered` | integer | Slots with a good run, late or not |
| `schedule.delivered_complete` | integer | Delivered slots whose run published at least `complete_share` of its stores |
| `schedule.partial` | integer | Delivered slots below that share |
| `schedule.complete_share` | number | 0.9 |
| `schedule.on_time` | integer | Slots whose first run, good or held, started within the window |
| `schedule.late` | integer | Slots whose first good run started later the same UTC day |
| `schedule.held` | integer | Slots whose only runs were held |
| `schedule.missed` | integer | Slots with no run |
| `schedule.pending` | integer | The current slot, while its window is open and empty |
| `schedule.partial_slots` | list of UTC times | The newest 10 slots delivered in part |
| `schedule.late_slots` | list of UTC times | The newest 10 late slots (`late` counts all) |
| `schedule.missed_slots` | list of UTC times | The newest 10 missed slots |
| `schedule.on_time_since` | UTC time | First slot started by the on-time trigger |
| `schedule.since` | object | Counts from that slot on: `slots`, `on_time`, `late`, `held`, `missed` |
| `schedule.on_time_pct` | number | `since.on_time` of `since.slots`, in percent |
| `schedule.note` | text | How the slots before the on-time trigger went, in one sentence |
| `last_run.run_id` | text | The latest run, whatever its status |
| `last_run.started_at` | UTC time | Its start |
| `last_run.status` | text | As `status` in the run log |
| `last_run.duration_s` | number | As in the run log |
| `last_run.stores_ok` | integer | As in the run log |
| `last_run.stores_total` | integer | As in the run log |
| `last_run.stores_published` | integer | Stores it published (0 for a held run) |
| `last_run.stores_stale` | integer | Stores whose live prices are from an earlier run |
| `last_run.stores_ok_share` | number | `stores_published` of `stores_total`, 0 to 1 |
| `last_run.rows_live` | integer | As in the run log |
| `last_run.rows_observed` | integer | As in the run log |
| `last_run.rows_published` | integer | As in the run log |
| `last_run.rows_carried` | integer | As in the run log |
| `last_run.hold_reasons` | list of text | The guard's hold messages |
| `last_run.held_label` | text | Null unless the run was held (D-087): "Held for a check · last good data <date> · next run <time>", as the dashboard and the feed show it |
| `last_run.next_run_at` | text | When the next run is due, UTC (D-087) |
| `last_run.stores_not_updated` | list of objects | As in the run log |
| `last_run.stores_resting` | integer | Number of resting stores |
| `last_run.resting` | list of objects | Resting stores: `store_id`, `until`, `last_ok_at` |

A store's report in a run's detail file (`stores[]`):

| Field | Type | Meaning |
|---|---|---|
| `store_id` | text | Store |
| `host` | text | The store's configured host |
| `status` | text | `ok`, `failed`, `mismatch` (the product `.js` disagreed), `excluded`, `held`, `resting`, `quarantined` |
| `reason` | text | Why the store was not published, when it was not |
| `products` | integer | Products read |
| `variants` | integer | Options read, before free and repeated ones are left out |
| `pages` | integer | Catalog pages read |
| `requests` | integer | Requests sent to the store |
| `retries` | integer | Requests sent again |
| `retry_causes` | list of text | Why (`http 429`, `http 503`, a network error) |
| `retry_details` | list of text | Each retry: cause, request kind, `Retry-After` |
| `request_log` | list | Each request: seconds since its shard of the run started, kind, answer. Dropped after 60 days |
| `elapsed_s` | number | Seconds spent on the store |
| `rows_kept` | object | Only when the run kept rows of the store as they were (see `rows_kept` of the run): option id and the day it was first kept |
| `currencies` | list of text | Currencies its product page showed in this run |
| `witnesses` | list of objects | The second-source check of the product picked for the day (fields below). Dropped after 60 days |
| `content_flags` | object | Excluded categories the content screen found, with titles |
| `jsonld_disagrees` | list of text | JSON-LD price differences (recorded, not blocking) |
| `late_retry` | text | Outcome of the late retry, when there was one |
| `witness_skipped` | list of text | Products picked for the check that were not on the storefront |
| `witness_deferred` | text | Outcome of a check put off to the end of the shard |
| `currency_check` | text | How US dollars were proven: `proven today`, `proven <date>` |
| `currency_signal` | text | A change signal that asked for a new proof |
| `class_wide_429s` | integer | 429 answers given while several stores were refused |
| `js_memory` | text | Date of the `.js` match that stood in for a refused check |
| `catalog_age_s` | integer | Seconds a cache had held the catalog's oldest answer, from its `Age` header; empty when no answer carried one. From 20 hours on the store is not published that run |

Its second-source check (`witnesses[]`):

| Field | Type | Meaning |
|---|---|---|
| `product_id` | integer | The product picked for the check |
| `handle` | text | Its handle |
| `js` | text | Product `.js` against the catalog: `match`, `mismatch`, `missing` |
| `js_compared` | integer | Options compared |
| `js_price_diffs` | integer | Options whose price differed (a mismatch) |
| `js_stock_diffs` | integer | Options whose stock differed (a mismatch) |
| `js_compare_at_diffs` | integer | Options whose "was" price differed (a mismatch, like a price that differed) |
| `jsonld` | text | The page's JSON-LD: `match`, `mismatch`, `no_offers`, `missing` |
| `jsonld_compared` | integer | Offers compared |
| `jsonld_price_diffs` | integer | Offers whose price differed (recorded only) |
| `jsonld_stock_diffs` | integer | Offers whose stock differed (recorded only) |
| `first_diff` | text | The first JSON-LD price difference |
| `currencies` | list of text | Currencies of the JSON-LD offers |
| `theme_currency` | text | The theme's active currency |
| `theme_rate` | text | The theme's conversion rate from the shop's currency (`1.0`: not converted) |
| `page` | text | The product page this run: `read`, `not due`, `rate-limited`, `http <n>` |

The state files:

| File | Type | Content |
|---|---|---|
| `badges/*.json` | six files | shields.io endpoint files (`schemaVersion`, `label`, `message`, `color`): `days-running`, `last-run`, `missed-runs`, `on-time-runs`, `rows-today`, `stores-updated` |
| `currency.json` | object | `updated_at`, `note`; `stores.<id>`: the latest product-page currency reading (`proven_at`, `currencies`, `host`, `handle`, `run_id`, and `page`: whether that page's prices were the catalog's, `match` or `mismatch`); `js_checks.<id>`: the latest product `.js` check (`checked_at`, `result`, `handle`, `run_id`) |
| `pace.json` | object | `updated_at`, `note`; `stores.<id>`: a store read slower or resting (`delay_s`, `clean_runs`, `last_rate_limited`, `rate_limited_runs`, `resting_since`, `resting_until`, and `rest_reason` when a new store group rests, D-080) |

## Collection

- Public catalog endpoints only (`/products.json`, `/products/<handle>.js`, product pages), requested with `country=US`.
- robots.txt respected (RFC 9309); one run-wide pace for Shopify's shared edge; a `429` makes the store that sent it wait, and the whole run slows down when 3 stores in a row send one; when 5 stores in a row refuse their catalog, the machine running that part of the run is taken as refused: that part stops at once and no store is blamed for it (D-064); a challenge page stops a store; no proxies, no anti-bot bypass.
- Honest user agent: `ecommerce-price-monitor/0.1 (+https://steadydata.co/bot)`.

## Quality checks (latest run)

- Second-source check: 146 of 146 checked products matched the product `.js` feed exactly; 3 more stores were refused the `.js` this run and published on an exact match from the last 7 days (D-070).
- Currency proof: 15 stores showed USD on a product page in this run; 134 more used a USD proof from the last 7 days (each store's page is read at least weekly, D-060); a store without a valid proof is held.
- Rows rejected by validation: 0. $0 variants (free gifts, $0 items) are left out and a stale compare-at price below the price is ignored; each run's own counts of both are in `runs.jsonl` (`free_variants`, `compare_at_ignored`).
- A store that fails a check, or that a run-wide check points to, is held and keeps its last good data; the other stores publish. A whole run is held only for a proven run-wide fault (a run-wide check pointing to more than half of the stores read): then the last good data stays live, labelled "Held for a check" with its date and the next run (D-087).

## Limitations

- Prices are list prices shown to a US visitor; cart-level promotions, codes and shipping are not included.
- A store that could not be read, or that a check held, keeps its last good rows (see `stores_not_updated` in `runs.jsonl`, with `last_ok_at`: when its live rows were read).
- Some themes publish wrong JSON-LD prices; those differences are recorded, not used (decision D-019).

## Personal data and opt-out

No personal data. No images or product descriptions. Store owners can request removal at [hello@steadydata.co](mailto:hello@steadydata.co); removal within 24 hours.

## License and citation

Compilation of public facts shared under [CC BY-NC 4.0](LICENSE) (attribution, no commercial use); store and product names belong to their owners. Code under the [PolyForm Noncommercial License 1.0.0](https://github.com/siddharthkumarx/ecommerce-price-monitor/blob/main/LICENSE). Data and code in commits before 27 Nov 2026 were CC BY 4.0 and MIT: [LICENSE-HISTORY.md](https://github.com/siddharthkumarx/ecommerce-price-monitor/blob/main/LICENSE-HISTORY.md). Cite with [CITATION.cff](https://github.com/siddharthkumarx/ecommerce-price-monitor/blob/main/CITATION.cff).
