#!/usr/bin/env python3
"""Record what each product's price actually did, over time.

WHY THIS IS THE MOST VALUABLE SCRIPT ON THE SITE
------------------------------------------------
Google's spam policy calls affiliate pages built from merchant feeds "thin
affiliation" and demotes them. Its list of what good affiliate pages have
instead begins with "additional information about price". Of everything on
that list, price history is the only item this site can produce honestly and
at scale -- because the feeds arrive several times a day anyway and nobody is
keeping what they said yesterday.

It is also the one kind of fact a language model cannot fabricate. "The lowest
price we recorded in the last year was $X on 14 March" is either in our data or
it is not. That makes it citable in a way a product description never is.

WHY NOT THE DATABASE
--------------------
There is a price_snapshots table in Postgres. It was built on 17 Nov and still
held zero rows on 29 Nov, because nothing ever wrote to it. Its schema also
keys on deals.id, a table with eleven rows, while the real catalogue is 1,500+
products that live in data/catalog.json and never reach Postgres.

A file in this repository is the better home for the SITE's copy regardless:

  * The pages are built by a GitHub Action. It can read a repo file with no
    credentials at all; reaching Postgres would mean a service key in CI.
  * Git versions every single change, so the history is auditable and a bad
    run can be reverted.
  * It cannot be lost to a paused free-tier project, and has no row ceiling.

The alerts sweep can read this file too, or the table, later. The site's own
rendering should not depend on a database the static build cannot reach.

SIZE: ONLY WRITE WHEN THE PRICE MOVES
-------------------------------------
The refresh runs every few hours. Prices do not. Appending a point per product
per run would be ~1,500 x 8 x 365 = 4.4 million points a year of almost
entirely duplicate numbers. So a point is appended only when the price differs
from the last one recorded. "first" and "last" record the tracking window, so a
price that held steady for a month is still represented honestly by one point
plus the window -- not by thirty identical points.

HISTORY OUTLIVES THE PRODUCT
----------------------------
A product that drops out of the feed keeps its history. Its page becomes an
ended page, and what the price did while we watched it is still true. Nothing
in here ever deletes a product's past.

FORMAT (data/price-history.json)
    {"version": 1,
     "updated": "<ISO timestamp of the last run>",
     "products": {
       "<catalog id>": {
          "first":  "YYYY-MM-DD",          first day we ever saw it
          "last":   "YYYY-MM-DD",          most recent day we saw it
          "lo":     [price, "YYYY-MM-DD"], all-time low, survives trimming
          "hi":     [price, "YYYY-MM-DD"], all-time high, survives trimming
          "points": [["YYYY-MM-DD", price], ...]   price CHANGES, oldest first
       }}}

USAGE
    python3 scripts/track-prices.py
    python3 scripts/track-prices.py --dry-run
"""
from __future__ import annotations

import io
import json
import pathlib
import sys
from datetime import datetime, timezone

ROOT = pathlib.Path(__file__).resolve().parent.parent
CATALOG = ROOT / "data" / "catalog.json"
HISTORY = ROOT / "data" / "price-history.json"

# Keep at most this many change-points per product. lo/hi are stored separately
# so trimming the oldest points can never lose the all-time low or high.
MAX_POINTS = 400

# A feed glitch that reports $0.01 or $0 would poison a low-price claim
# forever, and the claim is the whole product. Refuse the obviously broken.
MIN_SANE = 0.50

# If a single run would change more prices than this, something is wrong with
# the feed rather than with the market -- a currency switch, a parsing change,
# a truncated import. Record nothing and say so, because a poisoned history
# cannot be un-poisoned by a later good run.
MAX_CHANGE_RATIO = 0.80


def num(v):
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).replace("$", "").replace(",", "").strip()
    try:
        return float(s)
    except ValueError:
        return None


def load_history() -> dict:
    if not HISTORY.exists():
        return {"version": 1, "updated": None, "products": {}}
    try:
        d = json.loads(HISTORY.read_text(encoding="utf-8"))
        d.setdefault("products", {})
        return d
    except (OSError, ValueError) as e:
        # Never start a fresh history over a read error: that would silently
        # throw away everything collected so far.
        print(f"FATAL: {HISTORY.name} exists but could not be read: {e}")
        print("Refusing to overwrite it. Fix or restore the file first.")
        raise SystemExit(1)


