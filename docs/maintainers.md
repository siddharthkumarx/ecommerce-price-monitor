# Maintainers' guide

Working notes for any agent continuing this build. Read this file, then
`docs/build-progress.md` ("Continue here" below points at the next item).

## Goal

A daily price, discount and stock monitor for US direct-to-consumer brands on
Shopify (the store list is `docs/sources.md`, machine copy `config/stores.yml`).
It will become the public portfolio repo `ecommerce-price-monitor` of Siddharth
Kumar, Founder of SteadyData, so it must look and work like
production-grade expert work, and **every number shown anywhere must come from a
real run** (recon results, `data/runs.jsonl`, Parquet history). Never type a
number by hand into docs, README, dashboard or SVGs.

## Hard rules

### Git

- Identity (already set in this clone): `user.name "Siddharth Kumar"`,
  `user.email 273157498+siddharthkumarx@users.noreply.github.com`. Set it again in
  a fresh clone before the first commit.
- `git config core.hooksPath .githooks`. Commit-message policy: no trailers except
  `Signed-off-by`, and no "Generated with" footer. The `commit-msg` hook removes
  them; the `ci` workflow job `commit-messages` fails on any commit that has one.
- Never open a pull request. Work on `main` and push it.
- `main` is the repository's default branch, and scheduled runs commit
  `data/` to it too. Always `git pull --rebase` before you push. The workflows'
  own commits retry their push with `git pull --rebase` (8 tries over about 3 minutes).
- A job of a daily run that failed can be started again ("Re-run failed jobs"): a run
  already recorded is not processed twice (D-078), and a run that started before a run
  already in the log is not processed at all, so an old dead run started again changes
  nothing (INC-029). Do not start a fetch shard again after its run was recorded: it
  would read its stores for nothing.
- Small, meaningful commits (`area: what and why`). Update
  `docs/build-progress.md` after every item.
- Every file in git stays under 50 MB. The history is the change log in git
  (`data/changes/`); GitHub Releases mirror it as immutable per-day Parquet files
  (`pricemon.releases`, D-047), uploaded from `main` only.

### Live checks

The development sandbox cannot reach shops. Never request a shop from the
sandbox. Every live check runs on GitHub Actions:

1. Edit `checks/request.yml` (new `id`, a `check` type, arguments), commit and push.
   Pushing starts nothing (D-051).
2. Start it by hand: `Run workflow` on `.github/workflows/checks.yml`, on the
   branch that holds the request (`gh workflow run checks.yml --ref <branch>`).
   Only one checks run at a time: do not start another while one is queued or
   running (one pending run per concurrency group, INC-010).
3. The workflow commits results to `checks/results/<id>/` on the same branch. A
   request whose results are already committed, or that an earlier run is
   reading, is skipped (INC-010).
4. `git pull` and read them. Results are evidence: keep them committed.

Check types: `recon` (store recon, see `src/pricemon/recon.py`), `terms` (robots.txt
and the Terms search of listed stores, nothing else, D-043), `pipeline` (full dry
run of the daily pipeline into `checks/results/<id>/`, never into `data/`).

### Scraping

- robots.txt is respected (RFC 9309, Protego). Unreachable robots.txt (5xx or
  network) means disallow all; 4xx means no rules.
- `country=US` on every store request (robots.txt itself is fetched plain).
- Per-store delay with jitter; one run-wide pace for the shared Shopify edge
  (`EdgeGuard`, see INC-001); Crawl-delay wins when larger.
- Retries only for HTTP 429, 5xx and network errors; honour `Retry-After`
  (longer than 120 s stops the store).
- A block or challenge page stops that store for the run. Several blocked stores
  within 2 minutes halt the whole run.
- No proxies, no anti-bot bypass, no browser automation against shops, no
  personal data. Honest user agent:
  `ecommerce-price-monitor/0.1 (+https://steadydata.co/bot)`.
- Store prices, compare-at prices, availability and identifiers (ids, handle,
  product and variant title). **Never** images or product descriptions.
- Stores selling adult, tobacco/vape, alcohol, cannabis/CBD or weapons products
  are excluded (content screen v2 in `src/pricemon/screen.py`, D-039: title and
  product type, a match counts only when the product is the excluded thing; one real
  product excludes the store).
