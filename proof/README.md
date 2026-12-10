# Proof: the F1 weekly battle

This folder is written by `python -m pricemon.battle.proof` from the battle's public aggregates (`proof/runs/*.json`, `proof/stores.json`) and is never edited by hand. Method, tiers and outcomes: [docs/battle.md](../docs/battle.md). Every interval is a 95% Wilson score interval from the run's own counts. Stores are counted by tier and category; none is named here. The same rows, with every count, are in [history.csv](history.csv).

<p align="center">
  <img src="trend.svg" width="760" alt="F1 weekly battle, 1 run(s) from 10 Dec 2026 to 10 Dec 2026: in the newest, 71.4% (192 of 269; 65.7% to 76.4%) of the stores reached were read ok, 0 crashed, 0 bugs flagged.">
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

## Newest run: 10 Dec 2026

Outcomes per tier (counts; the ok share of the stores reached with its 95% interval).

| Tier | Reached | Ok | partial | rate-limited | blocked | closed | no /products.json | parse error | wrong currency | held by a check | crash | not reached |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| T1 | 84 | 84.5% (71 of 84; 75.3% to 90.7%) | 0 | 3 | 0 | 0 | 0 | 0 | 1 | 9 | 0 | 0 |
| T2 | 5 | 20% (1 of 5; 3.6% to 62.5%) | 1 | 1 | 0 | 0 | 0 | 0 | 0 | 2 | 0 | 0 |
| T3 | 110 | 86.4% (95 of 110; 78.7% to 91.6%) | 2 | 8 | 0 | 0 | 0 | 0 | 0 | 5 | 0 | 0 |
| T4 | 60 | 28.3% (17 of 60; 18.5% to 40.8%) | 2 | 1 | 0 | 0 | 0 | 0 | 26 | 14 | 0 | 0 |
| T5 | 10 | 80% (8 of 10; 49% to 94.3%) | 0 | 1 | 0 | 0 | 0 | 0 | 0 | 1 | 0 | 0 |

| Category | Reached | Ok | Bugs flagged | For review |
|---|---|---|---|---|
| apparel | 35 | 74.3% (26 of 35; 57.9% to 85.8%) | 0 | 0 |
| audio | 18 | 77.8% (14 of 18; 54.8% to 91%) | 0 | 0 |
| beauty | 20 | 90% (18 of 20; 69.9% to 97.2%) | 0 | 0 |
| coffee tea | 36 | 58.3% (21 of 36; 42.2% to 72.9%) | 0 | 0 |
| fitness | 13 | 92.3% (12 of 13; 66.7% to 98.6%) | 0 | 0 |
| home kitchen | 18 | 83.3% (15 of 18; 60.8% to 94.2%) | 0 | 0 |
| other | 57 | 43.9% (25 of 57; 31.8% to 56.7%) | 0 | 1 |
| outdoor | 21 | 81% (17 of 21; 60% to 92.3%) | 0 | 0 |
| pet | 15 | 93.3% (14 of 15; 70.2% to 98.8%) | 0 | 0 |
| tech accessories | 21 | 81% (17 of 21; 60% to 92.3%) | 0 | 1 |
| toys kids | 15 | 86.7% (13 of 15; 62.1% to 96.3%) | 0 | 0 |

Flags (each is a store in the private record; docs/battle.md says what each means): currency_suspect 2.
