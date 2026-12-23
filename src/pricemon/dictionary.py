"""The data dictionary: every column and field of the files under ``data/``, in words.

One place, read by the README and dataset-card renderers (``pricemon.readme``) and by
a test that compares it with the committed files (``tests/test_grade_buyer.py``): a
column or field a run starts writing fails that test until it is described here
(grade review of 9 Dec 2026, G-27).

Each entry is ``(field, type, meaning)``. Nested fields are written with a dot
(``guard.keys``); ``[]`` marks a list of objects (``shards[].stores``).
"""

from __future__ import annotations

from pricemon.changes import EVENT_TYPES

Field = tuple[str, str, str]

SNAPSHOT_FIELDS: list[Field] = [
    ("store_id", "text", "Store, as listed in `config/stores.yml`"),
    ("product_id", "integer", "The store's product id"),
    ("variant_id", "integer", "The store's id for this option (size, colour); unique per store"),
    (
        "handle",
        "text",
        "Product address: `https://<store>/products/<handle>` (empty for a store retired by "
        "number)",
    ),
    ("product_title", "text", "Product name as shown by the store"),
    ("variant_title", "text", "Option name (`Default Title` when there is only one)"),
    ("price_cents", "integer", "Current price in US cents"),
    (
        "compare_at_cents",
        "integer or empty",
        'The store\'s "was" (compare-at) price in US cents, when it gives one. The row is on '
        "sale only when this is above `price_cents`; many stores leave it equal to the price, "
        "which is not a sale. Never below the price: a lower value is dropped",
    ),
    ("available", "true/false", "In stock"),
    (
        "valid_from",
        "UTC time",
        'Start of the run that first saw this price, "was" price and stock state together',
    ),
]

CHANGE_FIELDS: list[Field] = [
    ("observed_at", "UTC time", "Start of the run that saw the change"),
    ("store_id", "text", "Store"),
    ("product_id", "integer", "The store's product id"),
    ("variant_id", "integer", "Product option"),
    ("handle", "text", "Product address, as in the snapshot (empty for a store retired by number)"),
    ("product_title", "text", "Product name"),
    ("variant_title", "text", "Option name"),
    ("event", "text", "One of: " + ", ".join(f"`{k}`" for k in EVENT_TYPES)),
    ("old_price_cents", "integer or empty", "Price before, US cents (empty for `new`)"),
    ("new_price_cents", "integer or empty", "Price after, US cents (empty for `removed`)"),
    ("old_compare_at_cents", "integer or empty", '"Was" price before'),
    ("new_compare_at_cents", "integer or empty", '"Was" price after'),
    (
        "price_change_pct",
        "number or empty",
        "Price change in percent, one decimal (rounded half to even), for `price_up` and "
        "`price_down`",
    ),
]

