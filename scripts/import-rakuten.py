#!/usr/bin/env python3
"""Import a Rakuten Advertising Product Catalog file into data/rakuten-products.json.

WHY ITS OWN FILE, NOT products.json
-----------------------------------
scripts/import-cj.py rewrites data/products.json wholesale every run, and the
refresh workflow runs it every three hours. Anything another importer writes
into that file is deleted on the next refresh, silently. Amazon Creator
Connections already hit this and lives in data/amazon-partners.json for exactly
this reason, so Rakuten follows the same pattern and departments.json counts
all three.

THE PRICE COLUMNS ARE IN THE OPPOSITE ORDER TO THE OBVIOUS ONE
--------------------------------------------------------------
In the mp.txt catalogue the two price columns are, in order:

    field 13 = SALE price   (present on 132 of Anker SOLIX's 344 rows)
    field 14 = RETAIL price (present on every row)

That is sale BEFORE retail. Read the other way round, every discounted product
publishes with a "was" price BELOW its asking price -- an invented discount,
which is a lie to the shopper and an FTC pricing problem. So it is proved here
on the way in rather than trusted:

    retail(14) - discount(11) == sale(13)

Checked against all 132 discounted Anker rows on 27 Nov 2026: 132/132 exact.
If that identity ever stops holding, the file has changed shape and the import
aborts instead of guessing which column is which.

TRUNCATION
----------
The file opens with HDR|<mid>|<merchant>|<generated> and closes with
TRL|<count>. The count is checked, so a short download is refused rather than
quietly importing a partial catalogue. Note that curl reports a short read on
this FTP server even for complete files, so gzip integrity and this trailer --
not curl's exit status -- are what establish the file is whole.

Usage:
    python3 scripts/import-rakuten.py <file.txt> [<file2.txt> ...]
"""
import hashlib
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent

# 0-based indices into the pipe-split row. The comment gives the 1-based field
# number, which is how Rakuten's documentation and support emails refer to them.
I_PID      = 0   # 1  merchant product id, already prefixed with the MID
I_TITLE    = 1   # 2
I_SKU      = 2   # 3
I_ADVCAT   = 3   # 4  advertiser's own category ("F3000", "C Others") -- these
                 #    are product-line codes, not shopping categories, so ours
                 #    are derived from the title instead
I_URL      = 5   # 6  affiliate click URL, already carries the publisher id
I_IMAGE    = 6   # 7
I_DISCOUNT = 10  # 11 discount value
I_DISCTYPE = 11  # 12 "amount" or "percentage"
I_SALE     = 12  # 13 SALE price      <- see docstring
I_RETAIL   = 13  # 14 RETAIL price    <- see docstring
I_BRAND    = 16  # 17
I_MERCHANT = 20  # 21
I_AVAIL    = 22  # 23
I_CURRENCY = 25  # 26


def parse(path):
    """Return (merchant, rows) from one catalogue file, or raise on a bad file."""
    text = pathlib.Path(path).read_text(encoding="utf-8", errors="replace")
    lines = [l for l in text.split("\n") if l]
    if not lines or not lines[0].startswith("HDR"):
        raise SystemExit("%s: no HDR record - not a Rakuten catalogue file" % path)
    hdr = lines[0].split("|")
    merchant = hdr[2].strip() if len(hdr) > 2 else ""
    trl = [l for l in lines if l.startswith("TRL")]
    rows = [l.split("|") for l in lines if not l.startswith(("HDR", "TRL"))]
    if not trl:
        raise SystemExit("%s: no TRL record - download is truncated" % path)
    claimed = int(trl[0].split("|")[1])
    if claimed != len(rows):
        raise SystemExit("%s: trailer claims %d rows, file holds %d - truncated"
                         % (path, claimed, len(rows)))
    return merchant, rows


