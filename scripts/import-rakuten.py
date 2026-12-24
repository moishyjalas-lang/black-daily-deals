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
import offer_rules
import os
import pathlib

from safe_write import write_text
import re
from classify import classify as shared_classify
from classify import is_protection_plan as shared_is_protection_plan
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent

# 0-based indices into the pipe-split row. The comment gives the 1-based field
# number, which is how Rakuten's documentation and support emails refer to them.
I_PID      = 0   # 1  merchant product id, already prefixed with the MID
I_TITLE    = 1   # 2
I_SKU      = 2   # 3
I_ADVCAT   = 3   # 4  advertiser's own category ("F3000", "C Others"). These
                 #    look like product-line codes and were dismissed as such
                 #    in the first version of this importer. They are not: they
                 #    are Anker's real categories, listed in full in
                 #    53552/53552_category_list.txt on the FTP server, and they
                 #    now drive classification. See ANKER_CATEGORY below.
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
    """Return (mid, merchant, rows) from one catalogue file, or raise on a bad file."""
    text = pathlib.Path(path).read_text(encoding="utf-8", errors="replace")
    lines = [l for l in text.split("\n") if l]
    if not lines or not lines[0].startswith("HDR"):
        raise SystemExit("%s: no HDR record - not a Rakuten catalogue file" % path)
    hdr = lines[0].split("|")
    mid = hdr[1].strip() if len(hdr) > 1 else ""
    merchant = hdr[2].strip() if len(hdr) > 2 else ""
    trl = [l for l in lines if l.startswith("TRL")]
    rows = [l.split("|") for l in lines if not l.startswith(("HDR", "TRL"))]
    if not trl:
        raise SystemExit("%s: no TRL record - download is truncated" % path)
    claimed = int(trl[0].split("|")[1])
    if claimed != len(rows):
        raise SystemExit("%s: trailer claims %d rows, file holds %d - truncated"
                         % (path, claimed, len(rows)))
    return mid, merchant, rows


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

    # A merchant that fills both price columns with the SAME number and
    # leaves the discount blank is not a changed column order -- it is a
    # product with no discount. Two identical numbers cannot be the wrong way
    # round, so there is no mistake here for this guard to catch, and no
    # "was" price is claimed either way.
    #
    # Verb Products' feed does this on seven rows, Ghost Shampoo among them;
    # Anker's never did, which is why it only appeared the first time a
    # second merchant went through. Narrow on purpose: a blank discount with
    # DIFFERENT prices is genuinely ambiguous and still refuses.
    if disc is None and retail == sale:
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


# Classification is driven by the advertiser's own category (field 4), checked
# against 53552/53552_category_list.txt on the FTP server. On 27 Nov that list
# accounted for all 344 rows across 31 categories with nothing left over, so it
# is complete and is the right basis -- far better than guessing from titles.
#
# But it is not blindly trusted, because in three places it is wrong or too
# coarse, and each exception below was found by reading the actual rows:
#
#   * "Baby Monitor" contains a breast pump, not a monitor.
#   * "C Others" mixes C-series power stations in with the camping soft goods
#     -- a tote bag, a thermos, a picnic blanket, a fold-up chair.
#   * Nothing in the list expresses an installation service, which Anker sells
#     as a line item attached to the kit it installs.
#
# So TITLE_OVERRIDES run first, then the category map, then -- only for a
# category Anker adds in future that we have never seen -- the title fallback.
ANKER_CATEGORY = {
    # Power stations, expansion batteries, solar, inlet boxes, switches. The
    # "Accessory" category is solar charging cables and adapters, not camping
    # gear, so it belongs here.
    "C Others":                  ("electronics", "Power & Solar"),
    "C1000":                     ("electronics", "Power & Solar"),
    "C1000 Gen 2":               ("electronics", "Power & Solar"),
    "C2000 Gen 2":               ("electronics", "Power & Solar"),
    "F Others":                  ("electronics", "Power & Solar"),
    "F2000":                     ("electronics", "Power & Solar"),
    "F2600":                     ("electronics", "Power & Solar"),
    "F3000":                     ("electronics", "Power & Solar"),
    "F3800 Plus":                ("electronics", "Power & Solar"),
    "S2000":                     ("electronics", "Power & Solar"),
    "S5000":                     ("electronics", "Power & Solar"),
    "E10":                       ("electronics", "Power & Solar"),
    "Solar Panel":               ("electronics", "Power & Solar"),
    "Accessory":                 ("electronics", "Power & Solar"),
    # EverFrost battery coolers and their batteries, wheels and trays. Powered,
    # but a shopper looks for a cooler under camping, not under power.
    "Cooler":                    ("garden", "Camping & Outdoor"),
    # soundcore
    "headphone":                 ("electronics", "Audio"),
    "speaker":                   ("electronics", "Audio"),
    "Home Theater Projectors":   ("electronics", "Displays & Printing"),
    "portable projector":        ("electronics", "Displays & Printing"),
    # eufy security
    "Battery Camera":            ("electronics", "Cameras"),
    "PoE Cameras":               ("electronics", "Cameras"),
    "Video Doorbell":            ("electronics", "Cameras"),
    "Indoor Cam":                ("electronics", "Cameras"),
    "Smart Floodlight":          ("electronics", "Cameras"),
    "SmartTracker":              ("electronics", "Cameras"),
    # eufy baby. "Baby Monitor" holds a breast pump -- Anker's own mislabel,
    # which lands correctly here anyway.
    "Baby Monitor":              ("health", "Baby & Nursing"),
    "Breast Pump":              ("health", "Baby & Nursing"),
    "Baby Accessory":            ("health", "Baby & Nursing"),
    # eufy home and garden
    "Smart Lighting":            ("garden", "Outdoor Lighting"),
    "RoboVac":                   ("home", "Cleaning & Organization"),
    # Not stock: this category is the extended warranty and the $7.95 refund
    # guarantee. Anker filing them together is what makes them safe to drop.
    "Green Shipping Protection": None,
}

