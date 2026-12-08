---
pretty_name: US Shopify store prices, daily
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
- 10K<n<100K
task_categories:
- tabular-classification
- time-series-forecasting
configs:
- config_name: latest
  data_files: latest/snapshot.csv
- config_name: changes
  data_files: changes/*/*.csv
---

# US Shopify store prices, daily

Daily prices, sale ("compare-at") prices and stock for every product option of 117 US direct-to-consumer brands on Shopify, with a change log and a monthly price history. Collected by [siddharthkumarx/ecommerce-price-monitor](https://github.com/siddharthkumarx/ecommerce-price-monitor); this card is re-rendered after every run.

## Dataset summary

- **Latest run:** 8 December 2026, 06:17 UTC, status `partial`, 115 of 117 stores updated, 1 resting (rate-limited): Darc Sport until 12 Dec 2026.
- **Rows in the latest snapshot:** 63,671 product options: 56,544 read by the run of 8 December 2026 from 115 of 117 stores, 7,127 kept from earlier runs for the stores it did not update (each row's store shows when it was last read).
- **Stores by category:** apparel 8, audio 10, beauty 12, coffee_tea 12, fitness 15, home_kitchen 11, outdoor 10, pet 10, tech_accessories 13, toys_kids 16. The list and the evidence for every included and excluded store: [docs/sources.md](https://github.com/siddharthkumarx/ecommerce-price-monitor/blob/main/docs/sources.md).
- **Cadence:** one run a day at 06:17 UTC (plus 6 extra runs for Black Friday on 26 and 27 Nov 2026).

## Files

| File | Rows | Content |
|---|---|---|
| `latest/snapshot.csv` | one per product option | current price, compare-at price, stock, and since when |
| `changes/YYYY/YYYY-MM-DD.csv` | one per change | price up/down, sale start/end, sold out, back in stock, new, removed |
| `runs.jsonl` | one per run | run status, stores updated and published (`published`), live rows read and kept (`rows_published`, `rows_carried`), quality counts, request counts |
| `runs/YYYY/<run_id>.json` | one file per run | that run's per-store reports (status, reason, rows, second-source results; request detail kept 60 days) and reject examples |
| `public/feed.json` | one summary | the public feed: latest good run, its checks, totals, daily change counts |
| `events-YYYY-MM-DD.parquet` (release `history-YYYY-MM`) | one per change event | the day's change log as Parquet, written once after the day |
| `snapshot-YYYY-MM.parquet` (release `history-YYYY-MM`) | one per product option | the snapshot at the end of the month, written once |

Field definitions with real examples: the data dictionary in the [README](https://github.com/siddharthkumarx/ecommerce-price-monitor#data-dictionary).

## Public feed

`public/feed.json` (schema `steadydata.feed/v1`) is a small summary for other sites to read: no product names, no prices. Every ok or partial run rewrites it atomically at its end; a held run never does, so the age of `generated_at` shows how stale the published data is. Fields are only ever added, never removed or renamed.

| Field | Meaning |
|---|---|
| `schema` | `steadydata.feed/v1` |
| `generated_at` | UTC time the feed was written |
| `monitor.id`, `title`, `repo`, `dashboard` | What this monitor is and where to see it |
| `monitor.first_run` | UTC start of the first good run |
| `monitor.stores_total`, `categories` | Stores monitored and their categories (`category_ids`: the ids in `config/stores.yml`) |
| `monitor.stores_retired`, `stores_retired_total` | The newest 20 retired stores, newest first (capped with D-065 so the feed cannot outgrow its limit), and how many stores are retired in all |
| `last_run.run_id`, `started_at`, `finished_at` | The latest good (ok or partial) run |
| `last_run.status` | `ok` (every store updated, apart from resting stores) or `partial` (some other stores kept their last good prices) |
| `last_run.stores_ok`, `stores_total` | Stores updated in that run, of all stores |
| `last_run.stores_resting`, `resting` | Stores resting after rate limits in 3 runs in a row: not read for 7 days, their last good prices stay live; not counted in `stores_ok`. Per store: `status` (`resting`), `reason` (`rate-limited`), `category`, `category_id`, `since`, `until` (UTC); no store names |
| `last_run.stores_published`, `stores_stale`, `stores_ok_share` | Added with F1-RELIABILITY (D-061): stores whose prices that run published (as `stores_ok`), stores whose live prices come from an earlier run (not updated, held by a check, resting), and the published share (0 to 1) |
| `last_run.stale` | Those older stores counted, never named: `stores`, `by_reason` (plain words such as `rate-limited`, `second source not checked`, `currency not proven`, `held by a check`, `resting (rate-limited)`, `quarantined`), `last_published` (`1 day`, `2 to 7 days`, `over 7 days`, `never`: how long before that run their live prices were read) and `oldest_last_ok_at` (UTC) |
| `last_run.health` | Listed stores per health state after that run (D-073): `healthy`, `slow` (read at a slower remembered pace or a minimum gap), `stale` (not published in the last 3 runs), `resting`, `quarantined` (not published for 14 days: read once a week, proposed to the owner for retirement); never named |
| `last_run.rows_live` | Product options in the published snapshot after that run |
| `last_run.run_url` | The GitHub Actions run |
| `last_run.rows_observed`, `rows_published`, `rows_carried` | Added with D-065: rows that run read, the live rows it read itself (stores it published), and the live rows kept from earlier runs for the stores it did not update (`rows_published` + `rows_carried` = `rows_live`) |
| `last_run.oldest_live_price_days` | Added with D-065: days between that run and the oldest read among the live prices (0 when every store with prices was updated) |
| `checks.rows_validated` | Catalog rows checked by row validation in that run (accepted plus rejected) |
| `checks.rows_rejected` | Rows that broke a validation rule and were set aside |
| `checks.held_back` | Rows read but not published because a check stopped them: stores whose `.js` re-read disagreed with `/products.json` or that a store check held (D-062), plus every row of a held run (so 0 or those stores' rows in a published feed) |
| `checks.second_source_checks` | Second-source re-reads of the daily sample product that were compared: one `.js` re-read per store every run, and one product-page JSON-LD re-read for a store whose US-dollar proof was due (at least weekly, D-060; a page without offers is not counted); split in `checks.second_source`. A store whose `.js` was refused (HTTP 429) is not counted here: it was published on its exact `.js` match of the last 7 days, counted in `checks.second_source.js_reused` (D-070) |
| `checks.second_source_matches` | Those comparisons that agreed exactly |
| `checks.rows_compared_with_last_run`, `suspicious_price_moves`, `guard_holds` | The batch guard: rows matched with the last good data, prices that moved below 0.2x or above 5x, hold reasons raised |
| `totals.days_running` | Days from the first good run to today, inclusive |
| `totals.runs_total`, `runs_good`, `runs_held` | All runs, ok or partial runs, held runs |
| `schedule.slots`, `delivered`, `missed` | Due run slots so far, those that got a good (ok or partial) run, late or not, and those with no run |
| `schedule.delivered_complete`, `partial`, `complete_share` | Added with D-065: delivered slots whose run published at least `complete_share` (0.9) of the stores it covered, and delivered slots below it (`delivered_complete` + `partial` = `delivered`) |
| `schedule.on_time_since` | The first slot started by the on-time trigger (UTC), or empty before it; on-time counts start there |
| `schedule.on_time_slots`, `on_time`, `on_time_pct` | Slots from `on_time_since` on, those whose first run (good or held) started within `on_time_window_h` hours (on time is about the schedule only, D-057, so a held slot can also count in `held`), and their share in percent (empty before the first such slot) |
| `schedule.note` | How the earlier slots went, in one sentence (INC-009) |
| `daily[]` | Up to 60 UTC dates, oldest first: `runs` (good runs that started that day), `rows_live` (after the day's last good run) and the change counts `price_down`, `price_up`, `discount_start`, `discount_end`, `out_of_stock`, `back_in_stock`, `new`, `removed`, summed over the day's runs; added with D-065, `stores_published` (stores updated by the day's good runs together: the stores whose changes the counts hold) and `stores_total` (stores those runs covered), so a partial day is visible. The first run is the baseline (every row `new`) and is left out |
| `daily_rows_dropped` | Added with D-065: the oldest `daily[]` rows left out to keep the feed under 30,000 bytes (0 unless it had to shrink; at least 7 days always stay) |

## Collection

- Public catalog endpoints only (`/products.json`, `/products/<handle>.js`, product pages), requested with `country=US`.
- robots.txt respected (RFC 9309); one run-wide pace for Shopify's shared edge; a `429` makes the store that sent it wait, and the whole run slows down when 3 stores in a row send one; when 5 stores in a row refuse their catalog, the machine running that part of the run is taken as refused: that part stops at once and no store is blamed for it (D-064); a challenge page stops a store; no proxies, no anti-bot bypass.
- Honest user agent: `ecommerce-price-monitor/0.1 (+https://siddharthkumar.com)`.

## Quality checks (latest run)

- Second-source check: 115 of 115 sampled products matched the product `.js` feed exactly.
- Currency proof: 17 stores showed USD on a product page in this run; 98 more used a USD proof from the last 7 days (each store's page is read at least weekly, D-060); a store without a valid proof is held.
- Rows rejected by validation: 0; $0 variants (free gifts, samples) left out: 1,248; stale compare-at prices below the price ignored: 2,552.
- A run that fails the batch guard is held and not published; the previous good data stays live.

## Limitations

- Prices are list prices shown to a US visitor; cart-level promotions, codes and shipping are not included.
- A store that could not be read, or that a check held, keeps its last good rows (see `stores_not_updated` in `runs.jsonl`, with `last_ok_at`: when its live rows were read).
- Some themes publish wrong JSON-LD prices; those differences are recorded, not used (decision D-019).

## Personal data and opt-out

No personal data. No images or product descriptions. Store owners can request removal at [hello@steadydata.co](mailto:hello@steadydata.co); removal within 24 hours.

## License and citation

Compilation of public facts shared under [CC BY-NC 4.0](LICENSE) (attribution, no commercial use); store and product names belong to their owners. Code under the [PolyForm Noncommercial License 1.0.0](https://github.com/siddharthkumarx/ecommerce-price-monitor/blob/main/LICENSE). Data and code in commits before 27 Nov 2026 were CC BY 4.0 and MIT: [LICENSE-HISTORY.md](https://github.com/siddharthkumarx/ecommerce-price-monitor/blob/main/LICENSE-HISTORY.md). Cite with [CITATION.cff](https://github.com/siddharthkumarx/ecommerce-price-monitor/blob/main/CITATION.cff).
