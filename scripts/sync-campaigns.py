#!/usr/bin/env python3
"""Take a campaign read out of Associates Central and make it real on the site.

MJ, 30 Dec: "we just put in the creator program, we slip it in, and it works
by itself."

THE SPLIT, AND WHY

Amazon has no API for Creator Connections. Its dashboard is a React app whose
own calls need a session token from a signed-in browser, so reading a campaign
IN cannot run at night. Everything AFTER it is in needs nothing from Amazon --
see scripts/expire-campaigns.py, which runs every morning.

This script is the join between the two halves. A browser reads a campaign and
hands over plain JSON; this merges it into the two files that matter, with
every rule the site already lives by. It touches no network itself, so it is
testable and it cannot half-finish against a timeout.

WHAT IT FIXES, MEASURED THE DAY IT WAS WRITTEN

  459 campaign products on file
   61 of them had a live price
  398 showed as a brand-name tile -- no photo, no price

The 398 were stored as brand + title text and never entered the price feed, so
they could never become real cards. Every ASIN that comes through here goes
into data/amazon-asins.json as well, which is the feed the price engine works
from. That is the difference between a name tile and a card with Amazon's own
photograph and today's price.

  21 campaigns had no end date, so nothing could ever expire them.

An end date read off the campaign page fills that in. A date is only ever
WRITTEN here, never invented: a campaign that genuinely shows no end date
keeps none, and expire-campaigns.py reports it rather than guessing.

INPUT

A JSON file: a list of campaigns, each

  {"brand": "Shark", "rate": 25, "ends": "2027-01-13",
   "dept": "appliances", "sub": "Vacuums Floor Care",
   "disclosure": "#sharkpartner",            (optional)
   "products": [["B01N5RCDSZ", "Shark Navigator Lift-Away"], ...]}

Anything missing is left missing. Nothing is filled in with a guess.
"""
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
CAMPAIGNS = ROOT / "data" / "amazon-campaigns.json"
SEED = ROOT / "data" / "amazon-asins.json"

try:
    from unfit import is_unfit
except Exception:                       # the filter is the site's, not ours
    def is_unfit(_title):               # noqa: D103
        return False

ASIN = re.compile(r"^[A-Z0-9]{10}$")


def load_list(path, key):
    """(wrapper-or-None, rows).

    The wrapper is None when the file is a bare JSON list, so the file is
    written back in the SHAPE IT CAME IN. Returning {} here instead looked
    harmless and silently turned a list file into a dict one, because {} is
    still a dict to isinstance. Caught by the tests, not by reading it.
    """
    if not path.exists():
        return None, []
    raw = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(raw, list):
        return None, raw
    return raw, (raw.get(key) or [])


def key_of(c):
    """What makes two campaigns the same one.

    Brand alone is wrong: there are FOUR separate Dream Pairs campaigns on
    file, with different products and the same end date. Brand plus end date
    plus the shelf keeps them apart.
    """
    return ((c.get("brand") or "").strip().lower(),
            (c.get("ends") or "").strip(),
            (c.get("dept") or "").strip().lower(),
            (c.get("sub") or "").strip().lower())


