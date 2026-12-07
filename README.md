<p align="center"><picture><source media="(prefers-reduced-motion: reduce)" srcset="assets/hero-still.svg"><img src="assets/hero.svg" width="100%" alt="Competitor prices change every day. Each day one run is due to read 117 US online stores and record every price. 63,746 prices live; 58,037 of them read by the run of 7 December 2026 from 116 of 117 stores, 5,709 kept from earlier runs."></picture></p>

# Shopify price monitor

**Every price, sale and stock change from 117 US online stores, checked every day and delivered as a clean spreadsheet.**

[![Last run](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/siddharthkumarx/ecommerce-price-monitor/main/data/badges/last-run.json)](https://github.com/siddharthkumarx/ecommerce-price-monitor/actions/workflows/daily.yml)
[![Days running](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/siddharthkumarx/ecommerce-price-monitor/main/data/badges/days-running.json)](https://github.com/siddharthkumarx/ecommerce-price-monitor/blob/main/data/runs.jsonl)
[![On time](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/siddharthkumarx/ecommerce-price-monitor/main/data/badges/on-time-runs.json)](https://github.com/siddharthkumarx/ecommerce-price-monitor/blob/main/data/status.json)
[![Missed runs](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/siddharthkumarx/ecommerce-price-monitor/main/data/badges/missed-runs.json)](https://github.com/siddharthkumarx/ecommerce-price-monitor/blob/main/data/status.json)
[![Rows today](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/siddharthkumarx/ecommerce-price-monitor/main/data/badges/rows-today.json)](https://github.com/siddharthkumarx/ecommerce-price-monitor/blob/main/data/latest/snapshot.csv)
[![Tests](https://img.shields.io/github/actions/workflow/status/siddharthkumarx/ecommerce-price-monitor/ci.yml?branch=main&label=tests)](https://github.com/siddharthkumarx/ecommerce-price-monitor/actions/workflows/ci.yml)
[![Code license](https://img.shields.io/badge/code-PolyForm%20Noncommercial%201.0.0-0B7468)](LICENSE)
[![Data license](https://img.shields.io/badge/data-CC%20BY--NC%204.0-0B7468)](data/LICENSE)

**[Live dashboard](https://siddharthkumar.com/ecommerce-price-monitor/)** · **[Download the data](https://github.com/siddharthkumarx/ecommerce-price-monitor/releases)**

## What you get

One row per product option (size, colour) per store, with today's price, the "was" price when it is on sale, and whether it is in stock. A sample from the run of 7 December 2026:

| Store | Product | Price | Was | In stock |
|---|---|---:|---:|:---:|
| Altec Lansing | [Altec Lansing NanoBuds ANC Headphones (Pearl White)](https://www.alteclansing.com/products/nanobuds-anc) | $34.99 | $69.99 | yes |
| Big Agnes | [Fly Creek HV 1 Carbon Footprint](https://www.bigagnes.com/products/fly-creek-hv-1-carbon-footprint) | $35.00 | $70.00 | yes |
| Dagne Dover | [Dakota Backpack in Onyx Air Mesh, Large](https://www.dagnedover.com/products/dakota-backpack-large-onyx-air-mesh) | $125.00 | $250.00 | yes |
| Foamnasium | [Blocksy Mini Clearance (Timeless Classic / Enhanced Marigold)](https://foamnasium.com/products/blocksy-mini-clearance) | $74.50 | $149.00 | yes |
| Gamma Sports | [Ergonomic Micro-Shear Cutter (Right Hand)](https://gammasports.com/products/mxehc) | $14.88 | $29.99 | yes |

The full table has 63,746 rows (58,037 read by the run of 7 December 2026, 5,709 kept from earlier runs for the stores it did not update): [CSV](https://github.com/siddharthkumarx/ecommerce-price-monitor/blob/main/data/latest/snapshot.csv) · [daily history](https://github.com/siddharthkumarx/ecommerce-price-monitor/releases) · [dashboard](https://siddharthkumar.com/ecommerce-price-monitor/).

### What changed today

In the run of 7 December 2026: 90 price drops, 80 price rises, 50 sales started, 62 sales ended, 170 items sold out, 6 items back in stock, 134 new product options, 30 product options removed. The biggest moves:

| Store | Product | What changed | Before | Now |
|---|---|---|---:|---:|
| Prodigal | [Las Perlitas Chiroso (2.5 kilograms / Upcoming Roast)](https://getprodigal.com/products/las-perlitas-chiroso) | Price up (+714.8%) | $27.00 | $220.00 |
| Prodigal | [Las Perlitas Chiroso (1 kilogram / Upcoming Roast)](https://getprodigal.com/products/las-perlitas-chiroso) | Price up (+270.4%) | $27.00 | $100.00 |
| HyperX | [OMEN 1000W Power Supply - ATX 3.1 Fully Modular 80 Plus Gold (Black)](https://hyperx.com/products/omen-1000w-power-supply-atx-3-1-fully-modular-80-plus-gold) | Price up, Sale ended (+130.8%) | $129.99 | $299.99 |
| HyperX | [HyperX Alloy Origins 65 – Mechanical Gaming Keyboard (Black / US Layout / HyperX Red - Linear)](https://hyperx.com/products/hyperx-alloy-origins-65) | Price up, Sale ended (+130.0%) | $49.99 | $114.99 |
| HyperX | [OMEN 360mm aRGB Liquid Cooler - Black (Black)](https://hyperx.com/products/omen-360mm-argb-liquid-cooler-black) | Price up, Sale ended (+127.3%) | $109.99 | $249.99 |
| HyperX | [OMEN 27 inch QHD 180Hz Gaming Monitor - OMEN 27q G2 (Black)](https://hyperx.com/products/omen-27-inch-qhd-180hz-gaming-monitor-omen-27q-g2) | Price up, Sale ended (+126.7%) | $149.99 | $339.99 |
| HyperX | [OMEN 27 inch FHD 180Hz Gaming Monitor - OMEN 27 G2 (Black)](https://hyperx.com/products/omen-27-inch-fhd-180hz-gaming-monitor-omen-27-g2) | Price up, Sale ended (+115.4%) | $129.99 | $279.99 |
| HyperX | [OMEN Modular 120mm Fan - Triple Pack Black (Black)](https://hyperx.com/products/omen-modular-120mm-fan-triple-pack-black) | Price up, Sale ended (+100.0%) | $64.99 | $129.99 |

Every change is in the [daily change log](https://github.com/siddharthkumarx/ecommerce-price-monitor/tree/main/data/changes).

## Stores in the monitor

117 US online stores in 10 categories, each due to be read once a day. The run of 7 December 2026 updated 116 of 117. Resting after repeated rate limits: Darc Sport (not read until 12 Dec 2026); its last good prices stay live.

| Category | Stores | |
|---|---:|---|
| Audio | 10 | 64 Audio, Altec Lansing, Audeze, Cleer Audio, Crosley, Grado Labs, HyperX, Puro Sound Labs, Sundown Audio, Tivoli Audio |
| Apparel | 8 | Dagne Dover, Jambys, Lady White Co., Linksoul, Pair of Thieves, Richer Poorer, Sunski, Thinx |
| Beauty | 12 | Beauty Bakerie, Beautyblender, Camille Rose, Danessa Myricks Beauty, Half Magic, Innersense Organic Beauty, Jeffree Star Cosmetics, Juvia's Place, Milani Cosmetics, Scotch Porter, Sigma Beauty, Tula Skincare |
| Home & kitchen | 11 | Albany Park, Field Company, GIR, Gravity Blanket, Keap, Klean Kanteen, NEST New York, Onsen, Schoolhouse, Sheets & Giggles, Takeya |
| Outdoor | 10 | Aer, Barebones Living, Big Agnes, Cabeau, Hyperlite Mountain Gear, Pa'lante Packs, Paravel, Timbuk2, Tortuga, Tower Paddle Boards |
| Coffee & tea | 12 | AeroPress, Dogwood Coffee, Elixr Coffee, Four Barrel Coffee, Heine Brothers' Coffee, Kettl, Madcap Coffee, Numi Organic Tea, Pique, Prodigal, Sweet Bloom Coffee, Verve Coffee Roasters |
| Fitness | 15 | American Barbell, Assault Fitness, Darc Sport, Elevate Jump Ropes, Gamma Sports, Get RX'd, Hyperwear, JOOLA, OOFOS, Paddletek, Peak Pilates, Saris, SPIbelt, Stamina Products, Vatic Pro |
| Pet | 10 | Boxiecat, Earthbath, Exotic Nutrition, Jones Natural Chews, Mighty Paw, Modkat, P.L.A.Y. Pet Lifestyle and You, Pawstruck, Pupford, The Honest Kitchen |
| Tech accessories | 13 | Azio, Bandolier, BodyGuardz, Incipio, Juuk Design, Pebblebee, PolarPro, Rain Design, Sabrent, Scosche, Tom Bihn, VIVO, Workrite Ergonomics |
| Toys & kids | 16 | Angel Dear, Baby Brezza, Clixo, Foamnasium, GroVia, HABA USA, Little Partners, Maple Landmark, Mockingbird, Nanit, Newton Baby, Nugget, Snuggle Me Organic, Sphero, Ubbi, WildBird |

JLab (retired on 27 Nov 2026) is no longer read; its history stays in the data. Store #5 (retired on 28 Nov 2026) is no longer read; its history stays in the data. Store #88 (retired on 28 Nov 2026) is no longer read; its history stays in the data. Store #264 (retired on 28 Nov 2026) is no longer read; its history stays in the data. Store #130 (retired on 28 Nov 2026) is no longer read; its history stays in the data. Store #151 (retired on 28 Nov 2026) is no longer read; its history stays in the data. Store #155 (retired on 28 Nov 2026) is no longer read; its history stays in the data. Store #158 (retired on 28 Nov 2026) is no longer read; its history stays in the data. Store #163 (retired on 28 Nov 2026) is no longer read; its history stays in the data. Store #175 (retired on 28 Nov 2026) is no longer read; its history stays in the data. Store #192 (retired on 28 Nov 2026) is no longer read; its history stays in the data. Store #197 (retired on 28 Nov 2026) is no longer read; its history stays in the data. Store #288 (retired on 28 Nov 2026) is no longer read; its history stays in the data. Store #305 (retired on 28 Nov 2026) is no longer read; its history stays in the data.

## Why you can trust this data

- **Checked against a second source.** Every run reads each store's full product list, then checks one product from every store against a second source on the same store. When a store refuses that check for the day, its last exact match from the past 7 days stands in; a store without one is not published that day. Latest run: 116 of 116 checked products matched exactly.
- **Real US prices.** Every request asks for US prices, and each store must show US dollars on one of its product pages at least once a week, and again at once when the store moves to another address or most of its prices change together. A store without such a proof from the last 7 days is held: its last good prices stay. Latest run: 17 stores showed US dollars on their page, 99 more used a proof from the last 7 days.
- **Doubtful data is held back, not guessed.** A row that breaks a rule (for example a sale price above the normal price) is set aside, a store whose catalog suddenly changes (another shop at its address, or more than a fifth of its products gone or added) is held until the next run reads the same catalog again, and a run that looks wrong as a whole is held: yesterday's good data stays live until a clean run replaces it. Latest run: 0 rows set aside, 1,248 free gifts and samples left out on purpose, not held.
- **Nothing silently missing.** A store that could not be read, or that a check held, keeps its last good prices and is marked as not updated with the day those prices were read, so you always know how fresh each row is; fewer than 90 % of stores updated raises an alert. A store that keeps asking us to slow down (rate limits in 3 runs in a row) rests for 7 days: it is not read, keeps its last good prices, is shown as resting and is read again after the rest. Latest run: 116 of 117 stores updated; 1 resting (rate-limited).
- **Collected politely.** One store page every few seconds, each store's robots.txt respected; a store that asks us to slow down waits as long as it asks, and the whole run slows down when several stores ask at once. Latest run: 405 page requests in 26.5 minutes, and no store blocked us.

## How it works

<p align="center"><picture><source media="(prefers-reduced-motion: reduce)" srcset="assets/pipeline-still.svg"><img src="assets/pipeline.svg" width="100%" alt="Five steps: read public store catalogs, collect politely once a day, check every price against a second source, keep the full history, deliver CSV, a monthly data file, a Google Sheet and a dashboard."></picture></p>

1. **Collect.** Once a day, a scheduled job reads the public product catalog of each store, slowly and with each store's robots.txt respected.
2. **Check.** Each price is checked for obvious errors (above zero, sale price below the "was" price), and one product per store is compared with a second source.
3. **Store.** Every change is kept with the time it happened, so you can see what any product cost on any day.
4. **Deliver.** The latest prices as CSV, a daily change log, a monthly history file, an optional Google Sheet and a [live dashboard](https://siddharthkumar.com/ecommerce-price-monitor/).

<p align="center"><img src="assets/dashboard.png" width="100%" alt="The live dashboard: stores tracked, prices live, share in stock and on sale, recent changes and run history."></p>

## What broke and how I fixed it

<p align="center"><picture><source media="(prefers-reduced-motion: reduce)" srcset="assets/maintenance-loop-still.svg"><img src="assets/maintenance-loop.svg" width="100%" alt="Example timeline of daily runs. One real incident: Shopify asked the whole run to slow down; the fix pauses every store together. Due daily runs delivered complete so far: 31 of 40, 8 more in part."></picture></p>

Real problems from building this monitor, with the fix for each. The full write-ups are in [docs/incidents.md](docs/incidents.md).

- **Too fast for a shared host.** Each store was read slowly, but all these stores run on Shopify's servers, and together the requests were too fast. Fix: one pace for the whole run, plus an automatic stop if several stores push back at once.
- **Free gifts looked like errors.** Free samples have a price of zero, and the checks treated them as broken data and held a whole run. Fix: free items are now left out on purpose and counted separately.
- **"Slow down" was obeyed by one store only.** When Shopify asked us to wait a minute, only that store waited while the others carried on. Fix: when Shopify asks, every store pauses together, and the pace eases back only after a run of clean answers.
- **Testing hit Shopify's rate limit.** Fix: the run stops politely instead of retrying, the store list was trimmed, and test runs are rationed.
- **A few stores kept saying "slow down".** One or two stores ran out of retries on most days, so most runs were only partly updated. Fix: a store that asked to slow down is read more slowly and later the next day, gets one more try after a pause at the end of the run, and after 3 such days in a row rests for 7 days, shown as resting, with its last good prices kept.
- **Half the stores missed on two days.** On 3 and 5 Dec, Shopify refused product pages for some stores, and two stores' product lists, from GitHub's shared machines. The monitor treated every refusal as the whole run's: it slowed every store down or stopped, and 53 to 58 of 117 stores kept the previous day's prices. Fix: a refusal now slows only the store that gave it; the US-dollar proof is kept for a week instead of read from a product page every day, so far fewer pages are read; a check that fails for one store holds that store only; and every surface shows which stores were not updated and since when.

## Who uses data like this

- **Store owners and pricing managers:** see the day a competitor starts a sale, how deep it goes, and when it ends, without checking sites by hand.
- **Brand and category managers:** follow price levels, sale depth and stock across a whole category, store by store.
- **Analysts:** a clean daily history of prices and stock for trend reports, such as how deep Black Friday discounts go by category.

## Want this for your own stores?

SteadyData builds and runs monitors like this one for any set of online stores or websites.

- **Free sample first:** 20-50 real rows from your target sites before you pay anything.
- **Fixed price:** a fixed monthly fee for a running monitor, or a one-time price for a single collection.
- **Data on schedule:** daily or weekly, delivered as CSV, Excel, Google Sheets or a database.

**[Get a free sample](https://steadydata.co/contact/)** · [hello@steadydata.co](mailto:hello@steadydata.co)

## FAQ

**How fresh is the data?**
Every store is due to be read once a day (a store resting after repeated rate limits is read again after 7 days); the run is due at 06:17 UTC (early morning US time). Each row shows when its current price was first seen, and the [last run badge](https://github.com/siddharthkumarx/ecommerce-price-monitor/actions/workflows/daily.yml) shows the time of the latest run. 31 of 40 due runs so far were delivered complete (at least 90 % of the stores updated), and 8 more only in part (the stores not updated kept their last good prices). Since the on-time trigger took over from GitHub's scheduler, 22 of 22 started on time (within 2 hours). Before 22 Nov 2026, GitHub started the scheduled run 7-10 h late; every day was still delivered (INC-009).

**What happens when a site changes?**
The checks notice it: a run that looks wrong is held and I get an alert, while the last good data stays live. I fix the collector, usually the same day, and the next run fills the gap.

**Which formats can I get?**
CSV, Excel, Google Sheets or a database, plus history files (Parquet) if you want them. This repository delivers CSV, Parquet and a dashboard.

**Can you track my competitors' sites?**
Yes, if the information is public, such as prices, sales and stock on product pages. I check each site first and tell you what can be collected and how often, before any work starts.

**Is it legal and polite?**
It reads only public pages, follows each site's robots.txt, goes slowly, stops when a site asks, and collects no personal data. Site owners can ask for removal at any time (see [Data use and compliance](#data-use-and-compliance)).

**How does pricing work?**
After the free sample, you get a quote: a fixed monthly price for a running monitor, or a one-time price for a single collection. No hourly billing.

## Data dictionary

The latest prices, [`data/latest/snapshot.csv`](https://github.com/siddharthkumarx/ecommerce-price-monitor/blob/main/data/latest/snapshot.csv), one row per product option. Examples are from the run of 7 December 2026.

| Field | Type | Meaning | Example |
|---|---|---|---|
| `store_id` | text | Store, as listed in `config/stores.yml` | `altec-lansing` |
| `product_id` | integer | The store's product id | `8213590180122` |
| `variant_id` | integer | The store's id for this option (size, colour); unique per store | `44871770636570` |
| `handle` | text | Product address: `https://<store>/products/<handle>` | `nanobuds-anc` |
| `product_title` | text | Product name as shown by the store | `Altec Lansing NanoBuds ANC Headphones` |
| `variant_title` | text | Option name (`Default Title` when there is only one) | `Pearl White` |
| `price_cents` | integer | Current price in US cents | `3499` |
| `compare_at_cents` | integer or empty | "Was" price in US cents when on sale, else empty | `6999` |
| `available` | true/false | In stock | `true` |
| `valid_from` | UTC time | When this price and stock state was first seen | `2026-11-27T18:49:09Z` |

The daily change log, [`data/changes/YYYY/YYYY-MM-DD.csv`](https://github.com/siddharthkumarx/ecommerce-price-monitor/tree/main/data/changes), one row per change:

| Field | Type | Meaning | Example |
|---|---|---|---|
| `observed_at` | UTC time | Run that saw the change | `2026-12-07T06:17:09Z` |
| `store_id` | text | Store | `altec-lansing` |
| `variant_id` | integer | Product option | `44889274843418` |
| `product_title` | text | Product name | `Altec Lansing SoundRover 75 Party Speaker` |
| `event` | text | One of: `price_down`, `price_up`, `discount_start`, `discount_end`, `out_of_stock`, `back_in_stock`, `new`, `removed` | `price_down` |
| `old_price_cents` | integer or empty | Price before, US cents | `16999` |
| `new_price_cents` | integer or empty | Price after, US cents | `9999` |
| `old_compare_at_cents` | integer or empty | "Was" price before | `(empty)` |
| `new_compare_at_cents` | integer or empty | "Was" price after | `16999` |
| `price_change_pct` | number or empty | Price change in percent, for price events | `-41.2` |

The history in the [releases](https://github.com/siddharthkumarx/ecommerce-price-monitor/releases), one release per month: `events-YYYY-MM-DD.parquet` holds every change event of that day (the change-log fields above) and `snapshot-YYYY-MM.parquet` every open row at the end of the month (the snapshot fields above). Each file is written once, after its day or month is over, and never replaced.

<details>
<summary><strong>For engineers</strong></summary>

### Architecture

One scheduled GitHub Actions job (`.github/workflows/daily.yml`) runs `python -m pricemon.run`:

1. **Fetch** (`polite.py`, `fetch.py`): robots.txt per RFC 9309 (Protego), `/products.json` pages with `country=US`, then one product per store per day cross-checked against `/products/<handle>.js` and the page's JSON-LD. Per-store delay with jitter, one run-wide pace for Shopify's shared edge (`EdgeGuard`): a 429 makes only that store wait its `Retry-After` (a store's product-page check waits for the end of its shard), and only when 3 stores in a row refuse the same kind of request does the run pause and slow down; a challenge page stops a store and challenge pages on 4 stores halt the run; a 429 never halts it (INC-015); a 38-minute request budget keeps the job under 45 minutes. US-dollar proof memory (`currency.py`, `data/currency.json`): a store's product page is read when its proof is due (weekly, or at once on a new host or a mass price move, D-060). The same file keeps each store's latest `.js` cross-check: when today's `.js` answers 429, a match from the last 7 days stands in, only with a valid US-dollar proof and no change signal, and the store is not asked again that day (D-070). Per-store pace memory (`pace.py`, `data/pace.json`): a store that answered 429/503 is read slower and late in its shard the next day, gets one late retry after a cooldown, and rests for 7 days after 3 rate-limited runs in a row (D-056).
2. **Validate** (`models.py`, `normalize.py`, `guard.py`): Pydantic rows (integer cents, `compare_at >= price`, fixed availability values), then a batch guard: a store's own row drop, unit-error moves, rejects or non-USD page hold that store (its last good rows stay); drops, unit-error moves or unexplained mass changes across the stores that would publish, non-USD on 2 stores or holds on more than 20 % of them hold the run (D-062).
3. **History** (`history.py`, `changes.py`): an SCD2 merge in DuckDB; open versions are the committed snapshot, every change is an event in the committed change log, mirrored to immutable Parquet release files.
4. **Outputs** (`outputs.py`, `sheets.py`, `site.py`, `readme.py`, `visuals.py`): change log, `runs.jsonl`, `status.json` and shields.io badges, Google Sheet, static dashboard, and this README with its visuals, re-rendered after every run.

Full design: [docs/architecture.md](docs/architecture.md).

### Data model

`price_history(store_id, product_id, variant_id, handle, product_title, variant_title, price_cents, compare_at_cents, available, valid_from, valid_to)`, keyed by `(store_id, variant_id, valid_from)`. A change in price, compare-at price or availability closes the open version and opens a new one; stores not fetched completely in a run carry their open versions over unchanged.

### Repository layout

```
src/pricemon/   pipeline modules (polite, fetch, normalize, guard, history, changes, outputs, ...)
config/         stores.yml (generated from recon evidence), screen-review.yml, public.yml
checks/         live-check requests and their committed results (recon, dry runs)
data/           outputs committed by every run: snapshot, change logs, run log, badges
templates/      README and dataset-card templates
assets/         visuals (generated) and icons
docs/           architecture, decisions, incidents, sources, build progress
tests/          pytest with golden fixtures
```

### Run it locally

```bash
uv sync
uv run pytest
uv run python -m pricemon.site --data data --out site
uv run python -m pricemon.visuals --data data --out assets
uv run python -m pricemon.readme
```

The collector itself (`uv run python -m pricemon.run`) is meant for the scheduled runner; run it from your own machine only against stores you are allowed to collect, at the same pace.

### Tests and CI

The test suite (`uv run pytest`) covers a golden two-run SCD2 scenario, Shopify-shaped fixtures for every witness, guard thresholds, retry and robots rules, workflow structure. CI (`.github/workflows/ci.yml`) runs ruff, mypy (strict), pytest, gitleaks over the full history, pip-audit on the lockfile, and a commit-message policy check.

### Key decisions

All in [docs/decisions.md](docs/decisions.md); the ones that shape the system:

- [D-004](docs/decisions.md#d-004---store-selection-and-drop-rules-2026-11-03-owner-rules): a store is dropped for any challenge, 429 retry or disallowed path in any recon run.
- [D-006](docs/decisions.md#d-006---currency-proof-holds-the-run-2026-11-03-owner-rule): a non-USD currency proof holds that store, on 2 or more stores the whole run ([D-062](docs/decisions.md#d-062---per-store-holds-2026-12-05-owner-request-f1-reliability)).
- [D-009](docs/decisions.md#d-009---where-state-lives-2026-11-03): open versions in git, full history in the change log ([D-047](docs/decisions.md#d-047---the-history-mirror-on-github-releases-immutable-per-day-files-from-main-2026-11-28-owner)).
- [D-019](docs/decisions.md#d-019---json-ld-is-a-soft-witness-for-prices-2026-11-04): JSON-LD is a soft price witness.
- [D-020](docs/decisions.md#d-020---45-minute-run-on-one-runner-25-stores-2026-11-04-owner-decision): a 45-minute run on one runner, reached with a smaller store list, never by spreading requests over more IPs.

Store register with every dropped candidate and its evidence: [docs/sources.md](docs/sources.md).

</details>

## Data use and compliance

- Only public product pages and public catalog feeds are read; nothing behind a login.
- robots.txt is respected, requests are slow and spaced, and a store that asks us to wait or stop is obeyed.
- No personal data is collected.
- No product images or descriptions are stored or republished: only prices, sale prices, stock and product names.
- Store owners can opt out: email [hello@steadydata.co](mailto:hello@steadydata.co) and the store is removed within 24 hours.

## License

The code is under the [PolyForm Noncommercial License 1.0.0](LICENSE). Everything under `data/` is a compilation of public facts (prices and stock) shared under [CC BY-NC 4.0](data/LICENSE): free to use with attribution, not for commercial use; store and product names belong to their owners. Earlier commits were MIT (code) and CC BY 4.0 (data): see [LICENSE-HISTORY.md](LICENSE-HISTORY.md) and the [dataset card](data/README.md). For commercial use, contact [hello@steadydata.co](mailto:hello@steadydata.co).

Built and maintained by Siddharth Kumar, founder of SteadyData · [steadydata.co](https://steadydata.co) · [siddharthkumar.com](https://siddharthkumar.com)