# Checked before the category map, for the three gaps described above. Each
# pattern is anchored on wording that only the intended products carry.
TITLE_OVERRIDES = [
    # Installation labour sold as a line item is a service, not a product.
    (re.compile(r"installation service", re.I), ("services", "Home Services")),
    # eufy nursing gear. This must precede the category map because "Milk
    # Cooler E10" and "Milk Warmer E10" carry Anker's E10 power-system code in
    # their names, and an earlier version of this importer filed the milk
    # cooler under Power & Solar because of it.
    (re.compile(r"breast pump|milk warmer|milk cooler|baby monitor", re.I),
     ("health", "Baby & Nursing")),
    # The camping soft goods that Anker files under "C Others" with the
    # C-series power stations.
    (re.compile(r"fold-up chair|thermos|flask|tote bag|picnic blanket"
                r"|inflatable sofa|camping light|carrying case"
                r"|adjustable strap", re.I),
     ("garden", "Camping & Outdoor")),
]

# Rows that are not deals, whatever category Anker files them under.
#
# Branded clothing and trinkets: Anker puts the ball cap under "C Others" with
# the power stations, so only the title catches it, and a deals site listing a
# $30 branded cap looks broken.
#
# "Troy's Collector Set" is a genuine SKU (A17E1141-91, filed under E10) but it
# is $100 with no description, no was-price and a name that tells a shopper
# nothing. It is noise on a deals page, so it is left out deliberately rather
# than by accident -- an earlier version dropped it without recording why.
MERCH = re.compile(r"ball cap|\bcap\b|t-shirt|\btee\b|hoodie|sticker"
                   r"|keychain|lanyard|\bmug\b|collector set", re.I)

# Last resort only: a category Anker adds that is not in the map above. Kept so
# a new category produces a sensible department instead of dropping the row.
FALLBACK = [
    (re.compile(r"earbuds|headphones|speaker|karaoke|soundcore", re.I),
     ("electronics", "Audio")),
    (re.compile(r"projector|nebula", re.I), ("electronics", "Displays & Printing")),
    (re.compile(r"camera|doorbell|floodlight|eufycam|solocam|\bnvr\b", re.I),
     ("electronics", "Cameras")),
    (re.compile(r"robot vacuum|robovac", re.I), ("home", "Cleaning & Organization")),
    (re.compile(r"outdoor light", re.I), ("garden", "Outdoor Lighting")),
]


# Keyed by Rakuten MID, from the HDR record. A category map is specific to the
# advertiser that wrote it: Anker's "C1000" means a power station, and would
# mean nothing in a clothing retailer's catalogue.
#
# This matters because auto-enrollment is switched on, so a newly approved
# advertiser's catalogue can appear on the FTP server without anyone deciding
# to add it. Without this guard its rows would fall through to the fallback and
# then to the default, and a shoe shop's stock would publish under Power &
# Solar. An unknown MID is skipped with a loud message instead, so the only
# cost of a new advertiser is that someone writes its map.
SEEN_AT = offer_rules.now_utc()

# A few odd products is ordinary. Most of a file unreadable is a format
# change. BOTH must be true before a run is stopped, so a tiny store with
# two bad rows out of five does not trip it.
FORMAT_CHANGE_FLOOR = 10      # fewer than this is never a format change
FORMAT_CHANGE_SHARE = 0.20    # and it must be over a fifth of the file

ANKER_MID = "53552"

# FragranceNet.com (MID 216). Its feed carries 36,432 rows in five categories,
# counted by the 7 Dec run: Fragrance 23,142, Skincare 7,945, Haircare 4,217,
# Candle 714, Aromatherapy 414. Names match the vocabulary import-cj.py already
# uses for the beauty department, so these products sort alongside the CJ
# fragrance shops instead of inventing a second set of category names.
FRAGRANCENET_CATEGORY = {
    "Fragrance":    ("beauty", "Fragrance"),
    "Skincare":     ("beauty", "Skincare"),
    "Haircare":     ("beauty", "Hair Care"),
    # Candles and essential oils are home fragrance. classify.py already sends
    # "home & garden > decor > home fragrances" to beauty, and Bath & Body is
    # where that taxonomy puts scent you do not wear.
    "Candle":       ("beauty", "Bath & Body"),
    "Aromatherapy": ("beauty", "Bath & Body"),
}

