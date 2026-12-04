# Recon `recon-012`

- started: 2026-12-03T23:38:51+00:00, finished: 2026-12-04T01:16:15+00:00
- run: https://github.com/siddharthkumarx/ecommerce-price-monitor/actions/runs/47208940464
- candidates: 196, passed: 104 (variant cap 3000)
- run-wide request interval: 4.0s + jitter; halted: no

| store | category | host | robots | products.json | .js | reachable | shopify | products | variants | in stock | .js check | JSON-LD cur | Shopify cur | meta country | reqs | terms | result |
|---|---|---|---|---|---|---|---|---:|---:|---:|---|---|---|---|---:|---|---|
| Alaffia | beauty | www.alaffia.com | ok | yes | yes | yes | yes | 97 | 100 | 94% | match | USD | USD | US | 6 | no_ban | PASS |
| Bask | beauty | basksuncare.com | ok | yes | yes | yes | yes | 47 | 156 | 97% | match | USD | USD | US | 6 | ban | PASS |
| Beekman 1802 | beauty | beekman1802.com | ok | yes | yes | yes | yes | 245 | 330 | 77% | match | USD | USD | US | 6 | ban | PASS |
| Biossance | beauty | www.biossance.com | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| Black Girl Sunscreen | beauty | blackgirlsunscreen.com | ok | yes | yes | no | no | - | - | - | - | - | - | - | 2 | - | fail: blocked |
| Bliss | beauty | www.blissworld.com | ok | yes | yes | yes | yes | 74 | 79 | 96% | match | USD | USD | US | 6 | ban | PASS |
| Bossman | beauty | bossman.com | ok | yes | yes | yes | yes | 95 | 568 | 72% | match | USD | USD | US | 6 | ban | PASS |
| Bread Beauty Supply | beauty | breadbeautysupply.com | ok | yes | yes | yes | yes | 21 | 25 | 64% | match | USD | USD | US | 6 | ban | PASS |
| by Humankind | beauty | byhumankind.com | ok | no | no | no | no | - | - | - | - | - | - | - | 1 | - | fail: robots disallows |
| COOLA | beauty | coola.com | ok | yes | yes | yes | yes | 66 | 77 | 87% | match | USD | USD | US | 6 | ban | PASS |
| Dieux | beauty | www.dieuxskin.com | ok | yes | yes | yes | yes | 24 | 37 | 100% | match | USD | USD | US | 6 | ban | PASS |
| Disco | beauty | discoskin.com | unreachable | - | - | no | no | - | - | - | - | - | - | - | 4 | - | fail: blocked |
| Each & Every | beauty | eachandevery.com | ok | yes | yes | yes | yes | 51 | 51 | 100% | match | USD | USD | US | 6 | ban | PASS |
| Fable & Mane | beauty | fableandmane.com | ok | yes | yes | yes | yes | 51 | 100 | 99% | match | USD | USD | US | 6 | ban | PASS |
| Fig + Yarrow | beauty | figandyarrow.com | unreachable | - | - | no | no | - | - | - | - | - | - | - | 1 | - | fail: blocked |
| Honest Amish | beauty | honestamish.com | ok | yes | yes | yes | yes | 41 | 57 | 79% | match | USD | USD | US | 6 | no_ban | PASS |
| Hume Supernatural | beauty | humesupernatural.com | ok | yes | yes | yes | yes | 9 | 48 | 58% | match | USD | USD | US | 6 | ban | PASS |
| Huron | beauty | huronmen.com | unreachable | - | - | no | no | - | - | - | - | - | - | - | 4 | - | fail: blocked |
| IGK | beauty | www.igkhair.com | ok | yes | yes | yes | yes | 242 | 506 | 93% | match | USD | USD | US | 6 | ban | PASS |
| Indie Lee | beauty | indielee.com | ok | yes | yes | yes | yes | 51 | 59 | 97% | match | USD | USD | US | 6 | ban | PASS |
| Jack Black | beauty | www.getjackblack.com | ok | yes | yes | yes | yes | 121 | 154 | 96% | match | USD | USD | US | 6 | no_ban | PASS |
| Lather | beauty | www.lather.com | ok | yes | yes | no | no | - | - | - | - | - | - | - | 2 | - | fail: blocked |
| Live Bearded | beauty | livebearded.com | ok | yes | yes | yes | yes | 211 | 889 | 54% | match | USD | USD | US | 6 | ban | PASS |
| Lumin | beauty | www.luminskin.com | ok | yes | yes | yes | yes | 72 | 270 | 70% | match | USD | USD | US | 6 | ban | PASS |
| Marie Veronique | beauty | www.marieveronique.com | ok | yes | yes | yes | yes | 42 | 65 | 92% | match | USD | USD | US | 6 | ban | PASS |
| Oars + Alps | beauty | www.oarsandalps.com | ok | yes | yes | yes | yes | 175 | 339 | 84% | match | USD | USD | US | 6 | ban | PASS |
| Peace Out | beauty | peaceoutskincare.com | ok | yes | yes | yes | yes | 26 | 32 | 94% | match | USD | USD | US | 6 | ban | PASS |
| Plaine Products | beauty | plaineproducts.com | ok | yes | yes | yes | yes | 82 | 232 | 89% | match | USD | USD | US | 6 | ban | PASS |
| Playa | beauty | playabeauty.com | ok | yes | yes | yes | yes | 18 | 18 | 100% | match | USD | USD | US | 6 | ban | PASS |
| Primally Pure | beauty | primallypure.com | ok | yes | yes | yes | yes | 269 | 612 | 94% | match | USD | USD | US | 7 | ban | PASS |
| Salt & Stone | beauty | www.saltandstone.com | ok | yes | yes | yes | yes | 53 | 173 | 100% | match | USD | USD | US | 6 | ban | PASS |
| True Botanicals | beauty | truebotanicals.com | ok | yes | yes | yes | yes | 51 | 59 | 95% | match | USD | USD | US | 6 | no_ban | PASS |
| UNSUN | beauty | unsuncosmetics.com | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| Andytown Coffee | coffee_tea | andytownsf.com | ok | yes | yes | yes | yes | 37 | 199 | 91% | match | USD | USD | US | 6 | ban | PASS |
| Anodyne Coffee | coffee_tea | anodynecoffee.com | ok | yes | yes | yes | yes | 99 | 605 | 93% | match | USD | USD | US | 6 | ban | PASS |
| Augie's Coffee | coffee_tea | augiescoffee.com | unreachable | - | - | no | no | - | - | - | - | - | - | - | 4 | - | fail: blocked |
| Birch Coffee | coffee_tea | www.birchcoffee.com | ok | yes | yes | yes | yes | 40 | 198 | 99% | match | USD | USD | US | 6 | ban | PASS |
| Blue Lotus Chai | coffee_tea | bluelotuschai.com | ok | yes | yes | yes | yes | 24 | 30 | 97% | match | USD | USD | US | 6 | ban | PASS |
| Blueprint Coffee | coffee_tea | blueprintcoffee.com | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| Broadsheet Coffee | coffee_tea | broadsheetcoffee.com | ok | yes | yes | yes | yes | 34 | 514 | 92% | match | USD | USD | US | 11 | none_found | PASS |
| Brooklyn Roasting Company | coffee_tea | www.brooklynroasting.com | ok | yes | yes | yes | yes | 58 | 498 | 99% | match | USD | USD | US | 6 | ban | PASS |
| Caffe Ibis | coffee_tea | www.caffeibis.com | ok | yes | yes | yes | yes | 111 | 2550 | 86% | match | USD | USD | US | 6 | ban | PASS |
| Caffe Vita | coffee_tea | www.caffevita.com | ok | yes | yes | yes | yes | 55 | 313 | 96% | match | USD | USD | US | 6 | ban | PASS |
| Cartel Coffee Lab | coffee_tea | cartel-9.myshopify.com | ok | yes | yes | yes | yes | 49 | 85 | 76% | match | - | USD | US | 6 | ban | PASS |
| Cat & Cloud | coffee_tea | catandcloud.com | ok | yes | yes | yes | yes | 35 | 261 | 94% | match | USD | USD | US | 6 | no_ban | PASS |
| Chemex | coffee_tea | chemexcoffeemaker.com | ok | yes | yes | yes | yes | 81 | 144 | 91% | match | USD | USD | US | 6 | ban | PASS |
| Compass Coffee | coffee_tea | www.compasscoffee.com | ok | yes | yes | yes | yes | 62 | 120 | 100% | match | USD | USD | US | 6 | ban | PASS |
| Dona Chai | coffee_tea | drinkdona.com | ok | yes | yes | yes | yes | 64 | 82 | 98% | match | - | USD | US | 6 | ban | PASS |
| Dote Coffee | coffee_tea | dotecoffee.com | missing-4xx | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| Elm Coffee Roasters | coffee_tea | elmcoffeeroasters.com | ok | yes | yes | yes | yes | 13 | 30 | 100% | match | - | USD | US | 6 | ban | PASS |
| Flair Espresso | coffee_tea | flairespresso.com | ok | yes | yes | yes | yes | 131 | 185 | 68% | match | USD | USD | US | 6 | no_ban | PASS |
| Floating Leaves Tea | coffee_tea | floatingleaves.com | ok | yes | yes | yes | yes | 36 | 68 | 65% | match | USD | USD | US | 10 | no_ban | PASS |
| Groundwork Coffee | coffee_tea | www.groundworkcoffee.com | ok | yes | yes | yes | yes | 84 | 484 | 90% | match | USD | USD | US | 6 | ban | PASS |
| Halfwit Coffee | coffee_tea | halfwitcoffee.com | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| Highwire Coffee | coffee_tea | www.highwirecoffee.com | ok | yes | yes | yes | yes | 58 | 265 | 91% | match | USD | USD | US | 6 | ban | PASS |
| Hugo Tea | coffee_tea | www.hugotea.com | ok | yes | yes | yes | yes | 103 | 276 | 59% | match | USD | USD | US | 6 | ban | PASS |
| In Pursuit of Tea | coffee_tea | inpursuitoftea.com | ok | yes | yes | yes | yes | 372 | 537 | 95% | match | USD | USD | US | 7 | no_ban | PASS |
| Javy Coffee | coffee_tea | javvycoffee.com | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| Kickapoo Coffee | coffee_tea | wonderstate.com | ok | yes | yes | yes | yes | 113 | 348 | 98% | match | USD | USD | US | 6 | ban | PASS |
| Klatch Coffee | coffee_tea | www.klatchcoffee.com | ok | yes | yes | yes | yes | 105 | 684 | 97% | match | USD | USD | US | 6 | ban | fail: excluded category: alcohol |
| Merit Coffee | coffee_tea | meritcoffee.com | ok | yes | yes | yes | yes | 171 | 405 | 89% | match | USD | USD | US | 6 | ban | PASS |
| Mother Tongue Coffee | coffee_tea | mothertonguecoffee.com | ok | yes | yes | yes | yes | 17 | 347 | 100% | match | USD | USD | US | 11 | none_found | PASS |
| Novo Coffee | coffee_tea | novocoffee.com | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| OZO Coffee | coffee_tea | ozocoffee.com | ok | yes | yes | yes | yes | 131 | 1740 | 35% | match | USD | USD | US | 6 | ban | fail: excluded category: alcohol |
| Parlor Coffee | coffee_tea | parlorcoffee.com | ok | yes | yes | yes | yes | 50 | 185 | 95% | match | USD | USD | US | 6 | ban | PASS |
| Passion House Coffee | coffee_tea | passionhousecoffee.com | ok | yes | yes | yes | yes | 17 | 89 | 97% | match | USD | USD | US | 6 | ban | PASS |
| Proud Mary Coffee | coffee_tea | proudmarycoffee.com | ok | yes | yes | yes | yes | 500 | 5085+ | 13% | match | USD | USD | US | 7 | ban | fail: catalog too large |
| Quills Coffee | coffee_tea | quillscoffee.com | ok | yes | yes | yes | yes | 29 | 204 | 92% | match | USD | USD | US | 6 | ban | PASS |
| Ristretto Roasters | coffee_tea | ristrettoroasters.com | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| Rival Bros | coffee_tea | rivalbros.com | ok | yes | yes | yes | yes | 183 | 329 | 92% | match | - | USD | US | 6 | ban | PASS |
| Rocky's Matcha | coffee_tea | www.rockysmatcha.com | ok | yes | yes | yes | yes | 83 | 162 | 88% | missing | - | - | US | 6 | ban | fail: currency not proven USD, product .js unavailable |
| Saint Frank Coffee | coffee_tea | www.saintfrankcoffee.com | ok | yes | yes | yes | yes | 42 | 137 | 88% | match | USD | USD | US | 6 | no_ban | fail: excluded category: alcohol |
| Sparrow Coffee | coffee_tea | sparrowcoffee.com | ok | yes | yes | yes | yes | 19 | 345 | 100% | match | USD | USD | US | 11 | none_found | fail: excluded category: alcohol |
| Speckled Ax | coffee_tea | speckledax.com | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| Steeped Coffee | coffee_tea | steepedcoffee.com | ok | yes | yes | yes | yes | 24 | 83 | 6% | match | USD | USD | US | 6 | ban | PASS |
| Tea Forte | coffee_tea | teaforte.com | ok | yes | yes | yes | yes | 421 | 435 | 93% | match | USD | USD | US | 7 | ban | PASS |
| Variety Coffee | coffee_tea | varietycoffeeroasters.com | ok | yes | yes | yes | yes | 32 | 68 | 98% | match | USD | USD | US | 6 | ban | PASS |
| Vigilante Coffee | coffee_tea | www.vigilantecoffee.com | ok | yes | yes | yes | yes | 94 | 399 | 89% | match | - | USD | US | 6 | no_ban | fail: excluded category: alcohol |
| Weber Workshops | coffee_tea | weberworkshops.com | ok | yes | yes | yes | yes | 125 | 308 | 79% | match | USD | USD | US | 6 | ban | PASS |
| Wrecking Ball Coffee | coffee_tea | shop.wreckingballcoffee.com | ok | yes | yes | yes | yes | 8 | 23 | 100% | match | - | USD | US | 6 | ban | PASS |
| Annie Selke | home_kitchen | www.annieselke.com | ok | yes | yes | yes | yes | - | - | - | match | USD | USD | US | 13 | - | fail: blocked mid-recon, empty catalog, needed 429 retries |
| Antique Candle Co. | home_kitchen | antiquecandleco.com | ok | yes | yes | yes | yes | 134 | 304 | 91% | match | USD | USD | US | 6 | ban | PASS |
| Archipelago Botanicals | home_kitchen | archipelagobotanicals.com | unreachable | - | - | no | no | - | - | - | - | - | - | - | 4 | - | fail: blocked |
| Aunt Fannie's | home_kitchen | auntfannies.com | ok | yes | yes | no | no | - | - | - | - | - | - | - | 2 | - | fail: blocked |
| Avocado Green Mattress | home_kitchen | www.avocadogreenmattress.com | ok | yes | yes | yes | yes | 255 | 2199 | 71% | match | USD | USD | US | 11 | ban | PASS |
| Bon Ami | home_kitchen | www.bonami.com | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| Bridgewater Candle | home_kitchen | bridgewatercandle.com | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| Brook Farm General Store | home_kitchen | brookfarmgeneralstore.com | unreachable | - | - | no | no | - | - | - | - | - | - | - | 4 | - | fail: blocked |
| Brooklyn Slate | home_kitchen | brooklynslate.com | unreachable | - | - | no | no | - | - | - | - | - | - | - | 4 | - | fail: blocked |
| Cedar & Moss | home_kitchen | cedarandmoss.com | ok | yes | yes | yes | yes | 250 | 4950+ | 100% | match | USD | USD | US | 6 | ban | fail: catalog too large |
| Cuddledown | home_kitchen | cuddledown.com | missing-4xx | yes | yes | no | no | - | - | - | - | - | - | - | 2 | - | fail: blocked |
| Dash | home_kitchen | bydash.com | ok | yes | yes | no | no | - | - | - | - | - | - | - | 2 | - | fail: blocked |
| Dr. Bronner's | home_kitchen | www.drbronner.com | ok | yes | yes | yes | yes | 70 | 117 | 100% | match | USD | USD | US | 6 | ban | PASS |
| Emile Henry USA | home_kitchen | www.emilehenryusa.com | ok | yes | yes | yes | yes | 155 | 574 | 66% | match | USD | USD | US | 6 | ban | PASS |
| Epicurean | home_kitchen | epicurean.com | ok | yes | yes | yes | yes | 54 | 133 | 98% | match | USD | USD | US | 6 | ban | PASS |
| ettitude | home_kitchen | www.ettitude.com | ok | yes | yes | yes | yes | 189 | 486 | 86% | match | USD | USD | US | 6 | ban | PASS |
| Fat Daddio's | home_kitchen | fatdaddios.com | ok | yes | yes | no | no | - | - | - | - | - | - | - | 2 | - | fail: blocked |
| Felt+Fat | home_kitchen | www.feltandfat.com | ok | yes | yes | yes | yes | 173 | 394 | 97% | match | USD | USD | US | 6 | ban | PASS |
| Fontana Candle Co. | home_kitchen | fontanacandleco.com | unreachable | - | - | no | no | - | - | - | - | - | - | - | 4 | - | fail: blocked |
| Food Huggers | home_kitchen | foodhuggers.com | ok | yes | yes | yes | yes | 26 | 65 | 82% | match | USD | USD | US | 6 | ban | PASS |
| Full Circle Home | home_kitchen | fullcirclehome.com | ok | yes | yes | yes | yes | 124 | 159 | 98% | match | USD | USD | US | 6 | ban | PASS |
| Haand | home_kitchen | haand.com | ok | no | no | no | no | - | - | - | - | - | - | - | 1 | - | fail: robots disallows |
| Illume | home_kitchen | illumecandles.com | ok | yes | yes | yes | yes | 295 | 295 | 90% | match | USD | USD | US | 7 | ban | PASS |
| Ironwood Gourmet | home_kitchen | ironwoodgourmet.com | ok | yes | yes | yes | yes | 84 | 90 | 86% | match | USD | USD | US | 6 | ban | fail: excluded category: alcohol |
| John Boos | home_kitchen | www.johnboos.com | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| Jono Pandolfi | home_kitchen | www.jonopandolfi.com | ok | yes | yes | yes | yes | 151 | 3390 | 92% | match | USD | USD | US | 6 | ban | fail: catalog too large |
| Maiden Home | home_kitchen | maidenhome.com | ok | yes | yes | yes | yes | - | - | - | - | - | - | - | 3 | - | fail: blocked mid-recon, empty catalog, currency not proven USD, product .js unavailable |
| Maison Louis Marie | home_kitchen | maisonlouismarie.com | ok | yes | yes | yes | yes | 141 | 233 | 96% | match | - | USD | US | 6 | ban | PASS |
| Marley's Monsters | home_kitchen | www.marleysmonsters.com | ok | yes | yes | yes | yes | - | - | - | match | USD | USD | US | 9 | - | fail: blocked mid-recon, empty catalog, needed 429 retries |
| Medley | home_kitchen | medleyhome.com | ok | yes | yes | yes | yes | 636 | 1923 | 100% | match | USD | USD | US | 8 | ban | PASS |
| Minna | home_kitchen | www.minna-goods.com | ok | yes | yes | yes | yes | 0 | 0 | - | - | - | - | US | 4 | ban | fail: empty catalog, currency not proven USD, product .js unavailable |
| Naturepedic | home_kitchen | www.naturepedic.com | ok | yes | yes | yes | yes | 116 | 1718 | 76% | match | USD | USD | US | 6 | ban | PASS |
| Pacific Coast Feather | home_kitchen | pacificcoast.com | ok | yes | yes | yes | yes | 37 | 250 | 98% | match | USD | USD | US | 6 | ban | PASS |
| PlushBeds | home_kitchen | www.plushbeds.com | ok | yes | yes | yes | yes | 71 | 1063 | 93% | match | USD | USD | US | 6 | ban | PASS |
| Root Candles | home_kitchen | rootcandles.com | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| Rough Linen | home_kitchen | www.roughlinen.com | ok | yes | yes | yes | yes | 122 | 3992 | 58% | match | - | USD | US | 6 | ban | fail: catalog too large |
| Sardel | home_kitchen | sardelkitchen.com | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| Skura Style | home_kitchen | skurastyle.com | ok | yes | yes | yes | yes | 24 | 33 | 100% | match | USD | USD | US | 6 | ban | PASS |
| Stojo | home_kitchen | stojo.co | unreachable | - | - | no | no | - | - | - | - | - | - | - | 4 | - | fail: blocked |
| The Citizenry | home_kitchen | www.the-citizenry.com | ok | yes | yes | yes | yes | 493 | 3622 | 67% | match | USD | USD | US | 7 | no_ban | fail: catalog too large |
| ThermoWorks | home_kitchen | www.thermoworks.com | ok | yes | yes | yes | yes | - | - | - | match | USD | USD | US | 10 | - | fail: blocked mid-recon, empty catalog, needed 429 retries |
| Thuma | home_kitchen | www.thuma.co | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| Thymes | home_kitchen | thymes.com | ok | yes | yes | yes | yes | 481 | 481 | 85% | match | USD | USD | US | 7 | ban | PASS |
| Truman's | home_kitchen | trumans.com | missing-4xx | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| Tumble | home_kitchen | tumble.com | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| Virginia Boys Kitchens | home_kitchen | virginiaboyskitchens.com | ok | yes | yes | yes | yes | 93 | 155 | 80% | match | USD | USD | US | 6 | ban | fail: excluded category: alcohol |
| Alcott | pet | www.alcottadventures.com | ok | yes | yes | yes | yes | 29 | 293 | 99% | match | - | USD | US | 6 | ban | PASS |
| AlgaeBarn | pet | algaebarn.com | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| Barkworthies | pet | www.barkworthies.com | missing-4xx | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| BeOneBreed | pet | beonebreed.com | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| Bixbi | pet | bixbipet.com | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| Catamazing | pet | catamazing.com | ok | yes | yes | yes | yes | 10 | 10 | 70% | match | - | USD | US | 7 | ban | PASS |
| Chai's Choice | pet | chaischoice.com | ok | yes | yes | yes | yes | 33 | 635 | 96% | match | USD | USD | US | 6 | ban | PASS |
| Charlee Bear | pet | charleebear.com | ok | yes | yes | no | no | - | - | - | - | - | - | - | 2 | - | fail: blocked |
| Chris Christensen | pet | chrischristensen.com | ok | yes | yes | yes | yes | 191 | 457 | 84% | match | USD | USD | US | 6 | ban | fail: excluded category: alcohol |
| Cloud Star | pet | cloudstar.com | ok | yes | yes | no | no | - | - | - | - | - | - | - | 2 | - | fail: blocked |
| Coastal Pet | pet | coastalpet.com | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| Dogbed4less | pet | www.dogbed4less.com | ok | yes | yes | yes | yes | 57 | 1127 | 81% | match | USD | USD | US | 6 | ban | PASS |
| Doggie Dailies | pet | doggiedailies.com | ok | yes | yes | yes | yes | 9 | 14 | 79% | match | USD | USD | US | 6 | ban | PASS |
| Dr. Elsey's | pet | drelseys.com | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| Dustin's Fishtanks | pet | dustinsfishtanks.com | ok | yes | yes | yes | yes | 201 | 346 | 56% | match | - | USD | US | 6 | no_ban | PASS |
| Etta Says | pet | www.ettasays.com | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| Fera Pet Organics | pet | www.ferapets.com | ok | yes | yes | yes | yes | 37 | 48 | 100% | match | USD | USD | US | 6 | ban | PASS |
| Fluff & Tuff | pet | fluffandtuff.com | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| Fringe Studio | pet | fringestudio.com | ok | yes | yes | yes | yes | 872 | 891 | 98% | match | USD | USD | US | 9 | no_ban | PASS |
| Gold Paw Series | pet | www.goldpawseries.com | ok | yes | yes | yes | yes | - | - | - | match | USD | USD | US | 13 | - | fail: blocked mid-recon, empty catalog, needed 429 retries |
| Grandma Lucy's | pet | www.grandmalucys.com | ok | yes | yes | yes | yes | 79 | 109 | 97% | match | USD | USD | US | 6 | ban | PASS |
| Hertzko | pet | hertzko.com | unreachable | - | - | no | no | - | - | - | - | - | - | - | 4 | - | fail: blocked |
| Isle of Dogs | pet | isleofdogs.com | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| Josh's Frogs | pet | joshsfrogs.com | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| Joyride Harness | pet | joyrideharness.com | ok | yes | yes | yes | yes | 127 | 1120 | 73% | match | USD | USD | US | 6 | ban | PASS |
| K&H Pet Products | pet | khpet.com | ok | yes | yes | yes | yes | 145 | 326 | 62% | match | USD | USD | US | 6 | no_ban | PASS |
| Kin+Kind | pet | kinandkind.com | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| Kuranda | pet | kuranda.com | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| Leashboss | pet | leashboss.com | ok | yes | yes | yes | yes | 30 | 152 | 57% | match | USD | USD | US | 6 | ban | PASS |
| Litter-Robot | pet | www.litter-robot.com | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| Majestic Pet | pet | majesticpet.com | ok | yes | yes | yes | yes | 250 | 3714+ | 89% | match | USD | USD | US | 6 | no_ban | fail: catalog too large |
| Mendota Pet | pet | www.mendotapet.com | ok | yes | yes | yes | yes | 172 | 2060 | 95% | match | USD | USD | US | 6 | ban | PASS |
| Natural Farm | pet | www.naturalfarmpet.com | ok | yes | yes | yes | yes | 96 | 164 | 91% | match | USD | USD | US | 10 | none_found | PASS |
| NilocG Aquatics | pet | nilocg.com | ok | yes | yes | yes | yes | 44 | 154 | 78% | match | USD | USD | US | 6 | ban | PASS |
| Outward Hound | pet | outwardhound.com | ok | no | no | no | no | - | - | - | - | - | - | - | 1 | - | fail: robots disallows |
| Pawtitas | pet | pawtitas.com | ok | yes | yes | yes | yes | 92 | 2104 | 87% | match | USD | USD | US | 6 | ban | PASS |
| PetFusion | pet | petfusion.com | ok | no | no | no | no | - | - | - | - | - | - | - | 1 | - | fail: robots disallows |
| Plato Pet Treats | pet | platopettreats.com | ok | yes | yes | yes | yes | 42 | 69 | 100% | match | USD | USD | US | 6 | ban | PASS |
| Primal Pet Foods | pet | www.primalpetfoods.com | ok | yes | yes | yes | yes | 108 | 144 | 39% | match | USD | USD | US | 6 | ban | PASS |
| Riley's Organics | pet | rileysorganics.com | unreachable | - | - | no | no | - | - | - | - | - | - | - | 4 | - | fail: blocked |
| Sassy Woof | pet | www.sassywoof.com | ok | yes | yes | yes | yes | 247 | 2824 | 92% | match | USD | USD | US | 6 | ban | PASS |
| Skout's Honor | pet | www.skoutshonor.com | ok | yes | yes | yes | yes | 65 | 127 | 100% | match | USD | USD | US | 6 | ban | PASS |
| Smallbatch Pets | pet | smallbatchpets.com | ok | yes | yes | yes | yes | 82 | 116 | 47% | match | USD | USD | US | 6 | ban | PASS |
| SnugglyCat | pet | www.snugglycat.com | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| Stella & Chewy's | pet | www.stellaandchewys.com | ok | yes | yes | yes | yes | 196 | 337 | 60% | match | USD | USD | US | 6 | ban | PASS |
| Tall Tails | pet | talltailsdog.com | ok | no | yes | no | no | - | - | - | - | - | - | - | 1 | - | fail: robots disallows |
| The Bio Dude | pet | www.thebiodude.com | ok | yes | yes | yes | yes | - | - | - | match | - | USD | US | 9 | - | fail: blocked mid-recon, empty catalog, needed 429 retries |
| The Refined Feline | pet | therefinedfeline.com | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| Tidal Gardens | pet | tidalgardens.com | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| Top Shelf Aquatics | pet | topshelfaquatics.com | ok | yes | yes | yes | yes | 1750 | 4538+ | 30% | match | USD | USD | US | 12 | ban | fail: catalog too large, excluded category: alcohol, tobacco/vape |
| TropiClean | pet | tropiclean.com | ok | yes | yes | yes | yes | 187 | 189 | 85% | match | USD | USD | US | 6 | ban | PASS |
| Tuffy | pet | tuffytoys.com | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| Vital Essentials | pet | www.vitalessentials.com | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| Ware of the Dog | pet | wareofthedog.com | ok | yes | yes | yes | yes | 282 | 836 | 85% | match | USD | USD | US | 7 | ban | PASS |
| World Wide Corals | pet | worldwidecorals.com | ok | yes | yes | yes | yes | 745 | 1070 | 64% | match | USD | USD | US | 8 | ban | PASS |
| Wuffes | pet | wuffes.com | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| Yeowww! | pet | yeowww.com | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| Zen Habitats | pet | www.zenhabitats.com | ok | yes | yes | yes | yes | 55 | 194 | 78% | match | USD | USD | US | 6 | ban | PASS |
| BlackRapid | tech_accessories | blackrapid.com | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| CLCKR | tech_accessories | matterht.com | ok | yes | yes | yes | yes | 106 | 186 | 92% | match | USD | USD | US | 6 | no_ban | PASS |
| Kinesis | tech_accessories | kinesis-ergo.com | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| Lofree | tech_accessories | www.lofree.co | ok | yes | yes | yes | yes | 122 | 269 | 87% | match | USD | USD | HK | 6 | ban | PASS |
| Mechanical Keyboards | tech_accessories | mechanicalkeyboards.com | ok | yes | yes | yes | yes | 1250 | 3073+ | 38% | match | USD | USD | US | 10 | no_ban | fail: catalog too large |
| Moshi | tech_accessories | us.moshi.com | ok | yes | yes | yes | yes | 163 | 568 | 76% | match | USD | USD | US | 6 | no_ban | PASS |
| Plugable | tech_accessories | plugable.com | ok | yes | yes | yes | yes | 220 | 220 | 49% | match | USD | USD | US | 6 | ban | PASS |
| Really Right Stuff | tech_accessories | reallyrightstuff.com | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |
| Skinit | tech_accessories | www.skinit.com | ok | yes | yes | yes | yes | 500 | 3118+ | 100% | match | USD | USD | US | 7 | no_ban | fail: catalog too large |
| Slickwraps | tech_accessories | www.slickwraps.com | ok | yes | yes | yes | yes | 500 | 5738+ | 100% | match | USD | USD | US | 7 | ban | fail: catalog too large |
| Tether Tools | tech_accessories | tethertools.com | ok | yes | yes | no | no | - | - | - | - | - | - | - | 2 | - | fail: blocked |
| UPLIFT Desk | tech_accessories | www.upliftdesk.com | ok | yes | yes | yes | no | - | - | - | - | - | - | - | 2 | - | fail: not shopify |

