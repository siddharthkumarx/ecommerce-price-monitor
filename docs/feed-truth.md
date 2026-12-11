# Feed truth: moved stores and trade-only products (11 Dec 2026)

Decisions D-082 and D-083 and incident INC-018 of branch `f1-feed-truth-1211`. They are
kept in this file because branch `f1-battle-1` (merged by HQ on 12 Dec 2026) holds new
text in `docs/decisions.md`, `docs/incidents.md` and `docs/rules.md` and its files are not
edited here; the merge points at the end say where each part goes after that merge. Stores
are named by category only in this file; the data files (`config/stores.yml`,
`data/moved.json`, the run log) carry the store ids as before.

## INC-018 - A moved store and trade-only products in the public data (2026-12-11)

An outside checker opened 30 rows of the public data of run `20261211T061717Z` (commit
`aecf78d`) on the live stores as a shopper on 11 Dec 2026: 24 matched, none was wrong, and
two gaps were found.

**1. An apparel store had moved.** Its product addresses now redirect to another domain,
where the store sells its products split by colour; the live stock differed on both rows
checked. What the committed data and the stored shard files of that run show:

- The store's 44 snapshot rows (two products: one with 40 options, one with 4) all had
  `valid_from` 2026-11-04T08:46:55Z, its first day, and not one change event in any of
  the 52 runs since: a catalog frozen on its first day.
- On 11 Dec its robots.txt, `products.json` and product `.js` answered 200 on the old
  host and the `.js` check matched 40 of 40; its last weekly product page read (6 Dec)
  answered on the old host in US dollars. The old address still served the old catalog
  as a stub, so the run had no signal: redirects were followed without a record, and a
  page's HTML is not kept.

**2. Trade-only products.** Two products whose handle ends in `-wholesale` and whose pages
say they are for approved wholesale customers only were in the public data as public
prices with stock. The rule of D-083 finds, in the stored catalogs of that run, 343
options of 158 products in five coffee & tea stores (one tea store alone 155 of its 534
options); 338 of them were snapshot rows. 84 products have a handle ending `-wholesale`.
The page text cannot be checked from the stored data (the description was not kept), so
the rule's page signal starts with the next read.

**Fix.** D-082 and D-083 below; the snapshot of 11 Dec rebuilt by hand with
`python -m pricemon.moved --rebuild`: 382 rows left (44 moved, 338 trade-only), 77,132 to
76,750; the public feed lists 153 stores instead of 154 (apparel 13 instead of 14), and
nothing else in the feed changed but its date and the key order of its health counts. The run's measured totals in the run log
and the status (154 listed, 77,132 rows read) are what that run measured and are not
rewritten; the run's notes say what the rebuild removed.

## D-082 - A store that moved leaves the public data that day (2026-12-11, HQ task F1)

A public feed never shows stale stock as current. A store **moved** when:

- its catalog (`products.json`), its product `.js` or its product pages redirect to another
  site: every answer of that kind in the run is a 200 from one same other site (product
  pages: at least two; a meta refresh on a product page counts, one inside `<noscript>`
  does not; `www.` added or dropped is the same address). A block or challenge page
  served from another site is a block, never a move, and one page sent to a marketplace
  is not the store moving. Or robots.txt answers from another site;
- or, on a complete read, none of the options the data holds for it (20 or more) are in
  its catalog any more;
- or a person found it moved (an outside check, the owner):
  `python -m pricemon.moved --mark <id> --reason "<evidence>"`.

Then:

- the run marks the store `moved` (its status and reason in the run's detail file, a note
  in the run log), its open rows leave the snapshot that day without change events (as for
  a retired store; its history stays), and the daily alert names it for HQ with the step
  to take;
- `data/moved.json` keeps it moved: while its host in `config/stores.yml` is the old one it
  is not read, not counted in the public store count, and not shown in the README;
- it comes back only when its new address is set in `config/stores.yml` by hand, or,
  when a person finds it still at its address (its catalog changed in place), with
  `python -m pricemon.moved --clear <id>`: the next published run reads it and its rows
  start again from nothing, as a new starting point (`back at ...` in the run's notes).
  Rows still held from its old address never meet the new read;
- a held run publishes nothing, but the rows of a store found moved that day (and of
  trade-only products) still leave the snapshot that day; a store back at its new address
  on a held day stays in `data/moved.json` until a run publishes it.

**Freshness rule.** A row whose state is older than its store's last successful read is
never published as current: after a store was read completely and published, only the
rows that read saw stay live (`moved.unconfirmed`, checked at the end of every run; a
run that finds such rows drops them and says so in its notes).

Before D-082 a catalog with no option in common with the held data was held as "another
shop at the address" until a second read; it is now `moved` at once, because holding
keeps the old rows live as current.

## D-083 - Trade-only products never enter the public data (2026-12-11, HQ task F1)

A price only approved trade or wholesale buyers can pay is not a shop price. A product is
left out when:

- one of its tags says trade or wholesale only (`wholesale-only`, `trade only`, ...);
- its title or handle names it wholesale (the word `wholesale`) or trade-only (never
  `fair trade`);
- its description (the product page text) says it is sold only to approved or registered
  trade or wholesale customers.

The run drops such products before any check, counts them in its notes
(`trade-only: N options of P products left out`) and closes rows already in the snapshot
without change events. Only the description's yes/no answer is kept, never its text.

## Questions for the owner

1. A tag that says only `wholesale` is not enough (three coffee & tea stores use it on
   retail products, such as matcha tins and a coffee drink). Keep it so?
2. A redirect to a subdomain of the same store counts as moved (only `www.` is the same
   address). Keep it so?
3. A redirect done only by a script in the page is not seen; the page signal runs on the
   weekly page reads only. Enough?
4. When the apparel store's new address is checked, set its `host` in
   `config/stores.yml`; until then it stays out.
5. `config/stores.yml` is generated from recon evidence: a regeneration must keep a moved
   store's new host, or it is read again at the old one (whose catalog may still answer).
   Should the generator read `data/moved.json`?

## Merge points (after `f1-battle-1` is merged)

- `docs/decisions.md`: move D-082 and D-083 after D-081; `docs/incidents.md`: INC-018 after
  INC-017; `docs/rules.md`: one line each ("a moved store leaves the public data that day,
  D-082"; "trade-only products never enter the public data, D-083"). Then this file keeps
  a pointer only.
- `src/pricemon/fetch.py`: add `"moved"` to the `StoreFetch.status` Literal and set it
  directly; drop `moved.mark_moved` and its `Any`.
- `src/pricemon/dictionary.py`: add `moved.json` to `STATE_FILES` (the dataset card lists
  it by hand in `templates/DATASET_CARD.md.j2` until then) and `moved` to the store status
  meanings.
- Data: the battle branch carries older copies of the files under `data/`. Take `main`'s
  data; if a daily run lands on `main` before this branch, take that data and run
  `python -m pricemon.moved --rebuild` once more (`data/moved.json` is new on this branch
  and keeps the store moved), then `python -m pricemon.readme`.
