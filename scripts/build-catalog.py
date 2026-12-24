#!/usr/bin/env python3
"""Build data/catalog.json -- the one list of every priced product on the site.

WHY THIS EXISTS
---------------
Each affiliate network's importer writes its own file, because
scripts/import-cj.py rewrites data/products.json wholesale every three hours
and would delete anything another importer left there.

That was fine until there were two networks. Then every consumer -- the deal
pages, the feeds, the department counts, the five front-end readers, and the
price alerts -- had to be told about each file by hand. On 27 Nov 2026 Rakuten
went live and the price alerts were not told, so 340 products and the 132
genuine was-prices among them were invisible to the thing whose whole job is
spotting price drops. Nobody did anything wrong; the design simply required
seven places to be edited and only five were.

So: every feed importer writes its own file, and this script merges them into
ONE file that everything downstream reads. Adding a network means adding an
entry to SOURCES below and nothing else.

WHAT IS AND IS NOT IN HERE
--------------------------
In: every product with a real price and a real image, from any feed network.

Out, and on purpose:

  * data/amazon-partners.json -- Amazon's operating agreement forbids storing
    their prices and hotlinking their images, so those rows deliberately carry
    neither. A list whose contract is "everything here has a price and a
    picture" cannot hold them. They are counted in departments.json and
    rendered by their own code path.
  * data/ebay-picks.json -- a different field shape (img/url rather than
    image/affiliate_url). Normalising it here would hide that difference
    rather than fix it; it has its own reader.
  * data/offers.json -- hand-placed partner offers, not products.

If you add a network whose feed gives prices and images, it belongs in SOURCES.
If it does not, it does not belong in this file at all.

SAFETY
------
This file is what the whole site reads, so writing a bad one takes the site
down. Two guards:

  * a source file that exists but will not parse is a hard error, never a
    silently skipped file
  * a catalogue that has shrunk by more than SHRINK_LIMIT against the one
    already on disk is refused, because that is what a half-finished import
    looks like

Usage:
    python3 scripts/build-catalog.py
"""
import json
import offer_rules
import pathlib

from safe_write import write_json
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "catalog.json"

# Add a network here and every consumer picks it up. Nothing else to edit.
SOURCES = [
    {"path": "data/products.json",          "label": "CJ Affiliate"},
    {"path": "data/rakuten-products.json",  "label": "Rakuten Advertising"},
    # Banggood's own API rather than a network feed. Absent until API
    # permission is granted (their step 2), which load() reports and skips.
    {"path": "data/banggood-products.json", "label": "Banggood (direct API)"},
    # Geekbuying's in-house programme (affiliate 7870). No API and no feed
    # file -- the products come from the coupon sheet they publish for
    # affiliates, which is the only source of theirs that can run unattended.
    # See scripts/import-geekbuying.py for why it reads a spreadsheet.
    {"path": "data/geekbuying-products.json", "label": "Geekbuying (coupon sheet)"},
]

# Every row must have all of these to be a product someone can buy.
REQUIRED = ("id", "title", "image", "affiliate_url", "price")

# Amazon's image CDNs. Excluding the Amazon STORE is not enough: a feed from a
# completely different merchant can hand us a photograph hosted on Amazon's
# servers, and hotlinking one of those breaches their terms whoever is selling
# the product. One Corel title in the CJ feed does exactly this today, and it
# was reaching every department, type and deal page that showed it.
#
# The row is dropped rather than stripped of its image, because `image` is in
# REQUIRED: a product with no photograph is not one we put on the site.
AMAZON_IMG_HOSTS = (
    "ssl-images-amazon.com", "images-amazon.com", "media-amazon.com",
)


def amazon_hosted_image(url: str) -> bool:
    try:
        host = str(url).split("/")[2].lower()
    except IndexError:
        return False
    return any(host == h or host.endswith("." + h) for h in AMAZON_IMG_HOSTS)


# Hosts that hand out links which expire. lh3.googleusercontent.com is the
# proxy Google Sheets serves embedded images through, and Geekbuying's feed
# arrives as a Google coupon sheet, so every import brings a fresh batch of
# them. recover-geekbuying-images.py swaps them for Geekbuying's own permanent
# CDN and it works -- but it is `continue-on-error: true` in the workflow with
# a 15-minute cap, because a slow product page must not block a whole store
# refresh. That is the right call for the step and the wrong outcome for the
# site: when recovery times out, the expiring links publish anyway.
#
# That is what happened. Nine products (gb531219 through gb532297, all newer
# than the 262 the first recovery run fixed) were live on 24 Dec with dead
# photographs, four of them on the home page, and nothing reported it because
# pages hide a broken image. So the drop happens here too, where it cannot be
# skipped: recovery still runs and still fixes almost everything, and anything
# it misses never reaches a shelf instead of reaching one invisibly.
EXPIRING_IMG_HOSTS = (
    "lh3.googleusercontent.com",
    "lh4.googleusercontent.com",
    "lh5.googleusercontent.com",
    "lh6.googleusercontent.com",
)


