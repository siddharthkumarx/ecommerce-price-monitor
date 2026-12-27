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
- **Health and quarantine (D-053, D-073).** Every listed store has a state after each
  run: healthy, slow, stale (not published in the last 3 runs), resting, or
  quarantined (not published for 14 days). A quarantined store is read once a week on
  its own weekday, is still listed as not updated, and never makes a run partial; a
  clean read makes it healthy again. Entering stale or quarantine is named once in
  the alert; entering quarantine opens one `quarantine` issue that proposes
  retirement and a replacement. Nothing is retired automatically; since D-084 a store
  not published on 2 runs in a row for a reason of its own is benched (below).
- **New stores in groups (D-076, D-080).** `config/store-start.yml` can give listed
  stores a first-read date; a store is not listed before it. A large addition enters in
  groups of about 20, a day or more apart: the D-068 batch, 19 stores on 10 Dec and 21
  on 11 Dec 2026, 154 stores in all (no 7-green-run gate since D-080).
- **Lifetime-working stores only (D-080).** A store chosen for the public list works at
  our pace: no 429, retry or crawl-delay slower than our pace in its recon, Terms read
  where possible. A listed store that keeps answering 429 at our pace is retired, not
  read faster or through a proxy (`takeya`, `darc-sport`, 9 Dec 2026).
- **A group's first day (D-080).** A run on the day a group starts that reads under
  95 % of its stores that are not resting or quarantined rests that group for 7 days
  from the next run ("resting (new store group)"), and says so in the run record
  (`group_first_day`), a note and the alert. No retry storm on new stores.
- **The claim rule (D-080).** No public text says "150+" (or any rounded store count
  above the last one claimed) until 3 runs in a row each read at least 95 % of the
  listed stores. Counts shown come from the feed and the run record.

## How the stores are read

- One run a day at 06:17 UTC, started by the owner's own cron (D-035) with the
  scheduled run and the watchdog as fallbacks; never more than one run a day.
- Sequential shards, one per 40 stores (D-093), one after another (D-033): only one runner
  sends requests at a time. Parallel shards stay ruled out (D-020); so do proxies, a
  faster pace and more witness requests.
- Every job stays under 45 minutes; no new store request after 38 minutes (D-020).
- Per shop: robots.txt respected, a delay with jitter between requests, retries only
  on 429, 5xx and network errors with `Retry-After` honoured. Run-wide: one shared
  pace across all shards of a run.
- **Signed requests (D-096).** With the repository secret `STEADYDATA_WBA_PRIVATE_KEY`
  the daily run signs the requests to one fixed half of the stores as SteadyDataBot (Web Bot
  Auth), to see whether signed requests meet fewer 429s; the other half, or every store
  without a key that can be used, is read unsigned. A
  signature changes no pace, no retry and no stop. A robots.txt rule for `SteadyDataBot`
  or for `ecommerce-price-monitor` counts either way; the longer Crawl-delay wins.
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
  reads as normal. The alert names the shard.
- **One store's surprise is one store's (D-078).** A catalog value of an unexpected
  shape is rejected as a row; any other error while reading or validating one store
  fails that store alone ("unexpected error: ..."), the others publish, and the alert
  names it.
- **One list, one record per run (D-078).** Every shard and the process step list the
  stores of the run's own start date. A run already recorded as ok, partial or held
  is not processed again; a run that crashes before its record is written leaves the
  data as it was.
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
- One product per store is checked against a second source every run (`.js`, D-010);
  when the store answers 429 to that check, a match from the last 7 days stands in
  (D-070).
  A sampled product missing from the storefront (404) moves the check to the next
  product of the day's order, at most 3 (INC-013). Deferred checks are retried in up
  to 2 rounds at the end of the shard (INC-014, D-063).
- **The "was" price is compared too (D-078).** The `.js` check also compares the "was"
  price of every shared option with the catalog's and records the differences. A
  difference blocks the store like a price difference: it is not published that day and
  is listed as "second source disagreed" (owner, 9 Dec 2026; the switch-on rule of D-079,
  met by the 15 published runs of 9 to 23 Dec 2026 with no difference in 2,262 checks,
  and switched on with INC-035).
