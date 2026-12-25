#!/usr/bin/env python3
"""Ask Amazon which Creators API feeds this account has. Read-only.

WHY
---
MJ, 25 Dec: "Ask Amazon's API and come back tell me what happens if it has a
deal feed."

Research established that Amazon's Creators API SDK defines two feed types,
PRODUCT_FEEDS and DEALS_FEEDS, with operations ListFeeds and GetFeed, and that
Associates Program Policies (IP License 2(b)) say a data feed needs Amazon's
"express prior written approval". The feed's contents are undocumented and the
operations are absent from Amazon's public API reference.

Nobody has to guess whether we were granted it. ListFeeds answers in one
request, and it costs effectively nothing against the 8,640/day quota.

WHAT THIS DOES
--------------
Gets a token the same way the collectors do, then tries ListFeeds at the paths
the SDK and the catalog endpoint imply. It reports exactly what each returns,
including the failures, because a 403 AuthorizationFailed is itself the answer:
the operation exists and we are not approved for it.

It reads only. It downloads no feed, writes no file, and changes nothing.
"""

import json
import os
import sys
import urllib.error
import urllib.request

# Exactly what the working collectors use. I guessed this the first
# time and the run died on DNS before it reached Amazon at all.
TOKEN_URL = "https://api.amazon.com/auth/o2/token"
MARKETPLACE = "www.amazon.com"
PARTNER_TAG = "everydaybl079-20"
TIMEOUT = 45

# The catalog endpoint is https://creatorsapi.amazon/catalog/v1/searchItems,
# so feeds most likely sit beside it. The SDK names the operations ListFeeds
# and GetFeed; REST paths are usually lowerCamel. Try the plausible few and
# report each answer rather than guessing which is right.
CANDIDATES = [
    "https://creatorsapi.amazon/feeds/v1/listFeeds",
    "https://creatorsapi.amazon/catalog/v1/listFeeds",
    "https://creatorsapi.amazon/feeds/v1/ListFeeds",
]


def get_token():
    cid = os.environ.get("AMAZON_CREATORS_CLIENT_ID")
    secret = os.environ.get("AMAZON_CREATORS_CLIENT_SECRET")
    if not cid or not secret:
        sys.exit("set AMAZON_CREATORS_CLIENT_ID and AMAZON_CREATORS_CLIENT_SECRET")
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


def ask(url, token, payload):
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode(),
        headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer " + token,
            "x-marketplace": MARKETPLACE,
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")
    except urllib.error.URLError as e:
        return 0, "could not connect: %s" % e


def main():
    token = get_token()
    print("token: ok\n")

    answered = False
    for url in CANDIDATES:
        for label, payload in (
            ("no feedType (list everything we have)",
             {"marketplace": MARKETPLACE, "partnerTag": PARTNER_TAG}),
            ("feedType=DEALS_FEEDS",
             {"marketplace": MARKETPLACE, "partnerTag": PARTNER_TAG,
              "feedType": "DEALS_FEEDS"}),
        ):
            status, body = ask(url, token, payload)
            print("%s\n  %s\n  HTTP %s" % (url, label, status))
            short = body.strip()[:700]
            print("  %s\n" % (short or "(empty body)"))
            if status == 200:
                answered = True
            # A 404 means wrong path; stop trying payloads on a dead path.
            if status == 404:
                break

    print("=" * 60)
    if answered:
        print("At least one call answered 200. Read the body above: an empty")
        print("feed list means the account has no feeds; entries mean it does.")
    else:
        print("No call answered 200.")
        print("  403 AuthorizationFailed  -> the operation exists, we are NOT")
        print("                              approved. Ask Amazon for access.")
        print("  404 on every path        -> these are not the right URLs; the")
        print("                              operations are not in Amazon's")
        print("                              public reference, so the path has")
        print("                              to come from the SDK or Amazon.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
