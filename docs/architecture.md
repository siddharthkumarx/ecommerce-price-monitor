# Architecture

One scheduled GitHub Actions job fetches every monitored store politely,
validates and normalises the rows, merges them into an SCD2 price history with
DuckDB, derives the day's changes and publishes small files to git, the monthly
history to a Parquet release asset, an optional Google Sheet and a static
dashboard.

```
config/stores.yml ──► fetch ──► validate ──► batch guard ──► normalize ──► history (SCD2)
                        │                        │                            │
                 witnesses + currency     hold a store or run?           changes
                                                 │                            │
                                           keep last good          outputs: snapshot CSV,
                                                                  change log, runs.jsonl,
                                                                  status + badges, Parquet,
                                                                  Google Sheet, site/
```

## Modules (`src/pricemon/`)

| module | role |
|---|---|
| `polite.py` | `StoreSession` (robots, per-store pacing, retry rules, block detection) and `EdgeGuard` (run-wide pacing, 429s per store and request class in the daily run, circuit breaker on challenge pages). Every request to a shop goes through it. |
| `witness.py` | Parsers for the three witnesses: `/products.json`, `/products/<handle>.js`, JSON-LD offers; `price_to_cents`. |
| `screen.py` | Excluded-category content screen. |
| `recon.py`, `terms.py`, `sources.py`, `checks.py` | Recon (with the Terms of Service field), the site register and `config/stores.yml`, the live-checks runner. |
| `stores.py` | Loads `config/stores.yml` into `Store` objects (with `terms`) and its `retired` list; per-store minimum gaps from `config/store-pace.yml` (D-071); category titles. |
| `display.py` | How a store is named and linked on public surfaces: listed stores by name, retired stores labelled (D-046). |
| `fetch.py` | Per store: robots, all `/products.json` pages, a daily `.js` sample, the product page when the currency proof is due. Returns raw catalog rows plus a `StoreFetch` report. |
| `currency.py` | The US-dollar proof memory `data/currency.json`: when each store's proof is due (weekly slot, 7-day validity, change signals) and its update after a run (D-060); the same file keeps each store's latest `.js` cross-check (`js_checks`, D-070). |
| `models.py` | Pydantic `VariantRow` (the validation rules). `StoreFetch` lives in `fetch.py`, `ChangeEvent` in `changes.py`. |
| `guard.py` | The batch guard (row validation itself is the Pydantic model). |
| `normalize.py` | Raw Shopify JSON to `VariantRow` (integer cents, UTC, fixed availability values). |
| `history.py` | DuckDB SCD2 merge, snapshot CSV. |
| `releases.py` | The history mirror on GitHub Releases: immutable per-day event files and month-end snapshots (D-047). |
| `dataset.py` | The monthly dataset release for Hugging Face and Kaggle: every month's change events, the month-end snapshot, the stores, a data dictionary and both cards, built from committed data (D-059). |
| `retire.py` | Retire a store (with `--hide-name` for a Terms ban), or withdraw one by hand (D-044, D-049). |
| `changes.py` | Change events between the previous and new open versions. |
| `health.py` | Store health states after each run (healthy, slow, stale, resting, quarantined) from the run log; quarantined stores are read on their weekday only (D-073). |
| `owner.py` | Owner signals: the weekly owner check, the on-time token warning, the trigger-missed rule (D-074). |
| `termsread.py` | Terms reading dates (`config/terms-read.yml`), the 90-day due list and its check request, changed readings after a check (D-075). |
| `outputs.py` | Change log, `runs.jsonl`, `status.json`, shields.io badge files, snapshot aggregates (DuckDB). The run log and the status are written to a temporary file and renamed (D-078). |
| `dictionary.py` | The data dictionary: every column and field of the files under `data/`, rendered into the README and the dataset card and tested against the committed files (D-078). |
| `afterrun.py` | The check after the daily run (D-090): compares `status.json`, the public feed and the monitor's own pages, says GREEN, YELLOW, RED or NOT DUE; standard library only, reads no store |
| `face.py` | Part of that check (`--face`, D-094): opens every page of steadydata.co, the three dashboards and siddharthkumar.com, and says what a visitor would meet: dead, empty, zero or old |
| `schedule.py` | The cron slots of `daily.yml` and `watchdog.yml` as data (tests keep them equal), the gate that decides every daily trigger (on-time dispatch with `slot`, late schedule events, the watchdog; INC-007, INC-009), and the on-time / late / missed slot accounting. |
| `feed.py` | The public feed `data/public/feed.json` (`steadydata.feed/v1`), rewritten atomically after every ok or partial run. |
| `alert.py` | Whether a run needs an alert, and the alert text. |
| `report.py` | Facts about the latest real run (sample rows, changes, quality counts) for the README, visuals and dataset card. |
| `readme.py` | Renders `README.md` and `data/README.md` from `templates/` (D-022). |
| `visuals.py` | Generates `assets/hero.svg`, `pipeline.svg`, `maintenance-loop.svg` (D-022). |
| `sheets.py` | Google Sheet publish with `GOOGLE_SA_JSON` (skips cleanly without it). |
| `site.py` | Static dashboard build into `site/`, with schema.org `Dataset` and `SoftwareSourceCode` as JSON-LD (D-078). |
| `run.py` | The daily pipeline entry point and exit codes. A run already recorded is not processed again; a run that crashes before its record is written puts the snapshot, the day's change log and the memories back (D-078). |

