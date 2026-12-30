#!/usr/bin/env python3
"""Retire Creator Connections campaigns the day they end, by themselves.

MJ, 30 Dec: "we fill in a card with a creator and we can write into our system
with a clear expiration date when it should turn into static."

WHY THIS EXISTS

Nothing checked a campaign's end date. Nothing. Measured the day this was
written, against data/amazon-campaigns.json:

    IT Cosmetics, 30%   ended 17 December   still on the site, 13 days later
    8 more campaigns    end 31 December     nothing would have noticed
    21 campaigns        no end date at all  could never expire

An expired campaign does not show a shopper a wrong number -- the rate is
never rendered. What it does is poison OUR decisions: we believe a product
earns 30% when it earns 3%, and we push the wrong brands.

WHAT IT DOES NOT DO

It does not touch Amazon. That is the whole point. Reading a campaign IN needs
a signed-in browser and cannot run at night; this needs nothing but a date we
already hold, so it can run every morning and never fail for lack of a
browser.

It does not delete anything. An ended campaign keeps its products, its rate
and its history, because that record is how MJ decides which brands are worth
re-accepting. The products stay on the site as ordinary Amazon cards at the
standard rate -- a shopper sees no change at all.

THE THREE STATES

    running   end date is in the future
    ending    end date is within WARN_DAYS -- MJ can still renew
    ended     end date has passed; stops counting as a campaign

A campaign with no end date is reported separately and left alone. Guessing an
expiry for it would be inventing a fact about a brand agreement, and that is
exactly the kind of thing this project does not do.
"""
import datetime as dt
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
CAMPAIGNS = ROOT / "data" / "amazon-campaigns.json"
REPORT = ROOT / "data" / "campaign-status.json"

# How long before the end date MJ gets told. A week is enough to re-accept a
# campaign or decide to let it go; a day is not.
WARN_DAYS = 7


def parse(value):
    """A date from the campaign file, or None if it has none we can trust."""
    text = (value or "").strip()
    if not text:
        return None
    try:
        when = dt.datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=dt.timezone.utc)
    return when


def load():
    raw = json.loads(CAMPAIGNS.read_text(encoding="utf-8"))
    rows = raw if isinstance(raw, list) else (raw.get("campaigns") or [])
    return raw, rows


def main():
    if not CAMPAIGNS.exists():
        print("  no campaign file; nothing to do")
        return 0

    now = dt.datetime.now(dt.timezone.utc)
    raw, rows = load()

    running, ending, ended, undated = [], [], [], []
    changed = 0

    for r in rows:
        when = parse(r.get("ends"))
        name = r.get("brand") or "(unnamed)"
        count = len(r.get("products") or [])
        was = r.get("status")

        if when is None:
            undated.append((name, r.get("rate"), count))
            # An undated campaign is left exactly as it is. We do not invent
            # an end date for someone else's agreement.
            continue

        if when <= now:
            state = "ended"
            ended.append((when, name, r.get("rate"), count))
        elif when <= now + dt.timedelta(days=WARN_DAYS):
            state = "ending"
            ending.append((when, name, r.get("rate"), count))
        else:
            state = "running"
            running.append((when, name, r.get("rate"), count))

        if was != state:
            r["status"] = state
            # Stamp the day it changed, so a question later ("when did this
            # stop paying 30%?") has an answer on file.
            if state == "ended":
                r["ended_on"] = now.strftime("%Y-%m-%d")
            changed += 1

    print("  campaigns on file : %d" % len(rows))
    print("  running           : %d" % len(running))
    print("  ending within %dd  : %d" % (WARN_DAYS, len(ending)))
    print("  ended             : %d" % len(ended))
    print("  no end date       : %d  (left alone, reported only)" % len(undated))

    if ended:
        print("\n  ENDED -- these no longer pay their campaign rate:")
        for when, name, rate, count in sorted(ended):
            print("    %s  %-24s %s%%  %d products"
                  % (when.strftime("%d %b %Y"), name, rate, count))

    if ending:
        print("\n  ENDING SOON -- renew or let go:")
        for when, name, rate, count in sorted(ending):
            days = (when - now).days
            print("    %s  (%d day%s)  %-22s %s%%  %d products"
                  % (when.strftime("%d %b"), days, "" if days == 1 else "s",
                     name, rate, count))

    if undated:
        print("\n  NO END DATE -- the next sync should read it off Amazon:")
        for name, rate, count in undated[:10]:
            print("    %-26s %s%%  %d products" % (name, rate, count))
        if len(undated) > 10:
            print("    ... and %d more" % (len(undated) - 10))

    if changed:
        CAMPAIGNS.write_text(json.dumps(raw, indent=1) + "\n", encoding="utf-8")
        print("\n  wrote %d status change(s) to %s" % (changed, CAMPAIGNS.name))
    else:
        print("\n  no status changed today")

    REPORT.write_text(json.dumps({
        "note": ("Campaign states, written by scripts/expire-campaigns.py. "
                 "A campaign stops counting at its own end date; its products "
                 "stay on the site as ordinary Amazon cards."),
        "builtAt": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "warnDays": WARN_DAYS,
        "counts": {"running": len(running), "ending": len(ending),
                   "ended": len(ended), "noEndDate": len(undated)},
        "ending": [{"brand": n, "rate": rt, "ends": w.strftime("%Y-%m-%d"),
                    "products": c} for w, n, rt, c in sorted(ending)],
        "ended": [{"brand": n, "rate": rt, "ends": w.strftime("%Y-%m-%d"),
                   "products": c} for w, n, rt, c in sorted(ended)],
        "noEndDate": [{"brand": n, "rate": rt, "products": c}
                      for n, rt, c in undated],
    }, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
