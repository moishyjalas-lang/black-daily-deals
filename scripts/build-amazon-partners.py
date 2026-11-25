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
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent
SRC = ROOT / "data" / "amazon-campaigns.json"
OUT = ROOT / "data" / "amazon-partners.json"


# --- per-product subcategory routing ---------------------------------------
# A campaign carries one default subcategory, but a brand's catalogue spans
# several: Clinique sells both moisturiser and perfume, Dream Pairs sells both
# knee-high boots and ballet flats. Route on the product title, fall back to
# the campaign default. Keep every result inside the subcategory list the
# department already defines in js/catalog.js -- never invent a new one.
BEAUTY_RULES = [
    (r"perfume|cologne|eau de (parfum|toilette)|fragrance spray|body spritz", "Fragrance"),
    (r"shampoo|conditioner|hair (oil|mask|pomade|styling|spray|cream|creme)|"
     r"sea salt spray|styling (gel|clay|creme|cream)|hair dryer|dryer|"
     r"scalp|texture clay|hi-hold|sumo|detangler|hair", "Hair Care"),
    (r"brush|applicator|trimmer|shaver|razor|shaving|pre-electric|tote bag|cosmetic bag",
     "Grooming & Beauty Tools"),
    (r"body (lotion|cream|creme|wash|butter|oil|scrub|souffle|smoother)|"
     r"hand (cream|creme|balm)|bath care|shower (gel|oil)|lip balm|lip sugar scrub|"
     r"foaming gel for|bagno", "Bath & Body"),
    (r"lipstick|lip gloss|lipgloss|lip oil|lip pencil|lip colour|lip liner|"
     r"mascara|eyeliner|eyeshadow|eye shadow|brow|concealer|foundation|"
     r"blush|bronzer|contour|highlighter|primer|setting spray|kajal|"
     r"tinted moisturizer|cc\+ cream|palette|colour balm|color balm|"
     r"lip transformer|lip treatment|lip plumper|lip volume", "Makeup"),
    (r"serum|moisturi[sz]er|cleanser|face wash|toner|sunscreen|spf|mask|"
     r"peel|exfoliat|micellar|face (cream|oil|lotion|mist|spray)|"
     r"hydrator|balm|mud|detox pad|night cream|eye cream", "Skincare"),
]

SHOE_RULES = [
    (r"\bgirl|\bkid|little kid|toddler", "Kids'"),
    (r"\bmen'?s\b|\bmens\b", "Men's"),
    (r"boot", "Boots"),
    (r"sandal|slide|flip ?flop", "Sandals"),
    (r"sneaker|athletic|running|trainer", "Athletic"),
    (r"women'?s|womens|ballet|flats|pumps|heels|mary jane|clog|mule|loafer|slipper",
     "Women's"),
]

RULES_BY_DEPT = {"beauty": BEAUTY_RULES, "shoes": SHOE_RULES}


def route_sub(dept, title, default):
    """Pick the subcategory for one product; fall back to the campaign default."""
    rules = RULES_BY_DEPT.get(dept)
    if not rules:
        return default
    low = title.lower()
    for pattern, sub in rules:
        if re.search(pattern, low):
            return sub
    return default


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
            sub = route_sub(c["dept"], title, c["sub"])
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
                "subcategory": sub,
                "type": sub,
                "source": "amazon",
                "sponsored": True,
                "campaign_rate": c["rate"],
                "campaign_ends": c["ends"],
            })
    # Interleave brands rather than sorting by them. Sorted by brand, a
    # department page is 40 identical Dream Pairs wordmarks in a row and looks
    # like a glitch; round-robin puts a different brand in every adjacent tile.
    out.sort(key=lambda p: (p["brand"], p["title"]))
    buckets = {}
    for p in out:
        buckets.setdefault(p["brand"], []).append(p)
    order = sorted(buckets, key=lambda b: (-len(buckets[b]), b))
    mixed = []
    while any(buckets[b] for b in order):
        for b in order:
            if buckets[b]:
                mixed.append(buckets[b].pop(0))
    out = mixed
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
