#!/usr/bin/env python3
"""Rebuild the public feeds from the current catalogue.

They had been written once, by hand, and never again: on 27 Nov 2026 every
feed still said 21 Nov, and every URL in them pointed at /deal/<name>-<hash>/
pages that have never existed on this site. So anything subscribing to them --
a reader, an aggregator, a partner pulling our listings -- was being handed
six-day-old prices and dead links.

Now generated from data/products.json, pointing at the real deal pages, and
run by the same job that refreshes the products so they cannot drift apart
again.

Writes:
  feeds/deals.json          JSON Feed 1.1, newest 100
  feeds/deals.xml           RSS 2.0, newest 100
  api/v1/deals.json         index
  api/v1/deals/page/N.json  100 per page

Run from the repo root:  python3 scripts/build-feeds.py
"""

import html
import json
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = "https://blackfridaydealseveryday.com"
PAGE_SIZE = 100
FEED_ITEMS = 100


def slug(t: str, limit: int = 60) -> str:
    """Must match build-deal-pages.py exactly, or the feeds point at nothing."""
    s = re.sub(r"[^a-z0-9]+", "-", (t or "").lower()).strip("-")
    return (s[:limit].rstrip("-")) or "deal"


def deal_url(p) -> str:
    return f"{SITE}/deal/{slug(p.get('title'))}-{p['id']}"



def load_catalog() -> list:
    """products.json plus Rakuten's own file, merged.

    Rakuten stock cannot live in products.json: import-cj.py rewrites that file
    wholesale every three hours and would delete it, which is why Amazon
    Creator Connections has its own file too. So every reader has to merge the
    two. A missing or unreadable Rakuten file is not an error -- products.json
    on its own is still a catalogue.
    """
    rows = json.loads((ROOT / "data" / "products.json").read_text(encoding="utf-8"))
    extra = ROOT / "data" / "rakuten-products.json"
    if extra.exists():
        try:
            more = json.loads(extra.read_text(encoding="utf-8"))
            if isinstance(more, list):
                rows = rows + more
        except Exception:
            pass
    return rows

def main() -> int:
    products = [p for p in load_catalog()
                if p.get("id") and p.get("affiliate_url")]
    now = datetime.now(timezone.utc)
    stamp = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    rfc = now.strftime("%a, %d %b %Y %H:%M:%S +0000")

    # Best discounts first, the same order the site shows.
    products.sort(key=lambda p: (-(p.get("discount") or 0), p.get("title") or ""))

    def item(p):
        return {
            "id": p["id"],
            "title": p.get("title"),
            "url": deal_url(p),
            "image": p.get("image"),
            "price": p.get("price"),
            "original_price": p.get("original_price"),
            "discount_percent": p.get("discount"),
            "currency": "USD",
            "retailer": p.get("store"),
            "brand": p.get("brand"),
            "category": p.get("category"),
            "subcategory": p.get("subcategory"),
            "availability": "in_stock",
            "last_checked": stamp,
        }

    # ---- JSON Feed -------------------------------------------------------
    (ROOT / "feeds").mkdir(exist_ok=True)
    jf = {
        "version": "https://jsonfeed.org/version/1.1",
        "title": "EBF Daily Deals",
        "home_page_url": SITE + "/",
        "feed_url": SITE + "/feeds/deals.json",
        "description": "Current partner-retailer listings checked by Everyday Black Friday.",
        "items": [{
            "id": deal_url(p),
            "url": deal_url(p),
            "title": p.get("title"),
            "content_text": f"{p.get('store')}: ${p.get('price')}"
                            + (f" (was ${p.get('original_price')})"
                               if p.get("original_price") else ""),
            "image": p.get("image"),
            "date_modified": stamp,
        } for p in products[:FEED_ITEMS]],
    }
    (ROOT / "feeds" / "deals.json").write_text(
        json.dumps(jf, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")

    # ---- RSS -------------------------------------------------------------
    def e(t):
        return html.escape(str(t if t is not None else ""), quote=False)

    items = "".join(
        f"<item><guid isPermaLink=\"true\">{deal_url(p)}</guid>"
        f"<link>{deal_url(p)}</link><title>{e(p.get('title'))}</title>"
        f"<description>{e(p.get('store'))}: ${e(p.get('price'))}</description>"
        f"<pubDate>{rfc}</pubDate></item>"
        for p in products[:FEED_ITEMS])
    (ROOT / "feeds" / "deals.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<rss version="2.0"><channel><title>EBF Daily Deals</title>'
        f"<link>{SITE}/</link>"
        "<description>Current partner-retailer listings checked by "
        "Everyday Black Friday.</description>"
        f"<lastBuildDate>{rfc}</lastBuildDate>{items}</channel></rss>\n",
        encoding="utf-8")

    # ---- JSON API --------------------------------------------------------
    api = ROOT / "api" / "v1"
    if (api / "deals").exists():
        shutil.rmtree(api / "deals")       # stale pages must not survive a shrink
    (api / "deals" / "page").mkdir(parents=True, exist_ok=True)

    total = len(products)
    pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
    for n in range(1, pages + 1):
        chunk = products[(n - 1) * PAGE_SIZE:n * PAGE_SIZE]
        (api / "deals" / "page" / f"{n}.json").write_text(json.dumps({
            "version": "1.0",
            "generated_at": stamp,
            "page": n,
            "page_size": PAGE_SIZE,
            "total_items": total,
            "total_pages": pages,
            "items": [item(p) for p in chunk],
            "next_url": (f"{SITE}/api/v1/deals/page/{n+1}.json"
                         if n < pages else None),
        }, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")

    cats = {}
    for p in products:
        cats[p.get("category")] = cats.get(p.get("category"), 0) + 1
    (api / "deals.json").write_text(json.dumps({
        "version": "1.0",
        "generated_at": stamp,
        "total_items": total,
        "page_size": PAGE_SIZE,
        "total_pages": pages,
        "first_page_url": f"{SITE}/api/v1/deals/page/1.json",
        "categories": dict(sorted(cats.items())),
    }, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")

    print(f"feeds: {min(FEED_ITEMS, total)} items; api: {total} deals over {pages} pages")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
