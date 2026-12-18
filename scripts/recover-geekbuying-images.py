#!/usr/bin/env python3
"""Replace Geekbuying's expiring Google-Docs image URLs with real CDN images.

THE PROBLEM

Every one of the 262 rows in data/geekbuying-products.json carries an image
URL on lh3.googleusercontent.com/docsubipk/. That is not an image host: it is
the proxy Google Sheets serves embedded images through, and the links expire.
The feed arrives from a Google coupon sheet (the product URLs still carry
utm_source=google-coupon-sheet), so the sheet's proxy links came through with
it.

The effect on the site is worse than it looks. The images 404, and the pages
hide broken images, so /deals/appliances/ showed 43 of 52 pictures broken with
nothing visibly wrong. 262 products are effectively invisible across seven
departments that badly need stock, and they also poisoned the Pinterest feeds
(30 of the 31 dead images found on 18 Dec were these).

THE FIX

The real product page is recoverable: affiliate_url wraps it in its `url`
parameter. That page carries an og:image pointing at img.gkbcdn.com, which is
Geekbuying's own permanent CDN.

Verified by hand on three products before this script was written:
  gb494612 -> img.gkbcdn.com/p/2026-05-20/longer-ray5-...._w315_.jpg
  gb497718 -> img.gkbcdn.com/p/2023-11-08/liectroux-c30b-...._w315_.jpg
  gb481991 -> timed out, which is why this retries rather than giving up

RULES THIS FOLLOWS

- Never invent an image URL. Every URL written here came out of that product's
  own page and was then fetched to confirm it returns an image.
- og:image arrives at _w315_, which is small for a product card. The CDN also
  serves larger sizes, so a bigger variant is TRIED and kept only if it really
  loads. If it does not, the 315 stays. No guessing.
- A product whose image cannot be recovered keeps its current URL and is
  reported. It is better to leave one known-bad row for a human than to blank
  a field and lose the record of what was there.
- Writes are atomic, and the file is only replaced if at least one image was
  actually recovered.
"""
import concurrent.futures as cf
import json
import os
import pathlib
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
SRC = ROOT / "data" / "geekbuying-products.json"
DEAD = "lh3.googleusercontent.com/docsubipk/"
UA = {"User-Agent": "Mozilla/5.0 (compatible; EBFDailyDeals/1.0; "
                    "+https://blackfridaydealseveryday.com)"}
# Biggest first: the first one that genuinely loads wins.
SIZES = ["_w800_", "_w600_", "_w315_"]


def product_url(row):
    """The real geekbuying.com page, out of the affiliate deeplink."""
    link = row.get("affiliate_url") or ""
    if "url=" not in link:
        return None
    return urllib.parse.unquote(link.split("url=", 1)[1]).split("?")[0] or None


def get(url, timeout=12, tries=2):
    last = None
    for n in range(tries):
        try:
            with urllib.request.urlopen(
                    urllib.request.Request(url, headers=UA), timeout=timeout) as r:
                return r.read().decode("utf-8", "replace")
        except Exception as e:          # timeouts are common here, so retry
            last = e
            time.sleep(0.8 * (n + 1))
    raise last


def og_image(html):
    for pat in (r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)',
                r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:image["\']'):
        m = re.search(pat, html)
        if m:
            return m.group(1)
    return None


def loads(url):
    """True only if the host actually serves an image here.

    Asks for the first byte with GET rather than sending HEAD. img.gkbcdn.com
    answers HEAD with 403 Forbidden and GET with 206 and image/jpeg for the
    very same URL -- a HEAD check scored 244 of 262 perfectly good images as
    dead. A one-byte range costs the merchant nothing and tells the truth.
    """
    try:
        req = urllib.request.Request(
            url, method="GET", headers=dict(UA, Range="bytes=0-0"))
        with urllib.request.urlopen(req, timeout=12) as r:
            ctype = (r.headers.get("Content-Type") or "").lower()
            return r.status in (200, 206) and ctype.startswith("image/")
    except Exception:
        return False


def best(url):
    """The largest variant of this CDN image that really loads."""
    found = re.search(r"_w(\d+)_", url)
    if found:
        for size in SIZES:
            candidate = url.replace(found.group(0), size)
            if loads(candidate):
                return candidate
    return url if loads(url) else None


def main():
    rows = json.loads(SRC.read_text(encoding="utf-8"))
    targets = [r for r in rows if DEAD in (r.get("image") or "")]
    print(f"{len(rows)} Geekbuying products, {len(targets)} with dead image URLs")
    if not targets:
        print("nothing to recover")
        return 0

    def recover(row):
        """Returns (row, image_or_None, reason_if_none)."""
        url = product_url(row)
        if not url:
            return row, None, "no product url in affiliate_url"
        try:
            img = og_image(get(url))
        except Exception as e:
            return row, None, f"page fetch failed: {type(e).__name__}"
        if not img:
            return row, None, "no og:image on the page"
        big = best(img)
        if not big:
            return row, None, "og:image did not load"
        return row, big, None

    fixed, failed, done = 0, [], 0
    with cf.ThreadPoolExecutor(max_workers=8) as pool:
        for row, img, why in pool.map(recover, targets):
            done += 1
            if img:
                row["image"] = img
                fixed += 1
            else:
                failed.append((row.get("id"), why))
            print(f"  {done}/{len(targets)} checked, {fixed} recovered", flush=True)

    if not fixed:
        print("recovered nothing; leaving the file untouched")
        return 1

    tmp = SRC.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(rows, indent=1, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    os.replace(tmp, SRC)
    print(f"\nrecovered {fixed} of {len(targets)} images")
    if failed:
        print(f"{len(failed)} could not be recovered and kept their old URL:")
        for pid, why in failed[:20]:
            print(f"  {pid}: {why}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