- Terms of Service (D-040, D-043): recon and the Terms check search
  `/policies/terms-of-service` and the usual `/pages/` handles (at most 2 requests
  each, only where robots.txt allows it) and record `terms`: `ban`, `no_ban` or
  `none_found`. The classifier fails closed: an automation word anywhere is a ban.
  Only `no_ban` and `none_found` stores are listed (D-036); `load_stores` refuses a
  `ban` store or a missing value and the run fails (D-042).
- A store leaves only by being retired (D-049): `python -m pricemon.retire --id <id>
  --reason "<why>"`, then regenerate `config/stores.yml`. A store whose Terms turn
  out to ban robots is retired with `--hide-name` (D-044): it gets a number and the
  committed data is rewritten once without its name. A run whose snapshot holds a
  store that is neither listed nor retired stops with an error. `--withdraw` takes a
  store out of the committed data by hand; past run totals are never rewritten.
- Do not push a hand step on `data/` while the daily run works (06:17 to about 07:00
  UTC). A run whose data files another commit changed meanwhile is not pushed: its
  commit step fails, the alert goes out and the retry runs the day again, about two
  hours late (INC-036).
- Retired stores: `config/retired.yml` (id, name, category, date, reason).
  `sources.py` keeps them out of `config/stores.yml` and copies the list into it;
  the next run closes their open rows without change events; every surface says
  "retired on <date>".

### Run budget and schedule

- One daily run must finish in under 45 minutes on a single runner (D-020). Never
  split a run over several jobs or runners at the same time: that would spread
  requests over more IPs and work around Shopify's per-IP limit. Keep it inside the
  budget with the store list (`MAX_STORES` and `MIN_PER_CATEGORY` in `sources.py`;
  at least 100 stores since D-031). Never raise the request rate per shop or the
  run-wide pace to make a bigger list fit.
- The repository is public, so Actions minutes on standard runners are free; still
  request live checks only when they answer a question, because each one adds load
  on the stores (INC-005).
- One run a day at 06:17 UTC. The Black Friday extra runs (D-021, D-026) ended when
  the owner lifted the freeze on 27 Nov 2026 (D-031); the slots that were due before
  the lift stay in the accounting (`BFCM_2026_END` in `schedule.py`).
- On-time slots: GitHub starts scheduled runs 7 to 10 hours late (INC-009), so an
  external trigger dispatches `daily.yml` at each slot with the input `slot`
  (D-028, D-030; set-up in "On-time trigger" below). The `slot` gate
  (`python -m pricemon.schedule gate`) runs a dispatch only for the current,
  unfilled slot; the late schedule event then skips. `slot=check` tests the
  trigger without running anything.
- Missed slots: `watchdog.yml` (08:47 and 16:47 UTC) starts the daily run if the
  latest slot has no ok, partial or held run, and opens a `run-alert` issue. A
  scheduled run whose slot was already filled skips (INC-007, D-027). Accounting:
  on time = a good run within 2 h of the slot, late = later that day, missed = no
  run (`status.json` `schedule`). If
  `daily` shows no `schedule` runs for days, disable and re-enable it in the
  web UI (Actions, daily, the "..." menu); if that fails, rename the file.
