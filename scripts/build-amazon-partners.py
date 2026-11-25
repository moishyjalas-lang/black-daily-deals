#!/usr/bin/env python3
"""Expand data/amazon-campaigns.json into data/amazon-partners.json.

These are Amazon Creator Connections campaigns the site has accepted. They
are kept OUT of data/products.json on purpose: import-cj.py rewrites that
file wholesale on every refresh, so anything added there is wiped within
hours.

No price and no image is stored for any of these, and that is deliberate,
not an omission:

  * Associates Program IP License, clause (h): "You will not store or cache
    Product Advertising Content consisting of an image". Amazon product
    photos may only be displayed live through the Creators API.
  * Prices may only be shown when Amazon serves the link, or when the data
    comes from the Creators API / PA API. A hand-typed price is a policy
    breach and this site has already been burned by it once -- see the
    note at the top of js/supabase-client.js.

Creators API needs 10 qualifying sales in a rolling 30 days. Until then
these render as brand wordmark cards: brand, product name, link out.

Every one of them is a paid brand placement, so sponsored=True and the
site's existing Sponsored label applies.
"""
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
SRC = ROOT / "data" / "amazon-campaigns.json"
OUT = ROOT / "data" / "amazon-partners.json"


def main():
    src = json.loads(SRC.read_text(encoding="utf-8"))
    tag = src["tag"]
    out = []
    seen = set()
    for c in src["campaigns"]:
        for asin, title in c["products"]:
            if asin in seen:
                continue
            seen.add(asin)
            out.append({
                "id": "amz-" + asin,
                "title": title,
                "image": None,
                "affiliate_url": "https://www.amazon.com/dp/%s?tag=%s" % (asin, tag),
                "store": "Amazon",
                "brand": c["brand"],
                "price": None,
                "original_price": None,
                "discount": None,
                "category": c["dept"],
                "subcategory": c["sub"],
                "type": c["sub"],
                "source": "amazon",
                "sponsored": True,
                "campaign_rate": c["rate"],
                "campaign_ends": c["ends"],
            })
    out.sort(key=lambda p: (p["brand"], p["title"]))
    OUT.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n",
                   encoding="utf-8")

    by_dept = {}
    for p in out:
        by_dept[p["category"]] = by_dept.get(p["category"], 0) + 1
    print("wrote %d products to %s" % (len(out), OUT.name))
    for k in sorted(by_dept):
        print("  %-12s %d" % (k, by_dept[k]))


if __name__ == "__main__":
    main()
