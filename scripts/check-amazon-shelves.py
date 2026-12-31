#!/usr/bin/env python3
"""Put every Amazon product on the shelf Amazon itself says it belongs on.

MJ, 20 Dec, on the voice call: "how can we make sure that the whole like a
laptop tag will go into a laptop tag... so how do we do that?" And: "I don't
want to do it manually. I want to have an automatic software to do this."

So nothing here is manual and nothing here guesses from a title.

HOW IT WORKS

Amazon files every product itself. Ask for browseNodeInfo.browseNodes and a
laptop comes back "Traditional Laptops", a laptop stand comes back "Stands".
That is the most reliable signal there is, because it is the seller's own
classification rather than our reading of their words.

The table that maps Amazon's categories onto our shelves is not typed by
hand -- it is LEARNED from the thousands of products already placed. If most
items Amazon calls "Traditional Laptops" already sit on our Laptops shelf,
then that is what the node means, and every new one goes there.

Three outcomes per product, in order:

  1. Amazon's node maps to a shelf, and it is the shelf the product is on.
     Nothing to do.
  2. Amazon's node maps to a DIFFERENT shelf. Moved, automatically.
  3. Amazon's node maps nowhere we are confident about. LEFT WHERE IT IS and
     written to a review list. Never guessed onto a shelf.

WHAT GETS STORED

Only our own shelf decision, never Amazon's category text. The Associates IP
License (clause 2(h)) lets us keep an ASIN indefinitely but other Product
Advertising Content for 24 hours at most, and this repository is permanent.
So the nodes are fetched, used to decide, and thrown away.

    python3 scripts/check-amazon-shelves.py --learn    # build the map, report
    python3 scripts/check-amazon-shelves.py --apply    # also move what moved
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.error
import urllib.request as u
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASINS = ROOT / "data" / "amazon-asins.json"
REVIEW = ROOT / "data" / "amazon-shelf-review.json"
# The fetch is 1,035 requests at 1 per second, longer than one run gets. The
# answers are cached OUTSIDE the repository, deliberately: Amazon's category
# text may be held for 24 hours, and the repo is permanent. /tmp is wiped.
CACHE = Path("/tmp/amazon-nodes-cache.json")

TOKEN_URL = "https://api.amazon.com/auth/o2/token"
ITEMS_URL = "https://creatorsapi.amazon/catalog/v1/getItems"

sys.path.insert(0, str(Path(__file__).resolve().parent))
import amazon_budget  # noqa: E402
BUDGET = amazon_budget.Budget("shelf-check")
PARTNER = "everydaybl079-20"
BATCH = 10                      # the API's ceiling, and one transaction
PAUSE = 1.1                     # 1 TPS at the starting rate

# Amazon returns real category nodes mixed in with marketing ones. Observed
# on live data: 'Premium Black Friday Electronics deals', 'Most-loved PC
# deals', 'kvi_q3_24_1', 'Dell Monitor Promotion', and raw UUIDs like
# '8346234c-3736-4001-b2a5-9fd229148daa_8001'. None of those say what a
# product IS. The real category is the first node that is not one of these.
JUNK = re.compile(
    r"(^[0-9a-f]{8}-[0-9a-f]{4}-|^kvi_|deal|promotion|promo\b|^most-loved"
    r"|black friday|cyber monday|^premium electronics$|gift ?guide|^top ?100)",
    re.I)

# A category must be this sure before it is allowed to MOVE anything. Below
# it the product stays put. MJ: "anything the system isn't sure about goes on
# a list for you, not onto the wrong shelf."
MIN_VOTES = 2
MIN_SHARE = 0.60

# An Amazon category can legitimately live on more than one of our shelves --
# "Cell Phone Cases" belongs on Phones and on Accessories both. So a product
# is only wrong if its shelf holds less than this share of that category. A
# first version judged every product against the single top shelf and sent
# 4,796 to the review pile; MJ asked for "a handful a night, not thousands",
# and most of those thousands were products that were perfectly well placed
# on a shelf the category simply shares.
SPANS = 0.15

# Moving a product to a different DEPARTMENT needs near-certainty, because
# some of Amazon's category names are generic enough to span unrelated ones.
# "Gloves" covers motorcycle gloves, batting gloves and gardening gloves; our
# shelves hold 15 of them under Team Sports and 2 under Motorcycle, so the
# majority rule wanted to file motorcycle gloves as team sports. A move
# inside one department is nearly always safe, so it keeps the lower bar.
# MJ's own rule for this: "the worst case is a missing product, not a wrong
# one." A missed move costs nothing; a wrong one is what he is paying us to
# stop.
CROSS_DEPT_SHARE = 0.90


def token() -> str:
    cid = os.environ.get("AMZ_ID", "")
    sec = os.environ.get("AMZ_SECRET", "")
    if not (cid and sec):
        raise SystemExit("set AMZ_ID and AMZ_SECRET (they live in Supabase "
                         "private_engine_secrets)")
    body = ("grant_type=client_credentials&scope=creatorsapi%3A%3Adefault"
            f"&client_id={cid}&client_secret={sec}").encode()
    r = u.Request(TOKEN_URL, data=body,
                  headers={"Content-Type": "application/x-www-form-urlencoded"})
    return json.loads(u.urlopen(r, timeout=40).read())["access_token"]


def category_of(item: dict) -> str | None:
    """Amazon's own category for one product, with the marketing noise gone."""
    nodes = (item.get("browseNodeInfo") or {}).get("browseNodes") or []
    for n in nodes:
        name = (n.get("displayName") or n.get("contextFreeName") or "").strip()
        if name and not JUNK.search(name):
            return name
    return None


