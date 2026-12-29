#!/usr/bin/env python3
"""The second coupon source: products that ALREADY carry a coupon.

The reader we had works the other way round. It takes the products we
already sell, best discount first, and asks Amazon whether each one has a
clip coupon. That is the right thing to do with a scarce read budget, but
it is limited by what is already on our shelves: 22 coupons out of 857
products read, a 2.6% hit rate.

This one inverts it. Amazon publishes a page of products that carry a
coupon right now. Every ASIN on it is a coupon by definition, so instead of
hunting for the 2.6% we start from a list that is 100% coupons and ask the
other question: is it also a real sale?

MJ's rule, on the call: "But it has to be also a sale item with a coupon."
So both tests have to pass, and the sale test uses Amazon's own saving
basis, never a computed one:

    coupon on the product     <- from Amazon's coupon page
    AND at least 15% off      <- from offersV2 savingBasis, via getItems

A coupon with no real sale behind it does not go on a shelf. Neither does a
sale with no coupon -- that one is already covered by the ordinary sweep.

Nothing here replaces the existing reader. It keeps running on its own
schedule; this adds a second stream into the same two files, so a coupon
can arrive by either route.

BLOCKED, AND NOT SCHEDULED -- 29 Dec
====================================

Amazon will not serve its coupon listing to us. Measured, repeatedly:

    /dp/<ASIN>  (one product)              200, ~1 MB, every time
    /coupons                               503
    /deals?bubble-id=deals-collection-...  503
    /gp/goldbox                            503
    /s?...&rh=p_n_coupon_filter:2661612011 503

Product pages are served; every listing, search and deals page is refused.
Three tries each, five seconds apart, all 503.

A browser User-Agent does get the page -- that is how the 26 couponed ASINs
above were measured in the first place. We are not doing that. The header of
fetch-amazon-coupons.py commits this project to one honest agent that names
the bot and a contact address, and says plainly: "If Amazon refuses it, it
gets refused, says so, and stops." Amazon has refused it. Faking a person to
get round that would be the one thing that file promises not to do, and it
would apply to every read the site makes, not just this one.

The API has no way round it either: offersV2.listings.promotions was
REJECTED for this account on probe run 51165932205, so coupons are not a
resource we can ask for. searchItems offers minSavingPercent, which is the
sale half, and nothing for the coupon half.

So this script stays, tested and ready, with no workflow behind it. If
Amazon ever serves that page to a named bot, or grants promotions, it works
as written. Until then the coupon half comes only from reading product
pages, which is what fetch-amazon-coupons.py does.

What actually moved the number was not a second source at all -- it was
finding that the existing reader could only ever see the first 1,000
products. See scripts/test_coupon_queue.py.
"""

import gzip
import html
import json
import os
import pathlib
import re
import sys
import time
import urllib.error
import urllib.request
import zlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
SEED = ROOT / "data" / "amazon-asins.json"
COUPONS = ROOT / "data" / "amazon-coupons.json"
OUT = ROOT / "data" / "amazon-coupon-deals.json"

TOKEN_URL = "https://api.amazon.com/auth/o2/token"
ITEMS_URL = "https://creatorsapi.amazon/catalog/v1/getItems"
MARKETPLACE = "www.amazon.com"
PARTNER_TAG = os.environ.get("AMAZON_PARTNER_TAG", "blackfridayde-20")
TIMEOUT = 45

# The floor, the same number the shelves use. Below this it is not a deal.
MIN_OFF = 15

# getItems takes ten ASINs a call, and the whole job is a few calls, so the
# 1 TPS limit is never in play here.
BATCH = 10

# Amazon's own coupon listings. The first is the page a shopper sees; the
# second is the same collection reached through the deals hub, which has
# returned a different slice on some days.
SOURCES = (
    "https://www.amazon.com/coupons",
    "https://www.amazon.com/deals?bubble-id=deals-collection-coupons",
)

# The same honest agent the other reader uses. It names the bot, the site and
# a contact address, exactly so Amazon can refuse it if it wants to. A browser
# string here would be pretending to be a person, which is the one thing
# fetch-amazon-coupons.py's header says we do not do -- and starting a second
# reader on a different rule would quietly undo that promise.
UA = ("EverydayBlackFridayBot/1.0 "
      "(+https://blackfridaydealseveryday.com/about; "
      "affiliate catalogue coupon reader; "
      "contact hello@blackfridaydealseveryday.com)")

# What a coupon is worth, read from Amazon's wording rather than guessed.
MONEY = re.compile(r"\$\s?([0-9]+(?:\.[0-9]{1,2})?)")
PERCENT = re.compile(r"([0-9]{1,2}(?:\.[0-9])?)\s?%")


def log(msg):
    print(msg, flush=True)


def fetch(url):
    """Amazon's pages come back compressed; urllib does not undo that."""
    req = urllib.request.Request(url, headers={
        "User-Agent": UA,
        "Accept-Language": "en-US,en;q=0.9",
        "Accept-Encoding": "gzip, deflate",
    })
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        raw = r.read()
        enc = (r.headers.get("Content-Encoding") or "").lower()
    if enc == "gzip":
        raw = gzip.decompress(raw)
    elif enc == "deflate":
        raw = zlib.decompress(raw, -zlib.MAX_WBITS)
    return raw.decode("utf-8", "replace")


