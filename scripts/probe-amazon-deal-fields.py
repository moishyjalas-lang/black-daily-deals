#!/usr/bin/env python3
"""Ask Amazon for the deal resources and print what actually comes back.

Takes the ten biggest live discounts we know of -- a deal badge, if Amazon
publishes one, is far likelier to be on those than on a random ASIN -- and
asks for every offers resource the documentation names, one at a time so a
resource Amazon rejects does not take the whole request down with it.
"""
import json
import os
import sys
import urllib.error
import urllib.request

TOKEN_URL = "https://api.amazon.com/auth/o2/token"
API_URL = "https://creatorsapi.amazon/catalog/v1/getItems"
MARKET = "www.amazon.com"
TAG = "everydaybl079-20"

BASE = ["itemInfo.title", "offersV2.listings.price"]
# Each asked for on its own: an unknown resource name is rejected with the
# whole request, so a list of guesses tested together tells you nothing.
CANDIDATES = [
    "offersV2.listings.availability",
    "offersV2.listings.condition",
    "offersV2.listings.dealDetails",
    "offersV2.listings.isBuyBoxWinner",
    "offersV2.listings.loyaltyPoints",
    "offersV2.listings.merchantInfo",
    "offersV2.listings.type",
    "offersV2.listings.promotions",
    "offersV2.listings.deliveryInfo",
]


def token(cid, secret):
    body = json.dumps({"grant_type": "client_credentials", "client_id": cid,
                       "client_secret": secret,
                       "scope": "creatorsapi::default"}).encode()
    req = urllib.request.Request(TOKEN_URL, data=body,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())["access_token"]


def ask(tok, asins, resources):
    body = json.dumps({
        "itemIds": asins, "itemIdType": "ASIN", "marketplace": MARKET,
        "partnerTag": TAG, "languagesOfPreference": ["en_US"],
        "resources": resources,
    }).encode()
    req = urllib.request.Request(API_URL, data=body, headers={
        "Authorization": "Bearer " + tok, "Content-Type": "application/json",
        "x-marketplace": MARKET})
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.loads(r.read())


def walk(node, path="", out=None, depth=0):
    """Every leaf path in the response, so nothing is missed by not knowing
    its name in advance."""
    if out is None:
        out = {}
    if depth > 7:
        return out
    if isinstance(node, dict):
        for k, v in node.items():
            walk(v, path + "." + k if path else k, out, depth + 1)
    elif isinstance(node, list):
        if node:
            walk(node[0], path + "[]", out, depth + 1)
    else:
        out[path] = node
    return out


def main():
    cid = (os.environ.get("AMZ_ID") or "").strip()
    secret = (os.environ.get("AMZ_SECRET") or "").strip()
    if not cid or not secret:
        sys.exit("::error::no Amazon credentials in the environment")
    tok = token(cid, secret)

    asins = [a["asin"] for a in
             json.load(open("data/amazon-asins.json"))["asins"][:10]]
    print("asking about %d ASINs" % len(asins))

    print("\n=== which resources Amazon accepts ===")
    good = list(BASE)
    for res in CANDIDATES:
        try:
            ask(tok, asins[:2], BASE + [res])
            print("  ACCEPTED  %s" % res)
            good.append(res)
        except urllib.error.HTTPError as e:
            detail = e.read().decode(errors="replace")[:150].replace("\n", " ")
            print("  rejected  %-42s %s %s" % (res, e.code, detail))
        except Exception as e:
            print("  rejected  %-42s %s" % (res, e))

    print("\n=== every field that comes back, with the resources it accepts ===")
    try:
        resp = ask(tok, asins, good)
    except Exception as e:
        print("  the full request failed: %s" % e)
        return 0
    items = (resp.get("itemsResult") or resp.get("itemResults") or {}).get("items") or []
    print("  %d items returned" % len(items))
    seen = {}
    for it in items:
        for k, v in walk(it).items():
            seen.setdefault(k, []).append(v)
    for k in sorted(seen):
        vals = [v for v in seen[k] if v not in (None, "", [])]
        example = repr(vals[0])[:60] if vals else "(always empty)"
        print("  %-58s %2d/%d  %s" % (k, len(vals), len(items), example))

    print("\n=== anything that looks like a deal, a badge or a countdown ===")
    hits = [k for k in seen if any(w in k.lower() for w in
            ("deal", "badge", "promo", "percentclaimed", "claimed", "end",
             "lightning", "savings", "type"))]
    print("  " + ("\n  ".join(sorted(hits)) if hits else "nothing"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
