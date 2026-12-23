# What if a store changes, or our machine breaks?

The monitor reads the listed US stores once a day. It has one rule for every trouble: a
number it cannot stand behind is not published. The store keeps its last good prices,
marked "not updated" with their date, and the owner gets an alert.

## When a store changes

| What the store does | What you get |
| --- | --- |
| A sale starts, ends or flips every day | The change, on the day it happened |
| Another currency, or dollars only for some visitors | The store is held: it has to show US dollars on its own product page |
| All prices times 100 or divided by 100 | Held, when over a fifth of the store's prices move by 5 times or more |
| The catalog halves, doubles or empties | Held. A smaller one is accepted when the next read shows it again, a larger one when a new product's own page confirms it, an empty one never |
| It moves, or another shop answers at its address | Its prices leave the live data that day; they are not shown stale |
| Product ids are given anew or used again | One product removed and one new, never a price change between two products |
| A price is text, zero or missing | The option keeps its last good price, with its date, for up to 7 days |
| Wholesale prices, add-ons, fees, test listings | They never enter the data |
| A cache answers with yesterday's catalog | Not read, when the answer states its age or its date |
| "Slow down", a block, a password page, "closed", a broken answer, no answer | Not updated, named with the reason. After two such days in a row it leaves the list until it reads cleanly again |

## When our machine breaks

| What happens | What the monitor does |
| --- | --- |
| The daily run does not start | A second job looks at 08:47 and 16:47 UTC and starts it |
| The run starts twice | The second one sees the first and stops |
| One of its three readers dies | The other stores are published, the missing ones named; one retry that morning reads them |
| The run crashes: disk full, a file missing, a stop half-way | None of its files stay; the second job runs the day again |
| Another commit lands while the run works | The run writes on top of it; if that commit changed the run's data files, the day is run again |
| The page refresh or the after-run check fails | The data is already saved; the owner is alerted |
| The clock crosses midnight or the year | The run counts for the day it was due; each change keeps the time it was seen |

## What 60 played days showed

The real daily run was played for 60 days, 24 Dec 2026 to 21 Feb 2027, with 160 made-up
stores and a machine that do everything in the two tables: 630 store troubles, every pair
of two at least once, and 95 machine troubles. No real store was read. A second program
compared what the public would have seen with the known truth.

| | The code before | The code now |
| --- | --- | --- |
| Store-days played | 10,176 | 10,260 |
| Store-days published | 4,174 | 4,354 |
| Store-days published with a wrong number | 202 | 2 |
| Days with nothing published | 23 | 2 |
| Troubles nobody was told about | 0 | 0 |

This is far more trouble than real days bring: a test of the rules, not a forecast. Under
half of the store-days were published, because about six stores a day left the list, most
after a second bad day in a row. The storm found eleven faults and a reviewer with 20 bad
days of his own eight more; all nineteen are fixed, each with a test, and 14 of the
storm's days run with every change to the code.

## What it does not cover

- The 2 wrong store-days: a product removed in the seconds its store was read made the
  next one show as removed, then as new.
- The 2 days with nothing published: nothing started until 23:46, and that run died.
- Yesterday's catalog from a cache that does not say so is caught only when the
  one product checked that day has changed: 13 store-days in the 60.
- A catalog in another money, on a store whose page shows no readable price, is caught
  only with three or more "was" prices.
- Under a fifth of one store's prices moving by 100 times, or a catalog short by under a
  fifth, is published as what the store shows.
- A store that left the list comes back only after five clean reads and a fresh reading
  of its Terms.

The record of the real runs is in [`data/status.json`](../data/status.json); every check
is in [method.md](method.md), the storm in [reviews/storm-1223.md](reviews/storm-1223.md).
