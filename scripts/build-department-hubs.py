#!/usr/bin/env python3
"""Build a real, indexable page for each department.

THE PROBLEM THIS FIXES
----------------------
Until now the site had no indexable category pages at all. The departments
were query strings on search.html, which meant:

  * every one of them answered to the title "Search results"
  * every one of them declared  <link rel=canonical href=".../search">,
    explicitly telling Google to index something else instead
  * the products were rendered by JavaScript after load, so the HTML a
    crawler receives contains no products and no deal links at all

"[category] deals" is exactly the kind of search a site like this can
realistically win, and we were not in the running for a single one of them.

WHAT MAKES THESE PAGES DIFFERENT
--------------------------------
Three things, and all three are required. A real URL alone would just be a
thin page at a nicer address.

1. Server-rendered. The products are in the HTML. No JavaScript needed to see
   a single one.
2. Its own title, description and self-referencing canonical.
3. Original writing. Each department carries buying guidance specific to what
   is actually sold in it -- advice that holds whether or not the reader buys
   anything through us -- plus the real discount arithmetic from our own data.

That third one is the part that matters. Google's spam policy demotes
affiliate pages that are merchant data with nothing added, so a hub that is
only a grid of feed cards would be the same problem at a new URL.

A DEPARTMENT WITH TWO PRODUCTS DOES NOT GET A PAGE
--------------------------------------------------
MIN_ITEMS exists because the failure mode here is obvious: build fourteen
hubs, four of which hold one or two products, and we have manufactured
exactly the thin pages this work is meant to escape. Those departments stay
reachable through the categories page and the search; they do not get an
indexable page of their own until there is a department behind the word.

USAGE
    python3 scripts/build-department-hubs.py
"""
from __future__ import annotations

import html
import io
import collections
import json
import pathlib
import re
import statistics
import sys
from datetime import datetime, timezone



# ---- per-file cache stamps -------------------------------------------------
# WHY THIS REPLACED A SHARED ASSET_V, 30 Dec:
#
# This file used to carry one constant, ASSET_V, and stamp EVERY asset on the
# page with it: ebf-card.js, ebf-card.css, keep-fresh.js, the lot. One number
# cannot describe several files. Change one of them and the shared stamp is
# either wrong for that file or wrong for all the others.
#
# What it cost: MJ shipped a coupon-chip fix twice and saw neither, because
# the page kept asking for ?v=c49eff18 while the file behind that URL had
# changed underneath it. His browser had every right to serve the copy it
# already had -- we had told it nothing was new. "There isn't even a coupon
# to copy over there. The whole effect is gone."
#
# A stamp is a promise that the content behind the URL is this content. Only
# the file's own hash can make that promise, so each asset now carries its own.
import pathlib as _pl, sys as _sys  # noqa: E402
_sys.path.insert(0, str(_pl.Path(__file__).resolve().parent))
import asset_stamp  # noqa: E402


def _v(rel):
    """`v=<hash>` for one asset, read from the file as it stands now."""
    return "v=" + asset_stamp.stamp_of(rel)
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from site_config import ORIGIN  # noqa: E402
import subscribe_block  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import page_shell  # noqa: E402

# The shelves of each department, and what is behind each one. Read rather
# than recomputed, so the hub pages and the shelf pages can never disagree
# about what a department contains.
from urllib.parse import quote as _q


def quote(t):
    return _q(str(t), safe="")


def _load_shelves():
    root = pathlib.Path(__file__).resolve().parent.parent
    try:
        tree = json.loads((root / "data" / "category-tree.json").read_text())
    except OSError:
        return {}, {}
    depts = tree.get("departments", tree) if isinstance(tree, dict) else tree
    shelves = {}
    for d in depts:
        if d.get("hidden"):
            continue
        shelves[d["slug"]] = [x["name"] for x in d.get("subcategories", [])]
    try:
        fill = json.loads((root / "data" / "category-fillers.json").read_text())
        fillers = fill.get("categories", {})
    except OSError:
        fillers = {}
    return shelves, fillers


SHELVES, FILLERS = _load_shelves()

CATALOG = ROOT / "data" / "catalog.json"
# Product type -> department/subcategory, built by scripts/build-ptype-shelf.py.
# Before 27 Dec no product carried a subcategory at all, so a department page's
# cards could not be narrowed to a shelf and the subcategory tiles had to be
# links to other pages. This is what data-sub below is read from.
PTYPE_SHELF = ROOT / "data" / "ptype-shelf.json"
OUT = ROOT / "deals"
HISTORY = ROOT / "data" / "price-history.json"

# ---------------------------------------------------------------------------
# THE INDEXABILITY GATE
#
# Google refused /deals/books/, /deals/tools/ and /deals/seasonal/ outright --
# "Crawled - currently not indexed" -- while indexing other hubs. Those three
# had 82, 66 and 60 products and ZERO with a verifiable previous price. A deals
# page that can show no deal is, in Google's words, an affiliate page with "no
# original content or added value", and a site judged that way is held back as
# a whole: our hand-written dash cam guide was refused too.
#
# So a hub earns its place in the index. It does not get one by existing.
#
# A product counts as SUBSTANTIVE when it carries information the merchant feed
# does not already give every other affiliate:
#   * a verifiable previous price from the feed (a real discount), OR
#   * our own recorded price history -- 14+ days of observation, or any
#     product whose price we have actually seen change.
#
# Below the bar the page still exists and still serves shoppers. It simply
# carries noindex, and build-sitemap.py drops it automatically because that
# script reads each page's own robots meta. The two can never disagree.
#
# This reverses itself. Price history accrues every 3 hours, so a thin hub
# re-qualifies on its own once the data is there. Nobody has to remember.
# ---------------------------------------------------------------------------
MIN_ITEMS = 25          # judgement, not a Google number. Tune on results.
MIN_SUBSTANTIVE = 10    # likewise.
HISTORY_DAYS = 14

_HIST = None


def _history():
    """Product id -> record. Missing or unreadable file is not fatal: the gate
    then falls back to merchant discounts alone, which is the old behaviour."""
    global _HIST
    if _HIST is None:
        try:
            raw = json.loads(HISTORY.read_text(encoding="utf-8"))
            _HIST = raw.get("products", raw) if isinstance(raw, dict) else {}
        except Exception:
            _HIST = {}
    return _HIST


def _has_own_data(pid) -> bool:
    rec = _history().get(str(pid))
    if not rec:
        return False
    if len(rec.get("points") or []) >= 2:
        return True          # we have watched this price move
    try:
        first = datetime.fromisoformat(rec["first"]).date()
        return (datetime.now(timezone.utc).date() - first).days >= HISTORY_DAYS
    except Exception:
        return False
SITE = ORIGIN

# Below this, a "department" is a handful of products and an indexable page
# for it would be a thin page with a nicer URL. See the note above.
MIN_ITEMS = 20
# MJ, 23 Dec: "every subcategory holds the 100 BEST deals in it, ranked".
#
# This was 48, and measured on 24 Dec that was cutting half the site short:
# of 418 subcategories (Amazon and the other 27 stores combined), 29 hold
# 100 or more and another 179 hold 50 to 99. So 208 shelves -- almost
# exactly half -- had deals that no shopper could reach.
#
# It is NOT 100 everywhere, and it cannot be: only 7% of subcategories have
# 100 products to show. The cap is a ceiling, not a target. What fixes the
# rest is stock, not code -- see claude/STOCK-GAPS-what-we-dont-sell.md.
MAX_CARDS = 100
PICK_RESERVE = 6  # minimum curated eBay/Amazon picks guaranteed to show,
                  # even in a department crowded with real discounts

