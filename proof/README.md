# Proof: the F1 weekly battle

This folder is written by `python -m pricemon.battle.proof` from the battle's public aggregates (`proof/runs/*.json`, `proof/stores.json`) and is never edited by hand. Method, tiers and outcomes: [docs/battle.md](../docs/battle.md). Every interval is a 95% Wilson score interval from the run's own counts. Stores are counted by tier and category; none is named here. The same rows, with every count, are in [history.csv](history.csv).

<p align="center">
  <img src="trend.svg" width="760" alt="F1 weekly battle, 4 run(s) from 10 Dec 2026 to 27 Dec 2026: in the newest, 42.4% (114 of 269; 36.6% to 48.4%) of the stores reached were read ok, 0 crashed, 0 bugs flagged.">
</p>

## The store list

Built on 10 Dec 2026: 269 Shopify stores, every one with a Terms of Service reading of `no_ban` from F1's own Terms pipeline, dated 27 Nov 2026 to 10 Dec 2026. The list itself is private; these are its counts.

| Tier | Stores | Wanted |
|---|---|---|
| T1 small plain stores | 84 | 150 (66 short) |
| T2 big catalogs | 5 | 150 (145 short) |
| T3 variants, sales and was prices | 110 | 150 (40 short) |
| T4 other markets and currencies | 60 | 150 (90 short) |
| T5 hard stores | 10 | 150 (140 short) |
| All | 269 | 1,000 (731 short) |

| Category | T1 | T2 | T3 | T4 | T5 | All |
|---|---|---|---|---|---|---|
| apparel | 3 | 0 | 24 | 7 | 1 | 35 |
| audio | 8 | 0 | 7 | 3 | 0 | 18 |
| beauty | 10 | 0 | 8 | 1 | 1 | 20 |
| coffee tea | 12 | 1 | 7 | 15 | 1 | 36 |
| fitness | 3 | 0 | 7 | 1 | 2 | 13 |
| home kitchen | 6 | 0 | 11 | 0 | 1 | 18 |
| other | 15 | 3 | 11 | 28 | 0 | 57 |
| outdoor | 7 | 1 | 11 | 1 | 1 | 21 |
| pet | 8 | 0 | 6 | 0 | 1 | 15 |
| tech accessories | 3 | 0 | 13 | 4 | 1 | 21 |
| toys kids | 9 | 0 | 5 | 0 | 1 | 15 |

## Runs

| Run | Stores read | Reached | Ok (95% interval) | Crashes | Bugs flagged | For review | Requests | Actions minutes |
|---|---|---|---|---|---|---|---|---|
| [10 Dec 2026](runs/battle-2026-12-10.json) | 269 of 269 | 269 | 71.4% (192 of 269; 65.7% to 76.4%) | 0 | 0 | 2 | 1,648 | 140.0 |
| [10 Dec 2026](runs/battle-2026-12-10-r2.json) | 269 of 269 | 269 | 71.8% (193 of 269; 66.1% to 76.8%) | 0 | 0 | 0 | 1,664 | 129.6 |
| [19 Dec 2026](runs/battle-2026-12-19.json) | 269 of 269 | 269 | 73.6% (198 of 269; 68% to 78.5%) | 0 | 0 | 0 | 1,741 | 143.5 |
| [27 Dec 2026](runs/battle-2026-12-27.json) | 269 of 269 | 269 | 42.4% (114 of 269; 36.6% to 48.4%) | 0 | 0 | 1 | 1,354 | 174.7 |

## Newest run: 27 Dec 2026

Outcomes per tier (counts; the ok share of the stores reached with its 95% interval).

| Tier | Reached | Ok | partial | rate-limited | blocked | closed | no /products.json | parse error | wrong currency | held by a check | crash | not reached |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| T1 | 84 | 54.8% (46 of 84; 44.1% to 65%) | 0 | 31 | 0 | 0 | 0 | 0 | 1 | 6 | 0 | 0 |
| T2 | 5 | 40% (2 of 5; 11.8% to 76.9%) | 0 | 2 | 0 | 0 | 0 | 0 | 0 | 1 | 0 | 0 |
| T3 | 110 | 48.2% (53 of 110; 39.1% to 57.4%) | 0 | 51 | 0 | 0 | 0 | 0 | 0 | 6 | 0 | 0 |
| T4 | 60 | 13.3% (8 of 60; 6.9% to 24.2%) | 0 | 26 | 0 | 0 | 0 | 0 | 20 | 6 | 0 | 0 |
| T5 | 10 | 50% (5 of 10; 23.7% to 76.3%) | 0 | 5 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |

| Category | Reached | Ok | Bugs flagged | For review |
|---|---|---|---|---|
| apparel | 35 | 37.1% (13 of 35; 23.2% to 53.7%) | 0 | 1 |
| audio | 18 | 50% (9 of 18; 29% to 71%) | 0 | 0 |
| beauty | 20 | 50% (10 of 20; 29.9% to 70.1%) | 0 | 0 |
| coffee tea | 36 | 41.7% (15 of 36; 27.1% to 57.8%) | 0 | 0 |
| fitness | 13 | 61.5% (8 of 13; 35.5% to 82.3%) | 0 | 0 |
| home kitchen | 18 | 33.3% (6 of 18; 16.3% to 56.2%) | 0 | 0 |
| other | 57 | 26.3% (15 of 57; 16.7% to 39%) | 0 | 0 |
| outdoor | 21 | 61.9% (13 of 21; 40.9% to 79.2%) | 0 | 0 |
| pet | 15 | 66.7% (10 of 15; 41.7% to 84.8%) | 0 | 0 |
| tech accessories | 21 | 47.6% (10 of 21; 28.3% to 67.6%) | 0 | 0 |
| toys kids | 15 | 33.3% (5 of 15; 15.2% to 58.3%) | 0 | 0 |

Flags (each is a store in the private record; docs/battle.md says what each means): catalog_cut 1.
