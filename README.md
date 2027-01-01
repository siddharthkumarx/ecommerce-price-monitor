# Shopify price monitor

**Every price, sale and stock change from 158 US online stores, monitored daily and delivered as a clean spreadsheet.**

Latest published run, 1 January 2027, 06:17 UTC: **108,289 prices live**, 154 of 158 stores updated, 154 of 154 products matched a second source.

**[Open the live monitor](https://monitor.steadydata.co/)** · **[Want this for your competitors? Free sample](https://steadydata.co/contact/)**

<p align="center"><picture><source media="(prefers-reduced-motion: reduce)" srcset="assets/hero-still.svg"><img src="assets/hero.svg" width="100%" alt="Competitor prices change every day. Each day one run is due to read 158 US online stores and record every price. 108,289 prices live; 101,607 of them read by the run of 1 January 2027 from 154 of 158 stores, 6,682 kept from earlier runs."></picture></p>

Built and run by Siddharth Kumar, Founder of [SteadyData](https://steadydata.co). SteadyData is a founder-led e-commerce price and stock monitoring service for DTC brands, Shopify stores and online retailers. This monitor is the public proof: the same kind of work, on stores anyone can check.

[![Last run](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/siddharthkumarx/ecommerce-price-monitor/main/data/badges/last-run.json)](https://github.com/siddharthkumarx/ecommerce-price-monitor/actions/workflows/daily.yml)
[![On time](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/siddharthkumarx/ecommerce-price-monitor/main/data/badges/on-time-runs.json)](https://github.com/siddharthkumarx/ecommerce-price-monitor/blob/main/data/status.json)
[![Missed runs](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/siddharthkumarx/ecommerce-price-monitor/main/data/badges/missed-runs.json)](https://github.com/siddharthkumarx/ecommerce-price-monitor/blob/main/data/status.json)
[![Tests](https://img.shields.io/github/actions/workflow/status/siddharthkumarx/ecommerce-price-monitor/ci.yml?branch=main&label=tests)](https://github.com/siddharthkumarx/ecommerce-price-monitor/actions/workflows/ci.yml)

## What you get

One row per product option (size, colour) per store, with today's price, the "was" price when it is on sale, and whether it is in stock. Real rows from the run of 1 January 2027, by store category:

| Store category | Price | Was | Off | In stock |
|---|---:|---:|---:|:---:|
| Audio | $34.99 | $69.99 | 50% | yes |
| Outdoor | $59.50 | $119.00 | 50% | yes |
| Apparel | $21.00 | $42.00 | 50% | yes |
| Tech accessories | $35.00 | $70.00 | 50% | yes |
| Pet | $24.99 | $49.99 | 50% | yes |

The full table has 108,289 rows (101,607 read by the run of 1 January 2027, 6,682 kept from earlier runs for the stores it did not update): [CSV](https://raw.githubusercontent.com/siddharthkumarx/ecommerce-price-monitor/main/data/latest/snapshot.csv) · [daily history](https://github.com/siddharthkumarx/ecommerce-price-monitor/releases) · [dashboard](https://monitor.steadydata.co/).

### What changed today

In the run of 1 January 2027: 154 price drops, 558 price rises, 61 sales started, 86 sales ended, 367 items sold out, 182 items back in stock, 102 new product options, 181 product options removed. 1 store joined the data in this run; their 2,172 product options are a starting point, not changes. The biggest moves:

| Store category | What changed | Before | Now |
|---|---|---:|---:|
| Fitness | Price up, Sale ended (+130.1%) | $99.95 | $229.95 |
| Audio | Price up, Sale ended (+122.2%) | $134.99 | $299.99 |
| Beauty | Price up (+100.0%) | $5.00 | $10.00 |
| Tech accessories | Price up, Sale ended (+66.7%) | $14.99 | $24.99 |
| Outdoor | Price down (-31.3%) | $55.99 | $38.49 |

One row per store category, the biggest move in it. Every change is in the [daily change log](https://github.com/siddharthkumarx/ecommerce-price-monitor/tree/main/data/changes).

## Stores in the monitor

158 US online stores in 10 categories, each due to be read once a day. The run of 1 January 2027 updated 154 of 158; the others keep their last good prices, each marked with the day it was read. Resting after repeated rate limits: 1 store (not read until 5 Jan 2027); its last good prices stay live.

| Category | Stores |
|---|---:|
| Audio | 14 |
| Apparel | 18 |
| Beauty | 17 |
| Home & kitchen | 10 |
| Outdoor | 21 |
| Coffee & tea | 22 |
| Fitness | 13 |
| Pet | 13 |
| Tech accessories | 15 |
| Toys & kids | 15 |

30 stores left the list since 4 Nov 2026; their history stays in the data ([why each left](https://github.com/siddharthkumarx/ecommerce-price-monitor/blob/main/docs/decisions.md)).

A store joins only after clean reads, and one that stops reading cleanly leaves: [how the list is kept](docs/method.md#how-the-store-list-stays-clean).

## Why you can trust this data

- **Checked against a second source.** One product from every store is compared with a second source on the same store. Latest run: 154 of 154 checked products matched exactly.
- **Real US prices.** Every store must show US dollars on its own product page at least once a week, or its new prices are held. Latest run: 28 stores showed US dollars on their page, 126 more used a proof from the last 7 days.
- **Doubtful data is held back, not guessed.** A row, a store or a whole run that looks wrong is held, and the last good data stays live. Latest run: 0 rows set aside, not held.
- **Nothing silently missing.** A store that was not updated keeps its last good prices, marked with the day they were read. Latest run: 154 of 158 stores updated; 3 kept their previous prices; 1 resting.
- **A store that moved is taken out, not shown stale.** Now: none.
- **Collected politely.** Public pages only, robots.txt respected, one page every few seconds. Latest run: 558 page requests in 50.7 minutes, and 2 stores asked us to slow down before their catalog was read: we stopped there, and the last good prices stayed live.

Every rule behind these lines: [docs/method.md](docs/method.md).

## How it works

<p align="center"><picture><source media="(prefers-reduced-motion: reduce)" srcset="assets/pipeline-still.svg"><img src="assets/pipeline.svg" width="100%" alt="Five steps: read public store catalogs, collect politely once a day, check the prices and compare one product per store with a second source, keep every change, deliver CSV, daily history files, an optional Google Sheet and a dashboard."></picture></p>

Once a day a scheduled job reads each store's public catalog, checks every price, keeps every change with the time it happened, and delivers the latest prices, a daily change log and a [live dashboard](https://monitor.steadydata.co/).

<p align="center"><img src="assets/dashboard.png" width="100%" alt="A screenshot of the dashboard after the run of 8 December 2026: the latest run, prices live, the share in stock and on sale, daily runs delivered, and the charts of what changed day by day."></p>

The picture is a screenshot from the run of 8 December 2026; the [live dashboard](https://monitor.steadydata.co/) shows today.

## What broke and how I fixed it

<p align="center"><picture><source media="(prefers-reduced-motion: reduce)" srcset="assets/maintenance-loop-still.svg"><img src="assets/maintenance-loop.svg" width="100%" alt="Daily runs from 28 Nov to 11 Dec 2026: a teal dot when at least 90 % of the stores were updated, an amber dot when fewer. Real incident INC-015: on 3 Dec 59 of 117 stores were updated; the fix: a refusal now slows only that store. Due daily runs delivered complete so far: 56 of 65, 8 more in part."></picture></p>

- **Half the stores missed on two days.** On 3 and 5 Dec, 53 to 58 of 117 stores kept the previous day's prices, because one store's refusal slowed every store. Now a refusal slows only the store that gave it.
- **Free gifts looked like errors.** A price of zero held a whole run. Free items are now left out on purpose and counted separately.
- **"Slow down" was obeyed by one store only.** Now, when several stores ask at once, the whole run slows down together.

All of them in plain words: [docs/method.md](docs/method.md#what-broke-and-how-it-was-fixed). The full write-ups: [docs/incidents.md](docs/incidents.md).

## Who uses data like this

- **Store owners and pricing managers:** see the day a competitor starts a sale, how deep it goes, and when it ends, without checking sites by hand.
- **Brand and category managers:** follow price levels, sale depth and stock across a whole category, store by store.
- **Analysts:** a clean daily history of prices and stock for trend reports, such as how deep Black Friday discounts go by category.

## Want this for your competitors?

SteadyData builds and runs monitors like this one for any set of online stores or websites.

- **Free sample first:** Send one competitor link, or up to 3. Within 48 hours you see up to 20 of your products next to one competitor's, plus a change report of up to 1,000 rows.
- **Data on schedule:** daily or weekly, delivered as CSV, Excel, Google Sheets or a database.

**[Get a free sample](https://steadydata.co/contact/)** · [hello@steadydata.co](mailto:hello@steadydata.co)

## FAQ

**How fresh is the data?**
Every store is due to be read once a day, at 06:17 UTC (early morning US time). 56 of 65 due runs so far were delivered complete (at least 90 % of the stores updated), and 8 more only in part (the stores not updated kept their last good prices); 1 was held by the checks and published nothing. Since the on-time trigger took over from GitHub's scheduler, 47 of 47 started on time (within 2 hours). Before 22 Nov 2026, GitHub started the scheduled run 7-10 h late; every day was still delivered.

**What happens when a site changes?**
The checks notice it: a run that looks wrong is held and I get an alert, while the last good data stays live. I fix the collector, usually the same day, and the next run fills the gap.

**Can you track my competitors' sites?**
Yes, if the information is public, such as prices, sales and stock on product pages. I check each site first and tell you what can be collected and how often, before any work starts.

**Is it legal and polite?**
It reads only public pages, follows each site's robots.txt, goes slowly, stops when a site asks, and collects no personal data. Site owners can ask for removal at any time (see [Data use and compliance](#data-use-and-compliance)).

## Data dictionary

<details>
<summary>Every field of the price table and the change log, explained</summary>

The latest prices, [`data/latest/snapshot.csv`](https://github.com/siddharthkumarx/ecommerce-price-monitor/blob/main/data/latest/snapshot.csv), one row per product option.

| Field | Type | Meaning |
|---|---|---|
| `store_id` | text | Store, as listed in `config/stores.yml` |
| `product_id` | integer | The store's product id |
| `variant_id` | integer | The store's id for this option (size, colour); unique per store |
| `handle` | text | Product address: `https://<store>/products/<handle>` (empty for a store retired by number) |
| `product_title` | text | Product name as shown by the store |
| `variant_title` | text | Option name (`Default Title` when there is only one) |
| `price_cents` | integer | Current price in US cents |
| `compare_at_cents` | integer or empty | The store's "was" (compare-at) price in US cents, when it gives one. The row is on sale only when this is above `price_cents`; many stores leave it equal to the price, which is not a sale. Never below the price: a lower value is dropped |
| `available` | true/false | In stock |
| `valid_from` | UTC time | Start of the run that first saw this price, "was" price and stock state together |

The daily change log, [`data/changes/YYYY/YYYY-MM-DD.csv`](https://github.com/siddharthkumarx/ecommerce-price-monitor/tree/main/data/changes), one row per change:

| Field | Type | Meaning |
|---|---|---|
| `observed_at` | UTC time | Start of the run that saw the change |
| `store_id` | text | Store |
| `product_id` | integer | The store's product id |
| `variant_id` | integer | Product option |
| `handle` | text | Product address, as in the snapshot (empty for a store retired by number) |
| `product_title` | text | Product name |
| `variant_title` | text | Option name |
| `event` | text | One of: `new`, `removed`, `price_up`, `price_down`, `discount_start`, `discount_end`, `out_of_stock`, `back_in_stock` |
| `old_price_cents` | integer or empty | Price before, US cents (empty for `new`) |
| `new_price_cents` | integer or empty | Price after, US cents (empty for `removed`) |
| `old_compare_at_cents` | integer or empty | "Was" price before |
| `new_compare_at_cents` | integer or empty | "Was" price after |
| `price_change_pct` | number or empty | Price change in percent, one decimal (rounded half to even), for `price_up` and `price_down` |

What an event is: a price move, a sale starting or ending (the "was" price going above the price, or no longer), a stock flip, an option seen for the first time or no longer listed. A change of only the "was" price that starts or ends no sale writes no event, and a `new` event does not say whether the option was in stock: the snapshot holds the "was" price and the stock of every live row, and each month-end snapshot in the releases keeps them for that day. The rows of a retired store leave the snapshot without `removed` events.

The run log, the status file, the public feed and the other files under `data/` are described field by field in the [dataset card](data/README.md).

The history in the [releases](https://github.com/siddharthkumarx/ecommerce-price-monitor/releases), one release per month: `events-YYYY-MM-DD.parquet` holds every change event of that day (the change-log fields above) and `snapshot-YYYY-MM.parquet` every open row at the end of the month (the snapshot fields above). Each file is written once, after its day or month is over, and never replaced.

</details>

<details>
<summary><strong>For engineers</strong></summary>

Python, DuckDB and GitHub Actions: a polite async reader, Pydantic rows, a batch guard, an SCD2 history and immutable Parquet releases.

```bash
uv sync
uv run pytest
uv run python -m pricemon.site --data data --out site
```

Pipeline, data model, repository layout, tests and key decisions: [docs/engineering.md](docs/engineering.md). Full design: [docs/architecture.md](docs/architecture.md).

</details>

## Data use and compliance

- Only public product pages and public catalog feeds are read; nothing behind a login.
- robots.txt is respected, requests are slow and spaced, and a store that asks us to wait or stop is obeyed.
- No personal data is collected.
- No product images or descriptions are stored or republished: only prices, sale prices, stock and product names.
- Store owners can opt out: email [hello@steadydata.co](mailto:hello@steadydata.co) and the store is removed within 24 hours.

## License

The code is under the [PolyForm Noncommercial License 1.0.0](LICENSE). Everything under `data/` is a compilation of public facts (prices and stock) shared under [CC BY-NC 4.0](data/LICENSE): free to use with attribution, not for commercial use; store and product names belong to their owners. Earlier commits were MIT (code) and CC BY 4.0 (data): see [LICENSE-HISTORY.md](LICENSE-HISTORY.md) and the [dataset card](data/README.md). For commercial use, contact [hello@steadydata.co](mailto:hello@steadydata.co).

Built and maintained by Siddharth Kumar, Founder of SteadyData · [steadydata.co](https://steadydata.co)