- The one same-day retry (D-087): `retry.yml` starts when `daily` ends and, only on a day
  that needs it, waits until the retry is due (D-102); its cron lines (08:23, 09:07 and
  10:13 UTC, hours late in practice) are the second way. It runs
  `python -m pricemon.schedule retry --due` and starts `daily.yml` with `by=retry`
  when the slot's run ended held for the runner's location, crashed, or with under 150
  stores published for a run-wide transient cause (runner refused, time budget, edge
  throttling, network errors on 3 or more stores), about 90 minutes after it ended. It
  never starts a second retry for a slot (the record's `dispatch.by`, the run name
  "..., retry", and the retry's own gate), and does nothing while a daily run is going.
  A retry covers its slot for the watchdog whatever its end.
- The check after the run (D-090): `afterrun.yml` starts when `daily` ends and runs
  `python -m pricemon.afterrun --data data --pages --face`. One open issue labelled `after-run`
  means something is wrong today; the next green check closes it. Its own schedule lines
  are only for a day on which no daily run started. To ask it by hand: Actions,
  after-run check, Run workflow. A held run is never started again by hand.
- GitHub Pages: the `pages` job in `daily.yml` deploys `site/` when the repository
  variable `PAGES_ENABLED` is `true` (D-026).

### On-time trigger

The owner's own cron (D-030, corrected by D-035) calls the `workflow_dispatch` API
with a **fixed** body; `slot: auto` makes the gate pick the active slot
(`active_crons()`, 06:17 UTC only since D-031) within 10 minutes of now, before or after.
With no such slot the run skips with a one-line reason. Otherwise it is an explicit
slot: a dispatch up to 10 minutes early waits for the slot, at most one pipeline
run per slot, and the run records `dispatch.by` "trigger" (on-time accounting).

- URL: `https://api.github.com/repos/siddharthkumarx/ecommerce-price-monitor/actions/workflows/daily.yml/dispatches`
- Method: `POST`
- Headers: `Authorization: Bearer <token>`, `Accept: application/vnd.github+json`.
  The token is fine-grained, this repository only, Actions read and write, 90-day
  expiry; it lives only on the machine that runs the cron, never in the repository.
  Renew it before it expires, then set `token_expires` in `config/trigger.yml`: from
  14 days before that date the daily run opens a `token-expiry` issue (D-074).
- Body: `{"ref":"main","inputs":{"slot":"auto"}}`
- Schedule, time zone UTC: one line, `17 6 * * *` (every day). The Black Friday slots
  are gone since D-031: a call at 00:17, 12:17 or 18:17 now skips with a one-line
  reason, so replace any multi-slot line with the single 06:17 line.
- Success is HTTP 204. Test the token with the body
  `{"ref":"main","inputs":{"slot":"check"}}` (runs nothing). A call at any other
  time skips, so an extra or mistimed call is harmless.

### Red and green on the Actions page (D-088)

A red daily run means nothing was published: it crashed, was held, did not finish, or
its data commit or its feed failed. A run that published but needs a look (a partial
run: stores held by a check or not read; or any other alert) ends green with a
`::warning::` line and a line in the run's summary. The `run-alert` issue,
`data/status.json`, `data/runs.jsonl`, the badges and the data commit line
(`data: run <id> (partial)`) say partial exactly as before, and the watchdog, the
same-day retry and the gate read the run log, never the colour. GitHub's failure email
now comes only for a red run; the issue comment comes for every alert.

### Site refresh (FX-1213-02)

steadydata.co rebuilds its text from this repository's public feed with the workflow
`refresh.yml` of the private repository `steadydata-site` (its schedule `30 6-12 * * *`
fires hours late, so the site fell 10 to 20 hours behind). After a daily run on `main`
that published (ok or partial) and pushed its data, the daily workflow's `site` job
waits about 5 minutes (the raw file cache) and starts that workflow once:
`gh workflow run refresh.yml -R siddharthkumarx/steadydata-site --ref main`. Never after a
held run, a crash, or a re-run that committed nothing.

- Secret: `SITE_DISPATCH_TOKEN` (repository secret of this repository).
- Without it, or if GitHub refuses the call (expired token, wrong scope), the job prints
  a `::notice::` and ends green; the daily run is never failed over it, and the site's
  own schedule still refreshes it later.
- The owner makes the token (about 2 minutes):
  1. GitHub, your picture, Settings, Developer settings, Personal access tokens,
     Fine-grained tokens, Generate new token.
  2. Name `F1 site refresh`; expiration 90 days (or the longest your account allows);
     Resource owner `siddharthkumarx`.
  3. Repository access: Only select repositories, `steadydata-site` only.
  4. Permissions, Repository permissions: Actions, Read and write (Metadata read-only is
     added by GitHub). Nothing else. Generate token and copy it.
  5. In this repository: Settings, Secrets and variables, Actions, New repository secret,
     name `SITE_DISPATCH_TOKEN`, paste the token, Add secret.
  6. Check: the next published daily run's `site` job says "steadydata.co refresh
     started", and `steadydata-site`'s Actions page shows a `Refresh live numbers` run
     started by `workflow_dispatch` a few minutes after F1's data commit.
- Renew it before it expires (same steps, update the secret's value); until then the
  site falls back to its own late schedule.

### Daily mail (D-090)

The owner's one mail a day is written by a workflow (`daily-mail.yml`) in another
repository, because it also reports on things that are not public. `afterrun.yml` starts
it on time and waits for its end, so a mail that never runs turns this check red.

- Variable: `DAILY_MAIL_REPO` (Settings, Secrets and variables, Actions, Variables):
  owner and name of that repository. Not set: the check prints a notice and the mail runs
  on its own, later schedule.
- The token of `SITE_DISPATCH_TOKEN` must cover that repository too (Actions read and
  write): edit the token, Repository access, add the repository. The secret's value does
  not change.

### The weekly owner check (D-074)

Every Sunday the daily run comments on the `weekly-check` issue. Read it in 5 minutes:

1. Runs of the week: complete (90 % or more published), partial, held, late slots.
2. Stores stale, resting or quarantined, with days since their last publish.
3. Shards refused by their runner.
4. `data/runs.jsonl` size and when it would reach the 30 MB alert.
5. History mirror (every daily run checks it; a missing file is in the alert).
6. Public feed written by every published run.
7. Days until the on-time token expires.
8. Terms re-reads due (`uv run python -m pricemon.termsread --due --today <date>
   --request checks/request.yml`, then start the checks workflow by hand).
9. Stores published with no priced row (every product free): retire or keep.
10. "Was" price differences found by the second-source check (a difference blocks
    the store that day, like a price difference: the switch-on rule of D-079, switched
    on with INC-035).
11. The age of the README's dashboard screenshot (`scripts/make_media.sh` renders it
    and the social preview again; upload the preview in Settings after it changed).

Issues the runs open, each once: `run-alert` (comments), `quarantine` (one per store,
retire or keep), `token-expiry`, `terms-change` (after a terms check), `weekly-check`.

### Dashboard look

SteadyData light system (D-029). Page `#FFFFFF`, alternate band `#F3F8F7`; cards
`#FFFFFF` with a `#E2EAE8` border and 14 px radius; headings `#0B1416`, body
`#3D4B49`, muted `#5F716E`; accent `#0B7468` (hover `#095E55`, soft `#E3F3F0`);
drops / good `#0E8A7D` and rises / look here `#D98E14`, used for marks only (bars,
dots), never for text, and always with a direct text label. Plus Jakarta Sans
(self-hosted Latin subset, tabular numbers) for all text, IBM Plex Mono for IDs;
`theme-color` `#FFFFFF`. No external scripts, text contrast at least 4.5:1, 360 to
1920 px, motion only where it explains (the daily bars grow in date order) and
reduced motion shows the final state. Check with `node scripts/screenshots.cjs site`
(360, 390, 768, 1280 and 1440 px).

### Canvas rule (owner decision, 22 Nov 2026)

Every image's outermost background is `#F3F8F7`: never pure white `#FFFFFF`, never
dark `#0B1416`, never transparent with dark text. Cards inside stay `#FFFFFF` with
border `#E2EAE8` and radius 14 px. A screenshot of a white page is shown framed: the
page as a card (radius 14, border `#E2EAE8`) on about 40 px of `#F3F8F7`.

- `scripts/render_media.cjs` draws the social preview on the canvas (text in a white
  card, chart on the canvas) and frames the dashboard shot (with reduced motion, so
  the charts show their final state). `scripts/screenshots.cjs` frames its shots
  (`--raw` for the bare page).
- `src/pricemon/site_assets/og.png`, the dashboard's share picture, is drawn by
  `scripts/render_media.cjs og` (run by `scripts/make_media.sh`): the monitor's name
  and home, no store count (D-079). It is no longer a copy of the steadydata.co
  case-study picture.
- Exceptions: the dashboard page itself (`#FFFFFF` with `#F3F8F7` bands), the
  favicon and app-icon tiles in `src/pricemon/site_assets/icons/`, and the Simple
  Icons logos drawn inside the README visuals.
- `node scripts/check_canvas.cjs` (run by `tests/test_canvas_rule.py`) checks every
  edge pixel of every tracked PNG and the first `<rect>` fill of every SVG, and fails
  on anything else outside the exceptions.

### README

`README.md` and `data/README.md` are **generated**: edit `templates/*.md.j2`,
never the rendered files (the daily run overwrites them). The meaning of every
column and field is in `src/pricemon/dictionary.py`: a run that starts writing a new
field needs its line there (`tests/test_grade_buyer.py`). A product or option name is
the store's text: in a template it goes through the `md` filter (or `mdcode` inside
a code span), never raw (D-078). Rules: D-022 in
`docs/decisions.md`. Client sections in plain words; every number from a real run.

