# Decisions

Numbered, newest last. Each: decision, why, consequences. Change a decision by
adding a new entry that supersedes it, not by editing history. The rules in force
today are on one page, [`rules.md`](rules.md) (D-054); this log is their history.

## D-001 - Stack, versions and licenses (2026-11-03)

Python 3.12 managed with uv 0.11.32 (`uv.lock` committed, CI uses
`uv sync --locked`). Versions checked on PyPI / npm / GitHub on 2026-11-03:

| package | version | license | use |
|---|---|---|---|
| httpx | 0.28.1 | BSD-3-Clause | HTTP client (async) |
| protego | 0.7.0 | BSD-3-Clause | robots.txt per RFC 9309 (wildcards, `$`, longest match) |
| pydantic | 2.14.2 | MIT | row and run models, validation |
| duckdb | 2.0.0 | MIT | SCD2 merge, CSV/Parquet IO |
| pyarrow | 26.0.1 | Apache-2.0 | Parquet schema and writing |
| gspread | 6.2.1 | MIT | Google Sheet publish |
| google-auth | 2.62.1 | Apache-2.0 | service-account credentials for gspread |
| PyYAML | 6.0.3 | MIT | config and check requests |
| Jinja2 | 3.1.6 | BSD-3-Clause | README and dataset-card templates |
| Markdown | 3.11.2 | BSD-3-Clause | private explainer PDF (dev only) |
| Simple Icons | 16.36.0 | CC0-1.0 | tool logos in `assets/pipeline.svg` |
| ffmpeg (system, libx264) | sandbox build | LGPL/GPL | `media/linkedin-hero.mp4` encoding (dev only) |
| ruff | 0.17.3 | MIT | lint and format (dev) |
| mypy | 2.4.1 | MIT | strict type checking (dev) |
| pytest | 9.2.0 | MIT | tests (dev) |
| pip-audit | 2.10.1 | Apache-2.0 | dependency vulnerability audit (CI) |
| gitleaks | 8.30.1 | MIT | secret scan (CI, release binary with checksum) |
| @fontsource/instrument-sans | 5.3.0 | OFL-1.1 | self-hosted font files |
| @fontsource/ibm-plex-mono | 5.3.0 | OFL-1.1 | self-hosted font files |
| actions/checkout | v7.0.1 (`3d3c42e`) | MIT | pinned by commit SHA |
| astral-sh/setup-uv | v10.3.3 (`68559e9`) | MIT | pinned by commit SHA |
| actions/upload-artifact | v7.0.2 (`cf430e0`) | MIT | dashboard artifact, pinned by commit SHA |
| Playwright for Node | pre-installed in the sandbox | Apache-2.0 | `scripts/screenshots.cjs` (dev only) |

Protego was chosen over `urllib.robotparser` because the standard library
parser does not implement `*`/`$` wildcards, which Shopify's default robots.txt
uses (`/collections/*sort_by*`, `/products/*-remote`).

## D-002 - Live checks only on GitHub Actions (2026-11-03)

The sandbox cannot reach shops, and production also runs on GitHub-hosted
runners, so recon and pipeline dry runs run there too: same network, same IP
reputation. A push that changes `checks/request.yml` triggers
`.github/workflows/checks.yml`; results are committed to `checks/results/<id>/`
and kept as evidence. The commit is made by `github-actions[bot]`.

## D-003 - robots.txt handling (2026-11-03)

RFC 9309: 2xx parsed; 4xx means no restrictions; 5xx or network failure means
disallow all; redirects followed (max 5), and the final host becomes the
canonical store host. Our group is `ecommerce-price-monitor`, falling back to
`*`. `Crawl-delay` raises the per-store delay. robots.txt is fetched without
`country=US`: it is a site policy file, not a data request. Every other store
request carries `country=US`.

## D-004 - Store selection and drop rules (2026-11-03, owner rules)

Owner rules applied to all recon evidence (`checks/results/recon-00*/`), coded
in `src/pricemon/sources.py`:

- drop a store that showed a challenge or block in **any** recon run, needed
  429 retries, or whose robots.txt disallows a path we use;
- drop adult, tobacco/vape, alcohol, cannabis/CBD and weapons stores;
- at least 4 stores per category; if fewer than 30 remain, add candidates in the
  weakest categories and recon once more, then continue with what passes
  (minimum 25).

Interpretations:

- `recon-001` counts, although its challenges were caused by our own run-wide
  pace (INC-001). The rule says "any recon run".
- `recon-001` to `recon-003` recorded the number of retries but not their HTTP
  status. Any retry in those runs is treated as a 429 (conservative). From
  `recon-004` on, retry causes are recorded and only `http 429` drops a store.
- A failed latest recon (not Shopify, more than 3,000 variants, currency not
  proven USD, witness mismatch, empty catalog) also drops the store.
- Within a category, at most 8 are selected: US shops first (`/meta.json`
  country), then larger catalogs (more observations per request). The rest are
  reserve.

Effect: after `recon-003` only 12 stores were left (audio 6, apparel 6, every
beauty, home and outdoor candidate had been challenged in `recon-001`), so
`recon-004` added 60 never-contacted candidates in those three categories, at
half the `recon-002` pace because a single 429 retry now drops a store.

Result after `recon-004` (14 of 60 passed; 24 needed 429 retries even at about
0.17 requests/s run-wide): **30 stores, 14,357 variants** (audio 6, apparel 6,
beauty 5, home & kitchen 6, outdoor 7), 142 dropped, every drop listed with its
evidence in `docs/sources.md`. Four of the 30 passed only after a reviewed
content-screen false positive (D-016).

## D-005 - Pace and run-time budget (2026-11-03)

Owner rule: one full run must finish in under 30 minutes at the polite pace.

Daily pace (defaults in `src/pricemon/run.py`): per store 4 s + 0-3 s jitter
between requests; run-wide 3 s + 0-1.5 s (`EdgeGuard`); 3 stores in flight.
That is about 0.27 requests/s for the whole run, below `recon-002` (about 0.4/s),
where many stores needed retries.

Requests per run, from the recon catalog sizes of the 30 stores: robots.txt (30)
+ `/products.json` pages (37; one page per 250 products, plus the short last
page) + 2 sampled products x (`.js` + product page) (120) = **187 requests**.

Estimate: `recon-004` measured 6.82 s per request at a 5 s mean run-wide
interval, i.e. about 1.8 s of latency and per-store waiting on top of the pace
(that run also included 429 backoffs, so the true overhead is lower).
At the daily 3.75 s mean interval: 187 x (3.75 + 1.8) s = **about 17 minutes**,
plus about 3 minutes of retry headroom (backoff and Retry-After up to 120 s on a
few stores) = **about 20 minutes**, inside the 30-minute budget. The pipeline
step has a 32-minute timeout and the job 40 minutes.

Measured, `pipeline-001` (2026-11-03, concurrency 3): **31.5 minutes**, over budget
(INC-003). 231 requests including 67 retries, every one an HTTP 429. Stores
waiting out a backoff left the run-wide pace idle. Change: 5 stores in flight
with the same run-wide pace, so the total request rate does not rise.
`pipeline-002` (5 in flight): Shopify answers every throttled request with
`Retry-After: 60`, and honouring it per store escalated to challenges (INC-004).
Final design: a 429 pauses the whole run for its Retry-After and slows the
run-wide pace adaptively (x1.5 per 429, eased back after 10 successes); one
witness product per store (127 requests per run); and a hard 27-minute budget
after which no request starts, so a run always ends inside 30 minutes, at the
cost of a `partial` status if Shopify throttles hard. Estimate without throttling:
127 x (3.75 + 1.0) s = about 10 minutes; each 429 adds about 60 s run-wide.
`pipeline-003` measured **27.9 minutes**, 21 of 30 stores, 36 x 429 with
`Retry-After: 60` and no challenges; the budget cut the last 7 stores. The
daily run uses these settings. Stores start in a daily rotating order so a
budget cut is spread across stores over the days. `pipeline-004` showed the
throttle is per IP and long-lived (INC-005).

## D-006 - Currency proof holds the run (2026-11-03, owner rule)

Prices are only meaningful as USD. Each run proves the presentment currency on
sampled product pages requested with `country=US` (JSON-LD `priceCurrency`, or
`Shopify.currency.active` when the theme has no JSON-LD offer; Kosas and Ember
are such stores in recon). Any non-USD currency observed holds the whole run,
because the cause (runner geo, Markets settings) is unlikely to be confined to
one store. A store whose proof could not be fetched is a failed store instead.

## D-007 - Stale compare-at prices (2026-11-03)

Shopify merchants often leave `compare_at_price` equal to or below the price.
The validation rule is `compare_at >= price`. A `compare_at` below the price is
set to `None` during normalisation and counted (`compare_at_ignored` per store in
`runs.jsonl`) instead of rejecting the row: the price itself is valid and
dropping the row would create false `removed` events. `compare_at == price` is
kept and is not a discount.

## D-008 - Batch guard thresholds and repeat acceptance (2026-11-03)

Thresholds are in `docs/architecture.md` (Validation and batch guard). They are
set so that sitewide sales (Black Friday: many variants down 10-50 %, with a
compare-at) pass, and parse or unit errors (cents vs dollars is a 100x move) or a
half-empty catalog response hold. A hold that repeats for the same reason and
stores in the next run is accepted, so a real catalog change does not hold the
monitor indefinitely.

## D-009 - Where state lives (2026-11-03)

DuckDB is the in-run engine, not a committed database file. Between runs the
state is the open SCD2 versions in `data/latest/snapshot.csv` (git, small diffs).
The full history is the monthly Parquet release asset. This keeps git small
(every file under 50 MB) and gives a portable, columnar history.

## D-010 - Witness sample size (2026-11-03)

`products.json` covers every row. The `.js` and JSON-LD witnesses cost one
request each per product, so they are sampled: 2 products per store per run,
chosen by a stable hash of the run date, store and product id. Changed from 2 to
1 product per store after INC-004 to keep the run inside the time budget: over a
month this still covers about 30 products per store.

## D-011 - Content screen (2026-11-03)

Whole-word keyword screen over product title, type and tags (no descriptions are
read). One match flags the store; up to three matching titles are kept as
evidence. A short allow-list removes known harmless phrases ("wine glass"). The
screen runs in recon and in every daily run (a flagged store is stopped and an
alert raised). Superseded in part by D-039: since screen v2, tags are not read and a
match counts only when the product is the excluded thing.

## D-012 - Alerts (2026-11-03)

A failed or held run fails the `daily` job (GitHub emails the owner on failed
scheduled runs) and opens or comments on one open issue labelled `run-alert`.
No external alerting service, no extra secrets.

## D-013 - Schedule (2026-11-03)

Daily at `17 6 * * *` UTC (an odd minute avoids the top-of-hour queue on
GitHub-hosted runners; 06:17 UTC is 01:17 US Eastern, after most nightly price
updates). From 26 Nov to 1 Dec 2026 three more slots (00:17, 12:17, 18:17 UTC)
make 4 runs a day across the Black Friday / Cyber Monday window. The extra cron
lines name those days only, so they fire again in 2027 unless removed;
`build-progress.md` has a follow-up item for that.

## D-014 - Actions pinned by commit SHA (2026-11-03)

Third-party actions are pinned to a full commit SHA with the version in a
comment, so a moved tag cannot change what runs with `contents: write`.

## D-015 - Product titles are kept, descriptions and images are not (2026-11-03)

The dashboard and change log must say which product changed. Product and variant
titles and the handle are identifiers, not descriptive content; `body_html`,
images and media are never read into storage.

## D-016 - Reviewed content-screen hits (2026-11-03)

The content screen matched nine `recon-004` stores; every match was a false
positive (a shade name "Contour Stick - Whiskey", a pun "Bum Bums & Spirits", an
empty "Titanium Wine Flask", a car-socket "Cigarette Adapter", wine glassware and
vinegar). Stores are not dropped for a hit a person has reviewed: each review in
`config/screen-review.yml` names the store, category, the **exact** product
titles, the verdict and the reason. Only those titles are skipped, in the
register and in the daily screen (`screen_reviewed` in `config/stores.yml`); any
other matching title flags the store again and raises an alert. Five of the
nine also failed on 429 retries and stay dropped; four (Westman Atelier, Sol de
Janeiro, Six Moon Designs, Goal Zero) are selected.

## D-017 - Mass-change rule counts only unexplained changes (2026-11-03)

Found by an end-to-end test: one store's 20 % sale was 100 % of matched variants
and held the run. A Shopify sale sets a compare-at price (and its end removes
it), so changes where either side is discounted are explained. The 90 %
mass-change rule counts only unexplained changes, and run-wide shares need at
least 200 matched variants. Supersedes the mass-change line of D-008.

## D-018 - $0 variants are out of scope, not validation failures (2026-11-04)

`pipeline-001` rejected 255 rows, every one for `price_cents` = 0: free gifts,
samples and add-on variants (JLab, HydraPak, Branch Basics, Crown Affair, Shokz,
Jones Road). The owner rule `price > 0` stays; such variants are skipped before
validation and counted as `free_variants` in `runs.jsonl`. They no longer count
towards the 2 % reject share, which is meant to catch malformed data. A missing
or unparseable price is still a reject.

## D-019 - JSON-LD is a soft witness for prices (2026-11-04)

`pipeline-003`: Richer Poorer's JSON-LD showed $8.00 where `/products.json` and
`.js` both showed $3.00, and Sol de Janeiro's $26.00 against $39.00. Both stores'
catalog and `.js` (the same Shopify backend) agreed. Themes build JSON-LD
themselves and some get variant offers wrong. Rule: a `.js` mismatch blocks the
store (status `mismatch`, not updated); a JSON-LD price difference alone is
recorded per store as `jsonld_disagrees` in `runs.jsonl` and does not block.
JSON-LD stays the currency proof (D-006).

## D-020 - 45-minute run on one runner, 25 stores (2026-11-04, owner decision)

Owner rule: one daily run must finish in under 45 minutes on a single runner,
reached with a smaller store list. Parallel jobs are ruled out: spreading requests
over several runners' IPs would work around Shopify's per-IP limit (INC-005),
which this project never does. Until the public publish, Actions minutes are a
private budget of 2,000 a month shared with another repository.

- **Store list:** the best 25 stores, at least 4 per category (`MAX_STORES`,
  `MIN_PER_CATEGORY` in `src/pricemon/sources.py`). Ranking inside a category:
  US shops first, then fewest recon caveats (shop not registered in the US;
  USD proven by the theme only, no JSON-LD offer; needed a reviewed content-screen
  hit), then larger catalogs. Trimming moves the weakest store (most caveats,
  from the largest category, smallest catalog) to reserve until 25 remain.
  Result: audio 6, apparel 5, beauty 4, home & kitchen 5, outdoor 5; 12,037
  variants. Reserve: Koio, Westman Atelier, Goal Zero, Six Moon Designs (reviewed
  screen hits) and Otherland (theme-only currency proof). All in `docs/sources.md`.
- **Budget:** no new store request after 38 minutes (`RunConfig.budget_s`); the
  pipeline step times out at 41 minutes and the job at 45, which covers setup,
  the Parquet upload and the data commit.
- **Requests per run:** 25 robots.txt + 31 `/products.json` pages + 25 `.js` + 25
  product pages = 106. Estimate: about 8-9 minutes without throttling; about 27
  minutes at the throttling `pipeline-003` saw (15.3 s per successful request
  including 429 cooldowns).
- **`.js` sample not reduced further:** it is already 1 product per store per run
  (D-010). Fewer would leave some stores without a `.js` cross-check on a given
  day, which weakens the witness check, so the saving (at most 25 requests) is
  not taken.
- **Minutes:** a daily run bills about 10-30 minutes plus setup; a CI push bills
  about 4 minutes (4 jobs, rounded up per job); a `checks` run bills its duration.
  Live checks are therefore requested only when they answer a question.

## D-021 - BFCM runs per day are one workflow flag (2026-11-04, owner decision)

From 26 Nov to 1 Dec 2026: 4 runs a day only if the repository is public by
26 Nov, otherwise 2. The switch is `env.BFCM_RUNS_PER_DAY` ("2" or "4") at the
top of `.github/workflows/daily.yml`. Slots: 06:17 every day, 18:17 on BFCM days,
and 00:17 and 12:17 on BFCM days only when the flag is "4". Those two extra slots
pass through a 2-minute `slot` job that reads the flag; every other trigger skips
that job, so it costs nothing on normal days. The pipeline reads the same
variable (`schedule.active_crons`), so "missed runs" counts only slots meant to
run. Supersedes the BFCM part of D-013.

## D-022 - The README and its visuals are generated from every run (2026-11-04, owner rules)

The README is a portfolio page whose readers are clients first. Every number, row
and change in it comes from the latest real run, so it is rendered, not written:

- `templates/README.md.j2` (Jinja2) is the source; `python -m pricemon.readme`
  renders `README.md` and the dataset card (`data/README.md`) from
  `pricemon.report.collect()`: `runs.jsonl`, the snapshot, the run's change log
  and `config/stores.yml`. The daily workflow renders both after every run and
  commits them with `data/`. Growing numbers (days running, runs, missed runs,
  rows today) are shields.io endpoint badges reading `data/badges/*.json`.
- `python -m pricemon.visuals` writes `assets/hero.svg` (problem, the run with
  three real rows, the result as one number), `assets/pipeline.svg` (the five
  steps with the logos of the tools this repo uses) and
  `assets/maintenance-loop.svg` (a drawn timeline labelled EXAMPLE around the real
  INC-004, ending on the real count of daily runs). SVG rules: fonts embedded as
  base64 WOFF2, CSS animation only, a 9 s loop holding the final frame, final frame
  as the default state (still images and `prefers-reduced-motion`), at least 22 px
  text in a 1000 px viewBox, under 1 MB. `tests/test_readme.py` enforces them.
- Static media are rendered by `scripts/make_media.sh` (Playwright and ffmpeg):
  `assets/dashboard.png` (2x), `assets/social-preview.png` (1280 x 640, no growing
  numbers since it is uploaded once) and `media/linkedin-hero.mp4` (1080 x 1080,
  10 s, H.264, text at least 40 px).
- Plain words above "For engineers": no protocol names or status codes in the client
  sections and visuals.

## D-023 - Data license (2026-11-04)

Prices and stock levels are facts; the dataset is shared as a compilation under CC
BY 4.0 with attribution, while store and product names remain their owners'. No
images or descriptions are stored, so no store content is republished. The code is
MIT. Opt-out: email, removal within 24 hours (README, dataset card).

## D-024 - Portfolio additions beyond the brief (2026-11-04)

Added because a top-tier data or scraping portfolio repository is expected to have
them:

- **Dataset card** (`data/README.md`, Hugging Face format, re-rendered every run)
  and **CITATION.cff**: the data is reusable and citable.
- **Downloadable CSV in the release**: the month's release also carries
  `latest-prices.csv`, and it is marked as the latest release, so "Download the
  data" gives a non-technical reader a spreadsheet, not only Parquet.
- **LICENSE** (MIT) and a stated data license (D-023).
- **SECURITY.md**: a private reporting address and what secrets exist.
- **Dependabot** (`.github/dependabot.yml`): monthly updates for pinned Actions and
  uv dependencies.
