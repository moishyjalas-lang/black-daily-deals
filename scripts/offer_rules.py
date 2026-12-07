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