## Fetch and witnesses

For each store in `config/stores.yml`, sequentially within the store and paced
run-wide by `EdgeGuard`:

1. `GET /robots.txt` (plain). Paths used: `/products.json`, `/products/<handle>.js`,
   `/products/<handle>`. A disallowed path stops that store for the run. A store
   served from a host other than its configured `host` (a redirect) is not read
   ("not read: host outside config", D-067).
2. `GET /products.json?limit=250&page=N&country=US` for N = 1, 2, ... until a page
   returns fewer than 250 products. This witness gives **all rows**.
3. Sample cross-check: `SAMPLE_PER_STORE` products (1, D-010) chosen by a stable
   hash of `(run date, store id, product id)`, so the sample rotates daily and is
   reproducible. For each: `GET /products/<handle>.js?country=US` (integer cents;
   price and availability must match `/products.json` for every shared variant)
   and, when the store's currency proof is due (step 5), `GET /products/<handle>?country=US`
   (JSON-LD offers: `priceCurrency`, `price`, `availability`;
   `Shopify.currency.active`). The `.js` "was" price is compared too and its
   differences recorded per check (`js_compare_at_diffs`), without blocking (D-078; it
   blocks after 7 runs of the count, by the switch-on rule of D-079). A sampled product whose `.js` answers 404/410 is not
   on the storefront: the next product of the same order is tried, at most
   `WITNESS_TRIES` (INC-013). A witness 429 defers that store's check to the end of
   the shard (`run._witness_pass`: up to 2 rounds after 180 s and 360 s, 2 tries a
   request; INC-014, D-063); the store's catalog is kept meanwhile. With a valid
   currency proof and no change signal, a `.js` 429 is not deferred when the store's
   latest `.js` check (`data/currency.json`, `js_checks`) matched within 7 days: that
   match stands in (`StoreFetch.js_memory`, its date), no page is asked that day, and
   the run record counts it (`js_memory`, D-070). A 429 waits for
   that store only; 3 stores in a row refusing the same request class slow that
   class for the runner (`EdgeGuard.class_wide`). Only 5 different stores in a row
   refusing their catalog (robots.txt answering does not count as a catalog success;
   stores slowed by the pace memory do not count) stop the shard: the runner was
   refused (`EdgeGuard.runner_refused`, D-064); its unread stores are not blamed and
   the next shard reads as normal.
4. **Content screen:** the catalog is screened for excluded categories; a hit not
   reviewed in `config/screen-review.yml` stops the store (`excluded`) and alerts.
5. **Currency proof (D-060):** a product page must show USD (JSON-LD
   `priceCurrency`, or `Shopify.currency` when the theme has no JSON-LD offer).
   The proof is kept per store in `data/currency.json` for 7 days; the page is read
   on the store's weekly slot, when the proof is missing or older than 7 days, after
   a page in another currency, or on a change signal (robots.txt answered from
   another host; 50 % or more of at least 10 matched variants changed price at once).
   Any other currency observed means the presentment changed (geo, Markets
   config): **that store is held**, and 2 or more such stores hold the run. A store
   with no valid proof publishes nothing: `held` when the page shows no currency,
   failed when the page could not be read.
