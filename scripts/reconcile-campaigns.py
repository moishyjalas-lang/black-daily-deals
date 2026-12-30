#!/usr/bin/env python3
"""Make our campaign file agree with Amazon's own Active list.

WHY A SECOND SCRIPT AND NOT MORE OF sync-campaigns.py

sync-campaigns.py answers "here is a campaign, put it in". It deliberately
refuses to guess when a brand has several rows on one shelf, because picking
one would be inventing a fact. That is right for adding, and wrong for
reconciling: run it against the live Active list and it adds a SECOND Shark
row at 25% beside the stale 18% one, which is worse than what it started with.
Tried it, saw 40 campaigns become 47, reverted it.

What reconciling actually needs is a different and stronger fact:

    Amazon's Active list is the whole truth about what is active.

Read live on 30 Dec: Amazon lists 19 active campaigns. Our file held 40. The
21 difference is not a mystery -- those campaigns are over. And every one of
the 21 undated rows was in that 21, which is why nothing could ever expire
them.

So:

  * a brand on Amazon's Active list  -> take Amazon's rate and end date,
                                        for every row we hold of that brand
  * a brand NOT on it                -> it is not active; mark it ended

The per-brand sweep is the part worth being honest about. Where we hold four
Dream Pairs rows and Amazon shows one Dream Pairs campaign, the four are stale
splits of older campaigns and Amazon's current rate is the rate. No brand in
the live read carries two different rates, so there is nothing to choose
between -- but if that ever changes, this will need to match per campaign
title rather than per brand, and should fail loudly rather than pick.

Nothing is deleted, ever. An ended campaign keeps its products and its history
because that record is how MJ decides which brands to re-accept.
"""
import datetime as dt
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
CAMPAIGNS = ROOT / "data" / "amazon-campaigns.json"


def main(argv):
    if len(argv) < 2:
        print("  usage: reconcile-campaigns.py <active-list-read-from-browser.json>")
        return 2
    live = json.loads(pathlib.Path(argv[1]).read_text(encoding="utf-8"))
    if isinstance(live, dict):
        live = live.get("campaigns") or []

    # Amazon's truth, keyed by brand. Refuse to proceed if one brand shows two
    # different rates -- that is the case this script is not allowed to guess.
    by_brand = {}
    for c in live:
        b = (c.get("brand") or "").strip().lower()
        if not b:
            continue
        if b in by_brand and by_brand[b].get("rate") != c.get("rate"):
            print("  REFUSING: %s is listed at two different rates (%s and %s)."
                  % (c.get("brand"), by_brand[b].get("rate"), c.get("rate")))
            print("  This script matches per brand and must not pick between them.")
            return 1
        by_brand[b] = c

    raw = json.loads(CAMPAIGNS.read_text(encoding="utf-8"))
    rows = raw if isinstance(raw, list) else (raw.get("campaigns") or [])
    today = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")

    rated = dated = retired = 0
    for r in rows:
        b = (r.get("brand") or "").strip().lower()
        hit = by_brand.get(b)
        if hit:
            if hit.get("rate") is not None and r.get("rate") != hit["rate"]:
                r["rate"] = hit["rate"]
                rated += 1
            if hit.get("ends") and r.get("ends") != hit["ends"]:
                r["ends"] = hit["ends"]
                r.pop("status", None)      # expire-campaigns.py re-states it
                r.pop("ended_on", None)
                dated += 1
        else:
            if r.get("status") != "ended":
                r["status"] = "ended"
                r["ended_on"] = today
                r["ended_reason"] = "not on Amazon's Active list"
                retired += 1

    if isinstance(raw, dict):
        raw["campaigns"] = rows
        CAMPAIGNS.write_text(json.dumps(raw, indent=1) + "\n", encoding="utf-8")
    else:
        CAMPAIGNS.write_text(json.dumps(rows, indent=1) + "\n", encoding="utf-8")

    print("  Amazon lists active : %d brands" % len(by_brand))
    print("  our campaigns       : %d" % len(rows))
    print("  rates corrected     : %d" % rated)
    print("  end dates corrected : %d" % dated)
    print("  retired (not active): %d" % retired)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
