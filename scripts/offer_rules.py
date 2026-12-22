#!/usr/bin/env python3
"""One rule for whether a deal may be shown, anywhere.

WHY ONE RULE
------------
A deal appears in three places: the storefront, the posting hub, and the
plain-text feed. Today the storefront decides for itself and
build-briefing.py decides for the other two. Two rules that must agree and
nothing making them. When a deal sells out, the rule that drops it has to be
the same rule in every queue, or a dead deal keeps being posted after it has
vanished from the site.

WHY THE FIELDS DID NOT EXIST
----------------------------
Checked on 7 Dec: the catalogue's 2,366 offers carry price, image, title,
store and category -- and no availability, no last-verified time and no
expiry. So nothing could expire, because nothing recorded when it was last
true. That is why every store reads "preview only" on the stores screen.

WHAT IS FACT AND WHAT IS POLICY
-------------------------------
Kept apart on purpose, because MJ's standing rule is never to guess a value
a merchant did not supply:

  last_verified  FACT. The moment an importer actually saw this offer in a
                 feed or API response. Not an estimate.
  availability   FACT, or absent. Only ever what the source said. A feed
                 that does not mention stock leaves this None; it never
                 becomes "in stock" because the row existed.
  expires        POLICY, and labelled as such. How long we are willing to
                 keep showing something we have not re-checked. A merchant
                 end-date always wins over our window when the feed gives
                 one.

The windows differ by how the offer arrived, because the methods differ in
how fast they can go stale and how quickly we would notice:

  network_feed   A CJ or Rakuten feed we re-pull every few hours. If a row
                 stops appearing we know within one refresh, so a day is a
                 fair window.
  official_api   Same, when a merchant API is live.
  merchant_file  A file sent to us; nobody re-sends it on a schedule.
  bulk_links     eBay's Bulk Link Generator. It mints tracked links and
                 verifies NOTHING -- not price, not stock. The short window
                 is the whole safety net, and these rows must never be
                 labelled verified.
  links_only     A hand-made link. Same reasoning, shortest leash.
"""

from datetime import datetime, timedelta, timezone

# Hours we will keep showing an offer we have not seen again.
FRESH_WINDOW_HOURS = {
    "network_feed": 24,
    "official_api": 24,
    "merchant_file": 72,
    "bulk_links": 48,
    "links_only": 48,
}
DEFAULT_WINDOW_HOURS = 24

# Availability values that mean "do not show this".
GONE = {"out_of_stock", "sold_out", "unavailable", "discontinued", "ended"}


def now_utc():
    return datetime.now(timezone.utc)


def _parse(value):
    if not value:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    try:
        text = str(value).strip().replace("Z", "+00:00")
        parsed = datetime.fromisoformat(text)
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def stamp(offer, method="network_feed", seen_at=None, merchant_expires=None):
    """Record when this offer was last actually seen, and when we stop trusting it.

    Call it at import time, once per offer, with the real moment the source
    answered. Returns the same dict, changed in place.

    `merchant_expires` is the feed's own end date when it supplies one. It
    always wins, in both directions: a merchant sale ending in two hours must
    not be shown for a day because our window is longer.
    """
    seen = _parse(seen_at) or now_utc()
    offer["last_verified"] = seen.isoformat(timespec="seconds")
    offer["verified_by"] = method

    window = FRESH_WINDOW_HOURS.get(method, DEFAULT_WINDOW_HOURS)
    ours = seen + timedelta(hours=window)
    theirs = _parse(merchant_expires)
    offer["expires"] = (min(ours, theirs) if theirs else ours).isoformat(
        timespec="seconds")
    # Said out loud so nothing downstream mistakes our deadline for a
    # merchant's promise.
    offer["expiry_is_our_policy"] = theirs is None

    # availability is only ever what the source said. Absent stays absent.
    if "availability" not in offer:
        offer["availability"] = None
    return offer