def main() -> int:
    dry = "--dry-run" in sys.argv

    if not CATALOG.exists():
        print(f"{CATALOG} is missing. Nothing to record.")
        return 1
    items = json.loads(CATALOG.read_text(encoding="utf-8"))
    if isinstance(items, dict):
        items = items.get("products") or items.get("items") or []

    hist = load_history()
    products = hist["products"]
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    seen = 0
    new_products = 0
    changed = 0
    rejected = 0
    unchanged = 0

    # First pass: work out what WOULD change, so the sanity guard can refuse
    # the whole run rather than write half a poisoned history.
    planned = []
    for it in items:
        pid = str(it.get("id") or "").strip()
        price = num(it.get("price"))
        if not pid or price is None:
            continue
        if price < MIN_SANE:
            rejected += 1
            continue
        seen += 1
        rec = products.get(pid)
        if rec is None:
            planned.append(("new", pid, price))
        elif not rec.get("points") or rec["points"][-1][1] != price:
            planned.append(("move", pid, price))
        else:
            unchanged += 1

    moves = sum(1 for kind, _, _ in planned if kind == "move")
    known = seen - sum(1 for kind, _, _ in planned if kind == "new")
    if known and moves / known > MAX_CHANGE_RATIO:
        print(f"REFUSING TO RECORD: {moves} of {known} known products changed "
              f"price in one run ({moves / known:.0%}).")
        print("That is a feed problem, not a market. A poisoned price history")
        print("cannot be repaired by a later good run, so nothing was written.")
        return 1

    for kind, pid, price in planned:
        if kind == "new":
            products[pid] = {
                "first": today,
                "last": today,
                "lo": [price, today],
                "hi": [price, today],
                "points": [[today, price]],
            }
            new_products += 1
            continue

        rec = products[pid]
        rec["points"].append([today, price])
        if len(rec["points"]) > MAX_POINTS:
            rec["points"] = rec["points"][-MAX_POINTS:]
        if price < rec["lo"][0]:
            rec["lo"] = [price, today]
        if price > rec["hi"][0]:
            rec["hi"] = [price, today]
        changed += 1

    # Every product seen today gets its window extended, changed or not.
    for it in items:
        pid = str(it.get("id") or "").strip()
        if pid and pid in products and num(it.get("price")) is not None:
            products[pid]["last"] = today

    hist["updated"] = datetime.now(timezone.utc).isoformat(timespec="seconds")

    total_points = sum(len(r["points"]) for r in products.values())
    with_history = sum(1 for r in products.values() if len(r["points"]) >= 2)

    print(f"catalogue products seen   {seen}")
    print(f"  newly tracked           {new_products}")
    print(f"  price moved             {changed}")
    print(f"  price held              {unchanged}")
    if rejected:
        print(f"  rejected as implausible {rejected} (under ${MIN_SANE:.2f})")
    print()
    print(f"history now covers        {len(products)} products")
    print(f"  with 2+ price points    {with_history}")
    print(f"  total points stored     {total_points}")

    if dry:
        print("\n--dry-run: nothing written.")
        return 0

    HISTORY.parent.mkdir(parents=True, exist_ok=True)

    # ONE LINE PER PRODUCT, on purpose, and worth explaining.
    #
    # This file is committed by the refresh workflow several times a day,
    # forever. Written as single-line compact JSON, every one-cent change
    # rewrites the whole line, so git stores another full copy of all 1,500
    # products -- hundreds of megabytes a year for a few changed numbers.
    # Written with json.dumps(indent=2), the diff is small but the file
    # balloons in line count.
    #
    # One line per product gives git exactly what it is good at: a changed
    # price touches one line, and the diff names the product it belongs to.
    lines = ['{', '"version":%s,' % json.dumps(hist.get("version", 1)),
             '"updated":%s,' % json.dumps(hist["updated"]), '"products":{']
    keys = sorted(products)
    for i, k in enumerate(keys):
        comma = "," if i < len(keys) - 1 else ""
        lines.append(f"{json.dumps(k)}:{json.dumps(products[k], separators=(',', ':'))}{comma}")
    lines += ["}", "}"]
    body = "\n".join(lines) + "\n"

    # It must still be valid JSON. Prove it before replacing the real file:
    # a corrupt history is the one failure this script cannot recover from.
    json.loads(body)

    io.open(HISTORY, "w", encoding="utf-8", newline="\n").write(body)
    kb = HISTORY.stat().st_size / 1024
    print(f"\nwrote {HISTORY.relative_to(ROOT)}  ({kb:,.0f} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
