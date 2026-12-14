#!/usr/bin/env python3
"""Import Geekbuying deals from the coupon sheet they publish for affiliates.

WHY THIS READS A SPREADSHEET AND NOT AN API
-------------------------------------------
Geekbuying's in-house programme (affiliate ID 7870, approved 12 Dec 2026)
gives a publisher three things: a deep-link generator, a dashboard, and a
Google Sheet called "GEEKBUYING COUPON ZONE - Updated Every Two Hours".

There is no product API and no feed file. The dashboard has the products and
real photographs, but it is behind a login, so nothing that needs it can run
unattended. Scraping the shop is out: MJ's rule, and the right one.

That leaves the sheet, and the sheet turns out to be the best feed on the
whole account. It carries a page price AND a coupon price, which means a
genuine merchant-supplied was-price -- the thing most feeds here do not have.

THE PART THAT TOOK FINDING
--------------------------
The sheet's product photographs are floating images pasted over the cells.
The Sheets API cannot see them: it returns an empty column, because they are
not cell values at all. Exporting the file as .xlsx does not help either --
the images do not travel.

Exporting it as a ZIP of HTML does. Google renders each floating image as a
plain <img> inside the table row it sits on, so photograph and product arrive
together, matched by position. That is the whole trick, and it needs no key,
no OAuth and no login, which is what makes this runnable from a schedule.

The images come back at 200x200. That was worth checking rather than
assuming: the site renders product thumbnails at 120-132px, so 200px is
comfortably more than it needs.

HONEST PRICING
--------------
A saving is published only where the sheet gives both numbers and the coupon
price is genuinely lower. Rows where they match carry no discount and say so.
Nothing is inferred, nothing is invented.
"""

import html
import io
import json
import re
import sys
import urllib.parse
import urllib.request
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import offer_rules  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "geekbuying-products.json"

# MJ's affiliate id. Every link on the site must carry it or the click earns
# nothing, so it is asserted below rather than trusted.
AFFID = "7870"
DEEPLINK = "https://affiliate.geekbuying.com/deeplink.php?affid=%s&url=%s"

SHEET_ID = "1C5QRwr27fetFB_Raf3QzOv0pz-If2kz0xXe84J1P2zQ"
SHEET_ZIP = ("https://docs.google.com/spreadsheets/d/%s/export?format=zip"
             % SHEET_ID)

# The US tab. The sheet also publishes EUR, GBP, HUF, JPY, CZK and SEK tabs;
# this is a US site, so only the dollar prices are of any use here.
TAB = "USD.html"

STORE = "Geekbuying"

# Columns, read off the real file rather than guessed. Column 0 is the
# sheet's own row number, which is why everything is one further right than
# the header row suggests.
C_IMAGE, C_TITLE, C_SKU, C_URL = 1, 2, 3, 4
C_PAGE_PRICE, C_COUPON, C_COUPON_PRICE = 5, 6, 7
C_WAREHOUSE, C_COUNTRY, C_CATEGORY = 9, 10, 11
C_START, C_END = 13, 14


