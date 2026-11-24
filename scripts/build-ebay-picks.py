#!/usr/bin/env python3
"""Turn eBay listings collected in the browser into data/ebay-picks.json.

We have no eBay API access -- the developer account was rejected and the
partner feeds carry no US product data -- so these items are curated by hand
from eBay search pages, which is the route eBay affiliates without API
credentials actually use. Nothing here is harvested in bulk.

Input is one department at a time, as lines of:

    itemId|||title|||price|||imageId

Every link carries the Everyday Black Friday eBay Partner Network tracking
parameters, taken from data/ebay-categories.json rather than typed from
memory, so a change there flows through here.

Because these are individual listings they can end. check-ebay-picks.py
re-tests them and drops the dead ones; a card is never shown without a
checked date beside its price.
"""
import json
import pathlib
import re
import sys
from datetime import date
from urllib.parse import parse_qsl, urlsplit

ROOT = pathlib.Path(__file__).resolve().parent.parent
CATS = ROOT / "data" / "ebay-categories.json"
OUT = ROOT / "data" / "ebay-picks.json"

# Tracking params we must never invent: lifted off the links EPN generated.
TRACK_KEYS = ("mkcid", "mkrid", "siteid", "campid", "customid", "toolid", "mkevt")


def tracking():
    rows = json.loads(CATS.read_text(encoding="utf-8"))
    for row in rows:
        q = dict(parse_qsl(urlsplit(row.get("url", "")).query, keep_blank_values=True))
        if q.get("campid"):
            params = {k: q.get(k, "") for k in TRACK_KEYS}
            return "&".join(f"{k}={v}" for k, v in params.items())
    sys.exit("No campid found in ebay-categories.json -- refusing to write "
             "links that would earn nothing.")


def parse(lines):
    items = []
    for raw in lines:
        raw = raw.strip()
        if not raw or raw.count("|||") < 3:
            continue
        item_id, title, price, img = raw.split("|||", 3)
        item_id, img = item_id.strip(), img.strip()
        title = re.sub(r"\s+", " ", title).strip(" -–—")
        price = price.strip()
        if not (item_id.isdigit() and img and title and price.startswith("$")):
            continue
        items.append({
            "id": item_id,
            "title": title,
            "price": price,
            "img": f"https://i.ebayimg.com/images/g/{img}/s-l500.jpg",
        })
    return items


def main():
    if len(sys.argv) < 2:
        sys.exit("usage: build-ebay-picks.py <category-slug>   (lines on stdin)")
    cat = sys.argv[1].strip()
    track = tracking()
    items = parse(sys.stdin.read().splitlines())
    if not items:
        sys.exit(f"No usable rows for {cat} -- nothing written.")

    today = date.today().isoformat()
    for it in items:
        it["category"] = cat
        it["url"] = f"https://www.ebay.com/itm/{it['id']}?{track}"
        it["checked"] = today

    existing = []
    if OUT.exists():
        existing = [x for x in json.loads(OUT.read_text(encoding="utf-8"))
                    if x.get("category") != cat]
    merged = existing + items
    OUT.write_text(json.dumps(merged, indent=1, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    print(f"{cat}: wrote {len(items)} items ({len(merged)} total)")


if __name__ == "__main__":
    main()
