# Recon `recon-010`

- started: 2026-11-28T22:41:25+00:00, finished: 2026-11-28T22:57:45+00:00
- run: https://github.com/siddharthkumarx/ecommerce-price-monitor/actions/runs/46197884935
- candidates: 24, passed: 9 (variant cap 3000)
- run-wide request interval: 4.0s + jitter; halted: no

| store | category | host | robots | products.json | .js | reachable | shopify | products | variants | in stock | .js check | JSON-LD cur | Shopify cur | meta country | reqs | terms | result |
|---|---|---|---|---|---|---|---|---:|---:|---:|---|---|---|---|---:|---|---|
| Alex Mill | apparel | www.alexmill.com | ok | yes | yes | yes | yes | 750 | 3246+ | 85% | match | - | USD | US | 8 | ban | fail: catalog too large |
| Aviator Nation | apparel | www.aviatornation.com | ok | yes | yes | yes | yes | 750 | 3933+ | 71% | match | USD | USD | US | 8 | ban | fail: catalog too large |
| Brixton | apparel | www.brixton.com | ok | yes | yes | yes | yes | 750 | 3115+ | 92% | match | USD | USD | US | 8 | ban | fail: catalog too large |
| Hill House Home | apparel | www.hillhousehome.com | ok | yes | yes | yes | yes | 500 | 3284+ | 60% | match | - | USD | US | 7 | ban | fail: catalog too large |
| LoveShackFancy | apparel | www.loveshackfancy.com | ok | yes | yes | yes | yes | 500 | 3880+ | 57% | match | USD | USD | US | 11 | none_found | fail: catalog too large |
| Madhappy | apparel | www.madhappy.com | ok | yes | yes | yes | yes | 750 | 4377+ | 38% | match | USD | USD | US | 8 | ban | fail: catalog too large |
| MOTHER Denim | apparel | www.motherdenim.com | ok | yes | yes | yes | yes | 500 | 4074+ | 42% | match | USD | USD | US | 7 | ban | fail: catalog too large |
| Naked Cashmere | apparel | www.nakedcashmere.com | ok | yes | yes | yes | yes | 611 | 2334 | 70% | match | USD | USD | US | 8 | ban | PASS |
| Psycho Bunny | apparel | www.psychobunny.com | ok | yes | yes | yes | yes | 500 | 3452+ | 69% | match | USD | USD | US | 7 | ban | fail: catalog too large |
| Saturdays NYC | apparel | www.saturdaysnyc.com | ok | yes | yes | yes | yes | 535 | 1941 | 83% | match | USD | USD | AU | 11 | ban | PASS |
| Splits59 | apparel | www.splits59.com | ok | yes | yes | yes | yes | 750 | 5488+ | 53% | match | USD | USD | US | 8 | no_ban | fail: catalog too large |
| HeadAmp | audio | www.headamp.com | ok | yes | yes | yes | yes | 590 | 1421 | 56% | match | USD | USD | US | 8 | ban | PASS |
| Peach & Lily | beauty | www.peachandlily.com | ok | yes | yes | yes | yes | 141 | 172 | 95% | match | USD | USD | US | 6 | ban | PASS |
| Tandem Coffee | coffee_tea | www.tandemcoffee.com | ok | yes | yes | yes | yes | 298 | 842 | 68% | match | USD | USD | US | 7 | ban | PASS |
| Coyuchi | home_kitchen | www.coyuchi.com | ok | yes | yes | yes | yes | 750 | 3900+ | 87% | match | USD | USD | US | 8 | ban | fail: catalog too large |
| East Fork | home_kitchen | eastfork.com | ok | yes | yes | yes | yes | 532 | 1863 | 71% | match | USD | USD | US | 8 | ban | fail: excluded category: alcohol |
| Estelle Colored Glass | home_kitchen | estellecoloredglass.com | ok | yes | yes | yes | yes | 440 | 504 | 98% | match | USD | USD | US | 7 | ban | fail: excluded category: alcohol |
| Icelantic | outdoor | www.icelanticskis.com | ok | yes | yes | yes | yes | 675 | 1779 | 55% | match | USD | USD | US | 8 | ban | PASS |
| Miir | outdoor | www.miir.com | ok | yes | yes | yes | yes | 163 | 1051 | 90% | match | USD | USD | US | 6 | ban | PASS |
| Barton Watch Bands | tech_accessories | www.bartonwatchbands.com | ok | yes | yes | yes | yes | 1500 | 3320+ | 76% | match | USD | USD | US | 11 | ban | fail: catalog too large |
| BodyGuardz | tech_accessories | www.bodyguardz.com | ok | yes | yes | yes | yes | 851 | 1085 | 82% | match | USD | USD | US | 9 | no_ban | PASS |
| Spigen | tech_accessories | www.spigen.com | ok | yes | yes | yes | yes | 1000 | 3734+ | 66% | match | USD | USD | US | 9 | no_ban | fail: catalog too large |
| Art of Play | toys_kids | www.artofplay.com | ok | yes | yes | yes | yes | 917 | 1054 | 64% | match | USD | USD | US | 9 | ban | PASS |
| Bowfish Kids | toys_kids | www.bowfishkids.com | ok | yes | yes | yes | yes | 1000 | 3905+ | 46% | match | USD | USD | US | 9 | ban | fail: catalog too large |

