#!/usr/bin/env python3
"""The everyday-items band: the boring things people actually buy.

MJ, 24 Dec: "when I said useful items ... I said earpods, I didn't only mean
earbuds. I meant like toilet paper, tissues and all these type of stuff."

He is right and the old band missed the point. js/everyday.js picked from the
home, appliances and everyday SHELVES, which is a department-shaped question,
and it surfaced three groups: earbuds, trash bags, chargers. Earbuds are a
gadget. The band he asked for is the weekly shop -- toilet paper, paper
towels, batteries, laundry detergent, bin bags, light bulbs.

So this asks the right question: for each staple by NAME, what does Amazon
have in stock and genuinely discounted today?

WHY A BUILD STEP AND NOT A BROWSER SEARCH

js/everyday.js cannot find these by itself. EBFAmazon.load() returns the best
600 rows by discount, and toilet paper is never in the best 600 of anything --
there are 14 of them in 20,282 products. Searching for them in the browser
would mean shipping the whole table to every visitor. So the search happens
here, once, over every Amazon row.

WHAT GOES IN THE FILE, AND WHAT MAY NOT

ASINs only. Amazon's Operating Agreement 2(h) allows a 24-hour cache of
titles, prices and images; ASINs may be kept indefinitely. This repository is
the live web root, so a file written here is published and kept. Titles and
prices arrive in the shopper's browser from live_prices_fresh, never from
here. This is the same split the /coupons/ page uses.

WORD BOUNDARIES, NOT SUBSTRINGS

Measured on 24 Dec: a substring search for "ring" matched 1,277 products --
springs, strings, earrings. The true count was 173. "doll" matches "dollar".
Every term here is matched on word boundaries for that reason, and a term
that needs a qualifier gets one.
"""
import json
import os
import pathlib
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from deal_score import has_ended                              # noqa: E402
OUT = ROOT / "data" / "everyday-items.json"

BASE_REST = "https://ncdmhmgkurfphdrjvhin.supabase.co/rest/v1"
REST_KEY = os.environ.get(
    "SUPABASE_PUBLISHABLE_KEY",
    "sb_publishable_JlZwPcWeKy6vgN8LH8jSFw_zXZUx_2j")
PAGE = 1000

# A group must have at least this many real finds before it is shown. A band
# with two lonely cards in it looks broken, not curated.
MIN_ITEMS = 4
# Most we keep per group. The browser renders what it is given.
MAX_ITEMS = 24
# A "deal" means a real discount. Below this it is just a price.
MIN_DISCOUNT = 15

# label, pattern. Counts beside each are what Amazon had at 15%+ off when this
# was written, so a group that suddenly empties is a signal, not a surprise.
STAPLES = [
    ("Toilet paper",       r"\btoilet\s+paper\b"),                 # 6
    ("Paper towels",       r"\bpaper\s+towels?\b"),                # 4
    ("Tissues",            r"\b(facial\s+tissues?|kleenex|tissue\s+box)\b"),
    ("Trash bags",         r"\b(trash|garbage|bin)\s+(bags?|liners?)\b"),  # 34
    ("Laundry detergent",  r"\blaundry\s+detergent\b"),            # 3
    ("Dish soap",          r"\bdish(washing|washer)?\s+(soap|liquid|pods|tablets|detergent)\b"),
    ("Cleaning spray",     r"\b(cleaning\s+spray|all[-\s]?purpose\s+cleaner|disinfectant\s+spray)\b"),  # 22
    ("Sponges and scourers", r"\b(sponges?|scourers?|scrub\s+brush(es)?)\b"),  # 53
    ("Food storage bags",  r"\b(ziploc|storage|freezer|sandwich)\s+bags?\b"),  # 84
    ("Batteries",          r"\bbatteries\b"),                      # 90
    ("Light bulbs",        r"\b(light\s+bulbs?|led\s+bulbs?)\b"),  # 32
    ("Napkins",            r"\bnapkins?\b"),                       # 15
    ("Paper plates",       r"\bpaper\s+plates?\b"),                # 7
    ("Aluminium foil",     r"\b(aluminum|aluminium)\s+foil\b"),
    ("Air freshener",      r"\bair\s+freshener\b"),                # 7
    ("Mops and brooms",    r"\b(mops?|brooms?)\b"),                # 46
    ("Shampoo",            r"\bshampoo\b"),                        # 43
    ("Toothpaste",         r"\btoothpaste\b"),                     # 5
    ("Toothbrushes",       r"\btoothbrush(es)?\b"),                # 20
    ("Deodorant",          r"\bdeodorants?\b"),                    # 23
    ("Razors and blades",  r"\b(razors?|razor\s+blades?)\b"),      # 72
    ("Hand soap",          r"\bhand\s+soap\b"),
    ("Vitamins",           r"\bvitamins?\b"),                      # 94
    ("Socks",              r"\bsocks\b"),                          # 82
    ("Umbrellas",          r"\bumbrellas?\b"),                     # 24
]


