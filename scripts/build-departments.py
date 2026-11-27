#!/usr/bin/env python3
"""Rebuild data/departments.json from every file that holds real stock.

The homepage and the category page read this to decide whether a department
has anything in it. If a department is missing here, the homepage sends the
shopper straight out to Amazon instead of to our own page -- so a department
with 294 Anker products in it looking empty is a real lost click.

Stock lives in four files rather than one, because scripts/import-cj.py
rewrites data/products.json wholesale on every run and would delete anything
another importer put there:

    data/products.json          CJ merchants      (rewritten every 3 hours)
    data/rakuten-products.json  Rakuten merchants
    data/amazon-partners.json   Amazon Creator Connections campaigns
    data/offers.json            hand-placed partner offers

This logic used to be inline in import-cj.py, which meant the Rakuten refresh
could not rebuild the counts without duplicating it -- and two copies of a
counting rule drift apart. It lives here now and both workflows call it.

A missing file is not an error. A file that exists but will not parse is,
because silently publishing a count of zero for a department full of stock is
worse than a failed run.
"""
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent

SOURCES = [
    # One entry for every feed network, built by scripts/build-catalog.py.
    # Adding a network means adding it to that script's SOURCES, not this one.
    "data/catalog.json",
    # These two are not in the master catalogue on purpose: Amazon rows carry
    # no price or image by Amazon's own rules, and offers are not products.
    # They are still real stock on real department pages, so they still count.
    "data/amazon-partners.json",
    "data/offers.json",
]


def main() -> int:
    counts: dict[str, int] = {}
    seen_any = False
    for rel in SOURCES:
        path = ROOT / rel
        if not path.exists():
            print(f"  {rel:32s} (absent)")
            continue
        try:
            rows = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as e:
            print(f"::error::{rel} exists but will not parse: {e}")
            return 1
        if not isinstance(rows, list):
            print(f"::error::{rel} is not a list of products")
            return 1
        n = 0
        for row in rows:
            cat = (row or {}).get("category")
            if cat:
                counts[cat] = counts.get(cat, 0) + 1
                n += 1
        seen_any = seen_any or n > 0
        print(f"  {rel:32s} {n:5d} products")

    if not seen_any:
        print("::error::no products found in any source - refusing to write an "
              "empty departments.json, which would empty the whole site")
        return 1

    out = ROOT / "data" / "departments.json"
    out.write_text(json.dumps(counts, indent=1, sort_keys=True) + "\n",
                   encoding="utf-8")
    print(f"\n  {len(counts)} departments, {sum(counts.values())} products total")
    for k in sorted(counts):
        print(f"    {k:14s} {counts[k]:5d}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
