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
import pathlib
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone

BASE_REST = "https://ncdmhmgkurfphdrjvhin.supabase.co/rest/v1"
REST_KEY = os.environ.get(
    "SUPABASE_PUBLISHABLE_KEY",
    "sb_publishable_JlZwPcWeKy6vgN8LH8jSFw_zXZUx_2j")

STALE_HOURS = 48

# Feeds we have ALREADY told someone about.
#
# 24 Dec, the night this was written: it went into health-check.yml and
# failed the Daily self-check immediately on SwitchBot (28 days) and UNice
# (14 days). Both are real, and neither can be fixed by code -- so the
# check would have failed every night from now on, emailing MJ the same
# two names forever. That is precisely the "five emails in one night, all
# the same fault" problem the reporting work exists to end.
#
# So the rule is: a feed that has JUST gone quiet fails loudly, once. A
# feed already in this record is still printed -- it is still wrong and
# still worth seeing -- but it no longer fails the run. A feed that starts
# moving again is removed, and that is worth saying too.
KNOWN = pathlib.Path(__file__).resolve().parent.parent / "data" / "quiet-feeds.json"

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
        # 31 Dec: one row per store, summed in the database. This used to
        # download every product_prices row just to count them and find the
        # newest, which was part of what put Supabase over its data quota.
        rows = get_all("/product_prices_store_freshness?select=store,rows,newest")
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
        counts[s] = counts.get(s, 0) + int(r.get("rows") or 0)
        u = r.get("newest")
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

    try:
        known = set(json.loads(KNOWN.read_text(encoding="utf-8")).get("quiet", []))
    except (OSError, json.JSONDecodeError, AttributeError):
        known = set()

    names = {s for s, _n, _h, _t in late}
    fresh = [row for row in late if row[0] not in known]     # newly quiet
    recovered = sorted(known - names)

    print()
    label = "::error::" if fresh else "::warning::"
    print("%s%d store feed(s) have gone quiet. Their products are still on "
          "the site, still being shown at prices nobody has confirmed since:"
          % (label, len(late)))
    for s, n, hours, ts in sorted(late, key=lambda x: -x[2]):
        mark = "  <- NEW" if s not in known else "  (already reported)"
        print("  %-24s %5d products   last moved %s   %.0f hours ago (%.1f days)%s"
              % (s, n, ts.strftime("%d %b %H:%M"), hours, hours / 24, mark))
    if recovered:
        print()
        print("  moving again, and removed from the record: %s"
              % ", ".join(recovered))
    print()
    print("  A quiet feed is worse than a missing one: nothing looks empty,")
    print("  no job fails, and the site keeps advertising a stale price.")
    print("  Check that store's importer ran and wrote its feed file.")
    print("  If the programme is genuinely over, add it to RETIRED in this")
    print("  script with the date and the reason.")

    # Remember what we have said, so tomorrow does not say it again.
    try:
        KNOWN.parent.mkdir(parents=True, exist_ok=True)
        KNOWN.write_text(json.dumps({"quiet": sorted(names)}, indent=2) + "\n",
                         encoding="utf-8")
    except OSError as e:
        print("  (could not update %s: %s)" % (KNOWN.name, e))

    if fresh:
        print()
        print("  %d of these is NEW, which is why this run fails."
              % len(fresh))
        return 1
    print()
    print("  None of these is new. Reported before, so this does not fail")
    print("  the run again -- the five-hourly status report keeps showing it.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