def get_all(path):
    """Every row. PostgREST caps a reply at 1000, so this pages."""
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
            print("::warning::stopped paging at %d rows" % offset)
            return out


def score(row):
    """Same shape as deal_score elsewhere: depth, plus money actually saved,
    with cheap filler pushed down."""
    try:
        price = float(row.get("price") or 0)
        pct = float(row.get("discount") or 0)
    except (TypeError, ValueError):
        return 0.0
    if price <= 0 or pct <= 0:
        return 0.0
    orig = price / (1 - pct / 100.0) if pct < 100 else price
    saving = max(0.0, orig - price)
    import math
    depth = min(pct, 80.0) + max(0.0, pct - 80.0) * 0.15
    s = depth + math.log10(1.0 + saving) * 12.0
    if price < 5:
        s *= 0.45
    return s


def main():
    try:
        # 31 Dec (Supabase egress): in stock and MIN_DISCOUNT+ is decided by
        # the database, so only rows that can be used are sent -- about half of
        # the ~31k Amazon rows. The same two tests stay below, so the result
        # is unchanged. This runs on every feed refresh (~20 times a day).
        rows = get_all("/live_prices_fresh?store=eq.Amazon"
                       "&in_stock=is.true&discount=gte.%d" % MIN_DISCOUNT +
                       "&select=external_id,title,price,discount,in_stock,deal_ends"
                       # A fixed order, or page 2 can repeat page 1 and skip
                       # rows: two reads a minute apart picked different
                       # products for 20 of 22 staples (31 Dec).
                       "&order=external_id.asc")
    except (urllib.error.URLError, urllib.error.HTTPError, OSError) as e:
        # Never write a thin file over a good one just because the network
        # blinked -- the same rule every importer here follows.
        print("  could not reach the price feed: %s" % e)
        print("  leaving data/everyday-items.json as it is")
        return 0

    usable = [r for r in rows
              if not has_ended(r) and r.get("in_stock")
              and (r.get("discount") or 0) >= MIN_DISCOUNT
              and r.get("external_id") and r.get("title")]
    print("  %d Amazon rows, %d in stock at %d%% off or better"
          % (len(rows), len(usable), MIN_DISCOUNT))

    groups, thin = [], []
    for label, pattern in STAPLES:
        rx = re.compile(pattern, re.I)
        hits = [r for r in usable if rx.search(r["title"] or "")]
        hits.sort(key=score, reverse=True)
        if len(hits) < MIN_ITEMS:
            thin.append((label, len(hits)))
            continue
        groups.append({"label": label,
                       "asins": [h["external_id"] for h in hits[:MAX_ITEMS]]})

    if not groups:
        print("  no staple has %d or more discounted products; file unchanged"
              % MIN_ITEMS)
        return 0

    payload = {
        "built": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "note": ("ASINs only. Titles, prices and images are NOT stored here: "
                 "Amazon's terms allow a 24-hour cache and this repository is "
                 "the live website root. The browser loads them from "
                 "live_prices_fresh."),
        "min_discount": MIN_DISCOUNT,
        "groups": groups,
    }
    OUT.write_text(json.dumps(payload, indent=1) + "\n", encoding="utf-8")

    print("  wrote %d group(s), %d product(s)"
          % (len(groups), sum(len(g["asins"]) for g in groups)))
    for g in groups:
        print("      %-22s %d" % (g["label"], len(g["asins"])))
    if thin:
        print("  too thin to show (under %d): %s" % (
            MIN_ITEMS, ", ".join("%s %d" % (l, n) for l, n in thin)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
