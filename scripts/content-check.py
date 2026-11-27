#!/usr/bin/env python3
"""Content and data bug check for blackfridaydealseveryday.com.

health-check.py checks that the plumbing is sound -- tags, 404s, canonicals,
secrets, RLS. This one checks the thing a visitor actually sees: whether the
products are real, whole, priced sensibly, and whether their pictures load.

A shopper does not notice a missing canonical tag. They notice a grey box where
a photo should be, a 50% badge on a price that is not 50% off, and a link that
goes nowhere. Those are the bugs that cost trust, and they are invisible from
the code -- they only show up by fetching the live data and pulling on it.

Run:  python3 scripts/content-check.py            (samples images)
      python3 scripts/content-check.py --all      (checks every image)
Exit: 0 clean, 1 something is wrong.
"""

import json
import random
import re
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

SITE = "https://blackfridaydealseveryday.com"
IMAGE_SAMPLE = 220          # per feed, unless --all
THREADS = 24
TIMEOUT = 15

failures: list[str] = []
warnings: list[str] = []
passes = 0


def check(name: str, ok: bool, detail: str = "") -> bool:
    global passes
    if ok:
        passes += 1
        print(f"  pass  {name}")
    else:
        failures.append(f"{name}: {detail}")
        print(f"  FAIL  {name}  {detail}")
    return ok


def warn(name: str, detail: str) -> None:
    warnings.append(f"{name}: {detail}")
    print(f"  warn  {name}  {detail}")


def feed(name: str):
    url = f"{SITE}/data/{name}?cc=1"
    req = urllib.request.Request(url, headers={"User-Agent": "EBF-content-check"})
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.loads(r.read().decode())


def head_ok(url: str) -> tuple[str, int]:
    """A HEAD, falling back to a ranged GET: some CDNs refuse HEAD."""
    for method in ("HEAD", "GET"):
        try:
            req = urllib.request.Request(url, method=method, headers={
                "User-Agent": "Mozilla/5.0 (compatible; EBF-content-check)",
                "Range": "bytes=0-0" if method == "GET" else "",
            })
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                if r.status < 400:
                    return url, r.status
        except urllib.error.HTTPError as e:
            if method == "GET" or e.code not in (403, 405):
                return url, e.code
        except Exception:                                     # noqa: BLE001
            if method == "GET":
                return url, 0
    return url, 0


# ------------------------------------------------------------ completeness
def check_required_fields(name, rows, fields, id_key="id"):
    missing = {}
    for r in rows:
        for f in fields:
            v = r.get(f)
            if v is None or (isinstance(v, str) and not v.strip()):
                missing.setdefault(f, []).append(str(r.get(id_key, "?")))
    for f, ids in missing.items():
        check(f"{name}: every item has {f}", False,
              f"{len(ids)} missing, e.g. {', '.join(ids[:4])}")
    if not missing:
        check(f"{name}: every item has {', '.join(fields)}", True)


def check_unique_ids(name, rows, id_key="id"):
    seen, dupes = set(), set()
    for r in rows:
        i = r.get(id_key)
        if i in seen:
            dupes.add(str(i))
        seen.add(i)
    check(f"{name}: no duplicate ids", not dupes,
          f"{len(dupes)} duplicated, e.g. {', '.join(sorted(dupes)[:5])}")


def check_prices(name, rows):
    """Bad money is worse than no money: a wrong badge is a lie to a shopper."""
    nonpos, inverted, badpct = [], [], []
    for r in rows:
        rid = str(r.get("id", "?"))
        try:
            price = float(r.get("price") or 0)
        except (TypeError, ValueError):
            nonpos.append(rid); continue
        if price <= 0:
            nonpos.append(rid); continue
        orig = r.get("original_price")
        disc = r.get("discount")
        if orig in (None, "", 0):
            continue
        try:
            orig = float(orig)
        except (TypeError, ValueError):
            continue
        if orig < price:
            inverted.append(f"{rid} ({price} > was {orig})")
        elif disc not in (None, "", 0):
            try:
                real = round((1 - price / orig) * 100)
                if abs(real - float(disc)) > 2:
                    badpct.append(f"{rid} (says {disc}%, is {real}%)")
            except (TypeError, ValueError, ZeroDivisionError):
                pass
    check(f"{name}: every price is above zero", not nonpos,
          f"{len(nonpos)} bad, e.g. {', '.join(nonpos[:4])}")
    check(f"{name}: no 'was' price below the price", not inverted,
          f"{len(inverted)} inverted, e.g. {'; '.join(inverted[:3])}")
    check(f"{name}: discount badges match the arithmetic", not badpct,
          f"{len(badpct)} wrong, e.g. {'; '.join(badpct[:3])}")


