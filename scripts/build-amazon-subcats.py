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

# MJ, 28 Dec, changing his own earlier "50": "I want 40 minimum till
# unlimited. Any good deal should be in there." And: "let's say computers
# today, there's 1,000 deals. Why should we only take 40?"
#
# So there is NO ceiling now. 50 was holding back about 6,000 real deals --
# 17,417 Amazon rows sat at 15% off or better while only 11,492 reached a
# shelf, and the difference was this number, not anything Amazon did.
#
# AIM_PER_SHELF is what a healthy shelf should reach, not a cut-off. It only
# reports which shelves are thin, so one that cannot reach it stays visible
# instead of being silently short.
#
# MIN_PER_SHELF stays, and it is not a cap. A band of two products under a
# heading reads as a fault, and an empty shelf is honest. MJ was plain that
# nothing gets padded to reach a number: "we won't fake it." Nothing here
# invents, pads, or pulls in a weaker discount to fill a gap -- a thin shelf
# stays thin.
AIM_PER_SHELF = 40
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


def slugify(text):
    """A subcategory name as it is spelled on disk.

    The same rule the shelves were created with: "Women's Shoes" is the
    directory women-s-shoes, apostrophe and all, not womens-shoes.
    """
    return re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")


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

    # AMAZON'S OWN DEPARTMENT WINS OVER OUR KEYWORD GUESS.
    #
    # 30 Dec. Measured on the live site: 9,456 of 26,115 product slots -- 36%
    # -- sat in a department Amazon does not file them under. Not academic:
    #
    #   auto/body           held CeraVe body lotion, Hempz body mist and a
    #                       Laura Geller makeup brush set, because a car's
    #                       "body" and a "body lotion" share a word
    #   jewelry-watches/ball  held flying orb toys and hacky sacks
    #   pets/bowls-hydration  stayed EMPTY while fourteen of its dog bowls
    #                       sat on baby/bowls
    #
    # A shopper who finds moisturiser under Auto stops believing the rest of
    # the site, and MJ's rule has always been that a shelf with the wrong
    # stock on it is worse than a shelf that says it is empty.
    #
    # The seed carries Amazon's own browse-node department for every product.
    # Where that disagrees with the shelf being filled, Amazon is right and a
    # single shared word is not evidence. The product is not lost: the pass
    # below places it on its own department's shelf instead.
    #
    # Cost, measured before shipping: 9,456 slots move, 601 of 602 shelves
    # stay open, one shelf closes (office-school/supply-organizers, 8 -> 5).
    try:
        seed_dept = {r["asin"]: r.get("category")
                     for r in json.loads((ROOT / "data" / "amazon-asins.json")
                                         .read_text(encoding="utf-8"))["asins"]
                     if r.get("asin") and r.get("category")}
    except (OSError, ValueError, KeyError):
        seed_dept = {}

    out, skipped_generic, thin = {}, [], []
    wrong_dept = 0
    for dept, slug in all_shelves:
        words = words_of(slug)
        if not words:
            skipped_generic.append("%s/%s" % (dept, slug))
            continue
        pats = pattern_for(words)
        hits = []
        for r in live:
            title = r["title"]
            # Amazon filed it elsewhere: a shared word is not enough.
            amz = seed_dept.get(r.get("external_id"))
            if amz and amz != dept:
                wrong_dept += 1
                continue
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
        # Best discount first, and then ALL of them. The break that used to
        # stop at 50 is deliberately gone -- see AIM_PER_SHELF above. Sorting
        # still matters: the shelf renders in this order, and the price engine
        # refreshes the front of each shelf every hour, so the biggest
        # discounts are both seen first and kept freshest.
        hits.sort(key=lambda h: -h[0])
        seen, asins = set(), []
        for _, asin in hits:
            if asin not in seen:
                seen.add(asin)
                asins.append(asin)
        out["%s/%s" % (dept, slug)] = asins

    # WHAT THE TITLE MATCH MISSES, AND WHY THE SEED IS BETTER THERE
    #
    # Matching a shelf by its words in the title is right most of the time and
    # wrong in a particular way: a product can be exactly what the shelf is
    # for and simply not say so. Measured 29 Dec, all of these 50-60% off,
    # in stock, and on no shelf at all:
    #
    #     "Furinno JUST Toolless 3-Tier Side Table"   seeded home/Nightstands
    #     "Clarks Women's Ashland Lane Q Loafer"      seeded shoes/Women's Shoes
    #     "1080P Mini Projector, KHQ 2026"            seeded electronics/Displays
    #     "Tenpoform AI Translation Earbuds"          seeded electronics/Translators
    #
    # A loafer is a women's shoe. The title just never contains the phrase.
    #
    # data/amazon-asins.json already carries a department and subcategory for
    # every product, taken from Amazon's OWN browse nodes when it was seeded.
    # That is a better answer than a keyword guess, not a worse one, so where
    # the keyword pass placed a product nowhere, the seed's own answer is used.
    #
    # This is NOT padding a thin shelf. Nothing is invented and nothing weaker
    # is pulled in to fill a gap: a product only lands here on the shelf
    # Amazon itself put it in, and only if it already passed the discount and
    # stock tests that every other product on the shelf passed.
    placed = {a for asins in out.values() for a in asins}
    by_slug = {}
    for dept, slug in all_shelves:
        by_slug.setdefault((dept, slug), "%s/%s" % (dept, slug))
    seed_rescued = 0
    try:
        seed_rows = json.loads(
            (ROOT / "data" / "amazon-asins.json").read_text(encoding="utf-8"))["asins"]
    except (OSError, ValueError, KeyError):
        seed_rows = []
    seed_shelf = {}
    for row in seed_rows:
        sub = row.get("subcategory")
        if row.get("asin") and row.get("category") and sub:
            seed_shelf[row["asin"]] = (row["category"], slugify(sub))
    for r in live:
        asin = r["external_id"]
        if asin in placed or asin not in seed_shelf:
            continue
        key = seed_shelf[asin]
        if key not in by_slug:
            continue
        out.setdefault(by_slug[key], []).append(asin)
        placed.add(asin)
        seed_rescued += 1

    # The floor applies to this pass too. Rescuing by category can open a
    # shelf the keyword pass had rightly left shut -- the first run of this
    # created 51 shelves under the floor, ten of them holding ONE product.
    # A heading with one thing under it is the thin shelf MIN_PER_SHELF
    # exists to prevent, so a shelf that still falls short is closed again
    # and its products go back to being unplaced rather than padding it out.
    too_thin = [k for k, v in out.items() if len(v) < MIN_PER_SHELF]
    for k in too_thin:
        for a in out[k]:
            placed.discard(a)
        del out[k]
    print("  placed by Amazon's own category : %d that no title matched"
          % seed_rescued)
    if too_thin:
        print("  closed again, still under %d     : %d shelves"
              % (MIN_PER_SHELF, len(too_thin)))

    filled = len(out)
    total = sum(len(v) for v in out.values())
    at_aim = sum(1 for v in out.values() if len(v) >= AIM_PER_SHELF)
    biggest = max((len(v) for v in out.values()), default=0)
    print("  shelves filled          : %d" % filled)
    print("    reaching %d or more    : %d" % (AIM_PER_SHELF, at_aim))
    print("    biggest shelf          : %d" % biggest)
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
        "aimPerShelf": AIM_PER_SHELF,
        "perShelf": None,  # no ceiling -- MJ, 28 Dec
        "shelves": out,
    }, indent=1) + "\n", encoding="utf-8")
    print("  wrote %s" % OUT.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
