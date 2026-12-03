#!/usr/bin/env python3
"""Write each product's type onto the product, so pages can be built from it.

classify_type() answers what a product is. Nothing can be built on an answer
that is recomputed in memory and thrown away, which is exactly what happened
to the Google product category for the first month of this site's life. So the
answer is written into the data files the static build reads:

    ptype         the type slug, e.g. "crib", "blender", "dog-bed"
    ptype_name    what a shopper sees, e.g. "Crib"
    ptype_status  "ok"          -> may appear in a best-deal slot
                  "provisional" -> may be browsed, never called a best deal
    ptype_why     why it was decided, kept so a wrong one can be traced

A product with no answer gets no ptype at all and is listed in
data/types-review.json for a person to settle. It is never pushed to the
nearest type: a wrong answer on a "best crib" page is worse than no page.

Run after every feed refresh, before the site is built:
    python3 scripts/stamp-types.py
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import product_types as pt

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
POOLS = ["catalog.json", "products.json", "rakuten-products.json",
         "ebay-picks.json", "daily-bests.json"]


def main():
    status = Counter()
    per_type = Counter()
    review = []
    touched = []

    for name in POOLS:
        f = DATA / name
        if not f.exists():
            continue
        try:
            items = json.loads(f.read_text())
        except Exception as e:
            print(f"  {name}: unreadable ({e}) - skipped")
            continue
        if not isinstance(items, list):
            print(f"  {name}: not a list - skipped")
            continue

        changed = 0
        for it in items:
            if not isinstance(it, dict):
                continue
            title = (it.get("title") or it.get("name") or "").strip()
            if not title:
                continue
            # The store matters: GameFly's film listings are titled "American
            # Gangster" and name nothing, so classify_type needs the shop to
            # reach its store fallback. Leaving this argument off was why the
            # film type stayed empty on its first run.
            got = pt.classify_type(title, it.get("category"),
                                   it.get("subcategory"), it.get("store"))
            # a stale answer from a previous run must not survive a title change
            for k in ("ptype", "ptype_name", "ptype_status", "ptype_why"):
                it.pop(k, None)
            if got:
                it["ptype"] = got["type"]
                it["ptype_name"] = got["name"]
                it["ptype_status"] = got["status"]
                it["ptype_why"] = got["reason"]
                status[got["status"]] += 1
                per_type[got["type"]] += 1
                changed += 1
            else:
                status["none"] += 1
                review.append({"file": name, "store": it.get("store"),
                               "category": it.get("category"),
                               "subcategory": it.get("subcategory"),
                               "title": title})
        f.write_text(json.dumps(items, indent=1) + "\n")
        touched.append((name, len(items), changed))

    (DATA / "types-review.json").write_text(
        json.dumps({"note": "Products whose type could not be settled from the "
                            "title or the merchant's own filing. A person "
                            "decides. Nothing here is guessed.",
                    "count": len(review),
                    "products": review[:2000]}, indent=1) + "\n")

    total = sum(status.values())
    print("stamped:")
    for name, n, changed in touched:
        print(f"  {name:24} {changed:5} of {n:5} products typed")
    print(f"\n{total} products seen")
    for k in ("ok", "provisional", "none"):
        if total:
            print(f"  {k:12} {status[k]:5}  {100*status[k]/total:5.1f}%")
    print(f"\ntypes in use: {len(per_type)} of {len(pt.TYPES)}")
    print(f"review list: data/types-review.json ({len(review)} products)")
    # types ready to carry a best-deal page: enough products to be worth one
    ready = [(t, n) for t, n in per_type.most_common() if n >= 3]
    print(f"types with 3+ products (can carry a page): {len(ready)}")


if __name__ == "__main__":
    main()
