#!/usr/bin/env python3
"""Ask Amazon's Creators API for the price and image of our Amazon products.

MJ, on the call of 18 Dec 2026: Amazon products go into the categories we
already have, mixed in with every other store, and **nothing may be able to
break the site**. So this is a build-time fetch like every other merchant --
no edge function, no code running on a page view, no extra deploy. It runs as
one step inside the CJ refresh that already goes every three hours.

WHY THIS SCRIPT EXISTS AT ALL

Amazon's operating agreement forbids storing a price or an image without API
access. That is why all 410 rows in `amazon-partners.json` carry
`"price": null, "image": null` and why the cards show a title and a link and
nothing else. Approval landed 16 Dec 2026 and the credentials were created on
the 18th, so we can finally ask.

THE FOUR THINGS THAT MUST NOT HAPPEN  (agreed on the call)

1. Amazon does not answer -> we keep the last good prices. This script will
   NEVER write an empty or partial file over a good one.
2. Refreshes fail for a whole day -> Amazon forbids showing a price older than
   24 hours, so every record carries its own `checkedAt` and the BUILDER hides
   a price once it is stale. This script does not delete old records; it marks
   how old they are and lets the builder decide. Deleting them here would lose
   the only copy we have.
3. This step errors -> it must not take the CJ refresh down with it. main()
   catches everything and returns 0. The workflow step also carries
   continue-on-error, so it is belt and braces.
4. Sales fall below 10 in 30 days -> Amazon withdraws access and every call
   returns AssociateNotEligible. That is not a bug to fix, it is a standing
   condition of the programme, so it is reported plainly and the old file is
   kept.

AMAZON'S RULES THIS OBEYS

- Images are referenced straight from Amazon's own CDN. We never copy or
  re-host them.
- Prices come from the API, never scraped, and carry the time they were read.

Request and response shapes are taken from Amazon's own reference at
affiliate-program.amazon.com/creatorsapi/docs/en-us/api-reference/operations/get-items
read 18 Dec 2026, not from memory.
"""
import json
import os
import pathlib
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

# A connection reset at Amazon's token endpoint used to throw away the whole
# run before it had asked Amazon anything. scripts/http_retry.py waits and
# tries again for the failures that pass, and raises straight away for the
# ones that do not (a 401 is wrong credentials, not bad luck).
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import amazon_budget  # noqa: E402  the shared Amazon allowance (engine + jobs)
from http_retry import with_retry  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "amazon-live.json"

# NA credentials are version 3.1, which Amazon pairs with this token endpoint.
# EU is 3.2 / api.amazon.co.uk, FE is 3.3 / api.amazon.co.jp. Ours is NA.
TOKEN_URL = "https://api.amazon.com/auth/o2/token"
API_URL = "https://creatorsapi.amazon/catalog/v1/getItems"
MARKETPLACE = "www.amazon.com"
PARTNER_TAG = "everydaybl079-20"

BATCH = 10            # Amazon's documented maximum itemIds per request
PAUSE = 1.1           # seconds between requests; a new account's quota is low
TIMEOUT = 25

RESOURCES = [
    "images.primary.large",
    "itemInfo.title",
    # The global identifiers: UPC, EAN, ISBN. The catalogue already carries a
    # gtin on 2,130 of 5,372 products, and it is the only honest way to say
    # "this is the same thing, cheaper at another shop". Title matching guesses;
    # a GTIN does not. /compare currently finds 24 matches because our shops
    # barely overlap -- Amazon, Walmart and Target sell the same goods as each
    # other, so this is the field that makes comparison real rather than a
    # novelty. Cheap to ask for now, impossible to backfill later without
    # re-reading every product.
    "itemInfo.externalIds",
    "itemInfo.byLineInfo",
    "offersV2.listings.price",
    "offersV2.listings.availability",
    "offersV2.listings.condition",
    "offersV2.listings.isBuyBoxWinner",
    "browseNodeInfo.browseNodes",
]

ASIN_RE = re.compile(r"\b(B0[A-Z0-9]{8})\b")


def log(msg: str) -> None:
    print(f"[amazon] {msg}", flush=True)


def iso_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ---------------------------------------------------------------- our ASINs

def our_asins() -> dict:
    """Every Amazon product we carry, ASIN -> where it came from.

    Two sources, both already in the repo:
      data/amazon-partners.json  ~410 rows, id like "amz-B0D8KYDSLF"
      data/amazon-picks.json     ~51 hand-picked rows with a bare `asin`
    """
    found = {}
    for name in ("amazon-partners.json", "amazon-picks.json"):
        path = ROOT / "data" / name
        if not path.exists():
            continue
        try:
            rows = json.loads(path.read_text(encoding="utf-8"))
        except Exception as e:
            log(f"could not read {name}: {e}")
            continue
        if isinstance(rows, dict):
            rows = rows.get("products") or rows.get("items") or []
        for r in rows:
            if not isinstance(r, dict):
                continue
            asin = (r.get("asin") or "").strip()
            if not asin:
                # partners rows carry it inside the id, and the affiliate URL
                # carries it too; take whichever is there.
                m = ASIN_RE.search(str(r.get("id") or "")) or \
                    ASIN_RE.search(str(r.get("affiliate_url") or r.get("url") or ""))
                asin = m.group(1) if m else ""
            if asin:
                found.setdefault(asin, name)
    return found


