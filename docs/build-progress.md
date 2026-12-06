# Build progress

## Continue here (f1-answers-1206)

Status: **READY FOR THE OWNER** (6 Dec 2026). The owner's answers of 6 Dec to the
lifetime review (`docs/reviews/2026-12-05-lifetime.md`, "Owner answers"). Branch
`f1-answers-1206`, cut from `f1-scale-1205` (`f78ed5f`) and `3c2cd59`, with `main`
merged in up to `ecba9b4`, so `main` reaches it as a fast-forward. Decisions: D-073 to
D-077 (D-068 stays reserved for `popo/magical-curie-bhb3f4`; D-069 to D-072 were
taken on `main` by F1-JSMEM). Incident: INC-017. Full suite green (532 tests), ruff,
ruff format and mypy clean.

**Read first: F1-JSMEM.** `main` got F1-JSMEM (`62a8c39`, 6 Dec, 07:12 UTC), built on
earlier answers: no second runner (D-072), the `.js` memory on a store's first 429
(D-070), darc-sport slowed to a 75 s gap (D-071). The answers of 6 Dec given for this
branch say the opposite on all three, so this branch keeps F1-JSMEM's storage
(`js_checks` in `data/currency.json`, seeded once from the run log; `js_reused`) and
changes its use: the memory stands in only after the retry runner was refused too
(D-074), one retry runner exists (D-073), darc-sport is retired (D-076) and
`config/store-pace.yml` keeps no gap. If F1-JSMEM's answers are the ones you want,
do not fast-forward: `main` keeps F1-JSMEM as it is.

Done on the branch (a fixture test for every change):

1. **Retry runner (D-073, INC-017).** A shard refused the `.js` for at least 3 stores
   and more than half of the stores whose catalog it read is a refused runner: its
   stores keep their catalog unpublished and are not blamed in pace. A new `retry`
   job after the last shard gives them, and the unread stores of a catalog-refused
   shard, ONE more try on a fresh runner at the run's pace. Never a third runner,
   never a proxy, never faster; 3 stores in a row refused stop it.
2. **`.js` memory after the retry (D-074, amends D-070).** Refused on both runners,
   a store whose catalog passed every check is published on its `.js` match of the
   last 7 days (from `js_checks`), with its date, only with a valid US-dollar proof
   and no change signal. It never renews itself. Said in the run record, status,
   feed, README, dataset card, site and alert.
3. **90 % floor (D-075).** Unchanged; 95 % after the 157 stores are stable, later.
4. **darc-sport retired (D-076).** History kept, reason in `config/retired.yml`;
   116 stores in 2 shards of 58. Replacement with the 157-store branch.
5. **`none_found` (D-077).** No change; S-7's 90-day re-read (planned) is enough.
6. **Commit messages.** Already on `main` as D-069 (`3c2cd59`): nothing more here.

Siddharth's steps:

1. Read "Read first: F1-JSMEM" above and decide which answers `main` runs on 7 Dec.
2. Before 7 Dec 06:17 UTC, fast-forward `main` to `f1-answers-1206` (not the merge button): `git fetch origin`
3. `git checkout main`
4. `git merge --ff-only origin/f1-answers-1206`
5. `git push origin main`
6. If step 4 stops because `main` has a newer commit: merge `origin/main` into `f1-answers-1206` (no rebase), push it, wait for CI green, then steps 2 to 5 again.
7. Run nothing by hand: the scheduled run of 7 Dec, 06:17 UTC, is the check.
8. Do not merge `popo/magical-curie-bhb3f4` with this; its number is D-068.
9. After the run, compare its last line of `data/runs.jsonl` with the table below.

Expect for the run of 7 Dec (the first with this code; 116 stores, 2 shards of 58;
all 116 have a `.js` match of 4 to 6 Dec and a valid US-dollar proof; 23 weekly
re-proofs are due, 14 and 9 per shard; 48 stores start slowed by the pace memory, 28
and 20):

