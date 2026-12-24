#!/usr/bin/env python3
"""The deal score -- job 4 of the twelve. Python side.

The twin of js/deal-score.js. Jobs 6 and 7 -- the home-page picker and the
auto-poster -- both have to choose "the day's top-scoring items", and both run
server-side, so the rule has to exist in Python as well as in the browser.

    score = percent_off * sqrt(dollars_saved)

Why that shape, why star rating is missing, and the worked examples are all
written out at the top of js/deal-score.js. Not repeated here, because two
copies of a rationale drift apart and then nobody knows which is current. One
thing does belong in both: the square root is what stops dollars swamping the
ranking, so a 10%-off $2,000 laptop does not head every shelf.

scripts/test_deal_score.py runs this and the JS side over the same cases and
fails if they disagree.

Unlike the browser, this side usually HAS the real prices rather than a
rounded data-off, so score_offer() works from price and original_price
directly. score() takes the same (percent, price) pair the cards carry, so
both entry points exist and agree.
"""
from __future__ import annotations

import math
from datetime import datetime, timezone

NO_DEAL = -1.0


def score(off_percent, price) -> float:
    """Score from a percentage and the price now -- the card's two numbers."""
    try:
        off = float(off_percent)
        p = float(price)
    except (TypeError, ValueError):
        return NO_DEAL
    if not (0 < off < 100) or p <= 0:
        return NO_DEAL
    saved = p * off / (100.0 - off)
    return off * math.sqrt(saved)


def has_ended(row) -> bool:
    """True once Amazon's own end time for this deal has passed.

    Our cached price can outlive the deal by most of a day. No end time, or
    one we cannot read, means we do not know, and that is not "ended".
    The twin of hasEnded() in js/amazon-live.js.
    """
    try:
        ends = datetime.fromisoformat(
            str(row.get("deal_ends") or "").replace("Z", "+00:00"))
    except ValueError:
        return False
    if ends.tzinfo is None:
        ends = ends.replace(tzinfo=timezone.utc)
    return ends <= datetime.now(timezone.utc)


def saved_of(price, original_price) -> float | None:
    """Dollars saved, or None when there is no provable was-price.

    None, never 0.0: silence and zero are different. A missing was-price
    means we cannot say what this cost before, which is not the same as
    saying it saves nothing -- the distinction the 15% floor turns on.
    """
    try:
        p = float(price)
        o = float(original_price)
    except (TypeError, ValueError):
        return None
    if p <= 0 or o <= 0 or o <= p:
        return None
    return o - p


def score_offer(offer: dict) -> float:
    """Score a product or live-price row from its real prices.

    Prices decide, never a stated `discount` field -- the same order
    offer_rules.py applies. A row with no provable was-price scores NO_DEAL
    rather than 0, so it sorts below every real deal instead of landing
    among the small ones.
    """
    saved = saved_of(offer.get("price"), offer.get("original_price"))
    if saved is None:
        return NO_DEAL
    try:
        o = float(offer["original_price"])
    except (TypeError, ValueError, KeyError):
        return NO_DEAL
    off = saved / o * 100.0
    if not (0 < off < 100):
        return NO_DEAL
    return off * math.sqrt(saved)


def rank(offers: list, key=None) -> list:
    """Offers best first. Ties keep their existing order (sorted is stable)."""
    scorer = key or score_offer
    return sorted(offers, key=lambda o: -scorer(o))


__all__ = ["score", "score_offer", "saved_of", "rank", "NO_DEAL"]