def eligible(offer, at=None):
    """May this offer be shown anywhere right now? Returns (bool, reason).

    The reason is returned rather than logged because the preview has to say
    why something was held back, and "held back" with no reason is how a
    rule stops being trusted and starts being worked around.
    """
    at = at or now_utc()

    price = offer.get("price")
    if not price or float(price) <= 0:
        return False, "no price"

    avail = (offer.get("availability") or "").strip().lower()
    if avail in GONE:
        return False, "source says %s" % avail.replace("_", " ")

    seen = _parse(offer.get("last_verified"))
    if seen is None:
        return False, ("never verified -- no last_verified, so there is no "
                       "moment at which this was known to be true")

    expires = _parse(offer.get("expires"))
    if expires is None:
        return False, "no expiry set"
    if at >= expires:
        late = at - expires
        hours = int(late.total_seconds() // 3600)
        return False, ("past its freshness deadline by %dh -- not re-checked "
                       "since %s" % (hours, seen.isoformat(timespec="minutes")))

    return True, "verified %s, good until %s" % (
        seen.isoformat(timespec="minutes"), expires.isoformat(timespec="minutes"))


def may_claim_discount(offer):
    """Separate from eligibility, and deliberately stricter.

    An offer can be perfectly showable and still have no right to a
    strikethrough. A was-price we cannot stand behind is the FTC's
    "fictitious former price", and the EU needs the lowest price of the
    previous 30 days. So the discount badge needs its own gate.
    """
    was = offer.get("original_price")
    now = offer.get("price")
    if not was or not now:
        return False, "no previous price from the source"
    try:
        if float(was) <= float(now):
            return False, "previous price is not higher"
    except (TypeError, ValueError):
        return False, "prices are not numbers"
    if offer.get("verified_by") in ("bulk_links", "links_only"):
        return False, ("arrived as a tracked link only, so no price here was "
                       "ever verified")
    return True, "previous price supplied by the source"


# --- MJ's one rule at the door: 15% off or it does not get in -----------
#
# "Fifteen percent off today, or it does not get on the site." One rule for
# every store, and everything above it -- 50, 80, free -- is included.
#
# MEASURED BEFORE IT WAS WIRED IN, 21 Dec. Applied to the 5,354-product
# catalogue of that day the floor kept 772 and dropped 4,582. That is not
# the rule being harsh; it is the data being absent:
#
#     no original_price supplied at all   4,212  (78.7% of the catalogue)
#     genuinely under 15% off               383
#
# Of the 1,142 offers that DO carry a was-price, 759 -- two thirds -- already
# clear 15%. So the floor mostly rejects feeds that never send a previous
# price: FragranceNet (1,500 rows), Giftcards.com (823), Waterdrop, Budget
# Pet Care, Tech For Less and Flowers Fast each qualify ZERO products, not
# because their prices are bad but because their feed has no was-price field
# we are allowed to infer one from.
#
# Guessing one is out: a was-price we cannot stand behind is the FTC's
# "fictitious former price", which is exactly what may_claim_discount above
# already refuses to do.
#
# So the floor ships OFF, per store, and a store is switched on only once its
# feed is confirmed to carry real was-prices. This is the same path the
# freshness rule took in build-catalog.py: written, measured, left off until
# the data supported it, then turned on against a live count. Turning it on
# globally today would have emptied the site, and it would have looked like
# the rule working.
MIN_DISCOUNT = 15.0

# Stores whose feed is confirmed to supply a real previous price. Only these
# are measured against the floor; everything else is let through untouched
# and flagged by report_discount_coverage() below, so the gap stays visible
# instead of being silently tolerated.
FLOOR_ENFORCED_STORES = frozenset({
    # Switched on 21 Dec against their own measured numbers, not a guess.
    # A store joins this set when ~every row it sends carries a real
    # previous price, so the floor judges its PRICING and never its feed.
    "Perfumania.com",   # 386 of 400 rows priced (96.5%); 322 clear 15%
    "Geekbuying",       # 255 of 259 rows priced (98.5%);  54 clear 15%
})


def discount_of(offer):
    """Percent off, or None when the source never gave us a was-price.

    None and 0 are different and must stay different. 0 means the source
    said the price has not moved. None means the source said nothing, and a
    rule that treats silence as zero is a rule that deletes other people's
    products over a missing field.
    """
    # The PRICES win whenever we hold both of them. A merchant's own
    # `discount` field is their claim; price and original_price are the
    # fact, and they are what the shopper sees on the card.
    #
    # Found live on 21 Dec: six rows from Perfumania and Geekbuying passed
    # a 15% floor on a stated "15" while their own prices computed to 14.52
    # to 14.95 -- $17.95 from $21.00 is 14.5% off, however the feed rounds
    # it. Badging that as 15% is an overstated saving next to two prices
    # that disprove it, which is the same fictitious-former-price problem
    # may_claim_discount already refuses, pointed the other way.
    #
    # The stated field is still used where no arithmetic is possible: an
    # Amazon row stores no prices by licence, so there the merchant's figure
    # is the only figure there is.
    ok, _why = may_claim_discount(offer)
    if not ok:
        stated = offer.get("discount")
        if stated not in (None, ""):
            try:
                return float(stated)
            except (TypeError, ValueError):
                pass
        return None
    try:
        was, now = float(offer["original_price"]), float(offer["price"])
    except (TypeError, ValueError, KeyError):
        return None
    if was <= 0 or now <= 0 or was <= now:
        return None
    return (was - now) / was * 100.0


def meets_floor(offer, floor=MIN_DISCOUNT, enforced=None):
    """Does this offer clear the door? Returns (bool, reason).

    A store outside `enforced` always passes, so switching the rule on is a
    per-store decision backed by that store's own numbers.
    """
    enforced = FLOOR_ENFORCED_STORES if enforced is None else enforced
    store = (offer.get("store") or "").strip()
    if store not in enforced:
        return True, "floor not enforced for %s yet" % (store or "unknown store")
    off = discount_of(offer)
    if off is None:
        return False, "no previous price from the source, so no discount to judge"
    if off < floor:
        return False, "%.0f%% off, under the %.0f%% floor" % (off, floor)
    return True, "%.0f%% off" % off


def strip_claim(offer):
    """The same product, with the discount CLAIM removed. Price kept.

    MJ, 22 Dec, on the stores that send no previous price: "Or just good
    prices, you know what I mean?" -- keep the product, show the price, make
    no claim about a saving. That answer turns out to be the right rule for a
    much bigger problem than the one he was asked about.

    Until now an offer under the 15% floor was DROPPED from the catalogue:
    5,354 products became 5,065. That was the blunt reading of "15% off or it
    does not get in", and it is why the floor could only ever be switched on
    for two stores of twenty-three -- turning it on everywhere would have cut
    the catalogue to 772, so it stayed off almost everywhere and 88 under-floor
    rows kept their badges, which is the exact thing the floor exists to stop.

    Dropping the product was never what the rule needed. What must not survive
    is the CLAIM: the "% off" badge and the crossed-out was-price. A full price
    honestly shown is not a lie, it is just not a deal. So the claim comes off
    and the product stays, which means the floor can finally apply to every
    store at once without costing a single product.

    original_price and discount are removed rather than zeroed. Every card
    builder on the site already treats a missing was-price as "print the price
    and nothing else", because that is how the no-was-price stores have always
    rendered -- so this needs no change in any template, and a zero would have
    been read as a real 0% claim.
    """
    out = dict(offer)
    out.pop("original_price", None)
    out.pop("discount", None)
    # A breadcrumb for anyone reading the data later, so a stripped row is
    # distinguishable from a store that never sent a was-price at all.
    out["claim_stripped"] = True
    return out


def report_discount_coverage(offers, floor=MIN_DISCOUNT):
    """Per store: how many rows carry a was-price, and how many clear the floor.

    This is what says when a store is ready to be added to
    FLOOR_ENFORCED_STORES, rather than it being a judgement call.
    """
    rows = {}
    for o in offers:
        store = (o.get("store") or "unknown").strip()
        r = rows.setdefault(store, {"total": 0, "priced": 0, "clears": 0})
        r["total"] += 1
        off = discount_of(o)
        if off is None:
            continue
        r["priced"] += 1
        if off >= floor:
            r["clears"] += 1
    return rows


def offer_key(offer):
    """store + listing + variant, as the spec asks. Stable across re-imports.

    The catalogue's own `id` already encodes the merchant's SKU, so it is the
    listing identity when nothing better is supplied. Falling back to the
    title would be wrong: two sizes of the same perfume share a title and are
    different offers, and a merchant who re-words a title would create a
    duplicate of something we already have.
    """
    store = (offer.get("store") or "").strip().lower()
    listing = (offer.get("listing_id") or offer.get("id") or "").strip().lower()
    variant = (offer.get("variant") or offer.get("mpn") or "").strip().lower()
    return (store, listing, variant)


def dedupe(offers):
    """Keep the most recently verified row for each store+listing+variant."""
    best = {}
    for o in offers:
        k = offer_key(o)
        seen = _parse(o.get("last_verified"))
        prev = best.get(k)
        if prev is None or (seen and (_parse(prev.get("last_verified")) or seen) <= seen):
            best[k] = o
    return list(best.values())


def partition(offers, at=None):
    """Split into (shown, held_back) where held_back carries its reason."""
    at = at or now_utc()
    shown, held = [], []
    for o in offers:
        good, why = eligible(o, at)
        (shown if good else held).append((o, why) if not good else o)
    return shown, held