# the one list lives in scripts/unfit.py; four copies had drifted
from unfit import is_unfit  # noqa: E402
# ---------------------------------------------------------------------------
# The editorial. One entry per department.
#
# Rules for everything written here, same as the buying guides:
#   - no invented statistics; the numbers on the page come from the catalogue
#   - no claim that depends on a price, because prices move
#   - advice that is true whether or not the reader buys through us
#
# It is written per department rather than generated from a pattern on
# purpose. A template filled with the category name is the kind of text
# Google's scaled-content-abuse policy is aimed at, and it would read like it.
# ---------------------------------------------------------------------------
DEPTS = {
    # Added 21 Dec 2026. These three departments hold 1,180 Amazon products
    # between them -- home-improvement 378, mens-grooming 382, outdoors 420 --
    # and had no entry here, so no hub page and no shelf pages were ever
    # built and a shopper could not reach a single one of them. MJ: "you
    # didn't even fill them up with Amazon products because you didn't even
    # make the subcategory for it." The shelves were already defined in
    # category_tree.py and already had stock; only the editorial was missing.
    "home-improvement": dict(
        name="Home Improvement",
        heading="Home improvement deals",
        lead="Fittings, flooring, paint and the parts of a house that are "
             "only interesting once something stops working.",
        body="""
<h2>What to check before you buy</h2>
<p>Most of this department is bought in a hurry, in the middle of a job, which
is exactly when a bad price looks like a good one.</p>
<p><strong>Paint</strong> is sold by the tin and used by the square metre, so
the price on the shelf tells you very little. What decides the real cost is
coverage and how many coats the colour needs &mdash; a cheap tin that wants
three coats over a dark wall is dearer than a good one that wants two. Check
the stated coverage per litre, and whether the figure assumes a primed
surface.</p>
<p><strong>Flooring</strong> is quoted per pack, not per room, and packs cover
different areas. Work out the area you need, add the offcut allowance the
manufacturer states, and compare on price per square metre. Nobody is doing
that arithmetic for you on the listing.</p>
<p><strong>Anything electrical or plumbed</strong> has a fitting standard
behind it, and the standard is not always in the title. A tap, a socket or a
light fitting that is cheap because it is the wrong standard for your house is
not cheap. If the listing does not say, assume it does not match.</p>
<p><strong>Heating and cooling</strong> units are advertised on the area they
can serve in ideal conditions. Rooms with large windows, poor insulation or a
sunny aspect need more than the label suggests.</p>
""",
        guides=[],
    ),
    "mens-grooming": dict(
        name="Men's Grooming",
        heading="Men's grooming deals",
        lead="Shavers, razors, beard kit and skincare &mdash; where the "
             "running cost usually matters more than the sticker price.",
        body="""
<h2>What to check before you buy</h2>
<p>Grooming is the department where the cheap thing is most often the
expensive one, because so much of it is sold on a consumable.</p>
<p><strong>Razors</strong> are the clearest case. The handle is frequently
sold at or below cost and the blades carry the margin, so the only number
worth comparing is the price per cartridge over a year. A discounted handle
locked to an expensive blade is not a saving.</p>
<p><strong>Electric shavers and trimmers</strong> depend on whether the head
is replaceable and what a replacement costs. A sealed unit is a disposable
one however good the motor is. Check too whether it can be used wet, if that
is how you shave &mdash; it is not a given at any price.</p>
<p><strong>Beard oils and balms</strong> are sold in bottles of wildly
different sizes at similar-looking prices. Compare per millilitre.</p>
<p><strong>Cologne</strong> comes in concentrations that are not
interchangeable: eau de toilette and eau de parfum differ in how much
fragrance oil they carry, and therefore in how long they last. The bottle
size and the concentration together decide what you are paying for, and
discounts in this category are often on the lighter one.</p>
""",
        guides=[],
    ),
    "outdoors": dict(
        name="Outdoors",
        heading="Outdoors deals",
        lead="Camping, fishing, coolers, optics and boots &mdash; kit that "
             "gets judged a long way from anywhere it can be replaced.",
        body="""
<h2>What to check before you buy</h2>
<p>Outdoor gear is the one department where a failure is genuinely
inconvenient, so it is worth reading past the headline figure.</p>
<p><strong>Sleeping bags</strong> carry temperature ratings, and the ratings
mean different things. A comfort rating and a limit or survival rating can sit
twenty degrees apart on the same bag. Buy on the comfort figure unless you
know exactly what you are doing.</p>
<p><strong>Coolers</strong> are advertised on ice retention measured in a
sealed laboratory test, pre-chilled, opened never. Real retention is a
fraction of it. What is worth comparing is the wall thickness, the gasket and
the latch, which are the parts that actually do the work.</p>
<p><strong>Waterproof clothing and boots</strong> separate into waterproof and
water-resistant, and the second word is doing a lot of quiet work. If a
listing gives no rating at all, treat it as showerproof.</p>
<p><strong>Optics</strong> are sold on magnification, which is the least
useful number on the box. Objective lens diameter decides how much light
reaches your eye, and above about ten times magnification a tripod stops being
optional.</p>
""",
        guides=[],
    ),
    "electronics": dict(
        name="Electronics",
        heading="Electronics deals",
        lead="Portable power, projectors, cameras and the sort of kit where "
             "the spec sheet is doing most of the arguing.",
        body="""
<h2>What to check before you buy</h2>
<p>Most of what passes through this department is sold on one big number, and
it is usually the wrong number to care about.</p>
<p><strong>Portable power stations</strong> are advertised on capacity &mdash;
watt-hours, the size of the tank. What decides whether the thing is any use to
you is the <em>output</em> in watts, which is the size of the tap. A large
battery with a modest inverter will run a laptop for days and refuse to start
a kettle. Check the continuous output rating against the wattage of the thing
you actually want to plug in, and treat the surge figure as a bonus rather than
a promise.</p>
<p><strong>Projectors</strong> are advertised in lumens, and the word in front
of it matters more than the figure. ANSI lumens are measured to a standard.
"LED lumens" and plain "lumens" with no qualifier are not, and the gap between
a quoted number and an ANSI one is frequently three or four times. If a
projector does not quote ANSI, assume there is a reason.</p>
<p><strong>Anything refurbished</strong> is worth buying and worth reading
carefully, because the word is not regulated and every seller grades
differently. We wrote up what the grades actually mean in
<a href="/guides/what-refurbished-really-means">what &ldquo;refurbished&rdquo;
actually means</a>.</p>
""",
        guides=[("what-refurbished-really-means",
                 "What &ldquo;refurbished&rdquo; actually means"),
                ("spotting-a-fake-discount",
                 "How to tell a real discount from a fake one")],
    ),
    "beauty": dict(
        name="Beauty",
        heading="Beauty and fragrance deals",
        lead="Mostly fragrance, which is the category where the crossed-out "
             "price is least likely to mean anything.",
        body="""
<h2>Why the discounts here look so large</h2>
<p>Fragrance has the widest gap between list price and street price of
anything we track, and it is not an accident. A bottle carries a
manufacturer's suggested price that very few shops have ever charged, so
"70% off" is often a comparison against a number with no real customers
behind it. That does not make the price bad. It makes the percentage
meaningless on its own, so compare what you pay against what other shops
charge today rather than against the figure with a line through it.</p>
<h2>Three things worth knowing</h2>
<p><strong>Concentration changes everything.</strong> The same name is sold as
eau de cologne, eau de toilette, eau de parfum and parfum, in rising order of
oil content, price and how long it lasts. A cheap bottle of the wrong
concentration is not a bargain, it is a different product wearing the same
name.</p>
<p><strong>Size is where the real value hides.</strong> Work out the price per
millilitre before comparing two bottles. The large bottle is usually but not
always the better buy, and on discount it sometimes is not.</p>
<p><strong>Tester bottles are genuine.</strong> They are the same juice in
plainer packaging, often without a cap, sold cheaper because they were meant
for a counter. If the listing says tester, that is a discount on the box and
not on the contents.</p>
<p>The longer version is in
<a href="/guides/buying-fragrance-online">buying fragrance online without
getting burned</a>.</p>
""",
        guides=[("buying-fragrance-online",
                 "Buying fragrance online without getting burned"),
                ("spotting-a-fake-discount",
                 "How to tell a real discount from a fake one")],
    ),
    "health": dict(
        name="Health",
        heading="Health and wellbeing deals",
        lead="Supports, braces and supplements. The category where it is "
             "worth being slowest.",
        body="""
<h2>Read the sizing before the price</h2>
<p>Braces and supports are the most commonly returned thing in this
department, almost always for fit. Sizing is set per manufacturer and does not
follow clothing sizes, so a medium from one brand is a large from another.
Every reputable maker publishes a measurement chart &mdash; usually a
circumference taken at a specific point, not a shoe or waist size. Measure
first. A support that does not fit does nothing at all, however cheap it was.</p>
<h2>What a supplement label is and is not</h2>
<p>In the United States, dietary supplements are not reviewed for
effectiveness before they go on sale. A label may describe what a product is
intended to support, but that wording has not been evaluated the way a
medicine's claims are. That is a fact about the regulation, not a verdict on
any particular product.</p>
<p>What follows from it is practical: the claim on the box tells you less than
the ingredient panel does, so compare the actual quantity of the actual active
ingredient between two bottles rather than the words on the front.</p>
<div class="callout"><p style="margin:0"><strong>We are not a medical
source.</strong> Nothing here is health advice, and anything you are taking
for a diagnosed condition is a conversation for a pharmacist or a doctor who
knows your history &mdash; not for a deals site.</p></div>
""",
        guides=[("spotting-a-fake-discount",
                 "How to tell a real discount from a fake one")],
    ),
    "pets": dict(
        name="Pets",
        heading="Pet supply deals",
        lead="Parasite treatments, supplements and the practical business of "
             "keeping an animal well.",
        body="""
<h2>Compare the active ingredient, not the brand</h2>
<p>Most parasite treatments are sold under several names in several countries
with the same active compound inside. Reading the ingredient and its
concentration, rather than the brand on the box, is usually what turns up the
real price difference &mdash; and it is also how you avoid buying the same
thing twice under two names.</p>
<h2>Dose is by weight, and it is not a suggestion</h2>
<p>These products are dosed in bands by the animal's weight. A dog at the top
of one band and the bottom of the next is the most common place people get it
wrong, and splitting or combining doses to bridge a gap is how an animal gets
the wrong amount. Weigh the animal rather than estimating, and buy the band it
actually falls in.</p>
<h2>Where it ships from changes what you get</h2>
<p>Some of the better prices in this department come from pharmacies outside
your own country. That is legitimate and often much cheaper, but it has real
consequences worth knowing before you order: delivery is measured in weeks
rather than days, the packaging and leaflet may be in another language, and
whether a given product needs a prescription differs by country. None of that
is a reason to avoid it. All of it is a reason not to order a treatment you
need on Friday.</p>
<div class="callout"><p style="margin:0"><strong>Ask your vet first.</strong>
Anything medicated for an animal is a veterinary decision, especially for a
young, pregnant or already-unwell animal. We list prices; we are not a
veterinary source.</p></div>
""",
        guides=[("spotting-a-fake-discount",
                 "How to tell a real discount from a fake one")],
    ),
    "videogames": dict(
        name="Video games",
        heading="Video game deals",
        lead="Games, mostly pre-owned, where the condition and the format "
             "matter more than the title.",
        body="""
<h2>Pre-owned: what you are actually buying</h2>
<p>A used game is usually the disc, the case and nothing else. Manuals,
inserts, maps and cosmetic codes are routinely missing, and a one-use
download code that came in the box has almost certainly already been
used by somebody. If a listing does not say the code is included, assume
it is not.</p>
<h2>Disc or download is a decision, not a detail</h2>
<p>A disc can be lent, resold and played without an account. A download
cannot, but it cannot be scratched or lost either, and it does not need
the console that reads discs. Several current consoles are sold in versions
with no disc drive at all, so check which machine you own before buying
physical media for it.</p>
<h2>Region and platform</h2>
<p>Most modern console discs play anywhere, but the DLC, the account store
and the online service attached to them are region-linked, so a cheap import
can turn into an add-on you cannot buy. Platform exclusivity also outlives
the generation: a disc for one family of consoles will not work in another,
however similar the box art looks.</p>
""",
        guides=[("spotting-a-fake-discount",
                 "How to tell a real discount from a fake one")],
    ),
    "garden": dict(
        name="Garden",
        heading="Garden and growing deals",
        lead="Indoor growing kits, outdoor power and the things that quietly "
             "need buying again.",
        body="""
<h2>Check what it costs to keep using</h2>
<p>A good part of this department runs on the razor-and-blades model: the
device is priced attractively and the consumables are where the money is.
Indoor growing kits need seed pods, filters and sometimes nutrient
cartridges, and the kit that is cheapest today can be the expensive one by
next summer.</p>
<p>Before buying, find the refill price and work out roughly what a year
costs. Then check whether the kit takes refills from anyone other than its
own maker, because a closed system with no competition is a subscription with
a lid on it. This is the single most useful check in this department and
almost nobody does it.</p>
<h2>Battery platforms outlive the tool</h2>
<p>With cordless outdoor equipment, the battery standard matters more than the
tool attached to it. If you already own a battery, buying into the same
platform is usually cheaper even at a worse headline price, and a bare tool
with no battery is frequently the real bargain in a sale. Check whether the
price includes a battery and charger, because that is where the difference
between two near-identical listings normally lives.</p>
""",
        guides=[("spotting-a-fake-discount",
                 "How to tell a real discount from a fake one")],
    ),
    "auto": dict(
        name="Auto",
        heading="Car and dash cam deals",
        lead="Dash cams and in-car electronics, where the resolution on the "
             "box is the least interesting number.",
        body="""
<h2>Resolution is not the thing that reads a number plate</h2>
<p>Dash cams are sold on resolution, and it is close to the wrong
specification to shop on. What determines whether footage is usable in the
only moment that matters &mdash; reading a plate on a moving car, at night
&mdash; is the sensor and the bitrate, not the pixel count. A well-made 1080p
camera routinely out-reads a cheap 4K one, because the cheap one is
compressing hard to keep the file small.</p>
<h2>The capacitor question</h2>
<p>A dash cam lives on a windscreen, which in summer is one of the hottest
places in a car. Lithium batteries age badly in that heat and are the usual
reason a camera dies in its second year. Models built with a supercapacitor
instead cost a little more and survive it. If the listing does not say, it is
a battery.</p>
<h2>Parking mode needs wiring</h2>
<p>"Parking mode" means the camera keeps watching while the car is off, which
requires permanent power &mdash; either a hardwire kit into the fuse box or an
OBD adapter. The cigarette socket in most cars dies with the ignition. If
parking surveillance is the reason you are buying, budget for the kit as part
of the purchase rather than discovering it afterwards.</p>
<p>We go through the rest of it in
<a href="/guides/choosing-a-dash-cam">what actually matters in a dash
cam</a>.</p>
""",
        guides=[("choosing-a-dash-cam", "What actually matters in a dash cam"),
                ("spotting-a-fake-discount",
                 "How to tell a real discount from a fake one")],
    ),
    "computers": dict(
        name="Computers",
        heading="Computer and software deals",
        lead="Software licences and computing hardware, where the licence "
             "terms are the product.",
        body="""
<h2>Perpetual or subscription, and which you are being sold</h2>
<p>A perpetual licence is bought once and keeps working. A subscription stops
when you stop paying. Both are sold on the same shelf at discounts quoted the
same way, and a heavily discounted first year of a subscription is a different
kind of purchase from a one-off licence at the same price. Check which one it
is, and for a subscription check what the renewal costs rather than the
introductory figure.</p>
<h2>Which version, and how old</h2>
<p>Software discounts are frequently discounts on the previous major version,
which is entirely fine as long as you know. What is worth checking is whether
the version on sale still receives security updates, and whether it can open
files made by the current one. An old version you can use happily is a good
buy; an old version that cannot read what colleagues send you is not.</p>
<h2>One licence, how many machines</h2>
<p>Per-user, per-device, per-seat and household licences all exist, and the
difference does not show up in the headline price. If the plan is to install
it on a desktop and a laptop, confirm that the licence allows it before
buying rather than after.</p>
""",
        guides=[("what-refurbished-really-means",
                 "What &ldquo;refurbished&rdquo; actually means"),
                ("spotting-a-fake-discount",
                 "How to tell a real discount from a fake one")],
    ),
    "home": dict(
        name="Home",
        heading="Home and living deals",
        lead="Household goods, a fair amount of it from marketplace sellers "
             "rather than shops.",
        body="""
<h2>Marketplace listings need reading differently</h2>
<p>Some of this department comes from marketplaces, where you are buying from
an individual seller rather than from a shop. The prices can be genuinely much
lower and the goods are often exactly as described. What differs is everything
around the product: shipping measured in weeks, returns that mean posting
something back across the world at your own cost, and quality that varies
between sellers listing what looks like the same item.</p>
<p>So read the seller rather than only the listing, and treat the delivery
estimate as the optimistic case.</p>
<h2>A familiar brand name at an unfamiliar price</h2>
<p>If a well-known brand appears on a marketplace at a fraction of its usual
price, the likeliest explanation is that it is not that brand. We filter the
obvious cases out of this site on the way in, but the general rule is worth
carrying anywhere you shop: a logo is the easiest part of a product to copy,
and a price far below every other seller is information about the product
rather than about the shop.</p>
<h2>Measure the space</h2>
<p>The most common disappointment in homeware is not quality, it is
dimensions. Listing photos are styled to flatter scale and a product named
"large" is large relative to its own range. Check the measurements in
centimetres against the actual space before buying.</p>
""",
        guides=[("spotting-a-fake-discount",
                 "How to tell a real discount from a fake one")],
    ),
    "business-industrial": dict(
        name="Business & Industrial",
        heading="Business & industrial deals",
        lead="Warehouse, safety and commercial kitchen kit, and the two costs "
             "that are not on the price tag.",
        body="""
<h2>Freight is not shipping, and it is not free</h2>
<p>Shelving, pallet trucks, work benches and most commercial kitchen
equipment travel by freight, not by parcel carrier. Three things follow from
that, and none of them appear next to the price. Delivery can cost more than
a cheap item is worth. It arrives kerbside on a pallet, so somebody has to
get it off the lorry and through a door. And a liftgate, an indoor delivery
or a residential address are usually extra.</p>
<p>So read the shipping line before the price line. A &ldquo;$99&rdquo;
shelving bay with $180 of freight is a $279 shelving bay, and the identical
bay from a local supplier at $200 collected is the cheaper one.</p>
<h2>&ldquo;Commercial&rdquo; describes the duty, not just the quality</h2>
<p>Commercial kitchen equipment is built to run all day, which is why it is
worth buying &mdash; and it is also built for a commercial building. A
commercial fryer or griddle may want a 240V circuit, a gas connection a
plumber has to make, or an extraction hood the law requires. A commercial
dishwasher may need a water softener to survive.</p>
<p>None of that makes it a bad buy. It makes it a buy you check the socket
for first. If the listing does not state voltage, phase and connection type,
that is the question to ask the seller before bidding, not after.</p>
<h2>Safety gear has standards, and standards have numbers</h2>
<p>Safety equipment is the one category where a specification on the label is
worth more than any description. Eye protection should carry ANSI Z87.1 or
EN 166. Gloves rated for cuts carry an ANSI or EN 388 cut level, and
&ldquo;heavy duty&rdquo; is not a cut level. A hard hat has a manufacture date
stamped inside the shell and a service life measured in years from that date,
so a &ldquo;new old stock&rdquo; helmet can be expired in the box.</p>
<p>Unmarked gear at a third of the price is not the same product cheaper. It
is unrated gear, and the only time you find out is the time it matters.</p>
""",
        guides=[("spotting-a-fake-discount",
                 "How to tell a real discount from a fake one")],
    ),
    "collectibles-art": dict(
        name="Collectibles & Art",
        heading="Collectibles & art deals",
        lead="Cards, coins, figures and prints &mdash; and why the grade, not "
             "the item, is usually what you are paying for.",
        body="""
<h2>With cards, you are buying the grade</h2>
<p>A graded card and the same card ungraded are two different products at two
different prices. Grading means a company such as PSA, BGS or CGC has
examined it, assigned a number and sealed it in a tamper-evident holder, and
the number moves the price enormously &mdash; the gap between a 9 and a 10 on
the same card can be several multiples.</p>
<p>What a seller calls the condition is not a grade. &ldquo;Mint&rdquo;,
&ldquo;near mint&rdquo; and &ldquo;pack fresh&rdquo; in a title are opinions,
and centring, surface and corner wear that a photograph hides are exactly what
a grader looks for. Buying ungraded is fine if you are paying an ungraded
price. Paying near graded money for an ungraded card is the common way to lose
on this page.</p>
<h2>Sealed has to mean sealed by the maker</h2>
<p>Resealing is an established trade, not a rare scam, and a resealed box of
cards or a resealed collectible looks right in a photograph. The things that
give it away are physical: wrapper seams that do not match the factory
pattern, a box weight that is light against a known figure, shrink wrap that
is loose at the corners.</p>
<p>If you cannot inspect it, the protection is the seller &mdash; long
history, high feedback, returns accepted &mdash; and not the word
&ldquo;sealed&rdquo; in the title.</p>
<h2>Coins split into two completely different purchases</h2>
<p>A bullion coin is a lump of metal in a recognisable shape, and its value is
the metal. Compare it to the current spot price for the weight and purity, and
treat anything far below spot as a warning rather than a bargain, because
nobody sells metal below metal. A numismatic coin is valued for its date,
mint, rarity and condition instead, and there the grade matters as much as it
does with cards.</p>
<p>Both are counterfeited, and the fakes are good. Weight and dimensions are
the cheap first check, because a convincing fake is usually the wrong density.
For anything expensive, buy it already certified by a grading service or buy
it from a dealer who will take it back.</p>
<h2>&ldquo;Limited edition&rdquo; without a number is marketing</h2>
<p>A real limited edition states the size of the edition &mdash; 1 of 500,
and ideally numbered on the piece. &ldquo;Limited edition&rdquo; on its own
means the maker stopped making it at some point, which is true of almost
everything.</p>
<p>The same caution applies to the word <em>print</em>, which covers a poster
run off by the thousand and a signed lithograph from a numbered edition. The
difference is in the edition size, the signature and the paper, so a listing
that mentions none of them is selling you the cheaper one.</p>
""",
        guides=[("spotting-a-fake-discount",
                 "How to tell a real discount from a fake one")],
    ),
    "tools": dict(
        name="Tools",
        heading="Tool deals",
        lead="Cordless tools, hand tools and the one number that decides "
             "whether a cheap tool was cheap.",
        body="""
<h2>You are not buying a tool, you are joining a battery platform</h2>
<p>A cordless tool&rsquo;s price has almost nothing to do with the tool. A
&ldquo;bare tool&rdquo; or &ldquo;tool only&rdquo; listing has no battery and
no charger in the box, and it is usually half the price of the same tool in a
kit. That is a genuine bargain if you already own batteries from that brand,
and a trap if you do not, because the battery and charger will cost more than
the saving.</p>
<p>So the first question is which platform, not which tool. Once you own two
Milwaukee M18 batteries, every M18 bare tool is cheap forever. The same is
true of DeWalt 20V MAX, Makita LXT and Ryobi ONE+. Mixing platforms means
buying the expensive part twice.</p>
<h2>&ldquo;For DeWalt&rdquo; is not DeWalt</h2>
<p>A lot of listings read like a brand name and are not one. &ldquo;Impact
wrench for DeWalt 20V battery&rdquo; is a third-party tool that accepts a
DeWalt battery; it carries none of DeWalt&rsquo;s warranty and none of its
quality control. Those are filtered out of this page on purpose. If a famous
brand appears at a third of the usual price, read the title again for the
word <em>for</em>.</p>
<h2>Brushless is worth paying for, torque figures are not</h2>
<p>A brushless motor has no carbon brushes to wear out, runs cooler and gets
noticeably more work out of the same battery. It is one of the few
specifications where the marketing and the engineering agree.</p>
<p>Torque is the opposite. Nobody measures it the same way, newton-metres get
quoted as peak figures nothing sustains, and an unbranded &ldquo;1800Nm&rdquo;
impact wrench will not out-pull a Milwaukee rated at half that. Compare torque
between tools of the same brand and ignore it across brands.</p>
""",
        guides=[("spotting-a-fake-discount",
                 "How to tell a real discount from a fake one")],
    ),
    "shoes": dict(
        name="Shoes",
        heading="Shoe deals",
        lead="Trainers, boots and the reason the discounted sizes are the "
             "ones left.",
        body="""
<h2>The discount is usually a size, not a sale</h2>
<p>When a shoe is heavily reduced in one or two sizes only, that is the end of
a run rather than a promotion. The common sizes sold at full price and what
remains is the tail. That is not a reason to avoid it &mdash; it is a reason to
check the size before you get attached to the price.</p>
<h2>Brands do not share a size</h2>
<p>Shoe sizing follows the <em>last</em>, the shape the shoe is built around,
and every maker uses their own. A 10 in one brand is a comfortable 10 and in
another is tight across the toes. Nike tends to run narrow, New Balance offers
genuine width fittings, and a brand you have never worn is a guess however
carefully you read the chart. Where a listing has reviews, the people saying
&ldquo;order half a size up&rdquo; are the most useful thing on the page.</p>
<h2>Check the returns before the price</h2>
<p>With shoes the return policy is part of the purchase, because the odds of
the first pair fitting are not high. A slightly dearer listing that takes
returns is cheaper than a bargain you cannot send back.</p>
<h2>Last season&rsquo;s colour is this season&rsquo;s shoe</h2>
<p>The deepest discounts on good shoes are almost always a colourway being
cleared, not an older or lesser model. The sole, the upper and the fit are
identical. You are being paid to not mind the colour.</p>
""",
        guides=[("spotting-a-fake-discount",
                 "How to tell a real discount from a fake one")],
    ),
    "appliances": dict(
        name="Appliances",
        heading="Appliance deals",
        lead="Kitchen and laundry machines, where the sticker price is the "
             "smallest number involved.",
        body="""
<h2>The price on the machine is not the price of the machine</h2>
<p>For anything large, delivery, installation, taking the old one away and
sometimes a new hose or vent are all separate, and together they routinely add
more than the discount. Work out the total before comparing two listings, and
check whether &ldquo;free delivery&rdquo; means to your kitchen or to the
kerb.</p>
<h2>Measure the doorway, not the gap</h2>
<p>The alcove is the measurement everyone takes and the doorway is the one
that stops the delivery. Measure the narrowest point on the route in, including
the turn at the top of the stairs, and compare it with the crated depth rather
than the machine&rsquo;s own.</p>
<h2>Running cost outlives the saving</h2>
<p>A fridge or washing machine runs for ten years or more, and the gap between
an efficient one and a thirsty one over that time is usually larger than
anything you saved at the till. The energy label is the only specification on
the box that keeps costing you money after the purchase.</p>
<h2>Small appliances: find the consumable first</h2>
<p>Coffee machines, vacuum cleaners and air purifiers are frequently priced
attractively because the pods, bags and filters are where the money is. Look up
what a year of refills costs before deciding the machine is a bargain.</p>
""",
        guides=[("what-refurbished-really-means",
                 "What &ldquo;refurbished&rdquo; actually means")],
    ),
    "fashion": dict(
        name="Fashion",
        heading="Clothing deals",
        lead="Jackets, coats and everyday clothing, where the fabric tells "
             "you more than the label.",
        body="""
<h2>Read the fabric before the brand</h2>
<p>The composition label decides how a garment wears, and it is the one piece
of information no amount of marketing can soften. Wool holds its shape and
warms when damp; acrylic pills at the cuffs within a season. A high-street coat
in a wool blend will usually outlast a designer one in polyester, whatever the
original prices suggested.</p>
<h2>Outerwear: the rating matters more than the look</h2>
<p>A waterproof jacket quotes a figure in millimetres for how much water
pressure the fabric resists, and a breathability figure for how much moisture
it lets back out. Anything described as &ldquo;water resistant&rdquo; with no
number will wet through in sustained rain. For a coat meant for standing about
in winter, fill power is the equivalent number for down.</p>
<h2>Sizing is set by the market, not the tape</h2>
<p>Clothing sized for one country does not transfer. The same nominal size can
differ by two inches across the chest between a US and a European maker, and
imported listings are frequently sized to their own market without saying so.
Where a listing gives actual garment measurements, use those and ignore the
letter.</p>
""",
        guides=[("spotting-a-fake-discount",
                 "How to tell a real discount from a fake one")],
    ),
    "sports": dict(
        name="Sports",
        heading="Sports and fitness deals",
        lead="Home gym kit, bikes and the equipment whose real cost is the "
             "floor it stands on.",
        body="""
<h2>Weight is priced by the pound, so shipping decides the deal</h2>
<p>Dumbbells, plates and kettlebells are close to a commodity: the iron costs
what iron costs. The price per pound, delivered, is the only comparison worth
making, and a listing with free delivery on sixty pounds of steel is often
cheaper than a lower sticker price that adds freight at checkout.</p>
<h2>Adjustable sets save space and cost more per pound</h2>
<p>A single adjustable dumbbell replaces a rack and takes a fraction of the
room, and you pay for that in both money and mechanism &mdash; more moving
parts, more to go wrong, and a limit on how roughly it can be dropped. Fixed
weights are cheaper, tougher and need somewhere to live.</p>
<h2>Check the frame rating, not the advertised weight</h2>
<p>Benches, racks and treadmills quote a maximum user weight that is the
number to read, because it is usually tested with the load centred and still.
For anything you will press or run on, leave real headroom rather than buying
to the limit.</p>
<h2>Bikes arrive in a box</h2>
<p>Almost every bike shipped to a home needs the bars, pedals, saddle and front
wheel fitted and the brakes and gears adjusted. Factor in a shop&rsquo;s build
fee if that is not something you want to learn on your own brakes.</p>
""",
        guides=[("spotting-a-fake-discount",
                 "How to tell a real discount from a fake one")],
    ),
    "toys": dict(
        name="Toys",
        heading="Toy deals",
        lead="Games, building sets and figures, where the thing to check is "
             "whether the box is complete.",
        body="""
<h2>Retired sets are not discounted, they are collectable</h2>
<p>With building sets and collectable figures, a line that has gone out of
production stops following normal retail logic and starts following supply.
A set that cost sixty pounds new can ask twice that a year after it is
retired, and that is not a seller being opportunistic &mdash; it is the market.
If a current set looks cheap, it is a deal. If a retired one does, read the
listing twice for the words <em>used</em>, <em>incomplete</em> or
<em>no box</em>.</p>
<h2>Complete, boxed, and sealed are three different things</h2>
<p>&ldquo;Complete&rdquo; means all the pieces are there. &ldquo;Boxed&rdquo;
means the box came too, in some condition. &ldquo;Sealed&rdquo; means it has
never been opened, and for anything collectable that is most of the value. A
listing that says one of the three is not quietly claiming the others.</p>
<h2>The age on the box is about small parts, not difficulty</h2>
<p>Age ratings on toys are largely a choking-hazard judgement rather than a
statement about how hard something is. A set marked 8+ may be well within a
capable six-year-old&rsquo;s reach; the rating is telling you about the pieces
on the floor, not the instructions.</p>
""",
        guides=[("spotting-a-fake-discount",
                 "How to tell a real discount from a fake one")],
    ),
    "travel": dict(
        name="Travel",
        heading="Luggage and travel deals",
        lead="Cases, backpacks and the measurement that decides whether you "
             "pay at the gate.",
        body="""
<h2>Cabin size is set by the airline, not the case</h2>
<p>&ldquo;Cabin approved&rdquo; on a suitcase means approved by somebody, and
the airlines do not agree with each other. The figure to check is the external
dimension <em>including wheels and handles</em>, because that is what the
sizer at the gate measures. A case sold as carry-on can be two centimetres too
deep for a budget airline and fine everywhere else.</p>
<h2>Weight you carry is weight you cannot pack</h2>
<p>Hold allowances are total, so every extra pound of empty case is a pound of
clothes left at home. The gap between a light case and a heavy one of the same
size is frequently four or five pounds &mdash; a third of a budget airline&rsquo;s
cabin allowance, spent on the case itself.</p>
<h2>Hard or soft, and the thing nobody mentions</h2>
<p>Polycarbonate survives being thrown; aluminium dents and keeps going;
fabric has outside pockets and squeezes into an overhead bin that a hard shell
will not. The part that actually fails first on all of them is the wheels, and
a case with sealed single wheels will usually outlast one with cheap spinners,
whatever the shell is made of.</p>
""",
        guides=[("spotting-a-fake-discount",
                 "How to tell a real discount from a fake one")],
    ),
    "power": dict(
        name="Power",
        heading="Portable power deals",
        lead="Power stations, solar panels and batteries, where the big "
             "number is the wrong one.",
        body="""
<h2>Watt-hours is the tank, watts is the tap</h2>
<p>A power station is advertised on capacity in watt-hours, and what decides
whether it is any use to you is the continuous output in watts. A large battery
with a modest inverter will charge a laptop for days and refuse to start a
kettle. Find the wattage of the thing you actually want to plug in, check it
against the <em>continuous</em> rating, and treat the surge figure as a bonus
rather than a promise.</p>
<h2>LiFePO4 lasts years longer than the alternative</h2>
<p>Two chemistries are sold side by side at similar prices. Lithium iron
phosphate, written LiFePO4 or LFP, typically survives three thousand charge
cycles or more. Standard lithium-ion manages a few hundred. For something you
charge weekly that is the difference between a decade and two years, and it is
often the only meaningful difference between two units.</p>
<h2>Solar panels are rated in laboratory sunshine</h2>
<p>A 200W panel produces 200W pointed straight at summer noon with no haze.
Real output across a real day is commonly half that, so sizing a setup from
the sticker figure leaves people wondering why it never fills up. Also check
the connector matches the station: a mismatch means an adapter nobody mentioned.</p>
""",
        guides=[("what-refurbished-really-means",
                 "What &ldquo;refurbished&rdquo; actually means")],
    ),
    "office-school": dict(
        name="Office & school",
        heading="Office and school deals",
        lead="Printers, chairs and desks, where the purchase price is the "
             "beginning of the cost.",
        body="""
<h2>Printers are sold at a loss and paid for in ink</h2>
<p>This is the clearest example in retail of a cheap device with an expensive
appetite. A printer at a startling price is frequently the one with the
smallest, dearest cartridges, and a year of ink can cost more than the machine.
Before buying, find the page yield of the cartridges and the price of a set,
and work out the cost per page. Tank-based printers cost more up front and
less per page by a wide margin.</p>
<h2>A chair is bought for the eighth hour, not the first</h2>
<p>Every office chair is comfortable for ten minutes. The things that matter
late in the day are adjustable lumbar support, a seat whose depth can be
changed, and armrests that move. A chair with a fixed back and fixed arms at a
third of the price is not a bargain if it is the reason you stop working at
four.</p>
<h2>Check the gas lift rating on anything cheap</h2>
<p>The single most common failure in a budget chair is the gas cylinder, which
sinks slowly and cannot be adjusted back up. A chair quoting a class 3 or class
4 cylinder is telling you it was built to last; one that says nothing usually
is not.</p>
""",
        guides=[("spotting-a-fake-discount",
                 "How to tell a real discount from a fake one")],
    ),
    "gift-cards": dict(
        name="Gift cards",
        heading="Gift card deals",
        lead="Store cards, restaurant cards and the open-loop Visa and "
             "Mastercard cards, where the fee and the fine print matter more "
             "than the face value.",
        body="""
<h2>Open-loop and closed-loop are not the same product</h2>
<p>A <strong>closed-loop</strong> card is a store card: Home Depot, Barnes &amp;
Noble, Domino's. It usually costs exactly its face value with no fee, and it is
only spendable at that one chain.</p>
<p>An <strong>open-loop</strong> card carries a Visa or Mastercard logo and is
spendable almost anywhere, which is why it nearly always carries a purchase fee
&mdash; commonly a few dollars on top of the amount loaded. You are paying that
fee for flexibility. If you know where the person shops, the store card gives
them more money to spend.</p>
<h2>The five-year rule protects the money, not the plastic</h2>
<p>Under the federal Credit CARD Act of 2009, the funds on a gift card cannot
expire for at least five years from the date the card was issued, or five years
from when money was last loaded onto it, whichever is later.</p>
<p>Note what that covers. It is the <em>funds</em> that are protected, not the
card itself. A card can carry a printed expiry date that passes while the money
behind it is still perfectly valid &mdash; and in that case the issuer is not
allowed to charge you for a replacement card or for refunding the balance.
Several states give stronger protection than the federal floor, so a card bought
in one state may outlast an identical card bought in another.</p>
<h2>Inactivity fees are legal, but tightly limited</h2>
<p>A dormancy or inactivity fee can only be charged once the card has gone
unused for a full year, no more than one such fee per month, and only where the
fee was clearly disclosed before you bought. A card quietly losing value in a
drawer within the first twelve months is not something the law permits.</p>
<h2>Check where it actually works before you buy</h2>
<p>Plenty of cards are in-store only, or online only, and the restriction is
rarely in the headline. The same is true of franchised chains, where one branch
may not honour a card sold by another. A thirty-second look at the terms is the
difference between a present and an argument.</p>
<h2>Nobody legitimate is ever paid in gift cards</h2>
<p>No tax authority, utility, court, police force, bank or employer takes
payment in gift cards. Not one, ever, under any circumstances. If anyone asks
you to buy cards and read them the numbers &mdash; however urgent, however
official, whoever they say they are &mdash; it is a scam, without exception.
Keep the receipt and the card number for anything you do buy: a card's balance
can usually be recovered if it is lost, and almost never if you have neither.</p>
""",
        guides=[("spotting-a-fake-discount",
                 "How to tell a real discount from a fake one")],
    ),
    "books": dict(
        name="Books",
        heading="Book deals",
        lead="Hardbacks, cookbooks and the editions where condition is the "
             "whole price.",
        body="""
<h2>The edition decides the price far more than the title</h2>
<p>A first printing, a book-club edition and a later paperback of the same book
can differ tenfold in price and be word-for-word identical to read. If you want
to read it, the cheapest readable copy is the right answer. If you want to own
it, the number line on the copyright page and the dust jacket matter more than
anything in the description.</p>
<h2>&ldquo;Good&rdquo; is a defined grade, not an opinion</h2>
<p>Used-book grading is more standardised than most people expect. <em>Very
good</em> means minor wear and no markings. <em>Good</em> means it has
obviously been read and may have a name inside. <em>Acceptable</em> means it
holds together. Those words are doing real work, and a seller who uses them
precisely is usually accurate about the rest.</p>
<h2>Textbooks: check the ISBN, not the title</h2>
<p>Textbook editions change the page numbering and the problem sets, so the
previous edition at a tenth of the price is only a bargain if nobody is
setting homework from it. The ISBN is the only reliable way to be sure two
copies are the same book.</p>
""",
        guides=[("spotting-a-fake-discount",
                 "How to tell a real discount from a fake one")],
    ),
    "food": dict(
        name="Food & drink",
        heading="Food and drink deals",
        lead="Coffee, tea and pantry items, where the price per ounce is the "
             "only honest comparison.",
        body="""
<h2>Work out the price per ounce, every time</h2>
<p>Pack sizes in food are chosen to make comparison hard. A larger box is not
reliably cheaper per unit, and the multipack is sometimes dearer than the
singles. The arithmetic takes ten seconds and is the only way to know which
listing is actually cheaper.</p>
<h2>Check the date before the discount</h2>
<p>The deepest discounts on food are usually short-dated stock, which is
perfectly good value if you will get through it and waste if you will not. A
case of something with eight weeks left is a bargain for a family and a
mistake for one person. Listings that do not state a date are worth asking
about.</p>
<h2>Coffee: roast date beats best-before</h2>
<p>Coffee does not spoil, it goes flat, and it does most of that in the first
month after roasting. A bag with a roast date on it is from somebody who cares
about that; a bag with only a best-before a year out has probably been sitting
a while. Whole beans keep their flavour far longer than ground.</p>
""",
        guides=[("spotting-a-fake-discount",
                 "How to tell a real discount from a fake one")],
    ),
    "everyday": dict(
        name="Everyday",
        heading="Household and everyday deals",
        lead="Cleaning, storage and the dull things that are worth buying "
             "properly once.",
        body="""
<h2>Concentrate is cheaper than water</h2>
<p>Most cleaning products are mainly water, and you are paying to ship it. A
concentrate that makes five bottles is nearly always better value than five
bottles, and it is less to store. The comparison to make is cost per made-up
litre, not cost per container.</p>
<h2>Buy storage to the shelf, not to the thing</h2>
<p>Storage boxes are sold on capacity and fail on dimensions. Measure the
shelf, the cupboard or the space under the bed first, including the lip at the
front, and work backwards. A box that holds more and does not fit holds
nothing.</p>
<h2>The things worth paying up for are the ones you hold</h2>
<p>For most household goods the cheap version is fine. The exceptions are the
ones where you feel the difference every time: a decent mop head, a kettle that
does not drip, scissors that cut. Those get used daily for years, and the gap
between adequate and good is a few pounds spread across a very long time.</p>
""",
        guides=[("spotting-a-fake-discount",
                 "How to tell a real discount from a fake one")],
    ),
    "baby": dict(
        name="Baby",
        heading="Baby and nursery deals",
        lead="Strollers, car seats and monitors, with the one category where "
             "a bargain is the wrong goal.",
        body="""
<h2>Car seats are the exception to everything else on this site</h2>
<p>Buy a car seat new, from a seller you can identify, and check the expiry
date moulded into the shell. A seat that has been in a collision can look
perfect and no longer work, and there is no way to tell by looking. Seats also
expire &mdash; the plastic degrades &mdash; which is why the date is stamped on
them. This is the one thing where we would rather you ignored a discount.</p>
<h2>Strollers: measure the boot, folded</h2>
<p>The folded dimensions are the specification that decides whether a stroller
works for your life, and they are the one buried furthest down the listing.
Measure the car boot, and if you use public transport, think about the weight
you will be lifting one-handed with a baby in the other arm.</p>
<h2>Monitors: the picture is not the point</h2>
<p>What goes wrong with baby monitors is range and interference, not
resolution. A unit on its own dedicated frequency is more reliable through
walls than one sharing household wi-fi, and for anything that connects to an
app, check what happens when the internet drops &mdash; some keep working
locally and some simply stop.</p>
""",
        guides=[("spotting-a-fake-discount",
                 "How to tell a real discount from a fake one")],
    ),
    "jewelry-watches": dict(
        name="Jewelry & watches",
        heading="Jewelry and watch deals",
        lead="Watches and jewellery, where the hallmark and the movement "
             "are the specification.",
        body="""
<h2>Movement first: quartz, automatic or solar</h2>
<p>A quartz watch keeps better time than almost any mechanical one, costs less
and needs a battery every few years. An automatic winds itself from your wrist,
will drift several seconds a day, and can be serviced forever. Solar-charged
quartz splits the difference and needs nothing. None is better than the others
&mdash; but they are different purchases, and the price gap between a quartz
and an automatic of the same brand is mostly this and not quality.</p>
<h2>Gold is described by law, so read the words exactly</h2>
<p>&ldquo;14k gold&rdquo; is solid gold alloy. &ldquo;Gold filled&rdquo; is a
thick bonded layer that lasts years. &ldquo;Gold plated&rdquo; is microns thick
and wears through. &ldquo;Gold tone&rdquo; contains no gold at all. Those terms
are regulated and sellers use them carefully; the difference between the first
and the last is a factor of fifty in value.</p>
<h2>Water resistance is not a depth rating</h2>
<p>&ldquo;30m water resistant&rdquo; does not mean you can swim thirty metres
down &mdash; it is a static pressure test, and that rating means splashes only.
50m survives a shower, 100m is fine for swimming, and 200m is where diving
starts. The number is far more conservative than it sounds.</p>
""",
        guides=[("spotting-a-fake-discount",
                 "How to tell a real discount from a fake one")],
    ),
    "mattresses": dict(
        name="Mattresses & bedding",
        heading="Mattress and bedding deals",
        lead="Mattresses, pillows and sheets, where the trial period is "
             "worth more than the discount.",
        body="""
<h2>The trial period is the specification that matters</h2>
<p>Nobody can tell whether a mattress suits them in a showroom, and firmness
ratings are not comparable between makers &mdash; one company&rsquo;s medium is
another&rsquo;s firm. A mattress with a hundred-night trial and free returns is
worth more than a firmer discount with no way out, because the only real test
takes a fortnight of sleeping on it.</p>
<h2>Density tells you how long foam lasts</h2>
<p>Memory foam is sold on thickness and ages according to density, measured in
pounds per cubic foot. Below about three pounds, foam softens and develops a
dip within a couple of years however thick it started. Density is frequently
left out of the listing, and its absence is itself informative.</p>
<h2>Sheets: thread count stopped meaning anything</h2>
<p>Thread count was a useful measure until manufacturers began counting
multi-ply threads several times over, which is how 1,000-count sheets made of
thin yarn exist. Long-staple cotton &mdash; Egyptian, Supima or just
&ldquo;long staple&rdquo; &mdash; is the thing that makes sheets feel good and
survive washing. A 300-count long-staple sheet beats an 800-count one made of
short fibres.</p>
""",
        guides=[("spotting-a-fake-discount",
                 "How to tell a real discount from a fake one")],
    ),
    "seasonal": dict(
        name="Seasonal",
        heading="Christmas and seasonal deals",
        lead="Decorations and lights, where the timing of the purchase is "
             "half the saving.",
        body="""
<h2>Seasonal goods have two prices, and neither is in season</h2>
<p>Decorations are dearest in the fortnight everyone wants them and cheapest in
the week after. If you can buy a year ahead, that is where the real discount
lives &mdash; frequently seventy per cent, for storing a box in the loft. The
pre-season discounts are real but modest.</p>
<h2>Lights: look for the rating, not the count</h2>
<p>String lights are advertised on how many bulbs they have. What decides
whether they survive a winter outdoors is the IP rating: IP44 handles rain,
IP65 handles being hosed. A set with no rating is an indoor set, whatever the
picture shows it draped over.</p>
<h2>Check what connects to what</h2>
<p>Lights sold as connectable usually connect only to others from the same
range, and the maximum number of sets you may chain together is a real
electrical limit rather than a suggestion. Exceeding it is the standard way to
make a whole run fail halfway through December.</p>
""",
        guides=[("spotting-a-fake-discount",
                 "How to tell a real discount from a fake one")],
    ),
    "music": dict(
        name="Music",
        heading="Musical instrument and audio deals",
        lead="Guitars, keyboards and headphones, where what is missing from "
             "the box is the real cost.",
        body="""
<h2>The instrument is rarely the whole purchase</h2>
<p>An electric guitar needs an amplifier and a cable; a keyboard with
&ldquo;88 keys&rdquo; frequently arrives without a stand, a sustain pedal or a
power supply; a microphone needs an interface before a computer will hear it.
None of this is a trick &mdash; it is how the trade packages things &mdash; but
it means a cheap instrument can cost half again before it makes a sound.</p>
<h2>Weighted keys and velocity sensitivity are different things</h2>
<p>A keyboard that responds to how hard you hit it is velocity sensitive, and
almost all of them are. One whose keys have real weight and resistance is
hammer-action or weighted, and that is the expensive part. For anyone learning
piano properly, weighted keys are the specification worth paying for; for
everything else they are optional heft.</p>
<h2>Headphones: open or closed decides where you can use them</h2>
<p>Closed-back headphones keep sound in, which is what you want on a train or
when recording. Open-back sound more spacious and leak in both directions, so
they are for a quiet room alone. Impedance matters too: high-impedance studio
headphones plugged into a phone will be disappointingly quiet.</p>
""",
        guides=[("what-refurbished-really-means",
                 "What &ldquo;refurbished&rdquo; actually means")],
    ),
    "crafts": dict(
        name="Crafts",
        heading="Craft and hobby deals",
        lead="Sewing, yarn and art materials, where the cheap version wastes "
             "the expensive part.",
        body="""
<h2>Materials are cheap next to the hours you put in</h2>
<p>This is the department where buying down costs the most. A jumper takes
weeks to knit, and the difference between pleasant yarn and scratchy yarn is a
few pounds across the whole garment. The same is true of paper, canvas and
thread: the material is a small fraction of the project, and it decides whether
the project was worth doing.</p>
<h2>Yarn: buy the whole quantity in one dye lot</h2>
<p>Yarn is dyed in batches and the same shade differs visibly between lots.
Buying enough for the whole piece at once, from one listing, is the only way to
avoid a stripe halfway up. Work out the yardage you need rather than the number
of balls, because ball weights vary.</p>
<h2>Check what the set does not include</h2>
<p>Craft bundles are frequently priced attractively because the consumable is
missing &mdash; a cutting machine without blades or mats, a paint set without
the medium, a sewing machine with one needle. Find the price of the consumables
before deciding the bundle is good value.</p>
""",
        guides=[("spotting-a-fake-discount",
                 "How to tell a real discount from a fake one")],
    ),
}


