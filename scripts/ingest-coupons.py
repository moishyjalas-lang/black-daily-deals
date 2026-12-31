#!/usr/bin/env python3
"""Put the networks' coupon codes into the database, product by product.

WHY, 31 Dec 2026

The codes from CJ (scripts/import-cj-coupons.py) lived only in
data/store-coupons.json, read by the card script in the shopper's browser.
The database's coupon table (deal_coupons) was empty, so nothing that reads
the database -- deals_live, the homepage, the alert emails, the digest --
ever knew a product had a code.

This writes one deal_coupons row per product of each store that has a live
code, through the ingest door (GitHub's signed identity, fixed columns, every
call logged). deals_live then carries coupon_code and coupon_label on every
one of those products.

WHAT IT WILL NOT CLAIM

  * value stays empty. A store code can cover only some products -- Budget
    Pet Care's SAVE15 is titled for Nexgard -- so no page may compute a saving
    from it. The code and its own title are shown; the saving is the store's
    to apply at checkout.
  * a code is shown for at most HOLD after it was last confirmed, however
    far away its listed end date is. The job runs every 3 hours, so a code
    the network withdraws is off every page within half a day, and one with
    a real end date goes at that date.
  * Amazon is never sent: the door refuses Amazon coupons until their source
    is decided.

Usage:  python3 scripts/ingest-coupons.py [--dry-run]
"""
import datetime as dt
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import ingest  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
COUPONS = ROOT / "data" / "store-coupons.json"
CATALOG = ROOT / "data" / "catalog.json"
HOLD = dt.timedelta(hours=12)


def _utc(value):
    if not value:
        return None
    try:
        t = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    # import-cj-coupons.py writes CJ's times as UTC without a suffix
    return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)


def rows_from(stores, products, now):
    by_store = {}
    for p in products:
        name = str(p.get("store") or "")
        if name and p.get("id") and name != "Amazon":
            by_store.setdefault(name.lower().strip(), []).append((name, str(p["id"])))
    rows, report = [], []
    for key, c in stores.items():
        code = str(c.get("code") or "").strip()
        ends = _utc(c.get("ends"))
        seen = _utc(c.get("seen")) or now
        if not code or (ends and ends <= now):
            continue
        until = min(ends, now + HOLD) if ends else now + HOLD
        items = by_store.get(key.lower().strip(), [])
        report.append((c.get("store") or key, code, len(items), until))
        for name, pid in items:
            rows.append({"store": name, "external_id": pid, "kind": "code", "value": None,
                         "code": code, "label": str(c.get("title") or "Store coupon")[:140],
                         "source": "cj", "confirmed_at": min(seen, now).isoformat(),
                         "expires_at": until.isoformat()})
    return rows, report


def main():
    dry = "--dry-run" in sys.argv
    if not COUPONS.exists():
        print("no data/store-coupons.json: nothing to send")
        return 0
    stores = json.loads(COUPONS.read_text(encoding="utf-8")).get("stores", {})
    products = json.loads(CATALOG.read_text(encoding="utf-8"))
    now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    rows, report = rows_from(stores, products, now)
    for store, code, n, until in report:
        print(f"  {store:<22} {code:<16} {n:>4} product(s), shown until {until:%Y-%m-%d %H:%M} UTC")
    print(f"{len(rows)} coupon row(s)")
    if dry or not rows:
        return 0
    if not ingest.available():
        print("no GitHub identity here: run inside a workflow with id-token: write")
        return 1
    print(f"written: {ingest.send('deal_coupons.upsert', rows)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
