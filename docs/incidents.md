# Incidents

Each entry: what happened, evidence, cause, fix, and how a repeat is detected.

## INC-001 - Shared Shopify edge throttled the recon runner (2026-11-03)

- **Run:** `recon-001`, [Actions run 41723890450](https://github.com/siddharthkumarx/ecommerce-price-monitor/actions/runs/41723890450),
  results in `checks/results/recon-001/`.
- **What happened:** the first ~35 stores answered normally. From then on almost every store
  returned a Cloudflare challenge (`window._cf_chl_opt`, HTTP 429) on its very first request
  (robots.txt, 0.1 s), including stores that had never been contacted before. 55 of 92
  candidates ended as "blocked".
- **Cause:** pacing was per store only (3 s + 0-2 s jitter) with 8 stores in parallel, so the run
  as a whole sent about 1.7 requests/s to Shopify's shared edge, which throttles per client IP
  across all shops. Per-store politeness does not bound the load on a shared edge.
- **Fix:** `EdgeGuard` in `src/pricemon/polite.py`: one run-wide request interval (default
  2 s + 0-1 s jitter, about 0.4 requests/s for the whole run) and a circuit breaker that halts the
  run when 4 different stores are blocked within 120 s. Halted stores are reported as
  "not checked (run halted)" instead of being contacted. A challenge served with 429/503 is
  treated as a block and never retried.
- **Also found in the same run:** product `.js` responses were discarded because Shopify serves
  them as `text/javascript`, not `application/json`. The test fake returned `application/json`,
  which hid the bug; the fake now uses the real content type.
- **Detection:** `halted_reason` is written to the recon/run metadata; blocked stores are listed
  with their reason.

## INC-002 - Retry causes were not recorded in early recon runs (2026-11-03)

- **Runs:** `recon-001` to `recon-003`.
- **What happened:** the owner's selection rule drops stores that needed 429
  retries, but those runs stored only the number of retries per store, not the HTTP
  status that caused each one. A 429 could not be told apart from a 502 or a reset.
- **Consequence:** every retry in those runs is treated as a 429 (D-004). Several
  stores that may only have seen a transient 5xx were dropped.
- **Fix:** `StoreSession.retry_causes` records the cause of every retry
  (`http 429`, `http 503`, `network error: ConnectError`); recon results and
  `runs.jsonl` carry it from `recon-004` on.
- **Detection:** `tests/test_recon.py::test_a_429_retry_fails_even_when_the_retry_succeeds`.

## INC-003 - First full dry run held, over the time budget (2026-11-04)

- **Run:** `pipeline-001`, [Actions run 41741247983](https://github.com/siddharthkumarx/ecommerce-price-monitor/actions/runs/41741247983),
  results in `checks/results/pipeline-001/`.
- **What happened:** status `held`, 22 of 30 stores complete, 31.5 minutes.
  - Validation rejects above 2 % held the run for 4 stores. All rejects were $0
    variants (free gifts, samples), not malformed data.
  - 5 stores were stopped by the content screen. 4 of them had reviewed false
    positives that were never applied: `load_stores` dropped `screen_reviewed`
    because a scripted edit missed after a reformat (no test loaded the real
    config). Koio was screened for the first time ("Monza Leather in Tobacco",
    a colour name).
  - 67 retries, all HTTP 429, spread over 26 stores; 2 stores (Skullcandy, Year &
    Day) exhausted their retries. Stores in backoff left the run-wide pace idle,
    so the run took 8.2 s per request instead of about 4.5 s.
  - Richer Poorer: one JSON-LD offer price differed from the catalog (store
    marked `mismatch`, not updated; the run did what it should).
- **Fixes:** $0 variants skipped and counted (D-018); `load_stores` reads
  `screen_reviewed`, with a regression test over the committed config; Koio's hit
  reviewed; 5 stores in flight at the same run-wide pace (D-005); every retry now
  records request kind and Retry-After (`retry_details`), and a JSON-LD mismatch
  records its first price difference, so the next runs show which requests
  Shopify throttles.
- **Process fix:** scripted edits now assert that each replacement matched.

## INC-004 - Per-store Retry-After let the edge escalate to challenges (2026-11-04)

- **Run:** `pipeline-002`, results in `checks/results/pipeline-002/`.
- **What happened:** status `partial`, 4 of 30 stores updated, 7.3 minutes. Every
  throttled request was HTTP 429 with `Retry-After: 60` (12 on product `.js`, 10 on
  `/products.json`, 3 on product pages, from the new `retry_details`). The store
  that got a 429 waited 60 s, but the other stores kept requesting. Within minutes
  Shopify served Cloudflare challenges with HTTP 429 to 6 stores, including on
  robots.txt, and the circuit breaker halted the run after 4 blocks in 120 s.
- **Cause:** a 429 from Shopify is a per-IP limit on the shared edge, not a
  per-store one. Honouring Retry-After only for the store that received it left
  the run's total rate unchanged.
- **Fix:** `EdgeGuard.throttled()`: any 429 pauses every store for its Retry-After
  and multiplies the run-wide interval by 1.5 (up to 12 s); `succeeded()` eases it
  back after 10 successes in a row. A 27-minute budget (`deadline`) stops new
  requests so a run always ends inside 30 minutes. The witness sample is 1 product
  per store (D-010), cutting a run from 187 to 127 requests. `runs.jsonl` records
  `edge.throttle_events`, `edge.cooldown_s` and `edge.final_interval_s`.
- **Kept:** the circuit breaker did exactly its job; no store was hit after the
  halt.

## INC-005 - Runner IP throttled from the first minute; per-shop spacing did not help (2026-11-04)

- **Runs:** `pipeline-003` (00:26 UTC) and `pipeline-004` (00:56 UTC), results in
  `checks/results/pipeline-00{3,4}/`.
- **pipeline-003** (daily defaults: 4 s + 0-3 s per shop, 3 s + 0-1.5 s run-wide,
  5 shops in flight, run-wide 429 cooldown): `partial`, 21 of 30 stores, 9,437
  variants, 27.9 minutes; 36 x 429 (`Retry-After: 60`) on `/products.json`, `.js`
  and product pages alike; no challenges, no blocks; the 27-minute budget stopped
  the last 7 stores.
- **pipeline-004** tested whether Shopify throttles per shop (20 s + 0-10 s
  between requests to the same shop, 8 in flight): **0 of 30 stores**. The new
  request log shows `robots.txt` answering 200 everywhere while `/products.json`
  returned 429 for almost every shop from the first ~30 s of the run, and kept
  doing so with ~100 s between attempts for 28 minutes.
- **Reading:** the throttle is per client IP, stateful over long windows, and
  was already active when the run began. Eight live runs from GitHub's Azure IP
  pool in under four hours (recon-001 to 004, pipeline-001 to 004) are the likely
  cause; GitHub-hosted runners do not keep a stable IP. Per-shop spacing is not
  the lever.
- **Fixes:** a run that sees 8 429s in a row with no success halts ("edge
  throttling persisted") instead of knocking until the budget runs out; that
  raises the run alert. Daily settings stay at the `pipeline-003` values.
- **Decision:** no further live test runs on 2026-11-04 night; the scheduled run at
  06:17 UTC, after a five-hour pause, is the next measurement (build-progress
  item 19). If scheduled runs keep losing stores to 429s, the options in order are:
  fewer requests per run (the `.js` witness for a rotating third of the stores),
  a lower run-wide rate with a longer budget (needs the owner's agreement on the
  30-minute rule), or a smaller store list.

## INC-006 - A data commit lost a rebase race with a human push (2026-11-04)

- **Run:** the scheduled `daily` run that GitHub started at 14:35 UTC (the 06:17
  slot, queued about eight hours late), Actions run 41849075647; alert issue #2.
- **What happened:** the pipeline succeeded and uploaded the month's Parquet
  history, but `Commit data` failed: while it ran, README and visual changes were
  pushed by hand, and its `git pull --rebase` stopped on conflicts in `README.md`,
  `assets/hero.svg` and `assets/maintenance-loop.svg`. The four retries could not
  continue a rebase in progress.
- **Consequence:** the release's month file held versions opened and closed by a
  run that `runs.jsonl` and the snapshot do not know. The next run started from
  the older snapshot, so its change log covers both days.
- **Fixes:** the commit step rebases with `-X theirs` (the run's own `data/`,
  README and visuals win; every run regenerates them) and aborts a failed rebase
  before retrying. `update_month_parquet` now reverts the traces of any run missing
  from the committed run log (drops versions it opened, re-opens versions it
  closed), so the month file agrees with the snapshot again on the next run.
  Regression test: `tests/test_history.py::test_a_run_whose_commit_failed_is_reverted_in_the_month_file`.
- **Process:** do not push rendered files (`README.md`, `assets/*.svg`) while a
  `daily` run is in progress.

## INC-007 - The daily schedule did not fire on `main` (2026-11-06)

- **Slot:** 06:17 UTC on 2026-11-06, the first daily slot after the publish on
  5 Nov (public, renamed, default branch renamed to `main`, history of `main`
  rewritten and force-pushed once).
- **What happened:** GitHub created no `schedule` run for `daily.yml`: no run, no
  queued run, no record in `data/runs.jsonl`. The owner's manual run
  ([Actions run 42197509596](https://github.com/siddharthkumarx/ecommerce-price-monitor/actions/runs/42197509596),
  `workflow_dispatch` at 09:46 UTC) filled the day: ok, 25 of 25 stores.
- **Evidence** (Actions API, read 2026-11-06 12:20 UTC):
  - In the repository's whole run history there is one `schedule` run, for any
    workflow: run 41849075647, created 2026-11-04 14:35:24 UTC on the old default
    branch. It was the 06:17 slot, 8 h 18 min late (INC-006).
  - 2026-11-05 06:17 slot: no run. The repository was still private and out of
    Actions minutes; it went public later that morning.
  - 2026-11-06 06:17 slot: no run, on `main`, public, workflow state `active`.
  - The workflow `daily` (id 406332445) was disabled and enabled through the API
    on 5 Nov 09:41 UTC (`updated_at` 2026-11-05T09:41:16Z). Commit `f462ccb`
    then changed `daily.yml` on `main` (pushed 11:15 UTC). The `schedule` block
    itself was last changed by `97f954e` on 3 Nov, before the rename and rewrite.
  - Manual runs and push-triggered workflows on `main` worked throughout.
- **Cause:** not provable from outside: GitHub shows no schedule registration
  state, and its documentation says scheduled runs can be delayed or dropped at
  times of high load. The two likely causes are a schedule registration that did
  not follow the default-branch rename and history rewrite, or a dropped slot. The
  4 Nov run suggests heavy delays for this repository even before the publish.
  Either way, the setup had no same-day guard: a missing slot was noticed only
  by a person.
- **Fixes:**
  - **Watchdog.** `.github/workflows/watchdog.yml` is a separate workflow with
    its own schedule, at 08:47 and 16:47 UTC. It checks whether a run of status
    ok, partial or held started at or after the latest daily slot
    (`python -m pricemon.schedule check`, standard library only). If none did and
    no daily run is queued or running, it starts `daily.yml` by hand, opens or
    updates a `run-alert` issue and fails. A failed run also triggers GitHub's
    failure email. A rescue at 08:47 lands within the 3-hour grace, so the
    "missed runs" badge counts the slot as run.
  - **Late slots skip.** The `slot` gate job in `daily.yml` now sees every
    trigger. A scheduled run whose slot is already filled (by a manual or
    watchdog run) skips the pipeline, so a slot that GitHub starts hours late
    does not fetch every store a second time.
  - **Re-arm.** The push of these changes is a fresh push to `main` that changes
    `daily.yml` and adds a second scheduled workflow. The owner disables and
    re-enables `daily` once more in the web UI after it (the API toggle of 5 Nov
    was not enough on its own).
- **How a repeat is detected:** the watchdog issue, titled "Scheduled daily run
  missed", on the same day. If it repeats on several days while the watchdog
  itself fires, `daily.yml`'s schedule is dead. The next step is then to move the
  daily workflow to a new file name, which GitHub registers as a new workflow.
  If the watchdog does not fire either, the repository's schedules are not
  firing at all. That is a GitHub support case, and runs are started by hand
  until then.
- **Regression tests:** `tests/test_schedule.py`.

## INC-008 - Moving a tag re-ran a live check (2026-11-05)

- **Run:** `checks`, [Actions run 42038565568](https://github.com/siddharthkumarx/ecommerce-price-monitor/actions/runs/42038565568),
  13:45 UTC. It was triggered by pushing the moved tag `data-2026-11`.
- **What happened:** `checks.yml` filtered on `paths: [checks/request.yml]` only.
  GitHub matched that filter for the tag push too, and the last
  request (`pipeline-004`) ran again against all 25 stores: 8 minutes, ok, no
  429s. Its results could not be committed (the push to the tag was rejected),
  so the run left nothing behind except the load on the stores.
- **Fix:** `checks.yml` runs on branch pushes only (`branches: ["**"]`); a test
  keeps tags out (`tests/test_workflows.py`).

## INC-009 - GitHub starts every scheduled slot 7 to 10 hours late (2026-11-20)

- **Runs:** every `schedule` run of `daily` and `watchdog` from 6 to 20 Nov 2026.
- **Evidence** (public Actions API, `workflows/<file>/runs`, read 2026-11-20):
  - `daily` (cron `17 6 * * *`): the `schedule` runs of 8 to 20 Nov were created
    between 13:29 and 16:27 UTC, 7 h 12 min to 10 h 10 min after the 06:17 slot;
    6 and 7 Nov were 8 h 04 min and 6 h 51 min late. Every day still got one good
    run (`data/runs.jsonl`), so no data was lost, but none started near 06:17.
  - `watchdog` (crons `47 8 * * *` and `47 16 * * *`): the 08:47 look ran between
    15:11 and 19:11 UTC, the 16:47 look between 20:30 and 00:30 UTC the next day.
    The watchdog found the late daily run already running or done, so it never had
    to start one.
  - `status.json` counted 16 "missed runs" and the README badge showed it: the old
    rule called a slot missed when no run started within 3 hours, so a run 8 hours
    late counted as missed although the day had its data.
- **Cause:** GitHub's scheduler delays `schedule` events under load and gives no
  guarantee on start time. Every cron of this repository drifts by the same hours,
  so in Black Friday week all four slots would start hours late.
- **Fixes:**
  - **On-time trigger.** An external scheduler calls `workflow_dispatch` on
    `daily.yml` at each slot with the input `slot` (for example
    `2026-11-26T06:17Z`), using a fine-grained token that holds only Actions read
    and write on this repository. The `slot` gate (`python -m pricemon.schedule
    gate`) lets such a dispatch run only for the current slot and only if no run
    has filled it; a dispatch up to 10 minutes early waits for the slot.
    `slot=check` proves the trigger and token work without running anything.
    Since D-030 the trigger sends the fixed input `slot: auto`; it is the owner's own
    cron (D-035).
  - **Late events skip.** GitHub's own schedule event arrives hours later, finds
    the slot filled and skips, so the stores are not read twice. The schedule and
    the watchdog stay as the fallback: if the dispatch does not come, the late
    schedule event (or the watchdog, which now passes the slot too) fills it.
  - **Honest accounting.** A slot is on time when a good run (ok or partial)
    started within 2 hours after it, late when the first good run started later
    the same UTC day (before the next slot), held when only held runs started in
    that window, missed when no run did. It is computed from `data/runs.jsonl`,
    which is not rewritten: the 17 slots from 4 to 20 Nov are 0 on time, 17 late,
    0 missed. `status.json` keeps these counts for every slot under `schedule`.
  - **What readers see.** The headline is delivery: "Daily runs delivered: 17 of
    17" (slots with a good run, late or not). The on-time count, its badge and any
    on-time percentage start at the first slot dispatched by the on-time trigger
    (`on_time_since`; run records carry `dispatch.slot` and `dispatch.by`, and the
    watchdog's dispatches do not count). Until then the badge reads "on time: from
    next run". One computed note covers the earlier slots: "Before <date>, GitHub
    started the scheduled run 7-10 h late; every day was still delivered (INC-009)."
- **Regression tests:** `tests/test_schedule.py` (gate and accounting, including
  the committed run log) and `tests/test_outputs.py`.

## INC-010 - Fast-forwarding main ran recon-007 a second time (2026-11-27)

- **Runs:** `checks` on `f1-expand`,
  [Actions run 46054716147](https://github.com/siddharthkumarx/ecommerce-price-monitor/actions/runs/46054716147)
  (19:09 UTC), and `checks` on `main`,
  [Actions run 46055231440](https://github.com/siddharthkumarx/ecommerce-price-monitor/actions/runs/46055231440)
  (19:14 UTC).
- **What happened:** the recon-007 request was pushed to `f1-expand`, and `main` was
  fast-forwarded to the same history five minutes later. The push to `main` also
  changed `checks/request.yml`, so `checks.yml` started recon-007 again on `main`
  (the concurrency group is per branch). For two hours both runs read the same 320
  candidates about five minutes apart, at the recon pace: each store saw its few
  recon requests twice. The `main` run was cancelled at 21:20 UTC. It had not
  written results (they are written only at the end), so nothing was committed.
- **Fix:** the checks job first skips a request whose `checks/results/<id>/` is
  already committed, or whose exact `checks/request.yml` an earlier `checks` run is
  already reading or waiting to read (requested, queued, pending, waiting or in
  progress). Every later step runs only when the guard says `skip=false`, so a
  failing guard runs nothing.
- **Regression test:** `tests/test_workflows.py`
  (`test_a_live_check_runs_once_even_when_main_is_fast_forwarded`).
- **Effect on recon-007's results:** 19 stores ran out of 429 retries. Eleven of them
  are in the first fifth of the list, read in the first 40 minutes, when both runs
  started on the same stores five minutes apart. Over the whole run the share of
  stores with a 429 (7 %) is between recon-005 (5 %) and recon-006 (9 %), single runs
  at the same pace, and during the second hour of the overlap it was lower. So the double run
  probably caused the early cluster but not most of the 429s; it cannot be proven
  from the results. The 33 blocks at the start (Cloudflare, HTTP 401/403, captchas, and
  connection errors on robots.txt) do not depend on the rate. Re-check later at the normal pace, once
  the owner waives their recon-007 429 evidence (D-004 drops a store for a 429 in any
  run): HeadAmp, Aviator Nation, MOTHER Denim, Naked Cashmere, LoveShackFancy, Hill
  House Home, Alex Mill, Saturdays NYC, Brixton, Splits59, Madhappy, Psycho Bunny,
  Icelantic, Tandem Coffee, Spigen, Barton Watch Bands, BodyGuardz, Art of Play,
  Bowfish Kids. None of them got as far as the Terms page, so their terms are not
  known.

## INC-011 - A daily run on a branch ended red at the Pages step (2026-11-27)

- **Run:** `daily` dispatched on `f1-expand` at 19:09 UTC (b9cb627): slot, both fetch
  shards and run succeeded; only `pages` failed in 2 s, because the `github-pages`
  environment deploys from `main` only. The run showed as failed and sent an email.
- **Fix:** the `pages` job also needs `github.ref == 'refs/heads/main'`, so a branch
  run skips it. Regression test: `tests/test_workflows.py`
  (`test_pages_deploy_runs_on_main_only`).

## INC-012 - Every daily run partial since 28 Nov: a few stores ran out of 429 retries (2026-12-03)

- **Runs:** 28 Nov to 3 Dec 2026, all `partial` (1 Dec `held`). Causes in the run log:
  Takeya and Darc Sport `retries exhausted: http 429`; Dagne Dover and Scosche `no
  currency proof on sampled product pages` (not a rate limit: INC-013); on 3 Dec
  shard 2 halted after 8 429s in a row and 58 stores kept their previous prices
  (INC-014).
  Pebblebee's rows fell 61 -> 12 -> 11: held on 1 Dec, accepted on 2 Dec.
- **Fix (D-056):** pace memory per store, one late retry pass per shard, resting
  stores after 3 rate-limited runs in a row (shown as resting, never as ok), and a
  rows-drop repeat accepted only with the same lower count, with a note. Regression
  tests: `tests/test_pace.py`, `tests/test_late_retry.py`, `tests/test_resting.py`,
  `tests/test_resting_surfaces.py`, `tests/test_catalog_shrink.py`.

## INC-013 - "No currency proof" for products missing from the storefront (2026-12-03)

- **Runs:** Dagne Dover on 28 and 29 Nov, Scosche on 30 Nov and 3 Dec 2026: `no
  currency proof on sampled product pages`.
- **Cause (run log):** each day the sampled product was listed in `/products.json`
  but not on the storefront: its `.js` and its product page both answered 404, so no
  page showed a currency. Other products of the same stores show USD; the stores do
  show their currency.
- **Fix:** a sampled product whose `.js` answers 404 or 410 is skipped and the
  witness moves to the next product of the day's sample order, at most
  `WITNESS_TRIES` (3) products, still one witness per store and no page request for a
  skipped product. The skips are logged per store (`witness_skipped`). The currency
  rule is unchanged: a page that loads without a currency still fails the store, and
  a store with no sampled product on the storefront fails with "no currency proof:
  the sampled products are not on the storefront (http 404)". Regression test:
  `tests/test_witness_fallback.py`.

## INC-014 - One throttled page type halted a whole shard (2026-12-03)

- **Run:** 3 Dec 2026, shard 2 of 2: 55 requests in 662 s, then `run halted: edge
  throttling persisted (8 429s in a row)`; 53 of its 58 stores sent no request and
  kept their previous prices.
- **Cause (run log):** every 429 of the shard was on a witness request (product `.js`
  or product page, `Retry-After: 60`) while robots.txt and `/products.json` kept
  answering 200. Witness 429s counted towards the run-wide halt, so 8 of them in a row
  stopped every catalog read too.
- **Fix:** witness 429s count towards a witness pause (4 in a row), never towards the
  halt; only robots.txt and catalog 429s can halt the run. While paused, a store's
  witness check is deferred and its catalog kept; after the shard and a 180 s
  cooldown the deferred checks run one store at a time on each store's own session.
  If product pages are still throttled, the remaining stores fail honestly with "no
  currency proof: product pages rate-limited for this run" and nothing unproven is
  published. Such a failure neither counts towards resting nor breaks a resting
  streak (it is the storefront's throttle, not the store's catalog; the store's own
  429s still slow its pace). While product pages stay throttled the late retry pass
  re-reads no catalog. The pause is on only in the daily run: recon and checks keep
  their old witness rules. The run record counts `witness_deferred` and the edge
  `witness_pauses`. Regression tests: `tests/test_witness_throttle.py`,
  `tests/test_review_inc014.py`.

## INC-015 - Half-store runs after the INC-013/014 fixes (2026-12-05)

- **Runs:** `20261203T061709Z` published 59 of 117 stores (50 "run halted: edge
  throttling persisted (8 429s in a row) (robots.txt)", 3 more halted, 4 "retries
  exhausted: http 429", 1 no currency proof); `20261205T061711Z`, after the INC-013
  and INC-014 fixes, published 64 of 117 (48 "no currency proof: product pages
  rate-limited for this run (the run halted)", 4 "retries exhausted: http 429", 1
  "time budget reached"). The website says 117 stores are read daily.
- **Which requests, which hosts (run log, `request_log`).** In both runs one shard was
  clean and the other was refused; each shard is a fresh GitHub-hosted runner with
  its own shared IP (D-033).
  - 3 Dec, shard 1: 261 requests, no 429. Shard 2: from its first witness request
    (38 s) product `.js` and pages answered 429 (`Retry-After: 60`): 31 of 36 witness
    requests, from 7 stores, while all 19 robots.txt and `/products.json` requests
    answered 200. At a median 10 to 13 s between requests (0.08 to 0.1 requests/s,
    the pace already slowed by the 429s) the 8th 429 in a row halted the run at 662 s.
  - 5 Dec, shard 2: 247 requests, no 429. Shard 1: product `.js` 429s at 36, 40, 45
    and 52 s (64-audio, scotch-porter, kettl, nanit), which set the run-wide interval
    to its maximum; 8 witness 429s in all (scotch-porter once more, sundown-audio 3
    times in the deferred pass at the end). Then `/products.json` 429s from four
    stores only (dagne-dover, darc-sport, get-rx-d, maple-landmark; 4 each, 16 in all)
    between 242 and 1,856 s, while 52 other hosts answered 73 `/products.json`
    requests with 200 in that window.
  - The same stores' catalogs were refused on earlier days from other runners
    (darc-sport in 5 runs, takeya in 3): some limits are per store, some per runner
    IP and request type; none was run-wide.
- **What made it a half run (our code).** (1) Every 429 was treated as the whole
  run's: the run-wide interval went to its 12 s maximum within the first minute and
  stayed there (5 Dec shard 1: median gap 11.8 to 12.8 s for 20 minutes, against
  3.7 to 4.4 s on the clean shards), so the shard took 2,304 s instead of about
  1,000 s and hit the time budget. (2) 8 witness 429s in a row halted the run (3 Dec; INC-014
  then made witness 429s pause witness requests instead). (3) The INC-014 witness
  pause lasted to the end of the shard: 55 checks deferred, 6 recovered, 48 given up
  because the budget ran out. (4) Every store needed a product page every day for its
  currency proof (D-006), the request type refused first. (5) Each deferred or
  refused witness was retried in place with the store's slot held (3 Dec). (6)
  `EdgeGuard.wait_turn` overwrote a cooldown set while a request waited, so the run
  record counted pauses that did not happen (`cooldown_s` 1,492.8 s and 1,258.8 s).
  Also, a plain 403 counted towards the breaker as much as a challenge page.
- **Not the cause.** The pace (0.27 requests/s run-wide, D-005) and the store count
  were the same on the clean shards. The data was right where it was read: since 28 Nov
  the `.js` cross-check matched `/products.json` for 1,300 products (5,439 variants, no
  price difference; 12 more products were no longer on the storefront).
- **Fix (D-060 to D-063).** A 429 is one store's answer: only that store waits, a
  witness 429 defers only that store's check, and only 3 stores in a row refusing
  the same request class slow the run; no 429 halts the daily run, and the breaker
  counts challenge pages only. The US-dollar proof is kept per store for 7 days
  (`data/currency.json`): a page is read weekly per store or on a change signal
  (another host, most prices moved), about 17 pages a day instead of 117, never
  weaker (no valid proof, no publish). A check that fails for one store holds that
  store only. Every surface says which stores were not updated, with `last_ok_at`,
  and an alert is raised under 90 %. Same pace, same robots rules, no proxy, no extra
  run, no new store.
- **Regression tests:** `tests/test_inc015.py`, `tests/test_witness_throttle.py`
  (rewritten for the store-scoped rules), `tests/test_currency_memory.py`,
  `tests/test_review_inc014.py`, `tests/test_models_normalize_guard.py`,
  `tests/test_catalog_shrink.py`, `tests/test_outputs.py`.
- **Follow-up (lifetime review of 5 Dec 2026, R-01; D-064).** The fix above has one
  gap: a runner refused for every store's catalog (the INC-005 pattern: robots.txt
  200, `/products.json` 429) was never seen as the runner's limit, because each
  store's robots.txt success reset the catalog count. The shard would knock until
  its time budget and every store it tried would get a slower pace and a step
  towards a rest. Now 5 different stores in a row refused on their catalog stop the
  shard as "the runner was refused", its unread stores are not blamed, and the next
  shard reads. Tests: `tests/test_runner_refused.py`.
- **The fix's check run (daily #67, `20261205T195043Z`, 5 Dec, 19:50 UTC, by hand).**
  Published 73 of 117 (62 %), `partial`; the alert was raised (issue #3). Both shards
  ran to the end (1,374 s and 1,556 s; 219 and 180 requests) and no store's catalog
  was throttled (`edge.class_throttles`: catalog 0, witness 10): the catalog side of
  INC-015 held. 42 stores were not updated because the product `.js` re-read, their
  second source, answered 429 and stayed refused: 42 checks deferred, 0 recovered
  (39 "still rate-limited after the deferred passes", 3 "product .js, http 429").
  takeya ran out of retries on a 429; darc-sport rests until 12 Dec (429 in 3 runs in
  a row). As D-063 says, a store whose deferred check is still refused fails alone and
  is not published, so those 42 kept their prices of the morning run. Open, and not changed on
  `f1-scale-1205` (no faster pace, no extra run): these `.js` 429s now decide how many
  stores a run updates; it is the review's question 2 (a `.js` match memory), for the
  owner. F1-SCALE makes it visible: the public numbers say 73 of 117, and the alert
  names each store.
- **Fix of that gap (D-070, 6 Dec, owner decision).** When today's `.js` answers 429,
  the store's exact `.js` match of the last 7 days stands in, only with a valid
  US-dollar proof and no change signal, named with its date; no more requests to that
  store's product pages that day. On the committed log every one of the 42 stores
  (and the 48 of the morning run) had such a match. Tests: `tests/test_js_memory.py`.
  darc-sport, refused on a later catalog page, gets a 75 s minimum gap after its rest
  (D-071, `tests/test_store_pace.py`).
- **Manual run of 6 Dec (`20261206T073905Z`, 07:39 UTC, the owner's exception to one
  run a day), on the D-070 code.** `ok`, the first since 27 Nov: 116 of 117 published,
  darc-sport resting (it does not make a run partial); 394 requests, shards of 816 s
  and 756 s; every `.js` answered (116 of 116 matched), so `js_memory` 0: neither
  runner was refused this time, and the memory waits for a day when one is.

## INC-016 - Public numbers overstated the half run of 5 Dec (2026-12-05)

- **What the public saw.** After the run of 5 Dec (64 of 117 stores, 31,862 rows
  read) the hero said "the latest run recorded 63,613 prices": 63,613 was the whole
  live table, half of it last read on 4 Dec or earlier. The README sample "from the
  run of 5 December 2026" showed 4 rows of 5 from stores that run did not update;
  the README said "all read every day"; `status.json` and the feed counted the slot
  as delivered and on time like a full day (37 of 38), and the feed's daily rows had
  no store count, so 401 price drops from 64 stores looked like a quiet day. On a
  held run the dashboard showed "held · 116 of 117 stores" though a held run
  publishes none.
- **Cause.** The wording used the size of the live table and the run's status, not
  what the run itself read. Found by the lifetime review (R-02); the data itself was
  right and each store's row date was shown.
- **Fix (D-065).** The run record says how many live rows it read itself and how many
  were kept from earlier runs, and which stores it published; every surface says
  "N prices live; M read by the run of <date> from S of T stores, the rest kept from
  earlier runs"; the sample comes only from stores the run published; a slot is
  complete only when its run published at least 90 % of the stores, else "in part",
  shown apart; a held run shows 0 stores published; the feed's daily rows say how
  many stores they count. Also from the review (R-04): a feed that cannot be written
  now raises the alert instead of a printed line.
- **Regression tests:** `tests/test_partial_day.py`.

## INC-017 - A shop in another currency could pass the US-dollar proof (2026-12-10)

- **Found by:** the first F1 battle run (`battle-2026-12-10`, D-081), not by the daily run:
  2 of 269 battle stores carried the `currency_suspect` flag. Both shops' own currency
  (`/meta.json`, read by the battle survey) is not US dollars (one GBP, one EUR); their
  product page, read with `country=US`, shows US dollars (JSON-LD `priceCurrency` and the
  theme's `Shopify.currency`), and the page's JSON-LD prices differ from `/products.json`.
  The collector recorded the difference only (`jsonld_disagrees`, D-019), took the page as
  "proven today" and would have published the catalog's amounts as US dollars.
- **Cause:** the US-dollar proof (D-006, D-060) checked the page's currency, not that the
  page's prices are the catalog's. On these shops `/products.json` keeps the shop's own
  amounts while the page shows prices converted for US visitors.
- **Could it hit the daily run?** Yes, for a listed shop whose own currency is not US
  dollars. One is listed (a EUR shop since recon-008); its JSON-LD prices equal its catalog
  on all 10 runs that read its page, so `/products.json?country=US` follows its US prices
  and it was not affected. The daily evidence also shows why a price difference alone
  cannot block: 6 US shops had JSON-LD differences in 33 of 1,543 page checks (a discount
  shown on the page, a bundle).
- **Fix:** the product page's `Shopify.currency` rate is read with its currency
  (`theme_rate`, no new request). A page whose rate is not 1 (its prices were converted)
  and whose offers differ from the catalog proves nothing: the store is held ("currency not
  proven: the page shows converted prices that differ from the catalog"), keeps its last
  good rows, and the stored proof does not stand in (the page is recorded as "USD
  (converted)", so it stays due). A US shop's page (rate 1) and a converted page whose
  prices equal the catalog's publish as before. The battle calls such a store
  `wrong_currency`.
- **Regression tests:** `tests/test_inc017.py`; the battle fixture
  `markets-usd-page.example` (`tests/fixtures/battle/stores.yml`).
- **Detection:** the battle's `currency_suspect` flag; the run record's `currency.not_proven`.

## INC-018 - A run that crashed on a full disk published half of itself (2026-12-23)

- **Found by:** the storm of branch `storm-1223` (`tests/storm/`, 60 played days against
  160 made-up stores; `docs/reviews/storm-1223.md`), not by a real day. No recorded run
  crashed, and the recount of Stage D finds every change of the published data in the
  change logs.
- **What the public would have seen.** The pipeline wrote the new snapshot, then the disk
  was full: it could not write the change log, could not put the snapshot back (`Undo`)
  and could not write its crash record, so it ended with exit code 1 and no line in
  `data/runs.jsonl`. The later steps of the job run whatever the pipeline did: they drew
  the dashboard and the README from the new snapshot and committed it, under the message
  of the run before, with no change log and no record. The next run found the new prices
  already in the data and published no change for them. In the storm 188 of the 233 wrong
  store-days of the baseline fall on the four days after such a crash (121 on 31 Dec).
- **Cause:** the commit step trusted the files on disk. `Undo` is the pipeline's own
  promise, and a full disk breaks it exactly when it is needed; nothing outside the
  pipeline checked that the run had a record.
- **Fix:** a step of the `run` job, right after the pipeline and before every step that
  publishes (`whole`, "Put back the files of a run without a record"). It reads
  `data/runs.jsonl`: a run with no record gets every file under `data/` put back to the
  last commit; a run whose record says it crashed and could not put a file back keeps its
  run log, status and badges, and every other file goes back. A run with a whole record
  (ok, partial, held, or crashed and put back) is left alone. The alert and the red job
  are as before.
- **Regression tests:** `tests/test_daily_whole.py` (the step's own text, run in a small
  repository), `tests/storm/test_storm_workflows.py` (the storm runs the workflow's text).
- **Detection:** the step's warning in the job log; the job is red (exit code 1) and the
  run alert is raised as before.

## INC-019 - A catalog priced for another visitor was published as dollars (2026-12-23)

- **Found by:** the storm of `storm-1223`, not by a real day. In the 64 recorded runs the
  new hold would have fired on none of 4,628 store-days (14 price-move signals, 6 pages
  that showed none of the catalog's prices, never both on one store-day).
- **What the public would have seen.** For a day a shop answered this visitor's
  `/products.json` and product `.js` with prices in another price list (converted for the
  visitor's country), while its product page still showed its US-dollar prices at rate 1.
  The page said USD, so the store was "proven today" and every row was published at the
  converted amount, with a price change on every row: 507 wrong prices and 529 false
  events of one store on one day of the baseline.
- **Cause:** the US-dollar proof (D-006, D-060, INC-017) asks the page for its currency.
  INC-017 added "a converted page whose prices differ proves nothing", by the page's own
  rate; a page at rate 1 next to a converted catalog passed. The second source (`.js`)
  agreed with the catalog, because both were converted.
- **Fix:** the proof memory keeps whether the page's prices were the catalog's when it was
  last read (`data/currency.json`, `page`). When the catalog's prices moved together (the
  change signal of D-060, which already makes the run read the page) and a page that
  agreed before shows none of the catalog's prices now, the page proves nothing: the store
  is held ("currency not proven: the catalog's prices moved and the product page shows
  none of them"), keeps its last good rows, and its page stays due until the two agree
  again. A sale the page shows too, and a shop whose page never shows the catalog's
  prices (a discount app, INC-017), publish as before. A proof stored before this fix has
  no page result and holds nobody; every store's page is read again within 7 days, so a
  week after the merge every proof has one.
- **Regression tests:** `tests/test_inc019_moved_away.py`.
- **Detection:** the store's hold reason in the run record and the alert; `currency.not_proven`.

## INC-020 - A variant id used again for another product was published as a price change (2026-12-23)

- **Found by:** the storm of `storm-1223`, not by a real day.
- **What the public would have seen.** A shop gave the variant id of one product to
  another product. The history is kept by store and variant id, so the new product's price
  was published as a price rise or drop of the old one, with sale and stock changes
  between the two: 9 store-days of the baseline, up to 333 false events on one day.
- **Fix:** when an id's product id, handle and product title all differ from the row the
  data holds (`history.other_product`), the old product's option is published as
  `removed` and the new one's as `new`, and its history starts that day. One of the three
  alone still means the same product: renamed, listed under a second handle, given a new
  product id.
- **Regression tests:** `tests/test_history.py` (the two tests at its end).

## INC-021 - An option listed without a price was published as removed, then as new (2026-12-23)

- **Found by:** the storm of `storm-1223`, not by a real day.
- **What the public would have seen.** A shop listed an option at "0.00", with no price or
  with text in place of one, for a day or two. A $0 item is out of scope and any other
  such row is rejected, so the option gave no row; under the 2 % limit the store still
  published, and the option's last good row left the data with a `removed` event, then
  came back as `new`. The README says a doubtful row is held and the last good data stays.
- **Fix:** the normalizer names the listed options it gave no row for
  (`NormalizeStats.left_out`). A row the data already holds for such an option stays as
  it is, with no event, for at most 7 days (`run.KEEP_DAYS`); the run record counts it
  (`rows_kept`, and per store the day each row was first kept) and says it in its notes.
  After 7 days, or when the option is no longer listed, it leaves with its `removed`
  event as before. An option that never had a price gets no row, as before.
- **Regression tests:** `tests/test_inc021_kept_rows.py`.
- **Detection:** `rows_kept` and the note "kept: N options of S stores ..." in the run record.

## INC-022 - A store taken off the list could never come back (2026-12-23)

- **Found by:** the storm of `storm-1223`. On the real list no store has been taken off by
  the two-miss rule since it began on 12 Dec, so no real store was affected yet.
- **What would have happened.** The two-miss rule (D-084 Part B) sends a store back to the
  trial, and a graduate joins only with a Terms reading of at most 30 days. The entry of a
  store taken off the list carried no date of its Terms reading, so the rule could never
  say yes. In the storm 156 stores left the list in 60 days, 12 joined, and 16 were listed
  on the last day; 4,731 store-days of good stores were not published. The public count
  "graduates waiting" stayed 0 and nothing told the owner.
- **Fix:** the entry keeps the date the store's Terms were last read
  (`config/terms-read.yml`, or the date it joined with), and the trial's state takes it
  over, so the 30-day rule decides as written. The lineup counts the graduates that wait
  for nothing but a Terms reading (`data/lineup.json`, `trial.terms_due`, a count), and
  the weekly owner check says the store list in one line (item 12). The 30-day rule, the
  two-miss rule and the 20 trial places are unchanged.
- **Still open, the owner's call:** no run reads Terms. The listed stores' readings are
  from 27 Nov to 3 Dec, so from 2 Jan a store taken off the list comes back only after its
  Terms were read again (the weekly survey, D-084).
- **Regression tests:** `tests/test_inc022_bench_return.py`.

## INC-023 - The monthly dataset stopped once a store was taken off the list (2026-12-23)

- **Found by:** the storm of `storm-1223` (the releases of December and January were not
  built). The real release of November was built before the two-miss rule existed.
- **Cause:** the release stops when a store with change events is neither listed nor
  retired, and a store taken off the list by the two-miss rule is neither.
- **Fix:** such a store is in the release's `stores` table with the status `benched`, and
  its history stays, as a moved store's does.
- **Regression tests:** `tests/test_dataset.py` (the last test).

## INC-024 - Two stores in another currency stopped the whole run, day after day (2026-12-23)

- **Found by:** the storm of `storm-1223`, once its shards read the price and currency
  memory as a real run does. No recorded run ever had a non-USD page (0 of 64 runs).
- **What would have happened.** Two stores with a non-USD product page in one run point to
  the runner's location (D-006), and then only a page read by that run vouches for a store
  (D-087). Since D-060 a store's page is read once a week, so on any day about six stores
  in seven have no page of that run; more than half of the stores pointed to is a fault,
  and the whole run is held. The retry read the same pages and was held too, and so was
  the next day, until the two stores left the list: 20 of 60 days of the storm ended held,
  with no new data. Each held day started on time, so `on_time` stayed full.
- **Fix:** a store whose product page did not prove US dollars (another currency, a
  converted page, a catalog away from its page) makes every store's page due on the next
  runs, for as long as that page was read in the last 3 days (`currency.DOUBT_DAYS`). A
  second such store then meets stores that this run proved: the two are held, the others
  publish. When two stores turn on the same day, the 06:17 run is still held and the
  retry publishes. The run's notes say when every page was due.
- **Not changed:** the check itself, its limits and what it holds. A run in which most
  pages show another currency is held whole, as before. A store's pace is the same; the
  run sends one request more per store on such a day (about 3 minutes per shard).
- **Regression tests:** `tests/test_inc024_prove_all.py`.

## INC-025 - A store cleared after a move came back as "new products" (2026-12-23)

- **Found by:** the storm of `storm-1223`. The real list has cleared one store so far, and
  it was read on the next run.
- **What the public would have seen.** A store marked as moved and cleared by hand starts
  again from nothing: its rows are a starting point, not new products. It left the moved
  state with the next published run, also when that run did not publish the store itself
  (not read, failed, held by a check). The run after it then counted the whole catalog as
  new: 98 of the "141 new" of one storm day, with `baseline_rows` 0.
- **Fix:** the store stays in the state until a run publishes it.
- **Regression tests:** `tests/test_feed_truth.py` (the last test).

## INC-026 - All prices of a small store times 100 were published (2026-12-23)

- **Found by:** the storm of `storm-1223`. On the recorded runs the new rule holds nobody:
  one store had under 10 options (20 store-days) and never such a move.
- **What the public would have seen.** A store with 6 options answered with every price
  times 100, and six price rises went out. The price-factor check needed 10 matched
  prices, and so did the change signal that sends the reader to the product page.
- **Fix:** a store with under 10 matched prices is held when more than half of them moved
  to under 0.2 or over 5 times the last good price (`guard.SMALL_SUSPICIOUS_SHARE`), and
  it trips the change signal when every one of its prices moved (one page read).
- **Regression tests:** `tests/test_inc026_small_store.py`.

## INC-027 - A store that came back after two weeks was quarantined before its first read (2026-12-23)

- **Found by:** the storm of `storm-1223`. On the real list no store has come back from
  the trial after 14 days yet. Over all 64 recorded runs the new rule gives the same state
  for every store (7,611 store states).
- **What would have happened.** Quarantine (D-073) counted the days since a store was last
  published, also the days it was off the list: taken off by the two-miss rule, marked as
  moved, retired. A store that was away for 14 days or more was quarantined on the day it
  came back, before any read: it was read on its weekday only, missed two runs "for a
  reason of its own", and the two-miss rule took it off again. In the storm all 93 stores
  that came back after 14 days left again exactly 2 days later, and the list fell from
  160 to 7 stores in 60 days.
- **Fix:** only days on the list count. A good run that names every store it covered and
  does not name this one starts the store's time again with the next run that covers it
  (`health.store_health`). A held run and a record that names no stores start nothing.
- **Not changed:** the 14 days, the weekly read of a quarantined store, the two-miss rule.
- **Regression tests:** `tests/test_inc027_back_on_the_list.py`.

## INC-028 - A catalog that said it was a day old was published as today's read (2026-12-23)

- **Found by:** the storm of `storm-1223`, when its judge began to count a store's
  published day against the day itself and not against what the store had answered. No
  recorded run kept an answer's headers, so how often real stores send such an answer is
  not known; from this change on the age is recorded (`catalog_age_s` in the run detail).
- **What the public would have seen.** A cache in front of a shop answered `/products.json`
  with the catalog of the day before, and said so: `Age: 86400`. The monitor published it
  with today's date: yesterday's prices and stock as "read today", and the day's real
  price changes one day late. In the storm, 26 store-days were published this way in 60
  days (2,970 values that were not the day's).
- **Fix:** a catalog answer whose `Age` header says a cache has held it for 20 hours or
  more is not a read of today (`fetch.STALE_ANSWER_S`): the store is "not updated", with
  the reason "its catalog answer is 24 hours old (its Age header)", it keeps its last
  good rows under their own date, and no further request goes to it in that run. The
  feed's reason is `catalog answer a day old`. Two such days in a row are two misses of
  the store's own, like any other (D-084).
- **Not covered:** a day-old catalog that carries no such header. The check of one
  product's own `.js` each day (D-019) sees it only when that product changed.
- **Regression tests:** `tests/test_inc028_day_old_answer.py`; 1 Jan in
  `tests/test_storm_replay.py` (with the header: not read; without it, on a day every
  price changed: the `.js` disagrees).

## INC-029 - The job of an old dead run, started again, put yesterday's catalog back (2026-12-23)

- **Found by:** the reviewer of `storm-1223` (his day 20). No recorded run did this.
- **What the public would have seen.** A second run of 25 Dec died after its pipeline
  step. The run of 26 Dec published. Then "Re-run failed jobs" was pressed on the dead
  run: its shard files held the catalog of the 25th, and the run job checks out the
  branch as it is now. The snapshot went back to the 25th, 56 changes were published the
  wrong way round into the log of the 25th, the status, the feed and the README named a
  run of the day before as the latest, and the next day published the real changes of the
  26th a second time. The one signal was the after-run check with a cause that was not
  the cause ("no daily run started today").
- **Fix:** a run that started before a run already in the log (ok, partial or held) is a
  run of the past and is not processed: nothing is read, nothing is written
  (`outputs.newer_run`, the second check in `run.run`). A dead run with no later run
  after it is still processed when its job is started again, as before.
- **Regression tests:** `tests/test_inc029_run_of_the_past.py` (the first two tests).

## INC-030 - A disk that filled right after the run record left the status and the feed a day behind (2026-12-23)

- **Found by:** the reviewer of `storm-1223` (his day 19), by filling the disk at every
  write of the pipeline step in turn. INC-018 covered a disk that fills before the record.
- **What the public would have seen.** The record was written, the status or the feed
  could not be. The run log said "ok", the new snapshot, change log, README and dashboard
  were committed, and `status.json` or the feed still showed the run before, all day: the
  slot counted as covered, so no second run came. The alert said "the last good data
  stays live", which was not so.
- **Fix:** the record is taken off the run log again when the status, or the word that
  the feed was not written, cannot be written after it (`outputs.drop_run_record`, cut
  in place, which needs no free space). The run is then a crashed run like any other: its
  files go back and the day is run again. The workflow's own check (`whole`, INC-018)
  also puts every file back when the status does not show the run log's last record.
- **Regression tests:** `tests/test_inc029_run_of_the_past.py` (the last three tests);
  `tests/test_daily_whole.py` (two tests).

## INC-031 - A small store went out empty, as another shop, or with three of seven prices times 100 (2026-12-23)

- **Found by:** the reviewer of `storm-1223` (his days 1, 2 and 3). No recorded run did this.
- **What the public would have seen.** Every check of a store's catalog began at 20 rows,
  and the price check under 10 rows needed more than half of the prices. A store with 15
  options whose catalog answered `{"products": []}` was published with no rows: 15
  `removed`, then 15 `new` the day after. Another shop's 13 options were published under a
  small store's name. Three of seven prices times 100 went out as three price rises.
- **Fix:** at any size, an empty catalog is held and never accepted (R-15); a catalog with
  not one option of the last good one is held, and accepted when the next run reads the
  same new catalog (D-067; from 20 rows on such a store is a moved store, D-082); two or
  more prices that moved by more than 5 times or under a fifth hold the store when they
  are over a fifth of its prices (`guard.SMALL_SUSPICIOUS_ROWS`). A small store that only
  shrank, or kept one option, publishes as before.
- **Cost on the recorded runs:** none. No store under 20 rows (45 store-days) lost every
  row or every id; no store under 10 rows (24 store-days) had two such prices on one day.
- **Not covered:** another shop that answers at a small store's address two days running
  is published on the second day, like every rebuilt catalog under D-067.
- **Regression tests:** `tests/test_inc031_small_store_catalog.py`;
  `tests/test_inc026_small_store.py`; one test of `tests/test_feed_truth.py` changed (a
  small store with all its options made anew publishes on its second read, not its first).

## INC-032 - A day-old catalog that said so in another shape was published (2026-12-23)

- **Found by:** the reviewer of `storm-1223` (his day 7).
- **What the public would have seen.** INC-028 read the `Age` header only as one plain
  number. Two caches on the way give two values ("86400, 17"), some write "86400.0" or
  "+86400", and a cache that adds no `Age` still passes on the `Date` its answer was made.
  In each of these shapes yesterday's catalog was published as today's read.
- **Fix:** the largest value of the `Age` header counts, in any of these shapes
  (`fetch.answer_age_s`); an answer whose own `Date` is 20 hours or more before the read is
  not read either (`fetch.answer_made_s`). A date in the future, or one that cannot be
  read, decides nothing.
- **Cost on the recorded runs:** not known. Neither header was recorded before INC-028;
  `catalog_age_s` in the per-store reports shows the `Age` from the first run after a merge.
- **Regression tests:** `tests/test_inc028_day_old_answer.py` (the tests that name INC-032).

## INC-033 - One page of a catalog came from another shop (2026-12-23)

- **Found by:** the reviewer of `storm-1223` (his day 6).
- **What the public would have seen.** The second of three catalog pages was redirected to
  another shop. The move rule needs every catalog answer to come from the other address
  (D-082), so the other shop's 250 options were published under the store's name, between
  the store's own.
- **Fix:** the pages of one catalog come from one address, or the catalog is not read that
  day (`fetch.MIXED_ADDRESSES`). `www.` and the bare name are one address, as before.
- **Cost on the recorded runs:** none (4,571 catalog reads, none from more than one address).
- **Regression tests:** `tests/test_inc033_catalog_two_addresses.py`.

## INC-034 - A converted catalog was published when the product page showed no price (2026-12-23)

- **Found by:** the reviewer of `storm-1223` (his days 4 and 5).
- **What the public would have seen.** A shop's catalog and product `.js` answered in
  another money (times 1.35) while its product page still said US dollars. INC-019 holds
  such a store only when its page showed the catalog's prices before. A page with no price
  a program can compare never did, so every row went out times 1.35. 13 of the 160 listed
  stores have such a page.
- **Fix:** a sale moves the price and leaves the "was" price; a price list in another
  money moves both by one factor. When a store's prices moved together, at least 3 "was"
  prices (and four in five of those that can be compared) moved by the factor of their
  price, and no product page of today shows the catalog's prices, the store's dollars are
  not proven and it keeps its last good rows (`fetch.rescaled`). A page that shows the new
  prices settles it: that is the store's price list.
- **Cost on the recorded runs:** none. 13 store-days had a store-wide price move; 1,679 of
  their moved options had a "was" price before and after, and not one of those moved.
- **Not covered:** a store whose page shows no price and whose catalog has under 3 "was"
  prices (4 of those 13 stores today). A second source of price on such pages needs a look
  at real pages, which this branch may not request.
- **Regression tests:** `tests/test_inc034_price_list_in_other_money.py`.

## INC-035 - A wrong "was" price in the catalog alone was published (2026-12-23)

- **Found by:** the reviewer of `storm-1223` (his day 9).
- **What the public would have seen.** The catalog showed a "was" price on 60 options that
  the product `.js` did not have. The difference was counted and nothing else: 60 sale
  starts that did not happen.
- **Fix:** the switch-on rule of D-079, decided by the owner on 9 Dec 2026, is switched on:
  a "was" price that differs between the product `.js` and the catalog is a mismatch like a
  price that differs, and the store is not published that day. The rule asked for 7
  published runs that carry the count; there are 15 (9 to 23 Dec 2026), with 2,262 checks
  and no difference, so no store is named as affected.
- **Regression tests:** `tests/test_grade_data.py`
  (`test_the_js_check_compares_the_was_price_and_a_difference_is_a_mismatch`).

## INC-036 - A hand step pushed while a run worked was mixed into the run's files (2026-12-23)

- **Found by:** the reviewer of `storm-1223` (his day 18). No recorded run did this; the
  daily run works from 06:17 to about 06:55 UTC, the middle of the owner's working day.
- **What the public would have seen.** `pricemon.moved --mark` and `--rebuild` took a
  store's rows out of the snapshot and were pushed between the run job's checkout and its
  "Commit data" step. The step's `git pull --rebase -X theirs` merged the two line by
  line: a snapshot of 3,870 rows next to a status, a feed and a README that said 3,930
  rows and "64 of 64 stores updated". Nothing said so until the next run.
- **Fix:** the data files the run wrote come through the rebase exactly as the run wrote
  them, or the run is not pushed: the step fails, the alert goes out and the retry runs
  the day again on the new state, the hand step included. A commit on other files (a
  note, the README, a data file the run did not write) holds nothing back, and a plain
  conflict is still the run's to win (INC-006).
- **Cost:** on such a day the run is published by the retry, about two hours late.
- **Not covered:** a hand step on a file the run did not write (`--mark` alone) takes
  effect from the next run, as it would if pushed a minute after the run.
- **Regression tests:** `tests/test_inc036_hand_step_during_run.py` (the workflow's own
  step, in a small repository with a remote).

## INC-037 - One refused machine ended the day after 15 of 158 stores, and the second run would have come in the evening (2026-12-31)

- **Run:** `20261231T061709Z`, `partial`, 6 minutes, 61 requests. 15 stores were published, 138 were not
  read; 104,364 prices stayed live, 91,607 of them with the date of an earlier run. No wrong price.
- **What happened:** for 200 seconds every request was answered. Then, 212 to 223 seconds after the start,
  four stores that have nothing to do with each other answered with a block page (HTTP 429): one on a
  product's second source, two on a catalog page, and one on its robots.txt, its very first request of the
  day. The circuit breaker (INC-001) stopped the run, and the later parts asked nobody.
- **Cause:** the picture of INC-001 and INC-004: the shared edge in front of the stores refused that one
  GitHub machine. Why it did is not known: our pace, our requests and the code were those of the days before.
- **What was right:** the stop. Asking on, or on a fresh machine at once, would go round a refusal.
- **What was wrong, 1:** the one same-day retry (D-087) was due at 07:53 UTC, but it waits for GitHub's cron,
  which started 6.5 to 11 hours late on each of the ten days before. It was started by hand at 08:57 UTC
  and published 153 of 158 stores (run `20261231T085809Z`, 54 minutes, no block page).
- **What was wrong, 2:** the dashboard said "15 of 158 stores (138 not reached by the run, ...)" and nothing
  about the prices that were live or the second run to come. Four new stores stood there with "0" products.
- **Fix:** D-102. Tests: `tests/test_d102_second_run_on_time.py`.
- **Second look, the same day:** the new way to the second run was attacked and six holes in it closed (D-104); the
  README of the first run had counted the same four stores twice, as "blocked us" and as "asked us to slow down",
  and said that 142 stores kept their last good prices where 138 had any (D-105).
- **Also found:** `tests/test_recount.py` needed a price drop in the newest run's sentence of the README. A day
  without one turned the tests of the repo red. The test now changes whichever count comes first.