def records(page):
    """Every product object on the page.

    The page carries its product list as JSON inside the markup, HTML-escaped.
    Unescaping first is what makes it parseable at all -- without it every
    quote is &quot; and json.loads refuses the lot.
    """
    page = html.unescape(page)
    out = []
    for m in re.finditer(r'"asin"\s*:', page):
        start = page.rfind("{", 0, m.start())
        if start < 0:
            continue
        depth, i = 0, start
        while i < len(page) and i < start + 20000:
            if page[i] == "{":
                depth += 1
            elif page[i] == "}":
                depth -= 1
                if depth == 0:
                    break
            i += 1
        try:
            out.append(json.loads(page[start:i + 1]))
        except ValueError:
            pass
    return out


def coupon_text(rec):
    """Amazon's own words for the coupon, flattened out of its fragments.

    The label arrives as a list of pieces -- some text, some a money object --
    so "You pay $254.99" is three fragments, not a string.
    """
    label = ((rec.get("coupon") or {}).get("label") or {})
    parts = []
    for frag in label.get("fragments") or []:
        if frag.get("text"):
            parts.append(frag["text"])
        money = frag.get("money") or {}
        if money.get("amount") is not None:
            parts.append("$%s" % money["amount"])
        if frag.get("percentage") is not None:
            parts.append("%s%%" % frag["percentage"])
    return " ".join(" ".join(parts).split())


def coupon_value(text, price_now):
    """(kind, value) for the chip, or (None, None) if the wording is unclear.

    Amazon words these two ways. "20% off" is a percentage. "You pay $254.99"
    is the price AFTER the coupon, so the coupon is the difference -- which
    needs the current price to work out, and is skipped when we do not have
    one rather than guessed at.
    """
    pct = PERCENT.search(text)
    if pct:
        try:
            return "percent", float(pct.group(1))
        except ValueError:
            return None, None
    money = MONEY.search(text)
    if not money:
        return None, None
    try:
        amount = float(money.group(1))
    except ValueError:
        return None, None
    if "you pay" in text.lower():
        if price_now is None:
            return None, None
        off = round(float(price_now) - amount, 2)
        return ("money", off) if off > 0 else (None, None)
    return "money", amount


def price_of(rec):
    paid = ((rec.get("price") or {}).get("priceToPay") or {}).get("price")
    try:
        return float(paid)
    except (TypeError, ValueError):
        return None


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


# Only what the two tests need: the price with its saving basis, and enough
# of the node tree to know which shelf the product belongs on.
RESOURCES = [
    "ItemInfo.Title",
    "Images.Primary.Large",
    "BrowseNodeInfo.BrowseNodes",
    "Offers.Listings.Price",
    "OffersV2.Listings.Price",
]


