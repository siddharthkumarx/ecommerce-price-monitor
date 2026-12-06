# Current rules

The rules the monitor follows today, in one place (D-054). `decisions.md` stays the
history of how each rule came about; where a decision there and this page differ,
this page is current. It replaces the overlapping parts of D-020, D-031, D-033, D-034
and D-036.

## Which stores

- US Shopify stores read through their public `/products.json`, in 10 categories,
  at most 25 per category (`MAX_STORES`, `MIN_PER_CATEGORY` in `sources.py`).
  Stores on other platforms are only listed (`docs/other-platforms.md`).
- A candidate enters only through recon evidence (`checks/results/`), regenerated
  into `config/stores.yml` by `python -m pricemon.sources --stores-yml --out ...`
  (`docs/maintainers.md`). A store listed now keeps its place over a new one.
- **Drop rules (D-004).** A run with a 429, a challenge or a block drops a store. A
  store dropped for 429s may be checked again once, at least 24 hours later, at the
  normal recon pace; a 429 in that retry keeps it out for good (D-052).
- **Content (D-039).** A store is excluded when it really sells adult, tobacco/vape,
  alcohol, cannabis/CBD or weapons products; reviewed false positives are listed by
  exact title in `config/screen-review.yml`.
- **Terms (D-040, D-043, D-045).** Recon and the Terms check read the store's Terms
  (`/policies/terms-of-service`, then the usual `/pages/` handles). The classifier
  fails closed: a page that names robots, scrapers, crawling, data mining or
  automated access anywhere is `ban`, unless that sentence clearly permits it; a
  sentence forbidding commercial reuse is `ban` too. Only `no_ban` and `none_found`
  stores are listed (D-036); `none_found` means no page of the search could be read,
  and such a store is shown by name. An owner reading of one store's Terms can
  replace the classifier's value for that reading (`config/terms-review.yml`, D-055).
- **Hard check (D-042).** `load_stores` refuses a store without a terms value or with
  `ban`; the run fails before any request.

## How a store leaves

- Only by being retired (D-044, D-049): `python -m pricemon.retire --id <id> --reason
  "<why>"`, then the store list is regenerated. The next run closes its open rows
  without change events; its history stays; every surface shows "retired on
  <date>".
- A store whose Terms turn out to ban robots is retired with `--hide-name`: it gets a
  number ("Store #309"), and the committed data is rewritten once, keyed by the
  number, without its name, host or product handles.
- A run whose snapshot holds a store that is neither listed nor retired stops with
  an error. `--withdraw` takes a store out of the committed data by hand; past run
  totals are never rewritten.
- A store quarantined 14 days in a row is retired with the reason; a replacement is
  proposed in a GitHub issue and goes live only with the owner's approval (D-053; no
  quarantine exists yet, it comes with F1-SCALE).

## How the stores are read

- One run a day at 06:17 UTC, started by the owner's own cron (D-035) with the
  scheduled run and the watchdog as fallbacks; never more than one run a day.
- Sequential shards, one per 60 stores, one after another (D-033): only one runner
  sends requests at a time. Parallel shards stay ruled out (D-020); so do proxies, a
  faster pace and more witness requests.
- Every job stays under 45 minutes; no new store request after 38 minutes (D-020).
- Per shop: robots.txt respected, a delay with jitter between requests, retries only
  on 429, 5xx and network errors with `Retry-After` honoured. Run-wide: one shared
  pace across all shards of a run.
- **A 429 is one store's answer (D-063, INC-015).** In the daily run a 429 makes only
  that store wait; a product-page 429 defers only that store's check to the end of
  the shard. Only 3 different stores in a row refusing the same request class
  (catalog or product pages) slow that class for the runner (INC-004). No 429 halts
  the run: it halts only on its time budget or the breaker, which counts challenge
  pages only. Recon and checks keep the run-wide 429 rules (INC-004, INC-005, D-058).
- **A refused runner stops its shard (D-064).** 5 different stores in a row
  answering 429 to their catalog (robots.txt answering is not a catalog success;
  stores slowed by the pace memory do not count) mean the runner was refused: the
  shard stops at once, its unread stores are "not read: the runner was refused", no
  store is blamed (no slower pace, no rest), and the next shard (a new runner)
  reads as normal. The alert names the shard. A shard refused the second source
  (`.js`) for at least 3 stores and more than half of the stores whose catalog it
  read is a refused runner too (INC-017): those stores are not blamed either.
- **One retry runner (D-073).** After the last shard a fresh runner gives each store
  of a refused shard ONE more try in the same run, at the same pace: a store the
  refused shard never read is read whole; a store whose `.js` check was refused has
  that check tried again on its kept catalog. One retry per store per run, never a
  third runner, never a proxy, never a faster pace. Refused again, the store is
  "not updated" with its `last_ok_at`, as before (unless the `.js` memory stands in).
- **The configured host only (D-067).** A store served from any other host (a
  robots.txt redirect, even to `www.`) is not read: "not read: host outside config";
  the alert names it and the owner changes `host` in `config/stores.yml` after a look.
