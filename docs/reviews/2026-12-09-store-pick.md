# Store pick for 150+ from 10 Dec 2026 (D-080)

Owner, 9 Dec 2026 16:56 IST: grow the public monitor to 150+ stores now, keeping only
stores that work for a lifetime ("choose best lifetime working sites"). This file is the
evidence for the pick, built from committed files only (no request to any store):
`data/runs/2026/<run_id>.json` and `data/runs.jsonl` for the stores listed now,
`checks/results/recon-011/` and `recon-012/` for the 40 new stores (D-068).

## The runs counted

The 11 on-time runs (06:17 UTC slot) from 29 Nov to 9 Dec 2026. Three were run-wide
incident days: 3 Dec (INC-014: one throttled page type halted a shard), 5 and 6 Dec
(INC-015: half-store runs after the INC-013/014 fixes; fixed 6 Dec). A store's failure on
those days is counted apart, in the "incident" columns, not as its own.

| run | status | stores read | of | incident day |
|---|---|---:|---:|---|
| `20261129T061715Z` | partial | 116 | 117 |  |
| `20261130T061717Z` | partial | 115 | 117 |  |
| `20261201T061714Z` | held | 116 | 117 |  |
| `20261202T061715Z` | partial | 115 | 117 |  |
| `20261203T061709Z` | partial | 59 | 117 | yes |
| `20261204T061715Z` | partial | 116 | 117 |  |
| `20261205T061711Z` | partial | 64 | 117 | yes |
| `20261206T061716Z` | partial | 60 | 117 | yes |
| `20261207T061709Z` | ok | 116 | 117 |  |
| `20261208T061709Z` | partial | 115 | 117 |  |
| `20261209T061709Z` | partial | 115 | 117 |  |

The 1 Dec run was held run-wide (a batch guard hold, D-006): its per-store reads are
counted as reads, as the stores answered.

## The pick

| | stores |
|---|---:|
| listed on `main` (9 Dec run) | 117 |
| retired 9 Dec: `jones-natural-chews` (no priced products, D-079) | -1 |
| retired 9 Dec: `takeya`, `darc-sport` (chronic 429 at our pace, D-080) | -2 |
| base from 10 Dec | 114 |
| new, group 1, from 10 Dec 2026 | 19 |
| new, group 2, from 11 Dec 2026 | 21 |
| **public list from 11 Dec 2026** | **154** |

- **Retired (3):** `jones-natural-chews` (D-079: every variant $0, no priced row),
  `takeya` and `darc-sport` (below). Each through `python -m pricemon.retire`, dated
  2026-12-09, with its reason in `config/retired.yml`; their history stays.
- **Moved (1):** `broadsheet-coffee` from group 1 to group 2: its Terms page was not
  found (`none_found`, http 404), the thinnest Terms evidence of group 1. The four other
  `none_found` new stores were in group 2 already.
- **Out (0):** no new store had a 429, a retry, a robots crawl-delay or a stop in recon.
- **Kept:** every other store. Since 7 Dec only `takeya` and `darc-sport` failed on their
  own; no other store got a 429 outside the incident days since 29 Nov.

### Why takeya and darc-sport

- **`takeya`:** read in 6 of 11 runs; 429 responses on its own days 16, on incident days 6. 2 Dec: retries exhausted: http 429; 8 Dec: retries exhausted: http 429; 9 Dec: retries exhausted: http 429.
- **`darc-sport`:** read in 2 of 11 runs; 429 responses on its own days 18, on incident days 4. 30 Nov: retries exhausted: http 429; 1 Dec: retries exhausted: http 429; 2 Dec: retries exhausted: http 429; 4 Dec: retries exhausted: http 429; 7 Dec: resting (rate-limited) until 12 Dec 2026; 8 Dec: resting (rate-limited) until 12 Dec 2026; 9 Dec: resting (rate-limited) until 12 Dec 2026.