# Verb Products (MID 49434), a hair care brand. 266 of its 270 rows sit under
# one category. The other four are "Apparel & Accessories" (3) and "Luggage &
# Bags" (1) -- a tote and a cap. Only beauty, computers, electronics, pets and
# videogames have category vocabularies, so rather than invent a fashion
# category name for four products they are left out of this map and go through
# the shared sorter like any other product nobody has placed.
VERB_CATEGORY = {
    "Health & Beauty": ("beauty", "Hair Care"),
    # The four rows the holding bin caught on its first run: a bucket hat, two
    # t-shirts and a tote. On 7 Dec there was nowhere to put them, because
    # only beauty, computers, electronics, pets and videogames had category
    # vocabularies. The tree gave fashion real subcategories, so they have a
    # shelf now -- which is the mapping table working exactly as intended.
    "Apparel & Accessories": ("fashion", "Accessories"),
    "Luggage & Bags": ("fashion", "Bags & Luggage"),
}

# WATERDROP, MID 53950: approved 8 Dec, no map yet on purpose.
#
# Its categories are unknown until a real file is read, and guessing them is
# how products land in the wrong department. The first run prints every
# category in the file with a count, which is what writing the map needs.
# Until then the warning above is the correct behaviour, not a fault.

# Waterdrop Filter (MID 53950), approved 8 Dec. Water filtration: under-sink
# and countertop reverse osmosis systems, whole-house systems, tap and fridge
# filters, and the replacement cartridges for each.
#
# Its feed has 34 category names and most of them are not categories at all --
# "Replacement for G3P800", "42", "fc_01", "Undersink-z-TSB" are internal
# model codes. Every one of them is still a water filter, so they all land in
# one place rather than being guessed apart.
#
# The site has no appliances department, so Water Filters is a new
# subcategory under Home, next to Home Improvement and Kitchen & Dining.
#
# Gift Cards are dropped. A gift card has no price to compare and no discount
# to show, and a card sitting in a deals department is the kind of filler the
# site exists not to have.
WATERDROP_CATEGORY = {
    "Gift Cards": None,
}
for _wd in (
    "Seel Protection", "Undersink RO System", "Undersink Water Filter",
    "Countertop RO System", "Undersink-l", "ro water purifier",
    "Whole House Water Filter System", "Undersink RO Water Filter",
    "RO Water Cooler", "Car Wash System", "Undersink-z-TSB", "CT", "42",
    "fc_01",
):
    WATERDROP_CATEGORY[_wd] = ("home", "Water Filters")
# Everything named "Replacement for ...", "Fit for ..." or "NSF/ANSI ..." is a
# cartridge or a certification label, and belongs in the same place.
WATERDROP_CATEGORY.update({
    "Replacement for X12 & X16": ("home", "Water Filters"),
    "Replacement for N1": ("home", "Water Filters"),
    "Replacement for G3P800": ("home", "Water Filters"),
    "Replacement for K19": ("home", "Water Filters"),
    "Replacement for G3P600": ("home", "Water Filters"),
    "Replacement for G3P800 & G3 & G3P600": ("home", "Water Filters"),
    "Replacement for G2P600 & G2": ("home", "Water Filters"),
    "Replacement for X12 & X16 & X8": ("home", "Water Filters"),
    "Replacement for D4": ("home", "Water Filters"),
    "Replacement for G3": ("home", "Water Filters"),
    "Replacement for G2": ("home", "Water Filters"),
    "Replacement for G2P600": ("home", "Water Filters"),
    "Replacement for X12": ("home", "Water Filters"),
    "Replacement for X16": ("home", "Water Filters"),
    "Fit for G3P800 G3P600 G3 K6 D6 D4 G2P600 G2 G2MNR": ("home", "Water Filters"),
    "Fit for G3P800 G3 D6 D4 G2P600 G2 G2MNR": ("home", "Water Filters"),
    "NSF/ANSI 42 & 58 & 372 & 53 Certified": ("home", "Water Filters"),
    "NSF/ANSI 42 & 58 & 372 Certified": ("home", "Water Filters"),
    "NSF/ANSI 58 & 372 Certified": ("home", "Water Filters"),
})

# A merchant can be switched on without publishing all of it.
#
# FragranceNet is 36,432 rows against a catalogue of about 2,400. Publishing
# every one would put fifteen times the current site live in a single run,
# all of it in the sitemap at once, in front of a Google account still
# working through what it already has. The cap publishes a real fragrance
# department without that.
#
# The slice is taken evenly across the merchant's own subcategories and in a
# stable order, so the same products come back tomorrow rather than the
# catalogue reshuffling itself every night.
# A store that is mapped and tested but waiting on MJ goes here rather than
# into MERCHANT_CATEGORIES, so it cannot publish itself on the next run.
# Empty today: FragranceNet moved across on 8 Dec.
HELD_PENDING_GO = {}