def get_items(token, asins):
    body = json.dumps({
        "itemIds": asins,
        "marketplace": MARKETPLACE,
        "partnerTag": PARTNER_TAG,
        "languagesOfPreference": ["en_US"],
        "resources": RESOURCES,
    }).encode()
    req = urllib.request.Request(ITEMS_URL, data=body, headers={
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
        log("    getItems HTTP %s" % e.code)
        return [], False
    except Exception as e:
        log("    getItems failed: %s" % str(e)[:120])
        return [], False
    block = resp.get("itemsResult") or resp.get("getItemsResult")
    if block is None:
        if not resp.get("errors"):
            log("    UNRECOGNISED RESPONSE keys: " + ", ".join(sorted(resp)))
        return [], False
    return block.get("items") or [], False


def saving_percent(item):
    """How far off its own previous price Amazon says this is.

    Only savingBasis counts. Computing a was-price from anything else is how
    a deals site ends up making a false claim, so an item without one is
    simply not a sale as far as we are concerned.
    """
    for key in ("offersV2", "offers"):
        listings = ((item.get(key) or {}).get("listings") or [])
        if not listings:
            continue
        price = (listings[0].get("price") or {})
        now = (price.get("money") or {}).get("amount")
        if now is None:
            now = price.get("amount")
        basis = (price.get("savingBasis") or {})
        was = (basis.get("money") or {}).get("amount")
        if was is None:
            was = basis.get("amount")
        try:
            now_f, was_f = float(now), float(was)
        except (TypeError, ValueError):
            continue
        if was_f > now_f > 0:
            return round((was_f - now_f) / was_f * 100), now_f
    return None, None


def shelf_for(item):
    """(department, subcategory) from the product's own browse nodes."""
    try:
        sys.path.insert(0, str(ROOT / "scripts"))
        import amazon_browse_nodes as nodes
    except Exception:
        return None
    best_dept = None
    for node in ((item.get("browseNodeInfo") or {}).get("browseNodes") or []):
        chain = []
        walk = node
        while walk:
            if walk.get("displayName"):
                chain.append(walk["displayName"])
            walk = walk.get("ancestor")
        for name in chain:
            hit = nodes.lookup(name)
            if not hit:
                continue
            kind, value = hit
            if kind == "shelf":
                return value
            if kind == "department" and not best_dept:
                best_dept = value
    return (best_dept, None) if best_dept else None


def load_json(path, fallback):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return fallback


def main():
    cid = os.environ.get("AMAZON_CREATORS_CLIENT_ID")
    secret = os.environ.get("AMAZON_CREATORS_CLIENT_SECRET")
    if not (cid and secret):
        log("no Amazon credentials in the environment; nothing to do.")
        return 0

    # 1. every product Amazon says has a coupon right now
    couponed = {}
    for url in SOURCES:
        try:
            recs = records(fetch(url))
        except Exception as e:
            log("  %s -- could not read (%s)" % (url, str(e)[:80]))
            continue
        hits = 0
        for rec in recs:
            text = coupon_text(rec)
            asin = rec.get("asin")
            if not (text and asin):
                continue
            hits += 1
            couponed.setdefault(asin, {
                "text": text,
                "price_hint": price_of(rec),
                "title": rec.get("title") or "",
            })
        log("  %-58s %d records, %d with a coupon"
            % (url.replace("https://www.amazon.com", "")[:58], len(recs), hits))
        time.sleep(2)

    log("  %d products carry a coupon on Amazon's own pages" % len(couponed))
    if not couponed:
        log("  Amazon's coupon page gave nothing this run; leaving both files alone.")
        return 0

    # 2. ask Amazon what each one actually costs, and what it cost before
    token = get_token(cid, secret)
    asins = sorted(couponed)
    priced, throttled = {}, False
    for i in range(0, len(asins), BATCH):
        chunk = asins[i:i + BATCH]
        items, hit_limit = get_items(token, chunk)
        if hit_limit:
            throttled = True
            log("    Amazon refused a batch; keeping what we have.")
            break
        for item in items:
            asin = item.get("asin") or item.get("ASIN")
            if asin:
                priced[asin] = item
        time.sleep(1.2)
    log("  priced %d of them" % len(priced))

    # 3. both tests, and only both
    keep, no_sale, thin, unmapped = {}, 0, 0, 0
    for asin, found in couponed.items():
        item = priced.get(asin)
        if not item:
            thin += 1
            continue
        off, now = saving_percent(item)
        if off is None or off < MIN_OFF:
            no_sale += 1
            continue
        kind, value = coupon_value(found["text"], now if now is not None
                                   else found["price_hint"])
        if kind is None:
            thin += 1
            continue
        shelf = shelf_for(item)
        if not shelf:
            unmapped += 1
            continue
        dept, sub = shelf
        keep[asin] = {
            "text": found["text"],
            "kind": kind,
            "value": value,
            "off": off,
            "price": now,
            "category": dept,
            "subcategory": sub,
            "title": (((item.get("itemInfo") or {}).get("title") or {})
                      .get("displayValue") or found["title"])[:300],
        }

    log("  kept %d that are BOTH %d%%+ off AND carry a coupon" % (len(keep), MIN_OFF))
    log("    dropped: %d had a coupon but no real sale, %d unclear, %d no shelf"
        % (no_sale, thin, unmapped))

    # 4. into the seed, so the price engine starts tracking them
    seed = load_json(SEED, None)
    added = 0
    if isinstance(seed, dict) and isinstance(seed.get("asins"), list):
        have = {row.get("asin") for row in seed["asins"]}
        for asin, row in keep.items():
            if asin in have:
                continue
            entry = {"asin": asin, "category": row["category"]}
            if row["subcategory"]:
                entry["subcategory"] = row["subcategory"]
            seed["asins"].append(entry)
            added += 1
        if added:
            seed["counts"] = {**(seed.get("counts") or {}),
                              "total": len(seed["asins"])}
            SEED.write_text(json.dumps(seed, indent=1), encoding="utf-8")
    log("  %d new products added to the tracked list" % added)

    # 5. and into the coupon file the cards read, alongside the reader's own
    doc = load_json(COUPONS, {})
    products = doc.get("products")
    if not isinstance(products, dict):
        products = {}
    now_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    fresh = 0
    for asin, row in keep.items():
        products[asin] = {
            "text": row["text"],
            "kind": row["kind"],
            "value": row["value"],
            "seen": now_iso,
            "source": "coupon-page",
        }
        fresh += 1
    doc["products"] = products
    doc["built"] = now_iso
    doc.setdefault("maxAgeHours", 6)
    doc["lastSource"] = "coupon-page"
    COUPONS.write_text(json.dumps(doc, indent=1), encoding="utf-8")
    log("  coupon file now carries %d products (%d from this run)"
        % (len(products), fresh))

    OUT.write_text(json.dumps({
        "note": ("Products Amazon lists as having a coupon that are ALSO at "
                 "least %d%% off its own previous price. Both tests, every "
                 "run. Written by scripts/fetch-coupon-deals.py." % MIN_OFF),
        "builtAt": now_iso,
        "throttled": throttled,
        "seen": len(couponed),
        "kept": len(keep),
        "addedToSeed": added,
        "products": keep,
    }, indent=1), encoding="utf-8")
    log("  wrote %s" % OUT.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
