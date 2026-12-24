#!/usr/bin/env python3
"""Give Amazon's 20,000 products a route onto the type pages.

THE GAP, MEASURED 24 Dec 2026

build-type-pages.py reads POOLS -- catalog.json, products.json,
rakuten-products.json, ebay-picks.json. Amazon is in none of them. Amazon's
rows live in the database, not in a repository file, so not one of its 20,282
products can reach a single /type/ page.

That is why 96 product types are empty while the stock to fill them is sitting
there, already fetched, already discounted. Measured against live rows that
night: Pillow 403, Batteries 132, Router 108, Diapers 81, Cutting Board 75.
The shelves were not empty because we have nothing. They were empty because
nothing connected the two halves.

WHY THIS WRITES ASINS AND NOTHING ELSE

Amazon's Operating Agreement 2(h): titles, prices and images may be cached for
24 hours; ASINs indefinitely. This repository IS the live website root, so a
file written here is published and kept until someone deletes it -- which is
the breach that had to be undone on 20 Dec.

So titles are read, used to decide the type, and thrown away. What lands in
the file is a type slug and a list of ASINs. The type pages fetch the titles
and prices live, in the shopper's browser, the same way /coupons/ and the
everyday-items band already do.

This is also why Amazon cannot simply be added to POOLS: build-type-pages.py
writes the title and price it is given into static HTML.
"""
import json
import os
import pathlib
import sys
import urllib.error
import urllib.request
from collections import Counter
from datetime import datetime, timezone

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import product_types as pt                                    # noqa: E402
from deal_score import has_ended                              # noqa: E402

OUT = ROOT / "data" / "amazon-types.json"
BASE_REST = "https://ncdmhmgkurfphdrjvhin.supabase.co/rest/v1"
REST_KEY = os.environ.get(
    "SUPABASE_PUBLISHABLE_KEY",
    "sb_publishable_JlZwPcWeKy6vgN8LH8jSFw_zXZUx_2j")
PAGE = 1000

# A type needs this many before it is worth sending a shopper to. Same spirit
# as MIN_PRODUCTS in build-type-pages.py: one card reads as a mistake.
MIN_PER_TYPE = 3
MAX_PER_TYPE = 60
# Only deals. A full-price listing on a deal site is not a deal.
MIN_DISCOUNT = 15


def get_all(path):
    out, offset = [], 0
    while True:
        req = urllib.request.Request(
            BASE_REST + path,
            headers={"apikey": REST_KEY,
                     "Authorization": "Bearer " + REST_KEY,
                     "Accept": "application/json",
                     "Range-Unit": "items",
                     "Range": "%d-%d" % (offset, offset + PAGE - 1)})
        with urllib.request.urlopen(req, timeout=90) as r:
            page = json.loads(r.read().decode("utf-8"))
        out.extend(page)
        if len(page) < PAGE:
            return out
        offset += PAGE
        if offset > 200000:
            return out


def score(price, pct):
    import math
    try:
        price, pct = float(price or 0), float(pct or 0)
    except (TypeError, ValueError):
        return 0.0
    if price <= 0 or pct <= 0:
        return 0.0
    orig = price / (1 - pct / 100.0) if pct < 100 else price
    depth = min(pct, 80.0) + max(0.0, pct - 80.0) * 0.15
    s = depth + math.log10(1.0 + max(0.0, orig - price)) * 12.0
    return s * 0.45 if price < 5 else s


def main():
    try:
        rows = get_all("/live_prices_fresh?store=eq.Amazon"
                       "&select=external_id,title,price,discount,in_stock,deal_ends")
    except (urllib.error.URLError, urllib.error.HTTPError, OSError) as e:
        print("  could not reach the price feed: %s" % e)
        print("  leaving data/amazon-types.json as it is")
        return 0

    usable = [r for r in rows
              if not has_ended(r) and r.get("in_stock") and r.get("external_id") and r.get("title")
              and (r.get("discount") or 0) >= MIN_DISCOUNT]
    print("  %d Amazon rows, %d in stock at %d%%+ off" %
          (len(rows), len(usable), MIN_DISCOUNT))

    buckets, status = {}, Counter()
    for r in usable:
        got = pt.classify_type(r["title"], None, None, "Amazon")
        if not got:
            status["none"] += 1
            continue
        # "ok" and "provisional" both go in, and the difference is kept.
        #
        # stamp-types.py defines them: ok "may appear in a best-deal slot",
        # provisional "may be browsed, never called a best deal". A browse
        # shelf is exactly the second case, so refusing provisional would
        # throw away 5,095 of the 5,239 products that were classified at all
        # -- the first run of this wrote ONE type.
        #
        # Amazon rows carry no Google category, which is what the classifier
        # leans on hardest, so almost nothing from Amazon can reach "ok" by
        # title alone. That is a fact about the feed, not about the products.
        st = got.get("status")
        if st not in ("ok", "provisional"):
            status[st or "?"] += 1
            continue
        status[st] += 1
        buckets.setdefault(got["type"], []).append(
            (score(r["price"], r["discount"]), r["external_id"], st))

    types = {}
    for slug, items in buckets.items():
        if len(items) < MIN_PER_TYPE:
            continue
        # confident answers first, then by deal score
        items.sort(key=lambda x: (0 if x[2] == "ok" else 1, -x[0]))
        types[slug] = [asin for _s, asin, _st in items[:MAX_PER_TYPE]]

    if not types:
        print("  nothing classified confidently; file unchanged")
        return 0

    OUT.write_text(json.dumps({
        "built": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "note": ("ASINs only. Amazon titles, prices and images are NOT stored "
                 "here: their terms allow a 24-hour cache and this repository "
                 "is the live website root. The browser loads them live."),
        "min_discount": MIN_DISCOUNT,
        "types": types,
    }, indent=1) + "\n", encoding="utf-8")

    total = sum(len(v) for v in types.values())
    print("  classified: %s" % dict(status))
    print("  wrote %d type(s), %d product(s)" % (len(types), total))
    top = sorted(types.items(), key=lambda kv: -len(kv[1]))[:12]
    for slug, asins in top:
        print("      %-26s %d" % (slug, len(asins)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