# Who the shopper is actually buying from.
#
# The feed's merchant column is not always the shop. FragranceNet fills it
# with the BRAND -- "Elizabeth Arden", "Clinique", "Calvin Klein" -- and
# Waterdrop fills some rows with a sentence ("Replacement models: Waterdrop
# Chubby Pitcher, De-Lovely Pitcher..."). Published as-is, the card tells a
# shopper they are buying from Elizabeth Arden, which is not true and is not
# a shop they can hold to anything.
#
# The brand is kept -- it is already in its own field -- but the store is the
# retailer.
STORE_NAME = {
    "216": "FragranceNet.com",
    "53950": "Waterdrop",
}

# ---------------------------------------------------------------------------
# Giftcards.com (MID 44432). Partnered 13 Dec 2026.
#
# This feed needs more than a category map, because it has no categories: all
# 7,367 rows arrive as the single advertiser category "Arts & Entertainment".
# The sorting therefore has to come from the titles, which were read off the
# real file first (scripts/inspect-feed.py, run 49070860661) rather than
# guessed.
#
# What is actually in it, and why that matters:
#
#   3,642 rows are "Personalize your visa with <design>" / "Personalize your
#         mastercard with <design>" -- Donuts, Holiday Trees, Blue Hydrangeas,
#         Pencils, Bat to the Bone. That is ONE Visa gift card and ONE
#         Mastercard gift card, listed once per picture on the front. Half
#         the file is two products.
#   2,986 rows are eGift cards, 285 are physical cards.
#       0 rows carry a was-price. Gift cards are not marked down; a $50 card
#         costs $50. So these publish as plain prices with no saving, which
#         is the honest reading of the file and not a fault in it.
#
# Published raw it would put 7,367 listings into a catalogue of 2,232 -- three
# times the entire rest of the site, over half of it the same two cards. So
# the rows are collapsed to one listing per card (see collapse_variants), and
# the shelf is chosen from the title.
#
# COMMISSION, for whoever reads this next. The Rakuten offer pays 0%/1%/2%/3%
# by card type: multi-store cards (One4all, Visa, Mastercard) earn the 3%,
# closed-loop store cards fall in between, and Giftcards.com's own eGift
# cards earn 0%. Giant Eagle and Foot Locker are 0% by name. Purchases made
# with a promo code are excluded entirely. Nothing here filters on that yet --
# the feed does not say which rate a row earns, so filtering would mean
# guessing. It is written down so the question is not lost.
GIFTCARDS_MID = "44432"

STORE_NAME["44432"] = "Giftcards.com"

# The one category the feed actually uses. Everything is routed by title
# instead (giftcard_shelf), so this is the backstop for a row whose title
# matches nothing -- a store card, which is what most of them are.
GIFTCARDS_CATEGORY = {
    "Arts & Entertainment": ("gift-cards", "Store Gift Cards"),
}

# Which shelf a card belongs on, in order. First match wins, so the
# multi-store rules come first: "One4all Game & Grub" is a multi-store card
# that happens to say Grub, and must not land under Restaurant.
GIFTCARD_SHELVES = [
    (re.compile(r"\b(one4all|visa|mastercard|choice gift|choice egift"
                r"|happy bday choice|multi[- ]?store)\b", re.I),
     ("gift-cards", "Multi-Store Gift Cards")),

    (re.compile(r"\b(regal|cinemark|amc theat|fandango|alamo drafthouse"
                r"|siriusxm|sirius xm|spotify|hulu|netflix|paramount\+"
                r"|xbox|playstation|nintendo|steam|roblox|fortnite|minecraft"
                r"|google play|itunes|dave & buster|dave and buster|topgolf"
                r"|bowlero|amc |cinema|movie|theatre|theater|gaming|gamestop"
                r"|game & grub|concert|ticketmaster|stubhub)\b", re.I),
     ("gift-cards", "Entertainment & Gaming Cards")),

    (re.compile(r"\b(restaurant|pizza|steakhouse|steaks|grill|grille|deli"
                r"|barbecue|bbq|cafe|caf\u00e9|coffee|bakery|bistro|diner|buffet"
                r"|starbucks|dunkin|chipotle|panera|subway|applebee|olive garden"
                r"|outback|red lobster|texas roadhouse|buffalo wild wings"
                r"|papa john|pizza hut|wendy|burger king|taco bell|popeyes"
                r"|chick-fil-a|chili's|denny|ihop|cracker barrel|longhorn"
                r"|carrabba|bonefish|ruth's chris|cheesecake factory|domino"
                r"|mcalister|omaha steaks|phantom gourmet|panda express"
                r"|five guys|shake shack|sonic drive|arby|kfc|dairy queen"
                r"|baskin|krispy kreme|jersey mike|firehouse subs|wingstop"
                r"|red robin|cold stone|jamba|smoothie king|peet's)\b", re.I),
     ("gift-cards", "Restaurant & Dining Cards")),
]


def giftcard_shelf(title):
    for rx, dest in GIFTCARD_SHELVES:
        if rx.search(title):
            return dest
    return GIFTCARDS_CATEGORY["Arts & Entertainment"]