# data/runs.jsonl: one line per run.
RUN_FIELDS: list[Field] = [
    ("run_id", "text", "The run's UTC start as an id, `YYYYMMDDTHHMMSSZ`"),
    ("started_at", "UTC time", "Start of the run (of its first shard)"),
    ("finished_at", "UTC time", "End of the process step"),
    ("duration_s", "number", "Seconds from `started_at` to the end of the process step"),
    (
        "status",
        "text",
        "`ok` (every store published, apart from resting and quarantined ones), `partial` "
        "(some stores kept their last good prices), `held` (nothing published), `crashed`",
    ),
    ("trigger", "text", "The event that started it: `schedule`, `workflow_dispatch` or `local`"),
    (
        "dispatch",
        "object",
        "Only for a dispatch that named its slot: `slot` (UTC) and `by` (`trigger`: the "
        "on-time trigger; `watchdog`)",
    ),
    ("git_sha", "text", "Commit the run started from"),
    ("run_url", "text", "The GitHub Actions run"),
    ("version", "text", "Package version"),
    ("stores_total", "integer", "Stores the run covered"),
    (
        "stores_ok",
        "integer",
        "Stores read completely and not held by a store check; the stores published, except "
        "in a held run, which published none",
    ),
    ("published", "list of text", "Ids of the stores whose rows the run published"),
    (
        "stores_not_updated",
        "list of objects",
        "Stores that kept their last good rows: `store_id`, `status` (`failed`, `mismatch`, "
        "`excluded`, `held`, `quarantined`), `reason`, `last_ok_at` (start of the last run "
        "that published the store) and `health` (`quarantined`, when it is)",
    ),
    (
        "stores_resting",
        "list of objects",
        "Stores not read because they rest after rate limits in 3 runs in a row (or with "
        "their new store group, D-080): `store_id`, "
        "`status`, `reason`, `since`, `until`, `new` (the rest started with this run), "
        "`last_ok_at`",
    ),
    (
        "health",
        "object",
        "Store health after the run: `counts` per state (healthy, slow, stale, resting, "
        "quarantined), the `stale` and `quarantined` stores (`store_id`, `missed_runs`, "
        "`days_unpublished`, `last_ok_at`), and `entered_stale`, `entered_quarantine`",
    ),
    ("rows_observed", "integer", "Rows the run read and validated"),
    ("rows_live", "integer", "Rows in the snapshot after the run"),
    ("rows_published", "integer", "Live rows the run read itself (the stores it published)"),
    ("rows_carried", "integer", "Live rows kept from earlier runs (`rows_live` less the above)"),
    ("rows_rejected", "integer", "Rows that broke a validation rule and were set aside"),
    ("reject_examples", "object", "Up to 5 reject messages per store (in the detail file)"),
    ("duplicate_variants", "integer", "Options listed twice in one catalog; the first is kept"),
    (
        "compare_at_ignored",
        "integer",
        '"Was" prices below the price, or not an amount, dropped (the row stays)',
    ),
    ("free_variants", "integer", "$0 options (free gifts) left out on purpose"),
    (
        "rows_kept",
        "integer",
        "Live rows kept as they were: their option is listed with no price that can be "
        "read ($0 or no amount); for 7 days at most, then the row leaves as removed",
    ),
    ("retired_rows_closed", "integer", "Rows of retired stores taken out of the snapshot"),
    (
        "stores_added",
        "list of text",
        "Stores this run published that no run had published since they were listed "
        "(new stores, and stores listed again)",
    ),
    ("baseline_rows", "integer", "`new` events of those stores: a starting point, not changes"),
    ("events", "object", "Change events of the run by type"),
    ("requests", "integer", "Requests sent to stores"),
    ("retries", "integer", "Requests sent again after a 429, a 5xx or a network error"),
    ("retry_causes", "object", "Those retries by cause"),
    ("late_retries", "object", "Stores read once more at the end of a shard: `tried`, `recovered`"),
    (
        "witness_deferred",
        "object",
        "Second-source checks put off to the end of a shard: `deferred`, `recovered`",
    ),
    ("js_memory", "integer", "Stores published on a product `.js` match of the last 7 days"),
    (
        "currency",
        "object",
        "US-dollar proofs: `proven_today`, `proof_reused` (a proof of the last 7 days), "
        "`not_proven`, `signals` (a change signal asked for a new proof)",
    ),
    (
        "edge",
        "object",
        "The run-wide pace: `runner_refused`, `throttle_events` (429 answers), "
        "`witness_pauses`, `class_throttles`, `cooldown_s`, `final_interval_s`, "
        "`halted_reason`",
    ),
    (
        "shards",
        "list of objects",
        "The sequential shards: `shard` ([k, n]), `stores`, `duration_s`, `requests`, "
        "`runner_refused`",
    ),
    (
        "guard",
        "object",
        "The batch guard: `keys` and `holds` (`key`, `message`, and for a count or identity "
        "hold `rows_before`, `rows_now`, `ids_sample`; for a rows rise `new_ids`, the lowest "
        "new variant ids, and `new_count`, D-084), `accepted_after_repeat`, "
        "`held_stores`, `matched` (rows compared with the last good data), `price_changed`, "
        "`unexplained`, `suspicious`; added with D-087, `contained` (each run-wide hold that "
        "held only the stores it points to, with those stores) and `faults` (the run-wide "
        "holds that were a proven run-wide fault and held the run)",
    ),
    ("notes", "list of text", "Plain notes, such as an accepted catalog shrink"),
    (
        "group_first_day",
        "object",
        "Only on a new store group's first day (D-080): `first_day`, `stores` (the group), "
        "`read` of `counted` stores that were not resting or quarantined, `share`, `rested` "
        "(the group, when under 95 % were read: it rests 7 days), `note`",
    ),
    (
        "lineup",
        "object",
        "Only when the daily list changed this run, or could not keep 150 stores (D-084): "
        "`on` (the day), `listed` (stores on the list), `benched` (each `id` and `why`: "
        "not published on the last 2 runs for a reason of its own), `joined` (each `id`, "
        "with `replaces` when it took a benched store's place), `alert` (under 150 stores "
        "and no trial graduate ready), `note` (the trial vault was not read)",
    ),
    (
        "rows_rise_confirmed",
        "list of objects",
        "Only when a store's rows rise was backed and published this run (D-084): "
        "`store_id`, `rows_before`, `rows_now`, `new_ids_seen_again` (the held run's new "
        "variant ids, all read again), `second_source_product` (the new product whose `.js` "
        "matched, US dollars proven)",
    ),
    ("pace", "object", "`slower_next_run`: stores read slower next run, with their delay (s)"),
    (
        "next_run",
        "object",
        "When the next run is due (D-087): `at` (UTC) and `why` (`retry`: the one same-day "
        "retry, about 90 minutes after this run; `daily`: the next daily slot)",
    ),
    (
        "feed",
        "object",
        "The public feed of this run (every finished run writes it, a held run too, D-087): "
        "`written`, `bytes`, `daily_rows_dropped`, or `why` / `error` when it was not written",
    ),
    ("feed_written", "true/false", "Whether the run wrote the public feed"),
    (
        "summary",
        "object",
        "Counts over the per-store reports: `js_checked`, `js_match`, `js_compare_at_diffs` "
        '("was" prices that differed in the product `.js`: a mismatch, the store is not '
        "published that day), "
        "`js_reused`, `jsonld_checked`, `jsonld_match`, `usd_stores`, `usd_reused`, `blocked`, "
        "`variants_held_back`, `variants_held`",
    ),
    (
        "run_log",
        "object",
        "`bytes` (this file with this line), `detail_bytes`, `alert_bytes` (30 MB)",
    ),
    ("detail", "text", "Path of the run's detail file under `data/`"),
    ("stores", "list of objects", "The per-store reports (in the detail file)"),
    ("error", "text", "Only for a crashed run: the error"),
    (
        "withdrawn_stores",
        "integer",
        "Only in runs before 28 Nov 2026: stores later taken out of this record by hand",
    ),
    (
        "parquet_rows",
        "integer",
        "Only in runs up to 28 Nov 2026: rows of the monthly Parquet file of that time",
    ),
]