# ------------------------------------------------------------------- the API

def get_token(client_id: str, client_secret: str) -> str:
    body = json.dumps({
        "grant_type": "client_credentials",
        "client_id": client_id,
        "client_secret": client_secret,
        "scope": "creatorsapi::default",
    }).encode()
    req = urllib.request.Request(TOKEN_URL, data=body, method="POST",
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        payload = json.loads(r.read().decode())
    token = payload.get("access_token")
    if not token:
        raise RuntimeError("token endpoint returned no access_token")
    return token


def get_items(token: str, asins: list) -> dict:
    body = json.dumps({
        "itemIds": asins,
        "itemIdType": "ASIN",
        "languagesOfPreference": ["en_US"],
        "marketplace": MARKETPLACE,
        "partnerTag": PARTNER_TAG,
        "resources": RESOURCES,
    }).encode()
    req = urllib.request.Request(API_URL, data=body, method="POST", headers={
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "x-marketplace": MARKETPLACE,
    })
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return json.loads(r.read().decode())


# --------------------------------------------------------------- extraction

def first_price(node):
    """Find the offer price inside an item, without hard-coding a deep path.

    The documented sample response does not include an OffersV2 body, so the
    exact nesting under `offersV2` is not something this file should pretend to
    know. Walking for the first {amount, currency} pair is honest about that,
    and it keeps working if Amazon adds a level. The shape it actually finds is
    printed once per run so the path can be tightened later from real data
    rather than from a guess.
    """
    if isinstance(node, dict):
        amt = node.get("amount")
        if isinstance(amt, (int, float)):
            return {"amount": float(amt),
                    "currency": node.get("currency") or "USD",
                    "display": node.get("displayAmount")}
        for v in node.values():
            got = first_price(v)
            if got:
                return got
    elif isinstance(node, list):
        for v in node:
            got = first_price(v)
            if got:
                return got
    return None


def extract(item: dict) -> dict:
    asin = item.get("asin")
    img = (((item.get("images") or {}).get("primary") or {}).get("large") or {})
    title = (((item.get("itemInfo") or {}).get("title") or {}).get("displayValue"))
    price = first_price(item.get("offersV2"))
    nodes = []
    for n in (((item.get("browseNodeInfo") or {}).get("browseNodes")) or []):
        if isinstance(n, dict):
            nodes.append({"id": n.get("id"),
                          "name": n.get("displayName") or n.get("contextFreeName")})
    info = item.get("itemInfo") or {}
    ext = info.get("externalIds") or {}
    brand = (((info.get("byLineInfo") or {}).get("brand") or {}).get("displayValue"))

    def first_id(key):
        """externalIds comes back as {"upcs": {"displayValues": [...]}}."""
        block = ext.get(key) or {}
        vals = block.get("displayValues") or []
        return vals[0] if vals else None

    rec = {
        "asin": asin,
        "title": title,
        "brand": brand,
        # gtin is what /compare matches on. UPC first because US marketplace,
        # then EAN, then ISBN for books.
        "gtin": first_id("upcs") or first_id("eans") or first_id("isbns"),
        "image": img.get("url"),
        "imageWidth": img.get("width"),
        "imageHeight": img.get("height"),
        "detailPageURL": item.get("detailPageURL"),
        "browseNodes": nodes,
        "checkedAt": iso_now(),
    }
    if price:
        rec["price"] = price["amount"]
        rec["currency"] = price["currency"]
        if price.get("display"):
            rec["priceDisplay"] = price["display"]
    return rec


# ------------------------------------------------------------------ writing

def load_previous() -> dict:
    if not OUT.exists():
        return {}
    try:
        return json.loads(OUT.read_text(encoding="utf-8"))
    except Exception as e:
        log(f"previous file unreadable, treating as empty: {e}")
        return {}


def write_atomically(payload: dict) -> None:
    """Build beside the real file, then replace it in one move.

    A crash halfway through a plain write leaves a truncated JSON file that the
    builder would read as "no Amazon data at all". os.replace is atomic on the
    same filesystem, so the file is either entirely the old one or entirely the
    new one.
    """
    tmp = OUT.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, indent=1, sort_keys=True) + "\n",
                   encoding="utf-8")
    os.replace(tmp, OUT)


# --------------------------------------------------------------------- main