# --------------------------------------------------------------------------
# Sorting
#
# Geekbuying's own categories cannot sort anything. "Smart Home & Garden"
# holds treadmills, walking pads, vacuums, standing desk chairs and a robot
# dog -- 162 rows of it. So the title decides, and the feed category is not
# consulted at all.
#
# Order is load-bearing: the first match wins, so specific rules sit above
# general ones. A laser bed is not a bed.
#
# Written against all 427 rows of the real file, not a sample. The first
# draft placed 331 and missed 96, and nearly every miss was this file's own
# fault rather than an odd product: "headphone" did not match "Headphones",
# "cordless vacuum" did not match "Cordless Stick Vacuum", "electric bike"
# did not match "Electric City Bike". Plurals, and filler words sitting
# between the words of a phrase, are the whole lesson.
# --------------------------------------------------------------------------
RULES = [
    (r"\b(water purifier|reverse osmosis|\bro\b water|water filter"
     r"|water dispenser)\b", ("home", "Water Filters")),

    (r"\b(tricycle|trike)\b", ("sports", "Cycling")),

    (r"\b(heating pad|heat therapy|infrared (?:pad|mat|heating))\b",
     ("health", "Back")),

    (r"\b(exoskeleton|walking aid|mobility aid)\b",
     ("health", "Daily Living Aids")),

    (r"\b(laser engrav\w*|laser cutt\w*|fiber laser|laser module|laser bed"
     r"|laser lens|honeycomb panel|air assist|fume extractor|rotary kit"
     r"|engraving machine|cutting machine|vinyl cutter|smoke purifier"
     r"|\blaser\b)", ("crafts", "Cutting Machines")),

    (r"\b(3d printer|3d printing|3d scanner|filament|resin printer|pla\+?"
     r"|petg|\babs\b filament)\b", ("crafts", "Cutting Machines")),

    (r"\b(heat press|sewing machine|embroidery)\b",
     ("crafts", "Sewing & Fabric")),

    (r"\b(walking pad|treadmill|arm trainer|exercise bike|rowing machine"
     r"|dumbbell|weight bench|elliptical|home gym|foot massager|massage gun"
     r"|vibration plate)\b", ("sports", "Home Gym")),

    (r"\b(table tennis|tennis ball machine|ping pong|serving robot"
     r"|training drills)\b", ("sports", "Team Sports")),

    (r"\b(e-?bike|electric\s+\w*\s*bike|electric\s+\w*\s*scooter|e-?scooter"
     r"|kick scooter|dirt bike|city bike|mountain bike|bicycle|cycling)\b",
     ("sports", "Cycling")),

    (r"\b(golf cart battery|car battery|jump starter|tyre|tire inflator"
     r"|\bobd\b|motorcycle|dash ?cam)\b", ("auto", "Car Accessories")),

    (r"\b(power station|solar generator|portable power|solar panel"
     r"|home backup|lifepo4)\b", ("power", "Power Stations")),
    (r"\b(power bank|portable charger)\b", ("power", "Power Banks")),

    (r"\b(vacuum|floor (?:cleaner|washer|brush)|fabric cleaner"
     r"|steam (?:mop|cleaner)|carpet cleaner|pool cleaner|window cleaner)\b",
     ("appliances", "Vacuums & Floor Care")),

    (r"\b(air (?:purifier|conditioner)|dehumidifier|humidifier|heater)\b",
     ("appliances", "Heating, Cooling & Air")),

    (r"\b(coffee (?:machine|maker|grinder)|espresso|air fryer|blender|kettle"
     r"|toaster|juicer|ice maker|rice cooker|sous vide|microwave)\b",
     ("home", "Small Kitchen Appliances")),

    (r"\b(drill|screwdriver|impact wrench|angle grinder|\bsaw\b|welding"
     r"|soldering|nail gun|air compressor|tool kit|wrench)\b",
     ("tools", "Power Tools")),

    (r"\b(night vision|monocular|binocular|telescope|thermal imag\w*"
     r"|rangefinder|head ?torch|flashlight|headlamp)\b",
     ("outdoors", "Optics & Lights")),
    (r"\b(tent|sleeping bag|camping|hiking|cooler box)\b",
     ("outdoors", "Camping & Hiking")),

    (r"\b(headphones?|earbuds?|earphones?|soundbar|party speaker"
     r"|bluetooth speaker|speakers?|microphones?|turntable|\btws\b)\b",
     ("electronics", "Audio")),

    (r"\b(smart ?watch|smartband|fitness tracker|smart ring|wearable)\b",
     ("electronics", "Phones & Wearables")),

    (r"\b(action camera|camcorder|webcam|cameras?)\b",
     ("electronics", "Cameras")),

    (r"\b(projector|tv box|android tv|set.?top box|home theat\w*)\b",
     ("electronics", "TVs & Home Theatre")),

    (r"\b(doorbell|security camera|smart lock|smart plug|smart bulb)\b",
     ("electronics", "Smart Home")),

    # Controllers before consoles: a controller is an accessory, a handheld
    # is a console, and lumping them under one invented shelf name ("Accessories")
    # is what put three ANBERNIC handhelds on a page that does not exist. Both
    # names below are copied from category_tree.py exactly - a shelf name that
    # is merely close empties the page it is supposed to fill.
    # head-only: "Includes Charging Dock" at the end of a robot dog's spec list
    # is not a product category. An accessory word only says what the thing IS
    # when it appears before the first comma.
    (r"\b(game ?controller|gamepad|charging dock|gaming headset)\b",
     ("videogames", "Controllers & Accessories"), "head"),
    (r"\b(game ?console|handheld game|retro game|gaming handheld"
     r"|vr headset)\b", ("videogames", "Consoles")),

    # Before the smart-home rules: a GPT-4 robot dog sold as "Robotics Toys for
    # Kids" is a toy, whatever else its title mentions.
    (r"\b(robot (?:dog|pet|toy)|petbot|robotics toys?|coding (?:robot|toy)"
     r"|stem (?:kit|toy)|science kit)\b", ("toys", "Learning & STEM")),

    (r"\b(mini pc|laptop|notebook|tablet|desktop|all.in.one pc)\b",
     ("computers", "Laptops & Desktops")),
    (r"\b(keyboard|mouse|monitor|docking station|usb hub|\bssd\b|nvme"
     r"|memory card|hard drive)\b",
     ("computers", "Peripherals & Accessories")),
    (r"\b(router|mesh wi.?fi|network|\bnas\b)\b",
     ("computers", "Networking & Server")),

    (r"\b(office chair|desk chair|standing desk|ergonomic chair)\b",
     ("office-school", "Office Furniture")),
    (r"\b(printer|ink|toner)\b", ("office-school", "Printers & Ink")),

    (r"\b(robot (?:dog|pet)|petbot|pet (?:feeder|fountain|camera)"
     r"|cat litter|dog (?:bed|collar))\b", ("pets", "Dog")),

    (r"\b(lawn ?mower|leaf blower|pressure washer|greenhouse|watering"
     r"|hedge trimmer|garden)\b", ("garden", "Gardening")),

    (r"\b(toothbrush|shaver|hair (?:dryer|clipper)|epilator|trimmer)\b",
     ("beauty", "Hair Tools")),

    (r"\b(air duster|cleaning|organiz\w*|storage box)\b",
     ("home", "Cleaning & Organization")),
]
COMPILED = [(re.compile(r[0], re.I), r[1], r[2] if len(r) > 2 else "all")
            for r in RULES]

