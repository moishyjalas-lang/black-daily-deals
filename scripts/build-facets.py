#!/usr/bin/env python3
"""Filters for fragrance, pulled out of the one place the facts actually are.

No feed we carry sends scent, gender, bottle size or concentration as fields.
They are all sitting in the product title, because that is how perfume is
named: "Acqua Di Gio Cologne for Men by Giorgio Armani Eau De Toilette Spray
3.4 oz". A shopper wants exactly those four things and we have all four.

MEASURED FIRST, on the live 1,448 fragrances:

    size          1,435 of 1,448   99%
    type (edt/edp/cologne/...)  1,286   89%
    gender          1,112          77%
    brand             693 distinct brands

WHAT THIS REFUSES TO DO

It does not guess. A bottle whose title does not say who it is for gets no
gender, and the filter counts say so: "For her 589" is 589 products we can
prove, not 589 we hope. 336 bottles say nothing about gender and they stay
visible until somebody actually picks a gender filter.

It does not invent a scent family either. Fresh, woody, oriental and floral
are the facets a perfume shopper most wants, and almost no title carries
them. Reading them off a brand name would be a guess dressed as data, and
guessing is the thing this site does not do. When a merchant sends notes, or
when there is a licensed source, that facet can exist. Not before.
"""
import json
import pathlib
import re
import sys
from collections import Counter

ROOT = pathlib.Path(__file__).resolve().parent.parent
# Every file the search page loads. Fragrance does not live in one place:
# the Rakuten catalogue holds the FragranceNet bottles, and 25 more arrive
# with the Amazon partner picks. Reading only the catalogue left those 25
# with no filter rows, so on a browser that could not load the big
# catalogue the panel offered nothing at all. Parsing a title for gender
# and bottle size is a product attribute, not price tracking, so the
# Amazon rule that keeps those products out of the price badges does not
# apply here.
SOURCES = ["catalog.json", "deals.json", "amazon-partners.json"]
OUT = ROOT / "data" / "facets.json"

# Order matters: the longest, most specific wording is tested first, so
# "eau de toilette" is never read as "toilette" or a bare "eau de parfum"
# swallowed by "parfum".
TYPES = [
    ("eau de parfum", "Eau de Parfum"), ("eau de toilette", "Eau de Toilette"),
    ("eau de cologne", "Eau de Cologne"), ("eau fraiche", "Eau Fraiche"),
    ("body spray", "Body Spray"), ("body mist", "Body Mist"),
    ("hair mist", "Hair Mist"), ("aftershave", "Aftershave"),
    ("edp", "Eau de Parfum"), ("edt", "Eau de Toilette"),
    ("parfum", "Parfum"), ("cologne", "Cologne"), ("perfume", "Perfume"),
]

# Bottle size, in ounces. Buckets are the ones a shopper shops by: a sample
# to try, a handbag size, the standard bottle, and the big one.
def size_bucket(oz):
    if oz is None:
        return None
    if oz < 0.5:
        return "Sample & travel"
    if oz < 1.7:
        return "Small (under 1.7 oz)"
    if oz < 3.4:
        return "Medium (1.7 to 3.3 oz)"
    return "Large (3.4 oz and up)"


def gender_of(low):
    if re.search(r"\bunisex\b", low):
        return "Unisex"
    for pat in (r"\bfor women\b", r"\bwomen'?s\b", r"\bfor her\b"):
        if re.search(pat, low):
            return "For her"
    for pat in (r"\bfor men\b", r"\bmen'?s\b", r"\bfor him\b"):
        if re.search(pat, low):
            return "For him"
    return None


def type_of(low):
    for needle, label in TYPES:
        if re.search(r"(?<![a-z])" + re.escape(needle) + r"(?![a-z])", low):
            return label
    return None


def size_of(low):
    best = None
    for num, unit in re.findall(r"(\d+(?:\.\d+)?)\s*(oz|ml)\b", low):
        val = float(num)
        oz = val / 29.5735 if unit == "ml" else val
        # Titles often carry a set ("3.4 oz and 0.5 oz"); the bottle a
        # shopper is buying is the biggest one named.
        if best is None or oz > best:
            best = oz
    return round(best, 2) if best else None


