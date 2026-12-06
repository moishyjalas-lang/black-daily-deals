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

# The master list, built by scripts/build-catalog.py. Adding a network means
# adding it to that script's SOURCES, not this one.
CATALOG = "data/catalog.json"

# What the master list falls back to. A missing catalogue must never be allowed
# to produce *wrong* counts, only degraded ones -- see the guard in main().
CATALOG_FALLBACK = [
    "data/products.json",
    "data/rakuten-products.json",
    "data/banggood-products.json",
]

# Not in the master catalogue on purpose: Amazon rows carry no price or image
# by Amazon's own rules, and offers are not products. They are still real stock
# on real department pages, so they still count here.
EXTRAS = [
    "data/amazon-partners.json",
    "data/offers.json",
    # Curated eBay and Amazon picks. These are not in the master catalogue --
    # they have no deal page of their own and link straight to the retailer --
    # but they are real cards on a real department page, so they are real
    # stock by the only definition that matters here.
    #
    # Leaving them out is what made 14 of the 27 department pages unreachable:
    # the pages were built and live, every one of them full of products, and
    # the category page would not list a single one because this file said
    # they were empty. Nothing failed. The pages just existed where no shopper
    # could find them.
    "data/ebay-picks.json",
    "data/amazon-picks.json",
]


def main() -> int:
    counts: dict[str, int] = {}
    seen_any = False

    # Which files hold the products this run. If the master catalogue is
    # absent, fall back to the individual feeds rather than carrying on
    # without them.
    #
    # This guard exists because of a real failure: with catalog.json missing,
    # an earlier version of this script found amazon-partners.json and
    # offers.json, decided it had "seen something", and wrote a departments
    # file saying Services had 3 products instead of 12 and Electronics had
    # none at all. Every department that sells through a feed would have gone
    # dark on the homepage, and nothing would have failed. Writing confidently
    # wrong counts is worse than writing none.
    sources = [CATALOG] + EXTRAS
    if not (ROOT / CATALOG).exists():
        print(f"::warning::{CATALOG} is missing - falling back to the feed "
              f"files. Run scripts/build-catalog.py.")
        sources = CATALOG_FALLBACK + EXTRAS

    for rel in sources:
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

    # A floor as well as a presence test. "Some products" is not the same as
    # "the catalogue", and the homepage routes a shopper straight out to Amazon
    # from any department this file says is empty.
    total = sum(counts.values())
    if total < 500:
        print(f"::error::only {total} products across {len(counts)} departments. "
              f"The real catalogue is thousands, so this is a partial read - "
              f"refusing to publish counts that would blank most of the site.")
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
