#!/usr/bin/env python3
"""eBay Partner Network Bulk Link Generator: export a file, import the result.

WHY THIS EXISTS, AND WHAT IT HONESTLY IS
----------------------------------------
eBay approved us (campaign 5339254662) but gives no product API, so nothing
can discover eBay deals automatically. Their Bulk Link Generator is the
authorized way to turn a list of eBay URLs into tracked ones in a single
pass, instead of pasting them one at a time.

It is a LINK TOOL, not a deal tool. It mints tracked URLs. It does not tell
us a price, whether a thing is in stock, or whether it is a good deal.
Everything it produces therefore:

  * arrives with verified_by = "bulk_links"
  * gets the 48-hour leash from offer_rules.py
  * can NEVER claim a discount -- may_claim_discount() refuses the method
    outright, because no price here was ever verified by anyone

Scraping eBay's site to fill that gap would be the obvious shortcut and it is
against their terms; an account ban costs more than this tool could ever
earn. The legitimate fix is the eBay Browse API, which is what support case
00460345 is about.

MJ does the signed-in upload and download himself. This script does the two
ends: the file that goes in, and the file that comes back.

USAGE
    python3 scripts/ebay-bulk-links.py --export            # from untracked picks
    python3 scripts/ebay-bulk-links.py --export --from urls.txt
    python3 scripts/ebay-bulk-links.py --import downloaded.csv

The exported file is CRLF-terminated because MJ is on Windows and Notepad
shows LF-only files as one long line.
"""

import argparse
import csv
import importlib.util
import json
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
PICKS = ROOT / "data" / "ebay-picks.json"
EXPORT = ROOT / "data" / "ebay-bulk-export.txt"
IMPORTED = ROOT / "data" / "ebay-bulk-links.json"

# ePN's own cap per upload. Splitting is better than a silent truncation.
MAX_PER_FILE = 1000

spec = importlib.util.spec_from_file_location("offer_rules", HERE / "offer_rules.py")
rules = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rules)

ITEM_ID = re.compile(r"/itm/(?:[^/]*/)?(\d{9,15})")


def item_id(url):
    m = ITEM_ID.search(url or "")
    return m.group(1) if m else None


def is_tracked(url):
    """Already carries our campaign, so it needs no trip through the tool."""
    return "campid=" in (url or "")


def load_picks():
    try:
        data = json.loads(PICKS.read_text())
    except FileNotFoundError:
        return []
    return data if isinstance(data, list) else (data.get("items") or [])


def do_export(from_file):
    if from_file:
        raw = pathlib.Path(from_file).read_text(errors="replace").splitlines()
        urls = [u.strip() for u in raw if u.strip() and not u.strip().startswith("#")]
        source = from_file
    else:
        picks = load_picks()
        urls = [p["url"] for p in picks if p.get("url") and not is_tracked(p["url"])]
        source = "data/ebay-picks.json"
        already = sum(1 for p in picks if is_tracked(p.get("url") or ""))
        print("%d pick(s) on file, %d already tracked with campid" %
              (len(picks), already))

    # Same item twice in one upload wastes the allowance.
    seen, clean = set(), []
    for u in urls:
        key = item_id(u) or u
        if key in seen:
            continue
        seen.add(key)
        clean.append(u)

    if not clean:
        print("\nNothing to export: every pick already carries a tracked link.")
        print("The Bulk Link Generator is only needed for NEW eBay URLs that")
        print("have no campid yet. Add them to a text file, one per line, and")
        print("re-run with --from thatfile.txt")
        return 0

    written = []
    for n in range(0, len(clean), MAX_PER_FILE):
        chunk = clean[n:n + MAX_PER_FILE]
        path = (EXPORT if len(clean) <= MAX_PER_FILE
                else EXPORT.with_name("ebay-bulk-export-%d.txt" % (n // MAX_PER_FILE + 1)))
        # CRLF on purpose: Windows Notepad renders LF-only as one long line.
        path.write_bytes(("\r\n".join(chunk) + "\r\n").encode("utf-8"))
        written.append(path)

    print("\nfrom %s: %d unique URL(s) needing a tracked link" % (source, len(clean)))
    for p in written:
        print("  wrote %s" % p.relative_to(ROOT))
    print("\nNext, and this part is yours because it needs your signed-in session:")
    print("  1. Open eBay Partner Network -> Tools -> Bulk Link Generator")
    print("  2. Upload the file above, campaign 5339254662")
    print("  3. Download the result when it finishes")
    print("  4. python3 scripts/ebay-bulk-links.py --import <the download>")
    return 0


def _rows(path):
    """ePN has changed this format before; accept CSV or plain two-column text."""
    text = pathlib.Path(path).read_text(errors="replace")
    if "," in text.splitlines()[0] if text.splitlines() else False:
        for row in csv.reader(text.splitlines()):
            if row:
                yield row
    else:
        for line in text.splitlines():
            if line.strip():
                yield re.split(r"\s*\t\s*|\s{2,}", line.strip())


def do_import(path):
    picks = {item_id(p.get("url") or ""): p for p in load_picks()}
    offers, skipped = [], 0

    for row in _rows(path):
        urls = [c.strip() for c in row if c.strip().startswith("http")]
        if not urls:
            continue
        original = urls[0]
        tracked = next((u for u in urls if is_tracked(u)), None)
        if not tracked:
            skipped += 1
            continue

        iid = item_id(original) or item_id(tracked)
        known = picks.get(iid, {})
        offer = {
            "store": "eBay",
            "id": "ebay-%s" % (iid or "unknown"),
            "listing_id": iid,
            "variant": None,
            "title": known.get("title") or "eBay listing %s" % iid,
            "category": known.get("category"),
            # EXACTLY as eBay issued it. Never rewritten, never "cleaned".
            "affiliate_url": tracked,
            "image": known.get("img"),
            "price": known.get("price"),
            "currency": "USD",
            # Deliberately absent: nothing in this flow verified a price, so
            # there is no previous price and no discount to claim.
            "original_price": None,
            "availability": None,
            "source": "ebay_bulk",
        }
        rules.stamp(offer, method="bulk_links")
        offers.append(offer)

    IMPORTED.write_text(json.dumps(offers, indent=1))
    print("imported %d tracked link(s) -> %s" % (len(offers), IMPORTED.relative_to(ROOT)))
    if skipped:
        print("skipped %d row(s) with no tracked URL" % skipped)
    if offers:
        o = offers[0]
        can, why = rules.may_claim_discount(o)
        print("\nevery row: verified_by=%s, expires %s (our policy: %s)"
              % (o["verified_by"], o["expires"], o["expiry_is_our_policy"]))
        print("discount badge allowed: %s -- %s" % (can, why))
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--export", action="store_true")
    ap.add_argument("--from", dest="from_file")
    ap.add_argument("--import", dest="import_file")
    a = ap.parse_args()
    if a.import_file:
        return do_import(a.import_file)
    if a.export or a.from_file:
        return do_export(a.from_file)
    ap.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