- **`.js` memory (D-070).** When a store's `.js` answers 429, its exact `.js` match of
  the last 7 days stands in, named with its date, and the store is not asked again
  that day. Only with a valid US-dollar proof and no change signal; a mismatch
  replaces the match; no recent match, no publish.
- **Per-store minimum gap (D-071).** `config/store-pace.yml` names stores read with a
  longer gap between requests. Slower only, never faster. Empty since 9 Dec 2026
  (darc-sport, 75 s, retired, D-080).
- **US-dollar proof (D-060).** Each store's product page proves US dollars once a
  week (its own weekday), and at once on a change signal (another host, most matched
  prices moved together) or a page that showed another currency; the proof is kept
  in `data/currency.json` for 7 days. No valid proof, no publish (D-006).

## What is published

- Git: `data/latest/snapshot.csv` (open versions), `data/changes/` (every change
  event; with the snapshots, the history), `data/runs.jsonl` (one slim line per run) with each run's
  per-store reports in `data/runs/YYYY/<run_id>.json` (D-066; request detail dropped
  after 60 days; the run alerts when `runs.jsonl` reaches 30 MB), `data/status.json`,
  badges and `data/public/feed.json` (fields only added, never removed or renamed;
  never over 25,000 bytes, one number for the limit and the budget: the oldest daily
  rows leave first and the run raises the alert; the retired list shows the newest 20,
  the resting list the 20 that have rested longest, each with its count; a feed not
  written raises the alert, D-065, D-079).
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
  visuals, re-rendered by every run. The README's "biggest moves" leave out a price
  move of more than 5 times or under a fifth (a placeholder price) and say how many;
  the data keeps it (D-079).
- **One name (D-079).** "SteadyData Price Monitor", home https://steadydata.co/live-data/,
  in the page title, the web manifest, the feed, the cards and `CITATION.cff`
  (`pricemon.NAME`, `pricemon.HOME`). Pictures show no store count that goes stale.
- **Holds (D-062, D-067).** A check about one store holds that store only: it keeps
  its last good rows and the others publish. A store is held when its row count
  moves by more than 20 % either way (from 20 rows) or when under half of the smaller
  catalog's variant ids match the last good ones (another shop at the address, or a
  rebuilt catalog). A held run publishes nothing (D-006): run-wide checks, non-USD
  pages on 2 or more stores, or store holds on more than 20 % of the stores read.
  Only these are accepted by repeating in the next run: a rows drop of a store or
  the run, with the same count (within 10 %), a store's rows rise when it is backed
  (the same new variant ids read again and a new product matched by the second source
  with dollars proven, D-084), and an identity hold with the same new catalog; noted
  in the run record (D-056, D-067, D-084).
  Any other hold repeats until its cause is fixed (D-041).
- **Stores not updated are said (D-061).** `runs.jsonl`, `status.json`, `feed.json`,
  the `stores-updated` badge and the dashboard say which stores were not published
  today and when their live prices were read (`last_ok_at`); an alert is raised when
  fewer than 90 % of the stores were published.
- **Owner signals (D-074).** The Sunday run comments the weekly owner check on the
  `weekly-check` issue. The alert names the on-time trigger missing 2 slots in a row
  and history-mirror files missing after 3 days. From 14 days before the on-time
  token expires (`config/trigger.yml`), one `token-expiry` issue is open.
- **Terms upkeep (D-075).** `config/terms-read.yml` dates each listed store's latest
  Terms reading; a store is due again after 90 days (counted in the weekly check).
  The re-read is a terms check started by hand (D-051); a store read differently
  opens one `terms-change` issue for the owner (as D-055).