| what | where | both runners clean | one runner refused the `.js` (as on 5 and 6 Dec) |
|---|---|---|---|
| stores | `stores_total`, feed `monitor.stores_total` | 116 | 116 |
| stores published per shard | per-store reports by shard (`shards[].stores` 58 and 58) | about 55 to 58 each | the clean shard about 55 to 58; the refused shard's stores about 55 to 58 after the retry and the memory |
| stores published in all | `published` | 105 or more (90 %); status `ok` or `partial` | 105 or more |
| refused shard | `shards[].second_source_refused` | `false`, `false` | `true` for that shard |
| retries used | `retry_runner` | `planned` 0 and 0, `ran` false, `why` "nothing to retry" | `planned.second_source` about 40 to 57, `planned.stores` 0; `recovered` + `refused_again` + `failed` + `not_tried` = planned; `requests` 1 to 2 per store, a page more for a due re-proof |
| `.js` memory rows | `js_memory`, `summary.js_reused` | `stores` [], `rows` 0; 0 | one entry per store refused again (match dated 4 to 6 Dec), `rows` about 500 a store; `js_reused` = their count |
| pace | `data/pace.json` | as before | no store slowed for the refused shard's `.js` 429s |
| `.js` checks | `data/currency.json` | `js_checks` written, about 116 stores | the same; memory stores keep their earlier date |
| darc-sport | `retired_rows_closed`, snapshot | 5,709 rows closed, no change events; snapshot 63,610 rows less those 5,709, plus the day's changes | the same |
| feed | `data/public/feed.json` | `feed_written` true; `monitor.stores_retired_total` 15; `last_run.retry_runner` all 0; `last_run.js_memory` 0 stores | `last_run.retry_runner` counts as above; `last_run.js_memory` {stores, rows, `match_dates`}, no store named; `checks.second_source.js_reused` |
| alert | `run-alert` issue | none, unless under 105 published | raised: the shard "refused the second source (.js) for most of its stores (INC-017)", the retry runner's line, one line per memory store; the job ends red as for D-064 |

If the retry runner is refused too, its stores are "refused again": with a match and a
proof they still publish on the memory; a catalog refusal there raises the alert.

## Continue here (F1-JSMEM, on `main`)

Status: **ON `main`** (6 Dec 2026); its use of the memory, D-071 and D-072 are
changed by `f1-answers-1206` (D-073 to D-076). The owner's answers to the lifetime review's
questions 1 to 4 (D-069 to D-072), built and pushed straight to `main` on top of
F1-SCALE (fast-forwarded the same morning). Tests on fixtures for every change; full
suite green; ruff and mypy clean.

1. **D-069.** `commit-messages` skips the false trailer of `e12d6ea` only
   (`.githooks/exempt-commits`); CI green again.
2. **D-070, `.js` memory (R-07).** A refused `.js` uses the store's exact `.js` match
   of the last 7 days (with a valid US-dollar proof and no change signal), named with
   its date; no more requests to that store's pages that day. `data/currency.json`
   gets `js_checks`, seeded once from the run log by the first run. On the committed
   log it publishes 115 of 117 on 5 Dec (evening) instead of 73.
3. **D-071.** `config/store-pace.yml`: darc-sport read with a 75 s gap after its rest
   (until 12 Dec).
4. **D-072.** No second runner for a refused shard's stores (asked again after 7
   runs); 90 % stays the green floor.

The run of 6 Dec, 06:17 UTC, started before F1-SCALE and D-070 reached `main`: it ran
the F1-RELIABILITY code. The run of 7 Dec is the first with both. Expect in its last
line of `data/runs.jsonl`: `js_memory` about 30 to 45 when one runner's `.js` is
refused (0 on a clean day), `published` 105 or more of 117, `summary.js_reused` equal
to `js_memory`, and `data/currency.json` with `js_checks` for about 117 stores. Then
the F1-SCALE table below applies, with `published` read as above.

