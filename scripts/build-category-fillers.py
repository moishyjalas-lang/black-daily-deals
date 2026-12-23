#!/usr/bin/env python3
"""Fill every thin category with the partners we are approved for but have no API for.

THE PROBLEM, MEASURED
---------------------
The category tree has 33 departments and 224 subcategories. Measured on the
live catalogue tonight:

    subcategories with fewer than 10 real products   195 of 224
    eBay picks that carry a subcategory at all         0 of 1,731

All 1,731 eBay picks are filed by department only, so a shopper who walks
down into "TVs & Home Theater" or "Tablets & E-readers" finds nothing. The
deep pages are the ones the category tree was built to create, and they are
the ones that are bare.

THE THREE PARTNERS THIS IS FOR
------------------------------
From data/stores.json, approved for tracking and with no usable product API:

    eBay (Partner Network)   bulk_links   Browse API pending, case 00460345
    Amazon (Associates)      links_only   Creators API needs 10 sales in 30 days
    Banggood                 official_api access pending

MJ: "when we get the API we should get ready, 'cause we have only one sale
away." So the Amazon side is built now and sits empty behind a flag. The day
the Creators API turns on, products land in a slot that already exists on
every page, rather than needing this written from scratch in a hurry.

WHAT THIS REFUSES TO DO
-----------------------
It does not invent products, prices, images or discounts, and it does not
scrape. Each partner gets only what its own terms allow:

  * eBay. We cannot discover listings without the Browse API, and scraping
    their site is against their terms -- an account ban costs more than this
    could ever earn. So this uses the 1,731 listings MJ already collected
    through the authorized bulk-link route, assigns each to a subcategory by
    running its title through the same type brain the catalogue uses, and
    takes the best ten. Where a subcategory has none, it falls back to a
    tracked link into eBay's own search for that subcategory -- a door, not a
    fake product. eBay listings stay in their own band and are never mixed
    into our grid, because co-mingling breaks their terms.

  * Amazon. No image and no price is stored for anything, ever. The
    Associates IP License clause (h) forbids storing images, and a price may
    only be shown when Amazon serves it. So Amazon gets a tracked search link
    now and a products array that stays empty until api_ready goes true.

  * Banggood. A tracked door only, same as eBay's fallback, until access
    lands.

Nothing here may claim a discount. No price on any of it was verified by
anyone, and offer_rules.py already refuses that claim for these methods.
"""
import datetime
import importlib.util
import json
import pathlib
import re
import sys
import urllib.parse
from safe_write import write_json_stable  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "category-fillers.json"
BEST = 10                      # "the best 10", as asked

# JOB 10, 22 Dec: a thin shelf pulls harder on the other stores.
#
# MJ: "Where Amazon is thin on a shelf, the same shelf pulls from CJ, Rakuten
# and eBay. The shopper just sees a full shelf."
#
# Shelves already carried several stores. What nothing did was NOTICE. BEST
# was a flat 10 for every shelf, so a shelf holding 3 of our own products and
# a shelf holding 40 were filled to exactly the same depth -- and the one
# holding 3 is the only one where it matters.
#
# The allowance now scales with the gap to TARGET, and it is deliberately
# ADDITIVE ONLY: max(BEST, ...), never less than the 10 every shelf gets
# today. A shelf that is already healthy is left exactly as it was, so this
# cannot thin out a page that currently looks right. Only the shelves with a
# real gap change, and they only gain.
FILL_TARGET = 30               # the same 30 fetch-amazon-all.py works to
FILL_MAX = 24                  # ceiling on the deepened pull

def fill_allowance(own: int) -> int:
    """How many other-store rows this shelf may pull. Never below BEST."""
    need = max(0, FILL_TARGET - int(own or 0))
    return max(BEST, min(need, FILL_MAX))

