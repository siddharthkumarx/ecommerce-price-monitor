"""Freeze the shape of the last good snapshot into ``tests/storm/shape.json``.

    uv run python -m tests.storm.make_shape

Numbers only: per store its row and product counts, the share of rows with a "was"
price, the share in stock and three price points, plus its category. No store id, name,
host, handle or title is kept, and the stores are put in a fixed shuffled order, so a
line of the file cannot be matched to a store by its place either. The storm builds its
160 made-up stores from these numbers.
"""

from __future__ import annotations

import csv
import json
import random
import statistics
from collections import defaultdict
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).with_name("shape.json")


def main() -> int:
    rows: dict[str, list[tuple[int, int, bool, bool]]] = defaultdict(list)
    with (ROOT / "data" / "latest" / "snapshot.csv").open(encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            price = int(r["price_cents"])
            was = int(r["compare_at_cents"]) if r["compare_at_cents"] else 0
            rows[r["store_id"]].append(
                (int(r["product_id"]), price, was > price, r["available"] == "true")
            )
    raw = yaml.safe_load((ROOT / "config" / "stores.yml").read_text(encoding="utf-8"))
    lineup = json.loads((ROOT / "data" / "lineup.json").read_text(encoding="utf-8"))
    category = {str(s["id"]): str(s["category"]) for s in raw["stores"]}
    category |= {str(s["id"]): str(s["category"]) for s in lineup.get("joined") or []}
    shape: list[dict[str, Any]] = []
    for sid, items in rows.items():
        prices = sorted(p for _, p, _, _ in items)
        deciles = statistics.quantiles(prices, n=10) if len(prices) > 1 else [prices[0]] * 9
        shape.append(
            {
                "rows": len(items),
                "products": len({pid for pid, _, _, _ in items}),
                "discounted": round(sum(1 for i in items if i[2]) / len(items), 3),
                "in_stock": round(sum(1 for i in items if i[3]) / len(items), 3),
                "price_p10": round(deciles[0]),
                "price_p50": round(statistics.median(prices)),
                "price_p90": round(deciles[8]),
                "category": category.get(sid, "other"),
            }
        )
    shape.sort(key=lambda s: (s["rows"], s["products"], s["price_p50"]))
    random.Random(1223).shuffle(shape)
    OUT.write_text(json.dumps({"stores": shape}, indent=1) + "\n", encoding="utf-8")
    print(f"{OUT}: {len(shape)} stores, {sum(s['rows'] for s in shape)} rows")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
