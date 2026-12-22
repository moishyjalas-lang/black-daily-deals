#!/usr/bin/env python3
"""Fill thin shelves with real Amazon deals, found by search.

WHY

getItems only answers about ASINs we already hold. That is why our Amazon
catalogue is 453 products: we asked about our own list. Electronics has 268
products of which 155 are Anker power stations, Laptops has ONE, Phones has
five and TVs has five. The strip MJ designed would show three tiles.

searchItems is the other half: it answers "best discounted laptops" rather than
"tell me about this ASIN". That is what fills a shelf.

Verified live on 20 Dec before this script was written. A search for "laptop"
in Electronics with minSavingPercent 15 returned ten real products at 45%, 76%,
23%, 18% and 42% off, with a totalResultCount of 1000.

WHAT IT DOES NOT DO

It does not put anything on the site. It writes data/amazon-search.json and
nothing reads that file. Placing these products on shelves is a separate pass,
done by title, and publishing them is a step after that.

THE LIMITS, AND WHY THE QUERY TABLE LOOKS LIKE IT DOES

Amazon returns ten items per request and caps a single search at ten pages --
one hundred items, however many it says exist. So one keyword cannot fill a
shelf, and a shelf is given several keywords that do not overlap much. Asking
for page eleven returns nothing; this stops at ten by design, not by accident.

minSavingPercent is set because we are a deals site: a product with no discount
is not a deal, and padding shelves with full-price stock is the thing MJ has
said not to do. Amazon's own saving percentage is used -- never one we compute
against a price we invented.

Sales rank is the honest quality signal available. The API no longer returns
star ratings or review counts, so nothing here pretends to have them.
"""
import json
import os
import pathlib
import sys
import time
import urllib.error
import urllib.request

# A connection reset at Amazon's token endpoint used to throw away the whole
# run before it had asked Amazon anything. scripts/http_retry.py waits and
# tries again for the failures that pass, and raises straight away for the
# ones that do not (a 401 is wrong credentials, not bad luck).
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from http_retry import with_retry  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "amazon-search.json"

TOKEN_URL = "https://api.amazon.com/auth/o2/token"
API_URL = "https://creatorsapi.amazon/catalog/v1/searchItems"
MARKETPLACE = "www.amazon.com"
PARTNER_TAG = "everydaybl079-20"

MIN_SAVING = 15          # a deals site: no discount, not a deal
MAX_PAGES = 10           # Amazon's own cap; page 11 returns nothing
PAUSE = 1.2
TIMEOUT = 35

RESOURCES = [
    "images.primary.large",
    "itemInfo.title",
    "itemInfo.byLineInfo",
    "itemInfo.externalIds",      # gtin, what /compare matches on
    "offersV2.listings.price",
    "offersV2.listings.availability",
    "browseNodeInfo.browseNodes",
]

# shelf -> the searches that fill it. Keywords are chosen to overlap as little
# as possible, because each one is capped at 100 items. Every shelf here is one
# the big stores agree on (see claude/electronics-research-20-dec.md); the four
# that no big store shows at this level -- drones, VR, projectors, e-bikes --
# are deliberately absent.
QUERIES = {
    ("electronics", "Computers"): [
        "laptop", "gaming laptop", "chromebook", "desktop computer",
    ],
    ("electronics", "Phones"): [
        "unlocked smartphone", "phone case", "phone charger",
    ],
    ("electronics", "Audio"): [
        "wireless earbuds", "noise cancelling headphones", "bluetooth speaker",
        "soundbar",
    ],
    ("electronics", "TVs & Home Theater"): [
        "smart tv", "4k tv", "streaming device",
    ],
    ("electronics", "Displays & Printing"): [
        "computer monitor", "gaming monitor", "printer",
    ],
    ("electronics", "Phones & Wearables"): [
        "smartwatch", "fitness tracker",
    ],
    ("electronics", "Smart Home"): [
        "smart plug", "video doorbell", "security camera",
    ],
    ("electronics", "Storage & Networking"): [
        "wifi router", "external hard drive", "usb flash drive",
    ],
}


def log(msg):
    print(f"[amazon-search] {msg}", flush=True)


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


