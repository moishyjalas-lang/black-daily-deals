#!/usr/bin/env python3
"""Give Amazon's stock a route onto the SUBCATEGORY shelves.

THE GAP, MEASURED 24 Dec 2026
-----------------------------
The site has 414 subcategory shelves. 79 of them have stock. 326 are empty,
and 50 more carry fewer than 25 items, which is below the bar the hub builder
needs before it will let Google index a page. So most of MJ's shelves are
pages nobody can find, holding nothing.

They are not empty because we have nothing. Amazon has 21,645 products in
stock right now, 13,389 of them at 15% off or better. Nothing connected the
two halves -- exactly the same gap build-amazon-types.py closed for the
/type/ pages on 20 Dec, and this is that script's sibling, pointed at
subcategories instead of product types.

MJ, 24 Dec: "why don't you ask the Amazon thing to pull from it as well?"
and "I want at least 50, with the 50 with the best deals in that side."

WHY THIS WRITES ASINS AND NOTHING ELSE
--------------------------------------
Amazon's Operating Agreement 2(h): titles, prices and images may be cached
for 24 hours, ASINs indefinitely. This repository IS the live website root,
so anything written here is published and kept. Titles are read in memory to
decide which shelf a product belongs on, and then thrown away. Only ASINs
reach the file. The browser fetches the title and price live.

HOW A PRODUCT IS PUT ON A SHELF
-------------------------------
From the shelf's own slug, and nothing else. "bluetooth-headsets" becomes a
requirement that the title contain "bluetooth" AND "headset", each on a word
boundary with optional plural. Word boundaries matter: a substring search for
"ring" matches springs, strings and earrings, which is how an earlier job put
1,277 products on a 173-product shelf.

Requiring EVERY word is deliberately strict. It means a shelf fills with
things that really belong on it, and a shelf that cannot be filled honestly
stays empty rather than being padded with near-misses. MJ's standing rule: a
shelf with the wrong stock on it is worse than a shelf that says it is empty.

Slugs too vague to match on are skipped outright -- see GENERIC.
"""
import json
import os
import pathlib
import re
import sys
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from deal_score import has_ended                              # noqa: E402

OUT = ROOT / "data" / "amazon-subcats.json"
BASE_REST = "https://ncdmhmgkurfphdrjvhin.supabase.co/rest/v1"
REST_KEY = os.environ.get(
    "SUPABASE_PUBLISHABLE_KEY",
    "sb_publishable_JlZwPcWeKy6vgN8LH8jSFw_zXZUx_2j")
PAGE = 1000

# MJ asked for 50. Below MIN a shelf is left alone: a band of two products
# under a heading reads as a fault, and an empty shelf is honest.
TARGET_PER_SHELF = 50
MIN_PER_SHELF = 6
# Only deals. A full-price listing on a deal site is not a deal.
MIN_DISCOUNT = 15

# Slugs that carry no meaning on their own. Matching on these would drag in
# anything at all, which is how a shelf ends up full of the wrong stock.
GENERIC = {
    "other", "misc", "miscellaneous", "accessories", "more", "all", "general",
    "supplies", "essentials", "parts", "sets", "kits", "items", "products",
    "gifts", "deals", "new", "best", "top", "sale", "clearance", "featured",
}

# Words that are noise inside a slug: they never help identify a product and
# their presence would make the all-words rule impossible to satisfy.
STOP = {"and", "or", "for", "the", "with", "a", "an", "of", "in", "to", "s"}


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


def shelves():
    """Every subcategory shelf on disk, as (dept, slug).

    Read from the filesystem rather than from a list in code, so a shelf MJ
    adds tomorrow is picked up without anyone remembering to edit this file.
    """
    out = []
    for dept_dir in sorted((ROOT / "deals").glob("*/")):
        if not dept_dir.is_dir():
            continue
        dept = dept_dir.name
        for sub_dir in sorted(dept_dir.glob("*/")):
            if sub_dir.is_dir() and (sub_dir / "index.html").exists():
                out.append((dept, sub_dir.name))
    return out