### Wording rule (owner's permanent rule)

No invented content, and none of these words in any public file (READMEs,
templates, dataset cards, dashboard copy, visuals, alt text, workflow step names):
example(s), sample (only "free sample" is allowed), illustrative, synthetic,
invented, dummy, placeholder, mock data, demo data, fake, lorem. Prose says "such
as". The data dictionary's value column is "Real value" with the day of the data.
Visuals name stores by category only and draw no product name; the maintenance loop
is one real dated incident from `docs/incidents.md` with the real runs around it.
`pricemon.wording` holds the list; `readme.check_rendered` (template and render,
store text masked) and `visuals.write_all` refuse a banned word before writing, so
the daily run fails instead of publishing it (`tests/test_readme.py`).

## Commands

```bash
uv sync                                   # install (Python 3.12, uv.lock; CI runs uv 0.13.13)
uv run ruff check . && uv run ruff format --check .
uv run mypy
uv run pytest                             # CI adds --cov (floor in pyproject.toml)
uv run python -m pricemon.sources --out docs/sources.md checks/results/recon-0*/recon.json checks/results/terms-0*/terms.json
uv run python -m pricemon.sources --stores-yml --out config/stores.yml checks/results/recon-0*/recon.json checks/results/terms-0*/terms.json
uv run python -m pricemon.retire --id <id> --reason "<why>" [--hide-name | --withdraw]
uv run python -m pricemon.retire --id <id> --restore store-NNN   # undo --hide-name (D-055)
uv run python -m pricemon.checks checks/request.yml   # what the checks workflow runs (runner only)
uv run python -m pricemon.run --out data             # the daily pipeline (runner only)
uv run python -m pricemon.site --data data --out site # build the dashboard (offline)
uv run python -m pricemon.visuals                     # README visuals from data/ (offline)
uv run python -m pricemon.readme                      # README.md + data/README.md from templates/
                                                      # (to look only: --data <a copy of data/> --out <dir>;
                                                      # the card is written to --data, never to --out)
uv run python -m pricemon.feed                        # data/public/feed.json from runs.jsonl + status.json
uv run python -m pricemon.moved --mark <id> --reason "<why>"   # a store that moved, by hand (D-082)
uv run python -m pricemon.moved --clear <id>          # a moved store found still at its address
uv run python -m pricemon.moved --rebuild [--catalog fetch-N.json ...]   # drop moved, trade-only and
                                                      # add-on rows from data/latest/snapshot.csv, then status
                                                      # + feed (D-082, D-083, D-091; offline; measured run
                                                      # totals kept)
uv run python -m pricemon.uncertain [--runs 14]       # listed stores with a 429, block, hold, move,
                                                      # currency doubt or own miss (D-086; offline)
uv run python -m pricemon.termsread --seed            # config/terms-read.yml from checks/results (D-075)
uv run python -m pricemon.termsread --due --today YYYY-MM-DD [--request checks/request.yml]
uv run python -m pricemon.owner --data data --today YYYY-MM-DD --weekly-out weekly.md
uv run python dataset/export.py [--month YYYY-MM]     # monthly HF/Kaggle release into work/dataset/ (D-059)
scripts/make_media.sh                                # dashboard PNG, social preview, LinkedIn video
```

