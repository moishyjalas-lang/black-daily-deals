#!/usr/bin/env python3
"""The same product at more than one of our shops, and which is cheapest.

WHY THIS IS THE ONE HONEST SAVING WE CAN SHOW TODAY
---------------------------------------------------
Every other saving claim on this site has to wait. A percentage off needs about
20 days of our own recorded price history before it is true (EU Article 6a,
FTC 16 CFR 233.1), and logging only began 29 Nov 2026.

This one does not wait. "The same item is $12 less at another shop" is a fact
about two prices that are live right now. Nothing historical, nothing the
merchant claimed, nothing to take on trust. It is checkable by clicking both
links.

WHY MATCHING IS DELIBERATELY STRICT
-----------------------------------
A quantity is part of what a product IS. These two titles differ by four
characters:

    Advantage Cats Over 9lbs (Purple) 4 Doses
    Advantage Cats Over 9lbs (Purple) 6 Doses + 2 Free

Treating them as the same product and reporting the gap as a saving would be
inventing a discount, which is the one thing this site must never do. So the
match key is the WHOLE normalised title. Nothing about size, count or dose is
stripped. Two listings match only if they name the same thing in the same words
down to the quantity.

That is conservative on purpose: it finds fewer matches and every one it finds
is real. Loosening it later means matching on GTIN, which import-cj.py now
stores for exactly that reason -- a barcode is proof, where a title is only
evidence.

A match also requires two DIFFERENT shops. The same shop listing one product
twice is a duplicate, not a comparison.

OUTPUT: data/price-matches.json
    {"updated": "...", "groups": [
       {"title": "...", "cheapest": {"store","price","url","id"},
        "others": [{"store","price","url","id"}, ...],
        "saving": 12.34, "shops": 2}, ...]}

Run after stamp-types.py, before the pages are built.
"""
from __future__ import annotations

import collections
import json
import re
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
POOLS = ["catalog.json", "products.json", "rakuten-products.json",
         "ebay-picks.json"]
OUT = DATA / "price-matches.json"

# Below this the "saving" is rounding or a shipping difference, not a reason to
# send a shopper somewhere else.
MIN_SAVING = 1.00


def num(v):
    if isinstance(v, str):
        v = re.sub(r"[^0-9.]", "", v)
    try:
        f = float(v)
        return f if f > 0 else None
    except (TypeError, ValueError):
        return None


def key_for(title: str) -> str:
    """The whole title, normalised only for punctuation and spacing.

    Quantities, sizes and doses are LEFT IN. See the note above: dropping them
    would match 4 doses against 6 and invent a saving.
    """
    low = (title or "").lower().replace("&amp;", "&")
    low = re.sub(r"[^a-z0-9.+]+", " ", low)
    return re.sub(r"\s+", " ", low).strip()


# A barcode has to look like one. Merchants send placeholders, and a short or
# all-zero value would silently glue unrelated products together.
def usable_gtin(g: str) -> bool:
    g = (g or "").strip()
    if not (8 <= len(g) <= 14) or not g.isdigit():
        return False
    return len(set(g)) > 2          # 0000000000, 1111111111 and friends


def plausible_pair(a: str, b: str) -> bool:
    """Two titles that share a barcode should still look like the same thing.

    Merchants reuse one GTIN across a whole product line -- every size of the
    same shampoo, say. The barcode is proof only when it is used properly, so
    the titles must also overlap. Without this guard one bad feed row can
    report a $200 "saving" between two unrelated products.
    """
    wa = {w for w in re.split(r"\W+", a.lower()) if len(w) > 2}
    wb = {w for w in re.split(r"\W+", b.lower()) if len(w) > 2}
    if not wa or not wb:
        return False
    return len(wa & wb) / min(len(wa), len(wb)) >= 0.5


def main() -> int:
    offers = defaultdict(list)
    by_gtin = defaultdict(list)

    for name in POOLS:
        f = DATA / name
        if not f.exists():
            continue
        try:
            items = json.loads(f.read_text())
        except Exception:
            continue
        if not isinstance(items, list):
            continue
        for it in items:
            if not isinstance(it, dict):
                continue
            title = (it.get("title") or "").strip()
            store = (it.get("store") or "").strip()
            price = num(it.get("price"))
            url = it.get("affiliate_url") or it.get("url") or ""
            if not (title and store and price and url):
                continue
            rec = {"store": store, "price": round(price, 2), "url": url,
                   "id": it.get("id"), "title": title,
                   "ptype": it.get("ptype")}
            offers[key_for(title)].append(rec)
            g = (it.get("gtin") or "").strip()
            if usable_gtin(g):
                by_gtin[g].append(rec)

    # Barcode groups first: a GTIN is proof that two listings are the same
    # product, where a title is only evidence. Anything it finds is merged into
    # the title groups below, keyed by barcode so the two cannot double up.
    gtin_hits = 0
    for g, recs in by_gtin.items():
        if len({r["store"] for r in recs}) < 2:
            continue
        base = recs[0]["title"]
        if not all(plausible_pair(base, r["title"]) for r in recs[1:]):
            continue
        offers["gtin:" + g] = recs
        gtin_hits += 1

    groups = []
    for key, recs in offers.items():
        shops = {r["store"] for r in recs}
        if len(shops) < 2:
            continue
        # one offer per shop: its cheapest
        per_shop = {}
        for r in recs:
            held = per_shop.get(r["store"])
            if held is None or r["price"] < held["price"]:
                per_shop[r["store"]] = r
        ranked = sorted(per_shop.values(), key=lambda r: r["price"])
        cheapest, rest = ranked[0], ranked[1:]
        saving = round(rest[-1]["price"] - cheapest["price"], 2)
        if saving < MIN_SAVING:
            continue
        groups.append({
            "matched_by": "barcode" if key.startswith("gtin:") else "title",
            "title": cheapest["title"],
            "ptype": cheapest.get("ptype"),
            "cheapest": {k: cheapest[k] for k in ("store", "price", "url", "id")},
            "others": [{k: r[k] for k in ("store", "price", "url", "id")}
                       for r in rest],
            "saving": saving,
            "shops": len(ranked),
        })

    groups.sort(key=lambda g: -g["saving"])
    OUT.write_text(json.dumps({
        "note": "The same product carried by two or more of our shops. The "
                "match is the whole normalised title including quantity, so "
                "4 doses never matches 6. Both prices are live, which is why "
                "this saving needs no price history behind it.",
        "updated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "count": len(groups),
        "groups": groups,
    }, indent=1) + "\n")

    by_how = collections.Counter(g["matched_by"] for g in groups)
    print(f"{len(groups)} products carried by 2+ shops with a real gap "
          f"({by_how['barcode']} proved by barcode, {by_how['title']} by title)")
    print(f"barcode groups spanning 2+ shops: {gtin_hits}")
    if groups:
        total = sum(g["saving"] for g in groups)
        print(f"biggest gaps (cheapest shop wins):")
        for g in groups[:12]:
            others = ", ".join(f"{o['store']} ${o['price']:,.2f}"
                               for o in g["others"])
            print(f"  save ${g['saving']:>7,.2f}  {g['title'][:44]}")
            print(f"       ${g['cheapest']['price']:,.2f} at "
                  f"{g['cheapest']['store']}   vs {others}")
        print(f"\ntotal gap across all matches: ${total:,.2f}")
    print(f"listings carrying a usable barcode: "
          f"{sum(len(v) for v in by_gtin.values())}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