# A part for one named model is not a product in its own right. These are the
# Seel protection plans of this feed: real items, but not what anyone browses
# a deals site for. "6Pcs Mop Pads for Narwal Freo X Ultra/Z Ultra/Z10
# Ultra/Z10/X10 Pro" is inventory, not a deal. Dropped rather than forced
# onto a shelf, because a wrong shelf is worse than an absent product.
SPARE_PART = re.compile(
    r"\b(mop (?:pads?|cloths?)|roller brush|brush roll\w*|side brush\w*"
    r"|floorhead|face ?plate|dust bags?|dust bin filter|track mop"
    r"|battery pack|adapter plate|pei plate|rotary fixture|accessories pack"
    r"|dovetail|refill pack|lens set|electrodes?|sublimation paper"
    r"|hepa filter|mite removal|activated carbon|carbon refill"
    r"|replacement \w+)\b", re.I)

# The word list above names parts we have actually seen. It cannot name them
# all: "Floor Brush for P20 OnePass", "Carpet Rolling Brush for JIMMY JV53"
# and "Vacuum Cleaner Filter Compatible For Roborock S7" all went live as
# products because nobody had listed those exact words yet.
#
# So the rule below is structural instead. What makes a title a spare is not
# which part is named, it is that the part IS the thing being sold and it is
# sold FOR a named model. Two signals:
#
#   "compatible for/with"  - only ever said of a part, never of a machine
#   "<part> ... for <model>" in the title's first segment, where the model
#                            carries a digit ("P20", "JV53", "S7")
#
# Both are confined to the text before the first comma, which is where a
# title says what the thing is; everything after it is a spec list. That
# matters, because real machines list parts in their specs all day long:
# "500W Brush Motor", "Double Filters", "For Cap/Bag/Mouse Pad". Reading
# only the first segment is what keeps those products on the site.
_PART_NOUN = (r"brush|filter|roller|blade|nozzle|belt|cartridge|mop|"
              r"pad|bag|plate|hose|wheel|gasket|seal|bearing|strap")