`UV_SYSTEM_CERTS=1` may be needed in the sandbox for uv to trust the proxy CA.

The workflows install one fixed uv version (`version:` on every `setup-uv` step, the
same in all of them; a test keeps them equal). To move it: try the new version here
(`uvx --from uv==<new> uv sync --locked`, then the tests), change the number in the
workflows, this page and `tests/test_grade_security.py`, and push; CI proves it before
the next daily run uses it.

## Layout

```
src/pricemon/   polite.py (HTTP rules), witness.py (parsers), recon.py, screen.py,
                sources.py (register), checks.py (live checks runner), and the
                pipeline modules listed in docs/architecture.md
config/         stores.yml (generated from recon evidence), screen-review.yml
checks/         candidates.yml, request.yml, results/<id>/ (committed evidence)
data/           pipeline outputs committed by the daily workflow
site/           built dashboard
docs/           maintainers (this guide), sources, architecture, build-progress, decisions,
                incidents, publish-checklist, repo-settings
templates/      README.md.j2, DATASET_CARD.md.j2 (sources of the generated READMEs)
dataset/        export.py and card.md.j2: the monthly Hugging Face / Kaggle release
assets/         generated visuals, icons (Simple Icons, CC0), LICENSES.md
tests/          pytest with golden fixtures in tests/fixtures/
```

## Continue here

Open `docs/build-progress.md` and take the first item that is not `done`.
Its notes say what is already in place and how to verify it.