# ---------------------------------------------------------------------------
# MJ'S FOUR DEAL PINS
#
# He designed these himself on 20 Dec and sent them as one sheet; they were cut
# to transparent PNGs in assets/badges/ and nothing about them was redrawn or
# recoloured. They go on the card exactly as he made them, scaled, sitting in
# the corner like a wax seal on an envelope.
#
# A PIN IS A CLAIM, so it is only earned against a was-price the merchant
# actually gave us. No was-price, no pin -- we never work a tier out from a
# discount we invented. That is the same rule the Steals tier has always had,
# applied to all four.
# ---------------------------------------------------------------------------
TIER_PINS = [
    (50, "black-friday-steals",        "Black Friday Steals, 50% off or more"),
    (30, "gold-deals",                 "Gold Deals, 30 to 49% off"),
    (15, "black-friday-prices",        "Black Friday Prices, 15 to 29% off"),
]


def tier_pin(price, was):
    """The pin this product has earned, or nothing."""
    try:
        p, o = float(price or 0), float(was or 0)
    except (TypeError, ValueError):
        return "", ""
    if not (p > 0 and o > p):
        return "", ""
    off = (o - p) / o * 100
    for floor, slug_, alt in TIER_PINS:
        if off >= floor:
            return (f'<img class="pin" src="/assets/badges/{slug_}.png" '
                    f'alt="{alt}" loading="lazy" decoding="async">'), slug_
    return "", ""


def esc(t) -> str:
    return html.escape(str(t or ""), quote=True)


def num(v):
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).replace("$", "").replace(",", "").strip()
    try:
        return float(s)
    except ValueError:
        return None


def money(v) -> str:
    return f"${float(v):,.2f}"


def slug(t: str, limit: int = 60) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (t or "").lower()).strip("-")
    return (s[:limit].rstrip("-")) or "deal"


def fit(item) -> bool:
    blob = f"{item.get('title','')} {item.get('brand','')}".lower()
    return not is_unfit(blob)