_COMPATIBLE = re.compile(r"\bcompatible\s+(?:for|with)\b", re.I)
_PART_FOR_MODEL = re.compile(
    r"\b(?:%s)s?\b[^,]*?\bfor\b[^,]*?\b(?=\S*\d)\S+" % _PART_NOUN, re.I)


def is_spare_part(title):
    title = title or ""
    if SPARE_PART.search(title):
        return True
    head = title.split(",")[0]
    return bool(_COMPATIBLE.search(head) or _PART_FOR_MODEL.search(head))


def classify(title):
    if is_spare_part(title):
        return None
    head = title.split(",")[0]
    for rx, dest, scope in COMPILED:
        if rx.search(head if scope == "head" else title):
            return dest
    return None


# --------------------------------------------------------------------------
# Reading the sheet
# --------------------------------------------------------------------------
def fetch_sheet():
    req = urllib.request.Request(
        SHEET_ZIP,
        # www, not the bare host. health-check.py refuses the bare host
        # anywhere in a script, because one bare-host URL in an IndexNow
        # payload gets the whole batch rejected with 422. The rule is a
        # blanket string match rather than a URL check, which is the right
        # trade: it caught this User-Agent, and a User-Agent naming a host
        # we do not actually serve from was wrong anyway.
        headers={"User-Agent": "www.blackfridaydealseveryday.com deals importer"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.read()


def strip_tags(cell):
    return html.unescape(re.sub(r"<[^>]+>", "", cell)).strip()


def bigger_image(url):
    """Ask Google for the largest version it holds.

    The export embeds thumbnails ending in a size hint such as
    "=s90-w90-h89". Replacing it with "=s400" returns the full stored image,
    which measures 200x200. Asking for more than that changes nothing -- 200
    is what Google has -- but asking costs nothing and future-proofs this if
    Geekbuying ever pastes larger pictures into the sheet.
    """
    return re.sub(r"=s\d+(-w\d+)?(-h\d+)?$", "=s400", url or "")


def rows_from(html_text):
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", html_text, re.S):
        cells = re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", tr, re.S)
        if len(cells) <= C_END:
            continue
        if not strip_tags(cells[C_SKU]).isdigit():
            continue
        yield cells


def money(text):
    try:
        return round(float(str(text).replace("$", "").replace(",", "").strip()), 2)
    except (TypeError, ValueError):
        return None


def main():
    print("Geekbuying: reading the coupon sheet they publish for affiliates")
    try:
        blob = fetch_sheet()
    except Exception as e:                      # noqa: BLE001
        print(f"::error::could not download the sheet: {e}")
        raise SystemExit(1)

    try:
        zf = zipfile.ZipFile(io.BytesIO(blob))
    except zipfile.BadZipFile:
        print("::error::the download was not a zip. The sheet may have been "
              "made private, or Google returned a sign-in page.")
        raise SystemExit(1)

    names = zf.namelist()
    if TAB not in names:
        print(f"::error::{TAB} is not in the export. Tabs present: "
              f"{', '.join(n for n in names if n.endswith('.html'))[:300]}")
        raise SystemExit(1)

    text = zf.read(TAB).decode("utf-8", "replace")

    today = offer_rules.now_utc()
    stamp = today.isoformat()
    expires = (today + timedelta(days=3)).isoformat()

    best = {}
    counts = {"rows": 0, "spare": 0, "unplaced": 0, "no_image": 0,
              "not_us": 0, "expired": 0, "no_price": 0, "duplicate": 0}

    for cells in rows_from(text):
        counts["rows"] += 1
        title = strip_tags(cells[C_TITLE])
        sku = strip_tags(cells[C_SKU])
        url = strip_tags(cells[C_URL])

        # The sheet says which countries a coupon is valid in. Almost all say
        # ALL; a handful are EU-only and would be a dead link for a US buyer.
        country = strip_tags(cells[C_COUNTRY]).upper()
        if country and country != "ALL" and "US" not in country.split(","):
            counts["not_us"] += 1
            continue

        end = strip_tags(cells[C_END])
        if end:
            try:
                if datetime.strptime(end, "%Y-%m-%d").replace(
                        tzinfo=timezone.utc) < today:
                    counts["expired"] += 1
                    continue
            except ValueError:
                pass

        if is_spare_part(title):
            counts["spare"] += 1
            continue

        dest = classify(title)
        if not dest:
            counts["unplaced"] += 1
            continue

        img = re.search(r'<img[^>]+src="([^"]+)"', cells[C_IMAGE])
        if not img:
            # No photograph, no listing. MJ's rule, and the site's product
            # guard would reject it anyway.
            counts["no_image"] += 1
            continue

        page = money(strip_tags(cells[C_PAGE_PRICE]))
        coupon_price = money(strip_tags(cells[C_COUPON_PRICE]))
        if not page and not coupon_price:
            counts["no_price"] += 1
            continue

        # A saving only when the merchant's own two numbers disagree, and only
        # in the right direction. Equal prices mean no discount, and that is
        # published as no discount rather than dressed up as one.
        price = coupon_price if (coupon_price and page
                                 and coupon_price < page) else (page or coupon_price)
        was = page if (coupon_price and page and coupon_price < page) else None
        pct = round(100 - (price / was * 100)) if was and price else None

        # The same SKU appears more than once when Geekbuying runs several
        # coupons against one product. Keeping whichever row happened to come
        # first would be arbitrary and would sometimes show a worse price than
        # the shopper can actually get, so the cheapest wins and the rest are
        # dropped. Ties break on the coupon code so the choice is stable from
        # run to run rather than reshuffling every two hours.
        prev = best.get(sku)
        if prev is not None:
            counts["duplicate"] += 1
            if (price, strip_tags(cells[C_COUPON])) >= (prev["price"],
                                                        prev.get("coupon_code") or ""):
                continue

        best[sku] = {
            "id": "gb" + sku,
            "title": title,
            "image": bigger_image(img.group(1)),
            "affiliate_url": DEEPLINK % (AFFID, urllib.parse.quote(url, safe="")),
            "store": STORE,
            "brand": title.split()[0] if title else None,
            "price": price,
            "original_price": was,
            "discount": pct,
            "category": dest[0],
            "subcategory": dest[1],
            "type": "",
            "source": "geekbuying",
            "store_mid": AFFID,
            "coupon_code": strip_tags(cells[C_COUPON]) or None,
            "coupon_ends": end or None,
            "availability": "in_stock",
            "last_verified": stamp,
            "verified_by": "merchant_file",
            "expires": expires,
            "expiry_is_our_policy": True,
        }

    out = sorted(best.values(), key=lambda p: p["id"])

    # Every link must carry MJ's affiliate id or the click earns nothing.
    # Checked rather than assumed, because a silent failure here is invisible
    # until a month of traffic has been given away.
    bad = [p for p in out if ("affid=%s" % AFFID) not in p["affiliate_url"]]
    if bad:
        print(f"::error::{len(bad)} links are missing affid={AFFID}")
        raise SystemExit(1)

    print(f"  rows in the sheet      {counts['rows']}")
    print(f"  dropped, spare part    {counts['spare']}")
    print(f"  dropped, not US        {counts['not_us']}")
    print(f"  dropped, coupon ended  {counts['expired']}")
    print(f"  dropped, no photograph {counts['no_image']}")
    print(f"  dropped, no price      {counts['no_price']}")
    print(f"  dropped, same SKU      {counts['duplicate']}")
    print(f"  dropped, unrecognised  {counts['unplaced']}")
    print(f"  PUBLISHED              {len(out)}")
    real = sum(1 for p in out if p["original_price"])
    print(f"    of which with a genuine saving: {real}")

    if not out:
        print("::error::nothing survived. Refusing to write an empty file "
              "over a good one.")
        raise SystemExit(1)

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, indent=1, ensure_ascii=False),
                   encoding="utf-8")
    print(f"  wrote {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
