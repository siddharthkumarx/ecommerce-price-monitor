# Recon `recon-011`

- started: 2026-12-03T21:38:58+00:00, finished: 2026-12-03T23:38:35+00:00
- run: https://github.com/siddharthkumarx/ecommerce-price-monitor/actions/runs/47208804177
- candidates: 192, passed: 88 (variant cap 3000)
- run-wide request interval: 4.0s + jitter; halted: no

| store | category | host | robots | products.json | .js | reachable | shopify | products | variants | in stock | .js check | JSON-LD cur | Shopify cur | meta country | reqs | terms | result |
|---|---|---|---|---|---|---|---|---:|---:|---:|---|---|---|---|---:|---|---|
| ABLE | apparel | www.ableclothing.com | ok | yes | yes | yes | yes | 103 | 579 | 75% | match | USD | USD | US | 6 | ban | PASS |
| Ace Marks | apparel | www.acemarks.com | ok | yes | yes | yes | yes | 84 | 2097 | 78% | match | USD | USD | US | 6 | ban | PASS |
| Alala | apparel | alalastyle.com | ok | yes | yes | yes | yes | 0 | 0 | - | - | - | - | US | 4 | ban | fail: empty catalog, currency not proven USD, product .js unavailable |
| Albion Fit | apparel | albionfit.com | ok | yes | yes | yes | yes | 500 | 3722+ | 73% | match | USD | USD | US | 7 | ban | fail: catalog too large |
| Andar | apparel | www.andar.com | ok | yes | yes | yes | yes | 182 | 1944 | 57% | match | USD | USD | US | 6 | ban | PASS |
| AUrate | apparel | auratenewyork.com | ok | yes | yes | yes | yes | 500 | 6368+ | 66% | match | USD | USD | US | 7 | ban | fail: catalog too large, excluded category: tobacco/vape |
| Autodromo | apparel | autodromo.com | ok | yes | yes | yes | yes | 25 | 100 | 76% | match | USD | USD | US | 6 | no_ban | PASS |
| Bad Birdie | apparel | badbirdiegolf.com | ok | yes | yes | yes | yes | 326 | 1652 | 59% | match | USD | USD | US | 7 | no_ban | PASS |
| Balega | apparel | balega.com | ok | yes | yes | yes | yes | 45 | 553 | 91% | match | USD | USD | US | 6 | ban | PASS |
| Ball and Buck | apparel | ballandbuck.com | ok | yes | yes | yes | yes | 204 | 1071 | 77% | match | USD | USD | US | 6 | ban | PASS |
| Barbell Apparel | apparel | barbellapparel.com | ok | yes | yes | yes | yes | 123 | 4125 | 76% | match | USD | USD | US | 6 | ban | fail: catalog too large |
| Barefoot Dreams | apparel | www.barefootdreams.com | ok | yes | yes | yes | yes | 500 | 3752+ | 77% | match | USD | USD | US | 7 | ban | fail: catalog too large |
| Batsheva | apparel | batsheva.com | ok | yes | yes | yes | yes | 167 | 1011 | 82% | match | USD | USD | US | 6 | ban | PASS |
| Beach Riot | apparel | beachriot.com | ok | yes | yes | yes | yes | 750 | 3763+ | 75% | match | USD | USD | US | 8 | ban | fail: catalog too large |
| BedHead Pajamas | apparel | bedheadpjs.com | ok | yes | yes | yes | yes | 249 | 1925 | 50% | match | USD | USD | US | 6 | ban | fail: excluded category: weapons |
| Bedrock Sandals | apparel | bedrocksandals.com | ok | yes | yes | yes | yes | 37 | 883 | 84% | match | USD | USD | US | 6 | ban | PASS |
| Bison Made | apparel | bisonmade.com | unreachable | - | - | no | no | - | - | - | - | - | - | - | 4 | - | fail: blocked |
| Brew Watch Co. | apparel | www.brew-watches.com | ok | yes | yes | yes | yes | 51 | 57 | 86% | match | USD | USD | US | 6 | ban | PASS |
| Brother Vellies | apparel | brothervellies.com | ok | yes | yes | yes | yes | 264 | 861 | 48% | match | USD | USD | US | 7 | ban | fail: excluded category: tobacco/vape |
| Caddis | apparel | caddislife.com | ok | yes | yes | yes | yes | 500 | 5163+ | 94% | match | USD | USD | US | 7 | ban | fail: catalog too large |
| Caron Callahan | apparel | caroncallahan.com | ok | yes | yes | yes | yes | 99 | 636 | 46% | match | USD | USD | US | 6 | ban | PASS |
| Catbird | apparel | www.catbirdnyc.com | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| Chisos | apparel | chisosboots.com | unreachable | - | - | no | no | - | - | - | - | - | - | - | 4 | - | fail: blocked |
| Clare V. | apparel | www.clarev.com | ok | yes | yes | yes | yes | - | - | - | match | - | USD | US | 9 | - | fail: blocked mid-recon, empty catalog, needed 429 retries |
| Coco and Breezy | apparel | cocoandbreezy.com | ok | yes | yes | yes | yes | 137 | 361 | 85% | match | USD | USD | US | 6 | ban | PASS |
| Craft & Lore | apparel | craftandlore.com | ok | yes | yes | yes | yes | 155 | 1568 | 81% | match | USD | USD | US | 6 | ban | PASS |
| Crap Eyewear | apparel | www.crapeyewear.com | ok | yes | yes | yes | yes | 128 | 131 | 89% | match | USD | USD | US | 6 | ban | PASS |
| Distil Union | apparel | distilunion.com | ok | yes | yes | yes | yes | 92 | 339 | 61% | match | USD | USD | US | 6 | ban | PASS |
| Dovetail Workwear | apparel | dovetailworkwear.com | ok | yes | yes | yes | yes | 132 | 4652 | 66% | match | USD | USD | US | 6 | ban | fail: catalog too large |
| Duckworth | apparel | www.duckworthco.com | ok | yes | yes | yes | yes | 94 | 1558 | 49% | match | USD | USD | US | 6 | ban | PASS |
| Earth Runners | apparel | www.earthrunners.com | ok | yes | yes | yes | yes | 73 | 4661 | 54% | match | USD | USD | US | 6 | no_ban | fail: catalog too large |
| Eberjey | apparel | eberjey.com | ok | yes | yes | no | no | - | - | - | - | - | - | - | 2 | - | fail: blocked |
| Electric & Rose | apparel | electricandrose.com | ok | yes | yes | yes | yes | 212 | 1019 | 82% | match | USD | USD | US | 6 | ban | PASS |
| Everybody.World | apparel | everybody.world | ok | yes | yes | yes | yes | 212 | 1395 | 81% | match | USD | USD | US | 6 | ban | PASS |
| Farm to Feet | apparel | www.farmtofeet.com | ok | yes | yes | yes | yes | 142 | 796 | 64% | match | USD | USD | US | 6 | ban | PASS |
| FITS | apparel | www.fitssock.com | ok | yes | yes | yes | yes | 136 | 1163 | 77% | match | USD | USD | US | 6 | ban | PASS |
| Gigi Pip | apparel | www.gigipip.com | ok | no | yes | no | no | - | - | - | - | - | - | - | 1 | - | fail: robots disallows |
| Ginew | apparel | ginew.com | unreachable | - | - | no | no | - | - | - | - | - | - | - | 4 | - | fail: blocked |
| Glassy Eyewear | apparel | glassyeyewear.com | ok | yes | yes | yes | yes | 82 | 308 | 57% | match | USD | USD | US | 6 | ban | PASS |
| Grayers | apparel | www.grayers.com | ok | yes | yes | yes | yes | 500 | 3120+ | 63% | match | USD | USD | US | 7 | ban | fail: catalog too large |
| Groceries Apparel | apparel | groceriesapparel.com | ok | yes | yes | yes | yes | 56 | 954 | 97% | match | USD | USD | US | 6 | ban | PASS |
| Hatch Collection | apparel | www.hatchcollection.com | ok | yes | yes | yes | yes | - | - | - | match | USD | USD | US | 9 | - | fail: blocked mid-recon, empty catalog, needed 429 retries |
| Hyer Boots | apparel | hyerboots.com | ok | yes | yes | yes | yes | 128 | 1941 | 62% | match | USD | USD | US | 6 | ban | PASS |
| Ilana Kohn | apparel | www.ilanakohn.com | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| Ingrid & Isabel | apparel | www.ingridandisabel.com | ok | yes | yes | yes | yes | 205 | 1593 | 80% | match | USD | USD | US | 6 | ban | PASS |
| Kindred Bravely | apparel | www.kindredbravely.com | ok | yes | yes | yes | yes | - | - | - | match | USD | USD | US | 9 | - | fail: blocked mid-recon, empty catalog, needed 429 retries |
| Known Supply | apparel | knownsupply.com | ok | yes | yes | yes | yes | 500 | 3157+ | 70% | match | USD | USD | US | 7 | ban | fail: catalog too large |
| Koral | apparel | koral.com | unreachable | - | - | no | no | - | - | - | - | - | - | - | 4 | - | fail: blocked |
| Kortni Jeane | apparel | www.kortnijeane.com | ok | yes | yes | yes | yes | 750 | 4033+ | 45% | match | USD | USD | US | 8 | ban | fail: catalog too large |
| KREWE | apparel | www.krewe.com | ok | yes | yes | yes | yes | 359 | 373 | 96% | match | USD | USD | US | 9 | no_ban | PASS |
| Lake Pajamas | apparel | lakepajamas.com | ok | yes | yes | yes | yes | 321 | 2171 | 84% | match | USD | USD | US | 7 | ban | PASS |
| Local Eclectic | apparel | localeclectic.com | ok | yes | yes | no | no | - | - | - | - | - | - | - | 2 | - | fail: blocked |
| Lorier Watches | apparel | www.lorierwatches.com | ok | yes | yes | yes | yes | 14 | 28 | 57% | match | USD | USD | US | 6 | ban | PASS |
| M.Gemi | apparel | mgemi.com | ok | yes | yes | yes | yes | 250 | 3241+ | 5% | match | USD | USD | US | 7 | ban | fail: catalog too large |
| Mansur Gavriel | apparel | www.mansurgavriel.com | ok | yes | yes | yes | yes | 205 | 986 | 72% | match | USD | USD | US | 6 | ban | PASS |
| Martenero | apparel | martenero.com | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| Melin | apparel | melin.com | ok | yes | yes | yes | yes | 533 | 1535 | 60% | match | USD | USD | US | 8 | ban | PASS |
| Montce | apparel | www.montce.com | ok | yes | yes | yes | yes | - | - | - | match | USD | USD | US | 13 | - | fail: blocked mid-recon, empty catalog, needed 429 retries |
| Mountain Khakis | apparel | www.mountainkhakis.com | ok | yes | yes | yes | yes | 250 | 3587+ | 11% | match | USD | USD | US | 6 | ban | fail: catalog too large |
| Myles Apparel | apparel | mylesapparel.com | ok | yes | yes | yes | yes | 103 | 1169 | 54% | match | USD | USD | US | 6 | no_ban | PASS |
| Nodus Watches | apparel | noduswatches.com | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| Parker Clay | apparel | parkerclay.com | ok | yes | yes | yes | yes | 265 | 297 | 78% | match | USD | USD | US | 7 | no_ban | PASS |
| Peepers | apparel | www.peepers.com | ok | yes | yes | yes | yes | 316 | 4282 | 83% | match | USD | USD | US | 7 | ban | fail: catalog too large |
| Pepper | apparel | www.wearpepper.com | ok | yes | yes | yes | yes | 201 | 1888 | 62% | match | - | USD | US | 6 | ban | PASS |
| Point6 | apparel | point6.com | ok | yes | yes | yes | yes | 110 | 743 | 48% | match | USD | USD | US | 6 | ban | PASS |
| Printfresh | apparel | printfresh.com | ok | yes | yes | yes | yes | 249 | 1254 | 73% | match | USD | USD | US | 6 | ban | PASS |
| Proof Eyewear | apparel | proofeyewear.com | unreachable | - | - | no | no | - | - | - | - | - | - | - | 4 | - | fail: blocked |
| Rachel Comey | apparel | rachelcomey.com | ok | yes | yes | yes | yes | 500 | 3521+ | 79% | match | USD | USD | US | 7 | no_ban | fail: catalog too large |
| Railcar Fine Goods | apparel | railcarfinegoods.com | ok | yes | yes | yes | yes | 443 | 2717 | 58% | match | USD | USD | US | 7 | no_ban | PASS |
| Raleigh Workshop | apparel | raleighworkshop.com | missing-4xx | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| Roam Luggage | apparel | www.roamluggage.com | ok | yes | yes | yes | yes | 157 | 333 | 91% | match | USD | USD | US | 6 | ban | PASS |
| ROKA | apparel | www.roka.com | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| Rowing Blazers | apparel | rowingblazers.com | ok | yes | yes | yes | yes | 708 | 3713 | 65% | match | USD | USD | US | 8 | ban | fail: catalog too large |
| Sarah Flint | apparel | www.sarahflint.com | ok | yes | yes | yes | yes | 250 | 4080+ | 28% | match | USD | USD | US | 6 | ban | fail: catalog too large |
| Sea New York | apparel | seanewyork.com | missing-4xx | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| Senreve | apparel | senreve.com | ok | no | no | no | no | - | - | - | - | - | - | - | 1 | - | fail: robots disallows |
| Shady Rays | apparel | shadyrays.com | ok | yes | yes | yes | yes | 500 | 3663+ | 97% | match | USD | USD | US | 7 | ban | fail: catalog too large |
| Shockoe Atelier | apparel | shockoeatelier.com | ok | yes | yes | yes | yes | 61 | 440 | 52% | match | USD | USD | US | 6 | ban | PASS |
| Sid Mashburn | apparel | shopmashburn.com | ok | yes | yes | yes | yes | 1000 | 3737+ | 75% | match | - | USD | US | 9 | ban | fail: catalog too large |
| Smathers & Branson | apparel | www.smathersandbranson.com | ok | yes | yes | yes | yes | - | - | - | match | USD | USD | US | 13 | - | fail: blocked mid-recon, empty catalog, needed 429 retries |
| Soft Star Shoes | apparel | www.softstarshoes.com | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| Solid & Striped | apparel | www.solidandstriped.com | ok | yes | yes | yes | yes | - | - | - | match | USD | USD | US | 9 | - | fail: blocked mid-recon, empty catalog, needed 429 retries |
| State Bags | apparel | statebags.com | ok | yes | yes | yes | yes | 405 | 1421 | 85% | match | USD | USD | US | 7 | ban | PASS |
| Strut-This | apparel | strutthis.com | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| Taos Footwear | apparel | taosfootwear.com | ok | yes | yes | yes | yes | 319 | 3023 | 75% | match | USD | USD | US | 7 | no_ban | fail: catalog too large |
| Thread Wallets | apparel | www.threadwallets.com | ok | yes | yes | yes | yes | 1236 | 1356 | 100% | match | USD | USD | US | 10 | ban | PASS |
| Trayvax | apparel | www.trayvax.com | ok | yes | yes | yes | yes | 148 | 225 | 64% | match | USD | USD | US | 6 | ban | PASS |
| Ultracor | apparel | ultracor.com | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| Vaer Watches | apparel | www.vaerwatches.com | ok | yes | yes | yes | yes | 158 | 659 | 74% | match | USD | USD | US | 6 | ban | PASS |
| Vitamin A | apparel | www.vitaminaswim.com | ok | yes | yes | yes | yes | 732 | 3028 | 83% | match | USD | USD | US | 8 | ban | fail: catalog too large |
| Voormi | apparel | voormi.com | ok | yes | yes | yes | yes | 70 | 634 | 78% | match | USD | USD | US | 6 | ban | PASS |
| Weiss Watch | apparel | weisswatch.com | ok | no | no | no | no | - | - | - | - | - | - | - | 1 | - | fail: robots disallows |
| William Murray Golf | apparel | www.williammurraygolf.com | ok | yes | yes | yes | yes | 276 | 1362 | 74% | match | USD | USD | US | 7 | ban | fail: excluded category: alcohol |
| American Bass | audio | americanbassusa.com | ok | yes | yes | yes | yes | 470 | 650 | 65% | match | USD | USD | US | 7 | no_ban | PASS |
| Aperion Audio | audio | www.aperionaudio.com | ok | yes | yes | yes | yes | 135 | 303 | 76% | match | USD | USD | US | 6 | no_ban | PASS |
| Ascend Acoustics | audio | www.ascendacoustics.com | ok | yes | yes | yes | yes | 42 | 256 | 95% | match | - | USD | US | 6 | ban | PASS |
| AudioQuest | audio | www.audioquest.com | ok | yes | yes | yes | yes | 248 | 1647 | 58% | match | USD | USD | US | 6 | ban | PASS |
| Blue Jeans Cable | audio | www.bluejeanscable.com | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| Bottlehead | audio | bottlehead.com | ok | yes | yes | yes | yes | 39 | 131 | 99% | match | USD | USD | US | 6 | ban | PASS |
| Brainwavz | audio | www.brainwavzaudio.com | ok | yes | yes | yes | yes | 564 | 688 | 82% | match | USD | USD | HK | 8 | ban | PASS |
| Cardas Audio | audio | www.cardas.com | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| DD Audio | audio | ddaudio.com | ok | yes | yes | no | no | - | - | - | - | - | - | - | 2 | - | fail: blocked |
| Decibullz | audio | decibullz.com | ok | yes | yes | yes | yes | 29 | 52 | 96% | match | USD | USD | US | 6 | ban | PASS |
| Diamond Audio | audio | diamondaudio.com | ok | yes | yes | yes | yes | 456 | 566 | 96% | match | USD | USD | US | 7 | ban | PASS |
| EarPeace | audio | www.earpeace.com | ok | yes | yes | yes | yes | 46 | 337 | 99% | match | USD | USD | US | 6 | no_ban | PASS |
| Elusive Disc | audio | elusivedisc.com | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| Etymotic | audio | etymotic.com | ok | yes | yes | yes | yes | 41 | 82 | 85% | match | USD | USD | US | 6 | ban | PASS |
| GoldenEar | audio | www.goldenear.com | ok | yes | yes | no | no | - | - | - | - | - | - | - | 2 | - | fail: blocked |
| Hsu Research | audio | hsuresearch.com | ok | yes | yes | yes | yes | 18 | 25 | 84% | match | USD | USD | US | 6 | no_ban | PASS |
| Kicker | audio | www.kicker.com | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| Kimber Kable | audio | d1antxu1o2zyn2.cloudfront.net | ok | yes | yes | no | no | - | - | - | - | - | - | - | 2 | - | fail: blocked |
| Linsoul | audio | www.linsoul.com | ok | yes | yes | yes | yes | 810 | 2216 | 91% | match | USD | USD | US | 9 | no_ban | PASS |
| Magnepan | audio | magnepan.com | ok | yes | yes | yes | yes | 16 | 192 | 15% | match | USD | USD | US | 11 | none_found | PASS |
| MartinLogan | audio | martinlogan.com | ok | yes | yes | no | no | - | - | - | - | - | - | - | 5 | - | fail: blocked |
| Music Direct | audio | www.musicdirect.com | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| NVX Audio | audio | nvxaudio.com | unreachable | - | - | no | no | - | - | - | - | - | - | - | 4 | - | fail: blocked |
| Odyssey Cases | audio | odysseygear.com | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| Power Sound Audio | audio | powersoundaudio.com | missing-4xx | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| Rogue Audio | audio | rogueaudio.com | missing-4xx | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| Rythmik Audio | audio | rythmikaudio.com | missing-4xx | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| Sky High Car Audio | audio | skyhighcaraudio.com | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| Sonic Electronix | audio | sonicelectronix.com | ok | yes | yes | no | no | - | - | - | - | - | - | - | 2 | - | fail: blocked |
| Sound Qubed | audio | soundqubed.com | ok | yes | yes | no | no | - | - | - | - | - | - | - | 2 | - | fail: blocked |
| Stinger | audio | stingerdrive.com | ok | yes | yes | yes | yes | 295 | 319 | 91% | match | USD | USD | US | 7 | ban | PASS |
| Zu Audio | audio | zuaudio.com | unreachable | - | - | no | no | - | - | - | - | - | - | - | 4 | - | fail: blocked |
| ZVOX | audio | zvox.com | ok | yes | yes | yes | yes | 41 | 74 | 55% | match | USD | USD | US | 6 | ban | PASS |
| 4FRNT | outdoor | 4frnt.com | ok | yes | yes | yes | yes | 73 | 214 | 83% | match | USD | USD | US | 6 | ban | PASS |
| Advanced Elements | outdoor | www.confluenceoutdoor.com | ok | yes | yes | yes | yes | 2147 | 2155 | 71% | match | USD | USD | US | 14 | no_ban | PASS |
| Alpaka | outdoor | alpakagear.com | ok | yes | yes | yes | yes | 143 | 464 | 78% | match | USD | USD | US | 6 | ban | PASS |
| ALPS Mountaineering | outdoor | alpsmountaineering.com | ok | yes | yes | no | no | - | - | - | - | - | - | - | 2 | - | fail: blocked |
| Aqua-Bound | outdoor | www.aquabound.com | ok | yes | yes | yes | yes | 123 | 1869 | 91% | match | USD | USD | US | 6 | ban | fail: excluded category: alcohol |
| Astral | outdoor | astraldesigns.com | ok | yes | yes | yes | yes | 92 | 1426 | 78% | match | USD | USD | US | 6 | no_ban | PASS |
| Baboon to the Moon | outdoor | baboontothemoon.com | ok | yes | yes | yes | yes | 53 | 278 | 76% | match | - | USD | US | 6 | no_ban | PASS |
| BearVault | outdoor | bearvault.com | ok | yes | yes | yes | yes | 30 | 69 | 64% | match | USD | USD | US | 6 | ban | PASS |
| Bison Coolers | outdoor | www.bisoncoolers.com | ok | yes | yes | yes | yes | 178 | 226 | 86% | match | USD | USD | US | 6 | ban | fail: excluded category: weapons |
| BOCO Gear | outdoor | bocogear.com | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| Breeo | outdoor | breeo.com | ok | yes | yes | yes | yes | 108 | 529 | 84% | match | USD | USD | US | 6 | ban | PASS |
| Canyon Coolers | outdoor | canyoncoolers.com | ok | yes | yes | yes | yes | 107 | 416 | 64% | match | USD | USD | US | 6 | ban | PASS |
| Catch Co. | outdoor | catchco.com | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| ClimbOn | outdoor | climbon.com | unreachable | - | - | no | no | - | - | - | - | - | - | - | 4 | - | fail: blocked |
| Club Ride | outdoor | www.clubrideapparel.com | ok | yes | yes | yes | yes | 60 | 1053 | 73% | match | USD | USD | US | 6 | ban | PASS |
| Coolibar | outdoor | www.coolibar.com | ok | yes | yes | yes | yes | 499 | 2512 | 46% | match | USD | USD | US | 7 | ban | PASS |
| Engel Coolers | outdoor | engelcoolers.com | ok | yes | yes | yes | yes | 190 | 1047 | 44% | match | USD | USD | US | 6 | ban | fail: excluded category: alcohol |
| Fasthouse | outdoor | www.fasthouse.com | ok | yes | yes | yes | yes | - | - | - | match | USD | USD | US | 9 | - | fail: blocked mid-recon, empty catalog, needed 429 retries |
| Fenix Lighting | outdoor | www.fenixlighting.com | ok | yes | yes | yes | yes | 477 | 758 | 56% | match | USD | USD | US | 7 | no_ban | fail: excluded category: weapons |
| Fireside Outdoor | outdoor | firesideoutdoor.com | ok | yes | yes | yes | yes | 32 | 108 | 100% | match | - | USD | US | 6 | no_ban | PASS |
| Gordini | outdoor | gordini.com | ok | yes | yes | yes | yes | 146 | 1401 | 87% | match | USD | USD | US | 6 | no_ban | PASS |
| Grizzly Coolers | outdoor | grizzlycoolers.com | ok | yes | yes | yes | yes | 288 | 999 | 82% | match | USD | USD | US | 7 | ban | PASS |
| Hala Gear | outdoor | halagear.com | ok | yes | yes | yes | yes | 92 | 422 | 91% | match | USD | USD | US | 6 | ban | PASS |
| Headsweats | outdoor | www.headsweats.com | ok | yes | yes | yes | yes | - | - | - | match | USD | USD | US | 9 | - | fail: blocked mid-recon, empty catalog, needed 429 retries |
| J Skis | outdoor | jskis.com | ok | yes | yes | yes | yes | 535 | 2305 | 31% | match | USD | USD | US | 8 | ban | fail: excluded category: alcohol |
| Katabatic Gear | outdoor | katabaticgear.com | ok | yes | yes | yes | yes | 39 | 547 | 76% | match | - | USD | US | 6 | ban | PASS |
| King Cage | outdoor | kingcage.com | ok | yes | yes | yes | yes | 25 | 50 | 18% | match | USD | USD | US | 6 | ban | PASS |
| Kodiak Canvas | outdoor | kodiakcanvas.com | ok | yes | yes | yes | yes | 182 | 242 | 84% | match | USD | USD | US | 6 | ban | PASS |
| Kokatat | outdoor | kokatat.com | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| Lion Energy | outdoor | lionenergy.com | ok | yes | yes | yes | yes | 46 | 46 | 65% | match | USD | USD | US | 6 | ban | PASS |
| Mad Rock | outdoor | madrock.com | ok | yes | yes | yes | yes | 164 | 683 | 81% | match | USD | USD | US | 6 | ban | PASS |
| Mountain Laurel Designs | outdoor | mountainlaureldesigns.com | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| MPOWERD | outdoor | mpowerd.com | missing-4xx | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| Never Summer | outdoor | neversummer.com | ok | yes | yes | yes | yes | 105 | 608 | 66% | match | USD | USD | US | 6 | ban | PASS |
| Nomadix | outdoor | nomadix.com | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| ORCA Coolers | outdoor | orcacoolers.com | ok | yes | yes | yes | yes | 0 | 0 | - | - | - | - | US | 4 | ban | fail: empty catalog, currency not proven USD, product .js unavailable |
| Outdoor Research | outdoor | www.outdoorresearch.com | ok | yes | yes | yes | yes | 239 | 4697 | 69% | match | USD | USD | US | 6 | ban | fail: catalog too large |
| Pactimo | outdoor | www.pactimo.com | ok | yes | yes | yes | yes | 170 | 867 | 70% | match | USD | USD | US | 6 | no_ban | PASS |
| Paul Component Engineering | outdoor | www.paulcomp.com | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| Redington | outdoor | farbank.com | missing-4xx | yes | yes | yes | yes | 750 | 4224+ | 82% | match | USD | USD | US | 8 | ban | fail: catalog too large |
| Renogy | outdoor | www.renogy.com | ok | yes | yes | yes | yes | 260 | 875 | 79% | match | USD | USD | US | 7 | no_ban | fail: excluded category: tobacco/vape |
| Rhino Skin Solutions | outdoor | rhinoskinsolutions.com | ok | no | no | no | no | - | - | - | - | - | - | - | 1 | - | fail: robots disallows |
| Road Runner Bags | outdoor | roadrunnerbags.com | unreachable | - | - | no | no | - | - | - | - | - | - | - | 4 | - | fail: blocked |
| Rockgeist | outdoor | rockgeist.com | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| RTIC Outdoors | outdoor | rticoutdoors.com | ok | yes | yes | no | no | - | - | - | - | - | - | - | 2 | - | fail: blocked |
| Sea Eagle | outdoor | www.seaeagle.com | ok | yes | yes | no | no | - | - | - | - | - | - | - | 2 | - | fail: blocked |
| Seirus | outdoor | www.seirus.com | ok | yes | yes | yes | yes | 1000 | 3322+ | 61% | match | USD | USD | US | 9 | no_ban | fail: catalog too large |
| Shredly | outdoor | shredly.com | ok | yes | yes | yes | yes | 321 | 2770 | 53% | match | USD | USD | US | 7 | ban | PASS |
| Simms Fishing | outdoor | www.simmsfishing.com | ok | yes | yes | yes | yes | - | - | - | match | - | USD | US | 9 | - | fail: blocked mid-recon, empty catalog, needed 429 retries |
| Sterling Rope | outdoor | sterlingrope.com | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| Superior Wilderness Designs | outdoor | www.swdbackpacks.com | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| Swift Industries | outdoor | builtbyswift.com | ok | yes | yes | yes | yes | 66 | 126 | 91% | match | USD | USD | US | 6 | ban | PASS |
| Tenkara USA | outdoor | tenkarausa.com | ok | yes | yes | yes | yes | 67 | 169 | 82% | match | USD | USD | US | 6 | no_ban | PASS |
| Territory Run Co. | outdoor | territoryrun.co | ok | yes | yes | yes | yes | 196 | 504 | 54% | match | USD | USD | US | 6 | ban | PASS |
| TETON Sports | outdoor | tetongear.com | ok | yes | yes | yes | yes | 181 | 325 | 60% | match | USD | USD | US | 6 | ban | PASS |
| TOAKS | outdoor | www.toaksoutdoor.com | ok | yes | yes | yes | yes | 115 | 142 | 97% | match | USD | USD | US | 6 | no_ban | PASS |
| Topo Athletic | outdoor | topoathletic.com | missing-4xx | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| Turtle Fur | outdoor | turtlefur.com | ok | yes | yes | yes | yes | 210 | 870 | 86% | match | USD | USD | US | 6 | ban | PASS |
| UltrAspire | outdoor | ultraspire.com | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| Ursack | outdoor | ursack.com | ok | yes | yes | yes | yes | 20 | 20 | 90% | match | USD | USD | US | 6 | ban | PASS |
| Voile | outdoor | www.voile.com | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| WaterField Designs | outdoor | www.sfbags.com | ok | yes | yes | yes | yes | 148 | 894 | 77% | match | USD | USD | US | 6 | ban | PASS |
| Werner Paddles | outdoor | wernerpaddle.com | unreachable | - | - | no | no | - | - | - | - | - | - | - | 4 | - | fail: blocked |
| Wild Rye | outdoor | wildrye.com | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| Wise Owl Outfitters | outdoor | wiseowloutfitters.com | ok | yes | yes | yes | yes | 28 | 123 | 95% | match | USD | USD | US | 6 | ban | PASS |
| Wolf Tooth Components | outdoor | www.wolftoothcomponents.com | ok | yes | yes | yes | yes | - | - | - | match | USD | USD | US | 9 | - | fail: blocked mid-recon, empty catalog, needed 429 retries |