CSS = """
  /* MJ, 8 Dec, looking at Health & Wellbeing: "Everywhere I go I see black
     boxes on the top instead of the bottom. What's the point of having a
     fancy background if you can't see anything?" He was right, and Beauty
     was the only department I had fixed. Every dark slab on every department
     is now warm translucent glass, so whatever sits behind the page shows
     through it. */
  :root{ --bg:#0f0c08; --card:#1a1613; --gold:#d5a047; --gold2:#f4d18b;
         --ivory:#fff7e9; --text:#e3d9cb; --muted:#a89a8a;
         --glass:linear-gradient(158deg,rgba(84,64,40,.56),rgba(50,38,27,.52));
         --glass-edge:rgba(232,192,114,.42); }
  *{box-sizing:border-box;}
  body{margin:0;background:var(--bg);color:var(--text);
       font-family:'DM Sans',system-ui,-apple-system,sans-serif;line-height:1.7;}
  a{color:var(--gold2);}
  .wrap{max-width:900px;margin:0 auto;padding:28px 22px 80px;}
  header.top{display:flex;align-items:center;justify-content:space-between;
             padding:6px 0 26px;border-bottom:1px solid rgba(213,160,71,.14);
             margin-bottom:30px;}
  header.top img{height:38px;width:auto;
                 filter:drop-shadow(0 0 10px rgba(237,170,64,.3));}
  header.top a.home{color:var(--muted);text-decoration:none;font-size:14px;
                    font-weight:600;}
  .crumb{font-size:13px;color:var(--muted);margin:0 0 18px;}
  .crumb a{color:var(--muted);text-decoration:none;}
  .crumb a:hover{color:var(--gold2);}
  h1{font-family:'Playfair Display',Georgia,serif;color:var(--gold2);
     font-size:38px;font-weight:700;margin:0 0 8px;line-height:1.18;}
  .updated{color:var(--muted);font-size:14px;margin-bottom:24px;}
  /* The title block sits on the open showroom, above the first frosted
     panel, and the sky behind it is the brightest part of the scene.
     A shadow keeps it legible without putting a slab over the view. */
  /* MJ's rule: never black out the background. The old shadow here was a
     26px near-black glow at 85% and 60% behind every word, which reads as a
     blackish tint sitting over the showroom -- exactly what he asked not to
     see when opening a category. This is a tight 3px edge instead: enough
     to keep the text crisp against a bright sky, too small to be visible as
     a tint, so the showroom shows through. */
  h1,.standfirst,.updated,.crumb{text-shadow:0 1px 3px rgba(8,6,4,.45);}
  .standfirst{font-size:18.5px;color:var(--ivory);margin-bottom:30px;}
  h2{font-family:'Playfair Display',Georgia,serif;color:var(--ivory);
     font-size:24px;font-weight:700;margin:40px 0 12px;}
  p,li{font-size:16px;}
  .figs{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));
        gap:13px;margin:22px 0 6px;}
  .fig{background:var(--glass);backdrop-filter:blur(13px);border:1px solid var(--glass-edge);
       border-radius:16px;padding:16px 14px;text-align:center;}
  .fig b{display:block;font-family:'Playfair Display',Georgia,serif;
         color:var(--gold2);font-size:28px;line-height:1.1;margin-bottom:4px;}
  .fig span{font-size:12.5px;color:var(--muted);}
  /* ---- the shelf strip ------------------------------------------------
     Scrolls right to left, with a visible arrow each side and a thin gold
     bar underneath. Nielsen Norman's finding is that people miss sideways
     content because they expect to scroll down -- their fix is exactly this:
     arrows on screen at ALL times, never on hover, and something that shows
     how much is left. The plain list of the same shelves sits further down
     the page, because the research is equally clear that a sideways strip
     must never be the only way in. */
  .strip{position:relative;margin:4px 0 26px;}
  .strip-rail{display:flex;gap:12px;overflow-x:auto;scroll-behavior:smooth;
              padding:4px 2px 12px;scrollbar-width:thin;
              scrollbar-color:var(--gold2) rgba(255,255,255,.08);}
  .strip-rail::-webkit-scrollbar{height:6px;}
  .strip-rail::-webkit-scrollbar-track{background:rgba(255,255,255,.08);border-radius:99px;}
  .strip-rail::-webkit-scrollbar-thumb{background:linear-gradient(90deg,#d5a047,#f0cd84);
                                       border-radius:99px;}
  /* A shelf tile is three REAL product photographs from the feed, built by
     build-sub-collage.py. Nothing drawn, nothing generated. A shelf with no
     tile shows its name on glass rather than an invented picture. */
  .shelf-tile{flex:0 0 auto;width:246px;position:relative;display:block;
              border-radius:16px;overflow:hidden;text-decoration:none;
              border:1px solid var(--glass-edge);background:var(--glass);
              backdrop-filter:blur(13px);}
  .shelf-tile img{display:block;width:100%;height:152px;object-fit:cover;
                  object-position:50% 78%;}
  .shelf-tile:hover{border-color:rgba(213,160,71,.55);}
  /* The shelf being viewed. Without this the row reads as ten identical
     tiles and a shopper cannot tell where they are standing -- MJ opened
     Audio and the top of the page looked like the whole department again. */
  .shelf-tile.here{border-color:#e9c074;
                   box-shadow:0 0 0 1px rgba(233,192,116,.55),
                              0 0 22px rgba(233,192,116,.30);}
  .shelf-tile.here .shelf-tile-cap{background:linear-gradient(180deg,
      rgba(14,11,8,0),rgba(40,30,14,.82) 46%,rgba(46,34,15,.96));}
  /* The caption sits over the foot of the photo as a gradient, not a slab,
     so the photograph still reads through it. */
  .shelf-tile-cap{position:absolute;left:0;right:0;bottom:0;padding:24px 12px 9px;
                  display:flex;align-items:baseline;gap:7px;
                  background:linear-gradient(to top,rgba(10,8,6,.85),rgba(10,8,6,0));}
  .shelf-tile-cap b{color:var(--ivory);font-size:14px;font-weight:600;}
  .shelf-tile-cap i{color:var(--gold2);font-size:12.5px;font-style:normal;}
  .shelf-tile.noimg{height:152px;display:flex;align-items:flex-end;}
  .shelf-tile.noimg .shelf-tile-cap{background:none;position:static;width:100%;}
  /* MJ's gold-lettered shelf artwork, 21 Dec. The shelf name is painted
     into the picture, so the tile prints no name of its own and lays no
     dark fade over the lettering -- the fade is what the plain tiles use
     to keep white text readable, and here there is no text to keep.

     object-fit is CONTAIN, not cover, and that is the whole point. The
     artwork is 738x456 and the strip tile is 246x152, the same ratio, so
     cover looked right there. The grid tile is not: it stretches to its
     row and carries min-height:168px, so cover scaled the picture up to
     fill and sliced the lettering off both ends -- "TVs & Home Theater"
     shipped reading "VS & HOME THEATER". Contain fits the whole picture
     every time, whatever the tile does, and the words painted at its
     edges survive. */
  .brand-note{display:block;margin-top:8px;opacity:.75;font-size:12px;}
  .shelf-tile.gold{background:#17120b;}
  .shelf-tile.gold img{object-fit:contain;background:#17120b;}
  .shelf-tile.gold .gold-cap{position:absolute;right:7px;top:7px;
    left:auto;bottom:auto;width:auto;padding:0;background:none;}
  .shelf-tile.gold .gold-cap i{display:inline-block;font-style:normal;
    font-size:11px;font-weight:700;line-height:1;padding:4px 7px;
    border-radius:999px;color:#1b1206;background:rgba(240,200,110,.94);
    box-shadow:0 1px 4px rgba(0,0,0,.45);}
  .shelf-tile.gold.here{outline:2px solid #f0c86e;outline-offset:2px;}

  /* Same two fixes on the grid tile. The caption was left at width:100%
     from the plain rule, so an absolute badge stretched into a gold bar
     straight across the top of the artwork. */
  /* width:100% matters as much as the ratio. Dropping min-height so the
     artwork could set the height let the tile collapse to its content
     instead of filling its grid column: on /deals/beauty/ every tile
     came out 94x58 inside a 210px column -- correct shape, a tenth of
     the area, with the count badge bigger than the picture. The tile
     fills the column and the ratio sets the height from there. */
  /* The picture carries the height, not the tile. A ratio on the tile did
     nothing here: .sh-pic is position:absolute and the caption is a corner
     badge, so the tile had NO in-flow content, the grid row sized itself
     to almost nothing, and every tile came out 232 by 58 -- a letterboxed
     sliver of MJ's artwork in a four-to-one box. Putting the picture back
     in flow and giving IT the ratio means the tile is as tall as the art,
     and the row follows it. */
  .shelf.shot-tile.gold{display:block;min-height:0;width:100%;
    align-self:start;height:auto;}
  .shelf.shot-tile.gold .sh-pic{position:relative;inset:auto;width:100%;
    aspect-ratio:246/152;flex:0 0 auto;}
  .shelf.shot-tile.gold .sh-pic img{width:100%;height:100%;
    object-fit:contain;background:#17120b;}
  .shelf.shot-tile.gold .sh-cap{position:absolute;right:7px;top:7px;
    left:auto;bottom:auto;width:auto;padding:0;background:none;}
  .shelf.shot-tile.gold .sh-cap span{display:inline-block;font-size:11px;
    font-weight:700;line-height:1;padding:4px 7px;border-radius:999px;
    color:#1b1206;background:rgba(240,200,110,.94);
    box-shadow:0 1px 4px rgba(0,0,0,.45);}
  @media (max-width:560px){
    .shelf-tile.gold .gold-cap i,
    .shelf.shot-tile.gold .sh-cap span{font-size:10px;padding:3px 6px;}
  }
  /* The name is carried on every gold tile but stays out of sight while
     the artwork is up -- the artwork already says it. If the picture ever
     fails the tile gains .noimg and the name comes back, so a broken image
     degrades to a readable tile instead of an empty brown box. */
  .shelf-tile.gold .gold-fallback{position:absolute;width:1px;height:1px;
    overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap;}
  .shelf-tile.gold.noimg .gold-fallback{position:static;width:auto;
    height:auto;overflow:visible;clip:auto;white-space:normal;}
  .shelf-tile.gold.noimg .gold-cap{position:static;padding:24px 12px 9px;
    width:100%;text-align:left;}
  /* ---- MJ's four pins, as section headers ----------------------------
     Where the Doorbusters band used to be. The pin heads the row of deals
     that earned it; it is never stuck on a product card. */
  /* Always on screen, never hover-only -- NN/g's own fix for sideways
     scrolling, which people otherwise miss entirely. */
  .strip-arrow{position:absolute;top:76px;transform:translateY(-50%);
               width:38px;height:38px;border-radius:50%;cursor:pointer;z-index:4;
               background:var(--glass);backdrop-filter:blur(13px);
               border:1px solid rgba(213,160,71,.45);color:var(--gold2);
               font-size:17px;line-height:1;display:flex;align-items:center;
               justify-content:center;}
  .strip-arrow:hover{border-color:var(--gold2);}
  .strip-arrow.left{left:-6px;} .strip-arrow.right{right:-6px;}
  .tier{margin:36px 0 10px;}
  .tier-pin{display:block;height:auto;width:min(340px,78vw);margin:0 0 14px;
            filter:drop-shadow(0 4px 10px rgba(8,6,4,.55));}
  @media(max-width:640px){
    .strip-arrow{display:none;}   /* a thumb swipes; the bar still shows */
  }
  .grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(212px,1fr));
        gap:16px;margin:22px 0 10px;}

  /* MJ, 20 Dec call, item 4: "filters down the side of every shelf." The
     rail sits beside the grid on a desktop and folds above it on a phone,
     where a fixed side column would squeeze the cards to one per row.
     It is built from the cards actually on the page, so a department with
     one store shows no store group at all rather than a list of one. */
  .shoprow{display:flex;gap:20px;align-items:flex-start;}
  .gridwrap{flex:1 1 auto;min-width:0;}
  .frail{flex:0 0 206px;position:sticky;top:84px;margin:22px 0 10px;
         background:var(--glass);backdrop-filter:blur(13px);
         border:1px solid var(--glass-edge);border-radius:16px;
         padding:16px 15px 15px;}
  .frail[hidden]{display:none !important;}
  .frail h2{margin:0 0 11px;font-size:15px;letter-spacing:.06em;
            text-transform:uppercase;color:#e9cf9b;}
  .fgroup{margin:0 0 14px;}
  .fgroup:last-of-type{margin-bottom:10px;}
  .fgroup h3{margin:0 0 7px;font-size:12.5px;letter-spacing:.05em;
             text-transform:uppercase;color:#bfae8e;font-weight:600;}
  .fopt{display:flex;align-items:center;gap:8px;padding:3px 0;
        font-size:14px;color:var(--text);cursor:pointer;}
  .fopt input{accent-color:#d5a047;width:15px;height:15px;cursor:pointer;
              flex:0 0 auto;}
  .fopt span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}
  .fopt .fn{margin-left:auto;color:#9b8e75;font-size:12.5px;flex:0 0 auto;}
  .fclear{width:100%;margin-top:4px;padding:8px 10px;cursor:pointer;
          background:rgba(213,160,71,.14);color:#f0d9a7;font-family:inherit;
          border:1px solid rgba(213,160,71,.42);border-radius:9px;
          font-size:13.5px;}
  .fclear:hover{background:rgba(213,160,71,.22);}
  .fclear[hidden]{display:none !important;}
  @media(max-width:900px){
    .shoprow{display:block;}
    .frail{position:static;margin:16px 0 0;flex:none;}
    .frail h2{margin-bottom:9px;}
    .fgroup{display:flex;flex-wrap:wrap;gap:4px 16px;align-items:center;}
    .fgroup h3{width:100%;margin-bottom:4px;}
  }
  .card{background:var(--glass);backdrop-filter:blur(13px);border:1px solid var(--glass-edge);
        border-radius:16px;overflow:hidden;text-decoration:none;
        color:var(--text);display:flex;flex-direction:column;}
  /* The pin filter hides a card by setting its `hidden` attribute, which
     the browser styles as display:none -- but only as a user-agent rule,
     which ANY class selector outranks. `.card{display:flex}` above was
     quietly beating it, so every pin changed the address, lit up, and
     filtered nothing at all on every department and shelf page. Found by
     the click crawler on 20 Dec: 288 cards before the tap, 288 after. */
  .card[hidden],.pinb[hidden]{display:none !important;}
  .card:hover{border-color:rgba(213,160,71,.5);}
  /* A text-only card shares a grid row with photo cards, so it stretches
     to their height. Centring its content makes that read as a tile
     rather than a card with a hole in it. */
  .card.noshot .info{padding:18px 14px;height:100%;display:flex;
                     flex-direction:column;justify-content:center;}
  .card.noshot .off{position:static;display:inline-block;margin-bottom:7px;}
  .shot{position:relative;background:#fff;height:166px;display:flex;
        align-items:center;justify-content:center;}
  .shot img{max-width:100%;max-height:166px;object-fit:contain;}
  .off{position:absolute;top:9px;left:9px;background:var(--gold2);
       color:#1a1208;font-size:12px;font-weight:800;border-radius:7px;
       padding:3px 8px;}
  .info{padding:13px 14px 15px;}
  .name{font-size:14.5px;font-weight:600;color:var(--ivory);line-height:1.35;
        margin-bottom:5px;display:-webkit-box;-webkit-line-clamp:2;
        -webkit-box-orient:vertical;overflow:hidden;}
  .store{font-size:12.5px;color:var(--muted);margin-bottom:8px;}
  .price{font-size:18px;font-weight:700;color:var(--gold2);}
  .was{font-size:13.5px;color:var(--muted);text-decoration:line-through;
       margin-left:8px;font-weight:400;}
  .callout{background:var(--glass);backdrop-filter:blur(13px);border:1px solid var(--glass-edge);
           border-radius:16px;padding:18px 20px;margin:24px 0;}
  .callout strong{color:var(--gold2);}
  .note{font-size:13px;color:var(--muted);}
  .others{margin:18px 0 0;font-size:14px;padding:16px 20px;
          background:linear-gradient(140deg,rgba(38,29,20,.52),rgba(24,21,18,.46) 62%,rgba(20,18,16,.52));
          backdrop-filter:blur(14px);-webkit-backdrop-filter:blur(14px);
          border:1px solid rgba(201,154,78,.18);border-radius:16px;}
  /* The reading block under the products. Small, muted, and set apart with a
     rule, so the page leads with deals and this is there for whoever wants it. */
  /* Frosted, like the About and Guides pages. Bare prose on the bright
     part of the showroom floor was close to unreadable. */
  /* THE DOORWAY THAT WAS NEVER BUILT. The research produced 33 departments
     and 224 categories inside them, and the stock was sorted into them --
     but no department page ever showed them, so a shopper could not click
     into one. MJ: "I don't even see a category in a category." The tree
     existed; the door did not. */
  .shelves{margin:26px 0 8px;}
  .shelves h2{font-size:16px;margin:0 0 12px;color:var(--gold2);font-weight:600;}
  .shelf-grid{display:grid;gap:12px;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));}
  /* MJ, 20 Dec: "fix the subcategories ... subcategories of real images
     everywhere." These were flat brown boxes. Each now carries a real
     photograph of a product that is actually on that shelf -- never a drawn
     or stock stand-in. A shelf we do not stock ourselves and that has no
     partner photo keeps the plain tile: an empty frame would be worse than
     no frame. */
  .shelf{display:flex;flex-direction:column;gap:5px;padding:14px 16px;border-radius:14px;
         background:var(--glass);backdrop-filter:blur(13px);
         border:1px solid var(--glass-edge);text-decoration:none;color:var(--text);
         box-shadow:0 10px 26px rgba(44,28,12,.28),inset 0 1px rgba(255,255,255,.10);}
  .shelf:hover{border-color:var(--gold);}
  .shelf b{font-size:14.5px;color:var(--ivory);font-weight:600;}
  .shelf span{font-size:12.5px;color:var(--muted);}
  .shelf.shot-tile{padding:0;overflow:hidden;position:relative;gap:0;
                   min-height:168px;justify-content:flex-end;}
  .shelf.shot-tile .sh-pic{position:absolute;inset:0;overflow:hidden;}
  .shelf.shot-tile .sh-pic img{width:100%;height:100%;object-fit:cover;display:block;
                               transition:transform .35s ease;}
  .shelf.shot-tile:hover .sh-pic img{transform:scale(1.05);}
  /* The words sit on a gradient rather than straight on the photograph, or
     a pale product shot swallows them. */
  .shelf.shot-tile .sh-cap{position:relative;z-index:2;width:100%;
                           padding:30px 14px 11px;
                           background:linear-gradient(180deg,rgba(14,11,8,0),
                                      rgba(14,11,8,.72) 46%,rgba(12,10,7,.93));}
  .shelf.shot-tile .sh-cap b{display:block;}
  .shelf.shot-tile .sh-cap span{display:block;margin-top:2px;color:#d9c49b;}
  .readmore{margin:40px 0 0;padding:22px 22px 24px;backdrop-filter:blur(13px);
            background:linear-gradient(140deg,rgba(38,29,20,.52),rgba(24,21,18,.46) 62%,rgba(20,18,16,.52));
            backdrop-filter:blur(16px) saturate(1.05);
            -webkit-backdrop-filter:blur(16px) saturate(1.05);
            border:1px solid rgba(201,154,78,.20);border-radius:18px;}
  .readmore p,.readmore li{font-size:14px;color:var(--muted);}
  .readmore h2{font-size:17px;margin:22px 0 7px;color:var(--gold2);}
  .readmore h3{font-size:15px;margin:16px 0 5px;}
  .readmore strong{color:var(--text);}
  .readmore .figs{grid-template-columns:repeat(auto-fit,minmax(118px,1fr));
                  gap:10px;margin:0 0 6px;}
  .readmore .fig{padding:10px 10px;border-radius:12px;}
  .readmore .fig b{font-size:19px;}
  .readmore .fig span{font-size:11.5px;}
  footer{margin-top:50px;padding-top:22px;
         border-top:1px solid rgba(213,160,71,.14);color:var(--muted);
         font-size:13px;
          padding:18px 20px;border-radius:16px;
          background:linear-gradient(140deg,rgba(38,29,20,.52),rgba(24,21,18,.46) 62%,rgba(20,18,16,.52));
          backdrop-filter:blur(14px);-webkit-backdrop-filter:blur(14px);
          border:1px solid rgba(201,154,78,.16);}
  footer a{color:var(--muted);}
  @media(max-width:600px){ h1{font-size:30px;} .standfirst{font-size:17px;} }
"""


# Partner offer cards live in data/offers.json and render on /search.html?cat=X.
# Until 2 Dec 2026 not one of the 30 hub pages linked there, so the only route
# to them was categories.html -- which meant a 40% pet sale ending that weekend
# sat where almost nobody would see it. Each hub now links to its own category,
# but only when that category actually has a live offer, so the link never
# points at an empty page.
_OFFERS_CACHE = None


