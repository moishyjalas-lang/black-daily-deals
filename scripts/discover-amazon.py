#!/usr/bin/env python3
"""Find products we do not have yet, instead of re-reading the ones we do.

MJ, 29 Dec: "I didn't want the shuffle. I wanted to pull new items... I
wanted to update every so often with new deals."

He is right that the two are different, and until now the site only did the
second. `fetch-amazon-all.py` and the price engine both answer "what does
this product cost today" for the 32,927 ASINs already on the list. Nothing
asked Amazon "what is on sale that we have never seen". `searchItems` can
answer that, and `scripts/fetch-amazon-search.py` already proved it works --
but it is hardcoded to Electronics and no workflow has ever run it.

THREE JOBS, ONE SCRIPT, because they are the same API call with different
arguments and they share one budget.

  shelves   68 subcategories have a page on the site and no Amazon products
            on it at all. Search each one by its own name.
  glitch    90% off, then 70%, then 50%, across every department, so a real
            glitch lands on the glitch page on its own.
  new       ordinary discovery at the site's 15% floor, to keep widening the
            catalogue.

WHY IT ROTATES RATHER THAN DOING EVERYTHING EVERY RUN

Search costs the same Amazon transactions the price engine spends, out of the
same daily allowance. The engine is already AT CEILING at 12,672 a day
against the 12,146 this account has ever spent without a throttle, so a
discovery job that did all 300-odd searches every three hours would take
2,500 a day out of the engine's mouth and both would suffer.

So each run takes a SLICE, and the slice moves on. Over a day every shelf and
every department comes round. The budget is one number, BUDGET_PER_RUN, and
nothing in here can quietly exceed it.

WHAT IT WILL NOT DO

It will not add a product the site would not sell: scripts/unfit.py is
applied to every title before anything is written. It will not invent a
discount -- only Amazon's own savingBasis counts, exactly as everywhere else.
And it writes to the seed file only; the price engine then prices what it
finds, so nothing reaches a shelf without a real price behind it.
"""

import json
import os
import pathlib
import re
import sys
import time
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from unfit import is_unfit  # noqa: E402
import amazon_budget  # noqa: E402

SEED = ROOT / "data" / "amazon-asins.json"
TREE = ROOT / "data" / "category-tree.json"
# Shelf stock is read LIVE from the database (31 Dec 2026): how many Amazon
# deals each shelf holds right now, from deals_live. It used to be read from
# data/amazon-subcats.json, a list rebuilt from discounts that went stale as
# prices moved -- so discovery chased yesterday's gaps.
REST = "https://ncdmhmgkurfphdrjvhin.supabase.co/rest/v1"
REST_KEY = os.environ.get("SUPABASE_PUBLISHABLE_KEY", "sb_publishable_JlZwPcWeKy6vgN8LH8jSFw_zXZUx_2j")
# A shelf below this many live deals is thin: its band hides below 6, and
# discovery searches thin shelves first (Part 8.3).
THIN_BELOW = 12
_live_counts = None


def live_shelf_counts():
    """{'dept/slug': number of live Amazon deals on it}, read once per run."""
    global _live_counts
    if _live_counts is not None:
        return _live_counts
    counts, offset = {}, 0
    while True:
        req = urllib.request.Request(
            REST + "/deals_live?select=shelves&store=eq.Amazon&shelves=not.is.null&order=external_id",
            headers={"apikey": REST_KEY, "Authorization": "Bearer " + REST_KEY,
                     "Range-Unit": "items", "Range": "%d-%d" % (offset, offset + 999)})
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            rows = json.loads(r.read().decode("utf-8"))
        for row in rows:
            for sh in row.get("shelves") or []:
                counts[sh] = counts.get(sh, 0) + 1
        if len(rows) < 1000:
            break
        offset += 1000
    _live_counts = counts
    return counts
STATE = ROOT / "data" / "discover-state.json"
REPORT = ROOT / "data" / "discover-report.json"

TOKEN_URL = "https://api.amazon.com/auth/o2/token"
SEARCH_URL = "https://creatorsapi.amazon/catalog/v1/searchItems"
MARKETPLACE = "www.amazon.com"
PARTNER_TAG = os.environ.get("AMAZON_PARTNER_TAG", "everydaybl079-20")
TIMEOUT = 45