def fetch(asins: list[str], tok: str) -> dict[str, str]:
    """ASIN -> Amazon's category, for one batch."""
    body = {"itemIds": asins, "partnerTag": PARTNER, "partnerType": "Associates",
            "resources": ["browseNodeInfo.browseNodes"]}
    req = u.Request(ITEMS_URL, data=json.dumps(body).encode(), method="POST",
                    headers={"Authorization": "Bearer " + tok,
                             "Content-Type": "application/json",
                             "x-marketplace": "www.amazon.com"})
    try:
        res = json.loads(u.urlopen(req, timeout=45).read())
    except urllib.error.HTTPError as e:
        if e.code in (429, 503):
            BUDGET.throttled()
            time.sleep(8)
            return {}
        raise
    out = {}
    for it in (res.get("itemsResult") or {}).get("items") or []:
        cat = category_of(it)
        if cat:
            out[it.get("asin")] = cat
    return out


def in_turn(rows: list[dict], calls: int, day: int) -> list[dict]:
    """The order to ask in, when one night cannot ask about everything.

    Products with no shelf come first: they are on no page until placed. The
    rest go shelf by shelf, starting each night where the last night's share
    ended, so every shelf comes round. Whole shelves together, because the
    votes below compare a shelf with its neighbours.
    """
    unplaced = [r for r in rows if not r.get("subcategory")]
    placed = sorted((r for r in rows if r.get("subcategory")),
                    key=lambda r: (r["category"], r["subcategory"], r["asin"]))
    room = calls * BATCH - len(unplaced)
    if room <= 0 or not placed:
        return unplaced + placed
    start = day * room % len(placed)
    return unplaced + placed[start:] + placed[:start]