# Everything Giftcards.com bolts onto the end of a card's real name. Stripped
# so that "Regal Entertainment Group eGift Card Giftcards. com" and "Regal
# Entertainment Group Physical Gift Card Giftcards. com" are recognisable as
# the same brand in two forms.
# The leading dash is not decoration. Giftcards.com writes the same card both
# ways -- "Aerie eGift Card - Giftcards. com" and "Aerie eGift Card
# Giftcards. com" -- and a rule that strips only the second spelling leaves
# every one of those brands on the site twice. That is exactly what the first
# run published: 913 cards, 104 of them a second copy of a card already
# there.
_GC_SUFFIX = re.compile(
    r"\s*[-\u2013\u2014]?\s*(?:at\s+)?gift\s*cards?\s*\.\s*com\s*$", re.I)
_GC_FORM = re.compile(
    r"\s*\b(?:digital\s+)?(?:e[- ]?gift|physical|plastic)?\s*"
    r"(?:gift\s*card|egift|card)\s*$", re.I)
_GC_MONEY = re.compile(r"\s*[-\u2013]?\s*\$?\d+(?:\.\d{2})?\s*$")
_GC_LEAD = re.compile(r"^\s*shop\s+", re.I)
_GC_PERSONALISED = re.compile(
    r"^\s*personali[sz]e\s+your\s+(visa|mastercard)\b", re.I)


def giftcard_family(title):
    """The card this row is a variant of: (brand, form).

    Two rows share a family when they are the same card in the same form and
    differ only by the picture on the front or the amount loaded on it. One
    row per family is published.

    Physical and digital are kept apart on purpose. They are the same brand
    but not the same present: one arrives in the post, the other by email,
    and a person buying a gift cares which.
    """
    t = title.strip()

    # The 3,642-row case. "Personalize your visa with Donuts" and
    # "Personalize your visa with Pencils" are one card with two pictures.
    m = _GC_PERSONALISED.match(t)
    if m:
        return (m.group(1).lower(), "personalised")

    form = "physical" if re.search(r"\bphysical\b", t, re.I) else (
        "digital" if re.search(r"\be[- ]?gift\b", t, re.I) else "card")

    t = _GC_SUFFIX.sub("", t)
    t = _GC_MONEY.sub("", t)
    t = _GC_FORM.sub("", t)
    t = _GC_SUFFIX.sub("", t)
    t = _GC_LEAD.sub("", t)
    t = re.sub(r"\s+", " ", t).strip(" -\u2013,")
    return (t.lower() or title.lower(), form)


# What the shopper reads on the card. The feed's own titles end in the shop's
# name with a broken space in it -- "Advance Auto Parts Physical Gift Card
# Giftcards. com", "AMC Theatres eGift Card - Giftcards. com" -- which is
# Giftcards.com's typing, not ours, and no shopper should have to look at it.
# The store is already shown on every card by its own field, so repeating it
# inside the title adds nothing and costs the card its readability.
#
# Only the trailing shop name goes. A brand that genuinely has ".com" in its
# name keeps it: "1800Flowers. com eGift Card" becomes "1800Flowers.com eGift
# Card", not "1800Flowers eGift Card".
_GC_TRAILING_SHOP = re.compile(
    r"\s*[-\u2013\u2014]?\s*(?:at\s+)?gift\s*cards?\s*\.\s*com\s*$", re.I)
_GC_DOTCOM_GAP = re.compile(r"(\w)\.\s+com\b", re.I)


def giftcard_display_title(title):
    t = _GC_TRAILING_SHOP.sub("", title.strip())
    t = _GC_DOTCOM_GAP.sub(r"\1.com", t)
    t = re.sub(r"\s+", " ", t).strip(" -\u2013,")
    return t or title.strip()


def collapse_variants(rows, key):
    """One row per family, cheapest first.

    The cheapest is kept because a gift card's page lets the buyer choose the
    amount anyway, so the lowest denomination is the honest "from" price and
    the highest would overstate what the card costs.

    Ties break on the product id, not on the file's order, so tomorrow's run
    publishes the same card as today's rather than the catalogue reshuffling
    itself every night and churning every saved link.
    """
    best = {}
    for r in rows:
        k = key(r["title"])
        current = best.get(k)
        if current is None or (r["price"], r["id"]) < (current["price"],
                                                       current["id"]):
            best[k] = r
    return list(best.values())


MERCHANT_CAP = {
    "216": 1500,
}

MERCHANT_CATEGORIES = {
    "53552": ANKER_CATEGORY,        # Anker SOLIX (also soundcore and eufy)
    # FragranceNet, switched on 8 Dec on MJ's instruction, capped (see
    # MERCHANT_CAP). Every row is retail-only -- the feed carries no sale
    # price at all -- so these publish as plain prices with no discount and
    # no was-price. They are honest that way; they are simply not markdowns.
    "216": FRAGRANCENET_CATEGORY,
    # Waterdrop Filter, switched on 8 Dec. Its map was written from the real
    # file's own category list, not guessed before the file arrived.
    "53950": WATERDROP_CATEGORY,
    # Verb Products, switched on 7 Dec. 270 rows, 250 of them carrying a real
    # was-price -- the best ratio of anything we carry.
    "49434": VERB_CATEGORY,
    # Giftcards.com, switched on 13 Dec. One feed category for all 7,367 rows,
    # so the real sorting happens in giftcard_shelf() on the title; this map
    # is only the backstop. Collapsed to one row per card before publishing.
    "44432": GIFTCARDS_CATEGORY,
}


