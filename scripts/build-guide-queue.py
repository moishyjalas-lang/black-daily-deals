#!/usr/bin/env python3
"""Rank which type pages most deserve a written guide, and say which are next.

WHY A QUEUE AND NOT A GENERATOR
-------------------------------
MJ asked for "a system of making a handful of them." The obvious system --
generate a guide for all 111 types at once -- is the one thing that can cost
us the pages we already have. Google's spam policies name mass-produced pages
made mainly to rank as "scaled content abuse", and the action is taken at site
level, not page level. We already had one Search Console email this month and
MJ said plainly: not again.

So this script does NOT write guides. It decides the ORDER. The writing stays
by hand, a few at a time, and each guide has to be worth reading on its own.

WHAT IT RANKS ON
----------------
A guide earns its place when there is real stock behind it, the deals are
genuinely good, and a shopper has a decision to make. The score is:

    live deals in stock  x  how deep the discounts run

because a page with 60 real deals at 40% off is worth writing about and a page
scraping eight is not, however interesting the category.

It reads live deals from deals_live at run time and writes NO Amazon title,
price or image to disk -- only our own slugs and counts. Operating Agreement
2(h) allows ASINs to be kept indefinitely and nothing else, and this
repository is the live site.

OUTPUT
------
data/guide-queue.json -- the ranked list, with the next batch marked.
Nothing here is published; it is a worklist for whoever writes the next few.
"""

import json
import os
import pathlib
import sys
import urllib.error
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

SUPABASE_URL = "https://ncdmhmgkurfphdrjvhin.supabase.co"

# How many to put in front of a writer at once. Three is what one person can
# write properly in a sitting; the point of the whole exercise is that these
# read like someone who has used the thing wrote them.
BATCH = 3

# Below this there is not enough stock to justify a page in search results,
# never mind a guide.
MIN_LIVE = 12


def key():
    """The publishable key, from the environment or from the site's own JS."""
    k = os.environ.get("SUPABASE_PUBLISHABLE_KEY", "").strip()
    if k:
        return k
    import re
    for js in sorted((ROOT / "js").glob("*.js")):
        m = re.search(r"sb_publishable_[A-Za-z0-9_-]+", js.read_text(encoding="utf-8",
                                                                    errors="replace"))
        if m:
            return m.group(0)
    sys.exit("build-guide-queue: no SUPABASE_PUBLISHABLE_KEY and none in js/")


def fetch_typed(apikey):
    """Every live Amazon deal that has a product type: type and percent off.
    Read from deals_live, used, and never written to disk."""
    out, offset = [], 0
    while True:
        q = urllib.parse.urlencode({"store": "eq.Amazon", "product_type": "not.is.null",
                                    "select": "product_type,pct_off", "order": "external_id"})
        req = urllib.request.Request(
            SUPABASE_URL + "/rest/v1/deals_live?" + q,
            headers={"apikey": apikey, "Authorization": "Bearer " + apikey,
                     "Range-Unit": "items", "Range": "%d-%d" % (offset, offset + 999)})
        with urllib.request.urlopen(req, timeout=90) as r:
            page = json.loads(r.read().decode("utf-8"))
        out.extend(page)
        if len(page) < 1000:
            return out
        offset += 1000


def main():
    import product_types as pt

    try:
        types = json.loads((ROOT / "data" / "amazon-types.json")
                           .read_text(encoding="utf-8"))["types"]
    except (OSError, ValueError, KeyError):
        sys.exit("build-guide-queue: data/amazon-types.json is missing or unreadable")

    try:
        written = set(json.loads((ROOT / "data" / "type-guides.json")
                                 .read_text(encoding="utf-8")).get("guides", {}))
    except (OSError, ValueError):
        written = set()

    # live deals per type, from the one table every page reads
    apikey = key()
    by_type = {}
    for r in fetch_typed(apikey):
        by_type.setdefault(r["product_type"], []).append(int(r.get("pct_off") or 0))

    rows = []
    for slug in sorted(types):
        if slug in written or slug not in pt.TYPES:
            continue
        discounts = by_type.get(slug, [])
        if len(discounts) < MIN_LIVE:
            continue
        deep = [d for d in discounts if d >= 25]
        best = max(discounts) if discounts else 0
        # stock gives it weight, depth of discount gives it a reason
        score = len(discounts) * (1 + len(deep) / max(len(discounts), 1))
        rows.append({
            "slug": slug,
            "name": pt.TYPES[slug]["name"],
            "departments": pt.TYPES[slug]["depts"],
            "live_in_stock": len(discounts),
            "at_25_or_more": len(deep),
            "best_discount": best,
            "score": round(score, 1),
        })

    rows.sort(key=lambda r: (-r["score"], r["slug"]))
    for n, r in enumerate(rows, 1):
        r["rank"] = n

    payload = {
        "note": ("Worklist, not content. Ranked by live stock and discount depth. "
                 "Guides are written BY HAND, %d at a time -- never generated in "
                 "bulk, because Google treats mass-produced pages as scaled "
                 "content abuse and acts at site level. No Amazon title, price "
                 "or image is stored here." % BATCH),
        "written_already": sorted(written),
        "next_up": [r["slug"] for r in rows[:BATCH]],
        "waiting": len(rows),
        "queue": rows,
    }
    out = ROOT / "data" / "guide-queue.json"
    out.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                   encoding="utf-8")

    print("guides written already: %d (%s)"
          % (len(written), ", ".join(sorted(written)) or "none"))
    print("types waiting for one:  %d" % len(rows))
    print("\nnext %d to write:" % BATCH)
    for r in rows[:BATCH]:
        print("  %-18s %3d in stock, %3d at 25%%+, best %d%% off"
              % (r["slug"], r["live_in_stock"], r["at_25_or_more"], r["best_discount"]))
    print("\nwrote %s" % out.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