def prices(row, title):
    """(price, original_price, discount_pct). Proves which column is which."""
    def num(v):
        v = (v or "").strip()
        try:
            return float(v)
        except ValueError:
            return None

    sale = num(row[I_SALE])
    retail = num(row[I_RETAIL])
    disc = num(row[I_DISCOUNT])
    dtype = (row[I_DISCTYPE] or "").strip().lower()

    if sale is None:
        # No sale column: the retail price is simply the price. No "was".
        return retail, None, None
    if retail is None or retail <= 0:
        return sale, None, None

    if dtype == "amount":
        expect = retail - disc if disc is not None else None
    elif dtype.startswith("percent"):
        expect = retail * (1 - disc / 100.0) if disc is not None else None
    else:
        expect = None
    if expect is None or abs(expect - sale) > 0.02:
        raise SystemExit(
            "PRICE COLUMNS HAVE CHANGED SHAPE - refusing to import.\n"
            "  %s\n  sale(13)=%s retail(14)=%s discount(11)=%s type(12)=%s\n"
            "  expected sale %s. Re-read the field order before changing this."
            % (title[:70], sale, retail, disc, dtype, expect))

    if sale >= retail:
        # Flagged as on sale but not actually cheaper: show no "was" at all.
        return sale, None, None
    pct = int(round((1 - sale / retail) * 100))
    return sale, retail, (pct if pct >= 1 else None)


# Ordered rules, first match wins.
#
# The feed Rakuten delivers for MID 53552 is not just power gear: it carries
# three Anker brands under one merchant name, and the brand column reads
# "Anker SOLIX" on every single row, so the title is the only thing that tells
# them apart.
#
#   Anker SOLIX - power stations, solar, batteries, inlet boxes, switches
#   soundcore   - earbuds, headphones, Bluetooth speakers, Nebula projectors
#   eufy        - security cameras, doorbells, a robot vacuum, outdoor lights,
#                 breast pumps and a milk warmer
#
# So order matters. The specific brand rules come first and the broad power-gear
# rule after them, so "eufy Permanent Outdoor Lights" is not swept up by a
# generic lighting match -- and the power rule still comes before the soft-goods
# rule, so a "Water-Resistant Bag (For C1000)" stays with the power stations it
# is made for instead of landing in camping.
#
# Every destination is a department and subcategory that categories.html
# declares, so nothing lands on a chip that does not exist.
RULES = [
    # Installation labour is a service, not stock.
    (re.compile(r"installation service", re.I), ("services", "Home Services")),

    # eufy baby care.
    (re.compile(r"breast pump|milk warmer", re.I), ("health", "Baby & Nursing")),

    # eufy floor care.
    (re.compile(r"robot vacuum|robovac", re.I), ("home", "Cleaning & Organization")),

    # eufy outdoor lighting -- must precede any generic lighting match.
    (re.compile(r"permanent outdoor light|outdoor lights", re.I),
     ("garden", "Outdoor Lighting")),

    # eufy security.
    (re.compile(r"eufycam|solocam|homebase|\bnvr\b|doorbell|floodlight"
                r"|indoor cam|\bcams?\b|camera|smarttrack|security system", re.I),
     ("electronics", "Security & Cameras")),

    # soundcore projectors -- the site already has a chip for these.
    (re.compile(r"nebula|projector", re.I), ("electronics", "Displays & Printing")),

    # soundcore audio.
    (re.compile(r"earbuds|headphones|bluetooth speaker|party speaker|karaoke"
                r"|soundcore|\bboom \d|space one|sleep a\d|sport x\d|\brave \d"
                r"|soundbar|\bspeaker\b", re.I),
     ("electronics", "Audio")),

    # Anker SOLIX power gear, including the accessories named for the unit they
    # fit. The model-code alternatives catch C300 / C1000 / F3000 / S2000 /
    # BP2000 / E10 style names, which is how most accessories are titled.
    (re.compile(r"power station|solar panel|solar generator|portable power"
                r"|powerhouse|expansion battery|battery|inverter|balcony"
                r"|home backup|transfer switch|inlet box|smart meter|power saver"
                r"|ev charger|generator input|power module|power hub|power strip"
                r"|power panel|power kit|everfrost|electric cooler|charger"
                r"|charging|\bcable\b|adapter|extension cord|building block"
                r"|bracket|trolley|metal pad|\bbp\d|\bpps\b|\be\d{2}\b"
                r"|\b[cfsx]\d{3,4}\b", re.I),
     ("electronics", "Power & Solar")),

    # Soft goods and camping gear carrying no model code.
    (re.compile(r"camping|picnic|fold-up chair|\bchair\b|blanket|inflatable sofa"
                r"|thermos|flask|tote bag|carrying case|adjustable strap"
                r"|\bstrap\b|\bbags?\b", re.I),
     ("garden", "Camping & Outdoor")),
]