- **Internal link check** in pytest (every relative link and heading anchor in the
  repository's Markdown resolves).
- **Publish checklist** (`docs/publish-checklist.md`): the ordered steps from this
  private repository to the public one, including removing `docs/private/` and
  stopping this repository's schedule so two copies never collect the same stores.

## D-025 - Review fixes: still frames, phone sizes, offer, commit policy (2026-11-04)

From an independent review that rendered every SVG:

- **Still frame.** Browsers do not pass the viewer's motion preference into an
  SVG loaded as `<img>`, so the SVG's own `prefers-reduced-motion` rule never
  fires in the README: a still or reduced-motion view showed the hero's first beat
  and an almost empty timeline. Now every visual is written twice: animated
  (`name.svg`) and as its final frame (`name-still.svg`, no animation). The README
  uses `<picture><source media="(prefers-reduced-motion: reduce)"
  srcset="name-still.svg">`, which the page itself evaluates. Inside the animated
  SVG the final frame is the default style and, under reduced motion, is forced
  with `!important` (opacity, stroke dashes), not only `animation: none`.
  `scripts/check_visuals.cjs` (Playwright) checks that the reduced-motion render
  and the still `<img>` match the final frame (compared at quarter size, because
  Chromium anti-aliases text in animated layers differently from static text) and
  that the hero's result number is visible; as a control, the first frame must
  differ clearly from the final one; `tests/test_visuals_render.py` runs it, and the
  `visuals` workflow runs it on GitHub with Playwright installed.
- **Phone size.** In the 1000 px viewBox: headings at least 36 px, every other
  text at least 30 px (the small EXAMPLE label excepted); hero rows are
  "store · short product" and the price. Enforced in `tests/test_readme.py`.
- **Offer.** The README offers daily or weekly delivery as CSV, Excel, Google
  Sheets or a database; nothing faster and no API until proven on a real job.
- **Commit-message policy, tool-neutral.** No trailers except `Signed-off-by`, and
  no "Generated with" footer. Trailers are found with `git interpret-trailers`, after
  dropping `---` lines (git stops reading trailers there). No tool names in the
  hook, its pattern file (`.githooks/forbidden-footer`), the CI check, the tests or
  the README.
- **Publishing** goes to a fresh public repository with a clean `main`; this one
  is never renamed (`docs/publish-checklist.md`).

## D-026 - GitHub Pages deploy, and BFCM at 4 runs a day (2026-11-05, owner decisions)

- **Pages.** The `daily` workflow packages `site/` with
  `actions/upload-pages-artifact` (v5.0.0) and a separate `pages` job deploys it
  with `actions/deploy-pages` (v5.0.1), both pinned by commit SHA. The deploy job
  holds only `pages: write` and `id-token: write` and runs in the `github-pages`
  environment. Both are skipped unless the repository variable `PAGES_ENABLED` is
  `true`, so nothing deploys before Pages is switched on. A held run is deployed
  too: the dashboard shows the held status, with the last good data.
- **BFCM.** The repository has been public since 5 Nov 2026, so under D-021
  `BFCM_RUNS_PER_DAY` is `"4"`: 00:17, 06:17, 12:17 and 18:17 UTC from 26 Nov to
  1 Dec 2026. "Missed runs" counts those four slots on those days.

## D-027 - Same-day watchdog and late-slot skip (2026-11-06, INC-007)

- **Watchdog, not a second daily cron.** A backup cron inside `daily.yml` would
  share the schedule that failed, so the guard is a separate workflow,
  `watchdog.yml`, at 08:47 and 16:47 UTC (`WATCHDOG_CRONS` in `schedule.py`,
  tested against the file). These are not run slots: "missed runs" still counts
  only the `daily.yml` slots.
- **What counts as run:** a `runs.jsonl` record of status ok, partial or held that
  started at or after the latest slot. A held run counts, because a second run
  hours later would accept the hold before the owner looked at it (D-008). A
  crashed run does not, so the watchdog retries once; the crash already raised
  its own alert.
- **No double runs:** the watchdog does nothing while a daily run is queued or
  running. A scheduled run that finds its slot already filled skips the pipeline.
  At most one extra run per slot, and only when no run has filled the slot.
- **Notice:** a `run-alert` issue (a comment if one is open) and a failed
  workflow run, the same channel as a failed daily run.

## D-028 - On-time dispatch per slot, honest slot accounting (2026-11-20, INC-009)

- **The schedule is a fallback, not the clock.** Each slot is started by an
  external `workflow_dispatch` with input `slot`; GitHub's `schedule` event and
  the watchdog remain, and skip once the slot is filled. One gate decides for
  every trigger (`pricemon.schedule.gate`), so a dispatch, a late schedule event
  and a watchdog rescue all follow the same rule: at most one pipeline run per
  slot unless someone starts a manual run (no `slot`), which always runs.
- **The trigger's token** is a fine-grained personal access token limited to this
  repository with only "Actions: read and write" (plus the implied metadata read),
  90-day expiry. It is never stored in the repository.
- **Accounting:** on time = a good run started within 2 h after the slot; late =
  the first good run started later the same UTC day; missed = no run. A run
  belongs to the latest slot at or before its start, so one late run never fills
  two slots. "Missed runs" now means exactly that.
- **Shown to readers** (owner decision, design check of 2026-11-20): delivery
  ("daily runs delivered", every slot) is the headline; on time is counted only
  from the first slot the on-time trigger dispatched, so it measures the trigger,
  not GitHub's late scheduler. Earlier slots stay in `status.json` and the run
  history, with a one-sentence note computed from the run log.

## D-030 - On-time trigger with `slot: auto` (2026-11-22, owner decision; trigger corrected by D-035)

- **Trigger:** an external scheduler (recorded here as cron-job.org; it is the owner's
  own cron, D-035) calls `POST
  https://api.github.com/repos/siddharthkumarx/ecommerce-price-monitor/actions/workflows/daily.yml/dispatches`
  with headers `Authorization: Bearer <token>` and `Accept:
  application/vnd.github+json` and the fixed body
  `{"ref":"main","inputs":{"slot":"auto"}}`, in UTC at `17 6 * * *`, plus
  `17 0,12,18` on 26-30 Nov and 1 Dec. The token is as
  in D-028 (fine-grained, this repository only, Actions read and write, 90 days).
- **Why `auto`:** a simple cron service cannot put the slot time in the body, and
  the explicit form (`2026-11-26T06:17Z`) needs it. `auto` means the active slot
  (`active_crons()`, so the BFCM slots follow `BFCM_RUNS_PER_DAY`) within 10
  minutes of now, before or after; none means skip with a one-line reason and no
  run. A resolved slot then takes exactly the explicit-slot path of the gate:
  EARLY wait, at most one pipeline run per slot, `dispatch.by` "" = the on-time
  trigger. The run records the resolved slot, not `auto`. `check` and empty keep
  their meaning.

## D-029 - SteadyData light look for the dashboard and README visuals (2026-11-20, owner decision)

- **Palette and type** as in `docs/maintainers.md`, "Dashboard look". The dark theme
  (D-022) is retired. Teal `#0E8A7D` and amber `#D98E14` are below 4.5:1 on white,
  so they colour marks only; every mark carries a text label and every chart's
  numbers are also in a table.
- **Charts without script:** the daily charts are HTML and CSS bars built by
  `site.py` from the same daily rows as the public feed (baseline run excluded),
  diverging around one axis on one shared scale: price rises over drops, sales
  started over ended, back in stock over sold out.
- **Links:** "Built by SteadyData · Get a free sample" and the contact call to
  action go to https://steadydata.co/contact/.


## D-031 - F1-EXPAND: 250-300 stores, freeze lifted, JLab retired, terms field, display rule, one run a day (2026-11-27, owner decision)

- **Freeze lifted.** The Black Friday freeze (25 Nov 18:00 UTC to 2 Dec) ends on
  27 Nov 2026: Black Friday data is not needed for outreach (cold email starts after
  15 Dec), and the bigger store set needs its first days of history before then.
- **Store set.** From 25 stores to 250-300 in 10 categories of 20-25 stores, each a
  demo competitor set (audio, apparel, beauty, home & kitchen, outdoor, coffee & tea,
  fitness, pet, tech accessories, toys & kids). 554 new candidates in
  `checks/candidates.yml` (`since: recon-005` and `since: recon-006`); the drop rules
  of D-004 apply unchanged. Stores on other platforms are listed for later in
  `docs/other-platforms.md`; no other platform is collected.
- **JLab retired.** `jlab` leaves the list (`config/retired.yml`, owner decision):
  its history stays in `data/` as written, the next run closes its open rows without
  change events, and every surface shows it as "retired on 27 Nov 2026".
- **Terms field.** Recon reads `/policies/terms-of-service` once per store (at most 2
  requests, one retry or one same-host redirect, and only where robots.txt allows it)
  and records `terms`: `ban` (a sentence forbids robots, spiders, scrapers, crawlers,
  automated access, data mining or commercial reuse of the content), `no_ban` (read,
  no such sentence) or `none_found` (not read: disallowed by robots.txt, missing, or
  no policy text), with the first matching sentence (at most 300 characters) in the
  recon results. Liability, warranty, purchase-for-personal-use and privacy lines are
  not bans. Shopify's default robots.txt disallows `/policies/`, so most stores are
  `none_found`; Shopify's default terms template forbids "spider, crawl, or scrape",
  so most readable pages are `ban`.
- **Selection.** Inside a category `no_ban` first, then `none_found`, then `ban` only
  to fill it (HQ review A4); at most 25 per category, 300 in all. *Superseded by
  D-036: a `ban` store is never selected.*
- **Display rule.** *The "every kept store is monitored" part is superseded by D-036;
  the display rule stays as a safety net.* Every kept store is monitored and counts in every total. A store
  whose `terms` value is in `anonymise_terms` (`config/public.yml`, now `[ban]`) is
  shown on the README, dashboard, feed and media as "Store #<n> (<category>)", with
  no name, host or product links (`pricemon.display`); public data files follow D-034.
- **Schedule.** One run a day at 06:17 UTC again. The extra slots due before the lift
  (26 Nov 00:17, 12:17, 18:17; 27 Nov 00:17, 12:17, 18:17) stay in the slot accounting
  (`BFCM_2026_END`); no cron line names them, so nothing fires in 2027. The on-time
  trigger keeps `slot: auto` and needs only its 06:17 UTC line (D-035).
- **Capacity.** Sequential shards (D-033).

## D-032 - Code under PolyForm Noncommercial 1.0.0, data under CC BY-NC 4.0 (2026-11-27, owner decision)

From the commit that adds `LICENSE-HISTORY.md` on, the code is licensed under the
PolyForm Noncommercial License 1.0.0 (`LICENSE`, with the owner's `Required Notice`
line) and everything under `data/` under CC BY-NC 4.0 (`data/LICENSE`, the official
legal code). Commits before that were MIT (code) and CC BY 4.0 (data); copies taken
from them keep those licenses (`LICENSE-HISTORY.md`). The README license section and
badges, the dataset card and `CITATION.cff` say the same. Supersedes the license part
of D-001, D-023 and D-024. Commercial use: ask the owner.

## D-033 - Sequential shards inside the daily workflow (2026-11-27, owner decision)

With 250-300 stores one run needs more requests than one job's 38-minute request
budget allows at the unchanged pace. The daily workflow therefore reads the stores
in shard jobs that run **one after another** (`max-parallel: 1`), then one process
job merges the shard files and writes every output once. The per-shop spacing, the
run-wide pace and the run-wide 429 cooldown are unchanged; at any moment only one
runner sends requests, so the run-wide rate is that of a single runner. Parallel
shards stay ruled out (D-020): they would spread requests over several IPs at once.
Each shard is a job under 45 minutes with its own 38-minute budget; a shard that
fails leaves its stores "not updated" (partial run); no shard file at all is a crash.
The stores of a shard are every n-th store of the day's rotating order. Supersedes
the "single runner" part of D-020; the 45-minute limit now holds per job. The shard
count follows the store list: one shard per 60 stores (`STORES_PER_SHARD` in
`schedule.py`), planned by the slot job (D-036). recon-005 and recon-006 spent about
a third of their time in run-wide 429 cooldowns; 60 stores take about 20 minutes at
the unchanged pace, which leaves room for that inside each 38-minute budget.

## D-034 - Public data never names a store shown without its name (2026-11-27, HQ review)

- **Fixed numbers:** every listed store gets a public number once, in
  `config/aliases.yml` (written by `python -m pricemon.sources --stores-yml`, never
  changed, removed or reused), and `public_no` in `config/stores.yml`. "Store #n"
  and the alias id `store-<nnn>` follow from it, so they stay with the same store
  when the list is regenerated or stores leave.
- **Public data files:** a store whose `terms` value is in `anonymise_terms` is keyed
  by its alias id in the snapshot, the change logs, the run log (and so
  `status.json`), the monthly Parquet history and its CSV copy, and the shard
  artifacts, with an empty handle and its name taken out of product and variant
  titles, tags and evidence strings (`pricemon.publicdata`). Every run first rekeys
  files written under an earlier config (idempotent). Run logs on Actions print
  alias ids too.
- **Not covered, by design:** `config/stores.yml`, `config/aliases.yml`, the recon
  evidence in `checks/results/` and `docs/sources.md` must name stores and hosts for
  the collector and the drop rules to work, and git history keeps earlier commits.
  A reader of the repository can therefore still match an alias to a store; only a
  private store list would close that.

## D-035 - On-time trigger is the owner's own cron (2026-11-27, owner correction)

The external on-time trigger of D-028 and D-030 is the owner's own cron, not
cron-job.org; the request (URL, headers, fixed body `{"ref":"main","inputs":{"slot":"auto"}}`)
and the token rules are unchanged. Since D-031 it needs one line, `17 6 * * *` (UTC).

## D-036 - Only stores whose terms do not ban robots are monitored (2026-11-27, owner decision)

Supersedes the "every kept store is monitored" part of D-031 and the 250-store list
of 27 Nov (never published on `main`).

- **Rule.** The public monitor carries only stores whose recon `terms` value is
  `no_ban` or `none_found`. A store whose Terms of Service ban robots, scrapers or
  automated access (`ban`) is dropped by `pricemon.sources` ("terms ban, not
  monitored") and is never fetched by the daily run. It is not in
  `config/stores.yml`, not in `config/aliases.yml`, and not in any data file, the
  feed, the README, the media or the release assets.
- **Start.** 71 stores from recon-001..006: 56 `no_ban`, 15 `none_found`. Inside a
  category a store already monitored keeps its place over a new one with the same
  terms value; at most 25 per category. Scotch Porter (beauty) was listed first
  and then left again: the content screen matches "Scotch" in its brand name on
  every product, which a review of exact titles cannot cover, so its review was
  taken out and the store is dropped (excluded category).
- **Public data holds only monitored and retired stores.** Every run withdraws any
  other store from the snapshot, the change logs, the monthly Parquet history (and
  so `latest-prices.csv`) and the run log (`pricemon.publicdata`). Run-log totals
  of earlier runs are reduced by what a withdrawn store contributed: store counts,
  requests and change events exactly, observed and live rows by its variant count
  (an approximation within that run's `free_variants`); other totals
  (`free_variants`, `compare_at_ignored`, `parquet_rows`, guard counts) stay as
  measured. A record names how many stores it lost in `withdrawn_stores`. The first
  run under this rule withdrew 18 of the 24 stores monitored before. A store that
  should keep its history when it leaves must be retired (`config/retired.yml`);
  with no store list at all nothing is withdrawn.
- **What stays.** Git history before this decision still holds the earlier data and
  lists; the recon evidence (`checks/results/`) and the site register
  (`docs/sources.md`) keep naming every candidate checked, with its drop reason.
- **Numbers.** `config/aliases.yml` lists only monitored stores; its `next` value is
  the lowest number never given, so a number is never reused.
- **Safety net.** `anonymise_terms: [ban]` in `config/public.yml` and
  `pricemon.display` stay: a `ban` store that reached the list by mistake would
  still be shown by number only.
- **Shards.** The slot job plans one shard per 60 listed stores (D-033): 2 shards
  for 71 stores.
- **Measured (first run, `20261127T184909Z`).** 71 of 71 stores in 2 shards of
  9.5 and 9.2 minutes, 19.5 minutes of reading and 20 minutes wall time, 303
  requests, 0 retries, no 429 and no run-wide cooldown; 38,317 rows. Actions minutes
  are free on the public repository (about 20 runner-minutes per run).
- **Repository growth.** The first run added 1.05 MB packed, once: 35,424 baseline
  rows in the change log and the snapshot. A normal run at 25 stores added 6 to 14 KB
  packed; at 71 stores (3.2 times the rows) about 20 to 50 KB a day is expected, and
  about 40 to 100 KB at 150 stores, plus about 1 MB once for each batch of 70 or so
  new stores. `.git` is 12 MB today, so about 20 to 25 MB is projected at 90 days;
  `snapshot.csv` is 5.9 MB (about 12 MB at 150 stores), far under the 50 MB file
  limit. Storage stays in git (owner); the 06:17 run of 28 Nov gives the first
  steady-state figure.
- **Growth.** Toward about 150 stores (about 15 per category, at most 25), never a
  `ban`: new candidate lists from recon-007 on, US Shopify stores not contacted
  before, weighted to the thin categories (apparel, toys & kids, tech accessories,
  fitness first), same recon pace and terms field as recon-005. Passing `no_ban` and
  `none_found` stores join in batches after each recon.
- **Batch 2 (28 Nov).** 129 stores from recon-001..009 (98 `no_ban`, 31
  `none_found`), 58 new, none dropped: 37 from recon-007, 16 from recon-008, 4
  recovered by the re-check under D-039 (recon-009) and Maple Landmark (one reviewed
  title, `config/screen-review.yml`). Per category, `no_ban`/`none_found`: apparel 6/2,
  audio 9/2, beauty 11/1, coffee & tea 9/4, fitness 12/8, home & kitchen 11/2,
  outdoor 7/3, pet 10/2, tech accessories 11/2, toys & kids 12/5. Scotch Porter is
  back: screen v3 finds no excluded product in its catalog. 3 shards (one per 60
  stores). Of recon-008's 172 candidates 70 passed, 54 of them `ban` (not added).
- **Measured (batch 2, `20261128T004003Z`, manual run on `main`).** 128 of 129
  stores in 3 shards of 43 (11.6, 11.7 and 11.8 minutes), 36 minutes wall time, 555
  requests, 0 retries, no 429 and no cooldown; 68,311 rows, 30,004 of them new
  baseline rows. Dagne Dover (monitored since batch 1) was not updated: the product
  it sampled as a witness answered 404 on `.js` and on its page, so US dollars were
  not proven; it keeps its last good prices and is read again on the next run.

## D-037 - A duplicated variant is not a validation reject (2026-11-27)

The first 72-store run was held: Barebones Living lists some variants under two
products in a single `/products.json` page (17 of 454 rows), which the validation
counted as rejects, above the 2 % share that holds a run (D-008 guard). The first
copy of such a variant is kept and nothing is missing, so a repeated variant id is
now counted apart (`duplicate_variants` in the run log, a new field), as $0 variants
are since D-018, and the reject share does not see it. A variant that is really lost
because pages shifted shows up as falling rows, which the rows-drop guard still holds.

## D-038 - Fresh review of F1-EXPAND: fixes (2026-11-27)

One fresh-reviewer pass over the whole change (c3acc62 to the review); every High and
Medium finding is fixed, with tests in `tests/test_review_fixes.py`.

- **Withdrawal needs a real store list (High).** Retired stores alone no longer allow
  a withdrawal, and a run never withdraws more stores than are listed: a wrong or
  truncated `config/stores.yml` leaves public data alone and says so in the log.
- **A withdrawn store counts once (High).** A failed store is in both `stores` and
  `stores_not_updated`; it was subtracted twice from `stores_total`. Fixed, and the
  two affected run records (`20261108T132952Z`, `20261127T182554Z`) were repaired
  from their originals in git history.
- **Failure reasons of a store shown by number (High).** A reason can hold a store
  URL or product handles; for such a store it is scrubbed in shard files, the run
  log and the Actions log (`Display.reason`).
- **A failed read does not lift a ban (High).** A proven `ban` stands until a later
  run reads the Terms page and finds no ban.
- **The run-wide pace carries across shards (Medium).** Each shard downloads the
  earlier shards' files of its run and starts at their slowest run-wide interval; if
  an earlier shard halted for anything but its own time budget (the edge refusing
  this IP), the later shards send no request.
- **Earlier months (Medium).** After uploading this month's history, the run brings
  every earlier `data-YYYY-MM` release asset (Parquet and `latest-prices.csv`) to the
  current keys with `python -m pricemon.publicdata`, so a store that left also leaves
  them.
- **One store list per run (Medium).** The slot job records the commit it planned
  the shards from; every shard checks out that commit.
- **Low findings fixed:** a store whose terms ban robots is never read at run time,
  even if it reached the list (`fetch_all`); a repeated variant id is a duplicate
  before validation, whatever its first copy was; guard holds naming a store with a
  non-ASCII id are matched. Not changed: a store that leaves the list and later
  returns gets a new number (numbers are never reused, D-036); retired stores are
  matched by config id, which is enough while no store is shown by number.


## D-039 - Content screen v2: a store is excluded only for a product it really sells (2026-11-27, owner request)

Evidence from `recon-005` and `recon-006` (`content_flags` in `recon.json`): safe-Terms
stores were excluded because a word matched inside a title that is not an excluded
product, a colour ("Pouch - Wine/Gold", "Hiapo - Rum / Dark Wood"), a scent
("Sandalwood & Tobacco Musk"), merch ("Black Seal Rum T-Shirt", "Rifle Patch ...
Snapback Hat", "THC Black Tee"), a homeware or tech object ("Wine Coaster", "Cigarette
Lighter Socket Splitter"), a dog toy ("Barking Beer"); and Derma E and Scotch Porter
were flagged on titles with no excluded word at all ("Ultra Hydrating Day Cream", "Leave-In
Beard Conditioner"). Those matches came from product **tags**, which v1 read and did not
record: Shopify tags carry colour filters ("Tobacco" for brown suede, the same cause
as Nisolo's "Huarache Slip On Brown") and marketing terms such as "CBD-free".

The rule (`src/pricemon/screen.py`), simplest that fits every case above:

- **Fields:** title and `product_type`. Tags are read for cannabis/CBD words only
  (negations stripped): `recon-007` showed a store titling its chews "Hemp Calming"
  and naming CBD only in a tag, while colour filters never name cannabis.
- **Negations never count:** "CBD-free", "non-alcoholic", "Non-CBD".
- **Colourway:** a word only in the short variant tail of a title (after " - ", " | ",
  "{" or " in ", at most four words, no quantity such as "750 ml" or "40%") does not
  count.
- **Merch:** a tee, shirt, hat, cap, sticker, patch, poster, toy and the like carrying
  the word does not count.
- **Objects:** for alcohol, tobacco and weapons words, a coaster, glass, flask,
  stopper, candle, scent, lotion, coffee, charger, socket, cable, case, strap, boot,
  leather and the like does not count. The noun must sit outside the matched phrase,
  so "Pepper Spray" is not excused by "spray".
- **Always counts:** adult phrases (no exemption at all); CBD and cannabis words and
  the strict words nicotine, e-liquid, vape and vaping on any object ("CBD Body
  Lotion", "Nicotine Pouches"), excused only by merch and negations.
- **Plurals match** ("Premium Cigars", "Rifles"): v1 missed them.
- One real product is still enough to exclude a store; there is no catalog-share
  threshold.

Real titles from the evidence are regression tests in both directions
(`tests/test_screen.py`): 28 false positives pass, 23 real alcohol, tobacco/vape,
CBD, weapons and adult products are still flagged, and one real product among false
positives still flags its store.

Screen versions: 1 up to `recon-007`; 2 in `recon-008`, which started before the
cannabis-tag rule (tags not read at all); 3 from `recon-009`. Every daily run
screens each store's whole catalog with the current version and stops a flagged
store, so a store added from a v2 row is screened with tags on its first run.

Recon rows now record `screen_version` and `content_evidence` (the field and word
that fired), and a later row screened by a newer version supersedes the content flags
of earlier rows (`sources.StoreRecord.drop_reasons`); flags from runs of the same
version still drop a store if any run has them. Reviews in `config/screen-review.yml`
(D-016) stay valid and are still honoured.

Scope, by the owner: only `no_ban` and `none_found` stores whose sole drop reason was
"excluded category" are re-checked, by a recon run with the same politeness and the
Terms field. A store that also failed on something else stays out: "catalog too
large" (Kiel James Patrick, OluKai, Kassatex, Bear KompleX; the variant cap is not
changed, F1-SCALE) or a 429 retry (D-004). A store whose terms are `ban` is never
added (D-036). On the stores monitored today, v2 over their current titles finds only
one hit, which is already reviewed, so the daily run excludes no store it did not
exclude before.

Result (`recon-009`, 28 Nov, 31 requests, no retries): Jeffree Star Cosmetics,
Klean Kanteen, NEST New York (`no_ban`) and Scotch Porter (`none_found`) pass and
join the list. Derma E stays out: `content_evidence` shows the word "CBD" in the
`product_type` of three products (the day cream, a vitamin C serum, the DMAE
moisturizer), which counts as the product's own type; whether that is a mislabel is
for a person to check on the store, not for the screen to guess. Recon-008 (screen
v2) excluded one safe store for a false positive, Maple Landmark ("Wine Decorative
Block", a wooden letter block), now reviewed by exact title; Beyond Yoga ("Lift Your
Spirits Bra") is also "catalog too large" and stays out. The safe-store count went
from 108 to 113 for recon-001..007 with the re-check, then to 129 with recon-008.

## D-040 - The Terms classifier fails closed (2026-11-28, owner, F1 deep review)

The F1 deep review (read-only, at `39bd35b`) found that `pricemon.terms` split a page
at every `<li>` and `<br>` and then needed the prohibition word in the same sentence
as the automation word, so "You agree not to:" followed by a bullet "use any robot,
spider, scraper" read as `no_ban`.

- **Rule.** `no_ban` only when no automation word appears anywhere in the policy text:
  robot, spider, scraper, crawl, bot, data mining, data harvesting, automated or
  automatic means, access, tools, programs and the like. Otherwise `ban`, unless that
  sentence clearly permits it ("is permitted", "you may", "we allow"), forbids
  nothing and is not about search engines. A sentence that forbids commercial reuse
  of the site's content is still a ban.
- **Evidence.** The first sentence that names automated access and forbids
  something; else the first that names it. A list item is shown after the line that
  introduces it ("You agree not to: use any robot, spider, scraper").
- **Cost, accepted.** A page that names automation for another reason (a liability
  line about automated systems, a product called a robot) is a ban. A store page
  (`/pages/...`, D-043) is read from its `<main>` element, so menus and footers do
  not count.
- Tests: three list-style ban pages (the example above among them), the fail-closed
  cases, a permission sentence (`tests/test_terms.py`).

## D-041 - Only a rows drop is accepted by repeating (2026-11-28, owner, F1 deep review)

A held run was accepted when the next run had the same hold keys (D-008). The keys
`currency:`, `suspicious:`, `rejects:` and `mass_change:` qualified, so a store
showing CAD prices on two days in a row would have been published as US dollars on
day 2. Now `guard.accept_repeat` accepts a repeat only when every key is
`rows_drop:*` (a store or the run really shrank). Any other hold repeats until its
cause is fixed or the store leaves the list. Test: two CAD runs in a row publish
nothing for that store (`tests/test_outputs.py`).

## D-042 - The store loader refuses a missing terms value and a ban (2026-11-28, owner, F1 deep review)

`stores.Store` defaulted `terms` to `none_found` and `load_stores` turned a missing
field into `none_found`, so a store with unread terms could look safe. `terms` is now
required, and `load_stores` raises on a store without it or with `ban` (D-036): a run
with such a list fails before any request.

## D-043 - Terms check and full Terms search (2026-11-28, owner)

- **Search.** Recon and the Terms check read `/policies/terms-of-service` and, when
  it is missing, disallowed or has no policy text, `/pages/terms-of-service`,
  `/pages/terms-and-conditions`, `/pages/terms-conditions`, `/pages/terms` and
  `/pages/tos`, each where robots.txt allows it, at most 2 requests each, and stop at
  the first page with policy text. `none_found` now means no page of that search
  could be read; the reason of the first page is kept. A same-host redirect is
  followed only to a terms-like path (`/policies/...`, a handle naming terms, or
  `tos`): in `terms-001` JOOLA's `/pages/terms` redirected to the home page, which
  was read as its terms; `terms-002` read JOOLA again with that rule.
- **Terms check** (`check: terms` in `checks/request.yml`). Reads robots.txt and the
  Terms search of the listed stores, nothing else, at the recon pace. A store
  stopped before the end (a block, a 429 past its retries) is `unread` and keeps the
  value recon gave it. `pricemon.sources` takes a Terms check row as the newest terms
  reading of a store already in the recon evidence; the drop rules (D-004) read recon
  rows only. Sources are ordered by the time their run started, not by their name.

## D-044 - Retiring a store, and a store whose Terms turn out to ban robots (2026-11-28, owner)

A store leaves the monitor on purpose by `python -m pricemon.retire --id <id>
--reason "<why>"`: an entry in `config/retired.yml` with the date and the reason
(new field `reason`), then `config/stores.yml` is regenerated. No run reads it again;
its rows leave the live snapshot in the next run (`retired_rows_closed`) and its
history stays in `data/`.

A store whose Terms now ban robots (D-040) is retired with `--hide-name`: it is
retired under its fixed number (`store-017`, the `public_no` it had while listed,
shown as "Store #17") and the command rewrites the committed public data once: the
snapshot, the change logs and the run log are keyed by the number, product handles
and the host are emptied, and the store's name is taken out of product titles and
failure reasons. It then searches `data/` for the name and lists any file that still
holds it. The next published run regenerates the feed, the status, the README, the
dashboard and the visuals from that data. The recon evidence (`checks/results/`) and
the site register (`docs/sources.md`) keep naming every store checked, as before.

## D-045 - Terms re-read of the listed stores: 15 leave, 114 stay (2026-11-28, owner)

Owner answer: re-read the Terms of every listed store once with the current
classifier; a store whose Terms now ban scraping leaves the list (retired with the
reason, history kept, its name removed from the public files); a store with truly no
Terms page (`none_found` after the full search) stays public by name.

`terms-001` (28 Nov, 129 stores, 354 requests, no 429, no cooldown) and `terms-002`
(one store again, D-043) with the fail-closed classifier (D-040) and the full search:

- **Now `ban`, retired by number (D-044): 15** (6 were `no_ban`, 9 were
  `none_found` and have their terms on a `/pages/` page): Store #5, #88, #130, #151,
  #155, #158, #163, #175, #192, #193, #197, #264, #279, #288 and #305. This page and
  the data name them by number only; the owner has the names.
- **Probably the cost of failing closed (owner to decide): 6 of the 15.** Two name
  automation for another reason (an injury in an animal-liability waiver; automated
  text messages). Four were matched by the reuse rule on a malware clause, a
  user-content licence, a privacy line and a personal-use permission; the rule stops
  at that sentence, so whether those pages name automated access elsewhere is not
  known. They stay retired; a later Terms check that reads a page with no ban lifts a
  ban (`sources.StoreRecord.terms_record`).
- **Now `no_ban`: 5**, earlier `none_found`: their terms are on a `/pages/` page with
  no automation word.
- **Still `none_found`: 17** (no page of the search could be read): 7 answer 404 on
  every page, 6 disallow `/policies/` in robots.txt and have no `/pages/` terms, 3
  have a page without policy text, 1 redirects off the store. They stay public by
  name. The 6 behind robots.txt may have terms the monitor must not read: an owner
  question.
- **List:** 114 stores, 97 `no_ban` and 17 `none_found`. Numbers of retired stores
  are never given again (`config/aliases.yml` `next`).

## D-046 - No anonymisation layer: every listed store is shown by name (2026-11-28, owner, F1 deep review)

Supersedes D-034 and the display rule of D-031. No store whose terms ban robots is
ever listed (D-036), and `load_stores` refuses one (D-042), so there is nothing to
hide at run time. Deleted: the display aliases and title scrubbing
(`pricemon.display` keeps names and links only), `pricemon.publicdata` (the per-run
rekey of public files), `config/aliases.yml`, `public_no` in `config/stores.yml`, the
`anonymise_terms` setting in `config/public.yml`, and the "shown by number" wording
on the README and the dashboard. The feed keeps `stores_shown_without_name` at 0
(fields are never removed). A store retired because its Terms ban robots keeps the
number it was retired under (D-044); new ones get a number above 308, the highest
the old registry gave, so no number is given twice.

## D-047 - The history mirror on GitHub Releases: immutable per-day files from main (2026-11-28, owner)

Owner answer, amended: history goes to GitHub Releases of this repository only, as
immutable files, and only from `main`; no Hugging Face and no extra token (revisited
only if the dashboard needs per-product history in the browser).

- **Deleted:** the monthly release Parquet (`price_history_YYYY-MM.parquet`, rewritten
  by every run with `--clobber`), its CSV copy `latest-prices.csv`, the repair of runs
  whose commit failed (`history._revert_uncommitted`, INC-006) and the daily
  "Withdraw from earlier months" step. The old `data-2026-11` release stays as it was
  last written, frozen.
- **Layout:** one release per month, tag `history-YYYY-MM`:
  `events-YYYY-MM-DD.parquet` (every change event of that UTC day, the typed rows of
  `data/changes/YYYY/YYYY-MM-DD.csv`) and `snapshot-YYYY-MM.parquet` (the committed
  snapshot at the end of the month, read from git history). A day's file is written
  by the first run after the day is over, so it holds every run of that day; a
  month's snapshot by the first run of the next month.
- **Immutable:** a file is uploaded only when no asset of that name exists; nothing
  is replaced or deleted. Every file is built from data already committed on `main`,
  after the data commit, so a failed run cannot leave the mirror ahead of git, and a
  failed upload is repaired by the next run (`pricemon.releases`, the "Mirror the
  history to Releases" step, `github.ref == 'refs/heads/main'`). A branch run uploads
  nothing.
- **Retention:** every file is kept. Sizes today: 744 KB for 25 days at up to 129
  stores (the first day of a store, all `new` events, is the largest).
- **Reading:** DuckDB reads a month as its snapshot plus its day files; one store or
  one product is a filter on those. The dashboard does not read Parquet in the
  browser (release downloads have no CORS headers); its history is small JSON built
  in the run (D-050).

## D-048 - The Google Sheet has no `latest` tab (2026-11-28, owner, F1 deep review)

The `latest` tab copied the whole snapshot on every run. Deleted; the live snapshot
is `data/latest/snapshot.csv` in the repository. The Sheet keeps `changes_30d` and
`runs`.

## D-049 - Past run totals are never rewritten; a store leaves by being retired (2026-11-28, owner, F1 deep review)

Supersedes the "public data holds only monitored and retired stores" part of D-036:
runs no longer withdraw stores or reduce earlier run totals. A store leaves the list
only by being retired with a reason (`python -m pricemon.retire`, D-044); a run whose
snapshot holds a store that is neither listed nor retired stops with an error that
says so. Withdrawal is a manual one-off (`python -m pricemon.retire --withdraw`): the
store's rows leave the snapshot and the change logs and its entries leave the run
log; run totals stay as measured, and a record it left says `withdrawn_stores`. The
Releases mirror is not changed by a withdrawal (D-047).

## D-050 - Price history for dashboard v2 (2026-11-28, owner answer, to build)

P0: price history per category and per store as small JSON files built in the run
from the change log (cheap, served by Pages). Per-product history comes later, from
the Releases Parquet (D-047), read in Actions, never in the browser. Not built yet.

## D-051 - Live checks start by hand only (2026-11-28, owner, F1 deep review)

`.github/workflows/checks.yml` runs on `workflow_dispatch` only: pushing
`checks/request.yml` (or a tag, INC-008) starts nothing, so fast-forwarding `main`
can never start a second run of a request (INC-010). The duplicate guard stays: a
dispatched request whose results are committed, or that an earlier run is reading,
is skipped. One checks run at a time.

## D-052 - One retry for a store dropped for 429s (2026-11-28, owner answer)

Amends D-004: a store dropped because a recon run saw a 429 may be checked again
once, at least 24 hours after that run, at the normal recon pace. If the retry sees
no 429 (and passes everything else), the earlier 429 no longer drops it; if it sees
a 429 again, it stays out for good and is not retried again.

Result (`recon-010`, 28 Nov 22:41 to 22:58 UTC, 24 stores, 196 requests, no 429, no
cooldown): every retry was clean, so no earlier 429 drops these stores any more. One
store joins, BodyGuardz (tech accessories, `no_ban`). Nine passed but their Terms ban
robots (not added); Splits59, Spigen (`no_ban`) and LoveShackFancy (`none_found`) are
"catalog too large" (the variant cap is unchanged, F1-SCALE); two are excluded for
alcohol; the rest are `ban` and too large.

## D-053 - Quarantine for 14 days means retirement (2026-11-28, owner answer, to build)

A store quarantined 14 days in a row is retired with the reason. A replacement is
proposed in a GitHub issue and goes live only with the owner's approval. There is no
quarantine in the monitor yet; it is built with F1-SCALE, with this rule.

## D-054 - One page for the current rules (2026-11-28, owner)

`docs/rules.md` states the rules in force, merging the overlapping parts of D-020,
D-031, D-033, D-034 and D-036 with the decisions since. This log stays the history.

## D-055 - Owner review of six Terms bans: two stores come back (2026-11-28, owner decision)

The owner read by hand, on 28 Nov 2026, the Terms of the six stores that D-045 marked
as probably the cost of failing closed:

- **Pupford: no ban, back on the list.** The page bans neither automated access nor
  commercial copying; "scrapes" is about animal injuries.
- **Paddletek: no ban, back on the list.** No robot, scraper or automated-access
  sentence; only a general copyright line.
- **Store #5: real ban, stays retired.** Section 8 forbids systematic or automated
  data collection, naming scraping and data mining.
- **Store #163: stays retired.** No automation sentence, but Section 8 bans public or
  commercial use without consent.
- **Store #175: stays retired.** Personal, non-commercial use only.
- **Store #197: stays retired.** Section 15: content "may not be used without
  permission".

How: the fail-closed classifier (D-040) is not changed. A per-store owner verdict in
`config/terms-review.yml` (like `config/screen-review.yml`) replaces the classifier's
value for one named reading (`of: terms-001`); a later reading of the Terms decides
again, fail closed, until the owner reviews it too (`sources.TermsVerdict`). The two
stores are brought back by name with `python -m pricemon.retire --id <id> --restore
<store-NNN>`: their retired entries go, and their committed history is keyed by their
own id again (product titles in those rows stay as they were scrubbed when they were
retired; the next run reads their catalogs afresh). Applied with the recon-010
regeneration, so one published run covers both: 116 stores plus what recon-010 adds.

## D-056 - Pace memory, a late retry pass, resting stores, catalog shrink (2026-12-03, owner request)

Since 28 Nov 2026 every daily run ended `partial`, mostly because one or two stores
(Takeya, Darc Sport) ran out of retries on HTTP 429. The badges clients read showed
amber although the system worked. The owner asked for, and this adds:

- **Pace memory** (`pace.py`, `data/pace.json`, committed by every run). A store that
  answered 429 or 503 starts the next run at twice its delay (capped at 32 s, retry
  backoff stretched by the same factor) and late in its shard. Three clean runs in a
  row bring it back to the normal pace. It only ever makes a store slower.
- **One late retry pass** per shard (`run.py`): a store that failed only with 429/503
  (retries exhausted) is read once more after a 120 s cooldown, one store at a time,
  at twice its pace, at most 2 tries per request, only while the 38-minute budget
  leaves 90 s, never after a halt and never when two more refusals could halt the run.
- **Resting stores.** Rate-limited failures in 3 runs in a row (runs in which the
  store was read; a halt, a block or a store not read never counts) rest the store
  for 7 days: no request, last good prices stay live, every surface (runs.jsonl,
  status.json, badge, feed.json, README, dashboard) shows it as resting and counts it
  apart. A run is `partial` only when a non-resting store fails. After the rest it is
  read again: a clean read ends the count, another rate-limited failure starts a new
  rest at once. A read that fails for another reason (block, network, mismatch)
  breaks the streak, and 429s in a run the edge halted for throttling (a run-wide
  limit, not one store's) slow stores down but never count towards a rest. An alert
  is raised when more than 20 % of stores are not read (failed or resting) or when 2
  stores start a rest in one run. The late pass stops at the first block, so it can
  never trip the run-wide breaker for later shards. D-053 (14 days of quarantine
  means retirement) still applies to a store that keeps resting; it stays the
  owner's decision. Retire, withdraw and restore also rewrite `stores_resting`,
  `notes`, the run's pace map and `data/pace.json`, then refresh `status.json`.
- **Catalog shrink.** A rows-drop hold is accepted on the next run only when it
  repeats with the same lower count (within 10 %, at least 1 row) and becomes the new
  baseline with a note in the run record (`notes`: "pebblebee: catalog shrank from 61
  to 11"); a one-off drop, or a repeat at another count, is held again (amends D-041).

The pace memory was seeded once from the committed run log (`runs.jsonl` replayed
through the same rules): nine stores start slower, none rests. Polite rules are
unchanged: no proxy, no faster pace, robots.txt as before.

## D-057 - On time is about the schedule only (2026-12-03, owner decision)

A run that started within 2 hours of its slot counts as on time even when the batch
guard held its data: the on-time badge measures the schedule, the last-run badge
and `held` measure the data. A held slot is still not `delivered`. The owner also
approved the D-056 pace-memory seed and the 10 % tolerance for "the same lower
count".

## D-058 - A witness throttle never stops catalog reads (2026-12-03, owner request)

Witness requests (product `.js` and page) are a second source, not the catalog. Their
429s pause only witness requests and defer the checks to the end of the shard
(INC-014); the run halts only on robots.txt or catalog 429s. A sampled product that
is not on the storefront is replaced by the next of the day's order (INC-013). The
currency rule (D-006) is unchanged: a store without proof fails and publishes
nothing. Same pace, same robots rules, no extra witness per store.

## D-059 - A monthly dataset release on Hugging Face and Kaggle (2026-12-03, owner request)

The data is also published as a dataset on Hugging Face and Kaggle, under the
SteadyData name ("Siddharth Kumar, Founder, SteadyData"), linking to
https://steadydata.co/insights/ and this repository.

- **What.** `python -m pricemon.dataset` (also `dataset/export.py`) builds one release
  per finished UTC month from committed data only: `changes-YYYY-MM` for every month
  so far, the month-end `snapshot` (the committed snapshot of the last commit of the
  month, as in D-047), `stores`, each as CSV and Parquet, plus `data_dictionary.csv`,
  the CC BY-NC 4.0 `LICENSE` and `release.json` (coverage, row counts, SHA-256). The
  Hugging Face card (YAML metadata) and the Kaggle `dataset-metadata.json` are
  rendered from one description, `dataset/card.md.j2`.
- **Content policy, as for `data/`.** A fixed column list (no images, no
  descriptions); change events of a store neither listed nor retired stop the build;
  month-end snapshot rows of such a store (withdrawn, or renamed under a number after
  the month ended) are left out; broken rows (unknown event, price not above zero, a
  "was" price below the price, duplicates) stop the build.
- **When and how.** `.github/workflows/dataset.yml`, on the 1st of each month at
  10:41 UTC or by hand. Off until the repository secrets `HF_TOKEN` and `KAGGLE_KEY`
  exist: each missing secret skips its upload with a log line, and a scheduled run
  with neither builds nothing. Uploads from `main` only; each secret reaches only its
  own upload step. The upload tools (`huggingface-hub`, `kaggle`) are pinned in the
  `publish` group of `uv.lock` (hashes, pip-audit). A new Hugging Face repo and the
  first Kaggle dataset are created private; the owner makes them public after a look.
- **Why monthly.** The repository stays the daily source; a monthly release keeps the
  mirrors small in commits and versions, and the files of past months never change.

## D-060 - The US-dollar proof is kept for a week (2026-12-05, owner request, F1-RELIABILITY)

Until INC-015 every run read one product page per store to prove US dollars (D-006),
and product pages are the requests Shopify refuses first (INC-014, INC-015). The proof
is now remembered per store in `data/currency.json` (`currency.py`), written by every
run and committed with `data/`:

- **When a page is read.** A store's sampled product page is read when its proof is
  due: never proven, its weekly slot (a stable hash of the store id, so about a
  seventh of the stores each day), a last page that showed another currency, or a
  proof older than 7 days. Otherwise the `.js` cross-check runs as every day (D-010,
  D-019) and the store is published on the stored proof (`currency_check: "proven
  YYYY-MM-DD"` in the run record).
- **Change signals, from requests made anyway.** The store answered robots.txt on
  another host than its proof was read on, or 50 % or more of at least 10 variants
  matched with the live snapshot changed price at once (`fetch.SHIFT_SHARE`,
  `SHIFT_MIN`), as a currency switch would look: the stored proof is not used and the
  page is read in that run. A sitewide sale can trip the second; the cost is one page.
- **Never weaker than before.** A page that shows another currency holds the store
  (D-062) and keeps its page due every run until it shows USD. A store with no valid
  proof whose page shows no currency is `held` ("currency not proven: ..."); one whose
  page is refused fails ("no second-source check: product pages rate-limited") and
  publishes nothing. A due re-proof that is refused while the stored proof is still
  within 7 days leaves the store published on it, says so in `currency_check`, and is
  tried again the next run. `/meta.json` is not a proof: it gives the shop's base
  currency, and one listed store with a EUR base presents USD.
- **Seed.** `python -m pricemon.currency --seed` wrote the memory once from
  `runs.jsonl`: for each listed store the latest published run in which it was read
  completely and its page showed exactly USD (117 of 117, proofs of 3 to 5 Dec 2026).
- **Cost.** About 17 product pages a day instead of 117 (9 to 25 by weekday), so a
  run sends about 410 requests instead of about 510; the pace is unchanged.

## D-061 - Stores not updated are said, with when their prices were read (2026-12-05, owner request, F1-RELIABILITY)

The website says 117 stores are read daily; a run that publishes half of them must
say so everywhere, not only in `runs.jsonl`.

- `runs.jsonl`: every `stores_not_updated` and `stores_resting` entry carries
  `last_ok_at`, the start of the last published run that read the store completely
  (`outputs.last_ok_times`); `null` if none.
- `status.json`: `last_run.stores_published`, `stores_stale`, `stores_ok_share`
  (a held run published none), `last_ok_at` on resting entries, and
  `stores_read_today` beside `rows_today`. A new badge `stores-updated.json` ("64 of
  117") is amber under 90 %.
- `feed.json` (fields added only): `last_run.stores_published`, `stores_stale`,
  `stores_ok_share` and `stale` (counts by plain reason and by how long ago the live
  prices were read, the oldest `last_ok_at`); no store is named.
- The dashboard tags such a store "failed · prices of 3 Dec".
- **Alert (amends D-056).** An ok or partial run raises an alert when it published
  fewer than 90 % of the stores (resting, failed and held stores are not published),
  instead of when more than 20 % were not read; the alert text gives each store's
  `last_ok_at`.

## D-062 - Per-store holds (2026-12-05, owner request, F1-RELIABILITY)

From the F1 deep review of 28 Nov 2026: a hold about one store held every store.
Checked first in this file: the list-style Terms ban fix (D-040) and "only a rows
drop is accepted by repeating" (D-041) were already done; this adds the rest.

- **A store hold holds that store.** `currency:<id>`, `rejects:<id>`,
  `rows_drop:<id>` and `suspicious:<id>` keep that store's last good rows (status
  `held`, "held by a check: ..."); the other stores publish and the run is `partial`.
  The run record lists them in `guard.held_stores`, and any store hold raises an
  alert (as a held run did).
- **Run-wide holds stay.** The run-wide checks (rows drop over 20 %, suspicious moves
  over 5 %, mass change over 90 %) look at the stores that would publish. Non-USD
  pages on 2 or more stores hold the run (`currency:run`: the runner's location or a
  shared setting, the reason of D-006), and so do store holds on more than 20 % of the
  stores read, at least 3 (`store_holds:run`).
- **Re-acceptance (D-041, D-056) per store.** A store whose only holds are rows drops
  that repeat a hold of the previous run record with the same lower count is
  accepted and published with its note; that store was not published in between. A
  run-wide rows drop is accepted as before. No other hold is ever accepted by
  repeating.

## D-063 - A 429 is one store's answer (2026-12-05, owner request, F1-RELIABILITY)

INC-015: on GitHub's shared runner IPs Shopify refused product pages for some
stores, and two stores' catalogs, while other stores answered 200 at the same moment.
The daily run (`EdgeGuard.store_scoped`) now treats a 429 as the answer of the store
that sent it, for one request class (catalog: robots.txt and `/products.json`;
witness: product `.js` and page). Amends INC-004, INC-005 and D-058 for the daily run;
recon and checks keep those rules.

- **One store.** That store waits its own `Retry-After`; nobody else waits and the
  run-wide pace stays. A witness 429 defers that store's check to the end of the shard
  (its catalog kept); the deferred checks are retried in place, at most 2 tries a
  request, in up to 2 rounds after 180 s and 360 s, while the 38-minute budget lasts.
  A store still refused fails alone.
- **Several stores.** Only when 3 different stores in a row refuse the same class (no
  success of that class in between) is the class throttled for this runner: catalog
  requests pause for the `Retry-After` and the run-wide interval grows (INC-004);
  witness requests cool down while catalogs go on. A deferred round or the late pass
  stops knocking at that point.
- **No halt from 429s.** The daily run halts only on its time budget or the breaker,
  which counts challenge and captcha pages only (a plain 401/403 or a password page
  stops one store). A shard after a halted one still sends nothing (D-033).
- **Pace memory.** 429s answered while their class was throttled for the runner never
  count towards a rest (D-056); a store's own 429s still slow it down. The late pass
  still stops at the first block.
- **`wait_turn` fix.** A request waiting its run-wide turn now waits again when a
  cooldown was set meanwhile; before, it overwrote the cooldown, and `cooldown_s`
  counted pauses that never happened (1,492.8 s on 3 Dec, 1,258.8 s on 5 Dec).
- No proxy, no faster pace, no extra daily run, no new store (the 157-store branch
  waits for 7 green runs).

## D-064 - A runner refused for the catalog stops its shard (2026-12-05, owner request, F1-SCALE, review R-01)

From the lifetime review of 5 Dec 2026 (`docs/reviews/2026-12-05-lifetime.md`, R-01).
D-063 made a 429 one store's answer; the INC-005 pattern (robots.txt answers 200,
`/products.json` answers 429 for every store, from one runner IP) was then never seen
as the runner's limit: each store's robots.txt success reset the catalog streak, the
shard knocked until its time budget, and every store it tried got a slower pace and
a rate-limited run towards a rest. Amends D-063 and INC-015 for that case only.

- **What counts.** A robots.txt answer is no longer a catalog success. 5 different
  stores in a row answering 429 to their catalog (no catalog success in between)
  mean the runner was refused (`RUNNER_REFUSED_HOSTS`). A store already slowed by the
  pace memory (D-056) refuses on its own and does not count.
- **What happens.** The shard halts at once ("run halted: the runner was refused"):
  no further catalog request; a request already waiting its run-wide turn is not
  sent. Its unread stores fail as "not read: the runner was refused": no store is
  blamed (pace and rest skip them), their last good prices stay and are shown with
  when they were read (D-061).
- **The next shard reads.** It is a new runner with a new IP (D-033): neither the
  refused shard's halt nor the interval it slowed to carries over. The breaker
  (challenge pages, D-063) still holds for the rest of the run.
- **Said.** The run record marks the shard (`shards[].runner_refused`,
  `edge.runner_refused`), the alert names it, and the feed counts its stores under
  "runner refused".
- Not built: trying the refused shard's stores on another runner of the same run
  (question 1 of the review, open for the owner). No proxy, no faster pace, no extra
  run.

## D-065 - Honest numbers on a partial day; the feed never stops silently (2026-12-05, owner request, F1-SCALE, review R-02, R-04)

On 5 Dec one run updated 64 of 117 stores and read 31,862 rows, yet the hero said
"the latest run recorded 63,613 prices" (the whole live table), the README sample
showed rows of stores that run did not read, "all read every day" stood on the
README, and the slot counted as delivered like a full day. A feed that failed was
printed and dropped. Public wording comes only from real fields.

- **The run record** adds `rows_published` (live rows this run read itself),
  `rows_carried` (live rows kept from earlier runs), `published` (the store ids it
  published; `[]` for a held run), `feed` and `feed_written`.
- **Complete or partial.** A delivered slot is complete when one of its good runs
  published at least 90 % of the stores it covered (`COMPLETE_SHARE`, the same floor
  as the alert, D-061); below it the slot was delivered only in part.
  `schedule.delivered` stays as it was (any good run); `delivered_complete` and
  `partial` are counted apart. On time stays about the schedule only (D-057).
- **Wording.** README, dataset card, hero, maintenance loop and dashboard say
  "N prices live; M of them read by the run of <date> from S of T stores, the rest
  kept from earlier runs" (or "all read by the run of <date>"), "each due to be read
  once a day", and "X of Y due runs delivered complete, Z more in part". The README
  sample comes only from stores that run published. A held run shows 0 stores
  published everywhere; the dashboard's store tags say they are from the last
  published run. The `rows today` badge counts rows published today.
- **Feed (additive, `steadydata.feed/v1`).** `daily[].stores_published` and
  `stores_total`; `last_run.rows_observed`, `rows_published`, `rows_carried`,
  `oldest_live_price_days`; `schedule.delivered_complete`, `partial`,
  `complete_share`; `monitor.stores_retired` capped to the newest 20 (newest first)
  plus `stores_retired_total`; `daily_rows_dropped`.
- **Never silent.** The feed is fitted to its 30,000 bytes by leaving out the oldest
  daily rows (at least 7 stay), counted in `daily_rows_dropped`. A feed that cannot
  be built, fitted or written sets `feed_written: false` and `feed.error` in the run
  record (amended in place when the write fails) and raises the alert; the run
  itself is not failed, and `data/public/feed.json` keeps the last feed written.
- The 30,000 byte limit is unchanged; the feed is made smaller instead.

## D-066 - A slim run log line per run, per-run detail files (2026-12-05, owner request, F1-SCALE, review R-03)

`data/runs.jsonl` held one full record per run, 75 to 91 KB at 117 stores, of which
the per-store reports were about 80 KB: 32 MB a year at 117 stores, 84 MB at 300,
GitHub's 100 MB file limit in about 14 months at 300. The 50 MB check ran in CI only.

- **Slim line.** Each run appends one line with every field the status, feed,
  badges, README, alert, schedule gate, watchdog and the next run read, plus what
  they took from the per-store reports: `published`, `rows_published`,
  `rows_carried` and `summary` (second-source checks and matches, US-dollar proofs,
  blocked stores, rows held back). `detail` names the run's detail file.
- **Detail file.** The per-store reports (`stores`) and reject examples of each run
  are in `data/runs/YYYY/<run_id>.json` (`read_runs(data, detail=True)` merges them
  back). After 60 days the per-request detail (each store's `request_log` and
  `witnesses`) is dropped from a detail file; states, counts and reasons stay. Each
  run looks only at the 14 days before that cutoff.
- **Migration in code, at run time.** The first run after the merge splits every
  full line into its slim line and its detail file (`migrate_runs`, idempotent);
  nobody edits `data/` by hand. Status, feed and badges are the same before and
  after (tested on the committed log: 1,295,731 bytes became 95,635).
- **Size check in the daily run.** Each record carries `run_log.bytes` (runs.jsonl
  with its line) and `detail_bytes`; at 30 MB the alert says so and the run still
  commits. A simulated year at 300 stores, with a half run every tenth day, adds
  about 2.4 MB to `runs.jsonl` (the largest line 20 KB). A detail file is about
  270 KB at 300 stores, about 120 KB once its request detail is dropped: the checkout
  grows by about 45 to 50 MB a year at 300 stores, and no single file comes near a
  limit.
- The retire tool (hide, withdraw, restore) rewrites a run's line and its detail
  file together (`rewrite_run_log`).
- Differs from the review's plan (monthly files, `data/state.json`): one log file
  stays, so the schedule gate, watchdog and workflow steps that read
  `data/runs.jsonl` are unchanged.

## D-067 - The same shop, the whole catalog (2026-12-05, owner request, F1-SCALE, review R-05)

A store could change shop, lose half its catalog or grow five times unnoticed: a
robots.txt redirect rewrote the store's host and only asked for a new US-dollar
proof (D-060); no check compared variant ids; only a drop over 50 % held a store
(lady-white-co: 1,501 to 766 rows in three days, 752 "removed" published), and growth
was never checked (darc-sport: 247 to 1,225 products in one run, 4,500 "new"
events). Amends D-062 and D-056.

- **A host outside the config fails.** A store served from any host other than its
  configured `host` (a robots.txt redirect, even to `www.`) is not read: "not read:
  host outside config (served from X, configured Y)". Its last good prices stay; the
  alert names it; it is not a rate limit (no slower pace, no rest). The owner checks
  the new host and changes `host` in `config/stores.yml`. All 117 stores were served
  from their configured host on 5 Dec.
- **Identity hold.** When under half of the smaller catalog's variant ids are in the
  other (last good against this run), the store is held (`identity:<id>`): another
  shop at the address, or a rebuilt catalog. A store that only shrank or grew keeps
  its ids and is not held for identity.
- **Count moves.** A store's row count moving by more than 20 % either way holds it
  (`rows_drop:<id>` from 20 % instead of 50 %; new `rows_rise:<id>`), from 20 rows
  before. On the committed history this holds 0 to 3 stores a day.
- **Repeat acceptance.** The next run accepts the change, with a note, when it reads
  the same thing again: the same count (within 10 %) for a drop or a rise, the same
  new catalog for an identity hold (at least half of the 25 lowest variant ids kept
  in the hold). Another count or another catalog is held again. The run-wide checks
  and `store_holds:run` (D-062) are unchanged.
- Not built from the review's S-6: the 7-day shrink check, the zero-row flag, "no
  repeat at 0 rows" and "repeat on different days only".

Note for the 157-store branch (`popo/magical-curie-bhb3f4`): its own "D-060" takes
the next free number when it is rebased, D-068.

## D-068 - Growth to 157 stores from recon-011 and recon-012 (2026-12-04, owner request; numbered D-060 on its branch, renumbered when rebased on 6 Dec)

The owner asked for 150 to 160 stores under the same rules (`docs/rules.md`): US small
and medium brands, no giants, no Amazon, no marketplaces; only `no_ban` and
`none_found` Terms, the fail-closed classifier unchanged; the same pace, no proxies;
the 10 categories, thinnest first.

- **Candidates.** 388 US brands never contacted before, from desk research, deduped
  against every domain and name in `checks/candidates.yml`: recon-011 took apparel 93,
  outdoor 66 and audio 33; recon-012 pet 58, coffee & tea 47, home & kitchen 46,
  beauty 33 and tech accessories 12. Two recons in a row (one checks run at a time,
  INC-010) kept each under the 300-minute job limit.
- **Recon (same settings as recon-005 to recon-010).** recon-011: 192 stores, 1,040
  requests, 2 h; 88 passed, 68 of them `ban` (not added), 20 listable. recon-012: 196
  stores, 1,001 requests, 1 h 37 min; 104 passed, 88 `ban`, 16 listable. About one in
  ten candidates is listable, as before: most Shopify stores keep the template's
  "spider, crawl, or scrape" sentence.
- **Content screen.** Four hits reviewed as false positives by exact title
  (`config/screen-review.yml`, D-016): Renogy (a 12 V "cigarette lighter" battery
  box), Saint Frank Coffee (a wine key), Vigilante Coffee and Sparrow Coffee
  ("Bourbon", a coffee variety). Fenix Lighting stays out: one of its "holster"
  titles is not clearly a flashlight holster.
- **Result.** 157 stores (135 `no_ban`, 22 `none_found`), 40 new, none dropped, no
  `ban` store. New per category: apparel 6 (14), audio 6 (16), beauty 4 (16), coffee
  & tea 9 (21), outdoor 9 (19), pet 4 (14), tech accessories 2 (15); fitness (15),
  home & kitchen (11) and toys & kids (16) unchanged. 75 non-Shopify stores join
  `docs/other-platforms.md`.
- **Fix (`sources.py`).** recon-011 recorded a store stopped by http 500 after its
  retries (MartinLogan) as "blocked" with no block marker; the store had no drop
  reason and crashed the ranking. A failed latest run now always drops the store
  (fail closed); the list from recon-001 to recon-010 is unchanged.
- **Shards and budget.** 3 shards (one per 60 stores, D-033) of 52 to 53 stores. Over
  the next 30 daily orders the heaviest shard needs about 297 requests (robots.txt,
  catalog pages from the recon product count, the checks), below the 322 of the
  heaviest 59-store shard now, which took about 16 to 19 minutes; the 38-minute budget
  holds (D-020).
- **Not yet.** 15 stores dropped for 429s (recon-011: 10, recon-012: 5) may have the
  one retry of D-052 from 24 hours after their recon, at the normal pace.
- **Merge gate (review S-4, D-076).** Rebased on `main` on 6 Dec 2026 and kept off
  `main` until 7 green runs in a row: each started on time, at least 95 % of the
  stores published that are not resting or quarantined, no run-wide hold, the feed
  written, the mirror step green. The 40 new stores then enter in two groups of 20,
  on 14 and 16 Dec 2026 (`config/store-start.yml`; a week apart until the owner's
  change of 9 Dec, D-076), so their first-day product pages are spread.

## D-069 - Exempt list for the commit-message check (2026-12-06, owner decision)

`e12d6ea`, the GitHub merge of PR #10, has the PR title as its body; git reads
"F1-RELIABILITY: no more half-store runs" as a trailer, so `commit-messages` failed on
`main` and on every branch holding it. `main` is never rewritten.

- `.githooks/exempt-commits` lists commits by full id; they skip the trailer check
  only, the forbidden-footer check still runs on them. `e12d6ea` is the one entry.
- A commit goes there only for a false trailer already on `main`, never a real one.
- Pull requests still reach `main` as fast-forwards, not with the merge button.

## D-070 - The `.js` memory (2026-12-06, owner decision, review R-07, question 2)

INC-015's last follow-up: on 5 Dec the catalogs held, but 42 of 117 stores were not
updated because their product `.js`, the second source, answered 429 from one runner
and stayed refused. Since 28 Nov the `.js` matched `/products.json` for every product
compared (1,300 products, 5,439 variants). The owner chose the review's option: a
recent match stands in. Amends D-010 and D-063 for the daily run.

- **Kept.** `data/currency.json` keeps, under `js_checks`, each store's latest `.js`
  cross-check (result, date, handle, run). Any mismatch replaces a match. A file
  written before D-070 is seeded once from the run log.
- **Used.** When today's `.js` answers 429 (or the witness class is cooling for the
  runner), the store's `.js` match of the last 7 days stands in: the store is
  published, `js_memory` names the match's date, and nothing more is asked of its
  product pages that day (a due currency re-proof waits, as it does on a refused
  page: "re-proof due ... not done: product .js rate-limited").
- **Never weaker.** Only with a valid US-dollar proof (D-060) and no change signal
  (another host, most prices moved at once); never in recon or checks; a store with
  no match in 7 days still fails as before. A `.js` read today always decides.
- **Shown.** The per-store report (`js_memory`), the run record (`js_memory` count),
  the run summary and feed (`js_reused`, added), the README and the dataset card.
- **Effect on the committed log.** It would have published 42 more stores on 5 Dec
  (evening) and 48 more on 5 Dec (morning): every store lost to a refused `.js` had a
  match of the last 7 days. Fewer requests, never more.

## D-071 - A per-store minimum gap (2026-12-06, owner decision, review question 4)

darc-sport grew to 5 catalog pages and answered 429 (`Retry-After: 60`) on a later
page on most days since 30 Nov; it rests until 12 Dec (D-056). The owner chose a
longer pause inside its paging over retiring or quarantining it.

- `config/store-pace.yml` (kept by hand; `stores.yml` is generated) gives a store a
  minimum gap between its requests: darc-sport 75 s (its `Retry-After` plus a
  margin). The retry backoff stretches by the same factor; the pace memory can only
  make it slower; a gap below the run pace changes nothing.
- Such a store is known slow: its catalog 429s are its own, never a refused runner
  (D-064).
- Measured after its rest: if it is still refused with the gap, retire or quarantine
  it (owner).

## D-072 - Owner answers to review questions 1 and 3 (2026-12-06)

- **Question 1, no.** A shard stopped because its runner was refused (D-064) does not
  hand its unread stores to the next runner of the same run: no second IP after a
  refusal. The honest numbers (D-065) carry the gap. Asked again after 7 runs with
  D-070, with the measured bad shards per day.
- **Question 3, 90 %.** A delivered (complete) day and a green run stay at 90 % of
  the stores published (D-065); below it the alert is raised.

## D-073 - Store health states and quarantine (2026-12-06, owner request "all today", review R-06, S-5)

Builds D-053. Since 28 Nov no run was `ok`; darc-sport rested, failed and rested again
with nobody asked.

- **States** (`health.py`, from the run log after each run, no state file): `healthy`;
  `slow` (published, at a remembered slower pace or a minimum gap); `stale` (not
  published in the last 3 good runs; a held run does not count); `resting` (D-056);
  `quarantined` (not published for 14 days, or listed that long and never published;
  it wins over resting). Simpler than the review's "6 of the last 7": 1 or 2 misses
  keep a store healthy, 3 make it stale.
- **Quarantine.** Read once a week, on the store's own weekday (its currency re-proof
  day); off that day it is "quarantined: ... read on <day>s only", not read, and the
  pace memory learns nothing. It is listed as not updated (with `health:
  quarantined`) and counts against the 90 % floor, but never makes a run partial. A
  clean weekly read makes it healthy again with no owner step.
- **The owner is asked once.** Entering stale or quarantine is one alert line in that
  run only. Entering quarantine writes a proposal and the daily run opens one
  `quarantine` issue: retire (the command is in it) or keep, and a replacement of the
  same category after a recon of the candidate (evidence older than 30 days is
  re-checked). Nothing is retired or replaced automatically.
- **Shown.** The run record (`health`: counts, stale and quarantined stores, entries),
  the feed (`last_run.health`, added; `quarantined` among the stale reasons), the
  alert, the weekly owner check (D-074).

## D-074 - Owner signals (2026-12-06, owner request "all today", review R-09, R-10, S-8)

- **Weekly owner check** (`owner.py`): the Sunday run comments the numbers of the
  week on the `weekly-check` issue (`docs/maintainers.md`, "The weekly owner check").
- **On-time token.** `config/trigger.yml` holds its expiry (2027-02-20: created 22 Nov
  2026, 90 days; set again on renewal). From 14 days before it the daily run opens one
  `token-expiry` issue. A committed file instead of the review's repo variable: it is
  tested and visible.
- **The trigger.** The alert names it when the last 2 slot runs (schedule or
  dispatch with a slot; manual runs are not slot runs) were not started by the
  trigger, once the trigger has started any run.
- **History mirror.** After uploading, the mirror step lists Releases again;
  `releases.missing` names every event file 3 days old or more, and every finished
  month's snapshot from day 4 of the next month, that is not there; they go into the
  alert, and so does a failed mirror step. Not in `status.json` as the review
  proposed: the mirror runs after the data commit, and an alert is what the owner sees.
- The Google Sheet step runs on `main` only.

## D-075 - Terms upkeep (2026-12-06, owner request "all today", review R-08, S-7, question 5)

- **Vocabulary.** Five phrasings that read `no_ban` are bans now: "automated or
  non-human means", "systematically retrieve data" (the Termly template), "extraction
  tools", "a device, software or routine to monitor or copy" pages, "price monitoring
  or competitive intelligence". The fail-closed classifier (D-040) is otherwise
  unchanged; listed stores keep their value until their next reading.
- **Dates.** `config/terms-read.yml` (generated by `python -m pricemon.termsread
  --seed` from `checks/results`) dates each listed store's latest reading; a test
  keeps it complete. A store is due again 90 days after it (first: 26 Feb 2027).
- **Re-read.** The checks workflow stays manual (D-051): the weekly check counts the
  stores due; `termsread --due --request` writes their terms check. After a check,
  `termsread --changes` names every listed store read differently from
  `config/stores.yml`, and the checks workflow opens one `terms-change` issue. The
  owner reviews by hand (D-055); a real ban is retired with `--hide-name`.
- **Question 5** (`none_found` stores): answered with this re-read; no hand reading
  before the 157-store merge.

## D-076 - New stores in groups; the 157-store gate (2026-12-06, owner decision, review R-11, S-4)

The owner chose to prepare the 157-store branch today and merge it only at its gate.

- `config/store-start.yml` (optional) gives listed stores their first-read date;
  `load_stores` leaves out a store whose date is later than the day. A date left as
  a placeholder, or an unknown store, is refused (the run fails loudly, never
  silently). The 40 new stores enter in two groups of 20, a week apart, so their
  first-day product pages (no currency proof yet) are spread.
- **The gate, "7 green runs", defined:** 7 runs in a row on `main`, each started on
  time, each publishing at least 95 % of the stores that are not resting or
  quarantined, no run-wide hold, the feed written, the mirror step green.
- The branch (`popo/magical-curie-bhb3f4`) is rebased on `main` as `f1-157-ready`;
  its decision is D-068.
- **Group 2 on 16 Dec (2026-12-09, owner decision).** Group 2 moves from 21 Dec to
  16 Dec 2026; group 1 stays on 14 Dec. `load_stores` gives 117 stores until 13 Dec,
  137 from 14 Dec and 157 from 16 Dec (`tests/test_store_start.py`). The gate stays:
  7 green runs counted from the 7 Dec run, so the earliest merge is after the 13 Dec
  run. The branch is rebased on `main` (with the grade review, D-078) as
  `f1-157-ready-1209`. HQ fast-forwards `main` on a day after an ok run, never on 14
  or 16 Dec; merged later than 13 Dec, both dates move first (group 1 the merge day,
  group 2 two days after it).
- **Replaced by D-080 (2026-12-09, owner decision).** No 7-green-run gate: the batch
  enters on 10 and 11 Dec 2026, with three stores retired and a first-day fallback.

## D-077 - Review lows (2026-12-06, owner request "all today")

- **R-15:** a repeated drop to 0 rows is never accepted. Not built: "repeat on
  different days only" (a same-day manual run can still accept a repeat at a real
  count).
- **R-17:** a non-USD page is labelled "read today: CAD", not "proven today"; an
  unreadable `pace.json` or `currency.json` prints a warning; the feed's
  product-name test no longer fails on a one-word title such as "Accessories".
- **Not built, kept open:** R-13 (outputs written as one step), R-14 (the retire tool
  refusing while a run is going), R-16 (carrying a challenge halt to later shards
  only when the next shard is challenged too), R-12 (a small state file instead of
  re-reading the run log: the log is 122 KB after D-066), R-18 (repository growth,
  measured at 300).


## D-078 - Grade review of 9 Dec 2026: what changed (2026-12-09, owner request "industry grade")

The audit is `docs/reviews/2026-12-09-grade.md` (37 findings: G-01 to G-31 committed
before any fix, G-32 to G-37 in an addendum before any fix of their section; its
Part 2 lists every fix, the fresh review and what was left). Tests:
`tests/test_grade_*.py`. No store, pace, schedule or guard threshold changed, and
nothing under `data/` was edited.

- **One store's surprise stays one store's (G-01).** A catalog value of an unexpected
  shape (an id that is text or a list, a price of `Infinity`, an id over 63 bits)
  stopped a whole shard, or crashed the run for every store. Prices and ids are
  bounded to 64 bits and rejected where they are read; any other error while reading
  or validating one store fails that store alone ("unexpected error: `<type>` at
  `<file>:<line>`", never the store's own text) and raises the alert even above 90 %.
- **A run is one record (G-10, G-11, G-12, G-16).** A run already recorded as ok,
  partial or held is not processed again (a job started a second time wrote a second
  record). Every shard and the process step list the stores of the run's start date,
  whatever the clock says when their job starts (D-033, D-076). A run that crashes
  before its record is written puts the snapshot, the day's change log, the two
  memories and its detail file back (review R-13, open since D-077). The run log, an
  amended last line, `status.json` and the badges are written whole or not at all.
- **Health counts from the first listing (G-13).** A new store that fails its first
  read has missed one run, not every run since 4 Nov.
- **Public statements (G-03, G-04, G-05, G-07, G-29, G-31).** The dashboard's method
  note and lede say what D-060 and D-070 do, with the latest published run's counts.
  `stores_added` names a store only when no published run has read it since it was
  listed (a store retired and listed again is added again). A feed day's
  `stores_total` is the number of different stores its runs covered. No page calls
  the change log the full history. `compare_at_cents` is described as the data holds
  it. The feed's `schedule` gains `held`; the slot note carries no internal code.
- **The "was" price in the second source (G-08).** The product `.js` check compares
  it too and records the differences (`js_compare_at_diffs` per check, summed in the
  run-log `summary` and in the weekly owner check). Not blocking: amends nothing of
  D-019; whether it blocks is decision 3 of the review.
- **Store text is text (G-02, G-21).** Product and option names are escaped for
  Markdown on the README, handles are percent-encoded in links and in the request
  path; a store could put a link or a heading on the README by naming a product.
- **Workflows (G-14, G-15, G-18, G-19, G-20).** `permissions: {}` at the top of every
  workflow and per-job permissions; no git credentials kept where a job does not
  push; uv pinned (0.13.13) in every `setup-uv` step; `codeql.yml` (Python and the
  workflows); the data commit tries 8 times over about 3 minutes, the shard download 3
  times;
  `SECURITY.md` names the three secrets.
- **Engineering (G-23, G-24).** CI measures coverage (lines and branches) with a
  floor of 88 %. Tests pin the two size budgets at 157 stores: `runs.jsonl` under
  30 MB for ten years, the feed under 25,000 bytes after 60 busy days with 5 stores
  resting. The feed's limit stays 30,000 bytes (D-065); between the two the feed is
  written whole and the alert is raised.
- **Buyer surface (G-26, G-27, G-30, G-32 to G-36).** JSON-LD `Dataset` and
  `SoftwareSourceCode` on the dashboard; `pricemon.dictionary` describes every
  published column and field, rendered into the README and the dataset card and
  tested against the committed files; the README's first screen says when the latest
  run was, how it checked and who runs it; the screenshot and the social preview are
  rendered again and the screenshot is dated; the whole page is inside landmarks; a
  bar is striped only on a day delivered in part; each licence is named once, where
  it applies.
- **After the first fresh review** (Part 2 of the audit). A store's text is escaped
  in the run-alert issue too. A listed store no published run has read is "not read
  yet" on the dashboard. The social preview, the dashboard's lede and its structured
  data no longer say every store gets a second-source check every day: a store's
  prices are published only after one of its products matched a second source, that
  day or in the 7 days before (D-070). The README's headline still says "checked
  every day" (decision 12 of the review). A crash whose undo fails as well is still
  recorded, names the files not put back and leaves no half copy. A price with an
  absurd exponent is no price.
- **After the second fresh review.** Every "www." in a store's text is escaped, not
  only one at a word boundary ("_www.evil.example" became a link), and the escaping
  is tested with cmark-gfm, the engine GitHub renders with (dev dependency
  `cmarkgfm`). A hold's message is escaped in the alert. `stores_added` has one
  meaning everywhere: stores a run published that no run had published since they
  were listed; no page says "for the first time". A price too small to be cents is
  no price, not "free".
- **Left to the owner** (the review's "Decisions for Siddharth"): retiring
  `jones-natural-chews` (no priced row); an event for a "was" price change and a
  stock column on events; making a `.js` "was" price difference blocking; the feed
  limit (30,000) against its budget (25,000) and a cap on the resting list;
  rebasing `f1-157-ready`; repository settings; `og.png`; one name for the monitor;
  whether a day in part should have a repair by "Re-run failed jobs" again (a
  recorded run is final now); the headline's "checked every day".

## D-079 - The owner's answers to the grade review (2026-12-09, owner decision, through HQ)

The answers to "Decisions for Siddharth" in `docs/reviews/2026-12-09-grade.md`. Built on
branch `f1-decisions-1209`, each code change with a test (`tests/test_owner_1209.py`,
`tests/test_grade_budgets.py`, `tests/test_dataset.py`). No pace, schedule or guard
threshold changed; under `data/` nothing changed (the retire tool wrote nothing there).

- **1. `jones-natural-chews` retired (G-06).** `python -m pricemon.retire --id
  jones-natural-chews --reason "no priced products" --on 2026-12-09`, then
  `config/stores.yml`, `docs/sources.md` and `config/terms-read.yml` regenerated: 116
  stores listed on `main`. Its history stays; the next run closes its open rows (it has
  none: every variant was $0) and every surface shows "retired on 9 Dec 2026".
- **2. A `compare_at_change` event and a stock column on events: yes, not now.** The
  plan below, for after the 157-store batch.
- **3. A `.js` "was" price difference blocks the store: yes, after 7 runs of the new
  count.** The switch-on rule below; not switched on.
- **4. One number for the feed: 25,000 bytes (G-24).** `feed.MAX_BYTES` is 25,000, the
  code's limit and the budget at once (it was 30,000 with a 25,000 budget, D-065, D-078).
  Over it the oldest daily rows leave (at least 7 stay), `daily_rows_dropped` says how
  many, and the run raises the alert; a feed that fits raises none, whatever its size.
  `last_run.resting` lists the 20 stores that have rested longest (earliest `since`
  first); `last_run.stores_resting` counts them all. 40 stores resting take no more room
  than 20.
- **5. `f1-157-ready` rebased** as `f1-157-ready-1209` (HQ merges it; D-076 there).
- **6. Repository settings:** HQ sets them (protect `main`, secret scanning with push
  protection, private vulnerability reporting, Dependabot alerts). Nothing in files.
- **7. `og.png` with no store count (G-30).** `scripts/render_media.cjs og` renders it
  (1200 x 630, on the canvas): the name, the home, "US online stores, monitored daily",
  no number. `scripts/make_media.sh` renders it with the other media. It is no longer a
  copy of the steadydata.co case-study picture. The social preview was rendered again
  from the committed data with the new name and "monitored daily" (its "100+" stays).
- **8. Placeholder prices stay out of the README's "biggest moves" (G-31).** A price
  move of more than 5 times or under a fifth (`guard.SUSPICIOUS_HIGH`, `SUSPICIOUS_LOW`)
  is left out of the table, and one sentence says how many; the change log, the
  snapshot and every other file keep it.
- **9. One name: "SteadyData Price Monitor", home https://steadydata.co/live-data/
  (G-37).** `pricemon.NAME` and `pricemon.HOME`, used in the page title (and its
  `og:title`, `twitter:title`, header), the web manifest, the feed (`monitor.title` is
  the name; `monitor.home` added), the dataset card, the Hugging Face and Kaggle card,
  the social preview, `og.png` and `CITATION.cff` (`title`, `url`). The page's
  structured data names the dataset by it, with the home as its `url` and the page and
  the repository as `sameAs`. The page's own address (canonical, `og:url`) is
  unchanged. Not renamed: the repository, the README's heading and its SVG titles.
- **10.** Outside this repository (steadydata.co/live-data a day behind).
- **11. A day in part stays in part:** left as it is (D-078).
- **12. "Monitored daily" instead of "checked every day".** The README's headline, the
  Hugging Face card ("checked once a day", "read every day"), the stores table of the
  monthly release and the social preview. The committed `README.md` and
  `data/README.md` say the new words from the next run on `main`, which renders them.

### The switch-on rule for answer 3

- **What is counted.** `summary.js_compare_at_diffs` in each run-log line (D-078): the
  shared options whose `.js` "was" price differs from `/products.json`, over the day's
  `.js` checks. The first run that carries it is the first run on `main` with D-078
  (9 Dec 2026). The weekly owner check shows the week's total (line 10).
- **When.** After 7 published runs (ok or partial) on `main` that carry the count, in a
  row. Switch it on in the change after the 157-store batch (with the plan for answer
  2), never on a batch day (14 or 16 Dec, D-076 on `f1-157-ready-1209`). A held run
  does not count and does not break the row.
- **Before switching.** List every store with a difference in those 7 runs, from the
  per-store reports (`data/runs/YYYY/<run_id>.json`, `js_compare_at_diffs`), in the
  commit message: from the switch on, such a store is not published on a day it
  differs and keeps its last good prices. That is the intended effect; the owner hears
  of the names before it happens, as with a price mismatch.
- **What changes.** In `fetch._witness_js` a "was" price difference counts like a price
  difference: `w.js = "mismatch"` when `js_compare_at_diffs` is not 0. Everything that
  follows a price mismatch follows it unchanged: the store is not published that day,
  is listed as "second source disagreed", and the `.js` memory (D-070) is replaced by
  the mismatch. The count stays in the run log. Tests: a fixture store whose `.js`
  "was" price differs is a mismatch; one whose "was" prices agree is a match; the
  existing price-mismatch tests unchanged. `docs/rules.md` ("The 'was' price is
  compared too") says it blocks.

### The plan for answer 2 (after the 157-store batch)

Start after the last group of the 157-store batch has had its first run (the answer
said after the 21 Dec batch; group 2 moved to 16 Dec, D-076), and before the first
monthly Hugging Face release that should carry it. Both parts change the published
change log, the Releases files and the dataset from their first day, so they go in one
change, on one day, said in the dataset card and the feed.

- **`compare_at_change`, the ninth event type.** `changes.diff` emits it when a row's
  "was" price changes and no other event of that version says so: not a sale starting
  or ending (`discount_start` / `discount_end` already carry both "was" prices). Its
  columns are those of every event: `old_compare_at_cents`, `new_compare_at_cents`
  (either may be empty), the prices, no `price_change_pct`. Then every version in the
  snapshot starts with an event, and `docs/architecture.md` may say again that the
  change log is the full history. `EVENT_TYPES`, the dictionary, the dataset card, the
  Releases schema (`releases.EVENT_COLUMNS` holds no event list: the event is a value)
  and the feed's `daily[]` (a new count `compare_at_change`, added, never renamed) say
  it; the README's change summary names it. The batch guard is unchanged (it compares
  rows, not events).
- **A stock column on events: `available`.** The row's availability after the event
  (`true`/`false`; for `removed` the last known), so a `new` row says whether it was in
  stock. Added as the last column of `CHANGE_COLUMNS`: old daily files keep their
  columns, readers take a missing column as empty, the Parquet of a day before the
  change has it as null. `releases.EVENT_COLUMNS`, `dataset.py`, the dictionary and the
  dataset card gain it.
- **Not rewritten.** Past change logs and Releases files stay as written (D-047); the
  dataset card says from which day both exist.
- **Tests.** A "was" price move alone gives one `compare_at_change`; with a sale start
  or end it gives none; a `new` and a `removed` carry `available`; a day file written
  before the change still reads; the feed's daily rows count the new event; replaying
  the committed history from the snapshot gives an event for every version start.

## D-080 - 150+ stores from 10 Dec, lifetime-working stores only (2026-12-09, owner decision, through HQ)

Siddharth, 9 Dec 2026 16:56 IST: grow the public monitor to 150+ stores now instead of
after the 13 Dec run, keeping only stores that work for a lifetime: "choose best
lifetime working sites". It replaces the gate of D-076 (7 green runs counted from 7 Dec,
so a merge after the 13 Dec run) and its dates (14 and 16 Dec).

**The reason.** The gate was there to prove the daily run steady at 117 stores before it
grew. Since the INC-015 fix (6 Dec) the runs read 115 or 116 of 117, and every store
that failed on its own since 7 Dec is one of two stores that answer 429 at our pace. The
risk the gate guarded against is those stores and a bad first day of new ones; this
decision takes the first out (they are retired) and gives the second a fallback, instead
of waiting four more days.

- **Evidence first.** `docs/reviews/2026-12-09-store-pick.md`: every store of the
  157-store list with its counts over the 11 on-time runs from 29 Nov to 9 Dec (read,
  failed, resting, 429 responses), the run-wide incident days 3, 5 and 6 Dec (INC-014,
  INC-015) counted apart, and for the 40 new stores their recon (429s and retries,
  crawl-delay, products, variants, `.js` check) and Terms verdict.
- **Three retirements, 9 Dec 2026** (`python -m pricemon.retire`, each with its reason
  in `config/retired.yml`): `jones-natural-chews` (no priced products, D-079); `takeya`
  (6 of 11 runs read; 429 with `Retry-After: 60` on its catalog on 2, 6, 8 and 9 Dec);
  `darc-sport` (2 of 11 read; 429 on its catalog on 30 Nov and 1, 2, 4 and 5 Dec,
  resting since 6 Dec). No proxy, no faster pace: a store that refuses our pace does not
  work for a lifetime. `darc-sport`'s 75 s gap leaves `config/store-pace.yml` (the file
  stays, empty).
- **The 40 new stores.** None had a 429, a retry, a crawl-delay or a stop in recon; all
  stay. `broadsheet-coffee` (Terms not found, the thinnest evidence of group 1) moves to
  group 2, with the four other `none_found` stores.
- **Dates** (`config/store-start.yml`): group 1 (19 stores) from 10 Dec 2026, group 2 (21)
  from 11 Dec 2026. Two groups still spread the first-day product pages (a new store has
  no US-dollar proof yet, D-060). `load_stores`: 114 stores until 9 Dec, 133 on 10 Dec,
  154 from 11 Dec (`tests/test_store_start.py`). **The public list is 154 stores.**
- **Budgets at 154** (`tests/test_grade_budgets.py`): the run log under 30 MB for ten
  years; the feed under 25,000 bytes after 60 busy days, the final count in the fixture;
  time: 3 shards of at most 52 stores, the heaviest needing fewer requests (on the
  recon product counts) than the heaviest of today's 2 shards of 58 or 59 stores, which
  took 12 to 22 minutes of the 38-minute budget (D-020).
- **The fallback** (`run.group_first_day`, `pace.rest_group`). The run on a group's
  first day (10 and 11 Dec) that reads under 95 % of its stores that are not resting or
  quarantined rests the newest group (the stores whose first day it is) for 7 days from
  the next run: not read, the prices that run published kept, shown as "resting (new
  store group)", never as rate-limited. The run says so: `group_first_day` in the run
  record (on every first day, with the share read), a note, and the alert naming the
  stores. No retry storm on new stores; after the rest a clean read ends it, as any
  rest. The owner decides what comes next (retire, or let them in again).
- **Public text.** Every count on the README, dashboard, feed and cards comes from the
  feed and the run record, as now. Nothing says "150+" until the claim rule is met: 3
  runs in a row, each reading at least 95 % of the listed stores (resting and
  quarantined ones counted as not read). The social preview rounds down to hundreds
  ("100+") and the About text stays "100+" until then; HQ changes them after the third
  such run.
- **Merge.** HQ fast-forwards `main` after review, before the 10 Dec 06:17 UTC run (the
  owner's yes given in advance). Merged later than that, the dates move first (group 1
  the merge day, group 2 the day after).

## D-081 - The F1 weekly battle (2026-12-09, owner decision, through HQ)

Siddharth, 9 Dec 2026: every battle-tested public tool runs 1,000+ sites weekly in five
difficulty tiers of at least 150 each. Per-site data is private: the public repository
publishes aggregates only (`proof/`); hosts, per-store rows, failures and logs live in the
private vault repository `steadydata-battles` under `f1/`, written over SSH with the write
deploy key in the Actions secret `BATTLE_VAULT_KEY`, failing closed without it. A battle
reads each store once a week, a few requests, at the daily pace, and records a 429 or a
block as a result: no retry storm, no proxy, no faster pace. Method: `docs/battle.md`.

- **What it is.** `pricemon.battle`: the store list and its tiers (`storelist`), the survey
  (F1's Terms check and recon features for candidates), the read (`runner`: the daily run's
  own `run.fetch_all`, then `normalize_products` and `check_batch`'s store holds, in dry
  run), the outcomes and flags (`outcomes`), the aggregates (`metrics`, Wilson intervals),
  the public folder (`proof`), the leak check (`leaks`), Actions minutes (`actions`), the
  vault (`vault`) and fixture stores (`fakeshop`). `.github/workflows/battle.yml`: Saturday
  20:23 UTC and by hand; shards in parallel, each on its own runner at one runner's pace
  (the daily run's shards stay sequential, D-020, D-033), each job under 30 minutes.
- **Nothing of the daily run changed.** No file under `data/`, no daily workflow, no pace,
  schedule or guard threshold. The battle reads `data/` and `checks/results/` only to build
  its list.
- **The store list, 9 Dec 2026: 160 stores, not 1,000.** From F1's committed evidence (1,658
  hosts read by recon-001 to recon-012, terms-001 and terms-002, and the daily run reports):
  every host whose latest F1 Terms reading is `no_ban`, with its date (27 Nov to 3 Dec
  2026). Tiers: T1 57, T2 1, T3 89, T4 2, T5 11 (`proof/stores.json`). Why so few: F1's
  fail-closed classifier reads about one Terms page in six as `no_ban` (recon readings: 850
  `ban`, 169 `no_ban`, 45 `none_found`): most Shopify stores keep the template's sentences on
  spiders, scrapers or "any device, software or routine". F1 had read 1,658 hosts; at that
  rate 1,000 `no_ban` stores need about 6,300 Shopify stores read, so about 5,000 more.
- **The survey waits for the key.** The candidate pool in the vault (3,134 store-like hosts:
  F1's candidates and recon results, and the store-like candidates of the other battle
  folders) is surveyed by the workflow in mode `survey`, which needs `BATTLE_VAULT_KEY`. The
  secret is not set: the workflow's first run on `f1-battle-1` (9 Dec 2026) stopped at
  "BATTLE_VAULT_KEY missing" before any checkout or store request. At one in six, the pool
  can bring a few hundred more; 1,000 needs a larger pool (owner).
- **First run: not yet (the key).** The local dry run on the 27 fixture stores of
  `tests/fixtures/battle/stores.yml` (one per tier case: big and deeper-than-40-page
  catalogs, variant and sale heavy, CAD and EUR shops, 429 on the catalog, a long
  Retry-After, password, 402, headless, a broken later page, a challenge, a redirect loop,
  another host, `.js` missing, disagreeing or refused, a page without a currency, values of
  an unexpected shape) gives every store the outcome its spec calls for, no crash and no
  bug flag (`tests/test_battle_runner.py`). It found no collector bug. The case the
  `currency_suspect` flag watches for (a shop in another currency whose page shows other
  US-dollar prices than its catalog) was not seen in F1's evidence then; the first live run
  of 10 Dec found it on 2 stores (INC-017, fixed).
- **For the owner: stores known to refuse, read last.** The dry run read 6 fixture stores
  that answer 429 to their catalog with Retry-After 60 (as the daily runs recorded for the
  retired takeya and darc-sport) with 20 other stores. Read as on a first day they
  refused among the others: 7 class-wide catalog slow-downs, 355 s of run-wide pauses, every
  other store read. Given the daily run's pace memory (D-056: twice the delay, last in the
  shard) they refused back to back at the end of the shard: 19 slow-downs, 922 s of pauses,
  and the shard ran out of its 24-minute budget inside one of them. Their 429s never count towards a refused
  runner (D-064), but they do count towards the class-wide slow-down (INC-004, kept on
  purpose: `test_a_slowed_store_s_own_429s_never_count_towards_a_refused_runner`), and the
  slower run-wide interval carries over to the next shard (D-033), a new runner. In the
  daily run this needs 3 such stores still refusing at the end of one shard; it has not
  happened since INC-015 (every run since 6 Dec: 0 class-wide catalog slow-downs, while the
  pace memory held up to 49 stores). Not changed: exempting them would read faster in that
  case. The owner decides: keep, or exempt stores slowed by the pace memory from the
  class-wide slow-down as from the refused runner, or not carry that interval over to a new
  runner. The battle reads every store as on its first day and spreads the stores with 429
  evidence over its shards.
- **The key and the live runs (10 Dec 2026).** The owner added `BATTLE_VAULT_KEY` on 10 Dec.
  Two surveys (`survey-2026-12-10`, 20 shards, 493 Actions minutes; `-r2`, 11 shards, 270
  minutes) reached 1,735 candidates of the pool with F1's Terms check: 166 more `no_ban`, of
  which 47 had no Shopify catalog. The list grew from 160 to 269 stores (T1 84, T2 5, T3
  110, T4 60, T5 10); the pool is nearly spent (what is left is due again in 90 days), so
  1,000 needs new candidates. The surveys found four faults of the battle's own tooling,
  each fixed with a test: a recon cut by the budget counted as "not Shopify", blocks and
  refusals were left due (now recorded and not asked again for 90 days, and hosts the
  other battle folders recorded as protected are left out), a vault push that gave up
  under 20 concurrent pushes, and a second survey on the same day writing over the first's
  private results (the battle's re-run had the same fault, fixed before it published).
- **The first battle runs (10 Dec 2026).** `battle-2026-12-10` read all 269 stores in 10
  shards (140 Actions minutes, the slowest shard 22.1 minutes): ok 192 (71.4 %, 95 %
  interval 65.7 % to 76.4 %), held 31 (29 by the content screen), wrong currency 27,
  rate-limited 14, partial 5 (more than 40 catalog pages), no crash, no unclassified reason,
  2 `currency_suspect` flags: INC-017, fixed in the daily path. The re-run after the fix,
  `battle-2026-12-10-r2` (130 minutes): ok 193 (71.7 %, 66.1 % to 76.8 %), the 2 stores held
  as wrong currency, no flag, no crash. The 32 content-screen holds of the re-run go to the
  next run's review queue in the vault (the titles that fired, a label each; the owner has
  the final say).
- **Public and private.** `proof/` and `docs/battle.md` name no store; the leak check
  (`python -m pricemon.battle.leaks`, `tests/test_battle_leaks.py`) fails on a host in a
  battle file or a vault host in any public file (except the stores F1 itself made public).
  Run with the vault on 9 Dec 2026: no finding.

## D-084 - A clean daily list and a dashboard that reads true (2026-12-12, owner order, through HQ, task F1; Part A)

Siddharth, 12 Dec 2026: "For daily monitoring we need the best websites, without any
restrictions, running every day" and "the live dashboard has many problems". The
restrictions stay exactly as they are: Terms `no_ban` or `none_found` only, robots.txt
always obeyed, no proxy, no faster pace, a 429 recorded and never hammered. Nothing below
weakens an accuracy check, the pace or robots.

- **Three retirements, 12 Dec 2026** (`python -m pricemon.retire`, reasons in
  `config/retired.yml`): `advanced-elements` (429 at our pace, retries exhausted, on its
  first two days, 11 and 12 Dec; a store that refuses our pace does not work for a
  lifetime, D-080); `assault-fitness` and `richer-poorer` (moved to another address,
  D-082; they come back only through the trial lane of Part B). `config/stores.yml`,
  `docs/sources.md` and `config/terms-read.yml` regenerated as their headers say; the
  `advanced-elements` line leaves `config/store-start.yml`. **The public list is 151
  stores** (`tests/test_store_start.py`, `tests/test_grade_budgets.py`).
- **A rows rise publishes when it is backed, not when its count repeats.** Before, a
  rise was accepted when the next run read the same count (within 10 %, D-056); a store
  that keeps growing (`saint-frank-coffee`: 95 published, 120 read on 12 Dec) held every
  day. Now a rise over 20 % still holds on its first day, and the hold keeps the 25
  lowest new variant ids and their count (`new_ids`, `new_count`; ids only, no personal
  data). The next run publishes the store when (1) every kept id is read again and (2)
  that run's daily `.js` check matched a product that is new since the last good data,
  with dollars proven by that check (not a stored `.js` answer). The daily `.js` order
  puts new, non-trade products first for a store whose catalog rose (`fetch.witness_order`),
  so this costs no extra request. The run record says `rows_rise_confirmed` (store,
  rows before and now, the ids seen again, the matched product). The count need not
  repeat: a store still growing is published once its new rows are confirmed. A rise
  the second source does not back keeps holding; a different set of new ids is a new
  rise, held once again. Drops, identity, currency, reject and suspicious holds work
  exactly as before.
  **Why not a same-day match on several new products:** it would need more product
  pages per store on the day of the rise (more requests at the same pace, a longer run)
  and would rest on one read of a catalog in the middle of a change. Two runs a day
  apart with the same new ids, plus one new product proven by the second source, use
  only requests the run already makes. `saint-frank-coffee`'s 12 Dec hold was written
  before ids were kept, so it holds once more on 13 Dec (with ids) and can publish on
  14 Dec when backed.
- **Dashboard** (`src/pricemon/site.py`, checked by `check_page` on every build and by
  `scripts/check_site_layout.cjs` at 1280 and 390 px wide):
  - "Changes in the latest run", with its date and "N of M stores"; when the newest run
    was held, the newest run that published, named as such.
  - The stores table and the README store table list today's stores only. One line
    under each: "N stores left the list since 4 Nov 2026; their history stays in the
    data", linking this file. No "Store #n" on the dashboard, README, cards or feed text
    (ids stay inside the data history); the feed's retired entries that were shown under
    a number now say "(shown without its name)". The feed gains no field and loses none
    (`steadydata.feed/v1`); steadydata-site builds on it.
  - Charts: range buttons 7D / 1M / All, 1M checked by default and drawn by CSS alone (no
    JavaScript). The store-count step labels became one wrapping line under the axis,
    "Stores read: 27 Nov: 71 · 28 Nov: 117 · …", each the stores read that day, the
    newest the same number as the headline; nothing is positioned on the axis, so labels
    cannot overlap each other or it.
  - Every labelled bar carries its words for screen readers and crawlers ("2 Dec: 6,115
    price rises"); unlabelled bars are hidden from them.
  - "Daily runs complete" leads with "Last 7 days: X of 7", the all-time count under it,
    and the on-time line from the schedule and the run records ("27 of 27 scheduled runs
    on time since 22 Nov (4 a day on 26-27 Nov)").
  - Recent changes: at most 3 rows per store and 60 in all, newest first, with a link to
    the full change file and the daily logs.
  - The status pill says why: "Latest run 12 Dec 2026, 06:17 UTC: 150 of 152 stores
    (1 rate-limited, 1 held by a check)".
  Every number comes from the data (`tests/test_dashboard_clean.py`).

## D-084 (Part B) - The daily list keeps itself clean (2026-12-12, owner order, through HQ, task F1)

The owner is never asked per store. This replaces D-073's "nothing is replaced
automatically" for the daily list only; a quarantined store is now benched like any other
store that misses 2 runs. The restrictions do not change (Part A).

- **f1-battle-1 merged** (a normal merge, after review): its daily-path change (INC-017: a
  converted page whose prices differ from the catalog proves no dollars) only tightens a
  check; the battle workflow has its own concurrency group, a Saturday slot, no `data/`
  write, read-only public checkouts and fails closed without `BATTLE_VAULT_KEY`; its tests
  pass on top of Part A. Its trial-lane code is reused below.
- **The trial lane** (`pricemon.trial`, `.github/workflows/trial.yml`). A store joins the
  public list only after 5 clean trial reads in a row, one a day. A trial read is the
  battle's dry-run read (`run.fetch_all`: robots.txt, the daily pace, every retry rule,
  empty memories so the dollar proof and the second source are read each time), after the
  public run of the day is over (its record is in `runs.jsonl`; the job starts when the
  daily workflow completes, with an 11:43 UTC fallback), on its own job, concurrency group
  and runner; it writes nothing public. Clean means: outcome `ok`, no retry, no 429, 401
  or 403 answer, no deferred second source, no hold or flag (a redirect to another host
  is a hold), dollars proven that day and the product `.js` read and matched. At most 20
  stores on trial; a benched store waits for a place. The list and per-store results live
  only in the vault (`steadydata-battles`, `f1/trial/state.json`, `reads/`); the job log
  prints counts, the collector's per-store lines go to the vault.
- **Bench and swap** (`pricemon.lineup`, the daily workflow's `lineup` job, before the
  shards read). A listed store not published on the last 2 runs for a reason of its own (a
  429, a block, a move, a hold not cleared, dollars not proven, a rest, a quarantine) is
  benched: off the list from that run, its live rows closed like a moved store's, its
  history and name kept, journaled in `data/lineup.json`, and back on the trial. The next
  graduate of its category, else the most reliable graduate (most clean reads), takes its
  place in the same run. A run that was held or failed, whose edge throttled a request
  class, halted or was refused, and a store not reached by the run (time budget, an
  unfinished shard, a new store group's rest) count for no store; both of the last 2 runs
  must count. Under 150 listed with no graduate ready, the run record's `lineup.alert`
  raises the alert. The job reads the vault read only and fails open: without the key or
  on any error the committed list is read.
- **Graduates also fill free places** up to 154 stores, the budgets of D-080 (run time,
  feed size, run log), categories with the fewest stores first. **Why:** the owner wants
  the best stores read every day; 151 leaves 3 places the budgets were proven for, and a
  graduate has 5 clean reads, more evidence than the D-080 groups had on their first day.
  A graduate's Terms reading must be at most 30 days old when it joins, else it waits for
  the survey to read it again.
- **Names.** A store's name is public only from the run it joins (`data/lineup.json`, the
  run record, the store table). The trial's public numbers are counts only: on trial,
  waiting, graduates waiting.
- **The seed** (vault `f1/trial/`, branch `f1-daily-clean-1212` of the vault, merged with
  this): 17 stores met the bar of 12 Dec (Shopify, US, USD, Terms `no_ban` within 30
  days, robots.txt allowing catalog and product pages with no Crawl-delay over our pace,
  `ok` in both battle runs of 10 Dec with no 429, retry or block and the second source
  matched, 30 to 5,000 variants and at least 80 % priced, not a marketplace, never
  retired, moved, banned or jlab). 15 are seeded: 7 apparel (the category that lost a
  store), 2 beauty, 2 coffee and tea, 2 home and kitchen, 2 toys and kids; the 2 largest
  home and kitchen catalogs wait. No outdoor or fitness store met the bar; the weekly
  survey and battle look for more.
- **Public text.** "How the store list stays clean", under the store table of the
  dashboard and the README, from `data/lineup.json` (`lineup.clean_list_text`). The "150+"
  claim rule (3 runs in a row reading at least 95 %) is unchanged.
- **Tests on a fake clock** (`tests/test_lineup_trial.py`): a graduate joins on day 6 and
  is named only then; two own misses bench a store and a graduate of its category
  replaces it in the same run; six kinds of run-wide incident bench nobody; the trial job
  changes no public file, reads nothing before the public run is over and logs counts
  only; the lineup job writes counts only of the trial and keeps the list without the
  vault.

## D-085 - saint-frank-coffee held on 13 Dec; Part B on main; private errors stay private (2026-12-13, HQ task F1, branch `f1-partb-1213`)

- **Why the 13 Dec run held saint-frank-coffee, by its own record.** Run 20261213T061709Z
  (code `dd6649b`, Part A live) held it "rows rose from 95 to 120" (last published 11
  Dec). Part A publishes a rise when (1) every new variant id kept by the previous hold is
  read again and (2) the day's `.js` check matched a product that is new since the last
  good data, with dollars proven. (2) was met: the check matched product 9852728443127,
  which has no row in the live data (`data/latest/snapshot.csv`, 95 rows of the store),
  `js: match`, `js_memory` none, currency proven. (1) could not be: the hold it compared
  with is the one of 12 Dec (run 20261212T061712Z, code `cb8e161`, before Part A), which
  kept no ids. That is the case Part A wrote down ("holds once more on 13 Dec (with ids)
  and can publish on 14 Dec when backed"), and `rise_backed` returned None as designed.
  **Not a bug: the rise was not yet confirmed.** The 13 Dec hold kept its 25 ids, so the
  rule can back it from the next run. `tests/test_saint_frank_1213.py` checks both days
  with the real ids and product of those two records.
- **What Part B does with it.** The `lineup` job runs before the shards read. On the next
  run after this merge it sees two countable runs (12 and 13 Dec, both partial, no edge
  throttle, no refused runner) with saint-frank-coffee unpublished for a reason of its own
  ("held by a check"), so it benches it before it is read: off the list from that run, its
  live rows closed, its history kept, back on the trial lane, where a read compares with no
  earlier data and so cannot hold for a rise. It comes back after 5 clean trial reads. The
  owner's rule (2 own misses in a row) is applied as written, with no exception for a hold
  that might clear the next day. With no trial graduate ready (the trial reads only once
  Part B is on `main`), the list is 150, not under 150, so no alert; a graduate of
  `coffee_tea`, else the most reliable one, would take its place in the same run.
- **Part B on `main`.** `f1-daily-clean-1212` (with `f1-battle-1`) merged onto `main` at
  `3c4a53c`, cleanly: `site.PAGE_URL` stays `https://monitor.steadydata.co/`, the logo
  links to steadydata.co, the user agent stays `+https://steadydata.co/bot`, and the
  README and dataset-card templates keep `main`'s text plus Part B's section.
- **Public and private, checked.** The battle's public files (`proof/README.md`,
  `proof/history.csv`, `proof/stores.json`, `proof/runs/*.json`, `proof/trend.svg`) hold
  counts by tier and category only: no host, store id, reason or label, in the files and in
  every commit of them; the fixtures use `.example` hosts. Hosts, per-store rows, the
  review queue and its labels are only in the vault (`steadydata-battles/f1/`). One gap was
  found and closed: an error raised during a battle, survey or trial read escaped the
  redirect of the collector's lines, and Python printed its traceback, text included, to
  the public job log; an error's text can hold a host, a store id or a URL.
  `battle.vault.quiet` now writes the traceback to the private log and lets out only the
  error's type; the shard, survey shard or trial job then exits 1 with a one-line reason
  (the trial records no read for that day). `tests/test_battle_private_errors.py`.
- **The 150 floor.** `tests/test_saint_frank_1213.py` runs the lineup on the real list for
  every mix of 0 to 5 benched stores and 0 to 6 graduates: the list is under 150 only when
  every graduate has joined, and then the run says so.

## D-086 - Uncertain stores leave F1; simple stores refill it to 158 (2026-12-13, owner's order of 15:13 IST, through HQ, branch `f1-partb-1213`)

Siddharth, 13 Dec 2026: "Remove uncertain sites from F1. Our 150+ trust depends on this
repo, and it is simpler than the super-app, so use simple sites too, to keep quality and
quantity." The restrictions do not change (Terms, robots.txt, pace, no proxy).

- **Uncertain**, in the owner's words: a listed store that, in the last 14 runs, had a
  429, a block, a hold, a move or redirect, a currency doubt, or missed being published
  for a reason of its own. `pricemon.uncertain` reads it from each run's detail file
  (`data/runs/<year>/<run>.json`). **A run-wide incident counts for no store**, as in
  Part B's bench (`lineup.countable`): the runs of 3, 5 (twice) and 6 Dec 2026 06:17 were
  INC-014 and INC-015, our own pace making the shared Shopify edge answer 429 to most
  stores at once (a halted shard, a time budget, `witness` throttles of 10 and 17).
  Counted, they would take about 100 stores off, each of which then read clean in every
  run since. The 10 runs that count (2, 4, 6 at 07:39, and 7 to 13 Dec) name four
  listed stores; the stores behind the partial runs of 8 to 12 Dec (`darc-sport`,
  `takeya`, `advanced-elements`, `assault-fitness`, `richer-poorer`) were retired
  already.
- **Four retired on 13 Dec 2026** (`python -m pricemon.retire`, names kept, never shown
  as a number, journaled in `config/retired.yml` and in `data/lineup.json`):
  `saint-frank-coffee` (held on 12 and 13 Dec, rows 95 to 120, the rise not yet
  confirmed; this replaces the bench of D-085), `albany-park` (currency doubt on 8 Dec:
  prices moved on 1,648 of 1,757 variants at once), `gir` (8 Dec: 153 of 197), `onsen`
  (6 Dec at 07:39: 271 of 317). Dollars were proven again each time and the stores were
  published, but a currency doubt is on the owner's list. `config/stores.yml`,
  `docs/sources.md` and `config/terms-read.yml` regenerated; `saint-frank-coffee` leaves
  `config/store-start.yml`. 147 stores remain.
- **Who may join straight away.** Part B's bar (Shopify, a US shop in US dollars, Terms
  `no_ban` read within 30 days, robots.txt allowing `/products.json` and product pages
  with no Crawl-delay over our pace, 30 to 5,000 variants, not a marketplace, never
  `jlab`, never retired or moved) and both runs of the battle of 10 Dec 2026 read clean:
  `ok`, no retry, no 429, 401 or 403, no hold or flag, dollars proven that day, the
  second source matched. 27 stores of the vault's list pass. **Simple** is read strictly:
  F1's own public records must show no rate limit or block for the store either. That
  keeps out 8 of Part B's 15 trial seeds (`docs/sources.md`: a Cloudflare challenge for
  OUAI, Native and Homecourt in recon-001 and recon-006; a 429 for SEY, Bella Luna,
  PicassoTiles and Solid & Striped; a retry counted as a 429 for Girlfriend Collective)
  and OluKai and Kassatex (recon flagged a product name for the content screen, not
  reviewed). They go through the trial. The vault's "other" pool label is no F1
  category; four of those stores sell bikes and outdoor gear and join as `outdoor`, the
  category that lost `advanced-elements`; the rest (yarn, notebooks, garden seeds, 3D
  printing filament) fit no category and stay out.
- **Eleven joined on 13 Dec 2026** through `data/lineup.json` (`via: battle`, each with
  its evidence: both battle runs, rows read, the Terms run), the path of Part B's
  graduates, so the store list stays generated from recon evidence. Categories that lost
  stores first: home and kitchen (lost 4 in December): `the-citizenry`, `riley-home`;
  outdoor: `rad-power-bikes`, `priority-bicycles`, `quest-outfitters`, `gill-marine`;
  coffee and tea: `mem-tea-imports`; apparel (lost `richer-poorer`): `earth-runners`,
  `lems-shoes`, `taos-footwear`, `freda-salvador`. No fitness or pet store passed. Their
  names and hosts are public from today, as a graduate's are; their Terms dates are read
  from `data/lineup.json` (`termsread.read_on_all`), so none is due a re-read. A joined
  store is listed from its join day (`load_stores`), so the list's history holds.
  **158 listed**: apparel 17, audio 16, beauty 16, coffee and tea 21, fitness 13, home
  and kitchen 9, outdoor 22, pet 13, tech accessories 15, toys and kids 16.
- **The buffer.** `lineup.MAX_LISTED` is 160 (was 154): graduates fill free places up
  to 160, so 150 or more publish on a day 2 or 3 stores miss. Budgets at 160
  (`tests/test_grade_budgets.py`): still 3 shards, of at most 54 stores (the 3-shard runs
  of 11 to 13 Dec read 50 to 52 stores a shard in 11 to 18 minutes of the 38-minute
  budget); on the recon model the heaviest shard of the 158-store list over 30 daily
  orders needs 236 requests, fewer than the heaviest shard of the 2-shard runs of 7 to 9
  Dec (244, read in 12 to 22 minutes); the run log and the feed stay under their limits
  at 160. The slot job's shard count includes the joined stores (`schedule.listed_count`).
- **Expected published.** In the 8 runs that count since 6 Dec 07:39, every one of the
  147 kept stores was published each run (the stores of 10 and 11 Dec from their first
  day), and the 11 new stores read clean twice in the battle: 158 on a
  plain day; on a day 2 or 3 stores miss, 155 or 156; 150 still publish with 8 misses.
  On the first day each new store's US-dollar proof reads one product page (D-060): 11
  more requests.
- **Trial seeds** (vault `f1/trial/state.json` on its branch `f1-daily-clean-1212`,
  unchanged): the 6 seeds that joined (`earth-runners`, `lems-shoes`, `taos-footwear`,
  `freda-salvador`, `the-citizenry`, `mem-tea-imports`) leave the trial on its first
  read (`trial.sync` marks a listed store joined); 9 stay on trial: `solid-striped`,
  `girlfriend-collective`, `picasso-tiles`, `bella-luna-toys`, `sey-coffee`, `ouai`,
  `native`, `homecourt`, `olukai`. Each joins only after 5 clean reads in a row.
- **The battle's leak check** (`battle.leaks.f1_public_hosts`) now counts the hosts of
  `data/lineup.json` (joined and benched stores) as made public by F1: without it the
  first graduate, or these eleven, would have failed the battle's publish job. Checked
  with the vault: 0 findings.
- **Public text.** "How the store list stays clean" says a store joins after 5 clean
  trial reads, or both reads of a weekly battle for a store with no rate limit or block on
  record, and counts joins by way and the stores taken off (benched or retired). The
  "150+" claim rule of D-080 is unchanged.
- **Watch, not retired:** `innersense-organic-beauty` (8 Dec), `nanit` (2 and 4 Dec) and
  `the-honest-kitchen` (4 Dec) had a product page whose JSON-LD price differed from the
  catalog's. That is not on the owner's list (it is recorded and not blocking until the
  switch-on rule of D-079); HQ may add it.
- Tests: `tests/test_d086_clean_list.py` (the four are exactly the uncertain stores of the
  runs of 2 to 13 Dec; a run-wide incident counts for no store; every kind of doubt; the
  eleven and their evidence; 158 and every category kept; Terms dates; the leak check;
  the public text), `tests/test_saint_frank_1213.py` (the 14 Dec lineup benches nobody;
  never under 150 while a graduate waits), `tests/test_store_start.py`,
  `tests/test_grade_budgets.py`, `tests/test_shards.py`.

## D-087 - No blank day: a run-wide check holds its stores, one same-day retry (2026-12-13, owner's order of 15:40 IST, through HQ, branch `f1-partb-1213`)

Owner's order: "1 Dec's held day is a disaster for us because this data is on our home
page; it must never happen again." No blank day on the dashboard or the public feed,
ever; every check exactly as strict; one automatic retry the same day for a run-wide
transient cause; tested with 1 Dec's run.

**What 1 Dec was.** Run `20261201T061714Z` read 116 of 117 stores (darc-sport failed on
429s) and was held whole by one store's rows drop, `rows_drop:pebblebee` (61 to 12
rows), under the rule of the time: any hold held the run. `published` was `[]`, the
feed kept 30 Nov and left 1 Dec out of `daily`, and the dashboard drew 1 Dec as an
empty column ("held: nothing published"). D-062 (5 Dec) already made a store's hold
hold that store only; what was left were the run-wide checks, any of which still held
every store, and a held day that was still drawn empty. Since 5 Dec no run was held.

**1. A run-wide check holds the stores it points to; a whole-run stop only for a proven
run-wide fault (`pricemon.guard`).**

- Every check and every limit is unchanged: store holds (D-062, D-067, D-084) and the
  run-wide checks `rows_drop:run` (20 %), `suspicious:run` (5 %), `mass_change:run`
  (90 %), `currency:run` (non-USD pages on 2 stores or more) and `store_holds:run`
  (store holds on more than 20 % of the stores read, at least 3).
- What changed is what a run-wide hold holds. It points to the stores whose own
  figures fail it: their own rows drop, suspicious share or unexplained share over the
  run-wide limit; for `currency:run` the stores showing non-USD pages and every store
  whose US dollars this run did not prove with a product page of its own (a reused
  proof is not enough while the runner's location is in doubt); for `store_holds:run`
  the held stores. Those stores keep their last good rows, carried with the date they
  were read (status `held`, `last_ok_at`, `rows_carried`, exactly like a store hold);
  the stores that passed every check publish, and the run is `partial`.
- The stores that publish then pass every run-wide check themselves, at the same
  limits: a share over a group is never above its largest member's, so taking out the
  stores over the limit leaves a group under it. The guard checks this again on the
  stores left; if one check still fails there, the hold is a fault.
- **A proven run-wide fault** holds the whole run: one run-wide check pointing to more
  than half of the stores read (`RUN_FAULT_SHARE` 0.50; for `currency:run`, more than
  half showing non-USD pages), or more than half of the stores read held by any check
  together. That is the parser, the currency check or the runner failing across most
  stores, the owner's examples. The run record says which: `guard.contained` (each
  run-wide hold that held only its stores, with them) and `guard.faults`.
- The owner still hears of every hold: a contained hold holds stores, and any store
  hold raises the alert (D-062). Repeat acceptance (D-041, D-056) is unchanged and
  applies to a fault's run-wide rows drop as before.

**2. A held run shows the last good run, labelled, never an empty slot.**

- The label is built from the run records only (`outputs.held_label`): "Held for a
  check · last good data <date of the last good run> · next run <time>". The next run
  is the record's new `next_run` (`at`, `why`: the retry, or the next daily slot);
  records before D-087 use the next daily slot after the held run.
- **Feed.** Every finished run writes the feed now, a held run too. Its fields stay
  the last good run's (`last_run`, `checks`); the new `held_run` says the newest run
  was held, with the label, the last good run, `next_run_at` and the checks. A day
  whose runs were all held stays in `daily` with `held: true`, zero changes, the last
  good run's `rows_live`, `last_good_data` and `label` (additive, `steadydata.feed/v1`).
  1 Dec is now in the feed's history: "Held for a check · last good data 30 Nov 2026 ·
  next run 2 Dec 2026, 06:17 UTC". A crashed run still writes no feed.
- **Dashboard.** The status line of a held run is the label. A held day's column is
  drawn hatched in every chart, titled with the label, and listed in each chart's
  "Numbers by day"; the changes section names the newest run as held for a check, with
  its reasons and the label; the store table shows the last published run's states as
  before. `status.json` adds `last_run.held_label` and `last_run.next_run_at`.

**3. One retry the same day (`retry.yml`, `pricemon.schedule retry`).**

- A slot run (the on-time trigger, the schedule or the watchdog; never a manual run)
  is run once more when it ended: held by a fault that is the runner's (`currency:run`:
  the runner's location, D-006); crashed; or with under 150 stores published
  (`MIN_PUBLISHED`, the list's floor) for a run-wide transient cause: a shard halted
  (time budget, edge throttling), a runner refused, a shard that did not finish, or
  network errors on 3 stores or more. A cause of the stores' own (their own 429s, a
  store's check) or a data check is not retried: the retry would read the same.
- When: about 90 minutes after the run ended (`RETRY_AFTER`). GitHub runs no job that
  waits that long within the 45-minute rule (D-020), so `retry.yml` looks at 08:23,
  09:07 and 10:13 UTC and starts the retry at the first look at which it is due (up to
  25 minutes early): a run that ended at 06:51 is retried at 08:23. A look does nothing
  while a daily run is queued or going. If GitHub starts a look late, the retry starts
  late the same day, never on another day: the retry's gate runs it only for the
  current slot.
- Never more than one a day: the retry is dispatched with `by=retry` (recorded in
  `dispatch.by`, and its run name ends ", retry"); `retry.yml` does not start one when
  either shows a retry for the day; the retry's own gate (`gate --by retry`) checks the
  run log again and fails closed; and a retry covers its slot for the watchdog
  whatever its end, so no third run follows a retry that crashed. A slot with no run
  recorded at all is the watchdog's (INC-007), not a retry.
- The retry is an ordinary run: same pace, same 429 handling (D-063, D-064), same
  checks. For the daily list's bench (D-084 Part B) one run counts per UTC day, the
  day's last (`lineup.day_runs`): a retry never makes a second miss of the same day.

**4. Tested** (`tests/test_d087_no_blank_day.py`). The repo keeps what 1 Dec read per
store (its detail file: 117 statuses, variant counts, currencies, `.js` checks) but not
its rows, so the test rebuilds a run of the same shape from that file (each store's
row count capped at 40 to keep it fast; pebblebee its real 61 and 12):

- the guard holds `rows_drop:pebblebee` and pebblebee only, no fault, 115 stores free;
- the whole pipeline then publishes 115 of 117 (`partial`), pebblebee and darc-sport
  carried with 30 Nov's date, the alert raised, the feed's 1 Dec row 115 of 117, no
  held or empty column on the dashboard;
- 1 Dec with two stores showing CAD (a `currency:run`, which before D-087 held all
  117): 113 published, the two carried;
- 80 of 117 showing CAD (a proven fault): held, and the feed, `status.json` and the
  dashboard show "Held for a check · last good data 30 Nov 2026 · next run 2 Dec 2026,
  06:17 UTC";
- the committed history: 1 Dec is in the feed's `daily` with that label, and no date
  between the first and the last daily row is missing;
- the guard's split: a suspicious run held on its 3 stores and published on the other
  7, which then pass every run-wide check; the same check over most stores is a fault;
  store holds on 3 of 10 contained, on 6 of 10 a fault; CAD on 2 of 4 contained, on 3
  of 4 a fault;
- the retry: which runs are retried and which not, 90 minutes after the end, never
  twice, the gate, a crashed retry covering its slot, a look before the retry is due,
  the next run, the bench counting one run a day, and `retry.yml` matching
  `RETRY_CRONS`.

Updated tests whose contract changed: a held run's status line, changes lede and chart
columns (`test_dashboard_clean.py`, `test_partial_day.py`), a held run writing the feed
and a held day in `daily` (`test_feed.py`), and `retry.yml`'s permissions
(`test_grade_security.py`).

## D-088 - Red means nothing was published; the site refreshes after each published run (2026-12-17, HQ task F1, IDEA-1213-01 and FX-1213-02, branch `f1-next-1217`)

**Part B, IDEA-1213-01.** A partial run (stores held or not read, the rest published)
ended red on the Actions page, as a crash or a held run did, so red no longer meant
broken: the run of 15 Dec 2026 06:17 published 157 of 158 stores (one held by its rows
drop) and showed "failure".

- **Who reads the run's end, listed first.** None reads the colour:
  - the watchdog (`watchdog.yml`, `schedule check`): the run log; a partial run covers its
    slot (`COVERING_STATUSES`); the Actions API only for runs queued or going;
  - the same-day retry (`retry.yml`, `schedule retry`, D-087): the run log (status,
    stores published, the cause of a shortfall) and the run names (", retry"), never the
    conclusion; a partial run with 150 or more published is not retried, as before;
  - the slot gate of `daily.yml`: the run log;
  - the trial lane (`trial.yml`): `workflow_run` `completed`, whatever the conclusion;
  - the lineup job and `pricemon.uncertain`: the run log and its detail files;
  - the fleet digest: the data commit line `data: run <id> (partial)`, unchanged;
  - the battle's minutes count (`battle.actions`) reads the battle's jobs, not the daily
    run's;
  - steadydata.co: the public feed only;
  - docs: `docs/architecture.md` said "fails the job (GitHub's failure email)"; updated.
    The INC entries are history and stay.
  No reader needs the red to act, so Part B went ahead.
- **The rule.** The daily job ends red only when nothing was published: the run crashed,
  was held or did not finish, its data commit did not complete, or its public feed was
  not written (`pricemon.alert.conclusion`, run by the step "Did this run publish?"
  after the data commit). A run that published with an alert (a partial run, or an ok
  run with any other alert) ends green with a `::warning::` line and a line in the run's
  summary, such as "run 20261215T061715Z (partial): 157 of 158 stores published, 1 held
  by a check". Fails closed: no answer from the check is red when an alert was raised.
- **Unchanged.** Every check and its limits; the run-alert issue and its comment;
  `data/status.json`, `data/runs.jsonl`, the badges, the feed and the data commit line
  say partial exactly as before. What changes for the owner: GitHub's failure email comes
  only for a red run; a partial run is told by the run-alert issue comment.

**Part A, FX-1213-02.** The page text of steadydata.co was 10 to 20 hours behind F1 on
four days in a row: the site's `refresh.yml` (repository `steadydata-site`, schedule
`30 6-12 * * *`, with `workflow_dispatch`) fired once a day, in the evening, because
GitHub starts schedules late (INC-009).

- A new job `site` in `daily.yml`, after `run`, on `main` only: when the run published
  (ok or partial, as above) and pushed a new data commit, it waits about 5 minutes (the
  raw file cache the site reads the feed through) and starts the site's workflow once:
  `gh workflow run refresh.yml -R siddharthkumarx/steadydata-site --ref main`, with the
  repository secret `SITE_DISPATCH_TOKEN` (fine-grained, `steadydata-site` only, Actions
  read and write). Never after a held run, a crash or a re-run that committed nothing.
- No secret, or a refused call: a `::notice::` line; the step cannot fail the run
  (`continue-on-error`, every path ends 0), and the site keeps its own schedule.
  `steadydata-site` is not changed (the Repos desk owns it). The owner's steps for the
  token: `docs/maintainers.md`, "Site refresh".
- Tests: `tests/test_d088_green_partial.py` (published or not for every end, the real
  partial run of 15 Dec, the step's colour in bash, every reader, the commit line, the
  site job's condition, permissions and one call, no secret and a refused call as
  notices with stand-in `gh` and `sleep` commands, the documents), `tests/test_grade_security.py`
  (the new job's permissions, the secret named in `SECURITY.md`).

## D-089 - Music gear: no store passes the bar yet (2026-12-17, HQ task F1, Board hq-1212-34, branch `f1-next-1217`)

Board hq-1212-34: music and pro-audio stores are the largest cold-email niche (88 leads);
real F1 rows on music gear would let those emails show real data. The order: list the
battle stores that sell guitars, pedals, keyboards, drums, pro audio or DJ gear and pass
D-086's bar; at least 5 make a new category `music_gear`; fewer join or wait as D-086
says, near-misses go to the trial; never a store that fails the bar.

- **Read from the vault** (`steadydata-battles`, `f1/`, read only; per-store rows stay
  there). Of the 269 stores of the battle list and both runs of 10 Dec 2026, 3 sell music
  or audio gear beyond headphones and home speakers (counted generously: 1 music
  retailer, 2 hi-fi and valve audio). **0 pass:** the music retailer is a UK shop in
  pounds, answered 429 in the first run and was held by the content screen in the second;
  one hi-fi shop is a UK shop (it showed dollars to a US request, but its market is
  Great Britain); the only US shop in dollars answered 429 to its catalog in both runs
  (and its recon variant count was capped, so 30 to 5,000 is not proven).
- **The wider pool.** The vault's candidate pool (3,134 hosts) holds 18 more music-gear
  hosts (guitars, pedals, strings, synths, DJ gear, pro microphones, music retailers),
  none in the battle: F1's Terms check read 6 as `ban` and 5 as `none_found` (the bar asks
  `no_ban`), and 7 were never read (no Terms reading). 3 of the 18 are not US shops.
- **Counts:** passed 0, joined 0, trial seeds 0. No near-miss is a seed: a trial
  graduate needs Terms `no_ban` read within 30 days and a US shop in dollars, which only
  the US hi-fi shop has, and its battle answer was a 429 at our pace on both reads (D-080:
  a store that refuses our pace is not lifetime-working); it sells hi-fi, not
  instruments. The trial list lives in the vault, which this task read only.
- **Nothing changed in the public list:** no `music_gear` category, no store added;
  158 listed, at least 150 published as before. `config/stores.yml`, `docs/sources.md`,
  `config/terms-read.yml`, the dashboard, the feed and the category lists are unchanged.
- **What would give music gear real rows (owner):** a survey of the 7 unread hosts and
  new US music and pro-audio candidates with F1's Terms check (the battle workflow's
  `survey` mode), then the next weekly battle; a store with `no_ban` and two clean reads
  then joins as D-086 says, and 5 or more make the category. No store is read from a
  maintainer's session.

## D-090 - The check after the daily run is a script (2026-12-23, HQ task Ops, branch `after-run-1223`)

Until now a daily look, not code, checked whether the 06:17 run had reached the feed, the
dashboard and steadydata.co. The rules of that look are fixed, so it becomes code.

- **`pricemon.afterrun`** (standard library, no store is read) judges one moment: NOT DUE,
  GREEN, YELLOW or RED. RED: no run by 07:30 UTC, a held or crashed run, no rows, under
  140 stores, a feed that is not the run's, a page with an empty number or a number that
  is not the run's. YELLOW: 140 to 149 stores, a store not updated two runs in a row, the
  site still on the run before after 12:30 UTC, no page readable, a product page broken.
  A page that could not be read is reported as not read, never as fine.
- **`afterrun.yml`** starts when `daily` ends, because schedule events arrive 6 to 9 hours
  late here. Its own schedule lines cover a day on which no daily run started; the
  watchdog (D-027) still starts such a run, this check only says so.
- **Said once:** one issue labelled `after-run`, a comment only for a new finding (a marker
  of the day and the reasons), closed by the next GREEN. RED also ends the job red, so
  GitHub mails the owner. A check that fails itself is RED.
- **Who watches the watcher:** the last step starts the owner's daily mail (`daily-mail.yml`
  in the repository named by the variable `DAILY_MAIL_REPO`) and waits for its end; that
  mail in turn says when this check did not run. Without the variable or the token the
  step prints a notice.