# data/status.json. ``schedule.*`` and ``last_run.*`` are its two objects.
STATUS_FIELDS: list[Field] = [
    ("generated_at", "UTC time", "When the file was written"),
    ("first_run", "UTC time", "Start of the first good (ok or partial) run"),
    ("days_running", "integer", "Days from the first good run to the day written, inclusive"),
    ("runs_total", "integer", "All runs in the run log"),
    ("runs_good", "integer", "ok or partial runs"),
    ("runs_held", "integer", "Held runs"),
    ("missed_runs", "integer", "Due slots with no run at all (`schedule.missed`)"),
    ("missed_slots", "list of UTC times", "Those slots, the newest 10"),
    ("rows_today", "integer", "Live rows read by today's last good run itself"),
    ("stores_read_today", "integer", "Stores that run published"),
    ("stores_listed", "integer", "Stores the latest run covered"),
    ("schedule.on_time_window_h", "integer", "Hours after a slot that still count as on time"),
    ("schedule.slots", "integer", "Due slots so far (06:17 UTC each day, and 6 extra in 2026)"),
    ("schedule.delivered", "integer", "Slots with a good run, late or not"),
    (
        "schedule.delivered_complete",
        "integer",
        "Delivered slots whose run published at least `complete_share` of its stores",
    ),
    ("schedule.partial", "integer", "Delivered slots below that share"),
    ("schedule.complete_share", "number", "0.9"),
    (
        "schedule.on_time",
        "integer",
        "Slots whose first run, good or held, started within the window",
    ),
    ("schedule.late", "integer", "Slots whose first good run started later the same UTC day"),
    ("schedule.held", "integer", "Slots whose only runs were held"),
    ("schedule.missed", "integer", "Slots with no run"),
    ("schedule.pending", "integer", "The current slot, while its window is open and empty"),
    ("schedule.partial_slots", "list of UTC times", "The newest 10 slots delivered in part"),
    ("schedule.late_slots", "list of UTC times", "The newest 10 late slots (`late` counts all)"),
    ("schedule.missed_slots", "list of UTC times", "The newest 10 missed slots"),
    ("schedule.on_time_since", "UTC time", "First slot started by the on-time trigger"),
    (
        "schedule.since",
        "object",
        "Counts from that slot on: `slots`, `on_time`, `late`, `held`, `missed`",
    ),
    ("schedule.on_time_pct", "number", "`since.on_time` of `since.slots`, in percent"),
    ("schedule.note", "text", "How the slots before the on-time trigger went, in one sentence"),
    ("last_run.run_id", "text", "The latest run, whatever its status"),
    ("last_run.started_at", "UTC time", "Its start"),
    ("last_run.status", "text", "As `status` in the run log"),
    ("last_run.duration_s", "number", "As in the run log"),
    ("last_run.stores_ok", "integer", "As in the run log"),
    ("last_run.stores_total", "integer", "As in the run log"),
    ("last_run.stores_published", "integer", "Stores it published (0 for a held run)"),
    ("last_run.stores_stale", "integer", "Stores whose live prices are from an earlier run"),
    ("last_run.stores_ok_share", "number", "`stores_published` of `stores_total`, 0 to 1"),
    ("last_run.rows_live", "integer", "As in the run log"),
    ("last_run.rows_observed", "integer", "As in the run log"),
    ("last_run.rows_published", "integer", "As in the run log"),
    ("last_run.rows_carried", "integer", "As in the run log"),
    ("last_run.hold_reasons", "list of text", "The guard's hold messages"),
    (
        "last_run.held_label",
        "text",
        'Null unless the run was held (D-087): "Held for a check · last good data <date> · '
        'next run <time>", as the dashboard and the feed show it',
    ),
    ("last_run.next_run_at", "text", "When the next run is due, UTC (D-087)"),
    ("last_run.stores_not_updated", "list of objects", "As in the run log"),
    ("last_run.stores_resting", "integer", "Number of resting stores"),
    ("last_run.resting", "list of objects", "Resting stores: `store_id`, `until`, `last_ok_at`"),
]

