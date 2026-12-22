# For engineers

How the monitor is built, how to run it and why it is built this way.

## Architecture

One scheduled GitHub Actions workflow (`.github/workflows/daily.yml`) runs `python -m pricemon.run`: the stores are read in shards, one after another, and one job then checks and writes everything:

1. **Fetch** (`polite.py`, `fetch.py`): robots.txt per RFC 9309 (Protego), `/products.json` pages with `country=US`, then one product per store per day cross-checked against `/products/<handle>.js` and the page's JSON-LD. Per-store delay with jitter, one run-wide pace for Shopify's shared edge (`EdgeGuard`): a 429 makes only that store wait its `Retry-After` (a store's product-page check waits for the end of its shard), and only when 3 stores in a row refuse the same kind of request does the run pause and slow down; a challenge page stops a store and challenge pages on 4 stores halt the run; a 429 never halts it (INC-015); a 38-minute request budget keeps the job under 45 minutes. US-dollar proof memory (`currency.py`, `data/currency.json`): a store's product page is read when its proof is due (weekly, or at once on a new host or a mass price move, D-060). The same file keeps each store's latest `.js` cross-check: when today's `.js` answers 429, a match from the last 7 days stands in, only with a valid US-dollar proof and no change signal, and the store is not asked again that day (D-070). Per-store pace memory (`pace.py`, `data/pace.json`): a store that answered 429/503 is read slower and late in its shard the next day, gets one late retry after a cooldown, and rests for 7 days after 3 rate-limited runs in a row (D-056).
2. **Validate** (`models.py`, `normalize.py`, `guard.py`): Pydantic rows (integer cents, `compare_at >= price`, fixed availability values), then a batch guard: a store's own row drop, unit-error moves, rejects or non-USD page hold that store (its last good rows stay); drops, unit-error moves or unexplained mass changes across the stores that would publish, non-USD on 2 stores or holds on more than 20 % of them hold the run (D-062).
3. **History** (`history.py`, `changes.py`): an SCD2 merge in DuckDB; open versions are the committed snapshot, every change is an event in the committed change log, mirrored to immutable Parquet release files.
4. **Outputs** (`outputs.py`, `sheets.py`, `site.py`, `readme.py`, `visuals.py`): change log, `runs.jsonl`, `status.json` and shields.io badges, Google Sheet, static dashboard, and the README with its visuals, re-rendered after every run.

Full design: [docs/architecture.md](architecture.md).

## Data model

`price_history(store_id, product_id, variant_id, handle, product_title, variant_title, price_cents, compare_at_cents, available, valid_from, valid_to)`, keyed by `(store_id, variant_id, valid_from)`. A change in price, compare-at price or availability closes the open version and opens a new one; stores not fetched completely in a run carry their open versions over unchanged.

## Repository layout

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

## Run it locally

```bash
uv sync
uv run pytest
uv run python -m pricemon.site --data data --out site
uv run python -m pricemon.visuals --data data --out assets
uv run python -m pricemon.readme
```

The collector itself (`uv run python -m pricemon.run`) is meant for the scheduled runner; run it from your own machine only against stores you are allowed to collect, at the same pace.

## Tests and CI

The test suite (`uv run pytest`) covers a golden two-run SCD2 scenario, Shopify-shaped fixtures for every witness, guard thresholds, retry and robots rules, workflow structure. CI (`.github/workflows/ci.yml`) runs ruff, mypy (strict), pytest, gitleaks over the full history, pip-audit on the lockfile, and a commit-message policy check; `codeql.yml` analyses the code and the workflows.

## Key decisions

All in [docs/decisions.md](decisions.md); the ones that shape the system:

- [D-004](decisions.md#d-004---store-selection-and-drop-rules-2026-11-03-owner-rules): a store is dropped for any challenge, 429 retry or disallowed path in any recon run.
- [D-006](decisions.md#d-006---currency-proof-holds-the-run-2026-11-03-owner-rule): a non-USD currency proof holds that store, on 2 or more stores the whole run ([D-062](decisions.md#d-062---per-store-holds-2026-12-05-owner-request-f1-reliability)).
- [D-009](decisions.md#d-009---where-state-lives-2026-11-03): open versions in git, the history in the change log and the month-end snapshots ([D-047](decisions.md#d-047---the-history-mirror-on-github-releases-immutable-per-day-files-from-main-2026-11-28-owner)).
- [D-019](decisions.md#d-019---json-ld-is-a-soft-witness-for-prices-2026-11-04): JSON-LD is a soft price witness.
- [D-020](decisions.md#d-020---45-minute-run-on-one-runner-25-stores-2026-11-04-owner-decision): a 45-minute run on one runner, reached with a smaller store list, never by spreading requests over more IPs.

Store register with every dropped candidate and its evidence: [docs/sources.md](sources.md).