def check_links(name, rows, url_key="affiliate_url"):
    bad, insecure = [], []
    for r in rows:
        u = (r.get(url_key) or "").strip()
        rid = str(r.get("id", "?"))
        if not u.startswith(("http://", "https://")):
            bad.append(rid)
        elif u.startswith("http://"):
            insecure.append(rid)
    check(f"{name}: every link is a real URL", not bad,
          f"{len(bad)} broken, e.g. {', '.join(bad[:4])}")
    check(f"{name}: no insecure http:// links", not insecure,
          f"{len(insecure)} on http, e.g. {', '.join(insecure[:4])}")


def check_categories(name, rows, slugs, aliases):
    bad = {}
    for r in rows:
        c = r.get("category")
        if c and aliases.get(c, c) not in slugs:
            bad.setdefault(c, 0)
            bad[c] += 1
    check(f"{name}: every category exists in the catalog", not bad,
          "unknown: " + ", ".join(f"{k} ({v})" for k, v in list(bad.items())[:5]))


def check_images(name, rows, img_key="image", check_all=False):
    urls = sorted({(r.get(img_key) or "").strip() for r in rows
                   if (r.get(img_key) or "").strip().startswith("http")})
    if not urls:
        warn(f"{name}: image check", "no image URLs found")
        return
    picked = urls if check_all else random.sample(urls, min(IMAGE_SAMPLE, len(urls)))
    print(f"        fetching {len(picked)} of {len(urls)} unique images...")
    with ThreadPoolExecutor(max_workers=THREADS) as ex:
        results = list(ex.map(head_ok, picked))
    broken = [f"{u.split('/')[2]}... -> {c}" for u, c in results if c == 0 or c >= 400]
    rate = len(broken) / len(picked) * 100
    # A couple of CDN refusals is noise; a real breakage shows up as a pattern.
    check(f"{name}: product images load ({len(picked)} checked)", rate <= 2.0,
          f"{len(broken)} failed ({rate:.1f}%), e.g. {'; '.join(broken[:4])}")
    if broken and rate <= 2.0:
        warn(f"{name}: a few images did not load",
             f"{len(broken)} of {len(picked)}: {'; '.join(broken[:4])}")


def check_amazon_compliance(rows):
    """Amazon products must carry NO stored image and NO hand-entered price.

    This started as a bug: the first run of this script demanded an image and a
    price on all 410 amazon-partners.json rows and called their absence a fault.
    It is the opposite. Amazon's terms forbid storing or hotlinking their product
    images and forbid displaying a price typed in by hand -- prices may only come
    from their API. Breaking that closes the account.

    So the check is inverted. An image or a price appearing on an Amazon row is
    the thing to catch, because by the time anyone notices by eye it has been
    served to shoppers for days.
    """
    with_img = [str(r.get("id")) for r in rows
                if (r.get("image") or "").strip()]
    with_price = [str(r.get("id")) for r in rows
                  if r.get("price") not in (None, "", 0)]
    check("amazon-partners.json: no stored Amazon product images", not with_img,
          f"{len(with_img)} rows carry an image -- Amazon forbids this, "
          f"e.g. {', '.join(with_img[:4])}")
    check("amazon-partners.json: no hand-entered Amazon prices", not with_price,
          f"{len(with_price)} rows carry a price -- prices may only come from "
          f"Amazon's API, e.g. {', '.join(with_price[:4])}")


