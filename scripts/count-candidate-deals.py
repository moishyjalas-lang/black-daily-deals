#!/usr/bin/env python3
"""Step 2 of the shelf gap job: rank candidate shelves by live 15%-off deals.

MJ: "Rank the missing ones by how many live 15%+ deals Amazon has in them."

That number is the only one that decides whether a new shelf is worth having.
A shelf exists to be full; a category Amazon has two discounted items in is a
worse shelf than no shelf, because it arrives thin and stays thin.

HOW IT COUNTS, AND WHAT THE NUMBER MEANS

One search per candidate, in its department's own search index, with
minSavingPercent=15 -- so Amazon itself filters to real discounts before
counting, exactly as the daily top-up does. The count is how many items came
back across the pages we read, which is a FLOOR not a total: Amazon caps a
search at ten pages, so a category with hundreds of deals reports the cap.
That is fine for ranking, and saying "100+" is honest where "100" would not be.

QUOTA

Amazon caps requests per day and the allowance rises with sales, so this is
deliberately frugal: one page per candidate by default, which is enough to
separate "nothing here" from "plenty here". --deep reads more pages for the
candidates that look promising, so the expensive calls only go where the
cheap ones already said it was worth it.

It writes data/shelf-gaps.json back with the counts added, and changes nothing
else. No shelf is created by this script -- MJ approves the list first.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

GAPS = ROOT / "data" / "shelf-gaps.json"

import importlib.util                              # noqa: E402
_spec = importlib.util.spec_from_file_location(
    "fa", ROOT / "scripts" / "fetch-amazon-all.py")
fa = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fa)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pages", type=int, default=1,
                    help="pages per candidate on the first pass")
    ap.add_argument("--deep", type=int, default=0,
                    help="extra pages for candidates that filled the first")
    ap.add_argument("--limit", type=int, default=0,
                    help="stop after this many candidates (0 = all)")
    args = ap.parse_args()

    cid = os.environ.get("AMZ_ID") or os.environ.get("AMAZON_CREATORS_CLIENT_ID")
    secret = (os.environ.get("AMZ_SECRET")
              or os.environ.get("AMAZON_CREATORS_CLIENT_SECRET"))
    if not (cid and secret):
        print("set AMAZON_CREATORS_CLIENT_ID and AMAZON_CREATORS_CLIENT_SECRET")
        return 1

    doc = json.loads(GAPS.read_text(encoding="utf-8"))
    cands = doc.get("candidates", [])
    if args.limit:
        cands = cands[:args.limit]
    print(f"counting live 15%+ deals for {len(cands)} candidate shelves\n")

    token = fa.get_token(cid, secret)
    print("token ok\n")

    requests = 0
    for n, c in enumerate(cands, 1):
        dept = c["department"]
        index = fa.INDEX.get(dept)
        if not index:
            c["deals_15plus"] = None
            c["count_note"] = f"no Amazon search index for {dept}"
            continue

        found, throttled, pages_read = 0, False, 0
        for page in range(1, args.pages + 1):
            items, throttled = fa.search(token, index, c["name"], page)
            requests += 1
            pages_read += 1
            time.sleep(fa.PAUSE)
            if throttled:
                break
            found += len(items)
            if not items:
                break

        # Only spend more pages where the first one filled, which is the
        # signal that there is more behind it.
        if args.deep and not throttled and found >= 10:
            for page in range(args.pages + 1, args.pages + 1 + args.deep):
                items, throttled = fa.search(token, index, c["name"], page)
                requests += 1
                pages_read += 1
                time.sleep(fa.PAUSE)
                if throttled or not items:
                    break
                found += len(items)

        c["deals_15plus"] = found
        c["pages_read"] = pages_read
        if throttled:
            c["count_note"] = "throttled by Amazon before finishing"
            print(f"  THROTTLED at candidate {n} ({c['name']}). "
                  f"Stopping and keeping what was counted.")
            break
        if n % 25 == 0:
            print(f"  {n}/{len(cands)} counted, {requests} requests")

    counted = [c for c in cands if isinstance(c.get("deals_15plus"), int)]
    counted.sort(key=lambda c: -c["deals_15plus"])

    print(f"\ncounted {len(counted)} of {len(cands)} on {requests} requests\n")
    print("STRONGEST CANDIDATES (most live 15%+ deals Amazon has):")
    for c in counted[:30]:
        print(f"   {c['deals_15plus']:>4}  {c['name'][:36]:<38} "
              f"{c['department']}  (would split {c['absorbed_by']})")

    empty = [c for c in counted if c["deals_15plus"] == 0]
    print(f"\n{len(empty)} candidates have NO live 15%+ deals at all. A shelf "
          f"for one of those would arrive empty.")

    doc["candidates"] = cands
    doc["counted_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    doc["requests_spent"] = requests
    doc["count_method"] = (
        f"One search per candidate in its department's index with "
        f"minSavingPercent=15, {args.pages} page(s) first pass"
        + (f" plus up to {args.deep} more where the first filled" if args.deep else "")
        + ". Counts are a FLOOR: Amazon caps a search at ten pages."
    )
    GAPS.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n",
                    encoding="utf-8")
    print(f"\nwrote {GAPS.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