# A store's report in data/runs/YYYY/<run_id>.json (``stores[]``).
DETAIL_FIELDS: list[Field] = [
    ("store_id", "text", "Store"),
    ("host", "text", "The store's configured host"),
    (
        "status",
        "text",
        "`ok`, `failed`, `mismatch` (the product `.js` disagreed), `excluded`, `held`, "
        "`resting`, `quarantined`",
    ),
    ("reason", "text", "Why the store was not published, when it was not"),
    ("products", "integer", "Products read"),
    ("variants", "integer", "Options read, before free and repeated ones are left out"),
    ("pages", "integer", "Catalog pages read"),
    ("requests", "integer", "Requests sent to the store"),
    ("retries", "integer", "Requests sent again"),
    ("retry_causes", "list of text", "Why (`http 429`, `http 503`, a network error)"),
    ("retry_details", "list of text", "Each retry: cause, request kind, `Retry-After`"),
    (
        "request_log",
        "list",
        "Each request: seconds since its shard of the run started, kind, answer. "
        "Dropped after 60 days",
    ),
    ("elapsed_s", "number", "Seconds spent on the store"),
    (
        "rows_kept",
        "object",
        "Only when the run kept rows of the store as they were (see `rows_kept` of the "
        "run): option id and the day it was first kept",
    ),
    ("currencies", "list of text", "Currencies its product page showed in this run"),
    (
        "witnesses",
        "list of objects",
        "The second-source check of the product picked for the day (fields below). "
        "Dropped after 60 days",
    ),
    ("content_flags", "object", "Excluded categories the content screen found, with titles"),
    ("jsonld_disagrees", "list of text", "JSON-LD price differences (recorded, not blocking)"),
    ("late_retry", "text", "Outcome of the late retry, when there was one"),
    (
        "witness_skipped",
        "list of text",
        "Products picked for the check that were not on the storefront",
    ),
    ("witness_deferred", "text", "Outcome of a check put off to the end of the shard"),
    ("currency_check", "text", "How US dollars were proven: `proven today`, `proven <date>`"),
    ("currency_signal", "text", "A change signal that asked for a new proof"),
    ("class_wide_429s", "integer", "429 answers given while several stores were refused"),
    ("js_memory", "text", "Date of the `.js` match that stood in for a refused check"),
    (
        "catalog_age_s",
        "integer",
        "Seconds a cache had held the catalog's oldest answer, from its `Age` header; empty "
        "when no answer carried one. From 20 hours on the store is not published that run",
    ),
]