# Returned when a row is a real product we could not place. Distinct from
# None, which means "this is not a product, drop it".
HOLD = object()


def classify(title, adv_cat, cat_map, anker=False, giftcards=False):
    """(department, subcategory) or None to drop the row.

    cat_map is the MERCHANT'S OWN category map. This used to read
    ANKER_CATEGORY directly, which meant a second merchant could be added to
    MERCHANT_CATEGORIES, pass the gate, and then have its categories thrown
    away -- every row falling through to the title rules written for Anker
    power stations. MERCH, TITLE_OVERRIDES and FALLBACK are all Anker title
    rules, so they only run for Anker: "Milk" means eufy nursing gear in that
    catalogue and means something else entirely in a perfume feed.
    """
    # Insurance is never stock, whatever the merchant files it under. This
    # runs FIRST, before any merchant's own category map, because that map is
    # exactly what let 80 "Seel Product Protection" rows onto the Water
    # Filters shelf: Waterdrop's map matched their advertiser category and
    # filed them before any title rule could look at them.
    if shared_is_protection_plan(title):
        return None

    # Giftcards.com sends one category for the whole file, so its map cannot
    # sort anything. The title is all there is, and giftcard_shelf() always
    # answers -- a card it does not recognise is a store card, which is what
    # most of them are. No row falls through to the shared sorter, which
    # would read "Domino's Pizza eGift Card" as food and shelve a gift card
    # under groceries.
    if giftcards:
        return giftcard_shelf(title)
    if anker:
        if MERCH.search(title):
            return None
        for rx, dest in TITLE_OVERRIDES:
            if rx.search(title):
                return dest
    if adv_cat in cat_map:
        return cat_map[adv_cat]
    if anker:
        for rx, dest in FALLBACK:
            if rx.search(title):
                return dest
    # Last resort: the shared sorter, the same one every CJ product goes
    # through. This used to return ("electronics", "Power & Solar") for
    # anything it had not seen, which is the same bug the CJ importer had -
    # a default department dressed up as an answer. A product nobody can
    # place goes on the needs-sorting list instead.
    dept, how = shared_classify(title, "")
    if how == "unplaced":
        # Not "drop this", which is what None means for a gift card. This row
        # is a product we simply could not place, and the difference matters:
        # one is a decision, the other is a gap in the mapping table. It goes
        # to the holding bin so somebody can see it.
        return HOLD
    return (dept, "")


def capped(offers, cap):
    """A slice that looks like the store, in a stable order.

    Taking the first N rows of a 36,000-row file would publish fragrances and
    no skincare at all, because the file arrives grouped. An even split across
    subcategories has the opposite fault: it would give a perfume shop as much
    bath foam as perfume. So each subcategory keeps its real share of the
    store, with a floor so a small one does not vanish entirely.

    The order within a subcategory is the product id, not the file's order and
    not a random pick, so tomorrow's run publishes the same products as
    today's. A catalogue that reshuffles itself every night would churn the
    sitemap and break every link anybody saved.
    """
    FLOOR = 40
    buckets = {}
    for o in sorted(offers, key=lambda x: x["id"]):
        buckets.setdefault(o.get("subcategory") or "", []).append(o)
    total = len(offers)
    names = sorted(buckets)
    share = {}
    for name in names:
        want = int(round(cap * len(buckets[name]) / float(total)))
        share[name] = max(min(want, len(buckets[name])), min(FLOOR, len(buckets[name])))
    # Rounding and the floor can push the total either side of the cap.
    while sum(share.values()) > cap:
        name = max(names, key=lambda n: share[n])
        if share[name] <= 1:
            break
        share[name] -= 1
    while sum(share.values()) < cap:
        room = [n for n in names if share[n] < len(buckets[n])]
        if not room:
            break
        name = max(room, key=lambda n: len(buckets[n]) - share[n])
        share[name] += 1
    out = []
    for name in names:
        out.extend(buckets[name][:share[name]])
    return out


