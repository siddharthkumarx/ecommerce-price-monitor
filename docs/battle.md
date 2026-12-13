# The F1 weekly battle

Once a week F1's own collector code, the functions the daily run uses, reads 1,000+ real
Shopify stores of every difficulty level, in five tiers, only to find and fix bugs, so the
daily public monitor keeps running for a lifetime (D-081). It is a dry run: it never writes
the feed, `data/`, `runs.jsonl` or the site, never starts or changes the daily run, and the
daily list changes only through the trial lane and the bench of D-084. The aggregate results are in
[proof/](../proof/).

## The rules (never bent)

- A store is read once a week, a few requests, at the daily pace (concurrency 5, 4 s + 3 s
  jitter per store, 3 s + 1.5 s run-wide, `RunConfig`'s defaults), with robots.txt and every
  retry rule of the daily run. A 429, a challenge or a block is recorded as the store's
  result: never a retry storm (the daily run's own retries and one late pass only), never a
  proxy, never a faster pace, no CAPTCHA solving, no bypass.
- Only stores whose Terms of Service F1's own Terms pipeline (`pricemon.terms`, D-040,
  D-043, D-075) read as `no_ban`, each with the date of that reading; it is read again after
  90 days.
- Shards run in parallel, each on its own GitHub runner and so at one runner's pace (the
  daily run's shards stay sequential, D-020, D-033). Each job stays under 30 minutes.
- The real-data rule: every number in `proof/` comes from a committed run file with its
  date and Actions run; stores are counted by tier and category, never named.

## Public and private

| Where | What |
|---|---|
| private vault repository `steadydata-battles`, folder `f1/` | the store list (`stores.yml`: host, tier and why, category, the Terms result with its date, run and page, recorded features), the candidate pool (`candidates.yml`), survey results (`survey/<date>/`), every run's per-store results (`<date>/stores.jsonl`), its full metrics with every flagged store (`<date>/metrics.json`) and the collector's own per-store log (`<date>/logs/`) |
| this repository | `proof/`: per-run aggregates (`proof/runs/<run>.json`), the store list's counts per tier and category (`proof/stores.json`), `proof/README.md`, `proof/history.csv`, `proof/trend.svg` |

The workflow reads and writes the vault over SSH with the write deploy key in the Actions
secret `BATTLE_VAULT_KEY`. It fails closed: without the key every job says
`BATTLE_VAULT_KEY missing` and stops before its first store request, and nothing is
published. Job logs print counts only: the collector's per-store lines and tracebacks go to
the shard's private log, and so does an error that breaks the read (`vault.quiet`, D-085):
the job log names only its type. No job uploads an artifact; shards hand their files over through
the vault (`f1/staging/<run>/`). Before the publish job commits `proof/`,
`python -m pricemon.battle.leaks` checks that the battle's own files name no host at all and
that no host of the vault's list or pool appears in any public file (except the stores F1
itself made public as candidates, recon results or listed stores); a finding prints file
and line only and stops the commit. `tests/test_battle_leaks.py` runs the same check.

## The store list

`python -m pricemon.battle.storelist build` builds it from F1's committed evidence (recon,
Terms checks, the daily run reports); the survey (below) adds to it. Tiers, first match
wins, from recorded features only:

| Tier | Stores | Recognised by |
|---|---|---|
| T1 | small plain stores | the rest |
| T2 | big catalogs | 2,000 products or more (deep paging) |
| T3 | variants, sales and "was" prices | 3+ variants per product, recon's variant cap, or 30 %+ of variants on sale |
| T4 | other markets and currencies | the shop's country is not the US, or its currency (`/meta.json`) or its product page's is not US dollars |
| T5 | hard stores | answered 429 at our pace (recon, a daily run, the survey, the latest battle), a password or closed storefront, a headless front, `/products.json` switched off |

The goal is 1,000+ stores with at least 150 in each tier; `proof/README.md` shows how far
the list is (D-081 has the first count and why it is short).