def main(argv):
    if len(argv) < 2:
        print("  usage: sync-campaigns.py <campaigns-read-from-browser.json>")
        return 2
    incoming = json.loads(pathlib.Path(argv[1]).read_text(encoding="utf-8"))
    if isinstance(incoming, dict):
        incoming = incoming.get("campaigns") or []

    craw, campaigns = load_list(CAMPAIGNS, "campaigns")
    by_key = {key_of(c): c for c in campaigns}

    added_c = updated_c = dated = 0
    for inc in incoming:
        brand = (inc.get("brand") or "").strip()
        if not brand:
            continue
        # keep only products that are real ASINs and that the site may sell
        products = []
        for row in (inc.get("products") or []):
            if isinstance(row, (list, tuple)) and len(row) >= 2:
                asin, title = str(row[0]).strip().upper(), str(row[1]).strip()
            elif isinstance(row, dict):
                asin, title = str(row.get("asin", "")).strip().upper(), str(row.get("title", "")).strip()
            else:
                continue
            if not ASIN.match(asin) or not title:
                continue
            if is_unfit(title):
                continue
            products.append([asin, title])

        k = key_of(inc)
        existing = by_key.get(k)
        if existing is None:
            # SAME CAMPAIGN, DATE OR RATE CHANGED.
            #
            # Matching on brand+ends+shelf alone creates a duplicate every
            # time Amazon moves a date, and Amazon moves dates constantly.
            # Read live on 30 Dec against what we held:
            #
            #   KIKO Milano   we had 15%, no date   Amazon says 40%, ends 31 Dec
            #   Dream Pairs   we had 10%            Amazon says 15%
            #   Levoit        we had 3 Jan          Amazon says 2 Feb
            #   PACIFICA      we had 50% disputed   Amazon says 20%, ends 4 Jun
            #
            # So a campaign is matched on brand+shelf when exactly one such
            # row exists, and its date and rate are corrected in place. Where
            # a brand genuinely runs several campaigns on the same shelf (four
            # Dream Pairs), the count is not one and nothing is guessed -- it
            # is added as its own row instead.
            same = [c for c in campaigns
                    if (c.get("brand") or "").strip().lower() == k[0]
                    and (c.get("dept") or "").strip().lower() == k[2]
                    and (c.get("sub") or "").strip().lower() == k[3]]
            if len(same) == 1:
                existing = same[0]
                if inc.get("ends") and existing.get("ends") != inc["ends"]:
                    existing["ends"] = inc["ends"]
                    existing.pop("status", None)   # the expiry job re-states it
                    dated += 1
                for old_key in [kk for kk, vv in by_key.items() if vv is existing]:
                    del by_key[old_key]
                by_key[k] = existing

        if existing is None:
            row = {"brand": brand, "dept": inc.get("dept"), "sub": inc.get("sub"),
                   "rate": inc.get("rate"), "products": products}
            if inc.get("ends"):
                row["ends"] = inc["ends"]
            if inc.get("disclosure"):
                row["disclosure"] = inc["disclosure"]
            campaigns.append(row)
            by_key[k] = row
            added_c += 1
        else:
            before = json.dumps(existing, sort_keys=True)
            if inc.get("rate") is not None:
                existing["rate"] = inc["rate"]
            if inc.get("disclosure"):
                existing["disclosure"] = inc["disclosure"]
            if products:
                have = {a for a, _ in (existing.get("products") or [])}
                existing.setdefault("products", []).extend(
                    [p for p in products if p[0] not in have])
            if json.dumps(existing, sort_keys=True) != before:
                updated_c += 1

    # --- the step the 398 never got: into the price feed ---------------
    sraw, seed = load_list(SEED, "asins")
    known = {str(r.get("asin")) for r in seed if r.get("asin")}
    added_s = 0
    for c in campaigns:
        dept, sub = c.get("dept"), c.get("sub")
        if not dept or not sub:
            continue                     # no shelf, no honest place to put it
        for asin, _title in (c.get("products") or []):
            if asin in known:
                continue
            seed.append({"asin": asin, "category": dept, "subcategory": sub})
            known.add(asin)
            added_s += 1

    if isinstance(craw, dict):
        craw["campaigns"] = campaigns
        CAMPAIGNS.write_text(json.dumps(craw, indent=1) + "\n", encoding="utf-8")
    else:
        CAMPAIGNS.write_text(json.dumps(campaigns, indent=1) + "\n", encoding="utf-8")

    if isinstance(sraw, dict):
        sraw["asins"] = seed
        sraw["counts"] = {**(sraw.get("counts") or {}), "total": len(seed)}
        SEED.write_text(json.dumps(sraw, indent=1) + "\n", encoding="utf-8")
    else:
        SEED.write_text(json.dumps(seed, indent=1) + "\n", encoding="utf-8")

    print("  campaigns added      : %d" % added_c)
    print("  campaigns updated    : %d" % updated_c)
    print("  end dates filled in  : %d" % dated)
    print("  ASINs into the price feed: %d  (feed now %d)" % (added_s, len(seed)))
    priced_gap = sum(len(c.get("products") or []) for c in campaigns)
    print("  campaign products total  : %d" % priced_gap)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