EBAY_CAMPAIGN = "5339254662"   # eBay Partner Network, approved
AMAZON_TAG = "everydaybl079-20"


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / (name + ".py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def ebay_search(term):
    """A tracked link into eBay's own search. Their Partner Network allows
       deep links to any eBay page; it is discovery we lack, not permission."""
    q = urllib.parse.urlencode({"_nkw": term})
    return ("https://www.ebay.com/sch/i.html?%s"
            "&mkcid=1&mkrid=711-53200-19255-0&siteid=0&campid=%s"
            "&customid=&toolid=10001&mkevt=1" % (q, EBAY_CAMPAIGN))


def amazon_search(term):
    q = urllib.parse.urlencode({"k": term, "tag": AMAZON_TAG})
    return "https://www.amazon.com/s?%s" % q


def banggood_search(term):
    q = urllib.parse.urlencode({"keyword": term})
    return "https://www.banggood.com/search/%s.html" % urllib.parse.quote(term)


def main():
    ct = load("category_tree")
    pt = load("product_types")

    catalog = json.loads((ROOT / "data" / "catalog.json").read_text())
    # Amazon, name and link only. MJ: "We can put an Amazon without pictures
    # and stuff. We can put the product name." That is exactly what their
    # terms allow us today -- the IP licence forbids storing an image and we
    # may not show a price we did not get from their API. So these are
    # wordmark rows: brand, product name, link out, nothing else.
    try:
        amz = json.loads((ROOT / "data" / "amazon-partners.json").read_text())
    except OSError:
        amz = []
    picks = json.loads((ROOT / "data" / "ebay-picks.json").read_text())

    # THE TWO VOCABULARIES DID NOT MEET. The classifier answers in slugs
    # ("coffee-maker", "bluetooth-speaker") while the tree lists plain
    # phrases ("coffee makers", "bluetooth speakers"). Comparing them raw
    # placed 43 picks out of 1,731. Folding punctuation and plurals on both
    # sides places 447. The fold is deliberately dull -- it does not guess
    # synonyms, it only stops "speaker" and "speakers" being two things.
    def fold(t):
        s = re.sub(r"[^a-z0-9]+", "-", str(t).lower()).strip("-")
        out = []
        for w in s.split("-"):
            if len(w) > 3 and w.endswith("ies"):
                w = w[:-3] + "y"
            elif len(w) > 3 and w.endswith("es") and not w.endswith("ses"):
                w = w[:-2]
            elif len(w) > 3 and w.endswith("s"):
                w = w[:-1]
            out.append(w)
        return "-".join(out)

    owner = {}
    for dept in ct.TREE:
        for sub in dept.get("subcategories", []):
            for t in sub.get("types", []):
                owner.setdefault(fold(t), (dept["slug"], sub["name"]))

    # second pass: the subcategory's own name, matched inside the department
    by_name = {}
    for dept in ct.TREE:
        for sub in dept.get("subcategories", []):
            words = [w for w in re.split(r"[^a-z0-9]+", sub["name"].lower())
                     if len(w) > 3 and w not in ("other", "more", "accessories")]
            if words:
                by_name.setdefault(dept["slug"], []).append((words, sub["name"]))

    # how much real stock each subcategory already has
    stock = {}
    for p in catalog:
        key = (p.get("category"), p.get("subcategory") or "")
        stock[key] = stock.get(key, 0) + 1

    # Assign every eBay pick to a subcategory by running its title through the
    # same classifier the catalogue uses. A pick that will not place stays at
    # department level rather than being guessed into a shelf.
    by_sub, placed, by_type, by_word, by_said = {}, 0, 0, 0, 0
    for p in picks:
        dept = p.get("category")
        title = (p.get("title") or "").lower()
        key = None
        # The pick may already carry a subcategory, written by
        # place-picks-subcategories.py from rules whose every name was checked
        # against the tree. That is a better answer than re-deriving one here,
        # and it was being thrown away: this builder classified from scratch
        # and ignored the field, so a shelf could hold placed stock and still
        # show an empty band.
        said = p.get("subcategory")
        if said:
            key = (dept, said)
            by_said += 1
        got = pt.classify_type(p.get("title") or "", department=dept) if key is None else None
        if got and got.get("type"):
            hit = owner.get(fold(got["type"]))
            if hit and hit[0] == dept:
                key = (dept, hit[1]); by_type += 1
        if key is None:
            # the title says the shelf's own name, in its own department
            for words, name in by_name.get(dept, []):
                if all(w in title for w in words):
                    key = (dept, name); by_word += 1
                    break
        if key:
            by_sub.setdefault(key, []).append(p)
            placed += 1

    out, filled, doors = {}, 0, 0
    for dept in ct.TREE:
        if dept.get("hidden"):
            continue
        for sub in dept.get("subcategories", []):
            key = (dept["slug"], sub["name"])
            term = "%s %s" % (sub["name"], dept["name"]) if len(sub["name"]) < 14 else sub["name"]
            mine = by_sub.get(key, [])
            # How thin is this shelf? That decides how hard it pulls on the
            # other stores (job 10). Counted before anything is trimmed.
            allow = fill_allowance(stock.get(key, 0))
            # best first: a listing we have a price for beats one we do not,
            # and nothing here is allowed to claim a discount either way
            mine = sorted(mine, key=lambda x: (x.get("price") is None, x.get("title") or ""))[:allow]
            if mine:
                filled += 1
            else:
                doors += 1
            # Amazon rows for this shelf, by subcategory then department.
            a_rows = [a for a in amz
                      if a.get("category") == dept["slug"]
                      and (a.get("subcategory") or "") == sub["name"]]
            if not a_rows:
                a_rows = [a for a in amz if a.get("category") == dept["slug"]]
            a_rows = [{"title": a.get("title") or a.get("name"),
                       "brand": a.get("brand"),
                       "url": a.get("affiliate_url") or a.get("url")}
                      for a in a_rows if (a.get("title") or a.get("name"))
                      and (a.get("affiliate_url") or a.get("url"))][:allow]

            out["%s|%s" % key] = {
                "department": dept["name"],
                "subcategory": sub["name"],
                "own_products": stock.get(key, 0),
                "ebay": {
                    "listings": [
                        {"id": p.get("id"), "title": p.get("title"), "price": p.get("price"),
                         "img": p.get("img"), "url": p.get("url"), "checked": p.get("checked")}
                        for p in mine
                    ],
                    "browse": ebay_search(term),
                    "note": "Collected through eBay's bulk-link tool. No discount is "
                            "claimed: no price here was verified by us.",
                },
                "amazon": {
                    "products": a_rows,      # name and link only, by their terms
                    "api_ready": False,
                    "browse": amazon_search(term),
                    "note": "Name and link only. Amazon's IP licence forbids storing "
                            "their images, and a price may only be shown when their "
                            "API serves it. Photos and prices appear here the day the "
                            "Creators API is granted.",
                },
                "banggood": {
                    "products": [],
                    "api_ready": False,
                    "browse": banggood_search(term),
                },
            }

    payload = {
        "generated": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
        # Was a flat BEST, which stopped being true with job 10: the pull is
        # now per shelf, deeper where the shelf is thin. Recording the old
        # single number would have been a quietly wrong field in a data file,
        # which is worse than no field.
        "best_per_category": BEST,          # the floor every shelf still gets
        "fill_allowance": {
            "floor": BEST,
            "ceiling": FILL_MAX,
            "target": FILL_TARGET,
            "note": "A shelf pulls max(floor, min(target - own_products, "
                    "ceiling)) rows from the other stores, so a thin shelf "
                    "pulls harder and a healthy one is untouched.",
        },
        "partners": {
            "ebay": {"state": "bulk_links", "api": "pending (case 00460345)",
                     "may_claim_discount": False},
            "amazon": {"state": "links_only",
                       "api": "Creators API pending -- 10 qualifying sales in 30 days",
                       "stores_images": False, "stores_prices": False},
            "banggood": {"state": "links_only", "api": "access pending"},
        },
        "categories": out,
    }
    # write_json_stable: this is rebuilt on every run and the only thing
    # that changed between most runs was its timestamp, which made it a
    # rebase conflict waiting for two jobs to overlap. See the note in
    # scripts/safe_write.py -- that is what killed the Rakuten run on
    # 22 Dec, on a field nothing reads.
    write_json_stable(OUT, payload)

    print("category fillers: %d subcategories" % len(out))
    print("  eBay listings placed into a subcategory: %d of %d picks"
          " (%d by type, %d by shelf name)" % (placed, len(picks), by_type, by_word))
    print("  subcategories with real eBay listings:   %d" % filled)
    print("  subcategories with a tracked door only:  %d" % doors)
    amz_shelves = sum(1 for v in out.values() if v["amazon"]["products"])
    print("  shelves carrying Amazon names (no image, no price): %d" % amz_shelves)
    print("  Banggood: doors only, waiting on access")
    return 0


if __name__ == "__main__":
    sys.exit(main())