- **Every field is described (D-078).** `pricemon.dictionary` describes every column
  and field under `data/`; the README and the dataset card render it, and a test
  fails on a field a run writes that it does not name. A store's own text (a product
  name, an option name, a handle) is shown as text on every page: escaped on the
  README and the dashboard, percent-encoded in links.
- **Public numbers from real fields (D-065).** No surface says a run "recorded" the
  whole live table: it says how many prices are live, how many the run read itself
  and from how many stores, and how many were kept from earlier runs. The README
  sample comes only from stores the run published. A due run is "complete" when its
  run published at least 90 % of the stores, else "in part"; both are shown apart.

## The weekly battle (D-081)

- Once a week F1's own collector code reads the battle store list (1,000+ Shopify stores in
  five tiers is the goal; 160 on 9 Dec 2026) in dry run, only to find bugs: no feed, no
  `data/`, no `runs.jsonl`. Saturday 20:23 UTC or by hand (`battle.yml`), shards in
  parallel on their own runners at the daily pace, each job under 30 minutes.
- Only stores read `no_ban` by F1's Terms pipeline, each with its date. A 429 or a block is
  a result: no retry storm, no proxy, no faster pace.
- Per-store data only in the private vault (`f1/`, deploy key `BATTLE_VAULT_KEY`; without it
  nothing is read or published); the public repository gets `proof/` (aggregates), and the
  leak check stops a public file that names a battle store. Method: `docs/battle.md`.

## The daily list keeps itself clean (D-084)

- **Trial before joining.** A store joins the public daily list only after 5 clean
  trial reads in a row (`pricemon.trial`, `trial.yml`): the daily run's own read path in
  dry run, at the daily pace, once a day after the public run is over, on its own job.
  Clean: read and checked, no 429, 401 or 403, no retry, no deferred second source, no
  hold (a redirect to another host is one), dollars proven that day, the `.js` matched.
  At most 20 stores on trial. The trial list and its results live only in the private
  vault (`f1/trial/`); the public repository shows counts, and a name from the run it
  joins.
- **Bench and swap** (`pricemon.lineup`, the daily workflow's `lineup` job). A listed
  store not published on the last 2 runs for a reason of its own (a 429, a block, a
  move, a hold not cleared, dollars not proven, a rest, a quarantine) leaves the list at
  the next run, its rows closed and its history kept, and goes back to the trial; a
  graduate of its category, else the most reliable one, takes its place the same run.
  Graduates also fill free places up to 160 stores (the buffer of D-086: 158 to 160
  listed, so 150 or more publish on a day 2 or 3 stores miss). Run-wide incidents never
  bench anyone. Under 150 stores with no graduate ready, the run's alert says so.
  `data/lineup.json` holds the joined and benched stores and the journal; the runs write
  it, except a join or a retirement made by hand under an owner's order (D-086), which
  is journaled there with its evidence.
- **Uncertain stores leave (D-086).** A listed store that, in the last 14 runs, had a
  429, a block, a hold, a move or redirect, a currency doubt or a miss of its own is
  retired by hand (`python -m pricemon.uncertain` lists them; a run-wide incident counts
  for no store), not after the two misses of the bench. A store joins straight away only
  when it read clean (no 429, retry or block) in both reads of a weekly battle and F1's
  own records show no rate limit or block for it; every other store comes through the
  trial.
- The restrictions do not change: Terms `no_ban` or `none_found` only (a trial
  graduate: `no_ban` read within 30 days), robots.txt always obeyed, no proxy, no faster
  pace, a 429 recorded and never hammered.

## Live checks

- Described in `checks/request.yml`, started by hand only (`workflow_dispatch`,
  D-051); pushing the file starts nothing. One checks run at a time (INC-010).
- Results are committed evidence in `checks/results/<id>/`.
- `check: signed` (D-096) reads a few listed stores once unsigned and once signed, no
  retry, and keeps status codes and counts only.

## Not built (owner)

Capped product subsets, parallel shards beyond the current sequential ones,
proxies, a faster pace, more witness requests, more than one run a day, a database,
a server, per-product JSON files.