WITNESS_FIELDS: list[Field] = [
    ("product_id", "integer", "The product picked for the check"),
    ("handle", "text", "Its handle"),
    ("js", "text", "Product `.js` against the catalog: `match`, `mismatch`, `missing`"),
    ("js_compared", "integer", "Options compared"),
    ("js_price_diffs", "integer", "Options whose price differed (a mismatch)"),
    ("js_stock_diffs", "integer", "Options whose stock differed (a mismatch)"),
    (
        "js_compare_at_diffs",
        "integer",
        'Options whose "was" price differed (a mismatch, like a price that differed)',
    ),
    ("jsonld", "text", "The page's JSON-LD: `match`, `mismatch`, `no_offers`, `missing`"),
    ("jsonld_compared", "integer", "Offers compared"),
    ("jsonld_price_diffs", "integer", "Offers whose price differed (recorded only)"),
    ("jsonld_stock_diffs", "integer", "Offers whose stock differed (recorded only)"),
    ("first_diff", "text", "The first JSON-LD price difference"),
    ("currencies", "list of text", "Currencies of the JSON-LD offers"),
    ("theme_currency", "text", "The theme's active currency"),
    (
        "theme_rate",
        "text",
        "The theme's conversion rate from the shop's currency (`1.0`: not converted)",
    ),
    ("page", "text", "The product page this run: `read`, `not due`, `rate-limited`, `http <n>`"),
]

# The small state files a run writes beside the data.
STATE_FILES: list[Field] = [
    (
        "badges/*.json",
        "six files",
        "shields.io endpoint files (`schemaVersion`, `label`, `message`, `color`): "
        "`days-running`, `last-run`, `missed-runs`, `on-time-runs`, `rows-today`, "
        "`stores-updated`",
    ),
    (
        "currency.json",
        "object",
        "`updated_at`, `note`; `stores.<id>`: the latest product-page currency reading "
        "(`proven_at`, `currencies`, `host`, `handle`, `run_id`, and `page`: whether that "
        "page's prices were the catalog's, `match` or `mismatch`); `js_checks.<id>`: the latest "
        "product `.js` check (`checked_at`, `result`, `handle`, `run_id`)",
    ),
    (
        "pace.json",
        "object",
        "`updated_at`, `note`; `stores.<id>`: a store read slower or resting (`delay_s`, "
        "`clean_runs`, `last_rate_limited`, `rate_limited_runs`, `resting_since`, "
        "`resting_until`, and `rest_reason` when a new store group rests, D-080)",
    ),
]


def names(fields: list[Field]) -> list[str]:
    return [name for name, _, _ in fields]
