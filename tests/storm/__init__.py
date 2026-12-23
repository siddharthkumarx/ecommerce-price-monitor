"""The storm (docs/reviews/storm-1223.md): 60 days of the daily run against 160 made-up
stores that misbehave, on a clock the test sets, with a fake edge, a temporary git remote
and a truth that is known for every price, stock value and product every day.

No request leaves the machine: every store is served by :mod:`tests.storm.edge`, every
page by :mod:`tests.storm.machine`, and the only git remote is a folder.
"""