## Notes

- **ALPS Mountaineering**: stopped: blocked: cloudflare challenge
- **Ascend Acoustics**: no JSON-LD offer currency on product page
- **Baboon to the Moon**: no JSON-LD offer currency on product page
- **Bison Made**: stopped: robots.txt unreachable: retries exhausted: network error: ConnectError
- **Blue Jeans Cable**: /products.json: http 404, text/html
- **BOCO Gear**: /products.json: http 200, text/html; charset=UTF-8
- **Cardas Audio**: /products.json: http 404, text/html; charset=utf-8
- **Catbird**: /products.json: http 404, text/html; charset=UTF-8
- **Catch Co.**: /products.json: http 200, text/html
- **Chisos**: stopped: robots.txt unreachable: retries exhausted: network error: ConnectTimeout
- **Clare V.**: stopped: retries exhausted: http 429; no JSON-LD offer currency on product page
- **ClimbOn**: stopped: robots.txt unreachable: retries exhausted: network error: ConnectTimeout
- **DD Audio**: stopped: blocked: cloudflare challenge
- **Eberjey**: stopped: blocked: cloudflare challenge
- **Elusive Disc**: /products.json: http 404, text/html; charset=UTF-8
- **Fasthouse**: stopped: retries exhausted: http 429
- **Fireside Outdoor**: no JSON-LD offer currency on product page
- **Ginew**: stopped: robots.txt unreachable: retries exhausted: network error: ConnectError
- **GoldenEar**: stopped: blocked: cloudflare challenge
- **Hatch Collection**: stopped: retries exhausted: http 429
- **Headsweats**: stopped: retries exhausted: http 429
- **Ilana Kohn**: /products.json: http 404, text/html; charset=utf-8
- **Katabatic Gear**: no JSON-LD offer currency on product page
- **Kicker**: /products.json: http 404, text/html; charset=UTF-8
- **Kimber Kable**: stopped: blocked: http 403
- **Kindred Bravely**: stopped: retries exhausted: http 429
- **Kokatat**: /products.json: http 404, text/html; charset=UTF-8
- **Koral**: stopped: robots.txt unreachable: retries exhausted: network error: ConnectError
- **Local Eclectic**: stopped: blocked: cloudflare challenge
- **Martenero**: /products.json: http 404, text/html
- **MartinLogan**: stopped: retries exhausted: http 500
- **Montce**: stopped: retries exhausted: http 429
- **Mountain Laurel Designs**: /products.json: http 404, text/html; charset=UTF-8
- **MPOWERD**: /products.json: http 404, ?
- **Music Direct**: /products.json: http 404, text/html; charset=UTF-8
- **Nodus Watches**: /products.json: http 404, text/html;charset=utf-8
- **Nomadix**: /products.json: http 404, text/html; charset=UTF-8
- **NVX Audio**: stopped: robots.txt unreachable: retries exhausted: network error: ConnectTimeout
- **Odyssey Cases**: /products.json: http 404, text/html; charset=UTF-8
- **Paul Component Engineering**: /products.json: http 404, text/html; charset=UTF-8
- **Pepper**: no JSON-LD offer currency on product page
- **Power Sound Audio**: /products.json: http 404, ?
- **Proof Eyewear**: stopped: robots.txt unreachable: retries exhausted: network error: ConnectError
- **Raleigh Workshop**: /products.json: http 404, ?
- **Road Runner Bags**: stopped: robots.txt unreachable: retries exhausted: network error: ConnectError
- **Rockgeist**: /products.json: http 404, text/html; charset=UTF-8
- **Rogue Audio**: /products.json: http 404, text/html; charset=iso-8859-1
- **ROKA**: /products.json: http 404, text/html
- **RTIC Outdoors**: stopped: blocked: cloudflare challenge
- **Rythmik Audio**: /products.json: http 404, text/html; charset=iso-8859-1
- **Sea Eagle**: stopped: blocked: cloudflare block
- **Sea New York**: /products.json: http 404, ?
- **Sid Mashburn**: no JSON-LD offer currency on product page
- **Simms Fishing**: stopped: retries exhausted: http 429; no JSON-LD offer currency on product page
- **Sky High Car Audio**: /products.json: http 404, text/html; charset=UTF-8
- **Smathers & Branson**: stopped: retries exhausted: http 429
- **Soft Star Shoes**: /products.json: http 404, text/html; charset=UTF-8
- **Solid & Striped**: stopped: retries exhausted: http 429
- **Sonic Electronix**: stopped: blocked: http 403
- **Sound Qubed**: stopped: blocked: cloudflare challenge
- **Sterling Rope**: /products.json: http 404, text/html; charset=UTF-8
- **Strut-This**: /products.json: http 404, text/html
- **Superior Wilderness Designs**: /products.json: http 404, text/html; charset=utf-8
- **Topo Athletic**: /products.json: http 404, ?
- **Ultracor**: /products.json: http 404, text/html; charset=utf-8
- **UltrAspire**: /products.json: http 404, text/html; charset=UTF-8
- **Voile**: /products.json: http 404, text/html; charset=utf-8
- **Werner Paddles**: stopped: robots.txt unreachable: retries exhausted: network error: ConnectError
- **Wild Rye**: /products.json: http 404, text/html; charset=UTF-8
- **Wolf Tooth Components**: stopped: retries exhausted: http 429
- **Zu Audio**: stopped: robots.txt unreachable: retries exhausted: network error: ConnectError

