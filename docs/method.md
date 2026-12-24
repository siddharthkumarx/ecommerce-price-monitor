# How the data is checked and kept

The full rules behind the short list in the [README](../README.md#why-you-can-trust-this-data).
The numbers of the latest run are in the README, on the [live dashboard](https://monitor.steadydata.co/)
and in [`data/status.json`](../data/status.json).
What happens when a store changes or our own machine breaks, and what 60 played days of
both showed, is on one page: [reliability.md](reliability.md).

## The checks

- **Checked against a second source.** Every run reads each store's full product list, then checks one product from every store against a second source on the same store. When a store refuses that check for the day, its last exact match from the past 7 days stands in; a store without one is not published that day.
- **Real US prices.** Every request asks for US prices, and each store must show US dollars on one of its product pages at least once a week, and again at once when the store moves to another address or most of its prices change together. A store without such a proof from the last 7 days is held: its last good prices stay.
- **Doubtful data is held back, not guessed.** A row that breaks a rule (such as a sale price above the normal price) is set aside, a store whose catalog suddenly changes (another shop at its address, or more than a fifth of its products gone or added) is held until the next run reads the same catalog again, and a run that looks wrong as a whole is held: yesterday's good data stays live until a clean run replaces it.
- **A store that moved is taken out, not shown stale.** When a store moves to another web address (its pages now open on a different site, or the products we hold are gone from its catalog), its prices and stock leave the live data that same day instead of being shown as current, and it is read again only after its new address has been checked by hand. Its past changes stay in the history.
- **Wholesale and trade-only products are left out.** A price that only approved wholesale or trade buyers can pay is not a shop price, so it never enters the data: a product tagged or named wholesale-only or trade-only, or whose page says it is sold only to approved trade or wholesale customers, is left out. A plain "wholesale" tag on a product sold to everyone, or a "fair trade" coffee, does not count: those stay in.
- **Only products a shopper compares.** Store catalogs also list cart add-ons (shipping protection, protection plans, extended warranties), fees, donations and test listings. None of them is a product with a shop price, so they never enter the data. A product that comes with a warranty, a repair service, a gift card and a sample you can order stay in.
- **Nothing silently missing.** A store that could not be read, or that a check held, keeps its last good prices and is marked as not updated, with the day those prices were read, on the dashboard and in `data/status.json`, so you can always tell how fresh a store's prices are; fewer than 90 % of stores updated raises an alert. A store that keeps asking us to slow down (rate limits in 3 runs in a row) rests for 7 days: it is not read, keeps its last good prices, is shown as resting and is read again after the rest; so does a new store group whose first day read under 95 % of the stores.
- **Collected politely.** One store page every few seconds, each store's robots.txt respected; a store that asks us to slow down waits as long as it asks, and the whole run slows down when several stores ask at once.

Each row shows when its current price, "was" price and stock state were first seen. Before a price is published it is also checked for obvious errors: above zero, and a sale price below the "was" price.

## How the store list stays clean

- A store joins the daily list only after clean reads at our usual pace, with no rate limit, retry or block, US dollars proven and a second source matching its prices: 5 trial reads in a row, or both reads of the weekly test for a store with no rate limit or block on record.
- A listed store that is not published on 2 runs in a row for a reason of its own (a rate limit, a block, a move, a check it does not pass) leaves the list at the next run, and a trial graduate takes its place in the same run. A problem of the whole run never takes a store off the list.
- Only stores whose Terms of Service do not ban robots are read; robots.txt is always obeyed; no store is read faster than our pace or through a proxy.
- The stores listed today are in [`config/stores.yml`](../config/stores.yml), and every join and exit, with its date, in [`data/lineup.json`](../data/lineup.json).

## What broke and how it was fixed

Real problems from building this monitor, in plain words. The full write-ups are in [incidents.md](incidents.md).

- **Too fast for a shared host.** Each store was read slowly, but all these stores run on Shopify's servers, and together the requests were too fast. Fix: one pace for the whole run, plus an automatic stop if several stores push back at once.
- **Free gifts looked like errors.** Free gifts have a price of zero, and the checks treated them as broken data and held a whole run. Fix: free items are now left out on purpose and counted separately.
- **"Slow down" was obeyed by one store only.** When Shopify asked us to wait a minute, only that store waited while the others carried on. Fix: when Shopify asks, every store pauses together, and the pace eases back only after a run of clean answers.
- **Testing hit Shopify's rate limit.** Fix: the run stops politely instead of retrying, the store list was trimmed, and test runs are rationed.
- **A few stores kept saying "slow down".** One or two stores ran out of retries on most days, so most runs were only partly updated. Fix: a store that asked to slow down is read more slowly and later the next day, gets one more try after a pause at the end of the run, and after 3 such days in a row rests for 7 days, shown as resting, with its last good prices kept.
- **Half the stores missed on two days.** On 3 and 5 Dec, Shopify refused product pages for some stores, and two stores' product lists, from GitHub's shared machines. The monitor treated every refusal as the whole run's: it slowed every store down or stopped, and 53 to 58 of 117 stores kept the previous day's prices. Fix: a refusal now slows only the store that gave it; the US-dollar proof is kept for a week instead of read from a product page every day, so far fewer pages are read; a check that fails for one store holds that store only; and every surface shows which stores were not updated and since when.

## Delivery formats

CSV, Excel, Google Sheets or a database, plus history files (Parquet). This repository delivers CSV, Parquet and a dashboard.