## Notes

- **Alcott**: no JSON-LD offer currency on product page
- **AlgaeBarn**: /products.json: http 404, text/html; charset=UTF-8
- **Annie Selke**: stopped: retries exhausted: http 429
- **Archipelago Botanicals**: stopped: robots.txt unreachable: retries exhausted: network error: ConnectError
- **Augie's Coffee**: stopped: robots.txt unreachable: retries exhausted: network error: ConnectError
- **Aunt Fannie's**: stopped: blocked: cloudflare challenge
- **Barkworthies**: /products.json: http 404, text/html; charset=utf-8
- **BeOneBreed**: /products.json: http 404, text/html; charset=iso-8859-1
- **Biossance**: /products.json: http 404, text/html
- **Bixbi**: /products.json: http 404, text/html; charset=UTF-8
- **Black Girl Sunscreen**: stopped: blocked: cloudflare challenge
- **BlackRapid**: /products.json: http 404, text/html; charset=UTF-8
- **Blueprint Coffee**: /products.json: http 404, text/html; charset=UTF-8
- **Bon Ami**: /products.json: http 404, text/html; charset=UTF-8
- **Bridgewater Candle**: /products.json: http 404, text/html; charset=iso-8859-1
- **Brook Farm General Store**: stopped: robots.txt unreachable: retries exhausted: network error: ConnectError
- **Brooklyn Slate**: stopped: robots.txt unreachable: retries exhausted: network error: ConnectError
- **Cartel Coffee Lab**: no JSON-LD offer currency on product page
- **Catamazing**: no JSON-LD offer currency on product page
- **Charlee Bear**: stopped: blocked: cloudflare challenge
- **Cloud Star**: stopped: blocked: cloudflare challenge
- **Coastal Pet**: /products.json: http 404, text/html
- **Cuddledown**: stopped: blocked: http 403
- **Dash**: stopped: blocked: cloudflare challenge
- **Disco**: stopped: robots.txt unreachable: retries exhausted: network error: ConnectError
- **Dona Chai**: no JSON-LD offer currency on product page
- **Dote Coffee**: /products.json: http 404, text/html; charset=utf-8
- **Dr. Elsey's**: /products.json: http 404, text/html; charset=UTF-8
- **Dustin's Fishtanks**: no JSON-LD offer currency on product page
- **Elm Coffee Roasters**: no JSON-LD offer currency on product page
- **Etta Says**: /products.json: http 404, text/html; charset=UTF-8
- **Fat Daddio's**: stopped: blocked: cloudflare challenge
- **Fig + Yarrow**: stopped: blocked: cloudflare block (robots.txt)
- **Fluff & Tuff**: /products.json: http 404, text/html; charset=UTF-8
- **Fontana Candle Co.**: stopped: robots.txt unreachable: retries exhausted: network error: ConnectError
- **Gold Paw Series**: stopped: retries exhausted: http 429
- **Halfwit Coffee**: /products.json: http 404, text/html;charset=utf-8
- **Hertzko**: stopped: robots.txt unreachable: retries exhausted: network error: ConnectError
- **Huron**: stopped: robots.txt unreachable: retries exhausted: network error: ConnectError
- **Isle of Dogs**: /products.json: http 200, text/html
- **Javy Coffee**: /products.json: http 200, text/html
- **John Boos**: /products.json: http 404, text/html
- **Josh's Frogs**: /products.json: http 404, text/html; charset=utf-8
- **Kin+Kind**: /products.json: http 200, text/html
- **Kinesis**: /products.json: http 404, text/html; charset=UTF-8
- **Kuranda**: /products.json: http 404, text/html; charset=UTF-8
- **Lather**: stopped: blocked: cloudflare challenge
- **Litter-Robot**: /products.json: http 404, text/html; charset=UTF-8
- **Maiden Home**: stopped: blocked: cloudflare challenge
- **Maison Louis Marie**: no JSON-LD offer currency on product page
- **Marley's Monsters**: stopped: retries exhausted: http 429
- **Novo Coffee**: /products.json: http 404, text/html; charset=UTF-8
- **Really Right Stuff**: /products.json: http 404, text/html; charset=UTF-8
- **Riley's Organics**: stopped: robots.txt unreachable: retries exhausted: network error: ConnectError
- **Ristretto Roasters**: /products.json: http 200, text/html
- **Rival Bros**: no JSON-LD offer currency on product page
- **Rocky's Matcha**: product .js: http 404; product page: http 404
- **Root Candles**: /products.json: http 404, text/html; charset=UTF-8
- **Rough Linen**: no JSON-LD offer currency on product page
- **Sardel**: /products.json: http 404, text/html
- **SnugglyCat**: /products.json: http 404, text/html; charset=UTF-8
- **Speckled Ax**: /products.json: http 404, text/html; charset=UTF-8
- **Stojo**: stopped: robots.txt unreachable: retries exhausted: network error: ConnectError
- **Tether Tools**: stopped: blocked: cloudflare challenge
- **The Bio Dude**: stopped: retries exhausted: http 429; no JSON-LD offer currency on product page
- **The Refined Feline**: /products.json: http 404, text/html; charset=UTF-8
- **ThermoWorks**: stopped: retries exhausted: http 429
- **Thuma**: /products.json: http 404, text/html
- **Tidal Gardens**: /products.json: http 404, text/html; charset=UTF-8
- **Truman's**: /products.json: http 404, ?
- **Tuffy**: /products.json: http 404, text/html
- **Tumble**: /products.json: http 200, text/html; charset=utf-8
- **UNSUN**: /products.json: http 200, text/html; charset=UTF-8
- **UPLIFT Desk**: /products.json: http 404, text/html; charset=utf-8
- **Vigilante Coffee**: no JSON-LD offer currency on product page
- **Vital Essentials**: /products.json: http 404, text/html; charset=utf-8
- **Wrecking Ball Coffee**: no JSON-LD offer currency on product page
- **Wuffes**: /products.json: http 404, text/html; charset=utf-8
- **Yeowww!**: /products.json: http 404, text/html; charset=UTF-8