def search(token, keywords, page):
    body = json.dumps({
        "keywords": keywords,
        "searchIndex": "Electronics",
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
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        resp = json.loads(r.read())
    # The key is "searchResult", confirmed against a live response. getItems
    # answers under "itemsResult", and reading the wrong key there cost a day
    # of believing Amazon was still reviewing our eligibility -- so an
    # unrecognised envelope is reported loudly rather than read as "no items".
    block = resp.get("searchResult") or resp.get("searchItemsResult")
    if block is None:
        if resp.get("errors"):
            return [], resp["errors"]
        log("UNRECOGNISED RESPONSE -- top-level keys: "
            + ", ".join(sorted(resp.keys())))
        return [], None
    return block.get("items") or [], resp.get("errors")


def extract(item, shelf):
    """Only what Amazon actually sent. Nothing computed, nothing invented."""
    asin = item.get("asin")
    info = item.get("itemInfo") or {}
    title = ((info.get("title") or {}).get("displayValue") or "").strip()
    if not asin or not title:
        return None

    img = (((item.get("images") or {}).get("primary") or {})
           .get("large") or {})
    listing = ((item.get("offersV2") or {}).get("listings") or [{}])[0]
    price_block = listing.get("price") or {}
    money = price_block.get("money") or {}
    basis = ((price_block.get("savingBasis") or {}).get("money") or {})
    savings = price_block.get("savings") or {}

    ext = info.get("externalIds") or {}

    def first_id(key):
        return ((ext.get(key) or {}).get("displayValues") or [None])[0]

    return {
        "id": "amz-" + asin,
        "asin": asin,
        "title": title,
        "brand": (((info.get("byLineInfo") or {}).get("brand") or {})
                  .get("displayValue")),
        "gtin": first_id("upcs") or first_id("eans") or first_id("isbns"),
        "image": img.get("url"),
        "imageWidth": img.get("width"),
        "imageHeight": img.get("height"),
        "price": money.get("amount"),
        # Amazon's own was-price. Absent means we claim no discount.
        "original_price": basis.get("amount"),
        "discount": savings.get("percentage"),
        "currency": money.get("currency"),
        "availability": (listing.get("availability") or {}).get("type"),
        "affiliate_url": item.get("detailPageURL"),
        "browseNodes": [{"id": n.get("id"), "name": n.get("displayName")
                         or n.get("contextFreeName")}
                        for n in ((item.get("browseNodeInfo") or {})
                                  .get("browseNodes") or [])],
        "store": "Amazon",
        "source": "amazon",
        "searchShelf": list(shelf),      # which search found it, for review
    }


def main():
    cid = os.environ.get("AMAZON_CREATORS_CLIENT_ID")
    secret = os.environ.get("AMAZON_CREATORS_CLIENT_SECRET")
    if not cid or not secret:
        log("no credentials in the environment. Nothing written.")
        return 0

    try:
        token = with_retry(lambda: get_token(cid, secret),
                           what="the Amazon token", log=print)
    except Exception as e:
        log(f"could not get a token: {e}. Keeping the previous file.")
        return 0

    found, errors, per_shelf = {}, [], {}
    total_queries = sum(len(v) for v in QUERIES.values())
    log(f"{len(QUERIES)} shelves, {total_queries} searches, "
        f"up to {MAX_PAGES} pages each, {MIN_SAVING}% off minimum")

    for shelf, keywords in QUERIES.items():
        before = len(found)
        for kw in keywords:
            for page in range(1, MAX_PAGES + 1):
                try:
                    items, errs = search(token, kw, page)
                except urllib.error.HTTPError as e:
                    errors.append(f"{kw} p{page}: HTTP {e.code}")
                    break
                except Exception as e:
                    errors.append(f"{kw} p{page}: {type(e).__name__}")
                    break
                if errs:
                    errors.extend(f"{kw}: {x.get('code')}" for x in errs)
                if not items:
                    break
                for it in items:
                    rec = extract(it, shelf)
                    if rec:
                        found.setdefault(rec["asin"], rec)
                time.sleep(PAUSE)
        per_shelf[" / ".join(shelf)] = len(found) - before
        log(f"  {shelf[1]:<24} +{len(found) - before}")

    if not found:
        log("found nothing. Leaving the previous file exactly as it was.")
        return 0

    priced = [r for r in found.values() if r.get("price")]
    withwas = [r for r in found.values() if r.get("original_price")]
    withimg = [r for r in found.values() if r.get("image")]

    payload = {
        "note": "Amazon products found by search, to fill thin shelves. "
                "NOTHING READS THIS FILE YET. Placement is a separate pass.",
        "fetchedAt": time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime()),
        "marketplace": MARKETPLACE,
        "partnerTag": PARTNER_TAG,
        "minSavingPercent": MIN_SAVING,
        "counts": {
            "products": len(found),
            "withPrice": len(priced),
            "withWasPrice": len(withwas),
            "withImage": len(withimg),
            "newPerShelf": per_shelf,
        },
        "errors": errors[:40],
        "items": found,
    }
    tmp = OUT.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, indent=1, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    os.replace(tmp, OUT)

    log(f"wrote {len(found)} products: {len(priced)} priced, "
        f"{len(withwas)} with a real was-price, {len(withimg)} with an image")
    if errors:
        log(f"{len(errors)} errors (first: {errors[0]})")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:                      # never fail a build
        log(f"unexpected: {type(e).__name__}: {e}. Nothing written.")
        sys.exit(0)