# Not products: service add-ons sold as line items, extended warranties, and
# branded clothing or trinkets. A deals site listing a $450 warranty or a $7.95
# refund guarantee as if it were a deal looks broken, so these are dropped.
MERCH = re.compile(r"extend(ed)? warranty|worry-free purchase|collector set"
                   r"|ball cap|\bcap\b|t-shirt|\btee\b|hoodie|sticker"
                   r"|keychain|lanyard|\bmug\b", re.I)


def classify(title):
    if MERCH.search(title):
        return None
    for rx, dest in RULES:
        if rx.search(title):
            return dest
    return ("electronics", "Power & Solar")


def main():
    files = sys.argv[1:]
    if not files:
        raise SystemExit(__doc__)

    out, skipped = [], {}

    def skip(why):
        skipped[why] = skipped.get(why, 0) + 1

    for path in files:
        merchant, rows = parse(path)
        for row in rows:
            if len(row) < 26:
                skip("short row")
                continue
            title = (row[I_TITLE] or "").strip()
            url = (row[I_URL] or "").strip()
            img = (row[I_IMAGE] or "").strip()
            if not (title and url.startswith("http")):
                skip("no title or link")
                continue
            if (row[I_CURRENCY] or "").strip().upper() not in ("", "USD"):
                skip("not USD")
                continue
            if (row[I_AVAIL] or "").strip().lower() not in ("", "in-stock", "in stock"):
                skip("out of stock")
                continue

            price, was, disc = prices(row, title)
            if not price or price <= 0:
                skip("no price")
                continue

            dest = classify(title)
            if dest is None:
                skip("not a product")
                continue
            cat, sub = dest

            pid = (row[I_PID] or "").strip()
            if not pid:
                pid = hashlib.sha256(url.encode()).hexdigest()[:16]
            out.append({
                "id": "r" + pid,
                "title": title,
                "image": img if img.startswith("http") else "",
                "affiliate_url": url,
                "store": (row[I_MERCHANT] or merchant).strip(),
                "brand": (row[I_BRAND] or "").strip() or None,
                "price": round(price, 2),
                "original_price": round(was, 2) if was else None,
                "discount": disc,
                "category": cat,
                "subcategory": sub,
                "type": "",
                "source": "rakuten",
            })

    # Best discounts lead the department, matching import-cj.py's ordering.
    out.sort(key=lambda p: (-(p["discount"] or 0), p["title"]))
    seen = {}
    for p in out:
        seen[p["id"]] = seen.get(p["id"], 0) + 1
        if seen[p["id"]] > 1:
            p["id"] = "%s-%d" % (p["id"], seen[p["id"]])

    # Reuse the CJ importer's dead-image check instead of a second copy of it.
    dropped = 0
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "import_cj", ROOT / "scripts" / "import-cj.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        out, dropped = mod.drop_dead_images(out)
    except SystemExit:
        raise
    except Exception as e:
        print("  (image check skipped: %s)" % e)

    (ROOT / "data" / "rakuten-products.json").write_text(
        json.dumps(out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")

    bycat = {}
    for p in out:
        key = "%s / %s" % (p["category"], p["subcategory"])
        bycat[key] = bycat.get(key, 0) + 1
    withwas = sum(1 for p in out if p["original_price"])
    print("imported %d products -> data/rakuten-products.json" % len(out))
    for k in sorted(bycat, key=lambda k: -bycat[k]):
        print("   %4d  %s" % (bycat[k], k))
    print("  with a real was-price: %d" % withwas)
    print("  dead images dropped: %d" % dropped)
    if skipped:
        print("  skipped:", skipped)


if __name__ == "__main__":
    main()