PINBAR_CSS = """
  /* The pin bar: MJ's five badges under the subcategory strip. You land on
     All Deals, so the page is never empty before you touch anything. */
  /* MJ's pins, 20 Dec, third pass and his own words each time.

     First they sat on the showroom and read "too light". I gave each a
     dark plate: "they have no black blocking, it's just that itself
     sticking out". I took the plates off and made them 62px: "it should
     be literally as big as the Power and Solar underneath", and "I want
     all of them to be a shiny golden deal over there" -- every pin gold,
     not only the one you are on.

     So a pin is now the width of a shelf tile, 246px, and every one of
     them glows. The selected one is told apart by size and a ring rather
     than by being the only lit object in the row. */
  /* The page column is 900px and four tile-sized pins need about 1050, so
     the bar breaks out of the column rather than wrapping three-and-one,
     which left a single pin stranded on its own line. */
  .pinbar{display:flex;flex-wrap:wrap;gap:22px;align-items:center;
          justify-content:center;margin:18px 0 36px;padding:4px;
          width:min(1140px,96vw);position:relative;
          left:50%;transform:translateX(-50%);}
  .pinb{background:none;border:none;padding:0;cursor:pointer;
        border-radius:14px;line-height:0;
        filter:drop-shadow(0 5px 16px rgba(0,0,0,.70))
               drop-shadow(0 0 18px rgba(236,186,96,.42));
        transition:transform .14s,filter .18s;}
  .pinb:hover{transform:translateY(-2px);
              filter:drop-shadow(0 6px 18px rgba(0,0,0,.7))
                     drop-shadow(0 0 26px rgba(248,208,122,.72));}
  .pinb:active{transform:translateY(1px);}
  .pinb:focus-visible{outline:2px solid #f4d18b;outline-offset:7px;}
  .pinb.on{transform:translateY(-3px) scale(1.05);
           filter:drop-shadow(0 6px 14px rgba(0,0,0,.6))
                  drop-shadow(0 0 30px rgba(255,214,126,.95));}
  .pinb img{display:block;width:246px;height:auto;}
  /* `bar.hidden = !any` in the script below could never take effect: .pinbar
     is display:flex and an author rule beats the user-agent [hidden] rule.
     .pinb[hidden] and .card[hidden] were both given this treatment when the
     same bug was found for them; the container was missed, so on a shelf with
     no deals the level pins vanished and an empty bar stayed on screen. */
  .pinbar[hidden]{display:none !important;}
  .amz-note{display:block;margin-top:10px;font-size:11.5px;letter-spacing:.2px;
            color:#8d8273;line-height:1.5;}
  .amz-stamp{text-align:center;color:var(--muted);font-size:13px;
             margin:16px 0 4px;}
  .pincount{flex:1 0 100%;text-align:center;margin:14px 0 0;
            color:#e0cda9;font-size:15px;letter-spacing:.3px;
            text-shadow:0 1px 6px rgba(0,0,0,.8);}
  .nohits{text-align:center;color:var(--muted);padding:26px 10px;}
  @media(max-width:900px){ .pinb img{width:208px;} .pinbar{gap:16px;} }
  @media(max-width:600px){ .pinb img{width:46vw;max-width:220px;}
                           .pinbar{gap:12px;margin:12px 0 26px;} }
"""

PAGE_JS = r'''<script>
/* The pin bar filters the grid already on the page. MJ, 20 Dec: you land
   on All Deals, and a pin narrows what is there -- it does not take you to
   another page. Pressing the pin you are on returns you to All Deals. */
(function(){
  var bar = document.querySelector('.pinbar');
  if (!bar) return;
  var grid  = document.getElementById('deals');
  var none  = document.querySelector('.nohits');
  var count = bar.querySelector('.pincount');
  if (!grid) return;
  var cards = [].slice.call(grid.querySelectorAll('.card'));

  function prune(){
    // Hide a level nothing can reach. Runs again whenever cards arrive, so
    // a department whose only deep discounts came from Amazon still gets its
    // Steals pin.
    var any = false;
    [].forEach.call(bar.querySelectorAll('.pinb'), function(b){
      var m = parseInt(b.getAttribute('data-min'), 10);
      if (m < 0) return;
      var x = b.hasAttribute('data-max')
        ? parseInt(b.getAttribute('data-max'), 10) : null;
      var n = cards.filter(function(c){
        var o = parseInt(c.getAttribute('data-off'), 10);
        return o >= m && (x === null || o <= x); }).length;
      b.hidden = n === 0;
      if (!b.hidden) any = true;
      b.setAttribute('aria-label',
        (b.getAttribute('aria-label') || '').replace(/, \d+ deals$/, '') +
        ', ' + n + ' deals');
    });
    // All Deals on its own is the state you are already in, so if no level
    // survives the whole bar goes.
    bar.hidden = !any;
  }

  function apply(min, max){
    var shown = 0;
    // The side Filters rail narrows the same cards on another axis (price,
    // store). Both verdicts are combined here on purpose: if the rail set
    // `hidden` itself the two would fight, each undoing the other on every
    // tap -- the same class of bug as the user-agent `hidden` rule above.
    var extra = window.EBF_RAIL_OK || null;
    cards.forEach(function(c){
      var off = parseInt(c.getAttribute('data-off'), 10);
      var ok  = ((min < 0) ||
                 (off >= min && (max === null || off <= max)))
                && (!extra || extra(c));
      c.hidden = !ok;
      if (ok) shown++;
    });
    if (none) none.hidden = shown !== 0;
    if (count) count.textContent = shown
      ? shown + (shown === 1 ? ' deal' : ' deals')
      : '';
  }

  // Amazon's cards arrive after this ran, fetched live rather than built
  // into the page. Without this the first tap of a pin would hide every one
  // of them, because they were not in the list when it was taken.
  document.addEventListener('ebf:cards-added', function(){
    cards = [].slice.call(grid.querySelectorAll('.card'));
    prune();
    // The pin asked for in the address may only have become fillable now
    // that the live deals are in, so try it again before falling back.
    if (want) {
      var late = pinFor(want);
      if (late && !late.hidden && !late.classList.contains('on')) {
        [].forEach.call(bar.querySelectorAll('.pinb'), function(x){
          var on2 = x === late;
          x.classList.toggle('on', on2);
          x.setAttribute('aria-pressed', on2 ? 'true' : 'false');
        });
      }
    }
    var on = bar.querySelector('.pinb.on');
    apply(on ? parseInt(on.getAttribute('data-min'), 10) : -1,
          on && on.hasAttribute('data-max')
            ? parseInt(on.getAttribute('data-max'), 10) : null);
  });

  /* MJ: "pick Black Friday Steals on a department, open a shelf, and it
     should still show only 50% off and up." A chosen pin is written into
     the address as ?deal=, every shelf link on the page carries it, and the
     shelf reads it on arrival. The address is also what makes a filtered
     view shareable and survive a reload. */
  function slugOf(b){
    var i = b.querySelector('img');
    var m = i && i.getAttribute('src').match(/badges\/([a-z0-9-]+)\.png/);
    return m ? m[1] : 'all';
  }

  function carry(pick){
    var tag = pick.getAttribute('data-min') === '-1' ? null : slugOf(pick);
    try {
      var u = new URL(location.href);
      if (tag) u.searchParams.set('deal', tag);
      else u.searchParams.delete('deal');
      history.replaceState(null, '', u);
    } catch (e) { /* an old browser just loses the deep link */ }

    // every shelf link on this page keeps the shopper's choice
    [].forEach.call(document.querySelectorAll(
        'a.shelf-tile[href^="/deals/"], a.shelf[href^="/deals/"]'), function(a){
      var h = a.getAttribute('href').split('?')[0];
      a.setAttribute('href', tag ? h + '?deal=' + tag : h);
    });
  }

  // The rail calls this after a tick box changes: it re-runs the current
  // pin with the rail's new verdict folded in.
  window.EBF_REAPPLY = function(){
    var on = bar.querySelector('.pinb.on');
    apply(on ? parseInt(on.getAttribute('data-min'), 10) : -1,
          on && on.hasAttribute('data-max')
            ? parseInt(on.getAttribute('data-max'), 10) : null);
  };

  bar.addEventListener('click', function(e){
    var b = e.target.closest('.pinb');
    if (!b) return;
    var wasOn = b.classList.contains('on');
    var all   = bar.querySelector('.pinb[data-min="-1"]');
    var pick  = (wasOn && b !== all) ? all : b;
    [].forEach.call(bar.querySelectorAll('.pinb'), function(x){
      var on = x === pick;
      x.classList.toggle('on', on);
      x.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
    apply(parseInt(pick.getAttribute('data-min'), 10),
          pick.hasAttribute('data-max')
            ? parseInt(pick.getAttribute('data-max'), 10) : null);
    carry(pick);
  });

  prune();

  // Arriving with a pin already chosen on the page before.
  var want = null;
  try { want = new URL(location.href).searchParams.get('deal'); } catch (e) {}

  function pinFor(tag){
    var hit = null;
    [].forEach.call(bar.querySelectorAll('.pinb'), function(b){
      if (slugOf(b) === tag) hit = b;
    });
    return hit;
  }

  // Do NOT require the pin to be showing yet. prune() runs before Amazon's
  // deals arrive, so on a shelf whose only 30-49% deals come from Amazon
  // the Gold pin is still hidden at this moment -- which is why arriving at
  // a shelf with ?deal=gold-deals landed on All Deals instead.
  var start = want ? pinFor(want) : null;
  if (start) {
    [].forEach.call(bar.querySelectorAll('.pinb'), function(x){
      var on = x === start;
      x.classList.toggle('on', on);
      x.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
    apply(parseInt(start.getAttribute('data-min'), 10),
          start.hasAttribute('data-max')
            ? parseInt(start.getAttribute('data-max'), 10) : null);
    carry(start);
  } else {
    apply(-1, null);
  }
})();

/* Shelf tiles with no photograph of our own.

   MJ, 21 Dec: "take a item make a nice background for it." Most shelves are
   Amazon-only now, and an Amazon picture cannot be written into the page: an
   image link is Product Advertising Content, cacheable for 24 hours, and a
   commit to a public repo keeps it for ever. So the tile carries only the
   name of the shelf it needs and takes its background from the live feed
   here, where nothing is stored. The best-discounted product on that shelf
   wins, so the tile shows the shelf at its most worth opening -- the same
   rule the built-in tiles follow. A shelf that returns nothing keeps the
   plain tile rather than showing an empty frame. */
(function () {
  var want = [].slice.call(document.querySelectorAll('.shelf[data-shelfpic]'));
  if (!want.length) return;
  var dept = document.body.getAttribute('data-dept');
  if (!dept) return;

  // js/amazon-feed.js is deferred, so it has not run yet when this inline
  // script does: checking window.EBFAmazon here and giving up made the whole
  // thing a no-op, and the tiles that filled were the ones that already had
  // a photograph of our own. Wait for it, briefly, then give up quietly.
  function whenReady(go) {
    if (window.EBFAmazon) return go();
    var tries = 0;
    var t = setInterval(function () {
      if (window.EBFAmazon) { clearInterval(t); go(); }
      else if (++tries > 40) { clearInterval(t); }   // ~8s, then leave it
    }, 200);
  }

  whenReady(function () {
  window.EBFAmazon.load({ category: dept, limit: 900 }).then(function (rows) {
    if (!rows || !rows.length) return;
    var best = {};
    rows.forEach(function (r) {
      if (!r.image || !r.subcategory) return;
      var cur = best[r.subcategory];
      if (!cur || (r.discount || 0) > (cur.discount || 0)) best[r.subcategory] = r;
    });
    want.forEach(function (tile) {
      var row = best[tile.getAttribute('data-shelfpic')];
      if (!row) return;
      var b = tile.querySelector('b');
      if (!b) return;
      var sp = tile.querySelector('span');
      var name = b.textContent, note = sp ? sp.textContent : '';
      var img = document.createElement('img');
      img.src = row.image;
      img.alt = '';
      img.loading = 'lazy';
      img.onerror = function () { tile.classList.remove('shot-tile'); };
      var pic = document.createElement('span');
      pic.className = 'sh-pic';
      pic.appendChild(img);
      var cap = document.createElement('span');
      cap.className = 'sh-cap';
      var nb = document.createElement('b');
      nb.textContent = name;
      cap.appendChild(nb);
      if (note) {
        var ns = document.createElement('span');
        ns.textContent = note;
        cap.appendChild(ns);
      }
      tile.textContent = '';
      tile.appendChild(pic);
      tile.appendChild(cap);
      tile.classList.add('shot-tile');
    });
  }).catch(function () {});
  });
})();

/* MJ, 20 Dec call, item 4: the Filters rail down the side.

   It narrows the same grid the pins narrow, on a different axis: price and
   store. The pins own the discount axis already, so this does not repeat
   them. Every option is built from the cards actually on the page -- a
   department selling from one store shows no store group, and a price band
   nothing falls into is never offered. If this script never runs the page is
   complete and the rail simply stays hidden, same contract as the pins. */
(function(){
  var railEl = document.getElementById('frail');
  var grid   = document.getElementById('deals');
  var clear  = document.getElementById('fclear');
  if (!railEl || !grid) return;

  var BANDS = [
    ['u25',   'Under $25',     0,    25],
    ['25-50', '$25 to $50',    25,   50],
    ['50-100','$50 to $100',   50,  100],
    ['100-250','$100 to $250', 100, 250],
    ['250',   '$250 and up',   250, null]
  ];

  var cards = [];
  var picked = { price: {}, store: {} };

  function priceOf(c){
    var v = c.getAttribute('data-price');
    if (v === null || v === '') return null;
    var n = parseFloat(v);
    return isNaN(n) ? null : n;
  }
  function bandOf(c){
    var n = priceOf(c);
    if (n === null) return null;
    for (var i = 0; i < BANDS.length; i++){
      var lo = BANDS[i][2], hi = BANDS[i][3];
      if (n >= lo && (hi === null || n < hi)) return BANDS[i][0];
    }
    return null;
  }
  function storeOf(c){
    return (c.getAttribute('data-store') || '').trim();
  }

  function anyPicked(){
    return Object.keys(picked.price).length > 0 ||
           Object.keys(picked.store).length > 0;
  }

  // The verdict the pin engine folds in beside its own.
  window.EBF_RAIL_OK = function(c){
    var pk = Object.keys(picked.price);
    if (pk.length){
      var b = bandOf(c);
      if (!b || pk.indexOf(b) < 0) return false;
    }
    var sk = Object.keys(picked.store);
    if (sk.length){
      if (sk.indexOf(storeOf(c)) < 0) return false;
    }
    return true;
  };

  function redraw(){
    if (window.EBF_REAPPLY) { window.EBF_REAPPLY(); return; }
    // No pin bar on this page, so the rail is the only filter here.
    var none = document.querySelector('.nohits'), shown = 0;
    cards.forEach(function(c){
      var ok = window.EBF_RAIL_OK(c);
      c.hidden = !ok;
      if (ok) shown++;
    });
    if (none) none.hidden = shown !== 0;
  }

  function esc(t){
    return String(t).replace(/[&<>"]/g, function(ch){
      return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[ch]; });
  }

  // Counts are of the whole page, not of what the other groups leave
  // standing. Recomputing them against the current selection makes an
  // option you just ticked read "0", which looks broken.
  function group(host, title, kind, opts){
    if (opts.length < 2) { host.innerHTML = ''; return 0; }
    var h = '<h3>' + esc(title) + '</h3>';
    opts.forEach(function(o){
      var on = picked[kind][o.key] ? ' checked' : '';
      h += '<label class="fopt"><input type="checkbox" data-kind="' + kind +
           '" value="' + esc(o.key) + '"' + on + '>' +
           '<span>' + esc(o.label) + '</span>' +
           '<span class="fn">' + o.n + '</span></label>';
    });
    host.innerHTML = h;
    return opts.length;
  }

  function build(){
    cards = [].slice.call(grid.querySelectorAll('.card'));

    var pc = {};
    cards.forEach(function(c){
      var b = bandOf(c); if (b) pc[b] = (pc[b] || 0) + 1; });
    var popts = [];
    BANDS.forEach(function(b){
      if (pc[b[0]]) popts.push({ key: b[0], label: b[1], n: pc[b[0]] }); });

    var sc = {};
    cards.forEach(function(c){
      var st = storeOf(c); if (st) sc[st] = (sc[st] || 0) + 1; });
    var sopts = Object.keys(sc).sort(function(a, b){
      return sc[b] - sc[a] || a.localeCompare(b); })
      .slice(0, 8)
      .map(function(k){ return { key: k, label: k, n: sc[k] }; });

    // Drop a tick for an option that no longer exists, or the rail would
    // filter the grid down to nothing with no visible reason why.
    Object.keys(picked.price).forEach(function(k){ if (!pc[k]) delete picked.price[k]; });
    Object.keys(picked.store).forEach(function(k){ if (!sc[k]) delete picked.store[k]; });

    var n = group(document.getElementById('fprice'), 'Price', 'price', popts)
          + group(document.getElementById('fstore'), 'Store', 'store', sopts);
    railEl.hidden = n === 0;
    if (clear) clear.hidden = !anyPicked();
  }

  railEl.addEventListener('change', function(e){
    var box = e.target;
    if (!box || box.type !== 'checkbox') return;
    var kind = box.getAttribute('data-kind');
    if (!kind || !picked[kind]) return;
    if (box.checked) picked[kind][box.value] = 1;
    else delete picked[kind][box.value];
    if (clear) clear.hidden = !anyPicked();
    redraw();
  });

  if (clear) clear.addEventListener('click', function(){
    picked = { price: {}, store: {} };
    [].forEach.call(railEl.querySelectorAll('input[type=checkbox]'),
      function(b){ b.checked = false; });
    clear.hidden = true;
    redraw();
  });

  // Amazon's cards are fetched after the page loads, so the bands and the
  // store list are rebuilt when they land -- otherwise a department whose
  // Amazon deals are its cheapest would offer no "Under $25".
  document.addEventListener('ebf:cards-added', function(){
    build();
    if (anyPicked()) redraw();
  });

  build();
})();

/* The strip arrows and the tier filter.

   Everything this touches is ALREADY in the HTML: every product, every shelf
   link, every pin. If this script never runs -- old browser, blocked JS, a
   crawler that does not execute it -- the page is complete and nothing is
   missing. That is on purpose: the products are what the page is for, and
   they must never depend on JavaScript to exist. */
(function () {
  var rail = document.querySelector('.strip-rail');
  if (rail) {
    document.querySelectorAll('.strip-arrow').forEach(function (b) {
      b.addEventListener('click', function () {
        /* Advance by most of a screenful, which is what NN/g recommends over
           nudging: people want the next page of tiles, not a few pixels. */
        var step = Math.max(220, rail.clientWidth * 0.8);
        rail.scrollBy({ left: b.classList.contains('left') ? -step : step,
                        behavior: 'smooth' });
      });
    });
    /* An arrow pointing at nothing is a dead control, so hide it at each end.
       Tolerance raised from 4px to 24px so an arrow offering less than a
       gap's worth of travel does not show. NOTE: the click crawler first
       reported these arrows dead on Computers, gift-cards and Pets, which
       was wrong -- it was measuring .shelf-strip, not the .strip-rail this
       script scrolls, and so read a 6px padding artifact instead of the
       real 168-1974px of travel. The arrows were never broken. */
    var SLACK = 24;
    var sync = function () {
      var l = document.querySelector('.strip-arrow.left');
      var r = document.querySelector('.strip-arrow.right');
      if (l) l.style.visibility = rail.scrollLeft > SLACK ? 'visible' : 'hidden';
      if (r) r.style.visibility =
        (rail.scrollLeft + rail.clientWidth) < (rail.scrollWidth - SLACK)
          ? 'visible' : 'hidden';
    };
    rail.addEventListener('scroll', sync);
    window.addEventListener('resize', sync);
    sync();
  }

})();
</script>
'''


