#!/usr/bin/env python3
"""The stores screen: every store we have, with three SEPARATE statuses.

WHY THREE STATUSES AND NOT ONE
------------------------------
Because collapsing them is how this project keeps misleading itself.

  * Amazon Associates is APPROVED and earns on links -- and its product API
    needs 10 qualifying sales in a rolling 30 days, which we do not have. So
    "approved" is true and "we can pull products" is false, at the same time.
  * eBay Partner Network is APPROVED with a live campaign 5339254662 -- and
    has no product feed at all. Tracked links, no catalogue.
  * Banggood issued us a working key pair -- and returns "Not have permission"
    until their team enables API access.

On 7 Dec a letter to a partner nearly claimed four working product sources
when two of them feed nothing. One number on a screen cannot carry that. So
every store gets three, and they are allowed to disagree:

  tracking   -- can we earn a commission on a click right now?
  data       -- can we pull products automatically right now?
  freshness  -- can we re-check price and stock automatically right now?

A store can be ready to earn and unable to supply a single product. That is
normal, and the screen has to say so.

EVIDENCE, NOT ASSERTION
-----------------------
Statuses are derived from what is actually true on disk, so this file cannot
drift from reality the way a hand-kept list does:

  * data -- counted from data/catalog.json, the file the site really reads
  * tracking -- from data/stores-tracking.json, the one hand-kept part,
    because approval lives in an email and nowhere else we can read
  * freshness -- from whether the offers carry last_verified, which most do
    not yet

NOTHING HERE TOUCHES THE LIVE SITE. It writes data/stores-screen.json and nothing
else.
"""

import collections
import json
import pathlib
import sys
from datetime import datetime, timezone

ROOT = pathlib.Path(__file__).resolve().parent.parent
CATALOG = ROOT / "data" / "catalog.json"
TRACKING = ROOT / "data" / "stores-tracking.json"
OUT = ROOT / "data" / "stores-screen.json"   # NOT stores.json: that is the registry

# How a source can connect. Deliberately small and honest.
METHODS = {
    "network_feed": "Affiliate network product feed (CJ, Rakuten)",
    "merchant_file": "Merchant-supplied CSV or XML file",
    "official_api": "The merchant's own API",
    "bulk_links": "Bulk affiliate-link export (eBay Partner Network)",
    "links_only": "Tracked links only, no product data",
}


def load(path, default):
    try:
        return json.loads(path.read_text())
    except FileNotFoundError:
        return default
    except Exception as exc:
        print("could not read %s: %s" % (path.name, exc), file=sys.stderr)
        return default


def catalogue_facts():
    """What each store actually supplies, counted from the live catalogue."""
    data = load(CATALOG, [])
    items = data if isinstance(data, list) else (data.get("products") or [])
    per = collections.defaultdict(lambda: {
        "products": 0, "with_was_price": 0, "with_last_verified": 0,
        "with_availability": 0, "with_expiry": 0, "network": None,
    })
    for p in items:
        store = p.get("store") or "(unnamed)"
        s = per[store]
        s["products"] += 1
        s["network"] = s["network"] or p.get("source")
        if p.get("original_price"):
            s["with_was_price"] += 1
        if p.get("last_verified"):
            s["with_last_verified"] += 1
        if p.get("availability"):
            s["with_availability"] += 1
        if p.get("expires"):
            s["with_expiry"] += 1
    return per


def verdict(tracking_ok, products, verified):
    """Ready / Preview only / Needs access, with a reason a person can read."""
    if not tracking_ok:
        return ("needs_access",
                "No approved affiliate account, so a click would earn nothing.")
    if products == 0:
        return ("needs_access",
                "Approved to earn, but no product source we can pull from. "
                "Links can be made by hand; the catalogue cannot fill itself.")
    if verified == 0:
        return ("preview_only",
                "%d products load, but none carry a verified time, so price "
                "and stock cannot be re-checked. Safe to preview, not to "
                "publish as verified." % products)
    return ("ready", "%d products, %d re-checkable." % (products, verified))


def main():
    facts = catalogue_facts()
    tracking = load(TRACKING, {})
    if not tracking:
        print("no data/stores-tracking.json -- every store will read as "
              "unapproved. Create it to record which accounts are live.",
              file=sys.stderr)

    stores = []
    for name in sorted(set(facts) | set(tracking)):
        f = facts.get(name, {"products": 0, "with_was_price": 0,
                             "with_last_verified": 0, "with_availability": 0,
                             "with_expiry": 0, "network": None})
        t = tracking.get(name, {})
        state, why = verdict(bool(t.get("approved")), f["products"],
                             f["with_last_verified"])
        stores.append({
            "store": name,
            "network": t.get("network") or f["network"],
            "method": t.get("method") or ("network_feed" if f["network"] else None),
            "state": state,
            "reason": why,
            # the three statuses, kept apart on purpose
            "tracking": "approved" if t.get("approved") else "not_approved",
            "data": ("live" if f["products"] else "none"),
            "freshness": ("checked" if f["with_last_verified"] else "unchecked"),
            "products": f["products"],
            "with_was_price": f["with_was_price"],
            "with_last_verified": f["with_last_verified"],
            "note": t.get("note", ""),
        })

    live = sum(1 for s in stores if s["state"] == "ready")
    out = {
        "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "methods": METHODS,
        "counts": {
            "stores": len(stores),
            "ready": live,
            "preview_only": sum(1 for s in stores if s["state"] == "preview_only"),
            "needs_access": sum(1 for s in stores if s["state"] == "needs_access"),
            "products": sum(s["products"] for s in stores),
        },
        "stores": stores,
    }
    OUT.write_text(json.dumps(out, indent=1))

    print("%-28s %-11s %-9s %-10s %7s %7s" %
          ("STORE", "TRACKING", "DATA", "FRESHNESS", "PRODS", "WAS-PR"))
    for s in sorted(stores, key=lambda x: -x["products"]):
        print("%-28s %-11s %-9s %-10s %7d %7d" % (
            s["store"][:28], s["tracking"], s["data"], s["freshness"],
            s["products"], s["with_was_price"]))
    c = out["counts"]
    print("\n%d stores: %d ready, %d preview only, %d need access"
          % (c["stores"], c["ready"], c["preview_only"], c["needs_access"]))
    print("wrote %s" % OUT.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