def main():
    # SKINCARE gets its own facet: product type, taken from the stamped
    # ptype_name that the catalogue already carries. Measured: 340 of 340
    # skincare products have one, so this filter can answer for every item
    # on the shelf. Codex also asked for skin type and concern; measured
    # against the live titles those reach 10% and 19%, which means nine in
    # ten products could not answer the question. A filter that silent-fails
    # for most of the shelf tells a shopper we do not stock something we do.
    # They are left out until a feed supplies them, not out of principle.
    rows, seen = [], set()
    for name in SOURCES:
        f = ROOT / "data" / name
        if not f.exists():
            continue
        for p in json.loads(f.read_text(encoding="utf-8")):
            if (p.get("subcategory") or "") != "Fragrance":
                continue
            if p.get("id") in seen:
                continue
            seen.add(p.get("id"))
            rows.append(p)

    facets, counts = {}, {"gender": Counter(), "type": Counter(),
                          "size": Counter(), "brand": Counter()}
    for p in rows:
        low = (p.get("title") or "").lower()
        g = gender_of(low)
        t = type_of(low)
        oz = size_of(low)
        b = (p.get("brand") or "").strip() or None
        bucket = size_bucket(oz)
        facets[p["id"]] = {k: v for k, v in
                           (("g", g), ("t", t), ("s", bucket), ("b", b),
                            ("oz", oz)) if v is not None}
        for key, val in (("gender", g), ("type", t), ("size", bucket),
                         ("brand", b)):
            if val:
                counts[key][val] += 1

    # Only brands with enough stock to be worth a chip. One product behind a
    # filter is a dead end dressed as a choice.
    brands = [b for b, n in counts["brand"].most_common() if n >= 4]

    # --- skincare ---------------------------------------------------
    skin, skin_types = [], Counter()
    for name in SOURCES:
        f = ROOT / "data" / name
        if not f.exists():
            continue
        for p in json.loads(f.read_text(encoding="utf-8")):
            if (p.get("subcategory") or "") != "Skincare":
                continue
            if p.get("id") in seen:
                continue
            seen.add(p.get("id"))
            t = (p.get("ptype_name") or "").strip()
            if t:
                skin_types[t] += 1
                facets[p["id"]] = {"pt": t}
            skin.append(p)

    out = {
        "note": "Fragrance filters read out of product titles. Nothing is "
                "guessed: a bottle whose title does not say is left blank "
                "and stays visible until that filter is used. Scent family "
                "is deliberately absent -- see the file header.",
        "scope": {"category": "beauty", "subcategory": "Fragrance"},
        "total": len(rows),
        "facets": [
            {"key": "g", "name": "Who it's for",
             "values": [{"v": v, "n": n} for v, n in counts["gender"].most_common()]},
            {"key": "t", "name": "Type",
             "values": [{"v": v, "n": n} for v, n in counts["type"].most_common()]},
            {"key": "s", "name": "Bottle size",
             "values": [{"v": v, "n": counts["size"][v]}
                        for v in ("Sample & travel", "Small (under 1.7 oz)",
                                  "Medium (1.7 to 3.3 oz)",
                                  "Large (3.4 oz and up)")
                        if counts["size"][v]]},
            {"key": "b", "name": "Brand",
             "values": [{"v": b, "n": counts["brand"][b]} for b in brands]},
        ],
        "skincare": {
            "subcategory": "Skincare",
            "total": len(skin),
            "facets": [{"key": "pt", "name": "Product type",
                        "values": [{"v": v, "n": n}
                                   for v, n in skin_types.most_common()
                                   if n >= 2]}],
            "left_out": {
                "skin type": "10% of products say one",
                "concern": "19% of products say one",
            },
        },
        "products": facets,
    }
    OUT.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")

    known = lambda k: sum(1 for v in facets.values() if k in v)
    print("fragrance filters: %d products" % len(rows))
    for key, label in (("g", "who it's for"), ("t", "type"),
                       ("s", "bottle size"), ("b", "brand")):
        n = known(key)
        print("  %-14s %5d of %d  (%d%%)"
              % (label, n, len(rows), round(100.0 * n / max(len(rows), 1))))
    print("  brand chips with 4+ products: %d of %d brands"
          % (len(brands), len(counts["brand"])))
    print("skincare: %d products, product type known for %d (%d%%), %d types"
          % (len(skin), sum(skin_types.values()),
             round(100.0 * sum(skin_types.values()) / max(len(skin), 1)),
             len(skin_types)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