# Amazon stock per department and shelf, read once. The ASINs and the shelf
# we filed each one under are our own data and may be kept; what may not be
# kept is anything Amazon owns, which is why only counts live here.
def _amazon_shelf_stock():
    out = {}
    try:
        doc = json.loads(
            (ROOT / "data" / "amazon-asins.json").read_text(encoding="utf-8"))
    except Exception:
        return out
    for a in doc.get("asins", []):
        cat = (a.get("category") or "").strip()
        sub = (a.get("subcategory") or "").strip()
        if not cat or not sub:
            continue
        out.setdefault(cat, {})
        out[cat][sub] = out[cat].get(sub, 0) + 1
    return out


AMAZON_SHELF_STOCK = _amazon_shelf_stock()


def _campaign_disclosures():
    """Brand-required wording, keyed by the shelf the campaign sits on.

    Some Creator Connections campaigns name an exact disclosure the brand
    wants on any content posted for them -- Tide and Downy both run through
    Nehemiah and both ask for #madebynehemiah #nehemiahpartner. The campaign
    terms make the content link conditional on it: a link submitted without
    the brand's disclosure is not compliant content, and the bonus
    commission can be refused.

    Most campaigns ask for nothing beyond the standard affiliate disclosure
    the footer already carries, so this map is deliberately small and only
    carries what a brief actually stated.
    """
    src = ROOT / "data" / "amazon-campaigns.json"
    if not src.exists():
        return {}
    out = {}
    for c in json.loads(src.read_text()).get("campaigns", []):
        text = (c.get("disclosure") or "").strip()
        if not text:
            continue
        key = (c.get("dept"), c.get("sub"))
        out.setdefault(key, {}).setdefault(text, []).append(c["brand"])
    return out


CAMPAIGN_DISCLOSURES = _campaign_disclosures()


def _gold_tiles():
    """MJ's gold-lettered shelf artwork, keyed by the shelf's own href.

    He sent 239 of these on 21 Dec, one per shelf path, named
    dept--shelf.webp and shipped with an explicit href-to-file map. The map
    is the authority, not the filename and not the display name: two
    departments can both have a "Lighting" shelf and only the full href
    tells them apart.

    The shelf title is painted into the artwork. So a tile that gets one of
    these must not print the name underneath it as well -- that is the
    second title his brief rules out. The count still shows, as a small
    badge, and the link keeps an accessible name of its own.
    """
    src = ROOT / "data" / "shelf-gold-map.json"
    if not src.exists():
        return {}
    out = {}
    for row in json.loads(src.read_text()):
        href, img = row.get("href"), row.get("image") or ""
        if not href or not img:
            continue
        rel = "assets/categories/sub-gold/" + img.rsplit("/", 1)[-1]
        if (ROOT / rel).exists():
            # Stored WITHOUT a leading slash, because the tile builders below
            # already add one. Storing it with the slash is what shipped
            # src="//assets/..." on 21 Dec -- a protocol-relative URL, so
            # every browser went looking for a host called "assets", the
            # onerror fired, and 239 shelves rendered as empty brown boxes.
            out[href] = rel
    return out


GOLD_TILES = _gold_tiles()


