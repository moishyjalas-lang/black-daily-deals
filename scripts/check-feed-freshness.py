#!/usr/bin/env python3
"""
Shout when a store's feed has gone quiet.

Why this exists
---------------
23 Dec 2026. MJ: "why don't I see other items anymore, only Amazon? ...
or it's basically our other plugins turned off?"

Two of them were, and nothing had said so:

    SwitchBot   19 products   last updated 26 Nov   28 days stale
    UNice      525 products   last updated  9 Dec   14 days stale

Both still had every product sitting in the database, so nothing looked
empty, no page broke and no job failed. The products were simply frozen at
whatever price they held a fortnight ago -- which is worse than missing,
because the site keeps advertising a price nobody is honouring.

check-store-floors.py catches a store that VANISHES. It cannot catch this:
the store is still there, in full, just not moving. The two checks are
deliberately separate -- one asks "is it here", this one asks "is it
alive".

What counts as quiet
--------------------
A store is late once nothing in it has been updated for STALE_HOURS. The
threshold is generous on purpose: feeds differ, some refresh daily and
some weekly, and a false alarm every Monday teaches everyone to ignore it.
48 hours is far outside any normal cadence on this site -- the live
numbers tonight were 25 stores all refreshed within the same hour, and the
two dead ones at 342 and 670 hours.

Needs the network. Run it from health-check.yml, not from the gate.

Exit 1 if any store is late.
"""

import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone

BASE_REST = "https://ncdmhmgkurfphdrjvhin.supabase.co/rest/v1"
REST_KEY = os.environ.get(
    "SUPABASE_PUBLISHABLE_KEY",
    "sb_publishable_JlZwPcWeKy6vgN8LH8jSFw_zXZUx_2j")

STALE_HOURS = 48

# A store that is deliberately finished. Put a name here only when the
# programme is genuinely retired, with the date and the reason, so this
# never becomes a place to hide a broken feed.
RETIRED = {
    # "Example Store": "programme closed 1 Jan 2027",
}


PAGE = 1000  # PostgREST will not return more than this in one answer


def get_all(path):
    """Every row, not the first page.

    PostgREST caps a reply at 1000 rows. Read without paging and this check
    sees a slice of the table: the first run of it reported Corel with 2
    products when Corel has 20, and listed 22 stores out of 25. A freshness
    alarm that cries wolf is worse than no alarm, so this pages until a
    short page says the table is finished.
    """
    out, offset = [], 0
    while True:
        req = urllib.request.Request(
            BASE_REST + path,
            headers={"apikey": REST_KEY,
                     "Authorization": "Bearer " + REST_KEY,
                     "Accept": "application/json",
                     "Range-Unit": "items",
                     "Range": "%d-%d" % (offset, offset + PAGE - 1)})
        with urllib.request.urlopen(req, timeout=60) as r:
            page = json.loads(r.read().decode("utf-8"))
        out.extend(page)
        if len(page) < PAGE:
            return out
        offset += PAGE
        if offset > 500000:                      # a runaway guard, never hit
            print("::warning::stopped paging at %d rows" % offset)
            return out


def main():
    try:
        rows = get_all("/product_prices?select=store,updated_at")
    except (urllib.error.URLError, OSError, ValueError) as e:
        # Never pass silently on a failure to look: that is how a quiet feed
        # stays quiet. But do not fail the run either -- a network blip is
        # not a dead store.
        print("::warning::could not read product_prices (%s) -- "
              "feed freshness NOT checked this run" % e)
        return 0

    if not rows:
        print("::error::product_prices returned no rows at all")
        return 1

    now = datetime.now(timezone.utc)
    newest = {}
    counts = {}
    for r in rows:
        s = (r.get("store") or "").strip()
        if not s:
            continue
        counts[s] = counts.get(s, 0) + 1
        u = r.get("updated_at")
        if not u:
            continue
        try:
            t = datetime.fromisoformat(u.replace("Z", "+00:00"))
        except ValueError:
            continue
        if s not in newest or t > newest[s]:
            newest[s] = t

    late, fine = [], 0
    for s, t in sorted(newest.items()):
        hours = (now - t).total_seconds() / 3600.0
        if hours > STALE_HOURS and s not in RETIRED:
            late.append((s, counts.get(s, 0), hours, t))
        else:
            fine += 1

    print("%d stores, %d refreshed within %dh" % (len(newest), fine, STALE_HOURS))

    if not late:
        print("  every feed is moving")
        return 0

    print()
    print("::error::%d store feed(s) have gone quiet. Their products are "
          "still on the site, still being shown at prices nobody has "
          "confirmed since:" % len(late))
    for s, n, hours, t in sorted(late, key=lambda x: -x[2]):
        print("  %-24s %5d products   last moved %s   %.0f hours ago (%.1f days)"
              % (s, n, t.strftime("%d %b %H:%M"), hours, hours / 24))
    print()
    print("  A quiet feed is worse than a missing one: nothing looks empty,")
    print("  no job fails, and the site keeps advertising a stale price.")
    print("  Check that store's importer ran and wrote its feed file.")
    print("  If the programme is genuinely over, add it to RETIRED above")
    print("  with the date and the reason.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
