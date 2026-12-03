#!/usr/bin/env python3
"""One honest sentence about each price, for the gift planner.

WHY THIS IS THE POINT OF PUTTING A REGISTRY ON THIS SITE
The 1 Dec build spec: "Every other registry shows a price. Ours can show
whether it is a good one, because we keep yesterday's prices. '$89 - lowest
we've seen' on a gift someone is about to buy is something Babylist,
MyRegistry and Amazon's registry structurally cannot do."

WHY A SEPARATE FILE RATHER THAN READING THE HISTORY DIRECTLY
data/price-history.json is 930 KB and holds 6,336 products. A page showing
twelve gifts has no business downloading all of it. Only 218 products have
anything true to say about them today, so this writes just those.

WHAT MAY BE SAID, AND WHEN
The same discipline as scripts/price_history.py: say nothing until there is
something true to say. Tracking began 29 Nov 2026 and the longest window is
four days, so most products get no verdict at all, and that is correct.

  2+ recorded prices     -> "Was $26.97 on 1 December", and if today's price
                            is the lowest we have recorded, say so as well.
                            This is honest on day two: a price we watched
                            change is a fact, however short the window.
  1 price, 7+ days       -> "Held at $24.49 since 29 November". Genuinely
                            useful to someone deciding whether to wait, and
                            ours. Starts appearing about 6 Dec.
  1 price, under 7 days  -> nothing. The current price wearing a costume.

No percentages anywhere. A percentage needs about 20 observed days in a 30-day
window before it is honest (EU Article 6a, FTC 16 CFR 233.1), which is about
29 Dec. When that arrives it is a new branch in this one function, not a new
file and not a change to any page.

OUTPUT: data/price-verdicts.json
    {"<product id>": {"line": "...", "kind": "drop|rise|low|steady",
                      "since": "YYYY-MM-DD"}}
"""
from __future__ import annotations

import json
from collections import Counter
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
HIST = DATA / "price-history.json"
OUT = DATA / "price-verdicts.json"

MIN_DAYS_FOR_STEADY = 7


def pretty(iso: str) -> str:
    try:
        d = datetime.strptime(iso, "%Y-%m-%d")
    except (TypeError, ValueError):
        return iso or ""
    return f"{d.day} {d.strftime('%B')}"


def money(v) -> str:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return ""
    return f"${f:,.2f}".replace(".00", "")


def verdict(rec):
    pts = rec.get("points") or []
    first, last = rec.get("first"), rec.get("last")
    lo = rec.get("lo") or []

    if len(pts) >= 2:
        prev_day, prev_price = pts[-2]
        now_price = pts[-1][1]
        if now_price is None or prev_price is None:
            return None
        lowest = lo and abs(float(lo[0]) - float(now_price)) < 0.005
        if float(now_price) < float(prev_price):
            line = f"Was {money(prev_price)} on {pretty(prev_day)}"
            kind = "drop"
        elif float(now_price) > float(prev_price):
            line = f"Was {money(prev_price)} on {pretty(prev_day)} — it has gone up"
            kind = "rise"
        else:
            return None
        if lowest:
            # "the lowest we have recorded since 29 November" reads like a long
            # record when the window is four days. The claim is the same either
            # way; the date stays in `since` so a page can show how much the
            # claim is worth, as price_history.py already does.
            line += ", and the lowest we have recorded"
            kind = "low"
        return {"line": line, "kind": kind, "since": first}

    if len(pts) == 1 and first and last:
        try:
            span = (date.fromisoformat(last) - date.fromisoformat(first)).days
        except ValueError:
            return None
        if span >= MIN_DAYS_FOR_STEADY:
            return {"line": f"Held at {money(pts[0][1])} since {pretty(first)}",
                    "kind": "steady", "since": first}
    return None


def main() -> int:
    if not HIST.exists():
        print("no price history yet; nothing to say")
        OUT.write_text(json.dumps({"note": "no history yet", "verdicts": {}},
                                  indent=1) + "\n")
        return 0
    hist = (json.loads(HIST.read_text()) or {}).get("products") or {}

    out, kinds = {}, Counter()
    for pid, rec in hist.items():
        v = verdict(rec)
        if v:
            out[pid] = v
            kinds[v["kind"]] += 1

    OUT.write_text(json.dumps({
        "note": "One honest sentence per product, from our own recorded prices. "
                "A product with nothing true to say about it is absent rather "
                "than given a hedge. No percentages: a percentage needs about "
                "20 observed days in a 30-day window first.",
        "tracking_since": min((r.get("first") or "9999") for r in hist.values())
                          if hist else None,
        "products_tracked": len(hist),
        "verdicts": out,
    }, indent=1) + "\n")

    print(f"{len(out)} verdicts from {len(hist)} tracked products")
    for k, n in kinds.most_common():
        print(f"  {n:5}  {k}")
    if out:
        print("\nexamples:")
        for pid, v in list(out.items())[:6]:
            print(f"  {v['line']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