On a failing day both answered 4 catalog pages, then `/products.json` with 429 and
`Retry-After: 60` on every retry and in the late retry pass; such a read spent about
470 s of its shard (`takeya` 466 s on 9 Dec, `darc-sport` 473 s on 4 Dec) against 80 to
135 s for a good read. A slower pace for `darc-sport` (75 s, D-071) never got a run: it
has rested since 6 Dec. We do not go faster or use proxies (`docs/rules.md`), so neither
store works for a lifetime at our pace.

## Stores listed now (116 before the pick)

Columns: runs read (ok) of 11; own failures; failures on incident days; runs resting;
429 responses on its own days / on incident days; reasons of its own failures.

| store | category | ok | failed (own) | failed (incident) | resting | 429 own / incident | pick | own reasons |
|---|---|---:|---:|---:|---:|---|---|---|
| `64-audio` | Audio | 9 | 0 | 2 | 0 | 0 / 2 | keep |  |
| `aer` | Outdoor | 9 | 0 | 2 | 0 | 0 / 0 | keep |  |
| `aeropress` | Coffee & tea | 9 | 0 | 2 | 0 | 0 / 0 | keep |  |
| `albany-park` | Home & kitchen | 10 | 0 | 1 | 0 | 0 / 0 | keep |  |
| `altec-lansing` | Audio | 11 | 0 | 0 | 0 | 0 / 0 | keep |  |
| `american-barbell` | Fitness | 10 | 0 | 1 | 0 | 0 / 0 | keep |  |
| `angel-dear` | Toys & kids | 8 | 0 | 3 | 0 | 0 / 0 | keep |  |
| `assault-fitness` | Fitness | 11 | 0 | 0 | 0 | 0 / 0 | keep |  |
| `audeze` | Audio | 10 | 0 | 1 | 0 | 0 / 0 | keep |  |
| `azio` | Tech accessories | 10 | 0 | 1 | 0 | 0 / 0 | keep |  |
| `baby-brezza` | Toys & kids | 9 | 0 | 2 | 0 | 0 / 1 | keep |  |
| `bandolier` | Tech accessories | 10 | 0 | 1 | 0 | 0 / 0 | keep |  |
| `barebones-living` | Outdoor | 10 | 0 | 1 | 0 | 0 / 1 | keep |  |
| `beauty-bakerie` | Beauty | 10 | 0 | 1 | 0 | 0 / 0 | keep |  |
| `beautyblender` | Beauty | 10 | 0 | 1 | 0 | 0 / 0 | keep |  |
| `big-agnes` | Outdoor | 8 | 0 | 3 | 0 | 0 / 1 | keep |  |
| `bodyguardz` | Tech accessories | 10 | 0 | 1 | 0 | 0 / 0 | keep |  |
| `boxiecat` | Pet | 10 | 0 | 1 | 0 | 0 / 1 | keep |  |
| `cabeau` | Outdoor | 11 | 0 | 0 | 0 | 0 / 0 | keep |  |
| `camille-rose` | Beauty | 8 | 0 | 3 | 0 | 0 / 5 | keep |  |
| `cleer-audio` | Audio | 10 | 0 | 1 | 0 | 0 / 0 | keep |  |
| `clixo` | Toys & kids | 10 | 0 | 1 | 0 | 0 / 0 | keep |  |
| `crosley` | Audio | 10 | 0 | 1 | 0 | 0 / 0 | keep |  |
| `dagne-dover` | Apparel | 8 | 1 | 2 | 0 | 0 / 4 | keep | 29 Nov: no currency proof on sampled product pages |
| `danessa-myricks-beauty` | Beauty | 10 | 0 | 1 | 0 | 0 / 1 | keep |  |
| `darc-sport` | Fitness | 2 | 4 | 1 | 4 | 18 / 4 | retired (D-080) | 30 Nov: retries exhausted: http 429; 1 Dec: retries exhausted: http 429; 2 Dec: retries exhausted: http 429; 4 Dec: retries exhausted: http 429; 7 Dec: resting (rate-limited) until 12 Dec 2026; 8 Dec: resting (rate-limited) until 12 Dec 2026; 9 Dec: resting (rate-limited) until 12 Dec 2026 |
| `dogwood-coffee` | Coffee & tea | 9 | 0 | 2 | 0 | 0 / 1 | keep |  |
| `earthbath` | Pet | 10 | 0 | 1 | 0 | 0 / 0 | keep |  |
| `elevate-jump-ropes` | Fitness | 9 | 0 | 2 | 0 | 0 / 0 | keep |  |
| `elixr-coffee` | Coffee & tea | 8 | 0 | 3 | 0 | 0 / 5 | keep |  |
| `exotic-nutrition` | Pet | 9 | 0 | 2 | 0 | 0 / 0 | keep |  |
| `field-company` | Home & kitchen | 10 | 0 | 1 | 0 | 0 / 0 | keep |  |
| `foamnasium` | Toys & kids | 9 | 0 | 2 | 0 | 0 / 0 | keep |  |
| `four-barrel-coffee` | Coffee & tea | 9 | 0 | 2 | 0 | 0 / 2 | keep |  |
| `gamma-sports` | Fitness | 10 | 0 | 1 | 0 | 0 / 0 | keep |  |
| `get-rx-d` | Fitness | 10 | 0 | 1 | 0 | 0 / 4 | keep |  |
| `gir` | Home & kitchen | 10 | 0 | 1 | 0 | 0 / 0 | keep |  |
| `grado-labs` | Audio | 11 | 0 | 0 | 0 | 0 / 0 | keep |  |
| `gravity-blanket` | Home & kitchen | 10 | 0 | 1 | 0 | 0 / 1 | keep |  |
| `grovia` | Toys & kids | 9 | 0 | 2 | 0 | 0 / 1 | keep |  |
| `haba-usa` | Toys & kids | 10 | 0 | 1 | 0 | 0 / 0 | keep |  |
| `half-magic` | Beauty | 11 | 0 | 0 | 0 | 0 / 0 | keep |  |
| `heine-brothers-coffee` | Coffee & tea | 9 | 0 | 2 | 0 | 0 / 0 | keep |  |
| `hyperlite-mountain-gear` | Outdoor | 9 | 0 | 2 | 0 | 0 / 1 | keep |  |
| `hyperwear` | Fitness | 9 | 0 | 2 | 0 | 0 / 4 | keep |  |
| `hyperx` | Audio | 9 | 0 | 2 | 0 | 0 / 0 | keep |  |
| `incipio` | Tech accessories | 8 | 0 | 3 | 0 | 0 / 0 | keep |  |
| `innersense-organic-beauty` | Beauty | 9 | 0 | 2 | 0 | 0 / 0 | keep |  |
| `jambys` | Apparel | 10 | 0 | 1 | 0 | 0 / 0 | keep |  |
| `jeffree-star-cosmetics` | Beauty | 9 | 0 | 2 | 0 | 0 / 0 | keep |  |
| `jones-natural-chews` | Pet | 8 | 0 | 3 | 0 | 0 / 1 | retired (D-079) |  |
| `joola` | Fitness | 10 | 0 | 1 | 0 | 0 / 0 | keep |  |
| `juuk-design` | Tech accessories | 10 | 0 | 1 | 0 | 0 / 0 | keep |  |
| `juvia-s-place` | Beauty | 11 | 0 | 0 | 0 | 0 / 0 | keep |  |
| `keap` | Home & kitchen | 10 | 0 | 1 | 0 | 0 / 0 | keep |  |
| `kettl` | Coffee & tea | 9 | 0 | 2 | 0 | 0 / 2 | keep |  |
| `klean-kanteen` | Home & kitchen | 11 | 0 | 0 | 0 | 0 / 0 | keep |  |
| `lady-white-co` | Apparel | 9 | 0 | 2 | 0 | 0 / 0 | keep |  |
| `linksoul` | Apparel | 10 | 0 | 1 | 0 | 0 / 0 | keep |  |
| `little-partners` | Toys & kids | 10 | 0 | 1 | 0 | 0 / 0 | keep |  |
| `madcap-coffee` | Coffee & tea | 11 | 0 | 0 | 0 | 0 / 0 | keep |  |
| `maple-landmark` | Toys & kids | 10 | 0 | 1 | 0 | 0 / 4 | keep |  |
| `mighty-paw` | Pet | 10 | 0 | 1 | 0 | 0 / 0 | keep |  |
| `milani-cosmetics` | Beauty | 9 | 0 | 2 | 0 | 0 / 0 | keep |  |
| `mockingbird` | Toys & kids | 9 | 0 | 2 | 0 | 0 / 0 | keep |  |
| `modkat` | Pet | 10 | 0 | 1 | 0 | 0 / 0 | keep |  |
| `nanit` | Toys & kids | 11 | 0 | 0 | 0 | 0 / 1 | keep |  |
| `nest-new-york` | Home & kitchen | 9 | 0 | 2 | 0 | 0 / 0 | keep |  |
| `newton-baby` | Toys & kids | 10 | 0 | 1 | 0 | 0 / 0 | keep |  |
| `nugget` | Toys & kids | 10 | 0 | 1 | 0 | 0 / 0 | keep |  |
| `numi-organic-tea` | Coffee & tea | 9 | 0 | 2 | 0 | 0 / 0 | keep |  |
| `onsen` | Home & kitchen | 9 | 0 | 2 | 0 | 0 / 0 | keep |  |
| `oofos` | Fitness | 9 | 0 | 2 | 0 | 0 / 1 | keep |  |
| `p-l-a-y-pet-lifestyle-and-you` | Pet | 9 | 0 | 2 | 0 | 0 / 0 | keep |  |
| `pa-lante-packs` | Outdoor | 11 | 0 | 0 | 0 | 0 / 0 | keep |  |
| `paddletek` | Fitness | 9 | 0 | 2 | 0 | 0 / 0 | keep |  |
| `pair-of-thieves` | Apparel | 10 | 0 | 1 | 0 | 0 / 0 | keep |  |
| `paravel` | Outdoor | 9 | 0 | 2 | 0 | 0 / 0 | keep |  |
| `pawstruck` | Pet | 9 | 0 | 2 | 0 | 0 / 0 | keep |  |
| `peak-pilates` | Fitness | 9 | 0 | 2 | 0 | 0 / 0 | keep |  |
| `pebblebee` | Tech accessories | 10 | 0 | 1 | 0 | 0 / 0 | keep |  |
| `pique` | Coffee & tea | 9 | 0 | 2 | 0 | 0 / 0 | keep |  |
| `polarpro` | Tech accessories | 10 | 0 | 1 | 0 | 0 / 0 | keep |  |
| `prodigal` | Coffee & tea | 10 | 0 | 1 | 0 | 0 / 0 | keep |  |
| `pupford` | Pet | 11 | 0 | 0 | 0 | 0 / 0 | keep |  |
| `puro-sound-labs` | Audio | 11 | 0 | 0 | 0 | 0 / 0 | keep |  |
| `rain-design` | Tech accessories | 9 | 0 | 2 | 0 | 0 / 0 | keep |  |
| `richer-poorer` | Apparel | 11 | 0 | 0 | 0 | 0 / 0 | keep |  |
| `sabrent` | Tech accessories | 10 | 0 | 1 | 0 | 0 / 0 | keep |  |
| `saris` | Fitness | 9 | 0 | 2 | 0 | 0 / 0 | keep |  |
| `schoolhouse` | Home & kitchen | 10 | 0 | 1 | 0 | 0 / 0 | keep |  |
| `scosche` | Tech accessories | 8 | 1 | 2 | 0 | 0 / 0 | keep | 30 Nov: no currency proof on sampled product pages |
| `scotch-porter` | Beauty | 9 | 0 | 2 | 0 | 0 / 2 | keep |  |
| `sheets-giggles` | Home & kitchen | 9 | 0 | 2 | 0 | 0 / 5 | keep |  |
| `sigma-beauty` | Beauty | 8 | 0 | 3 | 0 | 0 / 7 | keep |  |
| `snuggle-me-organic` | Toys & kids | 11 | 0 | 0 | 0 | 0 / 0 | keep |  |
| `sphero` | Toys & kids | 9 | 0 | 2 | 0 | 0 / 0 | keep |  |
| `spibelt` | Fitness | 9 | 0 | 2 | 0 | 0 / 5 | keep |  |
| `stamina-products` | Fitness | 9 | 0 | 2 | 0 | 0 / 1 | keep |  |
| `sundown-audio` | Audio | 8 | 0 | 3 | 0 | 0 / 3 | keep |  |
| `sunski` | Apparel | 10 | 0 | 1 | 0 | 0 / 1 | keep |  |
| `sweet-bloom-coffee` | Coffee & tea | 10 | 0 | 1 | 0 | 0 / 0 | keep |  |
| `takeya` | Home & kitchen | 6 | 3 | 2 | 0 | 16 / 6 | retired (D-080) | 2 Dec: retries exhausted: http 429; 8 Dec: retries exhausted: http 429; 9 Dec: retries exhausted: http 429 |
| `the-honest-kitchen` | Pet | 8 | 0 | 3 | 0 | 0 / 0 | keep |  |
| `thinx` | Apparel | 9 | 0 | 2 | 0 | 0 / 0 | keep |  |
| `timbuk2` | Outdoor | 9 | 0 | 2 | 0 | 0 / 3 | keep |  |
| `tivoli-audio` | Audio | 10 | 0 | 1 | 0 | 0 / 0 | keep |  |
| `tom-bihn` | Tech accessories | 9 | 0 | 2 | 0 | 0 / 0 | keep |  |
| `tortuga` | Outdoor | 11 | 0 | 0 | 0 | 0 / 0 | keep |  |
| `tower-paddle-boards` | Outdoor | 9 | 0 | 2 | 0 | 0 / 0 | keep |  |
| `tula-skincare` | Beauty | 9 | 0 | 2 | 0 | 0 / 0 | keep |  |
| `ubbi` | Toys & kids | 11 | 0 | 0 | 0 | 0 / 0 | keep |  |
| `vatic-pro` | Fitness | 9 | 0 | 2 | 0 | 0 / 1 | keep |  |
| `verve-coffee-roasters` | Coffee & tea | 8 | 0 | 3 | 0 | 0 / 5 | keep |  |
| `vivo` | Tech accessories | 9 | 0 | 2 | 0 | 0 / 0 | keep |  |
| `wildbird` | Toys & kids | 11 | 0 | 0 | 0 | 0 / 0 | keep |  |
| `workrite-ergonomics` | Tech accessories | 10 | 0 | 1 | 0 | 0 / 7 | keep |  |

