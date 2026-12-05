"""INC-013: Dagne Dover and Scosche failed "no currency proof" on the days their
sampled product was listed in /products.json but not on the storefront: its .js and
product page answered 404. The witness then moves to the next product of the day's
sample order (still one witness per store, at most WITNESS_TRIES products, no page
request for a 404 product). The currency rule itself is unchanged: a store whose
pages show no currency still fails."""

from __future__ import annotations

import httpx

from pricemon.fetch import WITNESS_TRIES
from tests.test_fetch import run, shop

# The day's sample order of the fixture shop on DAY: camp-mug, day-pack-20l, trail-tee.


def _gone(*handles: str) -> dict[str, int]:
    status: dict[str, int] = {}
    for h in handles:
        status[f"/products/{h}.js"] = 404
        status[f"/products/{h}"] = 404
    return status


def test_a_sampled_product_missing_from_the_storefront_moves_to_the_next() -> None:
    out, seen = run(shop(status=_gone("camp-mug")))
    assert out.status == "ok", out.reason
    assert out.currencies == {"USD"}
    assert [w.handle for w in out.witnesses] == ["day-pack-20l"]
    assert out.witness_skipped == ["camp-mug: not on the storefront (http 404)"]
    paths = [r.url.path for r in seen]
    assert "/products/camp-mug" not in paths  # no page request for a 404 product
    assert paths.count("/products/camp-mug.js") == 1
    assert len(seen) == 5  # robots, catalog, 404 .js, .js, page


def test_no_product_on_the_storefront_fails_honestly_within_the_try_limit() -> None:
    out, seen = run(shop(status=_gone("camp-mug", "day-pack-20l", "trail-tee")))
    assert out.status == "failed"
    assert out.reason == (
        "no second-source check: the sampled products are not on the storefront (http 404)"
    )
    js = [r for r in seen if r.url.path.endswith(".js")]
    assert len(js) == WITNESS_TRIES == 3
    assert out.witnesses == []


def test_a_page_without_any_currency_still_fails_the_currency_rule() -> None:
    def strip(path: str, body: str) -> str:
        if path.startswith("/products/") and not path.endswith(".js"):
            return "<html><body>no prices here</body></html>"
        return body

    out, _ = run(shop(mutate=strip))
    assert out.status == "failed"
    assert out.reason == "no currency proof on sampled product pages"
    assert len(out.witnesses) == 1  # a page that loads is never skipped


def test_a_js_error_other_than_404_is_not_skipped() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/products/camp-mug.js":
            return httpx.Response(200, content=b"not json")
        return shop()(request)

    out, _ = run(handler)
    assert out.status == "mismatch"  # .js missing on a live product is a real mismatch
    assert out.witness_skipped == []
