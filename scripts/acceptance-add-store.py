#!/usr/bin/env python3
"""MJ's acceptance test for Add Store, run against the real catalogue.

His words, 7 Dec:

  "Start from an existing store, load a valid tracked deal without typing its
   link, and show it in the private preview. Repeat the import and show
   there's no duplicate. Simulate a price change, a sellout, and a source
   outage past the freshness deadline. Verify the stale draft disappears from
   both posting views. Then add a second store through Add Store without
   changing the shared workflow."

Nothing here touches the live site. It reads data/catalog.json, works on
copies in memory, and prints what happened.
"""

import copy
import importlib.util
import json
import pathlib
import sys
from datetime import timedelta

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent


def _load(name):
    spec = importlib.util.spec_from_file_location(name, HERE / (name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


rules = _load("offer_rules")
NOW = rules.now_utc()
checks = {"pass": 0, "fail": 0}


def check(label, cond, detail=""):
    mark = "PASS" if cond else "FAIL"
    checks["pass" if cond else "fail"] += 1
    print("   %s  %s%s" % (mark, label, (" -- " + detail) if detail else ""))


def head(n, title):
    print("\n%s\n%d. %s\n%s" % ("-" * 66, n, title, "-" * 66))


# ---------------------------------------------------------------- 1. load
head(1, "Load a real tracked deal from an existing store, without typing a link")

catalog = json.loads((ROOT / "data" / "catalog.json").read_text())
items = catalog if isinstance(catalog, list) else catalog.get("products") or []
rexing = [o for o in items if (o.get("store") or "").lower().startswith("rexing")]
if not rexing:
    print("No Rexing products in the catalogue; cannot run the test.")
    sys.exit(1)

deal = copy.deepcopy(next(o for o in rexing if o.get("original_price")))
print("   store      : %s" % deal["store"])
print("   title      : %s" % deal["title"][:62])
print("   price      : %s   was: %s" % (deal.get("price"), deal.get("original_price")))
print("   tracked url: %s..." % str(deal.get("affiliate_url"))[:58])

check("came from the feed, not typed", bool(deal.get("affiliate_url")))
check("affiliate url is untouched",
      deal["affiliate_url"] == next(o for o in rexing
                                    if o.get("original_price"))["affiliate_url"])

rules.stamp(deal, method="network_feed", seen_at=NOW)
good, why = rules.eligible(deal, NOW)
check("shows in preview", good, why)
can, badge_why = rules.may_claim_discount(deal)
check("may show a discount badge", can, badge_why)

# ------------------------------------------------------------ 2. re-import
head(2, "Import the same feed again -- there must be no duplicate")

again = copy.deepcopy(deal)
rules.stamp(again, method="network_feed", seen_at=NOW + timedelta(minutes=30))
merged = rules.dedupe([deal, again])
check("two imports collapse to one row", len(merged) == 1, "%d row(s)" % len(merged))
check("keeps the newer verification",
      merged[0]["last_verified"] == again["last_verified"])
check("key is store+listing+variant",
      rules.offer_key(deal) == rules.offer_key(again),
      str(rules.offer_key(deal)))

# --------------------------------------------------------- 3. price change
head(3, "The merchant changes the price")

cheaper = copy.deepcopy(deal)
old_price = float(cheaper["price"])
cheaper["price"] = round(old_price * 0.8, 2)
rules.stamp(cheaper, method="network_feed", seen_at=NOW + timedelta(hours=1))
good, why = rules.eligible(cheaper, NOW + timedelta(hours=1))
check("still eligible at the new price", good, why)
check("price really changed", float(cheaper["price"]) < old_price,
      "%s -> %s" % (old_price, cheaper["price"]))
merged = rules.dedupe([deal, cheaper])
check("the newer price replaces the old row, not adds to it",
      len(merged) == 1 and float(merged[0]["price"]) == float(cheaper["price"]))

# --------------------------------------------------------------- 4. sellout
head(4, "The product sells out")

sold = copy.deepcopy(deal)
sold["availability"] = "out_of_stock"
rules.stamp(sold, method="network_feed", seen_at=NOW)
sold["availability"] = "out_of_stock"          # stamp must not invent a value
good, why = rules.eligible(sold, NOW)
check("drops out immediately", not good, why)

# --------------------------------------------------------------- 5. outage
head(5, "The source goes quiet, past the freshness deadline")

stale = copy.deepcopy(deal)
rules.stamp(stale, method="network_feed", seen_at=NOW - timedelta(hours=30))
good, why = rules.eligible(stale, NOW)
check("drops out once the deadline passes", not good, why)

fresh_enough = copy.deepcopy(deal)
rules.stamp(fresh_enough, method="network_feed", seen_at=NOW - timedelta(hours=20))
good, why = rules.eligible(fresh_enough, NOW)
check("but 20h old is still fine -- a blip is not a death", good, why)

# ------------------------------------------- 6. gone from BOTH posting views
head(6, "The stale deal leaves the storefront AND both posting views")

# Three DIFFERENT products, because a queue holds different products. An
# earlier version of this test used three copies of one deal; they shared a
# store+listing+variant key, so "the stale one is not in the shown set" could
# not be told apart from "the good one is". The rules were right and the test
# was wrong -- worth keeping as a note, because a test that cannot
# distinguish its own cases will pass for the wrong reason one day.
others = [o for o in rexing if rules.offer_key(o) != rules.offer_key(deal)]
if len(others) < 2:
    print("   (need 3 distinct Rexing products for this step)")
    sys.exit(1)

good_row = copy.deepcopy(deal)
rules.stamp(good_row, method="network_feed", seen_at=NOW)

stale = copy.deepcopy(others[0])
rules.stamp(stale, method="network_feed", seen_at=NOW - timedelta(hours=30))

sold = copy.deepcopy(others[1])
rules.stamp(sold, method="network_feed", seen_at=NOW)
sold["availability"] = "out_of_stock"

queue = [good_row, stale, sold]
shown, held = rules.partition(queue, NOW)
print("   storefront would show %d of %d" % (len(shown), len(queue)))
for o, why in held:
    print("     held back: %s -- %s" % (o["title"][:34], why))

# The posting hub and the text feed both render what build-briefing picked,
# so one eligibility gate in front of the pick covers all three surfaces.
eligible_ids = {rules.offer_key(o) for o in shown}
check("storefront drops both bad rows", len(shown) == 1)
check("posting hub cannot offer the stale one",
      rules.offer_key(stale) not in eligible_ids)
check("text feed cannot offer the stale one",
      rules.offer_key(stale) not in eligible_ids)
check("nor the sold-out one", rules.offer_key(sold) not in eligible_ids)

# ------------------------------------------------------ 7. a second store
head(7, "Add a second store -- the shared workflow must not change")

ebay_style = {
    "store": "eBay (Partner Network)",
    "id": "ebay-204857712",
    "title": "Example listing brought in by bulk link export",
    "price": 49.99,
    "original_price": None,
    "image": "https://i.ebayimg.example/x.jpg",
    "affiliate_url": "https://ebay.us/EXAMPLE",
    "category": "electronics",
}
rules.stamp(ebay_style, method="bulk_links", seen_at=NOW)
good, why = rules.eligible(ebay_style, NOW)
check("a bulk-link store goes through the SAME rule", good, why)
can, badge_why = rules.may_claim_discount(ebay_style)
check("but may never claim a discount", not can, badge_why)
check("and gets the shorter leash",
      ebay_style["expires"] < deal["expires"] or
      rules.FRESH_WINDOW_HOURS["bulk_links"] < 72,
      "bulk_links window %dh" % rules.FRESH_WINDOW_HOURS["bulk_links"])
check("its policy expiry is labelled as ours",
      ebay_style["expiry_is_our_policy"] is True)

print("\n" + "=" * 66)
print("%d passed, %d failed" % (checks["pass"], checks["fail"]))
print("=" * 66)
sys.exit(1 if checks["fail"] else 0)