def run() -> int:
    client_id = os.environ.get("AMAZON_CREATORS_CLIENT_ID", "").strip()
    client_secret = os.environ.get("AMAZON_CREATORS_CLIENT_SECRET", "").strip()
    if not client_id or not client_secret:
        log("no credentials in the environment "
            "(AMAZON_CREATORS_CLIENT_ID / AMAZON_CREATORS_CLIENT_SECRET).")
        log("keeping whatever is already in data/amazon-live.json.")
        return 0

    asins = sorted(our_asins())
    if not asins:
        log("no Amazon ASINs found in the catalogue. Nothing to do.")
        return 0
    log(f"{len(asins)} Amazon products to look up, {BATCH} per request "
        f"= {(len(asins) + BATCH - 1) // BATCH} requests")

    previous = load_previous()
    prev_items = previous.get("items") or {}

    try:
        token = with_retry(lambda: get_token(client_id, client_secret),
                           what="the Amazon token", log=print)
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")[:300]
        log(f"could not get a token: HTTP {e.code} {detail}")
        log("keeping the previous prices. Nothing written.")
        return 0
    except Exception as e:
        log(f"could not get a token: {e}")
        log("keeping the previous prices. Nothing written.")
        return 0

    items, errors, shape_shown = {}, [], False
    budget = amazon_budget.Budget("partner-prices")
    for i in range(0, len(asins), BATCH):
        chunk = asins[i:i + BATCH]
        # The shared Amazon budget. Products not asked about keep their last
        # record below (carried forward) and age out on their own clock.
        if not budget.spend():
            log(f"Amazon budget reached at batch {i // BATCH + 1}; the rest carry forward")
            break
        try:
            resp = get_items(token, chunk)
        except urllib.error.HTTPError as e:
            detail = e.read().decode(errors="replace")[:300]
            if e.code == 429:
                budget.throttled()
            if "AssociateNotEligible" in detail:
                log("AssociateNotEligible. Either the 48-hour eligibility "
                    "review has not finished, or we are under 10 qualifying "
                    "sales in the last 30 days. This is Amazon's gate, not a "
                    "bug. Keeping the previous prices.")
                return 0
            log(f"batch {i // BATCH + 1}: HTTP {e.code} {detail}")
            errors.append(f"HTTP {e.code}")
            continue
        except Exception as e:
            log(f"batch {i // BATCH + 1}: {e}")
            errors.append(str(e))
            continue

        for err in (resp.get("errors") or []):
            # ItemNotAccessible is routine: the item is not sold through the
            # API. It is not a failure of the run.
            errors.append(f"{err.get('code')}: {err.get('message')}")

        # The key is "itemsResult", confirmed against a live response on
        # 19 Dec. This script shipped reading "itemResults", which never
        # exists, so every run reported "no items returned" with zero errors
        # while Amazon was answering perfectly -- and it looked exactly like
        # the eligibility review still being open.
        #
        # Both spellings are accepted because one of them was wrong once
        # already, and an unrecognised envelope now says so loudly instead of
        # looking like an empty catalogue. Silence was the whole problem.
        block = resp.get("itemsResult") or resp.get("itemResults") or {}
        got = block.get("items") or []
        if not got and not resp.get("errors") and resp:
            log("UNRECOGNISED RESPONSE -- top-level keys: "
                + ", ".join(sorted(resp.keys())))
        if got and not shape_shown:
            # Printed once so the real OffersV2 nesting can be read off a live
            # run instead of guessed at. See first_price().
            log("first item keys: " + ", ".join(sorted(got[0].keys())))
            shape_shown = True
        for item in got:
            rec = extract(item)
            if rec.get("asin"):
                items[rec["asin"]] = rec
        time.sleep(PAUSE)

    # RULE 1. A run that came back with nothing must not wipe good data.
    if not items:
        log(f"no items returned ({len(errors)} errors). "
            "Keeping the previous file exactly as it was.")
        return 0

    # Carry forward anything this run did not cover, so one bad batch does not
    # silently drop products that were fine yesterday. Their own checkedAt
    # stays old, which is what makes the builder hide them after 24 hours.
    carried = 0
    for asin, old in prev_items.items():
        if asin not in items:
            items[asin] = old
            carried += 1

    priced = sum(1 for r in items.values() if r.get("price") is not None)
    imaged = sum(1 for r in items.values() if r.get("image"))
    write_atomically({
        "note": "Written by scripts/fetch-amazon-prices.py from Amazon's "
                "Creators API. Every record carries its own checkedAt: a price "
                "more than 24 hours old must not be displayed, per Amazon's "
                "operating agreement. Images are referenced from Amazon's CDN "
                "and never copied.",
        "fetchedAt": iso_now(),
        "marketplace": MARKETPLACE,
        "partnerTag": PARTNER_TAG,
        "counts": {"asins": len(items), "withPrice": priced,
                   "withImage": imaged, "carriedForward": carried},
        "errors": errors[:50],
        "items": items,
    })
    log(f"wrote {len(items)} records: {priced} with a price, {imaged} with an "
        f"image, {carried} carried forward from the previous run")
    if errors:
        log(f"{len(errors)} item-level errors (ItemNotAccessible is routine)")
    return 0


def main() -> int:
    # RULE 3. Whatever happens in here, this step must not fail the CJ refresh.
    try:
        return run()
    except Exception as e:
        log(f"STEP FAILED, and deliberately not failing the build: {e!r}")
        log("the previous data/amazon-live.json is untouched.")
        return 0


if __name__ == "__main__":
    sys.exit(main())