- **Pace memory (D-056).** A store that answered 429/503 starts the next run at twice
  its delay (at most 32 s) and late in its shard; 3 clean runs restore the normal
  pace. One late retry pass per shard reads a store that failed only with 429/503
  once more, after 120 s, inside the budget.
- **Resting (D-056).** Rate-limited failures in 3 runs in a row rest a store for 7
  days: not read, last good prices kept, shown and counted as resting everywhere. A
  run is partial only when a non-resting store fails.
- One product per store is checked against a second source every run (`.js`, D-010).
  A sampled product missing from the storefront (404) moves the check to the next
  product of the day's order, at most 3 (INC-013). Deferred checks are retried in up
  to 2 rounds at the end of the shard (INC-014, D-063).
- **`.js` memory (D-070, D-074), only after the retry.** `data/currency.json` keeps
  each store's latest `.js` check (a mismatch replaces a match). When a store's `.js`
  check was refused on its shard's runner and again on the retry runner, its exact
  `.js` match of the last 7 days stands in, shown with its date, only when today's
  catalog passed every check and its US-dollar proof is valid with no change signal.
  Never on the store's first runner. A store published on the memory has no check of
  its own that day, so the memory ends 7 days after the last real match.
- **Per-store minimum gap (D-071).** `config/store-pace.yml` can name stores read with
  a longer gap between requests. Slower only, never faster. None is named since
  darc-sport was retired (D-076).
- **US-dollar proof (D-060).** Each store's product page proves US dollars once a
  week (its own weekday), and at once on a change signal (another host, most matched
  prices moved together) or a page that showed another currency; the proof is kept
  in `data/currency.json` for 7 days. No valid proof, no publish (D-006).

## What is published

- Git: `data/latest/snapshot.csv` (open versions), `data/changes/` (every change
  event: the full history), `data/runs.jsonl` (one slim line per run) with each run's
  per-store reports in `data/runs/YYYY/<run_id>.json` (D-066; request detail dropped
  after 60 days; the run alerts when `runs.jsonl` reaches 30 MB), `data/status.json`,
  badges and `data/public/feed.json` (fields only added, never removed or renamed;
  never over 30,000 bytes: the oldest daily rows leave first, the retired list shows
  the newest 20; a feed not written raises the alert, D-065).
- GitHub Releases (D-047): release `history-YYYY-MM` with `events-YYYY-MM-DD.parquet`
  and `snapshot-YYYY-MM.parquet`, built from committed data, uploaded from `main`
  only, once, never replaced or deleted.
- Hugging Face and Kaggle (D-059): one release a month, on the 1st, up to the end of
  the month before, built from committed data by `.github/workflows/dataset.yml` and
  uploaded from `main` only while the secrets `HF_TOKEN` and `KAGGLE_KEY` exist. Same
  columns and licence (CC BY-NC 4.0) as `data/`; stores neither listed nor retired are
  left out.
- Google Sheet (optional): tabs `changes_30d` and `runs` (D-048).
- The dashboard on Pages, deployed from `main` only (INC-011); the README and its
  visuals, re-rendered by every run.
- **Holds (D-062, D-067).** A check about one store holds that store only: it keeps
  its last good rows and the others publish. A store is held when its row count
  moves by more than 20 % either way (from 20 rows) or when under half of the smaller
  catalog's variant ids match the last good ones (another shop at the address, or a
  rebuilt catalog). A held run publishes nothing (D-006): run-wide checks, non-USD
  pages on 2 or more stores, or store holds on more than 20 % of the stores read.
  Only these are accepted by repeating in the next run: a rows drop of a store or
  the run, or a store's rows rise, with the same count (within 10 %), and an
  identity hold with the same new catalog; noted in the run record (D-056, D-067).
  Any other hold repeats until its cause is fixed (D-041).
- **Stores not updated are said (D-061).** `runs.jsonl`, `status.json`, `feed.json`,
  the `stores-updated` badge and the dashboard say which stores were not published
  today and when their live prices were read (`last_ok_at`); an alert is raised when
  fewer than 90 % of the stores were published. The floor stays 90 % until the 157
  stores are stable, then 95 % (D-075).
- **The `.js` memory is said (D-074).** `runs.jsonl` (`js_memory`), `status.json`,
  `feed.json` (`last_run.js_memory`: stores, rows and match dates), the README, the
  dashboard and the alert say which stores and rows were published on an earlier
  `.js` match and its date; the retry runner's counts are in `retry_runner`.
- **Public numbers from real fields (D-065).** No surface says a run "recorded" the
  whole live table: it says how many prices are live, how many the run read itself
  and from how many stores, and how many were kept from earlier runs. The README
  sample comes only from stores the run published. A due run is "complete" when its
  run published at least 90 % of the stores, else "in part"; both are shown apart.

## Live checks

- Described in `checks/request.yml`, started by hand only (`workflow_dispatch`,
  D-051); pushing the file starts nothing. One checks run at a time (INC-010).
- Results are committed evidence in `checks/results/<id>/`.

## Not built (owner)

Capped product subsets, parallel shards beyond the current sequential ones,
proxies, a faster pace, more witness requests, more than one run a day, a database,
a server, per-product JSON files.