# One transaction per search, same allowance the price engine draws on. At 8
# runs a day this is 960 a day, which fits beside the engine's 12,672 inside
# what this account has already spent clean.
BUDGET_PER_RUN = int(os.environ.get("DISCOVER_BUDGET", "120"))

# Just over a second: the account's limit is 1 transaction a second.
PAUSE = 1.15

# Amazon stops at page 10 and the first two hold the strongest discounts,
# which is what a deals site wants.
PAGES = 2

MIN_SAVING = 15
GLITCH_STEPS = (90, 70, 50)

RESOURCES = [
    "itemInfo.title",
    "images.primary.large",
    "offersV2.listings.price",
    "offersV2.listings.availability",
    "browseNodeInfo.browseNodes",
]


def log(msg):
    print(msg, flush=True)


def load(path, fallback):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return fallback


def get_token(cid, secret):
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


def search(token, keywords, page, min_saving, index=None):
    """One searchItems call. Returns (items, throttled)."""
    payload = {
        "keywords": keywords,
        "marketplace": MARKETPLACE,
        "partnerTag": PARTNER_TAG,
        "languagesOfPreference": ["en_US"],
        "minSavingPercent": min_saving,
        "itemPage": page,
        "resources": RESOURCES,
    }
    if index:
        payload["searchIndex"] = index
    req = urllib.request.Request(SEARCH_URL, data=json.dumps(payload).encode(),
                                 headers={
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
    block = resp.get("searchResult") or resp.get("searchItemsResult")
    if block is None:
        # Reading the wrong envelope key once cost a day of believing Amazon
        # was still reviewing our eligibility, so an unknown shape is loud.
        if not resp.get("errors"):
            log("    UNRECOGNISED RESPONSE keys: " + ", ".join(sorted(resp)))
        return [], False
    return block.get("items") or [], False


def saving_of(item):
    """Amazon's own saving, or None. Never computed from anything else."""
    listings = ((item.get("offersV2") or {}).get("listings") or [])
    if not listings:
        return None, None, None
    price = listings[0].get("price") or {}
    now = (price.get("money") or {}).get("amount")
    basis = (price.get("savingBasis") or {})
    was = (basis.get("money") or {}).get("amount")
    avail = (listings[0].get("availability") or {}).get("type")
    try:
        now_f, was_f = float(now), float(was)
    except (TypeError, ValueError):
        return None, None, avail
    if was_f <= now_f or was_f <= 0:
        return None, now, avail
    return round((was_f - now_f) / was_f * 100), now_f, avail


def usable(item, floor):
    """A find we would actually put on the site."""
    asin = item.get("asin") or item.get("ASIN")
    if not asin:
        return None
    title = (((item.get("itemInfo") or {}).get("title") or {})
             .get("displayValue") or "")
    if not title or is_unfit(title):
        return None
    off, price, avail = saving_of(item)
    if off is None or off < floor:
        return None
    if avail and "OUT" in str(avail).upper():
        return None
    return {"asin": asin, "title": title[:300], "off": off, "price": price}


def shelf_name(slug):
    """'ranges-ovens' -> 'ranges ovens', which is what to search Amazon for."""
    return slug.replace("-", " ").strip()


def slugify(text):
    """The spelling a shelf's folder uses. Same rule as build-amazon-subcats.py."""
    return re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")


def shelf_names(rows):
    """(department, folder slug) -> the shelf's real name.

    "Floor & Parking Mats" lives in floor-parking-mats, and the name cannot be
    got back from the folder: title-casing it gives "Floor Parking Mats", which
    everything that matches on the name treats as a second shelf. So the name
    is looked up: the category tree first, then what the products already use.
    """
    names, seen = {}, {}
    for row in rows:
        sub = row.get("subcategory")
        if sub:
            tally = seen.setdefault((row.get("category"), slugify(sub)), {})
            tally[sub] = tally.get(sub, 0) + 1
    for key, tally in seen.items():
        guess = key[1].replace("-", " ").title()
        real = {n: c for n, c in tally.items() if n != guess} or tally
        names[key] = max(real, key=real.get)
    for dept in (load(TREE, {}) or {}).get("departments") or []:
        for shelf in dept.get("subcategories") or []:
            names[(dept["slug"], slugify(shelf["name"]))] = shelf["name"]
    return names


def fix_names(rows, names):
    """Put products filed under a guessed name on the real shelf."""
    fixed = 0
    for row in rows:
        sub = row.get("subcategory")
        real = names.get((row.get("category"), slugify(sub))) if sub else None
        if real and real != sub:
            row["subcategory"] = real
            fixed += 1
    return fixed


# Shelves that can never hold a discounted product, however often we look.
# Amazon does not discount its own gift cards -- a $50 card costs $50, always --
# so four gift-card shelves were being searched every rota and coming back empty
# every time, burning budget that an actual gap could have used. They are not
# gaps; they are shelves that will never have Amazon stock.
NEVER_DISCOUNTED = ("gift-cards/",)


def fillable(shelf):
    return not shelf.startswith(NEVER_DISCOUNTED)


# The words Amazon actually sells these under.
#
# 30 Dec. After the department-plus-head-noun fix, finds went 5 -> 143 a run
# and the empty count fell 51 -> 47 -> 37 -> 35. Then it stalled: the last
# pass found ten.
#
# The 35 left over are the ones whose slug is OUR invention and nobody else's
# phrase. "bowls-hydration" is not a thing anyone sells. Amazon has thousands
# of discounted dog bowls and could never match that string, nor "pets bowls".
# Same for "nippers-snips", "line-spooling-accessories" and
# "waterless-wash-treatments".
#
# So: a shelf may name the term it is really about. Nothing is invented here
# -- each is the ordinary shop word for what that shelf holds. Where a shelf
# is not listed, the department-plus-head-noun rule still applies.
SHELF_TERMS = {
    "auto/buckets-grit-guards-kits": "car wash bucket grit guard",
    "auto/dash-mounted-holders": "dashboard phone mount",
    "auto/drying-mitts": "car drying towel microfiber",
    "auto/upholstery-care": "car upholstery cleaner",
    "auto/waterless-wash-treatments": "waterless car wash spray",
    "beauty/brush-sets": "makeup brush set",
    "beauty/drying-hoods": "bonnet hair dryer",
    "collectibles-art/models-kits": "model kit scale",
    "collectibles-art/sports-memorabilia": "signed sports memorabilia",
    "electronics/cases-holsters-sleeves": "phone case holster",
    "electronics/screen-expanders-magnifiers": "screen magnifier",
    "electronics/selector-switch-boxes": "hdmi switch box",
    "electronics/stereo-jack-cables": "3.5mm aux cable",
    "electronics/video-surveillance": "security camera",
    "garden/irrigation-systems-hoses-watering-cans": "garden hose watering",
    "home/wood-conditioners-waxes-oils": "wood polish wax",
    "mens-grooming/epilators-groomers-trimmers": "beard trimmer",
    "mens-grooming/gillette-shaving-systems": "razor blades refill",
    "mens-grooming/microdermabrasion-devices": "facial cleansing brush",
    "office-school/end-tab-classification-folders": "file folders",
    "office-school/envelope-stamp-moisteners": "envelope sealer",
    "outdoors/accessory-keychain-carabiners": "carabiner keychain",
    "outdoors/hydration-filtration": "water filter bottle",
    "outdoors/line-spooling-accessories": "fishing line spooler",
    "outdoors/nippers-snips": "fishing line cutter",
    "pets/bowls-hydration": "dog bowl water",
    "pets/litter-housebreaking": "cat litter box",
    "pets/litter-waste-receptacle-refills": "litter genie refill",
    "sports/golf-club-bag-accessories": "golf bag accessories",
    "tools/combination-wrenches": "wrench set",
    "toys/games-accessories": "board game accessories",
    "toys/pegged-puzzles": "wooden peg puzzle toddler",
    "videogames/gaming-chairs-desks": "gaming chair",
}


def shelf_queries(shelf):
    """The keywords to try for an empty shelf, best guess first.

    The slug alone is a poor query and it was the only one we sent. Our shelf
    names are OUR names, not Amazon's: 'bowls-hydration' went to Amazon as
    "bowls hydration", which matches nothing, and the shelf stayed empty while
    Amazon sells thousands of discounted dog bowls. Same story for
    'nippers-snips', 'line-spooling-accessories' and most of the 51.

    Two things fix the majority of them:

      1. The department as context. "pets bowls hydration" tells Amazon what
         aisle we mean; "bowls hydration" tells it nothing.
      2. The first word on its own. Compound slugs are ours, and the first
         word is nearly always the real product noun -- "pets bowls" finds
         what "bowls hydration" cannot.

    Both are tried, in that order, and a shelf only needs one of them to hit.
    """
    term = SHELF_TERMS.get(shelf)
    if term:
        # its real shop word first, then the old guess as a fallback
        dept, sub = shelf.split("/", 1)
        return [term, "%s %s" % (shelf_name(dept), shelf_name(sub).split(" ")[0])]
    dept, sub = shelf.split("/", 1)
    dept_words = shelf_name(dept)
    sub_words = shelf_name(sub)
    head = sub_words.split(" ")[0]
    out = ["%s %s" % (dept_words, sub_words)]
    if head and head != sub_words:
        out.append("%s %s" % (dept_words, head))
    return out


def empty_shelves():
    """Shelf pages that exist on the site and are thin right now, thinnest
    first: under THIN_BELOW live Amazon deals."""
    counts = live_shelf_counts()
    pages = set()
    for d in (ROOT / "deals").glob("*/*/"):
        pages.add("%s/%s" % (d.parent.name, d.name))
    # '/more' pages are deliberate catch-alls, not gaps, and gift cards are
    # not gaps either -- see NEVER_DISCOUNTED.
    thin = [p for p in pages
            if counts.get(p, 0) < THIN_BELOW and not p.endswith("/more") and fillable(p)]
    return sorted(thin, key=lambda p: (counts.get(p, 0), p))


def departments():
    return sorted({k.split("/")[0] for k in live_shelf_counts()})


def plan(state):
    """What this run should search, as (label, keywords, floor) triples.

    A slice, not everything: see the header. The slice moves on each run so
    the whole list comes round over a day.
    """
    jobs = []
    for shelf in empty_shelves():
        for q in shelf_queries(shelf):
            jobs.append(("empty:" + shelf, q, MIN_SAVING))
    for dept in departments():
        name = shelf_name(dept)
        for step in GLITCH_STEPS:
            jobs.append(("glitch:%s@%d" % (dept, step), name, step))
    for shelf in sorted(live_shelf_counts()):
        jobs.append(("new:" + shelf, shelf_name(shelf.split("/")[1]), MIN_SAVING))

    if not jobs:
        return [], 0
    start = int(state.get("cursor", 0)) % len(jobs)
    room = max(1, BUDGET_PER_RUN // PAGES)
    picked = [jobs[(start + i) % len(jobs)] for i in range(min(room, len(jobs)))]
    return picked, (start + len(picked)) % len(jobs)


def main():
    cid = os.environ.get("AMAZON_CREATORS_CLIENT_ID")
    secret = os.environ.get("AMAZON_CREATORS_CLIENT_SECRET")
    if not (cid and secret):
        log("no Amazon credentials in the environment; nothing to do.")
        return 0

    state = load(STATE, {})
    jobs, next_cursor = plan(state)
    if not jobs:
        log("nothing to search.")
        return 0

    seed = load(SEED, None)
    if not (isinstance(seed, dict) and isinstance(seed.get("asins"), list)):
        log("the seed file is not in the shape expected; not touching it.")
        return 1
    known = {row.get("asin") for row in seed["asins"]}

    try:
        token = get_token(cid, secret)
    except Exception as e:
        log("could not get a token: %s. Nothing written." % str(e)[:120])
        return 0

    log("%d searches this run (budget %d), starting at job %d of the rota"
        % (len(jobs), BUDGET_PER_RUN, state.get("cursor", 0)))

    found, spent, throttled = {}, 0, False
    budget = amazon_budget.Budget("discover")
    by_kind = {"empty": 0, "glitch": 0, "new": 0}

    for label, keywords, floor in jobs:
        if spent >= BUDGET_PER_RUN:
            break
        kind = label.split(":")[0]
        for page in range(1, PAGES + 1):
            if spent >= BUDGET_PER_RUN:
                break
            # the shared Amazon budget: engine and jobs draw on one allowance
            if not budget.spend():
                log("  Amazon budget reached; stopping this run with what we have.")
                break
            items, hit_limit = search(token, keywords, page, floor)
            spent += 1
            if hit_limit:
                budget.throttled()
                throttled = True
                log("  Amazon refused; stopping this run with what we have.")
                break
            if not items:
                break
            for it in items:
                rec = usable(it, floor)
                if not rec or rec["asin"] in known or rec["asin"] in found:
                    continue
                rec["foundBy"] = label
                found[rec["asin"]] = rec
                by_kind[kind] = by_kind.get(kind, 0) + 1
            time.sleep(PAUSE)
        if throttled or budget.exhausted:
            break
    budget.close()

    log("  searched %d, found %d products we did not have" % (spent, len(found)))
    log("    from empty shelves: %d | glitch hunt: %d | ordinary: %d"
        % (by_kind["empty"], by_kind["glitch"], by_kind["new"]))

    # Into the seed, with the shelf the search was for, so the next build puts
    # it where it belongs rather than leaving it unplaced.
    added = 0
    names = shelf_names(seed["asins"])
    renamed = fix_names(seed["asins"], names)
    if renamed:
        log("  %d products moved from a guessed shelf name to the real one" % renamed)
    for asin, rec in found.items():
        label = rec["foundBy"]
        shelf = None
        if label.startswith(("empty:", "new:")):
            shelf = label.split(":", 1)[1]
        entry = {"asin": asin}
        if shelf and "/" in shelf:
            dept, sub = shelf.split("/", 1)
            entry["category"] = dept
            entry["subcategory"] = names.get((dept, sub), sub.replace("-", " ").title())
            # THE SHELF THAT ASKED FOR IT.
            #
            # 30 Dec. The finder and the placer had stopped agreeing. We now
            # search "dashboard phone mount" for auto/dash-mounted-holders and
            # find exactly the right products -- then the shelf rules (now shelf_rules.py)
            # throws them away, because it places by the shelf's own slug
            # words and demands a title carry "dash" AND "mounted" AND
            # "holders". "ACMEZING Ultra-Compact Car Phone Holder" carries
            # none of them. 70 products were found for empty shelves in one
            # run and those shelves stayed empty.
            #
            # So the seed records which shelf the search was FOR, and the
            # placer honours it. This is not a loosening of the honesty rule:
            # the shop word for each of these shelves was chosen by hand, one
            # at a time, and a product found by searching "dog bowl water"
            # for pets/bowls-hydration belongs on that shelf by construction.
            entry["shelf"] = shelf
        elif label.startswith("glitch:"):
            entry["category"] = label.split(":", 1)[1].split("@")[0]
        seed["asins"].append(entry)
        added += 1

    if added or renamed:
        seed["counts"] = {**(seed.get("counts") or {}), "total": len(seed["asins"])}
        SEED.write_text(json.dumps(seed, indent=1), encoding="utf-8")
    log("  added %d to the tracked list (now %d)" % (added, len(seed["asins"])))

    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    STATE.write_text(json.dumps({
        "cursor": next_cursor,
        "lastRun": now,
        "lastSpent": spent,
        "lastFound": len(found),
        "throttled": throttled,
    }, indent=1), encoding="utf-8")

    REPORT.write_text(json.dumps({
        "note": ("Products Amazon knows about that we did not. Written by "
                 "scripts/discover-amazon.py. Only Amazon's own savingBasis "
                 "counts as a discount, and scripts/unfit.py is applied to "
                 "every title."),
        "builtAt": now,
        "searches": spent,
        "found": len(found),
        "added": added,
        "byKind": by_kind,
        "throttled": throttled,
        "emptyShelvesRemaining": len(empty_shelves()),
        "products": found,
    }, indent=1), encoding="utf-8")
    log("  wrote %s" % REPORT.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