## Terms of Service

`/policies/terms-of-service`, at most 2 requests per store, read only where robots.txt allows it: ban 97, no_ban 25, none_found 1.

| store | terms | source | first matching sentence |
|---|---|---|---|
| ABLE | ban | read | We do not sell, trade, or otherwise transfer to outside parties your personally identifiable information unless we provide you with advance notice, except as described below. |
| Ace Marks | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Alala | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Albion Fit | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Andar | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| AUrate | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Autodromo | no_ban | read | - |
| Bad Birdie | no_ban | read | - |
| Balega | ban | read | You shall not, in any way, otherwise copy, distribute, transmit, display, perform, reproduce, publish, license, modify, create derivative works from, sell, or exploit the Site or Online Services. |
| Ball and Buck | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Barbell Apparel | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Barefoot Dreams | ban | read | Additionally, you agree not to: · Use the Site in any manner that could disable, overburden, … lity to engage in real time activities through the Site. · Use any robot, spider, or other automatic device, process, or means to access the Site for any purpose, including monitoring or copying any of … |
| Batsheva | ban | read | modify, copy, distribute, transmit, display, perform, reproduce, publish, license, create … Services, including without limitation, engage in the practice of "screen scraping," or any other similar activity; hack into the Services or any of its websites, or modify another website so as to … |
| Beach Riot | ban | read | You must not reproduce, distribute, modify, create derivative works of, publicly display, publicly perform, republish, download, store or transmit any of the material on our Website, except as follows: |
| BedHead Pajamas | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Bedrock Sandals | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Brew Watch Co. | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the Service is provided, without express written permission by us. |
| Brother Vellies | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Caddis | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Caron Callahan | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Coco and Breezy | ban | read | You may not copy, reproduce, publish, transmit, or otherwise use any copyrighted or trademarked materials present on this site without prior written consent. |
| Craft & Lore | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the Service is provided, without express written permission by us. |
| Crap Eyewear | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Distil Union | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Dovetail Workwear | ban | read | Such license is subject to these Site Terms and does not include: (a) any resale or commercial use … s and the Site Materials, or any portion thereof; (e) use of any data mining, robots or similar data gathering or extraction methods; (f) downloading (other than the page caching) of any portion … |
| Duckworth | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Earth Runners | no_ban | read | - |
| Electric & Rose | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Everybody.World | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Farm to Feet | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| FITS | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Glassy Eyewear | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Grayers | ban | read | We do not sell, trade, or rent Users personal identification information to others. |
| Groceries Apparel | ban | read | You may not reproduce, publish, transmit, distribute, display, modify, sell or exploit in any way any of the Contents or the Site. |
| Hyer Boots | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Ingrid & Isabel | ban | read | Do Not Sell My Information |
| Known Supply | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Kortni Jeane | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| KREWE | no_ban | read | - |
| Lake Pajamas | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Lorier Watches | ban | read | You agree not to reproduce, duplicate, copy, sell, resell, or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the Service is provided, without express written permission by us. |
| M.Gemi | ban | read | You may not reproduce by any means or process (except as expressly provided herein), in whole or in part, distribute, publish, transmit, create derivative works based on, modify or sell any material contained within the Services. |
| Mansur Gavriel | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Melin | ban | read | You will not modify any of the materials and you may not copy, distribute, transmit, display, perform, reproduce, publish, license, create derivative works from, transfer or sell any Content without the express written consent of melin. |
| Mountain Khakis | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Myles Apparel | no_ban | read | - |
| Parker Clay | no_ban | read | - |
| Peepers | ban | read | This license does not include any resale or commercial use of this Site or its Contents; any … unt information for the benefit of another merchant; or any use of data mining, robots, or similar data gathering and extraction tools, including any use of Sammann Content or the Sites to train, … |
| Pepper | ban | read | Except as expressly provided in these Terms of Use, no part of the Online Services and no Content … erver, website or other medium for publication or distribution or for any commercial enterprise, without Pepper’s express prior written consent. |
| Point6 | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Printfresh | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Rachel Comey | no_ban | read | - |
| Railcar Fine Goods | no_ban | read | - |
| Roam Luggage | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Rowing Blazers | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Sarah Flint | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Shady Rays | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Shockoe Atelier | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Sid Mashburn | ban | read | This license does not include (i) any resale or commercial use of this Website or the Content; (ii) any collection and use of any pages; (iii) any derivative use of this Website or the Content; or (iv) any use of data mining, robots, or similar data gathering and extraction tools. |
| State Bags | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Taos Footwear | no_ban | read | - |
| Thread Wallets | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Trayvax | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Vaer Watches | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Vitamin A | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Voormi | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| William Murray Golf | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| American Bass | no_ban | read | - |
| Aperion Audio | no_ban | read | - |
| Ascend Acoustics | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| AudioQuest | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the Service is provided, without express written permission by us. |
| Bottlehead | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the Service is provided, without express written permission by us. |
| Brainwavz | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Decibullz | ban | read | You hereby agree not to print, copy, reproduce, publish, transmit, distribute or make any other similar use of the contents of this website, including, but not limited to, the text, graphics, audio and visual content, and code. |
| Diamond Audio | ban | read | Except as noted above, you may not reproduce, publish, transmit, distribute, display, modify, create derivative works from, sell or participate in any sale of, or exploit in any way, any of the Contents or the Site. |
| EarPeace | no_ban | read | - |
| Etymotic | ban | read | In particular, but without limitation, Users may not copy, download, share (beyond the limits set … forth below), modify, translate, transform, publish, transmit, sell, sublicense, edit, transfer/assign to third parties or create derivative works from the content available on this Application, … |
| Hsu Research | no_ban | read | - |
| Linsoul | no_ban | read | - |
| Magnepan | none_found | http 404 | - |
| Stinger | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| ZVOX | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| 4FRNT | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Advanced Elements | no_ban | read | - |
| Alpaka | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Aqua-Bound | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Astral | no_ban | read | - |
| Baboon to the Moon | no_ban | read | - |
| BearVault | ban | read | Except as expressly provided in these Terms of Use, no part of the Site and no Content or Marks may … transmitted, distributed, sold, licensed, or otherwise exploited for any commercial purpose whatsoever, without our express prior written permission. |
| Bison Coolers | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Breeo | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Canyon Coolers | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Club Ride | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Coolibar | ban | read | You may not copy, reproduce, distribute, modify, create derivative works from, publicly display, sell or otherwise exploit our content for commercial purposes without our written permission. |
| Engel Coolers | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the Service is provided, without express written permission by us. |
| Fenix Lighting | no_ban | read | - |
| Fireside Outdoor | no_ban | read | - |
| Gordini | no_ban | read | - |
| Grizzly Coolers | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the Service is provided, without express written permission by us. |
| Hala Gear | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| J Skis | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Katabatic Gear | ban | read | If you do post content to this site or otherwise submit material (including, but not limited to, … nonexclusive, royalty-free, perpetual, irrevocable right to use, reproduce, modify, adapt, publish, translate, create derivative works from, distribute, and display such content throughout the … |
| King Cage | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the Service is provided, without express written permission by us. |
| Kodiak Canvas | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the Service is provided, without express written permission by us. |
| Lion Energy | ban | read | You shall not use Lion Energy’s Services to copy, store, host, transmit, send, use, publish or distribute any material which consists of (or is linked to) any spyware, computer virus, Trojan horse, worm, keystroke logger, rootkit or other malicious computer software. |
| Mad Rock | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Never Summer | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| ORCA Coolers | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Outdoor Research | ban | read | By submitting User Content to the Services, you automatically grant Outdoor Research the … xclusive right and license, but not the obligation, to use, publish, reproduce, modify, adapt, edit, translate, create derivative works from, incorporate into other works, distribute, sub-license and … |
| Pactimo | no_ban | read | - |
| Redington | ban | read | The Website may contain technological copy protection or other security features designed to prevent unauthorized use of the Website, including without limitation, features to protect against use of the Website that is prohibited by these Terms. |
| Renogy | no_ban | read | - |
| Seirus | no_ban | read | - |
| Shredly | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Swift Industries | ban | read | You must not reproduce, distribute, modify, create derivative works of, publicly display, publicly perform, republish, download, store, or transmit any of the material on the Services without our prior written consent. |
| Tenkara USA | no_ban | read | - |
| Territory Run Co. | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| TETON Sports | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the Service is provided, without express written permission by us. |
| TOAKS | no_ban | read | - |
| Turtle Fur | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Ursack | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| WaterField Designs | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Wise Owl Outfitters | ban | read | You must not reproduce, distribute, modify, create derivative works of, publicly display, publicly perform, republish, download, store, or transmit any of the material on our Website. |