## Notes

- **Alex Mill**: no JSON-LD offer currency on product page
- **Hill House Home**: no JSON-LD offer currency on product page

## Terms of Service

`/policies/terms-of-service`, at most 2 requests per store, read only where robots.txt allows it: ban 20, no_ban 3, none_found 1.

| store | terms | source | first matching sentence |
|---|---|---|---|
| Alex Mill | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Aviator Nation | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Brixton | ban | read | You agree that you will not: (i) unless authorized by Brixton, use the Service for purposes of … ies, names, or accounts in connection with the Service, (b) deploy bots, malware, viruses, crawlers, or scrapers on the Service, including, without limitation, for any competitive advantage or to … |
| Hill House Home | ban | read | You have no rights in or to the Content, and you will not use, copy or display the Content, including but not limited to use of framing or mirrors, except as permitted under this Agreement. |
| LoveShackFancy | none_found | robots.txt disallows /policies/terms-of-service | - |
| Madhappy | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| MOTHER Denim | ban | read | Unless specifically provided otherwise, all Materials and Content provided on the Website, … products, logos, graphics, audio clips, images, compilations, text, copy, software, illustrations, video clips, design elements copyrights and copyrightable materials, trademarks, trade dress and other … |
| Naked Cashmere | ban | read | use any “deep-link,” “robot,” or other automatic or manual device, software, program, code, … algorithm or methodology, to access, copy, or monitor any portion of the Site, or in any way reproduce or circumvent the navigational structure or presentation of the Site, or obtain or attempt to … |
| Psycho Bunny | ban | read | The limited right granted to you in the TOU are subject to the following restrictions: (a) you … software, devices or other processes (including but not limited to spiders, robots, scrapers, crawlers, avatars, data mining tools or the like) to “scrape” or download data from any web pages … |
| Saturdays NYC | ban | read | Except for viewing the content for your own personal non-commercial use, Saturdays NYC does not grant you any rights to use the Website or content for any other purpose unless it expressly consents in writing. |
| Splits59 | no_ban | read | - |
| HeadAmp | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Peach & Lily | ban | read | You will not interfere with or attempt to interrupt the proper operation of the Service through the … or passwords related to the Service through hacking, password or data mining, or any other means. |
| Tandem Coffee | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Coyuchi | ban | read | You must not reproduce, distribute, modify, create derivative works of, publicly display, publicly perform, republish, download, store, or transmit any material on the Site, except as incidentally necessary to view the Site in a standard web browser. |
| East Fork | ban | read | You must not reproduce, distribute, modify, create derivative works of, publicly display, publicly perform, republish, download, store, or transmit any of the material on our Website, except as follows: |
| Estelle Colored Glass | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Icelantic | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| Miir | ban | read | MiiR.com hereby grants you permission to use the Website as set forth in these Terms of Use, … is solely for your personal, noncommercial use; (ii) you will not copy or distribute any part of the Website in any medium without MiiR.com’s prior written authorization; (iii) you will not alter or … |
| Barton Watch Bands | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
| BodyGuardz | no_ban | read | - |
| Spigen | no_ban | read | - |
| Art of Play | ban | read | You must not reproduce, distribute, modify, create derivative works of, publicly display, publicly perform, republish, download, store, or transmit any of the material on the Services without our prior written consent. |
| Bowfish Kids | ban | read | You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service, use of the Service, or access to the Service or any contact on the website through which the service is provided, without express written permission by us. |