def main():
    files = sys.argv[1:]
    if not files:
        raise SystemExit(__doc__)

    out, skipped, unmapped, set_aside = [], {}, [], []
    # Real products we could not place. Never published, always reported.
    holding = []

    def skip(why):
        skipped[why] = skipped.get(why, 0) + 1

    for path in files:
        mid, merchant, rows = parse(path)
        if mid in HELD_PENDING_GO:
            print("::notice::%s - MID %s (%s) is mapped and tested but held "
                  "until MJ says go. Move its line from HELD_PENDING_GO into "
                  "MERCHANT_CATEGORIES in this script to publish it."
                  % (pathlib.Path(path).name, mid, merchant or "unknown"))
            continue
        if mid not in MERCHANT_CATEGORIES:
            print("::warning::skipping %s - MID %s (%s) has no category map in "
                  "MERCHANT_CATEGORIES. Add one before publishing its stock, or "
                  "it would all land under Power & Solar."
                  % (pathlib.Path(path).name, mid, merchant or "unknown"))
            unmapped.append("%s (MID %s)" % (merchant or "unknown", mid))
            # Say WHAT to map, not just that a map is missing. Without this the
            # warning sends you to an FTP server to read a category list by
            # hand; with it, the run itself names every category and how many
            # products sit in each, which is what writing the map needs.
            seen = {}
            for row in rows:
                if len(row) > I_ADVCAT:
                    name = (row[I_ADVCAT] or "").strip() or "(blank)"
                    seen[name] = seen.get(name, 0) + 1
            print("    its %d categories, commonest first:" % len(seen))
            for name, n in sorted(seen.items(), key=lambda kv: -kv[1])[:60]:
                print("      %6d  %s" % (n, name[:70]))
            if len(seen) > 60:
                print("      ... and %d more" % (len(seen) - 60))
            continue
        mine_rows = []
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

            # One odd product must not take the whole store down with it.
            #
            # On 7 Dec a single Verb row -- "Ghost Shampoo", both price
            # columns at 10.00 with the discount blank -- stopped the entire
            # import, and MJ got a "Run failed" email over one shampoo. The
            # guard was right to distrust the row; it was wrong for that to
            # be fatal.
            #
            # So a row the price guard cannot read is set aside into the
            # needs-a-look tray and the rest of the store carries on. The
            # tray is reported, never silent, and the ratio check after this
            # loop is what still stops a run when a merchant has genuinely
            # changed the shape of their file.
            try:
                price, was, disc = prices(row, title)
            except SystemExit as e:
                set_aside.append({
                    "store": merchant or mid,
                    "mid": mid,
                    "title": title[:90],
                    "reason": str(e).splitlines()[0],
                    "sale": (row[I_SALE] or "").strip(),
                    "retail": (row[I_RETAIL] or "").strip(),
                    "discount": (row[I_DISCOUNT] or "").strip(),
                    "discount_type": (row[I_DISCTYPE] or "").strip(),
                })
                skip("set aside for a look")
                continue
            if not price or price <= 0:
                skip("no price")
                continue

            dest = classify(title, (row[I_ADVCAT] or "").strip(),
                            MERCHANT_CATEGORIES[mid],
                            anker=(mid == ANKER_MID),
                            giftcards=(mid == GIFTCARDS_MID))
            if dest is None:
                skip("not a product")
                continue
            if dest is HOLD:
                holding.append({
                    "store": STORE_NAME.get(mid) or merchant or mid,
                    "mid": mid,
                    "title": title[:90],
                    "store_category": (row[I_ADVCAT] or "").strip(),
                })
                skip("held: no mapping")
                continue
            cat, sub = dest

            pid = (row[I_PID] or "").strip()
            if not pid:
                pid = hashlib.sha256(url.encode()).hexdigest()[:16]
            offer = {
                "id": "r" + pid,
                "title": (giftcard_display_title(title)
                          if mid == GIFTCARDS_MID else title),
                "image": img if img.startswith("http") else "",
                "affiliate_url": url,
                "store": STORE_NAME.get(mid) or (row[I_MERCHANT] or merchant).strip(),
                "brand": (row[I_BRAND] or "").strip() or None,
                "price": round(price, 2),
                "original_price": round(was, 2) if was else None,
                "discount": disc,
                "category": cat,
                "subcategory": sub,
                "type": "",
                "source": "rakuten",
                # Which merchant file this row came from, so the set-aside
                # ratio can be judged per store rather than across all of
                # them together -- one bad merchant must not be hidden by
                # another merchant's good rows.
                "store_mid": mid,
                # What the source said, not what we hope. Rows whose
                # availability was not in-stock were dropped further up, so
                # every row that reaches here was reported in stock by the
                # feed itself.
                "availability": "in_stock",
            }
            # When this offer was actually seen, and when we stop trusting
            # it. Without this every offer reads as "never verified" and the
            # eligibility rules hold the whole catalogue back -- which is
            # exactly what the 7 Dec report showed: 2,366 products, 0
            # publishable. Rakuten hands us a downloaded merchant catalogue,
            # so the window is merchant_file. The feed carries no sale end
            # date of its own, so the expiry is ours and stamp() labels it as
            # ours rather than passing it off as the merchant's promise.
            offer_rules.stamp(offer, method="merchant_file", seen_at=SEEN_AT)
            mine_rows.append(offer)

        # Collapse a merchant's variant rows BEFORE the cap, so the cap is
        # spent on distinct cards rather than on 3,642 pictures of the same
        # Visa. Done here, per merchant, because "what counts as the same
        # product" is a fact about that merchant's file and nobody else's.
        if mid == GIFTCARDS_MID:
            before = len(mine_rows)
            mine_rows = collapse_variants(mine_rows, giftcard_family)
            print("    %s: %d rows collapsed to %d distinct cards"
                  % (merchant or mid, before, len(mine_rows)))

        # The cap, applied to this merchant's rows only.
        total_before = len(mine_rows)
        cap = MERCHANT_CAP.get(mid)
        if cap and len(mine_rows) > cap:
            mine_rows = capped(mine_rows, cap)
            print("    %s: capped to %d of %d rows (MERCHANT_CAP)"
                  % (merchant or mid, len(mine_rows), total_before))
        out.extend(mine_rows)

    # A few odd rows are ordinary. Most of a file unreadable means the
    # merchant changed its shape, and publishing the readable fraction as
    # though it were the whole store would quietly shrink the site. That
    # still stops the run, loudly, so yesterday's catalogue stands.
    for mid_seen in sorted({x["mid"] for x in set_aside}):
        mine = [x for x in set_aside if x["mid"] == mid_seen]
        kept = sum(1 for o in out if o.get("store_mid") == mid_seen)
        readable = kept + len(mine)
        name = mine[0]["store"]
        if readable and len(mine) >= FORMAT_CHANGE_FLOOR \
                and len(mine) / readable > FORMAT_CHANGE_SHARE:
            raise SystemExit(
                "%s: %d of %d rows could not be read (%.0f%%).\n"
                "  That is not a few odd products, that is the file's shape "
                "changing.\n  Refusing to publish a fraction of this store as "
                "though it were all of it.\n  First few: %s"
                % (name, len(mine), readable, len(mine) * 100.0 / readable,
                   "; ".join(x["title"][:40] for x in mine[:3])))
        print("    %s: %d row(s) set aside for a look, %d published"
              % (name, len(mine), kept))

    # Sits beside whatever this run is writing, so a test pointed at a temp
    # file cannot leave a tray behind in data/.
    tray_path = (pathlib.Path(os.environ["RAKUTEN_OUT"]).parent
                 if os.environ.get("RAKUTEN_OUT")
                 else ROOT / "data") / "needs-a-look.json"
    write_text(tray_path,
               json.dumps({"checked": SEEN_AT.isoformat(timespec="seconds"),
                           "rows": set_aside}, indent=1) + "\n")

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

    # Overridable so a test can run this importer for real -- same parsing,
    # same price guard, same stamping -- without writing over the live
    # catalogue. Unset, it writes exactly where it always did.
    out_path = pathlib.Path(os.environ.get("RAKUTEN_OUT")
                            or (ROOT / "data" / "rakuten-products.json"))
    write_text(out_path,
        json.dumps(out, indent=1, ensure_ascii=False) + "\n")

    bycat = {}
    for p in out:
        key = "%s / %s" % (p["category"], p["subcategory"])
        bycat[key] = bycat.get(key, 0) + 1
    withwas = sum(1 for p in out if p["original_price"])
    print("imported %d products -> data/rakuten-products.json" % len(out))
    for k in sorted(bycat, key=lambda k: -bycat[k]):
        print("   %4d  %s" % (bycat[k], k))
    print("  with a real was-price: %d" % withwas)
    # The holding bin. Written out every run, never published, so a gap in the
    # mapping table is something you can read rather than something you only
    # notice as a thin department months later.
    # ROOT-anchored, like every other path in this file. It was relative,
    # so the holding bin could only be written when the importer happened to
    # be run from the repository root. Run from anywhere else -- which is
    # exactly what scripts/test_problem_tray.py does -- it died with
    # FileNotFoundError on data/holding-bin.json and took the whole import
    # down with it, AFTER the products had already been parsed. In Actions
    # the cwd is the root so it never showed, which is the worst kind of
    # bug: invisible until the day something runs it from somewhere else.
    hold_path = ROOT / "data" / "holding-bin.json"
    hold_path.parent.mkdir(parents=True, exist_ok=True)
    hold_path.write_text(json.dumps({
        "note": "Real products no mapping row placed. Not on the site. Add "
                "rows to the merchant's map in scripts/import-rakuten.py, or "
                "to data/category-map.json, to clear them.",
        "count": len(holding),
        "items": holding[:400],
    }, indent=1), encoding="utf-8")
    if holding:
        bycat = {}
        for h in holding:
            k = "%s / %s" % (h["store"], h["store_category"] or "(blank)")
            bycat[k] = bycat.get(k, 0) + 1
        print("::warning::%d product(s) held: no mapping row placed them. "
              "They are NOT on the site. See data/holding-bin.json"
              % len(holding))
        for k in sorted(bycat, key=lambda k: -bycat[k])[:15]:
            print("    %4d  %s" % (bycat[k], k))
    else:
        print("  holding bin: empty, every product found a shelf")
    print("  dead images dropped: %d" % dropped)
    if skipped:
        print("  skipped:", skipped)
    if unmapped:
        print("  merchants with no category map (nothing imported for them):")
        for m in unmapped:
            print("    -", m)


if __name__ == "__main__":
    main()