def expiring_image(url: str) -> bool:
    try:
        host = str(url).split("/")[2].lower()
    except IndexError:
        return False
    return any(host == h or host.endswith("." + h) for h in EXPIRING_IMG_HOSTS)

# Refuse a catalogue this much smaller than the last good one.
SHRINK_LIMIT = 0.30


def load(rel, label):
    path = ROOT / rel
    if not path.exists():
        print(f"  {label:22s} {rel:32s} (absent)")
        return []
    try:
        rows = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as e:
        # Never skip a file that is present but broken: that is how a network
        # silently disappears from the site.
        print(f"::error::{rel} exists but will not parse: {e}")
        raise SystemExit(1)
    if not isinstance(rows, list):
        print(f"::error::{rel} is not a list of products")
        raise SystemExit(1)

    good, dropped, expired_imgs = [], 0, 0
    for row in rows:
        if not isinstance(row, dict):
            dropped += 1
            continue
        if any(not row.get(k) for k in REQUIRED):
            dropped += 1
            continue
        # Our own Amazon rows are the one exception, and only ours. The ban
        # above exists because hotlinking a photograph off Amazon's CDN
        # breaches their terms when some *other* merchant's feed hands it to
        # us. Images that arrive through the Creators API, against our own
        # Associates credentials and store tag, are the case that licence is
        # for -- serving them is the intended use, not a breach.
        #
        # Without this, every Amazon product would be dropped here in silence:
        # the API returns every image on m.media-amazon.com, so the filter
        # would have taken 100% of them and the catalogue would simply have
        # shown none. Found 18 Dec, before the first live fetch.
        ours = (row.get("source") == "amazon") or (row.get("store") == "Amazon")
        if not ours and amazon_hosted_image(row.get("image")):
            dropped += 1
            continue
        # a photograph on a host whose links expire is a broken picture waiting
        # to happen, and the pages hide it rather than showing anything wrong
        if expiring_image(row.get("image")):
            dropped += 1
            expired_imgs += 1
            continue
        try:
            if float(row["price"]) <= 0:
                dropped += 1
                continue
        except (TypeError, ValueError):
            dropped += 1
            continue
        good.append(row)
    note = f"  ({dropped} incomplete)" if dropped else ""
    # said out loud: a silent drop here is how nine dead photographs stayed
    # live for days. If this number is not zero, recovery did not finish.
    if expired_imgs:
        print(f"  {expired_imgs} row(s) dropped: photograph on a host whose links expire")
        print("     recover-geekbuying-images.py fixes these; it is allowed to time out")
    print(f"  {label:22s} {rel:32s} {len(good):5d} products{note}")
    return good