def words_of(slug):
    """The meaningful words in a slug, or [] if there are none."""
    raw = [w for w in re.split(r"[-_]+", slug.lower()) if w]
    if not raw or any(w in GENERIC for w in raw):
        return []
    words = [w for w in raw if w not in STOP and len(w) >= 3]
    return words


def pattern_for(words):
    """All words must appear, each on a word boundary, plural tolerated.

    Returns a list of compiled patterns; a title must satisfy every one.
    'headsets' also matches 'headset', and 'headset' also matches 'headsets',
    because a feed writes either.
    """
    pats = []
    for w in words:
        stem = w[:-1] if w.endswith("s") and len(w) > 3 else w
        pats.append(re.compile(r"\b%ss?\b" % re.escape(stem), re.I))
    return pats


def main():
    try:
        rows = get_all("/live_prices_fresh?store=eq.Amazon"
                       "&select=external_id,title,price,discount,in_stock,deal_ends")
    except (urllib.error.URLError, urllib.error.HTTPError, OSError) as e:
        print("  could not reach the price feed: %s" % e)
        print("  leaving data/amazon-subcats.json as it is")
        return 0

    live = [r for r in rows
            if not has_ended(r) and r.get("in_stock")
            and (r.get("title") or "").strip()
            and (r.get("external_id") or "").strip()]
    try:
        live = [r for r in live if float(r.get("discount") or 0) >= MIN_DISCOUNT]
    except (TypeError, ValueError):
        pass
    print("  Amazon rows read        : %d" % len(rows))
    print("  in stock and %d%%+ off   : %d" % (MIN_DISCOUNT, len(live)))

    all_shelves = shelves()
    print("  subcategory shelves     : %d" % len(all_shelves))

    out, skipped_generic, thin = {}, [], []
    for dept, slug in all_shelves:
        words = words_of(slug)
        if not words:
            skipped_generic.append("%s/%s" % (dept, slug))
            continue
        pats = pattern_for(words)
        hits = []
        for r in live:
            title = r["title"]
            if all(p.search(title) for p in pats):
                try:
                    d = float(r.get("discount") or 0)
                except (TypeError, ValueError):
                    d = 0.0
                hits.append((d, r["external_id"]))
        if len(hits) < MIN_PER_SHELF:
            if hits:
                thin.append("%s/%s (%d)" % (dept, slug, len(hits)))
            continue
        # MJ: "the 50 with the best deals in that side."
        hits.sort(key=lambda h: -h[0])
        seen, asins = set(), []
        for _, asin in hits:
            if asin not in seen:
                seen.add(asin)
                asins.append(asin)
            if len(asins) >= TARGET_PER_SHELF:
                break
        out["%s/%s" % (dept, slug)] = asins

    filled = len(out)
    total = sum(len(v) for v in out.values())
    full50 = sum(1 for v in out.values() if len(v) >= TARGET_PER_SHELF)
    print("  shelves filled          : %d" % filled)
    print("    of those, a full 50   : %d" % full50)
    print("  product slots           : %d" % total)
    print("  skipped, slug too vague : %d" % len(skipped_generic))
    print("  too few to be worth it  : %d" % len(thin))

    if not out:
        print("  nothing matched, so the file is left as it is")
        return 1

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({
        "built": __import__("datetime").datetime.now(
            __import__("datetime").timezone.utc).isoformat(timespec="seconds"),
        "note": "ASINs only. Amazon Operating Agreement 2(h) allows titles, "
                "prices and images to be cached for 24 hours and ASINs "
                "indefinitely; this repository is the live site and is kept, "
                "so no title or price is written here. The browser fetches "
                "those live.",
        "minDiscount": MIN_DISCOUNT,
        "perShelf": TARGET_PER_SHELF,
        "shelves": out,
    }, indent=1) + "\n", encoding="utf-8")
    print("  wrote %s" % OUT.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