6. A witness mismatch (`.js` or JSON-LD price differs from `/products.json`) marks
   the store `mismatch`; mismatched stores do not update history in that run.

Only parsed fields are kept in memory; raw bodies are never written to disk. A
catalog is input from outside: a value of an unexpected shape is rejected as a row,
and any other error while reading or validating one store fails that store only
("unexpected error: `<type>` at `<file>:<line>`"), so no store can stop a shard or
the run (D-078).

## Validation and batch guard

`VariantRow` (Pydantic, strict):

- `price_cents > 0`
- `compare_at_cents` is `None` or `>= price_cents`. A Shopify `compare_at_price`
  below the price is a stale merchant value: normalize sets it to `None` and
  counts it (`compare_at_ignored`), so the rule holds without losing the row.
- `availability` in the fixed list `("in_stock", "out_of_stock")`. JSON-LD
  availability URIs map through a fixed table; an unknown value fails validation.
- ids are positive integers; `observed_at` is timezone-aware UTC.

Rows failing validation are rejected and counted per store. The **batch guard**
compares the run with the last good run and **holds** it when:

- the run-wide row count falls by more than 20 %, or one store's rows fall or rise
  by more than 20 % (minimum 20 rows before; D-067, a fall over 50 % before);
- under half of the smaller catalog's variant ids match between the store's last
  good catalog and this run's (`identity:<id>`, D-067): another shop at the address
  or a rebuilt catalog; a store that only shrank or grew keeps its ids;
- more than 5 % of matched variants run-wide (at least 200), or more than 20 % in
  one store (at least 10), move by a suspicious factor (new price below 0.2x or above 5x
  the old price), which points at a unit or parsing error rather than a sale;
- more than 90 % of all matched variants (at least 200) change price with no
  compare-at price on either side (a sale explains itself, D-017); a variant on sale
  before and after whose compare-at price moved with its price is not explained by its
  sale (D-092);
- the currency proof fails (above) or validation rejects more than 2 % of rows.

**Per-store holds (D-062).** A hold about one store (`currency:<id>`,
`rejects:<id>`, `rows_drop:<id>`, `rows_rise:<id>`, `identity:<id>`,
`suspicious:<id>`) holds that store only: it
gets status `held`, keeps its last good rows and is listed in `guard.held_stores`;
the other stores publish and the run is `partial`. The run-wide checks look at the
stores that would publish: a run-wide check (`rows_drop:run`, `suspicious:run`,
`mass_change:run`), non-USD pages on 2 or more stores (`currency:run`), or store
holds on more than 20 % of the stores read, at least 3 (`store_holds:run`).

**A run-wide check holds the stores it points to (D-087).** Those are the stores
whose own figures fail it: their own rows drop, suspicious share or unexplained share
over the run-wide limit; for `currency:run` the stores showing non-USD pages and the
stores whose dollars this run did not prove; for `store_holds:run` the held stores.
They keep their last good rows like a store hold (`guard.contained`); the stores that
passed every check publish and the run is `partial`. The stores that publish pass
every run-wide check themselves, at the same limits. Only a proven run-wide fault
holds the whole run (`guard.faults`): one run-wide check pointing to more than half of
the stores read (for `currency:run`, more than half showing non-USD pages), or more
than half of the stores read held by any check together.

