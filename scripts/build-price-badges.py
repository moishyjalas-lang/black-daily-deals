#!/usr/bin/env python3
"""The one claim on this site nobody else can copy, and nobody can fake.

A merchant's "was" price is the merchant's word. Ours is a measurement: we
recorded this product's price every day, and today's is the lowest we have
seen. That is checkable, it is ours, and a competitor cannot have it without
first running a price log for as long as we have.

WHAT IT WILL NOT SAY

"Lowest price in 30 days", because on 8 Dec we have ten days of history. The
log starts 29 Nov. A badge claiming thirty days today would be the exact
thing this site exists not to do -- a number measured against nothing, which
is what a fake "70% off" is. So the badge states the window it actually has:
"Lowest in the 9 days we have tracked it".

The window grows by itself. In three weeks these badges say thirty days
because they will have measured thirty days, and not a day before.

THE RULES A BADGE HAS TO PASS

  tracked at least MIN_DAYS days   a two-day window is not evidence
  seen on at least 2 distinct days a single reading is not a history
  today's price IS the low         otherwise it is not news
  the high is at least MIN_DROP%   a 40 cent wobble is not a drop
  still in the live catalogue      no badge for something we do not sell

AMAZON IS EXCLUDED, and not by accident. Amazon's operating agreement says a
site must not have price tracking or price alerting functionality for its
products without Amazon's agreement. We have no such agreement, so Amazon
products get no badge even though we hold their history.
"""
import datetime
import json
import pathlib
import sys
from safe_write import write_json_stable  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
HIST = ROOT / "data" / "price-history.json"
CAT = ROOT / "data" / "catalog.json"
OUT = ROOT / "data" / "price-badges.json"

MIN_DAYS = 3        # a window shorter than this proves nothing
MIN_DROP = 5.0      # percent below the recorded high


def main():
    hist = json.loads(HIST.read_text(encoding="utf-8"))["products"]
    cat = json.loads(CAT.read_text(encoding="utf-8"))
    live = {p["id"]: p for p in cat if p.get("id")}

    today = max(v["last"] for v in hist.values())
    today_d = datetime.date.fromisoformat(today)

    badges, skipped = {}, {"not live": 0, "amazon": 0, "one reading": 0,
                           "window too short": 0, "not today's low": 0,
                           "drop too small": 0}

    for pid, v in hist.items():
        p = live.get(pid)
        if not p:
            skipped["not live"] += 1
            continue
        if (p.get("store") or "").lower().startswith("amazon"):
            skipped["amazon"] += 1
            continue
        points = v.get("points") or []
        if len({d for d, _ in points}) < 2:
            skipped["one reading"] += 1
            continue
        span = (today_d - datetime.date.fromisoformat(v["first"])).days
        if span < MIN_DAYS:
            skipped["window too short"] += 1
            continue
        last_date, last_price = points[-1]
        low, low_date = v["lo"]
        high = v["hi"][0]
        if last_date != today or abs(last_price - low) > 0.005:
            skipped["not today's low"] += 1
            continue
        if high <= 0 or (high - low) / high * 100.0 < MIN_DROP:
            skipped["drop too small"] += 1
            continue
        badges[pid] = {
            "days": span,
            "low": round(low, 2),
            "high": round(high, 2),
            "since": v["first"],
            # The words the card shows. Written here so one place decides
            # what we are willing to claim, rather than each page inventing
            # its own phrasing and one of them overclaiming.
            "text": "Lowest in the %d days we've tracked it" % span,
        }

    # write_json_stable: rebuilt every run, and the only thing that
    # changed between most runs was its timestamp -- a rebase conflict
    # waiting for two jobs to overlap. See scripts/safe_write.py; that
    # is what killed the Rakuten run on 22 Dec, on a field nothing reads.
    write_json_stable(OUT, {
        "note": "Our own measurement, not a merchant's was-price. Rules and "
                "reasoning in scripts/build-price-badges.py.",
        "updated": datetime.datetime.now(datetime.timezone.utc)
                           .isoformat(timespec="seconds"),
        "window_days": max([b["days"] for b in badges.values()] or [0]),
        "badges": badges,
    })

    print("price badges: %d products are at the lowest price we have recorded"
          % len(badges))
    print("  longest window so far: %d days (log starts %s)"
          % (max([b["days"] for b in badges.values()] or [0]),
             min([v["first"] for v in hist.values()] or ["-"])))
    for why, n in sorted(skipped.items(), key=lambda kv: -kv[1]):
        if n:
            print("  no badge, %-18s %6d" % (why + ":", n))
    return 0


if __name__ == "__main__":
    sys.exit(main())
