#!/usr/bin/env python3
"""Import Banggood products through their Affiliate Data API.

Banggood is the first source we have with a real product API rather than a
feed file, and the first that publishes a merchant's own previous price
(`market_price`) on every product. That second fact is the reason this
importer exists: 72% of the catalogue carries no was-price, which is why
seven of nine departments show zero discounts and Google refuses them.

    https://affapi.banggood.com

WHAT THIS WILL NOT DO
---------------------
It will not invent a was-price. `market_price` comes from Banggood or the
product is imported with `original_price: None` and no discount. There is no
fallback to our own recorded prices and no estimation. See the standing rule
in the project notes: a reference price we made up is a legal problem, not a
formatting one.

It will not put junk on the site. Banggood's catalogue is mostly small Chinese
factory brands sold under their own name, with a minority of real brands
(Xiaomi, Baseus, Ugreen, Lenovo, and their house brand BlitzWolf). Everything
here goes through the same policy filters as the marketplace stores in
import-cj.py -- imported from that file rather than copied, so there is one
copy of the rule.

CREDENTIALS
-----------
    BANGGOOD_API_KEY      the App key   (public half, safe in logs)
    BANGGOOD_API_SECRET   the App secret (never logged, never committed)

Both live in GitHub repo secrets and arrive as environment variables. They are
never read from a file in this repo.

STATUS AT THE TIME OF WRITING (6 Dec 2026)
------------------------------------------
Banggood issues the key pair automatically, but step 2 of their own process is
"Send an email to affiliate@Banggood.com to get permission". Until that is
granted the endpoints answer "Don't have right to access the API". This script
has therefore been exercised against recorded fixtures only -- the signing,
filtering and record shaping are tested; the live calls are NOT. The first
real run should be done with --dry-run and read before anything is published.
"""

import hashlib
import json
import os
import random
import string
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from safe_write import write_text            # noqa: E402

BASE = "https://affapi.banggood.com"
OUT = ROOT / "data" / "banggood-products.json"

# How many products to keep in total, and per category, on a single run.
# A new shop starts small so its first import cannot flood the site -- the
# same reasoning as the cap of 120 in the CJ auto-discovery path.
TOTAL_CAP = 400
PER_CATEGORY_CAP = 60

# Their docs do not describe a page parameter for /product/list, but the
# response carries page_total, so one is assumed and the result checked. This
# is a hard stop in case the server ignores `page` and hands back page 1
# forever -- without it a category of 2 products would loop until the cap.
MAX_PAGES = 12

# Seconds between calls. Their docs publish no rate limit, so this is
# deliberately conservative: being throttled or banned on day one would cost
# far more than the extra minutes.
THROTTLE = 0.35

# A detail call per product is what buys us the was-price. It is also the
# expensive part, so it is only spent on products that already passed every
# filter.
DETAIL_TIMEOUT = 15


# --------------------------------------------------------------------------
# Policy filters, imported from import-cj.py rather than duplicated.
# --------------------------------------------------------------------------

