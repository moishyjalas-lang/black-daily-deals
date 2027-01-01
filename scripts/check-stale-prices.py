#!/usr/bin/env python3
"""Is the price engine still keeping up? Raise the alarm before shoppers see it.

THE FAILURE THIS WATCHES FOR

Live Amazon rows carry expires_at, and live_prices_fresh drops them the
moment they pass it. So a dead price engine does not serve stale prices --
it serves none, and the page quietly falls back to the price baked into the
HTML at build time. That fallback has no expiry, is drawn exactly like a
live price, and a shopper cannot tell the difference.

js/ebf-card.js now demotes any price older than 24 hours on the page itself
(Amazon Associates IP Licence 2(h): a price read from their API may be shown
for 24 hours). That is the takeover, and it is deliberately silent -- a
shopper gets a card that is honest rather than a card that looks broken.

Which means nothing would tell US. A site where every price has quietly
demoted itself still looks fine. This is the half that shouts.

WHAT IT MEASURES, AND THE METRIC THAT LOOKED RIGHT AND WAS NOT

The first version of this asked live_prices_fresh how many of its rows were
older than 24 hours. It answered zero, every time, and that answer was
worthless: the view is defined as expires_at > now(), and expires_at is just
fetched_at plus the TTL, so a row still in the view was fetched recently BY
CONSTRUCTION. A check that cannot fail is not a check.

What actually matters is the opposite question -- not "are the served rows
fresh" but "how much of the catalogue is still being served at all". When
the engine dies, rows do not go stale in the view; they LEAVE it. Every ASIN
that drops out is a card falling back to its build-time price. So:

    ASINs we carry        (data/amazon-asins.json, the catalogue)
    ASINs priced live     (live_prices_fresh, what a browser gets)

and the share between them is the health of the whole price system in one
number. It reads the same public endpoint and the same publishable key the
site itself uses, so it measures exactly what a shopper's browser would get,
not a private view that could be healthy while the public one is not.

Exit 1 raises the alert. The workflow turns that into one line in the
rolling failure thread rather than an email per run.
"""
import json
import os
import sys
import urllib.error
import urllib.request

BASE = "https://ncdmhmgkurfphdrjvhin.supabase.co/rest/v1"
KEY = "sb_publishable_JlZwPcWeKy6vgN8LH8jSFw_zXZUx_2j"  # read-only, public by design

# How much of the catalogue must be priced live before this is a fault.
#
# Never 100%: the top-up adds ASINs faster than the engine can first-read
# them, so there is always a tail waiting. Measured on 23 Dec with
# everything working: 11,268 of 14,368 priced, which is 78% -- and that
# includes the 402 empty shelves the top-up had just started filling.
#
# 55% is well below a healthy day and far above anything a working engine
# produces. Dropping through it means rows are leaving the view faster than
# they are being re-read, which is the engine dying rather than a queue.
MIN_PRICED_SHARE = 0.55

# Below this the share is noise.
MIN_ROWS = 50


def main():
    import site_counts
    try:
        counts = site_counts.read()
    except Exception as e:                                   # noqa: BLE001
        # Three tries failed: the database itself is not answering, which
        # is also what the site's live prices depend on.
        print("Could not read the site's counts from the database (3 tries):")
        print("   ", str(e)[:300])
        print("While this is true, cards fall back to their build-time prices.")
        return 1
    if not counts or counts.get("age_minutes") is None:
        print("The database has no counts yet (ebf-site-counts has not run).")
        return 1
    if counts["age_minutes"] > site_counts.STALE_MINUTES:
        print("The database's counts are %d minutes old; the 5-minute counter"
              " (cron ebf-site-counts) has stopped." % counts["age_minutes"])
        return 1
    # Amazon ASINs carried vs Amazon ASINs priced: the old count mixed every
    # store into the numerator and read 135%, which could never alarm.
    serving = counts["priced_amazon"]

    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    try:
        with open(os.path.join(root, "data", "amazon-asins.json")) as f:
            carried = len(json.load(f)["asins"])
    except (OSError, ValueError, KeyError):
        carried = 0

    print("ASINs we carry       : %d" % carried)
    print("ASINs priced live now: %d" % serving)

    if serving == 0:
        print()
        print("ALERT: nothing is being priced live.")
        print("Every card on the site is showing its build-time price. The")
        print("cards demote any price older than 24 hours, so this is not")
        print("visible as breakage -- it just looks like an old site.")
        return 1

    if not carried or carried < MIN_ROWS:
        print("No catalogue to compare against; only checked the endpoint answers.")
        return 0

    share = serving / carried
    print("share priced live    : %.1f%% (alarm below %.0f%%)"
          % (share * 100, MIN_PRICED_SHARE * 100))

    if share < MIN_PRICED_SHARE:
        print()
        print("ALERT: %.0f%% of the catalogue has no live price." % ((1 - share) * 100))
        print("Those cards have demoted themselves on the page, so nothing")
        print("looks broken to a shopper -- which is exactly why this check")
        print("exists. Rows are leaving the view faster than the engine is")
        print("re-reading them.")
        print()
        print("Where to look, in order:")
        print("  1. Supabase -> Edge Functions -> price-engine: is it running,")
        print("     and is it erroring?")
        print("  2. The Amazon token. A failing refresh looks exactly like")
        print("     this, because every read fails and nothing is written.")
        print("  3. recheckHours in supabase/functions/price-engine/index.ts.")
        print("     If it ever exceeds ttlHours the engine is, correctly,")
        print("     re-reading rows more slowly than they expire -- which")
        print("     drains the view no matter how well everything else works.")
        return 1

    print("Healthy.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