def main() -> int:
    apply_moves = "--apply" in sys.argv
    limit = None
    if "--limit" in sys.argv:
        limit = int(sys.argv[sys.argv.index("--limit") + 1])

    doc = json.loads(ASINS.read_text(encoding="utf-8"))
    rows = doc["asins"]
    if limit:
        rows = rows[:limit]
    print(f"{len(rows):,} Amazon products on shelves\n")

    seen: dict[str, str] = {}
    if CACHE.exists() and time.time() - CACHE.stat().st_mtime < 20 * 3600:
        seen = json.loads(CACHE.read_text(encoding="utf-8"))
        print(f"  resuming: {len(seen):,} already asked\n")
    todo = [r for r in rows if r["asin"] not in seen]
    if BUDGET.most:
        todo = in_turn(todo, BUDGET.most, int(time.time() // 86400))
    if "--learn-only" in sys.argv:
        todo = []
    budget = time.time() + (int(sys.argv[sys.argv.index("--seconds") + 1])
                            if "--seconds" in sys.argv else 10 ** 9)

    tok = time.time(), token() if todo else (time.time(), "")
    for n in range(0, len(todo), BATCH):
        if time.time() > budget:
            print(f"  time budget reached at {n:,}; run again to carry on")
            break
        # The shared Amazon budget (scripts/amazon_budget.py): the price
        # engine and every job draw on one daily allowance. Out of budget is
        # handled exactly like out of time -- the cache keeps what was asked.
        if not BUDGET.spend():
            print(f"  Amazon budget reached at {n:,}; run again to carry on")
            break
        if time.time() - tok[0] > 2700:        # the token lasts an hour
            tok = time.time(), token()
        chunk = [r["asin"] for r in todo[n:n + BATCH]]
        try:
            seen.update(fetch(chunk, tok[1]))
        except Exception as exc:
            print(f"  batch at {n} failed ({type(exc).__name__}), carrying on")
        if n and n % 500 == 0:
            print(f"  ...{n:,}/{len(todo):,} asked, {len(seen):,} filed by Amazon",
                  flush=True)
            CACHE.write_text(json.dumps(seen), encoding="utf-8")
        time.sleep(PAUSE)
    CACHE.write_text(json.dumps(seen), encoding="utf-8")
    BUDGET.close()
    print(f"\nAmazon gave a category for {len(seen):,} of {len(rows):,}\n")

    # LEARN: what each Amazon category means in our tree, from where the
    # products already sit. No hand-typed table.
    votes: dict[str, Counter] = defaultdict(Counter)
    for r in rows:
        cat = seen.get(r["asin"])
        # A product with no shelf yet has nothing to teach. It is placed below.
        if cat and r.get("subcategory"):
            votes[cat][(r["category"], r["subcategory"])] += 1

    table: dict[str, tuple[str, str]] = {}
    unsure: dict[str, dict] = {}
    for cat, tally in votes.items():
        (shelf, n), total = tally.most_common(1)[0], sum(tally.values())
        if n >= MIN_VOTES and n / total >= MIN_SHARE:
            table[cat] = shelf
        else:
            unsure[cat] = {"seen": total, "split": [
                {"shelf": f"{c}/{s}", "n": k} for (c, s), k in tally.most_common(4)]}
    print(f"learned {len(table):,} Amazon categories -> our shelves")
    print(f"{len(unsure):,} categories too split to trust (left alone)\n")

    # JUDGE each product against its own shelf.
    moves, review, agreed, spans = [], [], 0, 0
    for r in rows:
        cat = seen.get(r["asin"])
        if not cat:
            continue
        tally = votes[cat]
        total = sum(tally.values())
        mine = (r["category"], r.get("subcategory") or "(no shelf yet)")
        if not tally:                       # only shelfless products here
            review.append({"asin": r["asin"], "on": f"{mine[0]}/{mine[1]}",
                           "why": "No shelf yet, and nothing like it is on one",
                           "candidates": []})
            continue
        top, n = tally.most_common(1)[0]
        if mine == top:
            agreed += 1
        elif tally[mine] / total >= SPANS:
            spans += 1                      # the category covers this shelf too
        elif n >= MIN_VOTES and n / total >= MIN_SHARE and (
                top[0] == mine[0]
                or sum(v for (d, _s), v in tally.items() if d == top[0]) / total
                >= CROSS_DEPT_SHARE):
            moves.append({"asin": r["asin"], "from": f"{mine[0]}/{mine[1]}",
                          "to": f"{top[0]}/{top[1]}",
                          "confidence": round(n / total, 2)})
        else:
            review.append({"asin": r["asin"], "on": f"{mine[0]}/{mine[1]}",
                           "why": "Amazon files this somewhere we have no clear shelf for",
                           "candidates": [f"{c}/{sh}" for (c, sh), _ in tally.most_common(3)]})

    print(f"  agree with Amazon : {agreed:,}")
    print(f"  shelf it shares   : {spans:,}")
    print(f"  on the wrong shelf: {len(moves):,}")
    print(f"  for you to decide : {len(review):,}")

    if moves:
        print("\n  worst shelves:")
        for shelf, n in Counter(m["from"] for m in moves).most_common(8):
            print(f"    {n:4} wrong on {shelf}")
        print("\n  examples:")
        for m in moves[:6]:
            print(f"    {m['asin']}  {m['from']}  ->  {m['to']}")

    REVIEW.write_text(json.dumps(
        {"checkedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
         "note": "Our own shelf decisions. Amazon's category text is fetched, "
                 "used to decide, and not stored: the Associates IP License "
                 "allows an ASIN indefinitely but other content for 24h.",
         "agreed": agreed, "sharedShelf": spans, "moves": moves, "unsureCategories": unsure,
         # Not truncated. A capped list drops items silently, and 5 of the 9
         # strays on the Laptops shelf fell off the end of the first one.
         "forYou": review}, indent=1), encoding="utf-8")
    print(f"\nwritten to {REVIEW.relative_to(ROOT)}")

    if apply_moves and moves:
        by_asin = {m["asin"]: m["to"].split("/", 1) for m in moves}
        for r in doc["asins"]:
            if r["asin"] in by_asin:
                r["category"], r["subcategory"] = by_asin[r["asin"]]
        doc["counts"] = dict(Counter(
            f'{r["category"]}/{r.get("subcategory") or "(no shelf yet)"}' for r in doc["asins"]))
        ASINS.write_text(json.dumps(doc, indent=1), encoding="utf-8")
        print(f"moved {len(moves):,} products in {ASINS.relative_to(ROOT)}")
    elif moves:
        print("(--apply to actually move them)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