- **Checked on the real data of 18 to 22 Dec 2026** (the data commits, the site's pages and
  the rebuilt dashboard of each day): five times GREEN with the same numbers as the look of
  that day: 156 of 158 and 102,509 rows; 158 and 107,885; 158 and 107,868; 158 and 107,831;
  155 of 158 and 106,573. The held run of 1 Dec is RED with its reason. The real pages
  corrected two rules: a number inside a hidden part of a page does not count, and a
  product may be called Infinity.
- **What it does not do:** judge whether a hold is right, or repair anything.

## D-091 - Add-ons, fees and test listings never enter the public data (2026-12-23, HQ audit, branch `clean-rows-1223`)

**What the audit found.** 1,964 of the 109,845 live rows of run 20261223T061713Z (1.8 %) are
not products a shopper compares: 1,922 options of shipping protection, protection plans and
extended warranties (cart apps add one option per cart value or price band; 524 of
tivoli-audio's 608 rows, 398 of danessa-myricks-beauty's 690, 250 of renogy's 848), 22 fees,
shipping charges, price differences and donations, and 20 test, internal or free-gift
listings. Their prices were read right, but they are not shop prices: they moved a store's row count, its change counts and its price range.

**The rule** (`src/pricemon/addons.py`), applied where D-083 is applied:

- by title: a named cart add-on, a fee, charge or donation, a test, internal-use or
  free-gift listing; or a product type the add-on apps write (whole value only);
- another noun after the words makes it a product ("Package Protection Bag", "Donation
  Tote"); so a product that comes with one ("Solar Panel with Extended Warranty"), a repair service,
  a repair kit, a gift card, a gift box and a sample stay;
- rows already live leave before the guard compares, with no change event and no
  rows-drop hold, also those of a store that was not read that day and on a held run
  (`add-ons: N options of P items left out ...` in the run's notes). Past events stay in
  the history.

**Not changed:** every check and its limits, the store list, the trade-only rule. Gift
cards stay (81 stores list one); 64-audio's "Variant for price N" configurator options
stay (they are what its product pages charge). A product at a stand-in price ($0.01 or
$99,999.00, 8 live rows) stays with the price its page shows, and keeps out of the README's
biggest moves (decision 8 of 9 Dec).

**Tests tied to the living list.** `main` had 5 red tests since the run of 23 Dec: two
trial graduates joined by themselves (160 listed), and five tests stated the counts of
13 Dec on `data/lineup.json`. Those tests now read the list of 13 Dec from
`tests/fixtures/lineup/` (`tests/frozen_list.py`), and a new one keeps the living list
inside the time budget (3 shards of at most 54 stores and 300 requests each).

- Tests: `tests/test_addons.py` (34 titles that were live, 48 that must stay, the first and
  second run under the rule, the rebuild by hand, the living snapshot once a run has
  published under the rule), `tests/test_grade_budgets.py`.

## D-092 - The storm: 60 played days against stores and a machine that misbehave (2026-12-23, owner's night order, branch `storm-1223`)

**What was built.** `tests/storm/` plays the real daily path (the lineup step, the shards
one after the other, the process step, the commit step of `daily.yml` as it is written
there, the pages, the after-run check, the retry looks, the watchdog, the weekly trial and
the monthly dataset) against 160 made-up stores in the shape of the snapshot of 23 Dec, on a
clock the test sets, with a temporary git remote and no network. 24 Dec 2026 to 21 Feb
2027. 35 store troubles and 14 machine troubles; every pair of two store troubles is one
episode. A second program (`tests/storm/judge.py`, standard library only, no import from
`src/pricemon`) compares what the public sees with the truth after every day.
`python -m tests.storm --out DIR`, then `python tests/storm/judge.py --storm DIR`.

**What it found and what was fixed:** INC-018 to INC-028 in `docs/incidents.md`. The table
before and after is in `docs/reviews/storm-1223.md`. One fresh reviewer then made 20 bad
days of his own: INC-029 to INC-035, and what was left open, in the same two files.

**New holds, and what they hold on the 64 recorded runs:**

| Hold | Since | Real store-days it would have held |
| --- | --- | --- |
| Catalog priced for another visitor than the product page (`currency:<id>`) | INC-019 | 0 of 4,628 |
| A variant id that now names another product (`identity:<id>`) | INC-020 | 0 |
| Under 10 matched prices and more than half moved over 5 times (`suspicious:<id>`) | INC-026 | 0 of 4,375 |
| A catalog answer that says it is 20 hours old or more (`Age` header): the store is not updated | INC-028 | not known: no recorded run kept an answer's headers. The age is recorded from now on (`catalog_age_s`) |
| A row on sale before and after whose "was" price moved with its price is no longer "explained by a sale" in the run-wide check of prices that all change at once (`mass_change:run`) | the guard-off experiment | 0: the check needs 90 in 100 of a run's prices to change; the most that ever changed in one recorded run is 11.5 in 100 (2 Dec) |
| An empty catalog of a store under 20 rows (`rows_drop:<id>`), never accepted | INC-031 | 0 of 45 store-days of such stores |
| Not one option of a small store's last good catalog (`identity:<id>`), accepted at the repeat | INC-031 | 0 of 45 |
| Under 10 matched prices, two or more of them and over a fifth moved over 5 times (`suspicious:<id>`) | INC-031 | 0 of 24 |
| A catalog answer whose `Age` has several values or a decimal, or whose own `Date` is 20 hours old: the store is not updated | INC-032 | not known, as for INC-028 |
| The pages of a catalog answered from more than one address: the store is not updated | INC-033 | 0 of 4,571 catalog reads |
| Prices moved together, the "was" prices by the same factor, and no product page shows the catalog's prices (`currency not proven`) | INC-034 | 0 of 13 store-days with a store-wide price move |
| A "was" price that differs between the product `.js` and the catalog (the switch-on rule of D-079) | INC-035 | 0 of 2,262 checks in 15 published runs |

An option the shop lists with no price keeps its last good row for 7 days at most
(INC-021): a held row, named in the run's detail file (`rows_kept`), not a new hold.

**Not changed:** the pace of any store, robots and Terms rules, the retry rule (one a day,
90 minutes after the run), the two-miss rule and the 20 trial places, the 30-day Terms
rule, the run-wide currency check and its limits, the limit of every older check, the
definitions of on time, late, held and missed.

**The time cost:** on a day after a store's product page did not prove US dollars, every
store's page is read (INC-024): one request more per store, at the same pace.

**After the reviewer:** a run that started before a run already in the log is not
processed (INC-029); a run record whose status could not be written is taken back, and the
workflow's `whole` step puts every file back when the status does not show the log's last
record (INC-030). The switch-on rule of D-079 is switched on (INC-035): its condition, 7
published runs that carry the count, is met by 15, and no store had a difference. The
"Commit data" step of `daily.yml` pushes the run only when the data files it wrote came
through the rebase as the run wrote them (INC-036).

- Tests: `tests/storm/test_storm_*.py`, `tests/test_storm_replay.py` (14 days in the
  normal suite), and one file per incident (`tests/test_inc0*.py`).

## D-093 - One shard per 40 stores (2026-12-26, HQ task F1, FX-1225-01, branch `shards-1226`)

Since 24 Dec more stores answer 429 (18, 73 and 66 answers on 24, 25 and 26 Dec, 0 to 2 a day
before). Our requests did not grow (548 to 604 a run) and the pace did not change; other
stores answer so each day, some at the first request, so the cause is most likely on the
stores' side in the holiday days. It is not proven.

Each such answer asks for 60 seconds, and the run waits. On 26 Dec shard 2 (53 stores) used
2,249 of its 2,280 seconds. On 27 Dec 23 stores run at a slower pace (18 on 26 Dec), so a shard
could reach the end of its time and leave stores unread that would have answered.

- `STORES_PER_SHARD` 60 -> 40: 160 stores are read in 4 shards of 40, not 3 of 53.
- Unchanged: one shard after another (D-033), so never two at once; the pace, the waits, the
  retries, 38 minutes of requests and 45 minutes a job (D-020). No store is asked more often.
  A 429 of a store's own still gets no second run the same day (D-087).
- Cost: one more job a day, about 1.5 minutes of setup.
- Look again when the 429s are gone for 7 days: 60 may come back.

Tests: `tests/test_shards.py`, `tests/test_grade_budgets.py`.

## D-094 - The check after the run opens every page a visitor can (2026-12-26, after INC-010 of cross-store-price-comparison)

On 26 Dec compare.steadydata.co said "0 products" from 14:28 to 15:21 UTC. The after-run check
(D-090) read that page in the same minute and called it fine: it looked for broken numbers
(`NaN`, an empty field), and 0 is a number. Of the 56 pages of steadydata.co it read two.

- **`pricemon.face`** (`afterrun --face`) opens every page of the sitemap and the three
  dashboards. RED: a page that does not open, is almost empty or has no headline, a request form
  that is missing, a link to a page of ours that is gone, a main number that is 0 or missing.
  YELLOW: data older than two days, a sitemap under 50 pages, or a page whose words changed.
- "Not read" stays no fault, and an error answer is asked once more after 20 seconds.
- It runs in the check that exists, on GitHub, for nothing. No new workflow, no new issue: RED
  is the failure mail, YELLOW a line on the `after-run` issue.
- Our own pages only, half a second apart; never a store.

Tests: `tests/test_face.py`.

## D-095 - The dashboard speaks to a buyer, and offers what the website offers (2026-12-27, daily audit, branch `fix-1227-words`)

The first deep look at monitor.steadydata.co as a store owner would read it. The numbers were
right; four things on the page were not.

- **"failed", "rate-limited".** Fifteen stores that answered 429 or 404 were tagged "failed" in the
  table, and the status line said "14 rate-limited, 1 failed": the run log's words, read as a broken
  service. The page now says "not updated · prices of 25 Dec", "held by a check", "14 asked us to
  slow down, 1 could not be read". It adds that the other stores show their last good prices with
  their date, and only when that is true of each of them. Nothing is hidden: the counts, the dates
  and the amber marks stay, and the run log, the feed and the alerts keep their own words.
- **A number printed over a bar.** The last day's number is wider than its bar and stood on its
  own bar's height, so on 27 Dec "2,375" was crossed by the taller bar of 26 Dec. A number now
  stands clear of every bar under it. The last day's is left out where it would stand on another
  day's bar or number: the sentence above the chart says it.
- **"Partial" beside "7 of 7 complete".** The runs table now says what partial means and from which
  share of the stores a day counts as complete.
- **An old offer.** The page and the README still promised "up to 1,000 rows and a first change
  report" under "Want this for your own stores?". They now carry steadydata.co's offer: up to 20 of
  the buyer's products next to one competitor's, plus the change report. The after-run check
  (D-094) compares the three figures of the offer with the website's pages: a difference is YELLOW.
- **Two faults in the independent recount** (`scripts/recount.py`), red on `main` since the run of
  27 Dec: it took a proof of US dollars whose weekly re-read was refused for no proof (the page's
  124 stores were right), and it compared no change count on a day without one kind of change.

**Store names stay** on the dashboard (D-046, owner): every store is read under Terms that do not
ban it, the public data files name it too, and a buyer can open a store and check our number.

**Looked at and not changed: the stores that answer 429** (FX-1225-01). The wait before a refused
page (9 to 72 seconds) was no shorter than before a page that worked, so a longer gap of that size
does not help. The idea to stop a store after its second 429 was played on the real reading code
with 28 Dec's pace memory: no other store is lost to the time budget with today's refusals (shards
of 1,052 to 2,147 of 2,280 seconds) or with 26 refusing stores, so it would bring no store back,
and it would have lost the 6 stores that recovered after two or more refusals since 24 Dec.

Tests: `tests/test_dashboard_clean.py`, `tests/test_review_d056.py`, `tests/test_site_charts.py`,
`tests/test_site.py`, `tests/test_readme.py`, `tests/test_face.py`.

## D-097 - Terms are read again every 30 days; six stores leave (2026-12-27, branch `terms-off-1227`)

A store that joined on 23 Dec had changed its Terms on 21 Dec: they now ban robots. Our reading was
of 10 Dec, inside the 30 days that D-084 allows, and the next one was due in March. The dashboard
says that every store allows being read, so all 160 were read again the same day (`terms-003`, 421
requests, 35 minutes, no 429).

- **Result:** 152 as before; 8 read as a ban. Each of the 8 was looked at. Two are none (`pupford`,
  `paddletek`: the same two sentences as on 28 Nov, D-055; `config/terms-review.yml`). **Six are
  real** and left the list with `--hide-name` (D-044) as Store #309 to #314: four forbid robots or
  automated access in so many words, two forbid copying or storing anything of the site. Their
  history stays in `data/` under the number. 154 stores remain; the next shard plan is still four.
- **Why 30 days.** Five of the 160 read differently within a month of our last reading, because the
  page changed or a Terms page was found where there was none (the sixth we had read wrongly: its
  robot clause is of 2024). At 90 days a store could be read for weeks against its own
  words. `termsread.REREAD_DAYS` is 30; the check stays manual (D-051), the weekly check names the
  stores due. Next: 26 Jan 2027.
- **The command.** `pricemon.retire` could not take off a store that joined through
  `data/lineup.json`, and `--hide-name` missed newer lists of ids in the run log (first-day groups,
  health, line-up). Now it takes a joined store off with a line in the journal, and replaces an id
  wherever it stands alone in a run record.

Tests: `tests/test_retire.py`, `tests/test_owner_signals.py`.

## D-098 - The after-run check counts by share of the list, and reads four pages for a second offer (2026-12-28, branch `fix-1228-limits`)

- **The limits.** 150 stores for GREEN and 140 for no RED were set for 160 listed stores (D-090).
  Since D-097 the list has 154, and it may shrink again on 2 Jan. A fixed number then turns a day
  with the same share of stores red. The check now asks for the same share: 15 of 16 for GREEN,
  7 of 8 for no RED, rounded up: 150 and 140 of 160, 145 and 135 of 154. It is measured on the
  longer of today's and yesterday's list, so a list that breaks down in one day stays RED. The run
  of 28 Dec (143 of 154) stays YELLOW. The same-day retry (D-087) and the floor of the list itself (D-084) keep their
  150: they are about the list, not about a day.
- **A second offer.** On 28 Dec four pages of steadydata.co sold one thing and carried the words of
  the monthly plans too: "daily or weekly" for a file delivered once, $99 beside the partner price
  of $59, a 14-day pilot beside the agencies' 30 days, the three plans under "never part of the
  listed plans". The pages are repaired (steadydata-site, `_dev/tests/own_offer.py`); the free
  check reads the live ones for those words.
- **The recount and a held store.** `scripts/recount.py` was red on the run of 28 Dec: the page said
  34 stores showed US dollars on their page, the recount found 33. The page was right by its own
  words: the 34th store was read, showed dollars, and was held afterwards because its catalog grew
  from 1,740 to 2,357 rows. The recount now counts it too, as it already did for the second source.
- **The recount and the minutes.** It was red on 25 Dec too: 64.9 minutes on the page, 64.8 from the
  record's two times, which are whole seconds. Less than that second is no difference any more.

Tests: `tests/test_afterrun.py`, `tests/test_face.py`, `tests/test_recount.py`.

## D-099 - The free check finds a year that is over in a title or headline (2026-12-29, branch `fix-1229-year`)

- A guide of steadydata.co was called "How to choose ... (2026)", three days before 2027. The title has no
  year now. The check calls a page YELLOW when a year in brackets in its title or headline is over.
- A report about a month ("US online store prices, November 2026") has no brackets and keeps its date.
- **The recount and a store that rests.** `scripts/recount.py` was red on the run of 29 Dec: the first store to
  rest (D-056) since it was written has live rows, and the recount only knew stores that were not updated.
  The run log lists the two apart; the recount reads both now. The published numbers were right.

## D-100 - A refusal is looked at from a second computer, and the README says who slowed us (2026-12-30, branch `fix-1230-refused`)

- **Problem.** On 29 Dec at 15:51 the free check called steadydata.co closed (RED, HTTP 403 for the sitemap). The
  site was open: it had refused that one GitHub machine, 1 of 16 looks, and a second machine read all 57 pages two
  minutes later. From January this check is the main guard of our pages, so a false alarm costs as much as a miss.
- **Now.** HTTP 403 and 429 from a page of ours are noted, not judged. The job then says nothing (no issue, no mail)
  and a second job, on another machine, looks at everything again with `--last-look`: a page that refuses this one
  too is RED. Any other error (404, 5xx, an empty page, a zero) is RED at once, as before, also when some other page
  refused us in the same look.
- **Rejected:** asking the same page again from the same machine (the refusal is about its address), and leaving 403
  out of the check (a site that really shuts everybody out would stay unseen).
- **README.** The line on polite collection said "no store blocked us" on days when stores had answered "slow down"
  (HTTP 429) until they were left out: 8 of 154 on 30 Dec. It names their number now, in the words of the dashboard
  (D-095), and says "no store turned us away" only when that is true. The count is the feed's own
  ("rate-limited"): a second source that was refused, or one machine refused by every store, blames no store.

## D-101 - The Kaggle upload rests (2026-12-30, branch `fix-1230-refused`)

- **Problem.** pip-audit turned red on GHSA-g75f-g53v-794x: bleach 6.4.0, no fixed version. It comes with `kaggle`,
  the upload tool of the monthly dataset (D-059). That upload has never run.
- **Now.** `kaggle` is out of the `publish` group and the lock and the gate of
  `dataset.yml` says that the Kaggle upload rests, also when `KAGGLE_KEY` is set. Hugging Face is as before.
- **Rejected:** telling pip-audit to skip the advisory. The package was not needed, so taking it out is the repair.
- **Back** when a `kaggle` release no longer needs bleach, or bleach has a fix: add `kaggle==<version>` to the group,
  `uv lock`, and `kaggle=true` in the gate (`tests/test_dataset.py` holds the two together).

## D-102 - The end of the daily run starts the second run, and a day that stopped early says so (2026-12-31, branch `monitor-fix-1231`)

- **Problem.** INC-037. The rule of D-087 was right, its clock was not: GitHub starts a cron line hours late.
- **The second run.** `retry.yml` also starts when `daily` ends. Its first job asks the unchanged rule whether
  the run needs a second one; on a normal day that is all. If it does, two jobs wait, 43 minutes at most each
  (no job over 45 minutes, D-020), and then the same step as before starts it, about 90 minutes after the end.
  The cron lines stay as the second way. Still one retry a day: the look at the runs going, the run's name, and
  the retry's own gate are unchanged. The lock is on the last job only, so a waiting run holds back no click.
- **Unchanged on purpose:** the breaker, the pace, the handling of 429 and block pages, the 90 minutes, and that
  the later parts of a stopped run ask nobody.
- **The words.** A run that left stores unasked and published under 90 % says: "The run of ... stopped early,
  after 15 of 158 stores. 139 others show their last good prices, each with its date. A second run is planned for
  about 07:53 UTC the same day." The last sentence stands there only when the run's record plans one. A store
  that no run has read yet says "new on the list · waits for its first read", with "-" and not 0.
- **Rejected:** a cron line on the owner's server (one more hand step, one more place that can fail); one job
  that sleeps 90 minutes (D-020); showing the run of the day before as if it were today's.

## D-103 - The dashboard counts joining stores as the README does (2026-12-31, branch `new-count-1231`)

- **Problem.** The second run of 31 Dec: the README said "201 new product options" and that three joined stores'
  1,781 rows are a starting point; the dashboard said "New 1,982" and 4,480 changes for the same run.
- **Now.** The list "Changes in the latest run" and the column "Changes" of the runs table leave out the first rows
  of the stores that joined, and the list says so in a sentence. A test holds the dashboard, the run log and the
  feed's daily numbers together. The runs table calls the same-day retry "second run", not "extra run".
- **Unchanged:** the change log and the feed: they keep every row, with `baseline_rows` beside it.

## D-104 - The second run holds when the first leaves no record, and gives way to a good run by hand (2026-12-31, branch `monitor-audit-0101`)

- **Problem.** D-102 was played through with the real jobs and steps of `retry.yml`, and `gh`, the clock and the
  run log played by a test (`tests/retry_machine.py`: no workflow is started, no store is asked). A normal day, two
  end events at once and a late event that skips were sound. These were not:
  - a run that died, was cancelled or could not push its record got no second run until the late cron lines;
  - a good run by hand during the wait did not stop the second run;
  - a run that ended after midnight could plan its second run for the next day, and the page promised "the same day";
  - one broken job (the look or one wait) cost the day its second run;
  - a run that the watchdog started sends no end event (GitHub does not pass on what the workflow token started);
  - the runs table called the second run "on time" and the held first run "extra run".
- **Now.** `retry_decision` counts a slot without a record as died when the caller says when it ended (`--lost`). A
  later run that published at least the floor of 150 stores (D-087) ends the matter; any other run moves the second
  run to 90 minutes after the newest end. It is due on the slot's own UTC day or not at all. There are four waits, not
  two, and a job goes on when the one before it broke, but not when the look said no. The watchdog, which may already
  start workflows, starts `retry.yml` with its own run. The runs table has one rule for its words (`run_place`).
- **Unchanged on purpose:** one second run a day, the 90 minutes, the breaker, the pace, who may write or start a
  workflow (`WRITERS` in `tests/test_grade_security.py`).
- **Open, for the owner.** The check after the run (D-090) does not start by itself after a second run or a watchdog
  run, for the same reason (the workflow token); its cron lines look the same day, hours late. Closing this needs one
  more job that may start workflows, so it was not built.

Tests: `tests/test_d104_second_run_attacked.py`.

## D-105 - The page says only what is true on every recorded day, and says the prices first (2026-12-31, branch `monitor-audit-0101`)

The dashboard, the README, `feed.json` and `status.json` were built again from the committed data for each of the last
30 runs, and every number was counted again from the raw files.

- **Wrong or missing, now right:**
  - "Stores read: 31 Dec: 158" under the charts counted the stores on the list. It says "Stores on the list".
  - One new store that no run had read took the whole sentence about the other stores off the status line. It now says
    how many show their last good prices and how many new stores wait for their first read. The README said that such a
    store "keeps its last good prices"; it counts the two apart.
  - A block page that comes with HTTP 429 was counted twice in the README (31 Dec: "4 blocked us; 4 asked us to slow
    down", the same four). One store has one reason: blocked comes first.
  - The dashboard and the README disagreed on who asked us to slow down (26 Dec: 11 and 9). The rule of D-100 holds on
    both: a store whose catalog was read and only its second source refused is "held by a check".
  - The feed filed the stores that a stopped run did not reach under "other". They are "not read".
  - On a day with two runs the charts add both up and the list below shows one. A sentence says so on such a day.
- **For a visitor.** The status line stands right under the headline, before the method, and begins with the prices and
  their date: "Prices updated ...", "Live prices from 154 of 158 stores. The run of ... stopped early, after 15
  stores." or "The prices of ... stay live." The card "Prices live" comes first. The card "Latest run" says "partial"
  only under 90 % of the stores (D-065), as the card "Daily runs complete" counts. "Crashed" is "not finished". On a
  phone the captions of the tables can be read without scrolling sideways, the stores table shows how fresh a store is
  beside its name, and the recent changes begin with store and product, not with the time.
- **Unchanged:** every field of the feed, the label of a held run (D-087), the data files. The README and the pages
  change with the next daily run.
- **Looked at and not changed: the stores that answer 429** (20 to 31 Dec, 13 runs, 62 stores lost in a run).
  - *A later second try.* A store that answered again did so within 7 minutes of its first refusal (15 times). 89 more
    requests between 7 and 30 minutes after it: all refused. The late pass (D-056) brought back 1 store of 43.
  - *Fewer requests.* The refusals fall on stores of two pages or more (23 of 195 store days since 24 Dec, after three
    clean runs; one-page stores 1 of 970), mostly at page 2 or 3. A page holds 250 products, the most a store gives.
  - *A better order.* The same stores were refused 8 of 65 times in the first third of a shard, 4 of 65 in the middle
    and 11 of 65 in the last: no order is proven better.
  - *A slower pace.* D-095 stands: the pause before a refused page was not shorter (23 seconds in the middle case,
    19 before a page that worked).
  - No store was left unread for lack of time in these runs, so stopping sooner brings none back either. Look again when
    the holiday weeks are over: 32 of the 60 lost stores with a next run were read in it.

Tests: `tests/test_d105_true_on_every_day.py`.

## D-106 - What a phone shows of the dashboard's tables (2026-12-31, branch `fix-1231-phone`)

- **Problem, seen at 390 px on 31 Dec.** "Recent changes" ended after the store's name: the product, what changed and
  both prices stood outside the screen, and nothing said so. The same with the sale, price and status columns of
  "Stores" and the store count of "Runs". The page was 19 phone screens long, with the way to a free sample under all
  of them. "Stores read: 31 Dec: 158" stood under "updated 15 of 158 stores" (the number is the length of the list).
- **Now.** On a phone a change is a small card with store, time, product, what changed and both prices. A wider table
  says "Swipe sideways for more columns" and keeps its first column and its caption in sight. The two long tables show
  20 and 12 rows and a "Show all" button (a checkbox and its label, no script); every row stays in the page's text. The
  count is called "Stores on the list". A store listed since the last published run shows "-", not "0" options.
- `check_page` refuses a table with more than four columns that does not say what a phone does with them.
- **The same page without its layout** (a search engine, an AI reader) said "Prices live106,19699,160 read 31 Dec":
  a label and its number stood apart by their style alone. The page is built with a space between them (`apart`, as on
  the comparison since its D-031); it looks the same.
- Tests: `tests/test_dashboard_clean.py`.

## D-107 - The free check finds a heading about a day to come (2027-01-01, branch `fix-0101-heads`)

- **Problem.** With the first run of 2027 the page text of steadydata.co/live-data/ said "Black Friday week, 26 Nov to
  1 Dec 2027: what changed? 0 price drops". The box takes its year from the feed. It is hidden from visitors outside
  that week, but search engines and AI readers get the text of hidden parts too. Repaired on the website the same day:
  the box is in the page only while the feed holds a day of that week.
- **Now.** `face.py` reads the title and every h1, h2 and h3 of each page of the sitemap, hidden or not. A heading with
  a date (day, month, year) more than one day ahead is YELLOW. One day is left free, because midnight can pass while the
  pages are read. A span ("26 Nov to 1 Dec 2027") is judged by its first day, so the box raises no alarm in its own
  week (a fresh reviewer found that the first version did). Tried on all 59 built pages of 1 Jan 2027: it finds this one heading and no other.
- **Limit.** Only headings, and only dates written as our pages write them, with their year ("1 Dec 2027"). A sentence may speak of the next run or of the day
  a store rests until. An offer that is announced in a heading with a later date would be YELLOW too: then look, and
  decide here.
- Tests: `tests/test_face.py`.

## D-108 - The free check reads the jobs page's new words, and holds the website's number of companies against it (2027-01-02, branch `fix-0102-jobs-date`)

- **Problem 1.** Since the evening of 1 January jobs.steadydata.co writes its date as "Numbers of 1 January 2027". The
  check looked for "Latest run 2027-01-01", so it was YELLOW four times a day, and a page that had stopped would have
  looked the same. It now reads the new sentence. Both words of the page that it needs ("Numbers of", "Companies
  hiring") are YELLOW when they are gone.
- **Problem 2.** The website said "61,148 open roles at 1,500 US tech companies" on its case study, its datasets page,
  its Apify page and in llms.txt. 1,500 is the number of job boards on the list; 1,445 companies had an open job, as the
  jobs page itself says since its audit. Repaired on the website the same day.
- **Now.** Every "N US tech companies" on a page of the website is compared with the tile "Companies hiring" of the
  jobs page. More than 2 in 100 apart is YELLOW (1,500 against 1,445 is 3.8), as is "more than N" with an N that is not
  below the count. The website's text is written after the price run and can be a day or two behind, so the numbers need
  not be equal. Tried on the built pages before and after the repair: 4 pages found, then none.
- **Looked at and not changed:** the one-cent test listing "Mohannad Test 1" (FX-1231-04). The rule of D-091 reads
  titles that begin with "test"; "Mohannad Test 1" and "Pregnancy Test 5" have the same shape, and the second one is a
  product that must stay. One row of 103,459, no price a shopper compares: no rule by title.
- Tests: `tests/test_face.py`.
- Found with it: the run of 2 January took two stores off the list by itself (D-084), and the test that compares
  `config/terms-read.yml` with the living list turned red, so the next push to `main` would have failed for a reason
  that is none. A benched store may keep its line there (it can come back); any other extra line still fails.