## The survey

`python -m pricemon.battle.survey` (mode `survey` of the workflow) reads the candidates
that are due: no F1 Terms reading, or one older than 90 days. Per candidate, at the pace of
F1's checks (5 s + 3 s per store, 4 s + 2 s run-wide, a 429 pauses the run, 8 in a row halt
it, INC-004, INC-005): F1's Terms check (`recon.read_terms_only`: robots.txt, then the Terms
search of D-043); for a `no_ban` store only, F1's recon (`recon.recon_store`) for its tier
features. A candidate a shard's budget does not reach stays due for the next survey; so
does one whose recon the budget cut short (no tier, so not listed). A candidate that
blocked the survey, answered 429 or did not answer is recorded with that result and not
asked again for 90 days: a block is a result, never retried. Hosts the vault's other battle
folders recorded as protected (a bot defence), refusing (401, 402, 403, 429, a challenge,
unreachable), on another store platform or on none are left out of the survey. The
merge puts every `no_ban` store on the list with its date and tier, takes off a store read
`ban` or `none_found`, and moves a store the latest battle saw answer 429, closed or without
a catalog to T5.

## The read

`python -m pricemon.battle.runner --shard k/n` reads one shard of the list with the daily
run's own code: `run.fetch_all` (robots.txt, `/products.json` in pages of 250 up to 40, the
product `.js`, the product page for the US-dollar proof, the deferred check pass, the late
retry pass and the refused-runner rule), with empty memories: every store is read as on its
first day (no US-dollar proof, D-060; no slower pace, D-056). Then the process step's
per-store checks:
`normalize_products` and `check_batch`'s store holds (no earlier rows: a first read). The
run-wide holds are counted, not applied. Shards are planned on expected requests (robots.txt,
catalog pages from the product count, `.js`, page): about 150 per shard, so the daily run's
end-of-shard passes still fit in the 24-minute budget. Stores with 429 evidence are spread
over the shards first, so no shard holds many of them.

Per store the battle records the outcome, rows read, time, requests, retries and their
causes, the answers per request kind (no URL), the currency check, and its flags.

## Outcomes

First match wins (`pricemon.battle.outcomes`):

| Outcome | When |
|---|---|
| `crash` | an "unexpected error" in the collector or in validation, or an exception around them |
| `ok` | read and checked: the daily run would publish it |
| `wrong_currency` | read, then held by the guard: the product page showed another currency (D-006) |
| `held` | read, then held by a check: second source disagreed or missing, currency not proven, content screen, host outside config, robots.txt disallowing the second source, a validation or guard hold |
| `rate_limited` | 429 at our pace: retries out, a Retry-After too long, the second source refused, the runner refused |
| `blocked` | a challenge, captcha, 401 or 403 page, or the challenge breaker |
| `closed` | a password page, 402, or a storefront that does not answer (robots.txt unreachable, a redirect loop) |
| `no_products_json` | `/products.json` refused by robots.txt, missing, or not a catalog on page 1 |
| `parse_error` | a later catalog page answered 200 with something that is not a catalog |
| `partial` | the catalog read in part: a later page failed, more than 40 pages, or the budget ended in the store |
| `not_reached` | the shard's budget ended before the store's first request (not counted in rates) |

## Flags: the bugs the battle looks for

| Flag | Kind | When |
|---|---|---|
| `crash` | bug | the outcome above |
| `unclassified` | bug | a collector reason no outcome rule knows |
| `unfinished` | bug | a store still waiting for a deferred check after its shard |
| `published_non_usd` | bug | published while its page showed another currency |
| `currency_suspect` | review | published; the shop's own currency is not US dollars and the page's JSON-LD prices disagree with the catalog |
| `catalog_cut` | review | published with under half the products its survey counted |
| `empty_published` | review | published with no priced row |

