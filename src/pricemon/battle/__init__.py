"""The F1 weekly battle (docs/battle.md, D-081).

F1's own collector code (the functions the daily run uses) reads 1,000+ real Shopify
stores in five difficulty tiers once a week, in dry run, only to find and fix bugs. It
never writes the feed, ``data/`` or ``runs.jsonl``.

Per-store data is private: the store list, per-store results and logs live in the
private vault repository, folder ``f1/`` (``battle.vault``). The public repository keeps
aggregates only: ``proof/`` (counts and rates with 95% intervals per tier and category,
``history.csv``, the trend picture). Logs print counts, never a host.

Modules: ``vault`` (where the private data lives, fail closed), ``storelist`` (the store
list and its tiers), ``survey`` (the Terms check and features of candidates),
``outcomes`` (one store's battle outcome and the decision checks), ``runner`` (a shard's
read), ``metrics`` (aggregates with Wilson intervals), ``proof`` (the public folder),
``leaks`` (no battle host in a public file), ``fakeshop`` (fixture stores for the dry
run and the tests), ``actions`` (Actions minutes of a run).
"""
