#!/usr/bin/env python3
"""Offline test for import-banggood.py.

The live API is unreachable until Banggood grants API permission, so every
network call is stubbed with fixtures here. What this DOES prove: the policy
filters drop what they must, the was-price is only ever taken from Banggood's
own market_price, and the record that comes out matches the shape the rest of
the site reads.

Run: python3 scripts/test_import_banggood.py
"""

import importlib.util
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

spec = importlib.util.spec_from_file_location(
    "bg", ROOT / "scripts" / "import-banggood.py")
bg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bg)

# ---------------------------------------------------------------- fixtures

CATEGORIES = {"result": {"category_list": [
    # A category name the classifier recognises...
    {"category_id": "2200", "category_name": "Electronics"},
    # ...and one it does not. Products under it must go to needs-sorting for
    # a person to read, never onto the nearest shelf. That is the contract.
    {"category_id": "9900", "category_name": "RC Hobby & Outdoor Fun"},
]}}

PRODUCTS = [
    # 0. good: real discount, passes everything
    {"product_id": "1001", "product_name": "Baseus 65W GaN USB-C Wall Charger",
     "product_url": "https://www.banggood.com/p-1001.html",
     "product_price": "28.99", "view_image": "http://img.bg.com/1001.jpg"},
    # 1. good but no real was-price (market_price <= price)
    {"product_id": "1002", "product_name": "Ugreen 2m Braided USB-C Cable",
     "product_url": "https://www.banggood.com/p-1002.html",
     "product_price": "13.50", "view_image": "https://img.bg.com/1002.jpg"},
    # 2. UNFIT: vape
    {"product_id": "1003", "product_name": "Portable Vape Pen Starter Kit",
     "product_url": "https://www.banggood.com/p-1003.html",
     "product_price": "25.00", "view_image": "https://img.bg.com/1003.jpg"},
    # 3. UNFIT: bong
    {"product_id": "1004", "product_name": "Glass Water Bong Smoking Pipe",
     "product_url": "https://www.banggood.com/p-1004.html",
     "product_price": "19.00", "view_image": "https://img.bg.com/1004.jpg"},
    # 4. BLOCK: counterfeit bait
    {"product_id": "1005", "product_name": "Luxury Designer 1:1 Gucci Style Handbag",
     "product_url": "https://www.banggood.com/p-1005.html",
     "product_price": "45.00", "view_image": "https://img.bg.com/1005.jpg"},
    # 5. too cheap for a marketplace listing
    {"product_id": "1006", "product_name": "Silicone Kitchen Spatula Set",
     "product_url": "https://www.banggood.com/p-1006.html",
     "product_price": "3.20", "view_image": "https://img.bg.com/1006.jpg"},
    # 6. UNFIT: adult
    {"product_id": "1007", "product_name": "Sexy Lingerie Set for Women",
     "product_url": "https://www.banggood.com/p-1007.html",
     "product_price": "22.00", "view_image": "https://img.bg.com/1007.jpg"},
    # 7. coupon price should win over list price
    {"product_id": "1008", "product_name": "Xiaomi Mi Smart Band Fitness Tracker",
     "product_url": "https://www.banggood.com/p-1008.html",
     "product_price": "49.99", "product_coupon_price": "39.99",
     "view_image": "https://img.bg.com/1008.jpg"},
]

# market_price / warehouse_price per product id
DETAIL = {
    "1001": {"market_price": "49.99", "warehouse_price": "28.99"},
    "1002": {"market_price": "13.50", "warehouse_price": "13.50"},  # no real cut
    "1008": {"market_price": "59.99", "warehouse_price": "39.99"},
    "3001": {"market_price": "44.00", "warehouse_price": "31.00"},
}


UNKNOWN_CAT_PRODUCTS = [
    # Placeable by its title even though the category means nothing to us --
    # that is allowed, and is how import-cj.py already works.
    {"product_id": "2001", "product_name": "Eachine Mini Quadcopter Drone 4K",
     "product_url": "https://www.banggood.com/p-2001.html",
     "product_price": "89.00", "view_image": "https://img.bg.com/2001.jpg"},
    # Placeable by neither category nor title. This is the one that must NOT
    # be guessed onto a shelf.
    {"product_id": "2002", "product_name": "Multifunction Portable Device Holder Stand",
     "product_url": "https://www.banggood.com/p-2002.html",
     "product_price": "16.00", "view_image": "https://img.bg.com/2002.jpg"},
]


# Only reachable by asking for page 2. If the importer reads page 1 alone,
# this product never appears and most of the catalogue is silently invisible.
PAGE_TWO_PRODUCTS = [
    {"product_id": "3001", "product_name": "Lenovo Wireless Bluetooth Earbuds",
     "product_url": "https://www.banggood.com/p-3001.html",
     "product_price": "31.00", "view_image": "https://img.bg.com/3001.jpg"},
]

