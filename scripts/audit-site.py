#!/usr/bin/env python3
"""Walk the live site in a real browser and report what is actually broken.

check-links.py reads the repo and proves every href resolves to a file. It
cannot see anything that only goes wrong in a browser: a script that throws,
an image whose host 404s, a filter that silently returns nothing, a button
that does not do what it says.

This drives a real headless Chromium over the live site and records, per page:
  - the HTTP status
  - uncaught JavaScript errors and console errors
  - failed network requests (images, JSON, scripts)
  - whether the page actually rendered products where products are expected
and then clicks the interactive controls and re-checks after each one.

Usage:
    python3 scripts/audit-site.py                 # the standard sweep
    python3 scripts/audit-site.py --deals 12      # more deal pages
    python3 scripts/audit-site.py --url /deals/   # just one page

Exit code is 1 if anything broke, so it can gate a workflow later.
"""

import argparse
import json
import random
import re
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = "https://www.blackfridaydealseveryday.com"

# Which hosts are ours. A merchant's image CDN refusing a hotlink is worth
# seeing but is not our bug, so it is reported separately.
#
# Derived from SITE rather than typed out: health-check.py forbids any script
# from hardcoding the bare host, because the site moved to www and a bare-host
# literal left behind sends traffic through a redirect. This script tripped
# that rule on its first run -- the check was right and I was wrong.
_HOST = SITE.split("://", 1)[1]
OURS = (_HOST, _HOST.replace("www.", "", 1))

# Requests that are expected to fail or be blocked and are not site faults.
IGNORE_REQ = re.compile(
    r"googletagmanager|google-analytics|doubleclick|facebook\.|fbcdn|"
    r"clarity\.ms|hotjar|/favicon\.ico$", re.I)

# Console noise from third-party sign-in libraries. Google One Tap complains
# loudly in any browser with no Google session -- which is every headless run
# and plenty of real visitors. Counting it as a site fault made the first
# version of this script report the cookie banner's "Essential Only" button
# as broken when it works perfectly: the button was simply the thing clicked
# when One Tap happened to give up. A checker that cries wolf gets ignored,
# so this noise is filtered rather than reported.
IGNORE_JS = re.compile(
    r"GSI_LOGGER|FedCM|Provider's accounts list is empty|"
    r"accounts\.google\.com|gsi/client", re.I)


def sitemap_urls(limit=4000):
    out = []
    for name in ("sitemap-main.xml", "sitemap-hubs.xml", "sitemap-guides.xml",
                 "sitemap-deals.xml"):
        try:
            # The CDN answers urllib's default User-Agent with 403, which made
            # the first version of this script silently audit 5 pages instead
            # of 40 and report "nothing broken" for everything it never looked
            # at. A sweep that quietly covers almost nothing is worse than no
            # sweep, so a failure here is now loud.
            req = urllib.request.Request("%s/%s" % (SITE, name), headers={
                "User-Agent": "EBF-site-audit/1.0 (+%s)" % SITE})
            with urllib.request.urlopen(req, timeout=30) as r:
                xml = r.read().decode("utf-8", "replace")
        except Exception as e:                              # noqa: BLE001
            print("::warning::could not read %s: %s" % (name, e))
            continue
        out += re.findall(r"<loc>([^<]+)</loc>", xml)
        if len(out) >= limit:
            break
    return out


def pick_pages(deals: int):
    """A spread across every kind of page the site has, not just the easy ones."""
    urls = sitemap_urls()
    by_kind = {"deal": [], "hub": [], "type": [], "guide": [], "other": []}
    for u in urls:
        path = u.replace(SITE, "")
        if path.startswith("/deal/"):
            by_kind["deal"].append(path)
        elif path.startswith("/deals/"):
            by_kind["hub"].append(path)
        elif path.startswith("/type/"):
            by_kind["type"].append(path)
        elif path.startswith("/guides/") or path.startswith("/guide"):
            by_kind["guide"].append(path)
        else:
            by_kind["other"].append(path)

    rnd = random.Random(20261206)
    pages = ["/", "/categories.html", "/about/", "/search.html", "/deals/"]
    pages += sorted(set(by_kind["hub"]))[:12]
    pages += rnd.sample(by_kind["deal"], min(deals, len(by_kind["deal"]))) \
        if by_kind["deal"] else []
    pages += rnd.sample(by_kind["type"], min(6, len(by_kind["type"]))) \
        if by_kind["type"] else []
    pages += by_kind["guide"][:4]
    pages += [p for p in by_kind["other"] if p not in pages][:6]
    seen, ordered = set(), []
    for p in pages:
        if p and p not in seen:
            seen.add(p)
            ordered.append(p)
    return ordered