def check_freshness():
    """Fail if the product data has stopped being refreshed.

    Nothing was watching this. The refresh is scheduled every few hours, but
    GitHub's scheduler skips runs under load, and on 24-26 Nov 2026 it ran
    about twice a day. Seventeen products were showing a price that no longer
    matched the merchant's -- some by hundreds of dollars, because a Black
    Friday sale had ended and we were still advertising it.

    A deals site with stale prices is worse than one with fewer deals, so this
    is a failure and not a warning.
    """
    print("\n[freshness]")
    try:
        info = feed("build-info.json")
    except Exception:                                         # noqa: BLE001
        warn("product data freshness",
             "data/build-info.json is not published yet - it appears on the "
             "next refresh run")
        return
    import datetime as dt
    gen = dt.datetime.strptime(info["generated_at"], "%Y-%m-%dT%H:%M:%SZ") \
            .replace(tzinfo=dt.timezone.utc)
    age = (dt.datetime.now(dt.timezone.utc) - gen).total_seconds() / 3600
    print(f"        last refreshed {age:.1f}h ago, {info.get('products')} products")
    check("product data refreshed within 18 hours", age <= 18,
          f"last refresh was {age:.1f} hours ago - the job may have stopped")


def main() -> int:
    check_all = "--all" in sys.argv
    random.seed(0)                       # same sample each run, so it is comparable
    print("=" * 66)
    print("EBF Daily Deals - content and data bug check")
    print(f"{SITE}   {'every image' if check_all else 'sampled images'}")
    print("=" * 66)

    cat = feed("../js/catalog.js?raw=1") if False else None   # catalog read below
    # catalog.js is JS, not JSON: pull the object out of it
    req = urllib.request.Request(f"{SITE}/js/catalog.js?cc=1",
                                 headers={"User-Agent": "EBF-content-check"})
    with urllib.request.urlopen(req, timeout=40) as r:
        src = r.read().decode()
    start = src.index("{", src.index("window.EBF_CATALOG"))
    cat, _ = json.JSONDecoder().raw_decode(src[start:])
    slugs = {c["slug"] for c in cat["cats"]}
    aliases = cat.get("alias", {})
    print(f"\ncatalog: {len(slugs)} departments, {len(aliases)} aliases")

    name = "products.json"
    print(f"\n[{name}]")
    rows = feed(name)
    print(f"        {len(rows)} items")
    check_required_fields(name, rows, ["title", "image", "affiliate_url", "category"])
    check_unique_ids(name, rows)
    check_prices(name, rows)
    check_links(name, rows)
    check_categories(name, rows, slugs, aliases)
    check_images(name, rows, "image", check_all)

    # Rakuten stock lives in its own file because import-cj.py rewrites
    # products.json wholesale; see scripts/import-rakuten.py. It gets the same
    # checks as products.json, and check_prices() is the one that matters most
    # here: the Rakuten catalogue lists its SALE price column BEFORE its RETAIL
    # price column, so a feed read the wrong way round publishes a "was" price
    # below the asking price. The importer proves the two columns on the way
    # in; this is the second line of defence, against the live file.
    name = "rakuten-products.json"
    print(f"\n[{name}]")
    rows = feed(name)
    print(f"        {len(rows)} items")
    check_required_fields(name, rows, ["title", "image", "affiliate_url", "category"])
    check_unique_ids(name, rows)
    check_prices(name, rows)
    check_links(name, rows)
    check_categories(name, rows, slugs, aliases)
    check_images(name, rows, "image", check_all)

    # Amazon rows are deliberately image-less and price-less; see below.
    name = "amazon-partners.json"
    print(f"\n[{name}]")
    rows = feed(name)
    print(f"        {len(rows)} items")
    check_required_fields(name, rows, ["title", "affiliate_url", "category"])
    check_unique_ids(name, rows)
    check_links(name, rows)
    check_categories(name, rows, slugs, aliases)
    check_amazon_compliance(rows)

    print("\n[ebay-picks.json]")
    rows = feed("ebay-picks.json")
    print(f"        {len(rows)} items")
    check_required_fields("ebay-picks.json", rows, ["title", "img", "url", "category"])
    check_unique_ids("ebay-picks.json", rows)
    check_links("ebay-picks.json", rows, "url")
    check_categories("ebay-picks.json", rows, slugs, aliases)
    check_images("ebay-picks.json", rows, "img", check_all)

    check_freshness()

    print("\n" + "=" * 66)
    print(f"{passes} passed, {len(failures)} failed, {len(warnings)} warnings")
    if warnings:
        print("\nWarnings:")
        for w in warnings:
            print(f"  - {w}")
    if failures:
        print("\nFAILURES:")
        for f in failures:
            print(f"  - {f}")
        return 1
    print("\nThe catalogue is clean.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