def _ptype_shelf():
    """Which shelf each product type sits on.

    A card carries data-off, data-price, data-store and data-dept, and until
    27 Dec it carried nothing saying WHICH SHELF the product belongs to. So
    the subcategory strip on a department page could not narrow the grid --
    there was nothing to narrow it by, which is why the tiles were links to
    separate pages and the discount pins were the only working filter.

    Returns {} if the map has not been built, and every card then simply
    carries no data-sub, exactly as before. A missing map must not take a
    department page down with it.
    """
    if not PTYPE_SHELF.exists():
        return {}
    try:
        doc = json.loads(PTYPE_SHELF.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return {}
    out = doc.get("shelf_of") or {}
    return out if isinstance(out, dict) else {}


PTYPE_TO_SHELF = _ptype_shelf()


def shelf_slug_of(item) -> str:
    """The subcategory slug a product belongs on, or "" if it has no home yet.

    Only the slug is returned, because the page's shelf strip lists the
    shelves of the department the shopper is already on.

    BUT the department has to agree first. The map is keyed on product type
    alone, so a type can resolve to a shelf in a DIFFERENT department -- the
    first build put data-sub="hunting-gear" on cards sitting on the
    electronics page, because a trail camera's type is declared under
    outdoors. No shelf called hunting-gear exists on that page, so those cards
    could never match any tile and would simply disappear the moment a shopper
    picked one. Better to carry no data-sub and stay visible under every
    filter than to carry one that is unreachable.
    """
    pt = re.sub(r"[^a-z0-9]+", "-", (item.get("ptype") or "").lower()).strip("-")
    if not pt:
        return ""
    path = PTYPE_TO_SHELF.get(pt) or ""
    if "/" not in path:
        return ""
    dept, slug = path.split("/", 1)
    own = re.sub(r"[^a-z0-9]+", "-",
                 (item.get("category") or "").lower()).strip("-")
    return slug if dept == own else ""


def deal_score(price: float, original: float, pct: float) -> float:
    """How good a deal actually is, not just how big its percentage looks.

    MJ asked for the 100 BEST in each subcategory, ranked. Ranking on the
    raw percentage alone puts 60% off a $4 trinket above 50% off a $200
    laptop, and it rewards a merchant who inflates the was-price, which is
    the oldest trick in retail.

    Three things decide it:

      depth    the percentage, but its value flattens above 80%. A
               claimed 95% off is far more often an inflated RRP than a
               real bargain, so it is not allowed to beat an honest 70%.

      size     what the shopper actually saves, on a log scale so $100 off
               beats $10 off without $1,000 off swamping the whole shelf.

      floor    anything under $5 is pushed down. There are 417 of them,
               they are almost all filler, and they crowd out real deals.

    The numbers are deliberately plain: this has to stay readable, because
    the day it needs changing is the day someone is looking at a shelf and
    disagreeing with the order.
    """
    import math
    if not price or not original or original <= price:
        return 0.0
    depth = min(pct, 80.0) + max(0.0, pct - 80.0) * 0.15
    saving = max(0.0, original - price)
    size = math.log10(1.0 + saving) * 12.0
    score = depth + size
    if price < 5:
        score *= 0.45
    return score


def shelf_strip(key, items, current=None):
    """The scrolling shelf strip, and the tier filter above the grid.

    Only shelves that actually hold stock get a tile. A tile that opens an
    empty page is worse than no tile, and it is also the thing that made the
    twenty-shelf plan unbuildable today: Electronics has 268 products of which
    155 are power stations, so most shelves would have been empty tiles.

    The arrows are always on screen, never hover-only, and the gold bar under
    the rail shows how much is left -- that is NN/g's own fix list for sideways
    scrolling, which people otherwise miss because they expect to scroll down.
    """
    counts = {}
    for i in items:
        sub = (i.get("subcategory") or "").strip()
        if sub:
            counts[sub] = counts.get(sub, 0) + 1
    # Amazon stock counts too. It is never in catalog.json -- its rows are
    # read live and not stored -- so a department selling only through Amazon
    # had every shelf measured as zero and got no strip at all. That is why
    # deals/auto/parts/ had no row across the top while the page underneath
    # held 240 Amazon cards.
    for sub, n in AMAZON_SHELF_STOCK.get(key, {}).items():
        if sub:
            counts[sub] = counts.get(sub, 0) + n
    shelves = sorted(counts.items(), key=lambda kv: -kv[1])
    if len(shelves) < 2:
        return "", ""

    # The best real photograph each shelf already owns: the merchant's own
    # picture of its biggest discount. Used when the shelf has no designed
    # tile. These are the same feed images already on every product card, so
    # nothing is shown that we are not licensed to show, and nothing is drawn.
    best = {}
    for i in items:
        sub = (i.get("subcategory") or "").strip()
        img = i.get("image") or ""
        if not sub or not img:
            continue
        try:
            pp, oo = float(i.get("price") or 0), float(i.get("original_price") or 0)
            d = (oo - pp) / oo * 100 if oo and pp and oo > pp else 0
        except (TypeError, ValueError):
            d = 0
        if sub not in best or d > best[sub][0]:
            best[sub] = (d, img)

    def tile_for(name):
        """This shelf's picture: MJ's designed tile, else a real product photo.

        It used to be the designed tile or nothing. When the collages came off
        on 20 Dec every Electronics tile became an empty brown box -- the name
        and a count floating on glass, which reads as a page that failed to
        load rather than as a clean design.

        So the fallback is the shelf's own best-discounted product photograph,
        straight from the merchant feed. Still MJ's rule: nothing drawn,
        nothing generated. A shelf with no photograph at all keeps the plain
        name, because an invented picture is still worse than none.
        """
        f = name.lower().replace(" & ", "-and-").replace(" ", "-")
        rel = f"assets/categories/sub/{key}--{f}.jpg"
        if (ROOT / rel).exists():
            return rel
        hit = best.get(name)
        return hit[1] if hit else None

    parts = []
    for name, n in shelves:
        href_self = f"/deals/{key}/{slug(name)}/"
        gold = GOLD_TILES.get(href_self)
        tile = gold or tile_for(name)
        # The gold artwork already carries the shelf name in lettering. A
        # caption under it would read the title twice, so a gold tile gets
        # the count alone, as a small badge, and the link carries the name
        # for a screen reader through aria-label below.
        # The name rides along on a gold tile too, hidden while the artwork
        # is showing and revealed by .noimg if the picture ever fails. A
        # tile that loses its image must fall back to a readable name, never
        # to an empty box.
        cap = (f'<span class="shelf-tile-cap gold-cap">'
               f'<b class="gold-fallback">{esc(name)}</b><i>{n}</i></span>'
               if gold else
               f'<span class="shelf-tile-cap"><b>{esc(name)}</b>'
               f'<i>{n}</i></span>')
        # A repo tile is a relative path and needs the leading slash; a feed
        # photograph is already an absolute URL and must not get one, or it
        # becomes /https://... and every tile 404s.
        src = tile if (tile or "").startswith("http") else f"/{tile}"
        img = (f'<img src="{esc(src)}" alt="{esc(name)}" loading="lazy" '
               f'decoding="async" '
               f'onerror="this.closest(\'.shelf-tile\').classList.add(\'noimg\');'
               f'this.remove()">' if tile else "")
        # Built outside the f-string on purpose. A backslash inside an
        # f-string expression is a SyntaxError before Python 3.12, and CI
        # runs 3.11 while this workspace runs 3.13 -- so the version that
        # builds the pages accepted it and the version that publishes them
        # refused, which is the worst way round.
        here = " here" if current and name == current else ""
        aria_current = ' aria-current="page"' if here else ""
        parts.append(
            f'      <a class="shelf-tile{"" if tile else " noimg"}'
            f'{" gold" if gold else ""}{here}" '
            f'href="{esc(href_self)}" aria-label="{esc(name)}, {n} deals"'
            f'{aria_current}'
            f'>{img}{cap}</a>')
    chips = "\n".join(parts)
    strip = (
        '  <nav class="strip" aria-label="Shelves in this department">\n'
        '    <button class="strip-arrow left" type="button" aria-label="Scroll left">&lsaquo;</button>\n'
        f'    <div class="strip-rail">\n{chips}\n    </div>\n'
        '    <button class="strip-arrow right" type="button" aria-label="Scroll right">&rsaquo;</button>\n'
        '  </nav>')

    # The same shelves as ordinary links. The research is blunt about this:
    # essential content behind a sideways scroll gets missed, and a strip must
    # never be the only route in. It costs one line of HTML and Google reads it.
    plain = (
        '  <p class="note">Shelves here: '
        + " &middot; ".join(
            f'<a href="/deals/{esc(key)}/{slug(name)}/">{esc(name)}</a>'
            for name, _ in shelves)
        + "</p>")
    return strip, plain



def pin_bar(shown):
    """MJ's five pins as a filter bar, sitting under the subcategory strip.

    His layout, 20 Dec: subcategories on top, then "all deals Black Friday
    and that's all the categories of how good the deal is", then the
    products. You LAND on All Deals -- nothing to click to see everything --
    and a pin narrows the grid already on the page rather than sending you
    somewhere new. One page, one stream of products.

    They were section headers before, each over its own band. That split the
    page into four short rows and pushed the rest of the department down the
    screen. Everything funnels into one grid now.
    """
    # A pin that leads to an empty grid does not ship -- MJ's own rule from
    # the Electronics spec. But which pins can be filled is no longer known
    # when this page is built: Amazon's deals arrive in the browser, live,
    # and on 20 Dec that left /deals/toys and /deals/pets with no pins at all
    # while holding 30 and 79 Amazon deals respectively.
    #
    # So every level is rendered and the browser hides the ones that nothing
    # matches, once the live cards have landed. The server's count is kept as
    # a starting hint so the bar is right before any script runs.
    # MJ, 20 Dec: "All deals has everything inside it. Black Friday Steals
    # shows 50% off and up. Gold Deals shows 30 to 49. Black Friday Prices
    # shows 15 to 29. Each pin does only its own job."
    #
    # They were cumulative before, so Gold said "30 to 49% off" on the pin
    # and showed everything 30 and over -- the 50%-off Steals included. The
    # label promised a band and the filter gave a floor. Each pin now carries
    # the top of its band as well, and the top one has none.
    ceilings = {}
    floors = sorted((f for f, _s, _l in TIER_PINS), reverse=True)
    for n, f in enumerate(floors):
        ceilings[f] = None if n == 0 else floors[n - 1] - 1

    levels = []
    for floor, slug_, label in TIER_PINS:
        top = ceilings[floor]
        n = sum(1 for d in shown
                if d >= floor and (top is None or d <= top))
        levels.append((floor, top, slug_, label, n))

    out = ['  <nav class="pinbar" aria-label="How good the deal is">',
           '    <button class="pinb on" type="button" data-min="-1" '
           'aria-pressed="true" aria-label="All deals">'
           '<img src="/assets/badges/all-deals.png" alt="All Deals"></button>']
    for floor, top, slug_, label, n in levels:
        cap = "" if top is None else f' data-max="{top}"'
        out.append(f'    <button class="pinb" type="button" data-min="{floor}"{cap} '
                   f'aria-pressed="false" aria-label="{esc(label)}, {n} deals">'
                   f'<img src="/assets/badges/{slug_}.png" alt="{esc(label)}"></button>')
    out.append('    <p class="pincount" role="status"></p>')
    out.append('  </nav>')
    return "\n".join(out)


def tier_sections(items, card_of, already=()):
    """MJ's four pins as section headers, each over its own row of deals.

    Not stickers on products -- his words: the pins go where the Doorbusters
    band used to be. You land on the best deals, then each pin heads the band
    of deals that earned it.

    A pin is a claim, so a band only exists against a was-price the merchant
    actually gave us. No was-price, no band.

    `already` is what the landing grid at the top of the page has shown
    already. Without it the Steals band repeats the first row of the page
    word for word, which reads as a bug rather than as a section.
    """
    seen = set(already)
    buckets = {t: [] for _f, t, _a in TIER_PINS}
    for i in items:
        try:
            pp, oo = float(i.get("price") or 0), float(i.get("original_price") or 0)
        except (TypeError, ValueError):
            continue
        if not (pp > 0 and oo > pp):
            continue
        off = (oo - pp) / oo * 100
        for floor, slug_, _alt in TIER_PINS:
            if off >= floor:
                if id(i) not in seen:
                    buckets[slug_].append((off, i))
                break

    out = []
    for _floor, slug_, alt in TIER_PINS:
        rows = sorted(buckets[slug_], key=lambda r: -r[0])[:12]
        if len(rows) < 3:
            continue
        inner = "\n".join(card_of(i) for _o, i in rows)
        if not inner.strip():
            continue
        out.append(
            '  <section class="tier">\n'
            f'    <img class="tier-pin" src="/assets/badges/{slug_}.png" '
            f'alt="{alt}" loading="lazy" decoding="async">\n'
            f'    <div class="grid">\n{inner}\n    </div>\n'
            '  </section>')
    return "\n".join(out)


def live_offers(key):
    """How many unexpired offers this department has, and their store names."""
    global _OFFERS_CACHE
    if _OFFERS_CACHE is None:
        try:
            raw = json.loads((ROOT / "data" / "offers.json").read_text(encoding="utf-8"))
        except Exception:
            raw = []
        today = datetime.now(timezone.utc).date().isoformat()
        _OFFERS_CACHE = {}
        for o in raw:
            ends = o.get("ends")
            if ends and ends < today:
                continue
            _OFFERS_CACHE.setdefault(o.get("category"), []).append(o)
    return _OFFERS_CACHE.get(key, [])


def build(key, meta, items, all_depts, stamp, only_sub=None):
    """Write a department page, or one shelf of it when `sub` is given.

    MJ, 20 Dec, having tapped a shelf tile: "I just found a massive glitch.
    When I go into a shelf, I get back to the old version of the website."

    He was right. Shelf tiles pointed at /search?cat=X&sub=Y, which is the
    old search page: a different design, no deal pins, and no Amazon --
    because the Amazon script only ran on these pages. Tapping a shelf threw
    you out of the new site and back into the old one.

    Rather than write a second builder that would drift from this one, a
    shelf is this same page narrowed to one subcategory. Same glass, same
    pins, same live Amazon, same everything.
    """
    # NOTE: this function already uses `sub` as a loop variable further down,
    # when it lists the shelves at the foot of a department page. Naming the
    # parameter `sub` meant that loop overwrote it before the output path was
    # worked out, so every shelf of a department wrote to the same folder --
    # all of Electronics landed in deals/electronics/electric-rides, the last
    # shelf the loop touched. 237 pages written, 33 on disk.
    items = [i for i in items if fit(i)]
    # Keep the whole department before the shelf filter. The strip along the
    # top lists the OTHER shelves, and it is built from whatever is passed to
    # shelf_strip() -- so on a shelf page, where items has been cut down to
    # one shelf, it collapsed to nothing and the row vanished.
    # MJ, 21 Dec: "why did the top of the subcategories vanish? ... how do you
    # go back to the next subcategory?" There was no way: the only route on
    # was the browser's back button.
    dept_items = items
    if only_sub:
        items = [i for i in items
                 if (i.get("subcategory") or "").strip() == only_sub]
    checkable = []
    for i in items:
        p, o = num(i.get("price")), num(i.get("original_price"))
        if p and o and o > p:
            checkable.append((i, p, o, (o - p) / o * 100.0))

    # The gate. See THE INDEXABILITY GATE at the top of this file.
    _disc_ids = {id(i) for i, _, _, _ in checkable}
    substantive = [i for i in items
                   if id(i) in _disc_ids or _has_own_data(i.get("id"))]
    indexable = len(items) >= MIN_ITEMS and len(substantive) >= MIN_SUBSTANTIVE
    robots = ("index,follow,max-image-preview:large" if indexable
              else "noindex,follow")
    print(f"    {key:<20} {len(items):>4} items, {len(substantive):>4} substantive"
          f"  -> {'INDEX' if indexable else 'noindex (too thin)'}")

    median = statistics.median([d for _, _, _, d in checkable]) if checkable else None
    best = max((d for _, _, _, d in checkable), default=None)

    # Discounted items first, since they are what the page is for, then the
    # rest. Never random: a page that reorders itself every build asks Google
    # to re-evaluate it for no reason.
    disc = [i for i, _, _, _ in sorted(checkable, key=lambda x: -deal_score(*x[1:]))]
    disc_ids = {id(x) for x in disc}
    rest = sorted((i for i in items if id(i) not in disc_ids),
                  key=lambda i: (num(i.get("price")) or 0))
    combined = disc + rest
    shown = combined[:MAX_CARDS]

    # A department with 48+ real discounts (electronics, say) fills every
    # slot before a curated eBay or Amazon pick is ever reached, so a pick
    # never shows there -- not these earbud cases, not any pick, in any
    # department this crowded. Top up to a small guaranteed minimum only
    # when the normal cut left fewer than that; a department with room to
    # spare already carries its picks in `rest` and is left untouched.
    # Same cause: `source` is null on every pick, so this counted none of them
    # and the reserve never topped anything up.
    def _is_pick(i):
        return (i.get("source") in ("ebay", "amazon")
                or (not i.get("affiliate_url") and i.get("url")))
    picks_shown = sum(1 for i in shown if _is_pick(i))
    if picks_shown < PICK_RESERVE:
        more_picks = [i for i in combined[MAX_CARDS:]
                      if i.get("source") in ("ebay", "amazon")]
        top_up = more_picks[:PICK_RESERVE - picks_shown]
        if top_up:
            shown = shown[:MAX_CARDS - len(top_up)] + top_up

    # JOB 5, 22 Dec: the rest of the shelf, not thrown away.
    #
    # `shown` is combined[:MAX_CARDS], and everything past it used to be
    # discarded before any card was built. That was invisible because most
    # shelves hold fewer than 48 -- but 9 of them hold more, and between them
    # 926 products could not be reached from their own shelf at all.
    # Beauty/Fragrance alone hid 433 of 493. Those products have deal pages
    # and sit in the sitemap, so Google could reach them and a shopper
    # browsing the shelf could not.
    #
    # So cards are now built for the overflow too and written beside the page
    # as JSON, and js/shelf-more.js appends them as the shopper scrolls. The
    # first page stays inline exactly as before, which is what keeps first
    # paint fast, keeps the markup crawlable, and keeps the shelf usable with
    # no JavaScript at all.
    #
    # A ceiling, because "all of them" is not a plan: 480 is ten pages of 48.
    # Past that a shelf needs splitting, not a longer scroll.
    OVERFLOW_MAX = 480
    overflow_items = combined[MAX_CARDS:OVERFLOW_MAX]

    cards = []
    card_offs = []
    overflow_cards = []

    card_html = {}
    for i in list(shown) + list(overflow_items):
        p, o = num(i.get("price")), num(i.get("original_price"))
        title = i.get("title") or "Deal"
        # Catalogue products have a deal page of their own, built by
        # build-deal-pages.py. The curated eBay and Amazon picks do NOT -- deal
        # pages are generated from catalog.json alone. Linking them to
        # /deal/<slug> would point every one of those cards at a 404, which is
        # the exact class of mistake that put phantom URLs in Google in
        # November. So an item that carries an offsite_url links straight out.
        # The guard below used to read offsite_url alone. Not one eBay pick
        # carries that field: all 1,731 keep their link in `url`, and `source`
        # is null on every one of them. So the guard never fired, every pick
        # card linked to /deal/<slug>-<id>, and build-deal-pages.py had built
        # no such page -- 898 dead internal links, 54 of which Google had
        # found and reported as "Not found (404)" by 3 Dec 2026. Exactly the
        # phantom-URL mistake the comment above warns about, reintroduced
        # through a field name.
        #
        # affiliate_url is the dependable test: all 2,269 catalogue products
        # have it and none has `url`; the picks are the precise inverse. A
        # missing `source` can no longer produce a dead link.
        offsite = i.get("offsite_url") or (
            i.get("url") if not i.get("affiliate_url") else None)
        href = offsite or f"/deal/{slug(title)}-{i.get('id')}"
        rel = (' target="_blank" rel="sponsored nofollow noopener"'
               if offsite else '')
        img = i.get("image") or ""
        shot = (f'<img src="{esc(img)}" alt="{esc(title)}" loading="lazy" '
                f'onerror="this.closest(\'.card\').style.display=\'none\'">'
                if img else "")
        badge = (f'<span class="off">{(o - p) / o * 100:.0f}% off</span>'
                 if p and o and o > p else "")
        was = f'<span class="was">{money(o)}</span>' if p and o and o > p else ""
        # No photo means no white slab. Amazon items carry no stored image,
        # by Amazon's own licence terms, and the picture area stayed white --
        # so the top row of a department read as three broken cards. Without a
        # photo the card is simply a text card on the page's own glass, and
        # the discount badge moves in beside the name.
        shot_block = (f'<div class="shot">{shot}{badge}</div>' if shot
                      else '')
        name_badge = '' if shot else badge
        pct = int((o - p) / o * 100) if (p and o and o > p) else -1
        # data-price and data-store are what the side Filters rail reads.
        # Both are already known here, so the rail filters on real values
        # rather than anything parsed back out of the rendered text.
        _dp = f' data-price="{p:.2f}"' if p else ''
        _ds = f' data-store="{esc(i.get("store") or "")}"'
        # MJ, 22 Dec: a card "has to have a time where it was verified".
        # js/ebf-card.js reads data-verified and writes "Price checked 2
        # hours ago" under the title -- but it can only read what the
        # markup carries, and these static cards carried nothing. All
        # 3,016 of them across 107 shelf pages said nothing about when
        # the price was last confirmed, while the Amazon cards built in
        # the browser said it on every one.
        #
        # The catalogue has had last_verified on every product all
        # along; nobody was passing it through.
        # eBay picks carry the same fact under a different name. eBay's own
        # API licence gives listing data a six-hour window, so saying when it
        # was read matters more here, not less.
        _verified = i.get("last_verified") or i.get("checked") or ""
        _dv = f' data-verified="{esc(_verified)}"' if _verified else ''
        # Which shelf this product sits on, so the subcategory strip can
        # narrow the grid in place. Absent when the type has no home yet --
        # see data/ptype-shelf.json, where unplaced types are reported rather
        # than filed somewhere plausible.
        _sub = shelf_slug_of(i)
        _dsub = f' data-sub="{esc(_sub)}"' if _sub else ''
        _card = f"""      <a class="card{'' if shot else ' noshot'}" data-off="{pct}"{_dp}{_ds}{_dv}{_dsub} href="{esc(href)}"{rel}>
        {shot_block}
        <div class="info">
          {name_badge}
          <div class="name">{esc(title)}</div>
          <div class="store">{esc(i.get('store') or '')}</div>
          <div class="price">{money(p) if p else ''}{was}</div>
        </div>
      </a>"""
        # The loop now walks the first page AND the overflow, so each card
        # goes to the list it belongs in. Only `cards` is rendered inline;
        # `overflow_cards` is written to JSON and fetched on scroll.
        if len(cards) < len(shown):
            cards.append(_card)
            card_offs.append(pct)
        else:
            overflow_cards.append(_card)
        card_html[id(i)] = _card

    # Always the department, never the single shelf, so the row is the same
    # on a shelf page as on the department page and a shopper can step
    # straight to the next shelf.
    strip_html, shelf_links = shelf_strip(key, dept_items, current=only_sub)

    # The band belongs to a SHELF, not a department. A department page has its
    # own stock and is not short of anything, and emitting the markup there
    # left 33 pages carrying a section the script only removed again at
    # runtime -- dead weight in the HTML and one more thing to go wrong.
    subcat_band = """  <!-- Amazon stock for this shelf, fetched live. Hidden until it has
       something; js/subcat-amazon.js removes the whole band if the feed is
       silent or thin, so a heading never stands over nothing.

       24 Dec: 326 of 402 shelves were empty while 12,331 discounted Amazon
       products sat in the database. This does not touch the pins, the
       subcategory strip, the cards or the page's own stock -- MJ: "don't
       break the pins or change the designs. I like the way it is." -->
  <section class="subcat-amazon" hidden>
    <h2>More in this aisle</h2>
    <p class="sub">Live from Amazon, best discounts first. Prices and stock
       are checked the moment this page opens.</p>
    <div id="subcat-amazon-body"></div>
  </section>
""" if only_sub else ""

    # The landing grid already showed these; a band must not repeat them.
    shown_ids = [id(i) for i in items][:12]
    tiers_html = tier_sections(items, lambda i: card_html.get(id(i), ""),
                               already=shown_ids)

    figs = [f'<div class="fig"><b>{len(items):,}</b><span>deals tracked here</span></div>']
    if checkable:
        figs.append(f'<div class="fig"><b>{len(checkable)}</b>'
                    f"<span>with a previous price</span></div>")
        figs.append(f'<div class="fig"><b>{median:.0f}%</b>'
                    f"<span>typical real discount</span></div>")
        figs.append(f'<div class="fig"><b>{best:.0f}%</b>'
                    f"<span>biggest checked saving</span></div>")

    if checkable:
        arith = (f"<p>Of the {len(items):,} deals we are tracking in this "
                 f"department, <strong>{len(checkable)}</strong> arrived with a "
                 f"previous price we could check. Among those the middle of the "
                 f"pack is <strong>{median:.0f}% off</strong>. The rest may well "
                 f"be good prices, but nothing came with them to compare "
                 f"against, so we will not call them discounts.</p>")
    elif not items:
        # 558 shelf pages hold no products at all, and the branch below read
        # "We are tracking 0 deals in this department. None of them arrived
        # with a previous price" -- true in the way that a sentence about an
        # empty set is true, and useless to a shopper who has just tapped a
        # shelf and found nothing. Say what is actually the case, and give a
        # way onward rather than a statistic about nothing.
        _where = f"/deals/{key}/" if only_sub else "/search.html"
        _what = "the rest of this department" if only_sub else "every deal we have"
        arith = (f"<p>Nothing is in stock on this shelf at the moment. Shelves "
                 f"fill as deals arrive, so this one is worth another look "
                 f"later &mdash; in the meantime, "
                 f'<a href="{_where}">see {_what}</a>.</p>')
    else:
        arith = (f"<p>We are tracking {len(items):,} deals in this department. "
                 f"<strong>None of them arrived with a previous price</strong>, "
                 f"so there is nothing here we can honestly call a discount "
                 f"&mdash; only a price. That is worth knowing, and it is why "
                 f"we say so rather than printing a percentage.</p>")

    # The partner offers, rendered HERE rather than linked to.
    #
    # They used to render only on /search.html?cat=X, and the host redirects
    # every ?cat= URL to this page -- so for as long as that rule has existed,
    # not one offer card has ever been reachable by anybody. A 40% pet sale
    # ending this weekend was sitting in a place with no route to it. They are
    # server-rendered into the hub now, which is the page shoppers actually
    # land on and the one Google indexes.
    offers_here = live_offers(key)
    if offers_here:
        tiles = []
        for o in offers_here:
            ends = o.get("ends")
            when = ""
            # Several hand-written blurbs already end with "Ends 6 December."
            # Printing the date line as well says it twice in two different
            # styles, which looks like a mistake because it is one.
            blurb_has_date = re.search(r"\bends\b", o.get("blurb", ""), re.I)
            if ends and not blurb_has_date:
                try:
                    d = datetime.strptime(ends, "%Y-%m-%d")
                    left = (d.date() - datetime.now(timezone.utc).date()).days
                    if 0 <= left <= 14:
                        when = (f'<span style="display:block;margin-top:8px;font-size:12px;'
                                f'color:#f0c475">Ends {d.strftime("%-d %B")}</span>')
                except ValueError:
                    when = ""
            # A card whose copy adds nothing beyond its headline shows the
            # headline alone rather than an empty line under it.
            blurb = o.get("blurb", "").strip()
            blurb_line = (
                f'<span style="display:block;font-size:13.5px;line-height:1.5">'
                f'{esc(blurb)}</span>' if blurb else '')
            tiles.append(
                f'      <a href="{esc(o.get("url", ""))}" target="_blank" '
                f'rel="sponsored nofollow noopener" '
                f'style="display:block;background:linear-gradient(158deg,rgba(84,64,40,.56),rgba(50,38,27,.52));backdrop-filter:blur(14px);border:1px solid rgba(232,192,114,.42);'
                f'border-radius:14px;padding:16px 18px;text-decoration:none;color:#e3d9cb">'
                f'<span style="display:block;font-size:12px;letter-spacing:.04em;'
                f'text-transform:uppercase;color:#9b8f7d">{esc(o.get("store", ""))}</span>'
                f'<strong style="display:block;margin:6px 0 6px;font-size:17px;color:#f4d18b;'
                f'font-family:\'Playfair Display\',Georgia,serif">{esc(o.get("headline", ""))}</strong>'
                f'{blurb_line}{when}'
                f'<span style="display:block;margin-top:10px;font-size:13px;font-weight:600;'
                f'color:#e9bf72">{esc(o.get("cta", "Visit store"))} &rarr;</span></a>')
        offer_line = (
            '  <section style="margin:22px 0 10px">\n'
            '    <h2 style="font-size:15px;margin:0 0 12px;color:#e3d9cb;font-weight:600">'
            'Offers from our partners</h2>\n'
            '    <div style="display:grid;gap:14px;'
            'grid-template-columns:repeat(auto-fit,minmax(265px,1fr))">\n'
            + "\n".join(tiles) + '\n    </div>\n  </section>'
        )
    else:
        offer_line = ""

    # Ten products behind every shelf: ours first, then eBay, then Amazon
    # names. build-category-fillers.py already worked out which is which.
    shelf_line = ""
    # One real photograph per shelf, taken from this department's own
    # products. The best-discounted item with a picture wins, so the tile
    # shows the shelf at its most worth opening rather than whatever
    # happened to be first in the feed.
    SUB_SHOT = {}
    _best = {}
    for _i in items:
        _s = (_i.get("subcategory") or "").strip()
        _im = _i.get("image")
        if not _s or not _im:
            continue
        _p, _o = _i.get("price"), _i.get("original_price")
        _off = ((_o - _p) / _o * 100) if (_p and _o and _o > _p) else -1
        if _off > _best.get(_s, -2):
            _best[_s] = _off
            SUB_SHOT[_s] = _im
    subs = SHELVES.get(key, [])
    if subs:
        tiles_s = []
        # One tile per destination. SHELVES carries "TVs & Home Theater" twice
        # for electronics, which put the same href in the grid twice -- the
        # only duplicate among 1,276 tiles on the 33 pages. Deduping on the
        # href rather than on the display name is deliberate: the name is what
        # collided once already, and the href is what a tap actually opens.
        _seen_href = set()
        for sub in subs:
            f = FILLERS.get("%s|%s" % (key, sub), {})
            ours = f.get("own_products", 0)
            eb = len(f.get("ebay", {}).get("listings", []))
            if ours >= 10:
                note = "%d deals" % ours
            elif ours and eb:
                note = "%d of ours, %d on eBay" % (ours, eb)
            elif ours:
                note = "%d deal%s" % (ours, "" if ours == 1 else "s")
            elif eb:
                note = "%d on eBay" % eb
            else:
                note = "at our partners"
            # A shelf we stock gets its own page in this design. A shelf
            # that is only a door to a partner has no page of ours to open,
            # so it keeps the search route -- linking it to a page that was
            # never written is a dead end for a shopper and a 404 for
            # Googlebot, which is how Sports Memorabilia broke this build.
            stocked = sub in SHELF_PAGES.get(key, set())
            href = ("/deals/%s/%s/" % (key, slug(sub)) if stocked
                    else "/search?cat=%s&amp;sub=%s" % (key, quote(sub)))
            # A real photograph of something actually on this shelf. Our own
            # catalogue first; a partner listing's picture if we stock none.
            # Amazon rows carry no stored image by Amazon's own licence, so
            # they can never supply one -- a shelf that is Amazon-only keeps
            # the plain tile rather than borrowing an unrelated photo.
            # MJ's own designed tile first -- it is his artwork and it is
            # what the strip already uses. Then the shelf's best real
            # product photograph, then a partner listing's.
            # The gold artwork wins over everything: it is the tile MJ drew
            # for exactly this href, and it is matched on the full href, not
            # on the shelf's display name.
            if href in _seen_href:
                continue
            _seen_href.add(href)
            _gold_rel = GOLD_TILES.get(href, "")
            pic = ("/" + _gold_rel) if _gold_rel else ""
            _gold_here = bool(pic)
            _f = sub.lower().replace(" & ", "-and-").replace(" ", "-")
            _rel = "assets/categories/sub/%s--%s.jpg" % (key, _f)
            if not pic:
                pic = ("/" + _rel) if (ROOT / _rel).exists() else ""
            if not pic:
                pic = SUB_SHOT.get(sub) or ""
            if not pic:
                for L in (f.get("ebay", {}).get("listings", []) or []):
                    if L.get("img"):
                        pic = L["img"]
                        break
            if pic:
                tiles_s.append(
                    '      <a class="shelf shot-tile%s" href="%s" aria-label="%s">'
                    '<span class="sh-pic"><img src="%s" alt="%s" loading="lazy" '
                    'onerror="this.closest(\'.shelf\').classList.remove(\'shot-tile\')">'
                    '</span>%s</a>'
                    % (" gold" if _gold_here else "", href, esc(sub),
                       esc(pic), esc(sub),
                       # Gold artwork carries the shelf name in its lettering,
                       # so printing the name under it would say it twice.
                       ('<span class="sh-cap gold-cap"><span>%s</span></span>'
                        % note) if _gold_here else
                       ('<span class="sh-cap"><b>%s</b><span>%s</span></span>'
                        % (esc(sub), note))))
            else:
                # No photo of our own for this shelf. Most shelves are now
                # Amazon-only and Amazon's pictures cannot be written into a
                # committed page -- an image link is Product Advertising
                # Content and may be cached 24 hours, not for ever in a
                # public repo. So the tile names the shelf it needs and the
                # script at the foot of the page fills it from the live feed
                # at view time. If that never runs the tile is the plain one
                # it has always been.
                tiles_s.append(
                    '      <a class="shelf" href="%s" data-shelfpic="%s">'
                    '<b>%s</b><span>%s</span></a>'
                    % (href, esc(sub), esc(sub), note))
        shelf_line = (
            '  <section class="shelves">\n'
            '    <h2>Everything inside %s</h2>\n'
            '    <div class="shelf-grid">\n%s\n    </div>\n  </section>'
            % (esc(meta["name"]), "\n".join(tiles_s)))

    others = " &middot; ".join(
        f'<a href="/deals/{k}/">{esc(v["name"])}</a>'
        for k, v in sorted(all_depts.items(), key=lambda x: x[1]["name"])
        if k != key
    )
    crumb = {
        "@context": "https://schema.org", "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Home", "item": f"{SITE}/"},
            {"@type": "ListItem", "position": 2, "name": "Departments",
             "item": f"{SITE}/categories"},
            {"@type": "ListItem", "position": 3, "name": meta["name"]},
        ],
    }
    itemlist = {
        "@context": "https://schema.org", "@type": "ItemList",
        "name": meta["heading"], "numberOfItems": len(shown),
        "itemListElement": [
            {"@type": "ListItem", "position": n,
             # A hand-picked listing has no deal page of its own; its card
             # links straight to the retailer. Pointing the list at
             # /deal/<slug> gave search engines 51 links that answer 404
             # (1 Jan 2027). Same link the card uses.
             "url": i.get("offsite_url") or f"{SITE}/deal/{slug(i.get('title') or 'deal')}-{i.get('id')}",
             "name": (i.get("title") or "Deal")[:110]}
            for n, i in enumerate(shown, 1)
        ],
    }

    # A brand that named its own disclosure gets it on the page its products
    # are on, so that page can be submitted as the campaign's content link.
    _disc = []
    for (_d, _s), _texts in CAMPAIGN_DISCLOSURES.items():
        if _d != key:
            continue
        if only_sub and _s != only_sub:
            continue
        for _text, _brands in _texts.items():
            _disc.append(f'    <span class="brand-note">{esc(" and ".join(sorted(set(_brands))))}: '
                         f'{esc(_text)}</span>')
    brand_disclosure = "\n".join(_disc)

    sub_attr = f' data-sub="{esc(only_sub)}"' if only_sub else ""
    # The key js/subcat-amazon.js asks deals_live for (catalog_items.shelves,
    # written by stamp-product-types.py). Only on a subcategory page: a
    # department page has its own stock and is not short of anything.
    if only_sub:
        sub_attr += f' data-subcat="{esc(key)}/{esc(slug(only_sub))}"'
    # Job 5: where the rest of this shelf lives, and how many there are. Both
    # on the body so shelf-more.js needs no lookup table, and the count is
    # there so a page with no overflow can skip the fetch entirely rather
    # than requesting a file that does not exist.
    more_attr = (f' data-more="{len(overflow_cards)}"' if overflow_cards else "")
    out_dir = (OUT / key / slug(only_sub)) if only_sub else (OUT / key)
    page_url = f"{SITE}/deals/{key}/" + (f"{slug(only_sub)}/" if only_sub else "")
    page_title = f"{only_sub} deals" if only_sub else meta["heading"]
    crumb_tail = (f'<a href="/deals/{key}/">{esc(meta["name"])}</a> '
                  f'&rsaquo; {esc(only_sub)}') if only_sub else esc(meta["name"])

    checked = stamp.strftime("%d %B %Y")
    desc = (f"{meta['lead']} {len(items):,} tracked, "
            f"{len(checkable)} with a verifiable previous price. "
            f"Checked {checked}.")[:300]

    body = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{esc(page_title)} &mdash; Everyday Black Friday</title>