def _cj():
    """Load import-cj.py as a module (its name has a dash, so no plain import)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "import_cj", ROOT / "scripts" / "import-cj.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# --------------------------------------------------------------------------
# Auth
# --------------------------------------------------------------------------

def _nonce(n=16):
    return "".join(random.choice(string.ascii_letters + string.digits)
                   for _ in range(n))


def _signature(params, secret, order="key"):
    """MD5 of the signing string.

    Settled 6 Dec 2026 from Banggood's own PHP sample (banggoodAPI.php):

        $preArr = array_merge($this->__params, ['api_secret' => $secret]);
        ksort($preArr);
        $signature = http_build_query($preArr);
        $this->__params['signature'] = md5($signature);

    So: sort by KEY, then url-encode as key=value&key=value, then MD5. Their
    PDF describes sorting "the values", which is why this used to try both --
    the PDF is wrong, and the code is the authority. Value-ordering is kept
    only as a fallback in case an older endpoint still wants it.

    http_build_query percent-encodes, so urlencode is used rather than a plain
    join: identical for the integers here, but not if a secret ever contains a
    character that needs escaping.
    """
    items = dict(params)
    items["api_secret"] = secret
    if order == "value":
        pairs = sorted(items.items(), key=lambda kv: str(kv[1]))
    else:
        pairs = sorted(items.items(), key=lambda kv: kv[0])
    raw = urllib.parse.urlencode(pairs)
    return hashlib.md5(raw.encode("utf-8")).hexdigest()


def _get(path, params=None, token=None, timeout=20):
    url = BASE + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={
        "User-Agent": "EverydayBlackFriday/1.0 (+https://www.blackfridaydealseveryday.com)",
        "Accept": "application/json",
    })
    if token:
        req.add_header("access-token", token)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def get_token(api_key, api_secret):
    """Fetch an access token. Returns (token, expires_at, signing_order)."""
    last = None
    for order in ("key", "value"):
        params = {
            "api_key": api_key,
            "noncestr": _nonce(),
            "timestamp": str(int(time.time())),
        }
        params["signature"] = _signature(params, api_secret, order)
        try:
            d = _get("/getAccessToken", params)
        except urllib.error.HTTPError as e:
            last = "HTTP %s on /getAccessToken" % e.code
            continue
        except Exception as e:                      # noqa: BLE001
            last = "%s: %s" % (type(e).__name__, e)
            continue
        result = (d or {}).get("result") or {}
        token = result.get("access_token") or (d or {}).get("access_token")
        if token:
            ttl = int(result.get("expires_in") or d.get("expires_in") or 7200)
            print("  auth ok (signature sorted by %s), token good for %ss"
                  % (order, ttl))
            return token, time.time() + ttl - 120, order
        # A refused call is the documented "no permission yet" state, and it
        # is not a bug to be retried differently.
        msg = json.dumps(d)[:200] if d else "empty response"
        last = msg
        if "right" in msg.lower() or "permission" in msg.lower():
            break
    raise SystemExit(
        "Banggood auth failed: %s\n"
        "If this says the account has no right to access the API, that is\n"
        "step 2 of their process -- email affiliate@banggood.com for\n"
        "permission. The key pair alone is not enough." % last)


# --------------------------------------------------------------------------
# Reading the catalogue
# --------------------------------------------------------------------------

def _rows(d, *names):
    """Pull a list out of a response whatever level they wrapped it at."""
    if not isinstance(d, dict):
        return []
    for n in names:
        v = d.get(n)
        if isinstance(v, list):
            return v
    r = d.get("result")
    if isinstance(r, dict):
        return _rows(r, *names)
    if isinstance(r, list):
        return r
    return []


def categories(token):
    d = _get("/product/category", {}, token)
    out = []
    for c in _rows(d, "category_list", "categories"):
        cid = c.get("category_id") or c.get("id")
        if cid:
            out.append((str(cid), (c.get("category_name")
                                   or c.get("name") or "").strip()))
    return out


def product_list(token, category_id, page=1):
    p = {"currency": "USD", "lang": "en-GB", "page": page}
    if category_id:
        p["category_id"] = category_id
    return _get("/product/list", p, token)


def product_rows(token, category_id, label=""):
    """Yield every product row in a category, page by page.

    /product/list returns one page at a time. Reading only the first page --
    which is what this did until the gap was spotted -- silently caps every
    category at whatever Banggood puts on page one, so most of the catalogue
    would never be seen and nothing would look wrong.

    Stops on: an empty page, page_total reached, a repeat of the previous
    page's first product id (the server ignoring `page`), or MAX_PAGES.
    """
    last_first = None
    for page in range(1, MAX_PAGES + 1):
        try:
            d = product_list(token, category_id, page)
        except Exception as e:                      # noqa: BLE001
            print("  %s page %d: %s" % (label or category_id, page, e))
            return
        time.sleep(THROTTLE)
        rows = _rows(d, "product_list", "products")
        if not rows:
            return
        first = str((rows[0] or {}).get("product_id") or "")
        if first and first == last_first:
            # Same page served again: the server is ignoring `page`.
            return
        last_first = first
        for r in rows:
            yield r
        total = (d or {}).get("page_total")
        if isinstance(total, dict):
            total = total.get("page_total")
        try:
            if total is not None and page >= int(total):
                return
        except (TypeError, ValueError):
            pass


def market_price(token, product_id):
    """The merchant's own previous price, or None.

    Lives only on /product/detail, inside warehouse_list. The US warehouse is
    preferred when present, because a price from the CN warehouse is not the
    price a US shopper is shown.
    """
    try:
        d = _get("/product/detail",
                 {"product_id": product_id, "currency": "USD", "lang": "en-GB"},
                 token, timeout=DETAIL_TIMEOUT)
    except Exception:                               # noqa: BLE001
        return None, None
    whs = _rows(d, "warehouse_list")
    if not whs:
        r = (d or {}).get("result") or {}
        whs = r.get("warehouse_list") or []
    if not whs:
        return None, None
    pick = None
    for w in whs:
        name = str(w.get("warehouse") or "").upper()
        if name.startswith("US") or name == "USA":
            pick = w
            break
    pick = pick or whs[0]
    return _money(pick.get("market_price")), _money(pick.get("warehouse_price"))


def _money(v):
    if v in (None, "", "0", 0):
        return None
    try:
        f = float(str(v).replace("$", "").replace(",", "").strip())
    except (TypeError, ValueError):
        return None
    return round(f, 2) if f > 0 else None


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------

def main():
    dry = "--dry-run" in sys.argv
    api_key = os.environ.get("BANGGOOD_API_KEY", "").strip()
    api_secret = os.environ.get("BANGGOOD_API_SECRET", "").strip()
    if not api_key or not api_secret:
        raise SystemExit(
            "BANGGOOD_API_KEY and BANGGOOD_API_SECRET must be set.\n"
            "They belong in GitHub repo secrets, never in this repo.")

    cj = _cj()
    token, _expires, _order = get_token(api_key, api_secret)

    cats = categories(token)
    print("categories: %d" % len(cats))
    if not cats:
        raise SystemExit("No categories returned -- stopping rather than "
                         "writing an empty catalogue over a good one.")

    out, seen = [], set()
    no_was = skipped_policy = skipped_unplaced = 0
    unplaced = []

    for cid, cname in cats:
        if len(out) >= TOTAL_CAP:
            break
        kept_here = 0
        for x in product_rows(token, cid, cname):
            if kept_here >= PER_CATEGORY_CAP or len(out) >= TOTAL_CAP:
                break
            pid = str(x.get("product_id") or "").strip()
            title = (x.get("product_name") or "").strip()
            url = (x.get("product_url") or "").strip()
            img = (x.get("view_image") or x.get("list_grid_image")
                   or x.get("small_image") or "").strip()
            if not (pid and title and url and img):
                continue
            if pid in seen:
                continue

            # ---- policy, before any paid-for detail call ----
            low = title.lower()
            if any(w in low for w in cj.BLOCK):
                skipped_policy += 1
                continue
            if any(w in low for w in cj.UNFIT):
                skipped_policy += 1
                continue
            if not cj.english_only(title):
                skipped_policy += 1
                continue
            # Banggood is a marketplace, so it gets the marketplace gate:
            # a readable title and a price that is not pocket-change junk.
            if not cj.readable(title):
                skipped_policy += 1
                continue
            if cj.mostly_part_number(title):
                skipped_policy += 1
                continue

            now = _money(x.get("product_coupon_price")) or _money(x.get("product_price"))
            if not now or now < cj.MIN_MARKETPLACE_PRICE:
                skipped_policy += 1
                continue

            # Banggood's own category name is the one trustworthy statement
            # of what a product IS, so it is handed to the classifier the same
            # way a Google category is -- and kept on the record afterwards,
            # for the reason spelled out in import-cj.py: throwing it away
            # leaves the type layer guessing from titles alone.
            slug, how = cj.dept_for(title, cname)
            if how == "unplaced" or not slug:
                skipped_unplaced += 1
                unplaced.append({"store": "Banggood", "title": title,
                                 "googleCategory": cname})
                continue

            # ---- only now spend a detail call, for the real was-price ----
            was, wh_price = market_price(token, pid)
            time.sleep(THROTTLE)
            if wh_price and wh_price > 0:
                now = wh_price
            # A was-price is only a was-price if it is actually higher.
            if not (was and was > now):
                was = None
                no_was += 1

            disc = int(round((was - now) / was * 100)) if was else None
            sub = cj.sub_for(slug, cname) or cj.sub_from_title(slug, title)
            out.append({
                "id": "bg" + pid,
                "title": title,
                "image": cj.secure(img),
                "affiliate_url": url,
                "store": "Banggood",
                "brand": None,
                "price": now,
                "original_price": was,
                "discount": disc,
                "category": slug,
                "subcategory": sub,
                "type": cj.type_from_title(slug, sub, title),
                "gpc": cname or None,
                "gtin": None,
                "mpn": None,
                "source": "banggood",
            })
            seen.add(pid)
            kept_here += 1

        if kept_here:
            print("  %-28s %3d kept" % (cname[:28], kept_here))

    out.sort(key=lambda p: (-(p["discount"] or 0), p["title"]))

    with_was = sum(1 for p in out if p["original_price"])
    print("\nkept %d products, %d with a real was-price (%d%%)"
          % (len(out), with_was,
             round(with_was / len(out) * 100) if out else 0))
    print("dropped: %d on policy, %d unplaceable, %d had no market_price"
          % (skipped_policy, skipped_unplaced, no_was))

    if not out:
        raise SystemExit("Nothing passed the filters -- not writing an empty "
                         "file over a good one.")

    out, dropped = cj.drop_dead_images(out)
    if dropped:
        print("dropped %d with dead images" % dropped)

    if dry:
        print("\n--dry-run: nothing written. First three records:")
        print(json.dumps(out[:3], indent=1, ensure_ascii=False))
        return

    write_text(OUT, json.dumps(out, indent=1, ensure_ascii=False) + "\n")
    print("wrote %s" % OUT.relative_to(ROOT))

    if unplaced:
        p = ROOT / "data" / "banggood-needs-sorting.json"
        write_text(p, json.dumps(unplaced, indent=1, ensure_ascii=False) + "\n")
        print("wrote %s (%d for a person to read)"
              % (p.relative_to(ROOT), len(unplaced)))


if __name__ == "__main__":
    main()