def audit(pw, path, click=True):
    """Open one page, record what breaks, optionally click its controls."""
    result = {"path": path, "status": None, "js": [], "req": [], "foreign": [],
              "clicks": [], "note": ""}
    browser = pw.chromium.launch()
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    page = ctx.new_page()

    def note_js(text):
        if not IGNORE_JS.search(text):
            result["js"].append(text[:160])

    page.on("console", lambda m: m.type == "error" and note_js(m.text))
    page.on("pageerror", lambda e: note_js("UNCAUGHT " + str(e)))

    def on_failed(req):
        url = req.url
        if IGNORE_REQ.search(url):
            return
        bucket = "req" if any(o in url for o in OURS) else "foreign"
        result[bucket].append("%s %s" % (req.failure or "failed", url[:110]))

    def on_response(resp):
        if resp.status >= 400:
            url = resp.url
            if IGNORE_REQ.search(url):
                return
            bucket = "req" if any(o in url for o in OURS) else "foreign"
            result[bucket].append("HTTP %d %s" % (resp.status, url[:110]))

    page.on("requestfailed", on_failed)
    page.on("response", on_response)

    try:
        r = page.goto(SITE + path, wait_until="domcontentloaded", timeout=45000)
        result["status"] = r.status if r else None
        page.wait_for_timeout(2500)

        # Did a page that should show products actually show any?
        # "/deals/" itself redirects to /search, which shows nothing until
        # somebody searches -- so it is not a product page and expecting
        # products there is a false alarm, not a bug.
        is_product_page = (path == "/"
                           or (path.startswith("/deals/") and path != "/deals/")
                           or path.startswith("/type/"))
        if is_product_page:
            cards = page.locator("a[href^='/deal/']").count()
            result["note"] = "%d product links" % cards
            if cards == 0:
                result["js"].append("NO PRODUCTS RENDERED on a product page")

        if click:
            result["clicks"] = click_controls(page, result)
    except Exception as e:                                  # noqa: BLE001
        result["js"].append("NAVIGATION %s: %s" % (type(e).__name__, str(e)[:140]))
    finally:
        ctx.close()
        browser.close()
    return result


def click_controls(page, result):
    """Press the things a visitor would press, and see if the page survives."""
    pressed = []
    selectors = [
        "button:not([disabled])",
        "[role='button']",
        "select",
        "summary",
    ]
    seen_labels = set()
    for sel in selectors:
        loc = page.locator(sel)
        n = min(loc.count(), 12)
        for i in range(n):
            el = loc.nth(i)
            try:
                if not el.is_visible():
                    continue
                label = (el.get_attribute("aria-label")
                         or (el.inner_text() or "").strip()[:28]
                         or el.get_attribute("name") or sel)
                label = " ".join(label.split())
                if not label or label in seen_labels:
                    continue
                seen_labels.add(label)
                before = len(result["js"])
                if sel == "select":
                    opts = el.locator("option")
                    if opts.count() > 1:
                        el.select_option(index=1)
                else:
                    el.click(timeout=2500, no_wait_after=True)
                page.wait_for_timeout(700)
                broke = len(result["js"]) > before
                pressed.append(("ERROR " if broke else "ok    ") + label)
            except Exception:                               # noqa: BLE001
                continue
    return pressed


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--deals", type=int, default=8)
    ap.add_argument("--url", action="append")
    ap.add_argument("--no-click", action="store_true")
    args = ap.parse_args()

    from playwright.sync_api import sync_playwright

    pages = args.url if args.url else pick_pages(args.deals)
    print("auditing %d pages on %s\n" % (len(pages), SITE))

    bad, foreign_total, results = [], 0, []
    with sync_playwright() as pw:
        for path in pages:
            res = audit(pw, path, click=not args.no_click)
            results.append(res)
            foreign_total += len(res["foreign"])
            broken = (res["status"] != 200) or res["js"] or res["req"]
            flag = "FAIL" if broken else " ok "
            print("%s  %-3s %-46s %s" % (
                flag, res["status"], path[:46], res["note"]))
            for j in res["js"][:4]:
                print("        js:  %s" % j)
            for q in res["req"][:4]:
                print("        net: %s" % q)
            errs = [c for c in res["clicks"] if c.startswith("ERROR")]
            for c in errs[:4]:
                print("        click: %s" % c)
            if errs:
                broken = True
            if broken:
                bad.append(path)

    clicks = sum(len(r["clicks"]) for r in results)
    print("\n%d pages, %d controls pressed" % (len(results), clicks))
    print("foreign (merchant CDN) failures, not our bug: %d" % foreign_total)

    (ROOT / "data" / "site-audit.json").write_text(
        json.dumps(results, indent=1)[:2_000_000] + "\n", encoding="utf-8")

    if bad:
        print("\nBROKEN (%d):" % len(bad))
        for p in bad:
            print("  %s" % p)
        return 1
    print("\nnothing broken")
    return 0


if __name__ == "__main__":
    sys.exit(main())