Every flag is a store in the vault's `metrics.json`. The fix loop: each crash or wrong
decision gets a root-cause fix in the collector, a fixture built from the recorded features
(never a third-party page body), a test, and an INC line in `docs/incidents.md` when it could
hit the daily run; then the battle runs again and both runs stay in `proof/`.

## Metrics and proof

`python -m pricemon.battle.metrics` merges the shards: counts per outcome, tier and
category, the ok and crash shares of the stores reached with 95 % Wilson score intervals,
flags by kind and tier, requests, rows, time per store (median, 95th percentile, maximum),
the shards that reported and the Actions minutes (`pricemon.battle.actions`). The public file
holds no host, store id or reason. A run that reaches under 70 % of the listed stores is held:
nothing public is written, and its shard files stay in the vault's staging folder. `python -m pricemon.battle.proof` writes `proof/README.md`,
`proof/history.csv` and `proof/trend.svg` from those files and `proof/stores.json` only; a
test fails when the committed folder differs from what it writes. The picture sits on the
canvas (#F3F8F7) with a white card; its animation stops under `prefers-reduced-motion` and
its resting state is the final frame.

## Fixtures and the dry run

`tests/fixtures/battle/stores.yml` holds fixture stores, each a spec of recorded features
(a product count, variants, a share on sale, a currency, how robots.txt, the catalog, the
`.js` and the page answer), named by the evidence it models; `pricemon.battle.fakeshop`
answers for them like a Shopify storefront (generated products, hosts under `.example`).

```bash
uv run python -m pricemon.battle.runner --fixtures tests/fixtures/battle/stores.yml --out work/battle-dry-run
```

reads them with the same code and virtual time, and writes the same files as a shard.

## Automation

`.github/workflows/battle.yml`: every Saturday at 20:23 UTC (far from the daily 06:17 slot,
its late scheduled fallback and the watchdog), by hand (`workflow_dispatch`, mode `battle` or
`survey`), and, until the file is on `main`, by a push that changes
`checks/battle-request.yml` on an `f1-battle-*` branch.

1. `plan`: the key, the vault, the shards (counts only).
2. `read`: the shards in parallel (at most 20 at once), each pushing its files to the vault.
3. `publish`: Actions minutes, the merge, the vault push (first: if it fails nothing public
   is written), `proof/`, the leak check, the commit of `proof/` to the branch.

### Setting the key (owner)

1. Make a key pair for the vault: `ssh-keygen -t ed25519 -N "" -f battle-vault -C f1-battle`.
2. In `steadydata-battles`, Settings, Deploy keys: add `battle-vault.pub`, "Allow write
   access".
3. In this repository, Settings, Secrets and variables, Actions: add the secret
   `BATTLE_VAULT_KEY` with the content of `battle-vault` (the private key). Delete both files.
4. Run the `battle` workflow by hand, mode `survey`, until the candidates are surveyed, then
   mode `battle` (or wait for Saturday).

### Runs

The table of runs is in [proof/README.md](../proof/README.md), written from the run files.

### Fix loop

| Fix | Run before | Run after |
|---|---|---|
| INC-017: a converted US-dollar page whose prices differ from the catalog proves nothing; the store is held | [battle-2026-12-10](../proof/runs/battle-2026-12-10.json): ok 192 of 269 (71.4 %, 65.7 % to 76.4 %), 2 `currency_suspect` flags | [battle-2026-12-10-r2](../proof/runs/battle-2026-12-10-r2.json): ok 193 of 269 (71.7 %, 66.1 % to 76.8 %), the 2 stores held as `wrong_currency`, no flag |

The battle's own tooling, fixed from the same day's surveys and runs (D-081): a recon cut
short no longer drops a `no_ban` store; blocks are recorded, not asked again; vault pushes
are spread; a second survey or run the same day keeps the first one's private results.
Removed: the second copy of the virtual clock (`tests/fakes.py` imports the battle's).