<meta name="description" content="{esc(desc)}">
<link rel="canonical" href="{page_url}">
<meta name="robots" content="{robots}">
<link rel="icon" type="image/png" href="/assets/favicon-32.png">
<meta property="og:type" content="website">
<meta property="og:title" content="{esc(page_title)}">
<meta property="og:description" content="{esc(desc)}">
<meta property="og:url" content="{page_url}">
<meta property="og:site_name" content="Everyday Black Friday">
<meta property="og:image" content="{SITE}/assets/hero-ebf.png">
<meta name="twitter:card" content="summary_large_image">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&family=Playfair+Display:wght@600;700&display=swap" rel="stylesheet">
<style>{CSS}{PINBAR_CSS}</style>
<link rel="stylesheet" href="/css/stage.css?{_v("css/stage.css")}">
<link rel="stylesheet" href="/css/ebf-card.css?v=46f502f3">
<!-- The showroom hallway. It belongs behind these pages exactly as it
     does behind the rest of the site -- flat black here while every
     other page has the room behind it is the thing that looks wrong. -->
<script src="/js/hallway.js?{_v("js/hallway.js")}" defer></script>
{page_shell.overlay_tags()}
{subscribe_block.head_tags()}
<script type="application/ld+json">{json.dumps(crumb, ensure_ascii=False)}</script>
<script type="application/ld+json">{json.dumps(itemlist, ensure_ascii=False)}</script>
</head>
<body data-dept="{key}"{sub_attr}{more_attr}>
<div class="wrap">
  <header class="top">
    <a href="/" aria-label="Everyday Black Friday &mdash; Home"><img src="/assets/logo-ebf-128.png" alt="Everyday Black Friday"></a>
    <a class="home" href="/">&larr; All deals</a>
  </header>

  <p class="crumb"><a href="/">Home</a> &rsaquo; <a href="/categories">Departments</a> &rsaquo; {crumb_tail}</p>

  <h1>{esc(page_title)}</h1>
  <div class="updated">Prices checked {checked}</div>

  <!-- MJ, 7 Dec: "there shouldn't be like a message right by the
       beginning... if there's a message, it's on the bottom." A shopper
       opening a category came for the products, so the products are the
       first thing. The sentence that used to sit here is below the grid. -->
{strip_html}

<!-- MJ, 21 Dec: "you put the pins on bottom instead of all the way on the
     top of the page ... underneath is meant to be the pins."
     The pins are how a shopper picks a department apart, so they come first,
     directly under the subcategory strip. On 20 Dec I put the shelf grid
     above them and he saw the pins pushed below a block of tiles -- the pins
     are the control, the tiles are a list, and the control goes first. -->
{pin_bar(card_offs[:MAX_CARDS])}

{shelf_line if not only_sub else ""}

  <div class="shoprow">
  <aside class="frail filter-col" id="frail" hidden>
    <h2>Filters</h2>
    <div class="fgroup" id="fprice"></div>
    <div class="fgroup" id="fstore"></div>
    <button class="fclear" id="fclear" type="button" hidden>Clear filters</button>
  </aside>
  <div class="gridwrap">
  <div class="grid" id="deals">
{chr(10).join(cards[:MAX_CARDS])}
  </div>

  <p class="nohits" hidden>No deals at that level in this department right now.
     Tap <strong>All Deals</strong> to see everything again.</p>
  </div>
  </div>

{shelf_line if only_sub else ""}

{shelf_links}

  <p class="standfirst">{meta['lead']}</p>

  <!-- Everything below is reading, and it sits under the products because
       that is what a shopper came for. It is set small and quiet on purpose:
       it used to open the page in full-size white text, which pushed the
       products off the first screen entirely. -->
  <div class="readmore">
    <div class="figs">
{chr(10).join('      ' + f for f in figs)}
    </div>
    <p class="note">Computed from our own catalogue when this page was built.</p>

    {arith}

{meta['body']}
  </div>

  <!-- The partner message lives at the bottom. MJ, twice: if there is a
       message, it goes on the bottom. It used to sit between the title and
       the products on every department. -->
{offer_line}

{subcat_band}  <p class="others"><strong>Shopping for one thing?</strong>
     <a href="/type/">Browse by product type</a> &mdash; crib, blender, dog
     bed &mdash; and see our cheapest one of exactly that.</p>

  <p class="others"><strong>Other departments:</strong> {others}</p>

{subscribe_block.block()}

  <footer>
    &copy; {stamp.year} Everyday Black Friday &middot;
    <a href="/standards.html">Our standards</a> &middot;
    <a href="/privacy.html">Privacy</a><br>
    As an Amazon Associate and affiliate partner we earn a commission when you
    buy through our links, at no extra cost to you. That never changes which
    deals appear here or what the numbers above say.
    <!-- Required verbatim by the Amazon Associates Program Operating
         Agreement, clause 2(k), on every page where Product Advertising
         Content appears. Fifteen pages carried Amazon links on 20 Dec and
         not one carried this. -->
    <span class="amz-note">CERTAIN CONTENT THAT APPEARS ON THIS SITE COMES
    FROM AMAZON. THIS CONTENT IS PROVIDED &lsquo;AS IS&rsquo; AND IS SUBJECT
    TO CHANGE OR REMOVAL AT ANY TIME.</span>
{brand_disclosure}
  </footer>
</div>
{subscribe_block.script_tag()}
<script src="/js/deal-score.js?{_v("js/deal-score.js")}" defer></script>
<script src="/js/shelf-more.js?{_v("js/shelf-more.js")}" defer></script>
<script src="/js/amazon-feed.js?v=16c597e3" defer></script>
<!-- Hides a card whose Amazon deal has actually ended, checked live when
     the page opens. It retires a card ONLY on proof -- out of stock, or
     the price climbed back up -- and refuses the whole pass if the feed
     looks unwell, so a glitch can never empty a shelf. See the comment
     at the top of js/deal-swap.js. -->
<script src="/js/deal-swap.js?v=5b43e37d" defer></script>
<script src="/js/amazon-live.js?{_v("js/amazon-live.js")}" defer></script>
<script src="/js/subcat-amazon.js?{_v("js/subcat-amazon.js")}" defer></script>
{PAGE_JS}<script src="/js/ebf-card.js?v=76d563f3" defer></script><script src="/js/keep-fresh.js?v=05c1b984" defer></script><script src="/js/deal-timer.js?v=41437134" defer></script><script src="/js/rotate.js?v=6b1bf0c4" defer></script>
</body>
</html>
"""
    d = out_dir
    d.mkdir(parents=True, exist_ok=True)
    io.open(d / "index.html", "w", encoding="utf-8", newline="").write(body)

    # Job 5: the rest of the shelf, next to the page that needs it. Written in
    # pages of 40 so the fetch is bounded however long the shelf gets -- a
    # single file of 432 cards would just move the weight rather than remove
    # it. more.json is a tiny index; the pages themselves are page-1.json up.
    more_dir = d / "more"
    if overflow_cards:
        more_dir.mkdir(parents=True, exist_ok=True)
        PAGE = 40
        pages = [overflow_cards[i:i + PAGE]
                 for i in range(0, len(overflow_cards), PAGE)]
        io.open(more_dir / "more.json", "w", encoding="utf-8",
                newline="").write(json.dumps(
                    {"total": len(overflow_cards), "pages": len(pages),
                     "per_page": PAGE}, indent=1) + "\n")
        for n, chunk in enumerate(pages, 1):
            io.open(more_dir / f"page-{n}.json", "w", encoding="utf-8",
                    newline="").write(json.dumps({"cards": chunk}) + "\n")
        # A shelf that SHRANK but still overflows used to keep its old tail.
        # The branch below only fires when the overflow reaches zero, so going
        # from 7 pages to 6 left page-7.json sitting there: 14 such files held
        # 224 cards across 12 departments, and 44 of those cards pointed at
        # deal pages that no longer exist. shelf-more.js stops at more.json's
        # `pages`, so a shopper never saw them -- but anyone "fixing" the count
        # to match the files on disk would have published 44 clickable 404s.
        # Deleting the tail is the fix; raising the count is the trap.
        for stale in more_dir.glob("page-*.json"):
            try:
                if int(stale.stem.split("-")[1]) > len(pages):
                    stale.unlink()
            except (ValueError, IndexError, OSError):
                pass
    elif more_dir.exists():
        # The shelf shrank below the first page. Leaving stale pages behind
        # would have shelf-more.js serve products that are no longer in the
        # catalogue, which is the 3-4 Dec bug in a new place.
        for stale in sorted(more_dir.glob("*.json")):
            stale.unlink()
        try:
            more_dir.rmdir()
        except OSError:
            pass
    return len(items), len(checkable), len(shown)


EBAY_PICKS = ROOT / "data" / "ebay-picks.json"
AMAZON_PICKS = ROOT / "data" / "amazon-picks.json"


SHELF_PAGES: dict = {}          # dept -> {shelf names that get a page}


def shelves_with_pages(key, dept_items) -> set:
    """Exactly the shelves this run writes a page for.

    The link and the page were decided from two different sources before:
    the link from the fillers file's own_products, the page from the
    catalogue plus Amazon. They disagreed on collectibles-art's Sports
    Memorabilia -- the fillers file counted stock the catalogue does not
    have -- so the page linked to a shelf that was never built. Twice,
    because the first fix changed only one of the two sources.
    """
    counts = {}
    for i in dept_items:
        sb = (i.get("subcategory") or "").strip()
        if sb:
            counts[sb] = counts.get(sb, 0) + 1
    for sb, n in AMAZON_SHELVES.get(key, {}).items():
        counts[sb] = counts.get(sb, 0) + n
    return {sb for sb, n in counts.items() if n >= 1}


def _amazon_shelves() -> dict:
    """How many Amazon ASINs sit on each shelf, read from our own decisions.

    Only ASINs and the shelf we chose live in the repo; the products
    themselves are fetched live. That is enough to know a shelf deserves a
    page.
    """
    out: dict = {}
    f = ROOT / "data" / "amazon-asins.json"
    if not f.exists():
        return out
    try:
        doc = json.loads(f.read_text(encoding="utf-8"))
    except ValueError:
        return out
    for row in doc.get("asins", []):
        dept, sub = row.get("category"), (row.get("subcategory") or "").strip()
        if dept and sub:
            out.setdefault(dept, {})
            out[dept][sub] = out[dept].get(sub, 0) + 1
    return out


AMAZON_SHELVES = _amazon_shelves()


def extra_picks() -> list:
    """The curated eBay and Amazon listings, in the catalogue's own shape.

    These never reach catalog.json -- that file is built from the network
    product feeds, and these are individual listings chosen by hand. But they
    are real stock in real departments, and leaving them out is why
    /deals/shoes/, /deals/tools/ and /deals/appliances/ answered 404 while
    sitting on twelve listings each.

    Two different sets of rules apply, and they are not interchangeable:

      eBay    photo, title and price all go on the page. eBay permits it.
      Amazon  NAME AND LINK ONLY from Amazon itself. No price, ever, and
              never an image hosted on Amazon's own CDN -- copying an
              Amazon price or hotlinking an Amazon image is what gets an
              Associates account closed, and the account is worth more
              than a prettier card. An amazon-picks.json entry MAY carry
              an "image" field, but only if it points at the brand's own
              site (e.g. a manufacturer's product-page photo on their own
              domain) -- never Amazon's. AMAZON_IMAGE_BLOCKLIST below is
              the hard check that enforces this at build time.

    Both get offsite_url, so the card renderer links them straight to the
    retailer instead of to a deal page that does not exist.
    """
    out = []

    AMAZON_IMAGE_BLOCKLIST = (
        "media-amazon.com", "images-amazon.com", "ssl-images-amazon.com",
        "m.media-amazon.com", "images-na.ssl-images-amazon.com",
        "amazon.com", "amazon.co", "amzn.to",
    )

    def safe_brand_image(url):
        """Only ever return an image URL that is NOT hosted by Amazon."""
        if not url:
            return None
        low = url.lower()
        if any(bad in low for bad in AMAZON_IMAGE_BLOCKLIST):
            return None
        return url

    if EBAY_PICKS.exists():
        for e in json.loads(EBAY_PICKS.read_text(encoding="utf-8")):
            if not (e.get("id") and e.get("title") and e.get("url")):
                continue
            out.append({
                "id": e["id"],
                "title": e["title"],
                "price": e.get("price"),          # eBay price is allowed
                "image": e.get("img"),            # eBay image is allowed
                "store": "eBay",
                "category": e.get("category") or "other",
                "offsite_url": e["url"],
                "source": "ebay",
                "checked": e.get("checked"),
            })

    if AMAZON_PICKS.exists():
        for a in json.loads(AMAZON_PICKS.read_text(encoding="utf-8")):
            if not (a.get("asin") and a.get("name") and a.get("url")):
                continue
            out.append({
                "id": a["asin"],
                "title": a["name"],
                # No price, ever. Image only if it's not Amazon-hosted. See docstring.
                "image": safe_brand_image(a.get("image")),
                "store": a.get("store") or "Amazon",
                "category": a.get("category") or "other",
                "offsite_url": a["url"],
                "source": "amazon",
            })

    return out


def main() -> int:
    items = json.loads(CATALOG.read_text(encoding="utf-8"))
    if isinstance(items, dict):
        items = items.get("products") or items.get("items") or []

    picks = extra_picks()
    items = items + picks

    grouped: dict[str, list] = {}
    for i in items:
        grouped.setdefault(i.get("category") or "other", []).append(i)

    # MJ, night of 20 Dec: "you didn't even fill them up with Amazon products
    # because you didn't even make the subcategory for it."
    #
    # This gate counted only products in catalog.json. Amazon never appears
    # there -- its rows are read live and never stored, because the Associates
    # agreement forbids keeping them -- so three departments holding 1,180
    # Amazon products between them counted as zero and got no page at all:
    # home-improvement (378 ASINs), mens-grooming (382) and outdoors (420).
    # A shopper could not reach any of them.
    #
    # The ASINs themselves are ours to keep, so counting them here is both
    # legal and honest: the question MIN_ITEMS asks is "is there enough on
    # this shelf to be worth a page", and 378 products is a yes whoever
    # happens to be selling them.
    amazon_stock = collections.Counter()
    try:
        _asins = json.loads(
            (ROOT / "data" / "amazon-asins.json").read_text(encoding="utf-8"))
        for _a in _asins.get("asins", []):
            amazon_stock[(_a.get("category") or "").strip()] += 1
    except Exception as exc:                       # never fail the build on it
        print(f"  note: could not read amazon-asins.json ({exc});"
              f" departments judged on catalogue stock alone")

    def stock(k):
        return len(grouped.get(k, [])) + amazon_stock.get(k, 0)

    eligible = {k: DEPTS[k] for k in DEPTS if stock(k) >= MIN_ITEMS}
    skipped = [(k, stock(k)) for k in DEPTS if k not in eligible]
    unwritten = [k for k in grouped
                 if k not in DEPTS and len(grouped[k]) >= MIN_ITEMS]

    stamp = datetime.now(timezone.utc)
    OUT.mkdir(parents=True, exist_ok=True)

    n_eb = sum(1 for i in picks if i.get("source") == "ebay")
    n_am = sum(1 for i in picks if i.get("source") == "amazon")
    print(f"Building department hubs (minimum {MIN_ITEMS} products)")
    print(f"  catalogue {len(items) - len(picks):,} + eBay {n_eb} + "
          f"Amazon {n_am} = {len(items):,} items\n")
    for key in eligible:
        # A department eligible on Amazon stock alone has no catalogue
        # entry here at all, so this must not assume one.
        SHELF_PAGES[key] = shelves_with_pages(key, grouped.get(key, []))

    shelf_pages = 0
    for key, meta in sorted(eligible.items()):
        n, c, shown = build(key, meta, grouped.get(key, []), eligible, stamp)
        print(f"  /deals/{key+'/':14} {n:>5} tracked  {c:>4} checkable  "
              f"{shown:>3} shown")

        # ...and a real page for every shelf inside it, so tapping a tile
        # stays in this design instead of falling back to /search.
        # Count Amazon's shelves too. Its products are not in the catalogue
        # by design -- clause 2(h) keeps them out of this repo -- so counting
        # only catalogue rows gave 64 shelf pages when 230 shelves have
        # stock, and every Amazon-only shelf was left pointing at /search.
        subs = {sb: 1 for sb in SHELF_PAGES.get(key, set())}
        for sb, cnt in sorted(subs.items(), key=lambda kv: -kv[1]):
            # Every shelf that gets a TILE must get a PAGE. The two rules
            # disagreed on the first build: the strip shows a tile for any
            # shelf with stock, while this skipped anything under three, so
            # collectibles-art/sports-memorabilia had a tile pointing at a
            # page that was never written -- a dead end for a shopper and a
            # 404 for Googlebot. The gate caught it. One rule now: stock
            # means a tile and a page, both.
            if cnt < 1:
                continue
            build(key, meta, grouped.get(key, []), eligible, stamp, only_sub=sb)
            shelf_pages += 1
    # Remove shelf pages this run did not write.
    #
    # A shelf that loses its last product keeps its folder from the run
    # before, and that stale page keeps linking to whatever its siblings
    # were then. collectibles-art/wall-art-prints survived two threshold
    # changes that way, and its old copy was still linking to Sports
    # Memorabilia -- a page nothing builds any more. The gate caught the
    # dead link; the cause was the orphan, not the link.
    stale = 0
    for dept_dir in OUT.iterdir():
        if not dept_dir.is_dir():
            continue
        keep = {slug(sb) for sb in SHELF_PAGES.get(dept_dir.name, set())}
        for child in dept_dir.iterdir():
            if not child.is_dir() or child.name in keep:
                continue
            page = child / "index.html"
            # Only ever a shelf page of ours: a folder holding one
            # index.html and nothing else.
            if page.exists() and len(list(child.iterdir())) == 1:
                page.unlink()
                child.rmdir()
                stale += 1
                print(f"    removed stale shelf page /deals/{dept_dir.name}/{child.name}/")
    print(f"\n  {shelf_pages} shelf pages written under deals/"
          + (f", {stale} stale removed" if stale else ""))

    if skipped:
        print("\n  no page (too few products, a thin page is worse than none):")
        for k, n in skipped:
            print(f"    {k:14} {n} item(s)")
    if unwritten:
        print("\n  NOTE: these departments are big enough but have no editorial")
        print("  written for them yet, so they get no page. Add them to DEPTS:")
        for k in unwritten:
            print(f"    {k:14} {len(grouped.get(k, []))} items")

    # Tell the rest of the site which departments have a hub page, so a tile
    # or a link can open the real page instead of search.html?cat=... -- which
    # declares canonical -> /search and is therefore not indexable at all.
    # Written from what was actually built on this run, so a new department
    # becomes linkable the moment it has a page and never before.
    hubs = ROOT / "data" / "department-hubs.json"
    hubs.write_text(json.dumps(sorted(eligible), indent=1) + "\n",
                    encoding="utf-8")
    print(f"  wrote data/department-hubs.json with {len(eligible)} slugs")

    print(f"\nwrote {len(eligible)} hub pages into deals/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
