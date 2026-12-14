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

import hashlib
import html
import json
import re
import shutil
import published_outward
from datetime import datetime, timezone
from pathlib import Path

import sys
import pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from site_config import ORIGIN  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SITE = ORIGIN
PAGE_SIZE = 100
FEED_ITEMS = 100


def slug(t: str, limit: int = 60) -> str:
    """Must match build-deal-pages.py exactly, or the feeds point at nothing."""
    s = re.sub(r"[^a-z0-9]+", "-", (t or "").lower()).strip("-")
    return (s[:limit].rstrip("-")) or "deal"


def deal_url(p) -> str:
    return f"{SITE}/deal/{slug(p.get('title'))}-{p['id']}"



def load_catalog() -> list:
    """Every priced product on the site, from data/catalog.json.

    That file is built by scripts/build-catalog.py, which merges each network's
    own importer output into one list. Read it rather than merging here: when
    this merge lived in every consumer, adding Rakuten meant editing seven
    places, five got edited, and the price alerts went blind to 340 products.

    Falls back to products.json if catalog.json is missing, so a checkout that
    has not run the builder yet still produces pages rather than nothing.
    """
    catalog = ROOT / "data" / "catalog.json"
    if catalog.exists():
        rows = json.loads(catalog.read_text(encoding="utf-8"))
        if isinstance(rows, list) and rows:
            return rows
        print("::warning::data/catalog.json is empty - falling back to products.json")
    else:
        print("::warning::data/catalog.json is missing - run scripts/build-catalog.py")
    return json.loads((ROOT / "data" / "products.json").read_text(encoding="utf-8"))


def change_dates(products, stamp):
    """When each product last actually changed, not when this file was built.

    JSON Feed's date_modified and RSS's pubDate mean "when this item changed".
    They were both being set to the moment the feed was written, which told
    every subscriber that all 100 items were new on every build -- eight times
    a day once the CJ refresh is counted. A feed reader uses those dates to
    decide what to show as new, so that is not cosmetic: it is the feed crying
    wolf, and a reader that learns to ignore our dates stops surfacing the
    deals that genuinely did drop.

    So each product's meaningful fields are hashed and the hash is kept in
    data/feed-stamps.json with the date it was first seen. Unchanged product,
    unchanged date. The side effect is that a refresh which changes no prices
    now produces no feed churn either, instead of seventeen hundred lines of
    moved timestamps that hide the real changes in the history.

    A missing or unreadable ledger is not an error -- every product simply
    looks new once, which is the same position we were in before.
    """
    ledger_path = ROOT / "data" / "feed-stamps.json"
    try:
        ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
        if not isinstance(ledger, dict):
            ledger = {}
    except (OSError, json.JSONDecodeError):
        ledger = {}

    def fingerprint(p):
        # Only what a subscriber would call a change. Category moves and
        # stock-status wording are not news.
        parts = [p.get("title"), p.get("price"), p.get("original_price"),
                 p.get("discount"), p.get("image"), p.get("affiliate_url")]
        raw = "|".join("" if v is None else str(v) for v in parts)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]

    dates, fresh = {}, {}
    for prod in products:
        pid = prod["id"]
        fp = fingerprint(prod)
        prev = ledger.get(pid)
        if isinstance(prev, dict) and prev.get("h") == fp and prev.get("t"):
            dates[pid] = prev["t"]
        else:
            dates[pid] = stamp
        fresh[pid] = {"h": fp, "t": dates[pid]}

    # Products that have left the catalogue drop out of the ledger, so it
    # cannot grow without limit.
    ledger_path.write_text(
        json.dumps(fresh, indent=0, sort_keys=True) + "\n", encoding="utf-8")
    changed = sum(1 for pid in dates if dates[pid] == stamp)
    print(f"feed dates: {changed} of {len(dates)} products changed this run")
    return dates

def main() -> int:
    products = [p for p in load_catalog()
                if p.get("id") and p.get("affiliate_url")]
    now = datetime.now(timezone.utc)
    stamp = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    rfc = now.strftime("%a, %d %b %Y %H:%M:%S +0000")

    # Best discounts first, the same order the site shows.
    products.sort(key=lambda p: (-(p.get("discount") or 0), p.get("title") or ""))

    # Honest per-item dates for the feeds. See change_dates().
    modified = change_dates(products, stamp)

    def rfc_for(p):
        iso = modified.get(p["id"], stamp)
        return (datetime.strptime(iso, "%Y-%m-%dT%H:%M:%SZ")
                .replace(tzinfo=timezone.utc)
                .strftime("%a, %d %b %Y %H:%M:%S +0000"))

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
            "date_modified": modified.get(p["id"], stamp),
        } for p in products[:FEED_ITEMS]],
    }
    (ROOT / "feeds" / "deals.json").write_text(
        json.dumps(jf, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")

    # Everything in these feeds is now a promise. Subscribers and anything
    # that republishes the feed keep the URL long after the deal ends, so
    # build-ended-pages.py must leave a page there. See published_outward.py.
    added = published_outward.record(
        (p.get("id") for p in products[:FEED_ITEMS]), "feeds")
    if added:
        print(f"feeds: {added} newly published deal(s) recorded as permanent")

    # ---- RSS -------------------------------------------------------------
    def e(t):
        return html.escape(str(t if t is not None else ""), quote=False)

    items = "".join(
        f"<item><guid isPermaLink=\"true\">{deal_url(p)}</guid>"
        f"<link>{deal_url(p)}</link><title>{e(p.get('title'))}</title>"
        f"<description>{e(p.get('store'))}: ${e(p.get('price'))}</description>"
        f"<pubDate>{rfc_for(p)}</pubDate></item>"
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