A held run writes `runs.jsonl`, `status.json` and the public feed (status `held`,
reasons, `held_label`, `held_run`) but does not touch the snapshot, change log,
history or Sheet: the last good data stays live, and the dashboard and the feed show
it labelled "Held for a check · last good data <date> · next run <time>", never an
empty day (D-087). A slot run that ended held, crashed or with under 150 stores
published for a run-wide transient cause is run once more about 90 minutes later
(`retry.yml`, D-087, started by the end of the run, D-102; also after a run that left
no record or that the watchdog started, and not after a later run that published enough,
D-104). If the same rows-drop hold, of a store or of the run, repeats in the
next run with the same lower count (within 10 %, D-056) the condition is treated as
real and accepted (recorded as `accepted_after_repeat` and a plain note such as
"pebblebee: catalog shrank from 61 to 11" in `runs.jsonl`), so a genuine catalog
cut does not hold the monitor forever, while a one-off drop is held every time.
A store's rows rise is accepted only when it is backed (D-084): the 25 lowest new
variant ids kept in the first hold are all read again in the next run, and that run's
daily `.js` check (which puts a new product first in a rising store's order) matched a
new product with dollars proven; recorded as `rows_rise_confirmed`. An
identity hold when the next run reads the same new catalog: at least half of the 25
lowest variant ids kept in the hold (`ids_sample`, D-067). Only these holds are
accepted this way (D-041): a currency, suspicious-price, reject or mass-change hold
repeats until its cause is fixed.

## History (SCD2 in DuckDB)

One row per version of a variant's observable state:

| column | type | note |
|---|---|---|
| `store_id` | VARCHAR | from `config/stores.yml` |
| `product_id`, `variant_id` | BIGINT | Shopify ids |
| `handle`, `product_title`, `variant_title` | VARCHAR | for display and links |
| `price_cents`, `compare_at_cents` | BIGINT | integer cents, USD |
| `available` | BOOLEAN | |
| `valid_from` | TIMESTAMPTZ | run start (UTC) when this version was first seen |
| `valid_to` | TIMESTAMPTZ | run start when it was replaced or the variant disappeared; `NULL` = current |

Key: `(store_id, variant_id, valid_from)`. Tracked attributes (a change opens a
new version): `price_cents`, `compare_at_cents`, `available`. Title changes are
updated in place on the open version (not a price event).

State between runs is the **open versions**, committed as
`data/latest/snapshot.csv` (sorted, no per-run timestamps, so git diffs only show
real changes). Each run loads it into DuckDB, merges the new observations
(stores that failed or mismatched keep their open versions unchanged), and
writes:

- the new snapshot CSV and the run's change events (`data/changes/YYYY/YYYY-MM-DD.csv`).

The change log holds every event: an option seen for the first time or no longer
listed, a price move, a sale starting or ending, a stock flip. It is not the whole
history on its own (grade review of 9 Dec 2026, G-07): a change of only the "was"
price that starts or ends no sale opens a new version with no event, and a `new`
event carries no stock state. The snapshot, and each month-end snapshot in the
Releases, hold both; an event for the first and a stock column for the second are
the owner's decision. After the data
commit, a run on `main` mirrors it to GitHub Releases (`pricemon.releases`, D-047):
release `history-YYYY-MM` gets `events-YYYY-MM-DD.parquet` for every day that is over
and `snapshot-YYYY-MM.parquet` (the committed snapshot at the end of the month, read
from git history) for every month that is over. A file is uploaded once and never
replaced or deleted, so a run that failed after its upload cannot leave the mirror
ahead of git, and a failed upload is repaired by the next run.

Once a month, `.github/workflows/dataset.yml` builds a dataset release from the same
committed data (`pricemon.dataset`, D-059) and uploads it to Hugging Face and Kaggle,
only from `main` and only while the secrets `HF_TOKEN` and `KAGGLE_KEY` exist
(`docs/dataset-publishing.md`).

## Changes

Derived from the SCD2 merge (old open version vs new observation):

| event | rule |
|---|---|
| `new` | variant id not in the previous open versions (store fetched completely) |
| `removed` | previous open variant missing from a complete fetch of its store |
| `price_up` / `price_down` | `price_cents` rose / fell |
| `discount_start` / `discount_end` | discounted means `compare_at_cents > price_cents`; transition either way |
| `out_of_stock` / `back_in_stock` | `available` true to false / false to true |

One observation can raise several events (a sale is usually `price_down` +
`discount_start`). Events carry old and new values and the percentage change.

## Outputs

| output | where | size control |
|---|---|---|
| latest snapshot | `data/latest/snapshot.csv` | only open versions |
| daily change log | `data/changes/YYYY/YYYY-MM-DD.csv` (runs of a day append) | events only |
| run log | `data/runs.jsonl`, one slim JSON line per run (status, counts, stores not updated, published store ids, holds, `summary`, `run_log` size); each run's per-store reports and reject examples in `data/runs/YYYY/<run_id>.json` (D-066) | lines about 2 to 20 KB at 300 stores; request detail dropped from detail files after 60 days; alert at 30 MB |
| public feed | `data/public/feed.json` (`steadydata.feed/v1`, fields only added) | at most 25,000 bytes: oldest daily rows dropped to fit (`daily_rows_dropped`) with an alert, newest 20 retired stores, the 20 longest-resting stores; `feed_written` in the run record, alert when not written (D-065, D-079) |
| status | `data/status.json` and `data/badges/*.json` (shields.io endpoint schema: days running, last run, on time, missed runs, rows today, stores updated; D-061) | small |
| history | the change log and the snapshot in git; release `history-YYYY-MM`: `events-YYYY-MM-DD.parquet`, `snapshot-YYYY-MM.parquet` | written once, from `main` only (D-047) |
| Google Sheet | tabs `changes_30d`, `runs` (no `latest` tab, D-048) | only if `GOOGLE_SA_JSON` and `GOOGLE_SHEET_ID` are set |
| dashboard | `site/` (static, Pages after publish) | built from `data/` |

A CI test fails if any tracked file is 50 MB or larger; the daily run itself records
the size of `runs.jsonl` and alerts at 30 MB (D-066). A run log line written before
D-066 is split into its slim line and detail file by the next run (`migrate_runs`).

Public numbers (D-065) come from the run record: `rows_published` (live rows the run
read itself) and `rows_carried` (live rows kept for the stores it did not update), the
`published` store ids, and per slot `delivered_complete` (a good run published at
least 90 % of the stores) and `partial`.

"Missed runs": scheduled slots (from the cron expressions) since the first run
with no `runs.jsonl` entry of status `ok`/`partial` within 3 hours after the slot.

## Workflows

| workflow | trigger | notes |
|---|---|---|
| `ci.yml` | every push | commit-message check, ruff, mypy, pytest with a coverage floor, gitleaks, pip-audit, file-size check |
| `codeql.yml` | every push; weekly | CodeQL static analysis of the Python code and the workflow files (D-078) |
| `checks.yml` | `workflow_dispatch` only (D-051) | live checks; commits `checks/results/<id>/` |
| `daily.yml` | `17 6 * * *` (the Black Friday extra runs ended on 27 Nov 2026, D-031); `workflow_dispatch` | job `timeout-minutes: 45` (D-020), no request after 38 minutes, a `pages` job that deploys `site/` when `vars.PAGES_ENABLED` is `true` (D-026), `concurrency: daily` (no cancel), commits `data/`, uploads Parquet, publishes Sheet, builds `site/`. A run that needs the owner opens or updates a GitHub issue labelled `run-alert`; the job ends red (GitHub's failure email) only when nothing was published (crashed, held, unfinished, data commit or feed failed), and a run that published with an alert, such as a partial run, ends green with a warning (D-088). A `site` job then starts steadydata.co's `refresh.yml` once after a run that published, with `SITE_DISPATCH_TOKEN` (FX-1213-02). A `slot` gate job skips a scheduled run whose slot is already filled (D-027) and runs an on-time dispatch (`slot` time, or `auto` from the owner's own cron) once per slot (D-028, D-030). |
| `watchdog.yml` | `47 8 * * *`, `47 16 * * *`; `workflow_dispatch` | if no ok, partial or held run started since the latest daily slot and none is queued or running: starts `daily.yml`, opens or updates a `run-alert` issue, fails (INC-007, D-027) |
| `afterrun.yml` | the end of `daily`; `11 0 * * *`, `53 7 * * *`, `37 12 * * *`; `workflow_dispatch` | judges the day an hour after the slot: the run, the feed, the dashboard and steadydata.co (`pricemon.afterrun`, D-090). Something wrong opens or updates one issue labelled `after-run`, GREEN closes it, RED ends the job red; a page of ours that refuses this machine (HTTP 403, 429) is looked at from a second one before anything is said (D-100); then it starts the owner's daily mail and waits for its end when `vars.DAILY_MAIL_REPO` names its repository |

Scheduled workflows run on the default branch, `main`. GitHub can start a slot
hours late or drop it (INC-006, INC-007); the watchdog covers both. `afterrun.yml` does not
depend on that: it starts when the daily run ends.

## Exit codes of `python -m pricemon.run`

`0` ok, `2` partial (some stores failed, history updated for the rest), `3` held,
`1` crashed. The workflow commits outputs for every code and alerts on 0 and 2
when fewer than 90 % of the stores were published, a store was held, 2 or more
stores started a rest (D-061, D-062), a store failed on an unexpected error (D-078) or
the feed had to leave out daily rows to stay within 25,000 bytes (D-079), and always
on 1 and 3. Every store not
published is listed with `last_ok_at`, when its live prices were read.