def main() -> int:
    print("Building data/catalog.json")
    merged, seen = [], set()
    dupes = 0
    for src in SOURCES:
        for row in load(src["path"], src["label"]):
            if row["id"] in seen:
                dupes += 1
                continue
            seen.add(row["id"])
            merged.append(row)

    if not merged:
        print("::error::no products at all - refusing to write an empty "
              "catalogue, which would empty the whole site")
        return 1

    # Best discounts first, the order the site shows and the feeds use.
    # Freshness. An offer may only reach the storefront if we actually saw it
    # recently enough to stand behind it. The rules live in offer_rules.py so
    # the storefront, the posting hub and the text feed all use one
    # definition, rather than each deciding for itself what counts as stale.
    #
    # This was built on 7 Dec and deliberately left switched off until both
    # importers stamped, because at that point nothing was stamped and
    # switching it on would have emptied the site. Confirmed live before
    # turning it on: 2,365 of 2,365 products stamped, 2,166 CJ as
    # network_feed, 199 Rakuten as merchant_file, 0 held.
    #
    # If a refresh stops running, offers age out and this holds them back --
    # which is the point. The SHRINK_LIMIT check below is what stops that
    # becoming a near-empty site published without anyone noticing.
    fresh, stale = offer_rules.partition(merged)
    if stale:
        why = {}
        for _offer, reason in stale:
            key = reason.split("--")[0].strip()
            why[key] = why.get(key, 0) + 1
        print(f"  held back {len(stale)} of {len(merged)}:")
        for reason, n in sorted(why.items(), key=lambda kv: -kv[1]):
            print(f"    {n:6d}  {reason}")
    merged = fresh

    if not merged:
        print("::error::every offer was held back as stale. The importers "
              "have probably not run, or have stopped stamping what they "
              "import. Refusing to publish an empty catalogue.")
        raise SystemExit(1)

    # MJ's one rule at the door: 15% off or it does not get in. The floor
    # lives in offer_rules so the storefront, the poster and the feeds judge
    # it identically, and it is enforced per store -- see the long note on
    # MIN_DISCOUNT there for why switching it on globally today would have
    # cut the catalogue from 5,354 to 772.
    # 22 Dec: the floor now strips the CLAIM instead of dropping the product,
    # and so it applies to EVERY store rather than the two it was switched on
    # for. MJ's answer about the no-was-price stores -- "or just good prices,
    # you know what I mean?" -- is the right rule for this too.
    #
    # Dropping was the blunt reading of "15% off or it does not get in". It
    # cost 289 products, and worse, it is why the rule could only run for two
    # stores of twenty-three: enforcing it everywhere would have cut the
    # catalogue from 5,354 to 772. So it stayed off nearly everywhere, and 88
    # under-floor rows kept their badges -- the exact thing the floor exists to
    # prevent, surviving because the penalty was too harsh to switch on.
    #
    # What must not survive is the claim, not the product. A full price shown
    # honestly is not a lie; it is just not a deal.
    # Every store. The per-store allowlist existed only because the
    # penalty was dropping the product; with the claim stripped instead,
    # there is nothing left to phase in.
    ALL_STORES = frozenset(
        (r.get("store") or "").strip() for r in merged)

    stripped, never_claimed, kept = 0, 0, []
    for row in merged:
        ok, _why = offer_rules.meets_floor(row, enforced=ALL_STORES)
        if ok:
            kept.append(row)
            continue
        # Two different things fail the floor, and counting them together
        # would have reported "4,600 claims stripped" when only 88 claims
        # existed to strip. A row with no was-price never made a claim: it
        # already rendered as a plain price, and there is nothing to remove.
        if offer_rules.discount_of(row) is None:
            never_claimed += 1
            kept.append(row)
        else:
            kept.append(offer_rules.strip_claim(row))
            stripped += 1
    if stripped:
        print(f"  under the {offer_rules.MIN_DISCOUNT:.0f}% floor: {stripped} "
              f"had the discount claim removed and were kept (price only, no "
              f"badge, no crossed-out price)")
    if never_claimed:
        print(f"  no was-price from the source: {never_claimed} kept as they "
              f"always were -- a plain price, no claim made or removed")
    merged = kept

    # What the floor WOULD do, store by store, whether or not it is on for
    # them. This is the number that decides when a store joins
    # FLOOR_ENFORCED_STORES, so it is printed every build rather than being
    # something somebody has to go and work out.
    cover = offer_rules.report_discount_coverage(merged)
    ready = [(s_, r) for s_, r in cover.items()
             if r["total"] >= 20 and r["priced"] == r["total"]]
    blind = sorted((r["total"], s_) for s_, r in cover.items() if r["priced"] == 0)
    print(f"  discount coverage: {sum(r['priced'] for r in cover.values())}"
          f" of {sum(r['total'] for r in cover.values())} rows carry a was-price")
    if ready:
        print("    every row priced, ready for the floor: "
              + ", ".join(s_ for s_, _ in sorted(ready)))
    if blind:
        worst = ", ".join(f"{s_} ({n})" for n, s_ in sorted(blind, reverse=True)[:5])
        print(f"    no was-price at all on {len(blind)} stores, biggest: {worst}")

    merged.sort(key=lambda p: (-(p.get("discount") or 0), p.get("title") or ""))

    if OUT.exists():
        try:
            before = len(json.loads(OUT.read_text(encoding="utf-8")))
        except Exception:
            before = 0
        if before and len(merged) < before * (1 - SHRINK_LIMIT):
            print(f"::error::catalogue shrank from {before} to {len(merged)} "
                  f"products, more than {SHRINK_LIMIT:.0%}. Refusing to publish "
                  f"-- this is what a half-finished import looks like. Run the "
                  f"importers again, or delete data/catalog.json if the drop is real.")
            return 1

    write_json(OUT, merged)

    bysrc, withwas = {}, 0
    for p in merged:
        bysrc[p.get("source") or "unknown"] = bysrc.get(p.get("source") or "unknown", 0) + 1
        if p.get("original_price"):
            withwas += 1
    print()
    print(f"  wrote {len(merged)} products to data/catalog.json")
    for k in sorted(bysrc):
        print(f"    {k:12s} {bysrc[k]:5d}")
    print(f"  with a genuine was-price: {withwas} "
          f"({withwas / len(merged) * 100:.0f}%)")
    if dupes:
        print(f"  {dupes} duplicate ids skipped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
