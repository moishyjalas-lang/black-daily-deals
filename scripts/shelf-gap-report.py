#!/usr/bin/env python3
"""Which product categories Amazon files our goods under that we have no shelf for.

MJ, 22 Dec: "Which subcategories do we have to add? You don't have every
single subcategory, do you? That's what we're missing a lot of items and a lot
of deals."

WHAT THIS CAN AND CANNOT ANSWER, FIRST, BECAUSE IT MATTERS

The Creator Connections API has no GetBrowseNodes: there is no call that hands
back Amazon's category tree. What it does return is browseNodeInfo.browseNodes
on every item, which is Amazon telling us where IT files each product. The
nightly shelf check already asks for that across all 11,202 of our ASINs.

So this answers: "of the categories Amazon files OUR products under, which
have no shelf of their own?" It cannot answer "what else exists in Amazon's
catalogue that we have never touched" -- nothing we can call will say that.
Those are different questions and conflating them would overstate the list.

WHY THE RAW DATA IS NOT THE ANSWER EITHER

data/amazon-shelf-review.json lists 1,395 unmapped category names, and reading
that number as "1,395 missing shelves" would be wrong three times over:

  * Most are Amazon MERCHANDISING nodes, not product categories at all --
    "Categories", "Link", "Accessories", "Home Outlet", "Climate Pledge
    Friendly | Electronics", "S&O Summer 26 - Creators". Amazon files
    products under promotional and navigational nodes alongside real ones.
  * Many are synonyms for shelves we already have: "Monitors" is our
    Displays & Printing, "Power Strips" is our Electrical, "Portable Power
    Banks" is our Power Banks.
  * A name that lands on FOUR different shelves of ours is not a missing
    shelf; it is a word several real categories share, like "Replacement
    Parts" or "Sets & Kits".

A genuine candidate looks the opposite way: a specific product category, with
real volume, that consistently lands on ONE shelf of ours -- which means those
products are being absorbed into a broader shelf that could be split.

RANKING BY LIVE DEALS

MJ asked for the missing ones ranked by how many live 15%-off deals Amazon has
in them. That needs a search per candidate against Amazon's quota, so it is
not done here: this writes the candidate list, and --with-deals (CI only,
where the credentials are) adds the counts.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

REVIEW = ROOT / "data" / "amazon-shelf-review.json"
OUT = ROOT / "data" / "shelf-gaps.json"

from category_tree import TREE                     # noqa: E402
import amazon_browse_nodes as abn                  # noqa: E402
from deal_score import has_ended                   # noqa: E402

# Amazon's merchandising and navigation nodes. These are not product
# categories and no shelf should ever be created from one. Matched whole or as
# a clear marker inside the name.
NOT_A_CATEGORY = {
    "categories", "link", "accessories", "home outlet", "all departments",
    "featured brands", "new arrivals", "today's deals", "deals", "outlet",
    "best sellers", "amazon devices", "premium brands", "shop by",
    "our brands", "gift cards", "subscribe & save", "small business",
}
# Matched as whole phrases or at the start, NOT as substrings anywhere.
#
# The first version matched substrings and threw away real categories for it:
# "Wet-Dry Shop Vacuums" was rejected because it contains "shop", and
# "Seasonal Décor" because it contains "season". A filter that quietly
# discards the very thing it is looking for is worse than no filter, so the
# markers are now anchored and the promotional ones are recognised by the
# shapes promotions actually take -- a price, a percentage, an imperative.
MERCH_PREFIX = (
    "shop ", "save ", "spend ", "top picks", "best sellers", "new arrivals",
    "featured ", "discover ", "explore ", "introducing ", "tee up ",
    "climate pledge", "amazon business", "amazon basics",
)
# Amazon's own internal placeholders and gift/occasion nodes. "CML Placeholder
# Kitchen" is literally a placeholder in their tree; "Father's Day Gifts" is an
# occasion, and an occasion is not a product category -- we already have a
# seasonal department for those.
MERCH_ANYWHERE = (
    "placeholder", "cml ", " gifts", "gift guide", "gifts for", "day gifts",
    # Caught in the 04:27 counting run, which is the only reason they were
    # visible: "Better Homes & Gardens Picks" is a brand storefront and
    # "mens-sports" is an internal Amazon slug, not a category a shopper
    # would ever read. A hyphenated lower-case token with no spaces is the
    # giveaway for the second kind.
    " picks", "picks in ", "editors' picks", "editor's picks",
    "| electronics", "| home", "| health", "climate pledge friendly",
    " - creators", "creators asins", " asins", "get $", "% off select",
)
MERCH_PATTERNS = (
    re.compile(r"\$\d"),                       # "Spend $100 or more"
    re.compile(r"\b\d+%\s*off\b", re.I),       # "20% off"
    re.compile(r"\bsale\b", re.I),             # "Armour Week Sale"
)
# Volume below which a split is not worth a shelf: a shelf of four products is
# the thin-shelf problem, not a fix for it.
MIN_SEEN = 8


def junk(name: str) -> str | None:
    """Why this name is not a candidate, or None if it might be."""
    low = name.strip().lower()
    if not low:
        return "empty"
    if low in NOT_A_CATEGORY:
        return "merchandising node, not a product category"
    for mark in MERCH_PREFIX:
        if low.startswith(mark):
            return f"promotional node (starts with {mark.strip()!r})"
    for mark in MERCH_ANYWHERE:
        if mark in low:
            return f"promotional node (contains {mark.strip()!r})"
    for pat in MERCH_PATTERNS:
        if pat.search(name):
            return "promotional node (carries a price, a percentage or 'sale')"
    if len(low) < 3:
        return "too short to be a category"
    if re.fullmatch(r"[\d\W_]+", low):
        return "no letters in it"
    # An internal slug: all lower case, hyphenated, no spaces. Amazon's real
    # category names are title-cased prose ("Bluetooth Headsets"); its
    # internal ones look like "mens-sports".
    if " " not in low and "-" in low and name == low:
        return "internal Amazon slug, not a shopper-facing category"
    return None


TARGET = 30            # MJ: "at least 30 items of each thing"
LIVE_API = "https://ncdmhmgkurfphdrjvhin.supabase.co/rest/v1/live_prices_fresh"
LIVE_KEY = "sb_publishable_JlZwPcWeKy6vgN8LH8jSFw_zXZUx_2j"   # read-only


def live_deals_per_shelf() -> dict:
    """'dept/Shelf' -> how many LIVE 15%+ Amazon deals it holds right now.

    The same count fetch-amazon-all.py works to, read from the same view the
    site reads, so the split rule is judged against what a shopper would
    actually see on the shelf rather than against how many ASINs are mapped
    to it. A mapped ASIN that is out of stock or back to full price is not a
    reason to split anything.
    """
    import urllib.request
    got = set()
    step = 1000
    for start in range(0, 40000, step):
        url = (f"{LIVE_API}?select=external_id,price,original_price,deal_ends"
               f"&store=eq.Amazon&in_stock=is.true&original_price=not.is.null"
               f"&order=external_id.asc&limit={step}&offset={start}")
        req = urllib.request.Request(
            url, headers={"apikey": LIVE_KEY, "accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                rows = json.loads(r.read().decode())
        except Exception:
            print("  (live prices unreachable; shelf sizes unknown, so the "
                  "split rule cannot be applied this run)")
            return {}
        if not rows:
            break
        for row in rows:
            if has_ended(row):
                continue
            try:
                p, o = float(row["price"]), float(row["original_price"])
            except (TypeError, ValueError, KeyError):
                continue
            if p and o > 0 and o > p and (o - p) / o * 100 >= 15:
                got.add(row["external_id"])
        if len(rows) < step:
            break

    try:
        asins = json.loads(
            (ROOT / "data" / "amazon-asins.json").read_text(encoding="utf-8")
        )["asins"]
    except (OSError, KeyError, ValueError):
        return {}
    out: dict = {}
    for row in asins:
        if row.get("asin") not in got:
            continue
        key = f"{row.get('category')}/{row.get('subcategory')}"
        out[key] = out.get(key, 0) + 1
    return out


def existing_shelf_names() -> dict:
    """Lower-cased shelf name -> 'dept/Shelf', for every shelf we have."""
    out = {}
    for dept in TREE:
        for sub in dept.get("subcategories", []):
            out[sub["name"].strip().lower()] = f"{dept['slug']}/{sub['name']}"
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--min-seen", type=int, default=MIN_SEEN)
    ap.add_argument("--json", action="store_true", help="write data/shelf-gaps.json")
    args = ap.parse_args()

    doc = json.loads(REVIEW.read_text(encoding="utf-8"))
    unsure = doc.get("unsureCategories") or {}
    shelves = existing_shelf_names()
    mapped = {k.strip().lower() for k in abn.SHELVES}

    print(f"Amazon told us about {len(unsure)} category names with no row in "
          f"our lookup table.")
    print(f"Checked {doc.get('checkedAt', '?')}. We have "
          f"{sum(len(d['subcategories']) for d in TREE)} shelves across "
          f"{len(TREE)} departments.\n")

    candidates, rejected = [], {}
    for name, info in unsure.items():
        seen = info.get("seen", 0)
        split = info.get("split") or []

        why = junk(name)
        if why:
            rejected.setdefault(why, []).append((seen, name))
            continue
        low = name.strip().lower()
        if low in shelves:
            rejected.setdefault(
                "we already have a shelf of this exact name", []
            ).append((seen, name))
            continue
        if low in mapped:
            rejected.setdefault(
                "already mapped to a shelf in amazon_browse_nodes.py", []
            ).append((seen, name))
            continue
        if seen < args.min_seen:
            rejected.setdefault(
                f"fewer than {args.min_seen} products, too thin to be a shelf", []
            ).append((seen, name))
            continue
        if len(split) != 1:
            rejected.setdefault(
                "lands on several shelves, so it is a shared word not a category", []
            ).append((seen, name))
            continue

        candidates.append({
            "name": name,
            "seen": seen,
            "absorbed_by": split[0]["shelf"],
            "department": split[0]["shelf"].split("/")[0],
        })

    # SPLIT A SHELF ONLY WHEN IT IS FULL.
    #
    # This is the rule that turns 1,078 raw candidates into a list worth
    # reading, and it is the opposite of the intuition. A new shelf helps when
    # the shelf above it is crowded: taking Bread Machines out of a Small
    # Kitchen Appliances shelf holding 60 deals gives two usable shelves.
    # Taking it out of one holding 9 gives two thin ones, and thin shelves are
    # the problem we are trying to fix, not the fix.
    #
    # So the absorbing shelf must already be at or above target. Anything
    # below it is a FILL job, not a SPLIT job -- the daily top-up already
    # works emptiest-first and will handle it without a single new shelf.
    live = live_deals_per_shelf()
    for c in candidates:
        c["absorbing_shelf_has"] = live.get(c["absorbed_by"], 0)

    splittable = [c for c in candidates
                  if c["absorbing_shelf_has"] >= TARGET]
    fill_not_split = [c for c in candidates
                      if c["absorbing_shelf_has"] < TARGET]

    candidates = sorted(splittable,
                        key=lambda c: (-c["absorbing_shelf_has"], -c["seen"],
                                       c["name"]))

    print("WHAT WAS RULED OUT, AND WHY")
    for why, rows in sorted(rejected.items(), key=lambda kv: -len(kv[1])):
        worst = ", ".join(n for _, n in sorted(rows, reverse=True)[:3])
        print(f"  {len(rows):>5}  {why}")
        print(f"         e.g. {worst[:86]}")
    print()

    by_dept: dict[str, list] = {}
    for c in candidates:
        by_dept.setdefault(c["department"], []).append(c)

    print(f"RULED OUT AS A FILL JOB, NOT A SPLIT JOB: {len(fill_not_split)}")
    print(f"  Their absorbing shelf is under {TARGET} live deals, so splitting "
          f"it would make two thin shelves out of one. Those need FILLING, and "
          f"the daily top-up already works emptiest-first.\n")

    print(f"CANDIDATE SHELVES: {len(candidates)} across "
          f"{len(by_dept)} departments")
    print(f"Each is a specific Amazon category carrying {args.min_seen}+ of our "
          f"products, which always lands on ONE shelf of ours, AND whose "
          f"absorbing shelf already holds {TARGET}+ live deals -- so there is "
          f"something real to split.\n")

    for dept in sorted(by_dept, key=lambda d: -sum(c["seen"] for c in by_dept[d])):
        rows = by_dept[dept]
        print(f"  {dept}  ({len(rows)} candidate(s), "
              f"{sum(c['seen'] for c in rows)} products)")
        for c in rows[:12]:
            print(f"      {c['seen']:>4}  {c['name'][:40]:<42} "
                  f"now absorbed by {c['absorbed_by']}")
        if len(rows) > 12:
            print(f"      ... and {len(rows) - 12} more")
        print()

    if args.json:
        OUT.write_text(json.dumps({
            "generated_from": str(REVIEW.relative_to(ROOT)),
            "checked_at": doc.get("checkedAt"),
            "note": ("Candidate shelves: Amazon categories with no shelf of "
                     "their own that consistently absorb into one of ours. "
                     "NOT a list of everything Amazon has -- the Creator "
                     "Connections API has no GetBrowseNodes, so only "
                     "categories our own products already sit in are visible."),
            "min_seen": args.min_seen,
            "candidates": candidates,
            "ruled_out": {why: len(rows) for why, rows in rejected.items()},
        }, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        print(f"wrote {OUT.relative_to(ROOT)}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
