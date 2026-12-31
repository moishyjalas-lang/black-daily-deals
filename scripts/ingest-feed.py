#!/usr/bin/env python3
"""Send the feed stores' products and prices straight to the database.

WHY, 31 Dec 2026

Until today a feed refresh reached the database only by a detour: the job
committed data/catalog.json, Cloudflare published it, and every 30 minutes
the database fetched the published file (ops.catalog_sync_tick). Three faults
came with the detour:

  * a fresh price waited up to 30 minutes after publishing to be seen;
  * the pull stamped every price "checked now", whatever its real age;
  * the pull also overwrote product_type with the feed's own label every half
    hour, undoing the classifier (scripts/stamp-product-types.py), which owns
    that column.

This sends the same rows through the ingest door (GitHub's signed identity,
fixed columns, every call logged in ops.ingest_log) the moment the catalogue
is built. fetched_at is the feed's own last_verified time. product_type and
shelves are not sent: the classifier owns them.

The 30-minute pull stays as a safety net and now follows the same rules, so
the two can never disagree about a row.

Amazon is never sent here: Amazon prices come from the price engine only, and
the door refuses them anyway.

Usage:  python3 scripts/ingest-feed.py [--dry-run]
"""
import datetime as dt
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import ingest  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
CATALOG = ROOT / "data" / "catalog.json"
# The feed's own promise of how long a price may be shown. Matches the pull.
SHOW_FOR = dt.timedelta(hours=72)


def _when(value):
    """The feed's last_verified as an aware UTC time, or None."""
    try:
        t = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)


def rows_from(products, now):
    items, prices, seen = [], [], set()
    for p in products:
        store, pid = p.get("store") or "?", p.get("id")
        if not pid or not p.get("title") or not p.get("affiliate_url") or store == "Amazon":
            continue
        if (store, pid) in seen:
            continue
        seen.add((store, pid))
        items.append({"store": store, "external_id": str(pid),
                      "category": p.get("category"), "subcategory": p.get("subcategory"),
                      "source": "feed", "last_seen": now.isoformat()})
        try:
            price = float(p.get("price"))
        except (TypeError, ValueError):
            continue
        if price <= 0:
            continue
        try:
            was = float(p["original_price"]) if p.get("original_price") not in (None, "") else None
        except (TypeError, ValueError):
            was = None
        try:
            disc = round(float(p["discount"])) if p.get("discount") not in (None, "") else None
        except (TypeError, ValueError):
            disc = None
        # never claim a check newer than now, never older than the feed says
        seen_at = min(_when(p.get("last_verified")) or now, now)
        avail = str(p.get("availability") or "in_stock")
        prices.append({"store": store, "external_id": str(pid), "title": p["title"],
                       "image_url": p.get("image"), "affiliate_url": p["affiliate_url"],
                       "price": price, "original_price": was, "discount": disc,
                       "currency": "USD", "availability": avail,
                       "in_stock": avail.lower().replace(" ", "_") not in ("out_of_stock", "outofstock"),
                       "status": "ok", "fetched_at": seen_at.isoformat(),
                       "expires_at": (seen_at + SHOW_FOR).isoformat()})
    return items, prices


def main():
    dry = "--dry-run" in sys.argv
    products = json.loads(CATALOG.read_text(encoding="utf-8"))
    if not isinstance(products, list) or len(products) < 100:
        # an empty or broken file must never be pushed over good data
        print(f"refusing: data/catalog.json holds {len(products) if isinstance(products, list) else '?'} rows")
        return 1
    now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    items, prices = rows_from(products, now)
    print(f"feed: {len(products)} products -> {len(items)} catalogue rows, {len(prices)} prices")
    if dry:
        return 0
    if not ingest.available():
        print("no GitHub identity here: run inside a workflow with id-token: write")
        return 1
    a = ingest.send("catalog_items.upsert", items)
    b = ingest.send("live_prices.upsert", prices)
    print(f"written: {a} catalogue rows, {b} prices")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
