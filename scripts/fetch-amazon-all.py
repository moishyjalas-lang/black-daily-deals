#!/usr/bin/env python3
"""Fill every shelf on the site with real Amazon deals, not just Electronics.

MJ, 20 Dec: "we want every category, not only one thing. You made
electronics very nice, but we want everything."

WHAT THE RESEARCH CHANGED

The plan was to add the departments Amazon has and we lack. Mapping Amazon's
51 US search indexes against our 34 departments says we lack none: every one
of its 42 product indexes already has a home here. What we lacked was the
asking -- fetch-amazon-search.py had "Electronics" hardcoded in its request
body, so 234 shelves were being filled from one department's worth of search.

So this does not add a single category. It asks Amazon about all of them.

Eight of our departments have no index of their own and are covered by
keywords inside a neighbouring one: Household Essentials and Mattresses from
HomeAndKitchen, Home Improvement from ToolsAndHomeImprovement, Men's Grooming
from Beauty, Outdoors and Patio from SportsAndOutdoors and GardenAndOutdoor,
Power & Solar from Electronics. Services sells nothing and is skipped.

THE QUOTA IS THE REAL CEILING, AND IT IS NOT CLOSE

Amazon allows 8,640 requests a day at the starting rate. A full pass over 234
shelves at two keywords and three pages each is about 1,400 -- a sixth of the
allowance, leaving the price engine its share. Ten items come back per page.

WHAT IS KEPT

minSavingPercent=15 is sent, so Amazon itself filters to real discounts, and a
row is still dropped unless it carries a was-price we did not invent. On the
Electronics run roughly four in ten had no real previous price; expect a
similar share to fall here.

WHAT IS WRITTEN

data/amazon-asins.json: ASINs and OUR shelf decision, nothing else. Titles,
prices and image links are Amazon's Product Advertising Content, which clause
2(h) allows us to hold for 24 hours and never to commit. Those live in
Supabase and reach the page through the price engine.
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import amazon_budget  # noqa: E402  the shared Amazon allowance (engine + jobs)
from category_tree import TREE                      # noqa: E402

# A connection reset at Amazon's token endpoint used to throw away the whole
# run before it had asked Amazon anything. scripts/http_retry.py waits and
# tries again for the failures that pass, and raises straight away for the
# ones that do not (a 401 is wrong credentials, not bad luck).
import pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from http_retry import with_retry  # noqa: E402
from deal_score import has_ended                   # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "amazon-asins.json"

TOKEN_URL = "https://api.amazon.com/auth/o2/token"
API_URL = "https://creatorsapi.amazon/catalog/v1/searchItems"
MARKETPLACE = "www.amazon.com"
PARTNER_TAG = "everydaybl079-20"
MIN_SAVING = 15
TIMEOUT = 30
PAUSE = 1.35                      # see THROTTLE_WAITS: this sweep shares
                                  # Amazon's 1/sec with the price engine, so
                                  # it leaves the engine room rather than
                                  # taking the whole second for itself.

# How long to wait when Amazon says no, before asking again. Growing waits,
# and the last one is long enough to outlast a price-engine pass (it wakes
# every five minutes), which is the thing most likely to be using the second.
THROTTLE_WAITS = (20, 45, 90, 180)

# ...and a ceiling on ALL of that waiting put together.
#
# One throttled page can cost 335s of patience. That is a good trade once. It
# is not a good trade a hundred times: the workflow step is capped at 150
# minutes, so a run that kept waiting would be KILLED by that timeout -- and a
# killed job is exactly the GitHub failure email MJ asked not to get, caused
# by the fix meant to stop runs failing.
#
# Measured, 28 Dec, run 52372363536: with PAUSE at 1.35 the sweep made 3,639
# requests across 560 shelves and was throttled ZERO times, so none of this
# fired at all. The pacing is what fixed the throttling; these waits are the
# net underneath it, and this budget is the net's own limit.
#
# Past the budget the run stops the way it always could, keeping every deal
# found, and says plainly that Amazon was busy. A quiet short run, not a red
# one.
WAIT_BUDGET = 20 * 60
PAGES = 3                         # 10 items a page; 3 pages x 2 keywords = up to 60
RESOURCES = ["itemInfo.title", "offersV2.listings.price", "images.primary.large"]

# Our department -> the Amazon search index to ask. Eight of ours have no
# index of their own and borrow the nearest one; their shelf keywords do the
# narrowing. Departments that sell nothing searchable are left out entirely.
INDEX = {
    "appliances": "Appliances",            "auto": "Automotive",
    "baby": "Baby",                        "beauty": "Beauty",
    "books": "Books",                      "business-industrial": "Industrial",
    "collectibles-art": "Collectibles",    "computers": "Computers",
    "crafts": "ArtsAndCrafts",             "electronics": "Electronics",
    "everyday": "HomeAndKitchen",          "fashion": "Fashion",
    "food": "GroceryAndGourmetFood",       "garden": "GardenAndOutdoor",
    "gift-cards": "GiftCards",             "health": "HealthPersonalCare",
    "home": "HomeAndKitchen",              "home-improvement": "ToolsAndHomeImprovement",
    "jewelry-watches": "Jewelry",          "mattresses": "HomeAndKitchen",
    "mens-grooming": "Beauty",             "music": "MusicalInstruments",
    "office-school": "OfficeProducts",     "outdoors": "SportsAndOutdoors",
    "pets": "PetSupplies",                 "power": "Electronics",
    "seasonal": "GardenAndOutdoor",        "shoes": "Shoes",
    "sports": "SportsAndOutdoors",         "tools": "ToolsAndHomeImprovement",
    "toys": "ToysAndGames",                "travel": "Luggage",
    "videogames": "VideoGames",
    # "services" sells no physical product, so it is not searched.
}


def log(msg: str) -> None:
    print(msg, flush=True)


def get_token(cid: str, secret: str) -> str:
    body = json.dumps({
        "grant_type": "client_credentials",
        "client_id": cid,
        "client_secret": secret,
        "scope": "creatorsapi::default",
    }).encode()
    req = urllib.request.Request(
        TOKEN_URL, data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return json.loads(r.read())["access_token"]


def search(token: str, index: str, keywords: str, page: int):
    """One page of one search. Returns (items, throttled)."""
    body = json.dumps({
        "keywords": keywords,
        "searchIndex": index,
        "marketplace": MARKETPLACE,
        "partnerTag": PARTNER_TAG,
        "languagesOfPreference": ["en_US"],
        "minSavingPercent": MIN_SAVING,
        "itemPage": page,
        "resources": RESOURCES,
    }).encode()
    req = urllib.request.Request(API_URL, data=body, headers={
        "Authorization": "Bearer " + token,
        "Content-Type": "application/json",
        "x-marketplace": MARKETPLACE,
    })
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            resp = json.loads(r.read())
    except urllib.error.HTTPError as e:
        if e.code == 429:
            return [], True
        return [], False
    except Exception:
        return [], False

    # "searchResult", confirmed live. getItems answers under "itemsResult",
    # and reading the wrong key there cost a day of believing our eligibility
    # was still under review -- so an envelope we do not recognise is said out
    # loud rather than read as "no items".
    block = resp.get("searchResult") or resp.get("searchItemsResult")
    if block is None:
        if not resp.get("errors"):
            log("    UNRECOGNISED RESPONSE keys: " + ", ".join(sorted(resp)))
        return [], False
    return block.get("items") or [], False


def has_real_was_price(item: dict) -> bool:
    """Only Amazon's own saving basis counts as a previous price.

    A deals site that invents a was-price is making a false advertisement,
    so nothing here is computed: either Amazon sent a savingBasis or the
    product is dropped.
    """
    listing = ((item.get("offersV2") or {}).get("listings") or [{}])[0]
    price = (listing.get("price") or {})
    # savingBasis.money.amount, not savingBasis.amount. One level too shallow
    # read as "no was-price" on every single product: 415 results, 0 kept.
    now = (price.get("money") or {}).get("amount")
    was = ((price.get("savingBasis") or {}).get("money") or {}).get("amount")
    try:
        return float(was or 0) > float(now or 0) > 0
    except (TypeError, ValueError):
        return False


# MJ, 24 Dec: "I thought that we have 50. If it's good, 50 could go per
# subcategory, that's perfect." Both display bands already take 50, so 30
# here meant a shelf could never fill the space the page gives it.
#
# CHECKED BEFORE RAISING, because this multiplies across 641 shelves:
#   Amazon allows 8,640 requests a day at the starting rate.
#   Today's real run spent 2,318 on the 503 shelves under 30 -- 4.6 each.
#   At 50, 616 shelves are under target: about 2,839.
#   The price engine takes roughly 3,456 (120 items every 5 minutes).
#   2,839 + 3,456 = 6,295, leaving about 2,345 spare.
# It fits. At 60 it would not, and the price engine must never be starved:
# a stale price on a card is worse than a thin shelf.
TARGET = 50


# The live view the site itself reads. Same public read-only key the pages
# and post-to-facebook.py use; nothing here needs a secret.
LIVE_API = "https://ncdmhmgkurfphdrjvhin.supabase.co/rest/v1/live_prices_fresh"
LIVE_KEY = "sb_publishable_JlZwPcWeKy6vgN8LH8jSFw_zXZUx_2j"   # read-only
MIN_DISCOUNT = 15       # the floor, as in offer_rules.py and the two JS readers


def live_deal_asins() -> set | None:
    """ASINs that are in stock AND still clear the 15% floor, right now.

    None if the view cannot be reached, which the caller treats as "do not
    guess" rather than "nothing qualifies".
    """
    got: set = set()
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
        except Exception as exc:
            log(f"  live prices unavailable ({exc})")
            return None
        if not rows:
            break
        for row in rows:
            if has_ended(row):
                continue
            try:
                p, o = float(row["price"]), float(row["original_price"])
            except (TypeError, ValueError, KeyError):
                continue
            # Prices decide, never a stated discount field.
            if p and o > 0 and o > p and (o - p) / o * 100 >= MIN_DISCOUNT:
                got.add(row["external_id"])
        if len(rows) < step:
            break
    return got


def current_counts() -> dict:
    """How many LIVE DEALS each shelf already holds.

    This used to count every mapped ASIN, and that single line is why the
    site drifted. An ASIN stays mapped forever -- that is the point, it is
    the one thing Amazon's licence lets us keep. But a mapped ASIN is not a
    deal. It goes out of stock, or its price creeps back up, and the mapping
    sits there unchanged.

    So a shelf holding 40 ASINs of which only 12 were still in stock at 15%
    off counted as 40, cleared TARGET, and the top-up pass skipped it. Night
    after night. By 22 Dec that had accumulated to 4,167 Amazon items that
    were no longer deals -- 479 out of stock, 2,772 back under 15%, 916 with
    no was-price left at all -- and the shelves they sat on were never
    refilled, because by this count they were full.

    MJ, 22 Dec: "I want live deals not expired deals ... I told you 100
    times." The page-side floor stops those being shown. This stops them
    being counted, which is what makes a thinned shelf refill itself instead
    of staying quietly empty behind a number that says it is fine.

    If the live view cannot be reached we fall back to counting mapped ASINs,
    the old behaviour: a run that cannot see the truth should do what it
    always did rather than conclude every shelf is empty and ask Amazon for
    the entire catalogue again.
    """
    out: dict = {}
    if not OUT.exists():
        return out
    try:
        doc = json.loads(OUT.read_text(encoding="utf-8"))
    except ValueError:
        return out

    live = live_deal_asins()
    if live is None:
        log("  counting mapped ASINs instead (live view unreachable)")
    else:
        log(f"  {len(live)} Amazon ASINs are live deals right now")

    for row in doc.get("asins", []):
        if live is not None and row.get("asin") not in live:
            continue        # mapped, but not a deal today: does not count
        k = (row.get("category"), row.get("subcategory"))
        out[k] = out.get(k, 0) + 1
    return out


def topup_keywords(shelf: dict) -> list[str]:
    """More ways to ask, for a shelf the first pass left thin.

    The full pass gives every shelf two searches: its name, and its product
    types run together. That is deliberately cheap -- 226 shelves at six
    requests each is a sixth of the daily allowance. A shelf that comes back
    thin gets the expensive treatment instead: each product type asked for
    on its own, which finds stock the combined phrase misses because Amazon
    scores a three-word query against all three words.
    """
    out = [shelf["name"].replace(" & ", " ")]
    for t in (shelf.get("types") or []):
        if t and t not in out:
            out.append(t)
    return out[:8]


def keywords_for(dept_slug: str, shelf: dict) -> list[str]:
    """Two searches per shelf: its own name, and its product types.

    The tree already lists what each shelf sells -- "headphones", "earbuds",
    "soundbars" -- which is a better search than the shelf's label, and it is
    MJ's own wording rather than mine.
    """
    name = shelf["name"].replace(" & ", " ")
    types = [t for t in (shelf.get("types") or []) if t][:4]
    out = [name]
    if types:
        out.append(" ".join(types[:3]))
    return out


BUDGET = None   # set in main(): importing this file (tests do) takes nothing


def main() -> None:
    global BUDGET
    BUDGET = amazon_budget.Budget("amazon-topup")
    cid = os.environ.get("AMAZON_CREATORS_CLIENT_ID")
    secret = os.environ.get("AMAZON_CREATORS_CLIENT_SECRET")
    if not (cid and secret):
        sys.exit("set AMAZON_CREATORS_CLIENT_ID and AMAZON_CREATORS_CLIENT_SECRET")

    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    topup = "--topup" in sys.argv
    only = set(args)
    held = current_counts() if topup else {}
    if topup:
        # held only has keys for shelves that already hold at least one ASIN,
        # so counting it missed every COMPLETELY EMPTY shelf -- the ones that
        # need the work most. On 22 Dec it reported "150 shelves under 30"
        # on a night when 402 shelves held nothing at all. The work loop was
        # right (held.get(k, 0) defaults to zero); only this line lied, and
        # it is the line anyone reads to see whether the run did its job.
        allshelves = [(d["slug"], s["name"]) for d in TREE
                      for s in d.get("subcategories", [])]
        under = [k for k in allshelves if held.get(k, 0) < TARGET]
        empty = [k for k in under if held.get(k, 0) == 0]
        log(f"top-up: {len(under)} of {len(allshelves)} shelves under "
            f"{TARGET}, {len(empty)} of them completely empty")
    token = with_retry(lambda: get_token(cid, secret),
                       what="the Amazon token", log=print)
    log("token ok")

    found: dict[str, dict] = {}        # asin -> our shelf decision
    requests = kept = seen = 0
    t0 = time.time()
    waited = 0        # seconds spent waiting out throttles; see WAIT_BUDGET

    # JOB 9, 22 Dec: the order shelves are visited in.
    #
    # This used to be two nested loops straight down TREE, so shelves were
    # worked in whatever order the category tree happens to list them. That is
    # fine while the budget lasts and wrong the moment it does not: when
    # Amazon throttles or the daily cap lands, the shelves that lose are the
    # ones the loop had not reached yet, not the ones that needed the least.
    # A shelf with 3 items and a shelf with 28 were treated alike -- and the
    # 3-item shelf losing is the only one a shopper would notice.
    #
    # So in top-up mode the work is ordered by need, emptiest first, and the
    # tie-break is the tree's own order so a run is still reproducible. A full
    # pass keeps tree order exactly as before: it is not rationing anything,
    # it is visiting everything, and tree order groups requests by department
    # which is kinder to Amazon's index.
    work = []
    for position, dept in enumerate(TREE):
        slug = dept["slug"]
        if only and slug not in only:
            continue
        index = INDEX.get(slug)
        if not index:
            continue
        for place, shelf in enumerate(dept["subcategories"]):
            have = held.get((slug, shelf["name"]), 0)
            if topup and have >= TARGET:
                continue              # already full; nothing to spend here
            work.append((have, position, place, slug, index, shelf))

    if topup:
        work.sort(key=lambda w: (w[0], w[1], w[2]))
        if work:
            log(f"order: emptiest first -- {work[0][3]}/{work[0][5]['name']} "
                f"has {work[0][0]}, {work[-1][3]}/{work[-1][5]['name']} "
                f"has {work[-1][0]}")

    # SAVE AS IT GOES.
    #
    # 22 Dec: the 399 new shelves landed at 19:03 and the nightly top-up
    # started at 19:03:33, so it checked out a tree with 224 shelves and
    # never saw them. Re-run against the full tree there are 402 empty
    # shelves to work instead of 150, which is far more than the 43 minutes
    # the last pass took -- and the step is capped at 75.
    #
    # write() is only reached on a throttle or at the end, so a hard timeout
    # at 75 minutes would kill the process holding every ASIN it had found
    # and leave the file untouched. An hour of Amazon's daily allowance,
    # spent and thrown away, with the run marked failed and nothing to show.
    #
    # write() merges rather than replaces -- that is the one thing it has
    # always promised -- so calling it part-way through is safe and simply
    # banks the work. Every 40 shelves, which is a few minutes.
    SAVE_EVERY = 40
    done_shelves = 0

    for have, _position, _place, slug, index, shelf in work:
        words = topup_keywords(shelf) if topup else keywords_for(slug, shelf)
        pages = 10 if topup else PAGES     # Amazon caps a search at ten pages
        got_here = 0
        for kw in words:
            if topup and have + got_here >= TARGET:
                break          # stop spending requests the moment it is full
            for page in range(1, pages + 1):
                # The shared Amazon budget (scripts/amazon_budget.py). Out of
                # budget ends the run the same way a lasting throttle does:
                # every deal found so far is written and kept.
                if not BUDGET.spend():
                    log("  Amazon budget reached -- stopping, and keeping "
                        "every deal found so far")
                    write(found, requests, kept, seen, t0)
                    BUDGET.close()
                    return
                items, throttled = search(token, index, kw, page)
                requests += 1
                time.sleep(PAUSE)
                if throttled:
                    BUDGET.throttled()
                    # WAIT, DO NOT WALK AWAY.
                    #
                    # 28 Dec, run 52355302051: "1898 requests in 47.7 min ...
                    # THROTTLED by Amazon -- stopping this run early", with
                    # 599 of 641 shelves still under 50 and 8 of them empty.
                    # The run gave up with most of the site's shelves thin.
                    #
                    # The daily allowance was never the problem. That run
                    # spent 1,898 of 8,640, and 27 Dec spent 12,146 across
                    # the day with no throttling at all. What it crossed is
                    # the OTHER ceiling: one request per second. The price
                    # engine wakes every five minutes and fires about 16
                    # requests; on its own that is nothing, and on its own
                    # this sweep is under 1/sec too, but the two overlap and
                    # together they go over.
                    #
                    # A second of patience buys back a whole run, so this
                    # waits and asks again. The waits grow, and the run only
                    # stops if Amazon is still refusing after all of them --
                    # and even then it keeps every deal already found, which
                    # is what write() below does.
                    recovered = False
                    for wait in THROTTLE_WAITS:
                        if waited + wait > WAIT_BUDGET:
                            log("  throttled, and %ds already spent waiting "
                                "this run -- stopping here rather than "
                                "running the step out of time" % waited)
                            break
                        log("  throttled -- waiting %ds, then asking again"
                            % wait)
                        time.sleep(wait)
                        waited += wait
                        if not BUDGET.spend():
                            break
                        items, throttled = search(token, index, kw, page)
                        requests += 1
                        if not throttled:
                            log("  back in -- carrying on")
                            recovered = True
                            break
                    if not recovered:
                        log("  still throttled after %ds of waiting -- "
                            "stopping, and keeping every deal found so far"
                            % sum(THROTTLE_WAITS))
                        write(found, requests, kept, seen, t0)
                        return
                if not items:
                    break
                for it in items:
                    seen += 1
                    asin = it.get("asin")
                    if not asin or asin in found:
                        continue
                    if not has_real_was_price(it):
                        continue
                    found[asin] = {
                        "asin": asin,
                        "category": slug,
                        "subcategory": shelf["name"],
                    }
                    kept += 1
                    got_here += 1
        log(f"  {slug:20s} {shelf['name'][:28]:30s} +{got_here}")

        done_shelves += 1
        if done_shelves % SAVE_EVERY == 0:
            write(found, requests, kept, seen, t0)
            log(f"  ...banked after {done_shelves} shelves "
                f"({requests} requests, {time.time() - t0:.0f}s)")

    write(found, requests, kept, seen, t0)


def write(found: dict, requests: int, kept: int, seen: int, t0: float) -> None:
    """Merge into what is already there. Never replace it.

    The first trial run of this script wrote 0 ASINs over the 979 that were
    live, because a price-path bug made every product look like it had no
    was-price. Only git got them back. A run that finds nothing must leave
    the file exactly as it was, and a run that covers one department must not
    delete the other thirty-two.
    """
    before = {}
    if OUT.exists():
        try:
            for row in json.loads(OUT.read_text(encoding="utf-8")).get("asins", []):
                before[row["asin"]] = row
        except (ValueError, KeyError):
            before = {}
    merged = dict(before)
    merged.update(found)          # a fresh decision wins for the same ASIN
    log(f"merging: {len(before)} already held + {len(found)} from this run "
        f"= {len(merged)}")
    found = merged

    doc = {
        "note": (
            "ASINs and OUR OWN shelf decisions only. No title, no price, no "
            "image URL: Amazon's Associates IP License clause 2(h) permits "
            "storing an ASIN indefinitely and the rest for 24 hours at most, "
            "and a public git repository is permanent storage. Everything "
            "else is fetched live through the price engine."
        ),
        "builtAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "counts": {"asins": len(found)},
        "asins": sorted(found.values(), key=lambda x: (
            # The glitch hunt and the coupon job add products with no shelf yet.
            x.get("category") or "", x.get("subcategory") or "", x["asin"])),
    }
    OUT.write_text(json.dumps(doc, indent=1), encoding="utf-8")
    mins = (time.time() - t0) / 60
    log(f"\n{requests} requests in {mins:.1f} min "
        f"(Amazon allows 8,640 a day)")
    log(f"{seen} results seen, {kept} kept with a real was-price")
    log(f"wrote {OUT.relative_to(ROOT)} with {len(found)} ASINs")


if __name__ == "__main__":
    main()