`dagne-dover` (29 Nov) and `scosche` (30 Nov) each had one own failure, "no currency
proof on sampled product pages", none since; no 429 on their own days. Kept.

## The 40 new stores (recon-011 and recon-012)

Recon read each store once, at the daily pace (4 s and jitter, run-wide interval 4 s).
Columns: 429s and retries seen for the store; robots.txt crawl-delay; products and
variants; the `.js` cross-check; the Terms verdict and its source; the group before
(D-076, 9 Dec) and now.

| store | category | recon | 429 / retries | crawl-delay | products | variants | .js | terms | group before | group now | note |
|---|---|---|---|---|---:|---:|---|---|---|---|---|
| `alaffia` | Beauty | recon-012 | 0 / 0 | none | 97 | 100 | match | no_ban (read) | 14 Dec | 10 Dec |  |
| `american-bass` | Audio | recon-011 | 0 / 0 | none | 470 | 650 | match | no_ban (read) | 14 Dec | 10 Dec |  |
| `astral` | Outdoor | recon-011 | 0 / 0 | none | 92 | 1426 | match | no_ban (read) | 14 Dec | 10 Dec |  |
| `autodromo` | Apparel | recon-011 | 0 / 0 | none | 25 | 100 | match | no_ban (read) | 14 Dec | 10 Dec |  |
| `clckr` | Tech accessories | recon-012 | 0 / 0 | none | 106 | 186 | match | no_ban (read) | 14 Dec | 10 Dec |  |
| `dustin-s-fishtanks` | Pet | recon-012 | 0 / 0 | none | 201 | 346 | match | no_ban (read) | 14 Dec | 10 Dec | no JSON-LD currency (theme proves USD, as 11 listed stores) |
| `earpeace` | Audio | recon-011 | 0 / 0 | none | 46 | 337 | match | no_ban (read) | 14 Dec | 10 Dec |  |
| `fireside-outdoor` | Outdoor | recon-011 | 0 / 0 | none | 32 | 108 | match | no_ban (read) | 14 Dec | 10 Dec | no JSON-LD currency (theme proves USD, as 11 listed stores) |
| `flair-espresso` | Coffee & tea | recon-012 | 0 / 0 | none | 131 | 185 | match | no_ban (read) | 14 Dec | 10 Dec |  |
| `in-pursuit-of-tea` | Coffee & tea | recon-012 | 0 / 0 | none | 372 | 537 | match | no_ban (read) | 14 Dec | 10 Dec |  |
| `jack-black` | Beauty | recon-012 | 0 / 0 | none | 121 | 154 | match | no_ban (read) | 14 Dec | 10 Dec |  |
| `k-h-pet-products` | Pet | recon-012 | 0 / 0 | none | 145 | 326 | match | no_ban (read) | 14 Dec | 10 Dec |  |
| `krewe` | Apparel | recon-011 | 0 / 0 | none | 359 | 373 | match | no_ban (read) | 14 Dec | 10 Dec |  |
| `linsoul` | Audio | recon-011 | 0 / 0 | none | 810 | 2216 | match | no_ban (read) | 14 Dec | 10 Dec |  |
| `pactimo` | Outdoor | recon-011 | 0 / 0 | none | 170 | 867 | match | no_ban (read) | 14 Dec | 10 Dec |  |
| `parker-clay` | Apparel | recon-011 | 0 / 0 | none | 265 | 297 | match | no_ban (read) | 14 Dec | 10 Dec |  |
| `saint-frank-coffee` | Coffee & tea | recon-012 | 0 / 0 | none | 42 | 137 | match | no_ban (read) | 14 Dec | 10 Dec |  |
| `tenkara-usa` | Outdoor | recon-011 | 0 / 0 | none | 67 | 169 | match | no_ban (read) | 14 Dec | 10 Dec |  |
| `vigilante-coffee` | Coffee & tea | recon-012 | 0 / 0 | none | 94 | 399 | match | no_ban (read) | 14 Dec | 10 Dec | no JSON-LD currency (theme proves USD, as 11 listed stores) |
| `advanced-elements` | Outdoor | recon-011 | 0 / 0 | none | 2147 | 2155 | match | no_ban (read) | 16 Dec | 11 Dec |  |
| `aperion-audio` | Audio | recon-011 | 0 / 0 | none | 135 | 303 | match | no_ban (read) | 16 Dec | 11 Dec |  |
| `baboon-to-the-moon` | Outdoor | recon-011 | 0 / 0 | none | 53 | 278 | match | no_ban (read) | 16 Dec | 11 Dec | no JSON-LD currency (theme proves USD, as 11 listed stores) |
| `bad-birdie` | Apparel | recon-011 | 0 / 0 | none | 326 | 1652 | match | no_ban (read) | 16 Dec | 11 Dec |  |
| `broadsheet-coffee` | Coffee & tea | recon-012 | 0 / 0 | none | 34 | 514 | match | none_found (http 404) | 14 Dec | 11 Dec | moved: Terms not found |
| `cat-cloud` | Coffee & tea | recon-012 | 0 / 0 | none | 35 | 261 | match | no_ban (read) | 16 Dec | 11 Dec |  |
| `floating-leaves-tea` | Coffee & tea | recon-012 | 0 / 0 | none | 36 | 68 | match | no_ban (read) | 16 Dec | 11 Dec |  |
| `fringe-studio` | Pet | recon-012 | 0 / 0 | none | 872 | 891 | match | no_ban (read) | 16 Dec | 11 Dec |  |
| `gordini` | Outdoor | recon-011 | 0 / 0 | none | 146 | 1401 | match | no_ban (read) | 16 Dec | 11 Dec |  |
| `honest-amish` | Beauty | recon-012 | 0 / 0 | none | 41 | 57 | match | no_ban (read) | 16 Dec | 11 Dec |  |
| `hsu-research` | Audio | recon-011 | 0 / 0 | none | 18 | 25 | match | no_ban (read) | 16 Dec | 11 Dec |  |
| `magnepan` | Audio | recon-011 | 0 / 0 | none | 16 | 192 | match | none_found (http 404) | 16 Dec | 11 Dec |  |
| `moshi` | Tech accessories | recon-012 | 0 / 0 | none | 163 | 568 | match | no_ban (read) | 16 Dec | 11 Dec |  |
| `mother-tongue-coffee` | Coffee & tea | recon-012 | 0 / 0 | none | 17 | 347 | match | none_found (http 404) | 16 Dec | 11 Dec |  |
| `myles-apparel` | Apparel | recon-011 | 0 / 0 | none | 103 | 1169 | match | no_ban (read) | 16 Dec | 11 Dec |  |
| `natural-farm` | Pet | recon-012 | 0 / 0 | none | 96 | 164 | match | none_found (robots.txt disallows /policies/terms-of-service) | 16 Dec | 11 Dec |  |
| `railcar-fine-goods` | Apparel | recon-011 | 0 / 0 | none | 443 | 2717 | match | no_ban (read) | 16 Dec | 11 Dec |  |
| `renogy` | Outdoor | recon-011 | 0 / 0 | none | 260 | 875 | match | no_ban (read) | 16 Dec | 11 Dec |  |
| `sparrow-coffee` | Coffee & tea | recon-012 | 0 / 0 | none | 19 | 345 | match | none_found (http 404) | 16 Dec | 11 Dec |  |
| `toaks` | Outdoor | recon-011 | 0 / 0 | none | 115 | 142 | match | no_ban (read) | 16 Dec | 11 Dec |  |
| `true-botanicals` | Beauty | recon-012 | 0 / 0 | none | 51 | 59 | match | no_ban (read) | 16 Dec | 11 Dec |  |

All 40: no 429 and no retry, no crawl-delay, no stop, `.js` prices matched, currency
USD, content screen clean or reviewed (`config/screen-review.yml`: Renogy, Saint Frank
Coffee, Vigilante Coffee, Sparrow Coffee). The recon runs did see 429s elsewhere (15
candidates stopped on them, none listed). Four new stores show no JSON-LD offer currency
on their product page; 11 stores listed now have the same note in their recon and all
hold a valid US-dollar proof in `data/currency.json` (9 Dec), so it is not a risk.

## The fallback

If the run of 10 or 11 Dec (a group's first day) reads under 95 % of its stores that are
not resting or quarantined, the newest group rests for 7 days from the next run and the
run says so (D-080; `group_first_day` in the run record, a note and the alert). Public
text says no "150+" until the claim rule is met: 3 runs in a row with at least 95 % of
the stores read.