Still open: the review's question 5 (`none_found` stores: S-7's 90-day re-read is the
default); S-4 (157 stores, after 7 green runs in a row), S-5, S-7, S-8.

## Continue here (f1-scale-1205)

Status: **ON `main`** (fast-forwarded 6 Dec 2026). Was: **READY FOR THE OWNER** (5 Dec 2026). Task F1-SCALE from the lifetime review
(`docs/reviews/2026-12-05-lifetime.md`, plan v2). Branch `f1-scale-1205`, cut from
`f1-review-1205` (= `f1-reliability-1205` + the review), with `main` merged in up to
`e1796c4` (the data of daily #67), so `main` reaches it as a fast-forward. Decisions:
D-064 to D-067. Incidents: INC-015 follow-ups, INC-016. Current rules: `docs/rules.md`.

Done on the branch (tests on fixtures for every change; full suite green, 495 tests;
ruff and mypy clean):

1. **S-1, refused runner (R-01, D-064).** 5 stores in a row refused on their catalog
   stop that shard as "the runner was refused"; no store is blamed (no slower pace,
   no rest); the next shard reads; the alert names the shard.
2. **S-2, honest numbers (R-02, R-04, D-065).** README, dataset card, hero,
   maintenance loop and dashboard say "N prices live; M read by the run of <date>
   from S of T stores, the rest kept from earlier runs"; the sample comes only from
   stores the run updated; slots are "complete" (90 % or more published) or "in part";
   a held run shows 0 stores published. Feed: new additive fields, retired list
   capped to 20, size fitted to 30,000 bytes; a feed not written is recorded
   (`feed_written: false`) and raises the alert.
3. **S-3, run log (R-03, D-066).** One slim line per run in `data/runs.jsonl`, the
   per-store reports in `data/runs/YYYY/<run_id>.json`; old lines are split by the next
   run, in code; request detail dropped after 60 days; `run_log.bytes` in each record,
   alert at 30 MB.
4. **S-6, same shop and whole catalog (R-05, D-067).** A host outside the config
   fails the store; an id overlap under 50 % or a count move over 20 % holds it, named
   in the alert; the same count or catalog in the next run is accepted.
5. **CI.** `filelock` 4.3.3 in `uv.lock` (dev only, via pip-audit): 4.2.7 failed
   pip-audit on 30 new CVEs.

Siddharth's steps:

1. `f1-reliability-1205` is on `main` (PR #10). Its check run was daily #67 (5 Dec,
   19:50 UTC, by hand, `20261205T195043Z`): 73 of 117 stores published, `partial`,
   alert raised; 42 stores waited on a product `.js` re-read that stayed refused with
   429 (INC-015, last follow-up). 5 Dec has had two runs: run nothing more by hand.
2. Bring `f1-scale-1205` to `main` as a fast-forward, not with the pull-request merge
   button: a merge commit's body line such as "F1-RELIABILITY: ..." reads as a
   trailer and fails the commit-message check, as `e12d6ea` (PR #10) does.

   ```bash
   git fetch origin
   git checkout main
   git merge --ff-only origin/f1-scale-1205
   git push origin main
   ```

   If `main` has a newer data commit by then, the fast-forward stops: merge
   `origin/main` into `f1-scale-1205` (no rebase), push it, then repeat.
3. No run by hand: the scheduled run of 6 Dec, 06:17 UTC, is this branch's check.
4. `commit-messages` and `e12d6ea`: Siddharth chose the exempt list on 6 Dec. The
   check still reads every commit reachable from HEAD; commits listed by full id in
   `.githooks/exempt-commits` skip the trailer check only (the "Generated with"
   footer check still runs on them). `e12d6ea` is the one entry. Add a commit there
   only for a false trailer already on `main`, never for a real one.
5. Do not merge `popo/magical-curie-bhb3f4` (157 stores) yet: it waits for 7 green
   runs in a row (review, S-4 gate). When it is rebased, its own "D-060" becomes D-068.

Numbers to expect after the run of 6 Dec (the new last line of `data/runs.jsonl`, and
the data commit; "was" is `main` after daily #67):

| what | expect | was |
|---|---|---|
| `data/runs.jsonl` | every line slim (no `stores` key), about 110 KB in all (the 45 runs so far split to 107,382 bytes) | 1,399,135 bytes |
| `data/runs/2026/` | 46 files: the 45 earlier runs split (largest 93,012 bytes), plus this run | absent |
| `run_log.bytes`, `detail_bytes` | about 110,000 and 80,000 to 95,000; `alert_bytes` 31457280 | - |
| `feed_written`, `feed.written` | `true`; `feed.bytes` about 13,000; `daily_rows_dropped` 0 | feed 11,708 bytes |
| `rows_published` + `rows_carried` | equal to `rows_live` (about 63,600) | - |
| `published` | the store ids of `stores_ok`: about 73 of 117 while product `.js` re-reads answer 429 as in #67, 106 or more once they do not | 64 and 73 on 5 Dec |
| `shards[].runner_refused` | `false` on both shards | - |
| `stores_not_updated` with "host outside config" | none (all 117 were served from their configured host in both runs of 5 Dec) | - |
| `guard.held_stores` | 0 to 3 stores held by `rows_drop`, `rows_rise` or `identity` (the committed history gives 0 to 3 a day at 20 %); each is named in the `run-alert` issue and accepted the next day at the same count or catalog | - |
| `status.json` `schedule` | the 5 Dec slot stays partial (64 and 73 of 117): 6 Dec at 90 % or more gives `delivered_complete` 30 and `partial` 8 of 39 slots; under 90 %, 29 and 9 | `delivered` 37 of 38 (split now: 29 complete, 8 partial) |
| feed `monitor.stores_retired_total` | 14 (all 14 listed, newest first) | - |
| README hero alt text | "... N prices live, all read by the run of ..." or "...; M of them read by the run of <date> from S of 117 stores, ... kept from earlier runs" (for #67 it would read "63,637 prices live; 38,668 of them read by the run of 5 December 2026 from 73 of 117 stores, 24,969 kept from earlier runs") | "63,637 prices in the latest run" |

An alert issue after this run means one of: under 90 % published, a store held by a
check (now also a 20 % count move or an id overlap under 50 %), a refused shard, a
host outside the config, the feed not written, or the run log at 30 MB. Each line of
the issue names the store or the shard and why.

Not built here (plan v2, later parts): S-4 (rebase and admit the 157 stores), S-5
(health states, quarantine), S-7 (Terms upkeep), S-8 (owner signals); from S-6 the
7-day shrink check, the zero-row flag and the repeat rules for 0 rows. The review's
questions 1 to 4 are answered (D-070 to D-072, above); question 5 (the `none_found`
stores) is open.

## F1-RELIABILITY (merged into `main`, PR #10)

Status: **MERGED** (5 Dec 2026); its manual run is folded into the steps of
f1-scale-1205 above. Was: **READY FOR THE OWNER** (5 Dec 2026). Task F1-RELIABILITY: no more half-store
runs. Branch `f1-reliability-1205`, cut from `main`. Cause and evidence: INC-015.
Decisions: D-060 to D-063. Current rules: `docs/rules.md`.

Done on the branch (tests on fixtures, full suite green):

1. Root cause from `runs.jsonl` (INC-015): on one runner per run Shopify refused
   product `.js` and pages (3 Dec) or four stores' catalogs (5 Dec), while every other
   store answered 200; our code made every 429 the whole run's (12 s pace for all,
   a halt after 8 in a row, a witness pause to the end of the shard).
2. A 429 is one store's answer (D-063): no run-wide halt from 429s, the breaker counts
   challenge pages only, `wait_turn` fix.
3. The US-dollar proof is kept per store for 7 days in `data/currency.json` (seeded:
   117 of 117), re-read on the store's weekday or a change signal (D-060).
4. Stores not updated are said with `last_ok_at` in `runs.jsonl`, `status.json`,
   `feed.json`, the `stores-updated` badge and the dashboard; alert under 90 % (D-061).
5. Per-store holds, rows-drop re-acceptance per store (D-062); D-040 and D-041 were
   already done.

Siddharth's steps:

1. Merge `f1-reliability-1205` into `main` (fast-forward or merge; no other branch).
2. Run **one** `daily` workflow by hand on `main`: Actions → daily → Run workflow,
   leave `slot` and `by` empty. Do it today (5 Dec, before 24:00 UTC); if it is
   already 6 Dec, skip it and let the 06:17 UTC run of 6 Dec be the check, so no day
   gets two runs.
3. Do not merge `popo/magical-curie-bhb3f4` (157 stores) yet: it waits for 7 green
   runs in a row on this code.

Numbers to expect in the new last line of `data/runs.jsonl`:

| field | expect | was (3 / 5 Dec) |
|---|---|---|
| `edge.halted_reason` | absent or `null` | 429 halt / time budget |
| `stores_ok` of `stores_total` | 106 or more of 117 (90 %), most likely 113 to 116 | 59 / 64 |
| `status` | `ok` or `partial` | `partial` |
| `requests` | about 400 on 5 Dec, about 418 on 6 Dec (514 on a clean day before) | 316 / 427 |
| product pages (`request_log` "product page") | 2 on 5 Dec, 20 on 6 Dec, then 9 to 25 a day | 71 / 64 (116 on a clean day) |
| `currency.proven_today` | the stores due (2 or 20) plus any `signals` | - |
| `currency.proof_reused` | the other stores read, about 110 | - |
| `currency.not_proven` | 0 | - |
| `witness_deferred` | `recovered` equal to `deferred`, or both 0 | 55 deferred, 6 recovered on 5 Dec |
| each shard | about 13 to 17 minutes, under the 38-minute budget | 662 s / 2,304 s |
| `status.json` `last_run.stores_ok_share` | 0.9 or more; badge `stores updated` green | - |

If a store answers 429, only it is listed in `stores_not_updated` with its
`last_ok_at`; `edge.class_throttles` stays 0 unless 3 stores in a row were refused.
`darc-sport` (rate-limited in 2 runs in a row, delay 32 s) may start a 7-day rest; one
new rest does not raise an alert. An alert issue (`run-alert`) means fewer than 90 %
published or a store held: read its list, each line gives the reason and
`last_ok_at`.

## Continue here (f1-expand)

Status: **DONE** (28 Nov 2026). Task F1-SCALE PART 0: safety rules first, then
simplify, then the owner's answers and re-checks. Current rules: `docs/rules.md`.

1. Part 1, safety rules (D-040 to D-045) - `done`. Terms classifier fails closed,
   only a rows drop repeats into acceptance, strict store loader, Terms check and full
   search; terms-001/002 re-read the 129 listed stores: 15 retired by number, 114 stay.
   Published run on `main`: `20261128T101612Z` (112 of 114).
2. Part 2, simplify (D-046 to D-051, D-054) - `done`. Anonymisation layer, monthly
   Parquet, Sheet `latest` tab and per-run withdrawal deleted; checks by hand only;
   history mirrored to release `history-YYYY-MM` from `main` (24 day files on the
   first run, `20261128T105145Z`, 113 of 114).
3. Owner answers (D-052 to D-053, D-045, D-047, D-050) - `done` as decisions; D-052
   is in `sources.py`; D-050 (dashboard history JSON) and D-053 (quarantine) are for a
   later part.
4. recon-010, the one 429 retry of 24 stores (D-052) - `done`: no 429 in any retry;
   BodyGuardz joins. Pupford and Paddletek restored by name (D-055). List: 117 stores
   (100 `no_ban`, 17 `none_found`), 14 retired. One published run on `main` - see the
   last `data: run` commit.

## F1-EXPAND (done)

Status: **DONE** (28 Nov 2026). Task F1-EXPAND (owner decisions D-031 to D-037): grow the
daily monitor, freeze lifted, only stores whose terms do not ban robots (D-036). Work
happens on branch `f1-expand`; `main` is fast-forwarded when the gate is green and a run
has published.

1. JLab retired (`config/retired.yml`), history kept, shown "retired on 27 Nov 2026" - `done`.
2. Candidates: 1,218 in `checks/candidates.yml` (recon-005: 272, recon-006: 282,
   recon-007: 320, recon-008: 172 in the thin categories) - `done`.
3. Recon with the Terms field: recon-005 to recon-009 committed - `done`.
   Verify: `checks/results/recon-00N/recon.md`.
4. Store list: 117 stores (100 `no_ban`, 17 `none_found`) from recon-001..010 and the
   Terms checks terms-001..002 (D-045, D-052, D-055), regenerated
   with `python -m pricemon.sources --stores-yml` - `done` (batch 1: 71 stores; batch 2:
   58 new, D-036).
5. Public data holds only listed and retired stores (`pricemon.publicdata`, D-036) - `done`;
   the first 71-store run withdrew 18 earlier stores from data and the release asset.
6. One run a day at 06:17 UTC, sequential shards planned per 60 stores (D-033) - `done`.
   First sharded run `20261127T184909Z`: 71 of 71 stores, 303 requests, 0 retries, no
   429, 19.5 min. Batch 2 run `20261128T004003Z`: 128 of 129 stores, 3 shards, 555
   requests, 0 retries, no 429, 36 min wall; Pages deployed from `main`.
7. Feed contract (additive fields), README, dataset card, media, docs - `done`.
8. `main` fast-forwarded on 27 Nov 19:14 UTC - `done`. The dashboard on Pages deploys
   only from `main` (INC-011): one run dispatched on `main` after batch 2 - `done`.
9. Fresh review, High and Medium fixed (D-038) - `done`.
10. Grow toward about 150 stores (about 15 per category), never a `ban`: recon-008 for
    the thin categories - `done` (16 stores). Next: recon-010 on with new candidates,
    apparel (8) and outdoor (10) first.
11. Content screen v2 (D-039): colours, scents, merch, objects, tags and negations
    no longer exclude a store; real products still do - `done` (tests in
    `tests/test_screen.py`). Re-check of the safe-Terms stores that failed only on
    "excluded category" - `done` (recon-009: 4 of 5 pass; Derma E has "CBD" in its
    `product_type`).
12. 19 recon-007 stores lost to 429 retries during the double run (INC-010) - `blocked`
    on the owner: a re-check at the normal pace only helps if D-004 is waived for them.

Status: `done`, `in progress`, `todo`, `blocked`. Update after every item. Each
item says how to verify it.

1. **Scaffold, git hooks, CI** - `done`.
   uv project (`pyproject.toml`, `uv.lock`), `.githooks/commit-msg`,
   `scripts/check-commit-messages.sh`, `.github/workflows/ci.yml`.
   Verify: `uv run pytest tests/test_commit_hook.py`.
2. **Polite HTTP layer** - `done`.
   `src/pricemon/polite.py`: robots (Protego), per-store delay and jitter,
   retries on 429/5xx/network only, Retry-After, block detection, `EdgeGuard`
   run-wide pace and circuit breaker (INC-001), retry causes (INC-002).
   Verify: `uv run pytest tests/test_polite.py`.
3. **Live checks on Actions** - `done`.
   `src/pricemon/checks.py` (`recon`, `pipeline`), `.github/workflows/checks.yml`.
4. **Recon and site register** - `done`.
   `recon-001` to `recon-004` committed; owner drop rules (D-004) and reviewed
   screen hits (D-016) applied; `docs/sources.md` and `config/stores.yml`
   generated (since trimmed to 25 stores, item 21).
   Regenerate: commands in `docs/maintainers.md`.
5. **Docs for handover** - `done`.
   `docs/maintainers.md`, `docs/architecture.md`, `docs/build-progress.md`,
   `docs/decisions.md`, `docs/incidents.md`. (`docs/readme-plan.md` was folded
   into the generated README, item 18.)
6. **Store config loader** - `done`. `stores.py` (with `screen_reviewed` titles).
7. **Fetch with witnesses** - `done`, verified live in `pipeline-003` (21 stores, all witnesses matched or recorded).
   `fetch.py`; tests `tests/test_fetch.py` on fixtures in `tests/fixtures/shop/`.
8. **Models, validation, batch guard** - `done`.
   `models.py`, `normalize.py`, `guard.py`; `tests/test_models_normalize_guard.py`.
9. **Normalize and SCD2 history** - `done`.
   `history.py`; golden two-run scenario `tests/test_history.py` with
   `tests/fixtures/golden/` (`UPDATE_GOLDEN=1` to regenerate, then review).
10. **Change detection** - `done`. `changes.py`, covered by the golden scenario.
11. **Outputs** - `done`. `outputs.py`, `schedule.py`; `tests/test_outputs.py`.
    Parquet release upload is in `daily.yml` and is verified by the first
    scheduled run.
12. **Pipeline entry point** - `done`. `run.py` (exit codes 0/2/3/1), `alert.py`.
13. **Google Sheet publish** - `done`. `sheets.py`; skips without
    `GOOGLE_SA_JSON` / `GOOGLE_SHEET_ID` (not configured yet: the owner adds the
    secret and variable when wanted).
14. **Dashboard** - `done`. `site.py`, `site_assets/`; built from the
    `pipeline-003` data and checked with `node scripts/screenshots.cjs site` at
    360, 768 and 1440 px (no page scroll, no external requests, contrast >= 4.5:1,
    fonts loaded, reduced motion). `daily.yml` builds `site/` as an artifact.
15. **Daily workflow** - `done`, first scheduled run pending (06:17 UTC).
    `.github/workflows/daily.yml`; `tests/test_outputs.py` keeps its crons equal to
    `schedule.CRONS`.
16. **CI hardening** - `done`. gitleaks 8.30.1 (pinned sha256), pip-audit on the
    lockfile, 50 MB file test (`tests/test_repo_hygiene.py`).
17. **Remove the 2026 Black Friday cron lines after 1 Dec 2026** - `done` early, on
    27 Nov 2026 (D-031): `daily.yml` has one cron line; the extra slots that were due
    are kept in `schedule.past_extra_slots` for the accounting, so nothing fires in 2027.
18. **README, visuals and repo polish** - `done` (D-022 to D-024).
    `templates/README.md.j2`, `pricemon.readme`, `pricemon.visuals`,
    `scripts/make_media.sh`; dataset card, CITATION.cff, LICENSE, SECURITY.md,
    Dependabot, publish checklist, private explainer (`docs/private/`).
19. **Live pipeline dry runs** - `done`; follow-up open. `pipeline-001` held
    (INC-003); `pipeline-002` halted by the breaker (INC-004); `pipeline-003`
    partial, 21/30 stores in 27.9 min (daily settings); `pipeline-004` 0/30, IP
    throttled from the start (INC-005). **Next:** read the first scheduled run in
    `data/runs.jsonl` (06:17 UTC on 2026-11-04): stores updated,
    `edge.throttle_events`, duration. Then follow the options at the end of
    INC-005 if stores keep being lost to 429s. Do not start live checks just to
    retry: each adds load to the same throttle.
20. **GitHub Pages deploy** - `done` in the workflow (D-026): `pages` job in
    `daily.yml`, gated on the repository variable `PAGES_ENABLED`. Owner: set Pages
    source to "GitHub Actions" and `PAGES_ENABLED=true`, then run a Lighthouse audit
    on the live URL and record it in `docs/decisions.md`.
21. **45-minute budget and 25-store list** - `done` (D-020). `sources.py` trims to
    25 stores (at least 4 per category); `docs/sources.md` and `config/stores.yml`
    regenerated; request budget 38 min, step 41, job 45.
22. **BFCM flag** - `done` (D-021, D-026). `env.BFCM_RUNS_PER_DAY` is "4": the repo
    has been public since 5 Nov 2026.
23. **First real daily run** - `done`. First scheduled run 2026-11-04 (8 h late,
    INC-006); daily since then, see `data/runs.jsonl`.
24. **Public publish** - `done`, see item 25.
25. **Published in place** - `done` (2026-11-05). Public, renamed, `main`; history
    rewritten once (no `docs/private/`, no signatures); maintainers' guide at
    `docs/maintainers.md`. Remaining owner steps: `docs/publish-checklist.md`.
26. **INC-006 fixes** - `done`. Rebase with `-X theirs` in the data commit; the month
    Parquet file reverts runs whose commit did not land. The next good run repairs
    the 4 November file.
27. **Same-day watchdog** - `done` (INC-007, D-027). `.github/workflows/watchdog.yml`
    (08:47 and 16:47 UTC) starts a missed daily slot and raises a `run-alert` issue;
    the `slot` gate in `daily.yml` skips a scheduled run whose slot is filled.
    Verify: `uv run pytest tests/test_schedule.py`; on GitHub, the 2026-11-07 06:17
    UTC `schedule` run, or else the 08:47 watchdog rescue and its issue.
28. **Live checks never run on tag pushes** - `done` (INC-008).
29. **On-time dispatch and honest slot accounting** - `done` on branch `light-feed`
    (INC-009, D-028). `daily.yml` takes the `slot` input; `pricemon.schedule gate`
    decides every trigger; `status.json` has `schedule` counts and the README an
    "on time" badge. Verify: `uv run pytest tests/test_schedule.py`; on GitHub, a
    `daily, slot <time>` run started at the slot and the late `daily, schedule`
    run of the same day skipped ("already filled").
30. **Public feed** - `done` on branch `light-feed`. `src/pricemon/feed.py` writes
    `data/public/feed.json` (`steadydata.feed/v1`) atomically at the end of every ok or
    partial run; fields documented in the dataset card. Verify:
    `uv run pytest tests/test_feed.py`.
31. **SteadyData light look** - `done` on branch `light-feed` (D-029). Dashboard
    (`site.py`, `style.css`, Plus Jakarta Sans), README visuals, social preview,
    LinkedIn video and dashboard image re-rendered with `scripts/make_media.sh`.
    Verify: `node scripts/screenshots.cjs site` and `REQUIRE_PLAYWRIGHT=1 uv run pytest
    tests/test_visuals_render.py`.
32. **SteadyData contact and author line** - `done` on branch `light-feed`.
    `config/public.yml` (`email: hello@steadydata.co`, `contact`), README call to
    action, SECURITY.md, CITATION.cff, pyproject. Owner: confirm that
    hello@steadydata.co receives mail before the merge.
33. **On-time trigger with a fixed body (`slot: auto`)** - `done` (D-030).
    `pricemon.schedule.gate` resolves `auto` to the active slot within 10 minutes;
    `daily.yml` records the resolved slot. Trigger settings (the owner's own cron, D-035) in
    `docs/maintainers.md`, "On-time trigger". Verify: `uv run pytest
    tests/test_schedule.py`; on GitHub, a `daily, slot auto` run at 06:17 UTC that
    ran, and the late `daily, schedule` run of the same day skipped.
34. **Dataset on Hugging Face and Kaggle** - `done`, off until the owner adds the
    secrets (D-059). `src/pricemon/dataset.py` (`dataset/export.py`),
    `dataset/card.md.j2`, `.github/workflows/dataset.yml`. Owner steps:
    `docs/dataset-publishing.md`. Verify: `uv run pytest tests/test_dataset.py`;
    on GitHub, a manual `dataset` run on `main` without secrets logs both "upload
    skipped" lines and keeps the built release as a run download.