CALLS = []


def fake_get(path, params=None, token=None, timeout=20):
    if path == "/getAccessToken":
        return {"result": {"access_token": "TESTTOKEN", "expires_in": 7200}}
    if path == "/product/category":
        return CATEGORIES
    if path == "/product/list":
        cid = str((params or {}).get("category_id"))
        page = int((params or {}).get("page") or 1)
        CALLS.append((cid, page))
        if cid == "9900":
            return {"result": {"product_list": UNKNOWN_CAT_PRODUCTS},
                    "page_total": 1}
        if page == 1:
            return {"result": {"product_list": PRODUCTS}, "page_total": 2}
        if page == 2:
            return {"result": {"product_list": PAGE_TWO_PRODUCTS},
                    "page_total": 2}
        # Page 3 must never be requested: page_total said 2.
        raise AssertionError("asked for page %d when page_total was 2" % page)
    if path == "/product/detail":
        pid = str((params or {}).get("product_id"))
        d = DETAIL.get(pid)
        if not d:
            return {"result": {}}
        return {"result": {"warehouse_list": [dict(warehouse="USA", **d)]}}
    raise AssertionError("unexpected path " + path)


# ------------------------------------------------------------------- run

def run():
    bg._get = fake_get
    bg.THROTTLE = 0
    cj = bg._cj()
    cj.drop_dead_images = lambda products, **kw: (products, 0)
    bg._cj = lambda: cj

    os.environ["BANGGOOD_API_KEY"] = "testkey"
    os.environ["BANGGOOD_API_SECRET"] = "testsecret"

    captured = {}
    bg.write_text = lambda p, s: captured.__setitem__(str(p), s)

    bg.main()

    path = [k for k in captured if k.endswith("banggood-products.json")]
    assert path, "no product file written"
    got = json.loads(captured[path[0]])
    by_id = {p["id"]: p for p in got}

    fails, total = [], []

    def check(label, cond):
        total.append(label)
        print(("  PASS  " if cond else "  FAIL  ") + label)
        if not cond:
            fails.append(label)

    print("\npolicy filters")
    check("vape dropped",            "bg1003" not in by_id)
    check("bong dropped",            "bg1004" not in by_id)
    check("counterfeit bait dropped", "bg1005" not in by_id)
    check("adult item dropped",      "bg1007" not in by_id)
    check("sub-$12 junk dropped",    "bg1006" not in by_id)

    print("\nwas-price handling")
    a = by_id.get("bg1001")
    check("real discount kept", bool(a))
    if a:
        check("  original_price is Banggood's market_price", a["original_price"] == 49.99)
        check("  price is the warehouse price", a["price"] == 28.99)
        check("  discount computed, not invented", a["discount"] == 42)
    b = by_id.get("bg1002")
    check("product with no real cut still imported", bool(b))
    if b:
        check("  original_price is None, NOT synthesised", b["original_price"] is None)
        check("  discount is None", b["discount"] is None)

    print("\ncoupon price")
    c = by_id.get("bg1008")
    check("coupon product kept", bool(c))
    if c:
        check("  warehouse price used", c["price"] == 39.99)
        check("  was-price from market_price", c["original_price"] == 59.99)

    print("\nrecord shape")
    if a:
        for f in ("id", "title", "image", "affiliate_url", "store", "price",
                  "original_price", "discount", "category", "subcategory",
                  "type", "source"):
            check("  has %s" % f, f in a)
        check("  store is Banggood", a["store"] == "Banggood")
        check("  source is banggood", a["source"] == "banggood")
        check("  image forced to https", a["image"].startswith("https://"))

    print("\nunplaceable products are never guessed onto a shelf")
    check("placeable-by-title item IS published", "bg2001" in by_id)
    check("unplaceable item is NOT published", "bg2002" not in by_id)
    sorting = [k for k in captured if k.endswith("banggood-needs-sorting.json")]
    check("needs-sorting file written", bool(sorting))
    if sorting:
        rows = json.loads(captured[sorting[0]])
        titles = " | ".join(r["title"] for r in rows)
        check("  unplaceable item listed for a person to read",
              "Device Holder Stand" in titles)

    print("\npagination")
    p2 = by_id.get("bg3001")
    check("product that exists only on page 2 was imported", bool(p2))
    if p2:
        check("  its was-price came through too", p2["original_price"] == 44.0)
    check("page 2 of the mapped category was requested", ("2200", 2) in CALLS)
    check("stopped at page_total, never asked for page 3",
          ("2200", 3) not in CALLS)
    check("single-page category not over-fetched", ("9900", 2) not in CALLS)

    print("\n%d checks, %d failed" % (len(total), len(fails)))
    if fails:
        print("\nFAILURES:")
        for f in fails:
            print("  - " + f)
        return 1
    print("all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(run())