## Terms of Service

`/policies/terms-of-service`, at most 2 requests per store, read only where robots.txt allows it: ban 101, no_ban 19, none_found 4.

| store | terms | source | first matching sentence |
|---|---|---|---|
| Alaffia | no_ban | read | - |
| Bask | ban | read | Except as expressly provided in these Terms of Use, no part of the Site and no Content or Marks may … transmitted, distributed, sold, licensed, or otherwise exploited for any commercial purpose whatsoever, without our express prior written permission. |
| Beekman 1802 | ban | read | Beekman 1802 does not claim any ownership rights in any User Content and nothing in these Terms will be deemed to restrict any rights that you may have to use and exploit your User Content. |
| Bliss | ban | read | Non-commercial Use: The Service may not be used in connection with any commercial purposes, except as specifically approved by Bliss. |
| Bossman | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Bread Beauty Supply | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| COOLA | ban | read | You are granted a limited, revocable license to access our Website for your personal use only; this … vative works based upon the Website or its Content; Use software robots, spiders, crawlers or other extraction tools, or use other means that may compromise our infrastructure. |
| Dieux | ban | read | This limited license does not include the right to: (a) frame or utilize framing techniques to … hidden text" utilizing any and/or all Content; or (g) use software robots, spiders, crawlers, or similar data gathering and extraction tools, or take any other action that may impose an unreasonable … |
| Each & Every | ban | read | You may not modify, copy, distribute, transmit, display, perform, reproduce, publish, license, … create derivative works from, transfer, or sell any of the content or communications featured or displayed on the Site ("Content"), including without limitation text, graphics, photographs, images, … |
| Fable & Mane | ban | read | You are not permitted to publish, manipulate, distribute or otherwise reproduce in any format any of the content or copies of the content supplied to you or which appears on the Site nor may you use any such content in connection with any business or commercial enterprise. |
| Honest Amish | no_ban | read | - |
| Hume Supernatural | ban | read | You may not display or reproduce the Marks in any manner without the prior written consent of Hume, and you may not remove or otherwise modify in any manner any trademark notices from any content offered or received through the Site. |
| IGK | ban | read | This limited license does not include the right to: (a) republish, redistribute, transmit, sell, … on for the benefit of yourself or another party; (e) use software robots, spiders, crawlers, or similar data gathering and extraction tools, or take any other action that may impose an unreasonable … |
| Indie Lee | ban | read | You may not use any robot, spider, other automatic device or manual process to monitor or copy the Sites or any content or information contained therein. |
| Jack Black | no_ban | read | - |
| Live Bearded | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Lumin | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Marie Veronique | ban | read | Do Not Sell My Data |
| Oars + Alps | ban | read | You shall not sell, license, rent, or otherwise use or exploit any Content for commercial use or in any way that violates any third party right. |
| Peace Out | ban | read | You may not interfere with or disrupt the Site, or servers or networks connected to the Site, or disobey any requirements, procedures, policies or regulations of networks connected to the Site, including by using any device, software or routine to bypass robot exclusion headers. |
| Plaine Products | ban | read | You must not reproduce, distribute, modify, create derivative works of, publicly display, publicly perform, republish, download, store, or transmit any of the material on the Services without our prior written consent. |
| Playa | ban | read | You must not reproduce, distribute, modify, create derivative works of, publicly display, publicly perform, republish, download, store, or transmit any of the material on the Services without our prior written consent. |
| Primally Pure | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Salt & Stone | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| True Botanicals | no_ban | read | - |
| Andytown Coffee | ban | read | You must not reproduce, distribute, modify, create derivative works of, publicly display, publicly perform, republish, download, store, or transmit any of the material on the Services without our prior written consent. |
| Anodyne Coffee | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Birch Coffee | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Blue Lotus Chai | ban | read | No part of the web site may be copied, reproduced, republished, uploaded, posted, transmitted, or … distributed in any way, except that you may download one copy of the materials on any single computer for your personal, non- commercial home use only, provided you keep intact all copyright, … |
| Broadsheet Coffee | none_found | http 404 | - |
| Brooklyn Roasting Company | ban | read | Except as expressly provided in these Terms of Use, no part of the Site and no Content or Marks may … transmitted, distributed, sold, licensed, or otherwise exploited for any commercial purpose whatsoever, without our express prior written |
| Caffe Ibis | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the Service is provided, without express written permission by us. |
| Caffe Vita | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the Service is provided, without express written permission by us. |
| Cartel Coffee Lab | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Cat & Cloud | no_ban | read | - |
| Chemex | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the Service is provided, without express written permission by us. |
| Compass Coffee | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Dona Chai | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Elm Coffee Roasters | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Flair Espresso | no_ban | read | - |
| Floating Leaves Tea | no_ban | read | - |
| Groundwork Coffee | ban | read | Your use of the Website grants you no right or license to reproduce or otherwise use any Groundwork or third-party trademarks. |
| Highwire Coffee | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the Service is provided, without express written permission by us. |
| Hugo Tea | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| In Pursuit of Tea | no_ban | read | - |
| Kickapoo Coffee | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Klatch Coffee | ban | read | Messages may be sent using an automatic dialing system or other automated technology and are powered by Skio, Inc. |
| Merit Coffee | ban | read | You may not copy, distribute, perform or display publicly, prepare derivative works based from, or use our website except as expressly provided in these terms and conditions unless you receive our prior written permission. |
| Mother Tongue Coffee | none_found | http 404 | - |
| OZO Coffee | ban | read | In particular, but without limitation, Users may not copy, download, share (beyond the limits set … forth below), modify, translate, transform, publish, transmit, sell, sublicense, edit, transfer/assign to third parties or create derivative works from the content available on this Website, nor … |
| Parlor Coffee | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Passion House Coffee | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Proud Mary Coffee | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Quills Coffee | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Rival Bros | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the Service is provided, without express written permission by us. |
| Rocky's Matcha | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the Service is provided, without express written permission by us. |
| Saint Frank Coffee | no_ban | read | - |
| Sparrow Coffee | none_found | http 404 | - |
| Steeped Coffee | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Tea Forte | ban | read | Use any manual process to monitor or copy any of the material on the Site, or for any other purpose not expressly authorized in these Terms, without our prior written consent. |
| Variety Coffee | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Vigilante Coffee | no_ban | read | - |
| Weber Workshops | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Wrecking Ball Coffee | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Antique Candle Co. | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Avocado Green Mattress | ban | read | You may not use spiders, robots, data mining techniques or other automated devices or programs to catalog, download or otherwise reproduce, store, or distribute content available on the Site. |
| Cedar & Moss | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the service and/or products, use of the service, or access to the service or any contact on the website through which the service is provided, without express written permission by us. |
| Dr. Bronner's | ban | read | You must not copy, reproduce, distribute, modify, create derivative works of, publicly display, publicly perform, republish, download, sell, store or transmit any of the material on our Platforms, except as follows: |
| Emile Henry USA | ban | read | Without Emile Henry USA, Inc.'s prior written permission, you may not modify, copy, distribute, transmit, display, perform, reproduce, publish, license, create derivative works from, transfer, or sell any information obtained from the Product Information. |
| Epicurean | ban | read | You agree not to reproduce, duplicate, copy, sell, resell, or exploit the Site, or any portion of the Site, without express written permission by us. |
| ettitude | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the Service is provided, without express written permission by us. |
| Felt+Fat | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the Service is provided, without express written permission by us. |
| Food Huggers | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Full Circle Home | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Illume | ban | read | You may not modify or download (other than normal page caching) any portion of the Site unless (i) your download is for personal, non-commercial use, and (ii) you have obtained written authorization in advance from Illume. |
| Ironwood Gourmet | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Jono Pandolfi | ban | read | You must not reproduce, distribute, modify, create derivative works of, publicly display, publicly perform, republish, download, store, or transmit any of the material on the Services without our prior written consent. |
| Maison Louis Marie | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Medley | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Minna | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the Service is provided, without express written permission by us. |
| Naturepedic | ban | read | You must not reproduce, distribute, modify, create derivative works of, publicly display, publicly perform, republish, download, store or transmit any of the material on our Website, except as follows: |
| Pacific Coast Feather | ban | read | Without prior written permission, you may not reproduce, duplicate, copy, sell, resell or commercially exploit any part of the Service, access to the Service or contact made available through it. |
| PlushBeds | ban | read | We may moderate, decline, restrict or remove User Content for reasons including fraud, spam, … lure to disclose a legally required material connection, suspected bot or competitor activity, lack of a genuine product/service relationship where such relationship is represented, or other violations … |
| Rough Linen | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Skura Style | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| The Citizenry | no_ban | read | - |
| Thymes | ban | read | Limited Access: You agree you will not use, directly or indirectly, any bot, spider, or other automatic method or means, nor any manual processes to copy any part or content of the Site. |
| Virginia Boys Kitchens | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Alcott | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Catamazing | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Chai's Choice | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the Service is provided, without express written permission by us. |
| Chris Christensen | ban | read | you may print or download one copy of a reasonable number of pages of the Website for your own personal, non-commercial use and not for further reproduction, publication, or distribution. |
| Dogbed4less | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Doggie Dailies | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Dustin's Fishtanks | no_ban | read | - |
| Fera Pet Organics | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Fringe Studio | no_ban | read | - |
| Grandma Lucy's | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the Service is provided, without express written permission by us. |
| Joyride Harness | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| K&H Pet Products | no_ban | read | - |
| Leashboss | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Majestic Pet | no_ban | read | - |
| Mendota Pet | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the Service is provided, without express written permission by us. |
| Natural Farm | none_found | robots.txt disallows /policies/terms-of-service | - |
| NilocG Aquatics | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Pawtitas | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Plato Pet Treats | ban | read | You must not reproduce, distribute, modify, create derivative works of, publicly display, publicly perform, republish, download, store, or transmit any of the material on the Services without our prior written consent. |
| Primal Pet Foods | ban | read | You agree not to reproduce, duplicate, sell, resell or exploit for any purpose any portion of our website or any of our other Products or Services without express written permission from us. |
| Sassy Woof | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Skout's Honor | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Smallbatch Pets | ban | read | In addition to Section 2, you agree not to use the Site: (a) for unlawful purposes; (b) to infringe IP or privacy rights; (c) to submit false or misleading info; (d) to spam, phish, crawl, or scrape in violation of law; (e) to upload malware; or (f) to circumvent security or access controls. |
| Stella & Chewy's | ban | read | The Website, all the content (including, for example, pricing, promotional and marketing materials, … dio, photographs, illustrations, graphics, other visuals, video, copy, and text), code, data, and materials thereon, the look and feel, design, and organization of the Website, and the … |
| Top Shelf Aquatics | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the Service is provided, without express written permission by us. |
| TropiClean | ban | read | You must not reproduce, distribute, modify, create derivative works of, publicly display, publicly perform, republish, download, store, or transmit any of the material on the Services without our prior written consent. |
| Ware of the Dog | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| World Wide Corals | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Zen Habitats | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| CLCKR | no_ban | read | - |
| Lofree | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Mechanical Keyboards | no_ban | read | - |
| Moshi | no_ban | read | - |
| Plugable | ban | read | You agree not to reproduce, duplicate, copy, sell, resell, or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Skinit | no_ban | read | - |
| Slickwraps | ban | read | Customers may not reproduce, copy, modify, distribute, sell, or exploit any content from this website without prior written permission from Slickwraps. |
