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
import json
import pathlib
import re
import statistics
import sys
from datetime import datetime, timezone

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

CATALOG = ROOT / "data" / "catalog.json"
OUT = ROOT / "deals"
SITE = "https://blackfridaydealseveryday.com"
ASSET_V = "v=20261124e"

# Below this, a "department" is a handful of products and an indexable page
# for it would be a thin page with a nicer URL. See the note above.
MIN_ITEMS = 20
MAX_CARDS = 48

UNFIT = ("vape", "bong", "hookah", "shisha", "e-cig", "dab rig", "smoking pipe",
         "sexy", "erotic", "lingerie", "sex toy", "vibrator", "dildo",
         "masturbat", "cock ring", "penis", "butt plug", "anal plug",
         "nipple clamp", "knife", "gun ", "ammo", "rifle", "pistol")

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
}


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
    return not any(w in blob for w in UNFIT)


CSS = """
  :root{ --bg:#0f0c08; --card:#1a1613; --gold:#d5a047; --gold2:#f4d18b;
         --ivory:#fff7e9; --text:#e3d9cb; --muted:#a89a8a; }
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
  .standfirst{font-size:18.5px;color:var(--ivory);margin-bottom:30px;}
  h2{font-family:'Playfair Display',Georgia,serif;color:var(--ivory);
     font-size:24px;font-weight:700;margin:40px 0 12px;}
  p,li{font-size:16px;}
  .figs{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));
        gap:13px;margin:22px 0 6px;}
  .fig{background:var(--card);border:1px solid rgba(213,160,71,.22);
       border-radius:16px;padding:16px 14px;text-align:center;}
  .fig b{display:block;font-family:'Playfair Display',Georgia,serif;
         color:var(--gold2);font-size:28px;line-height:1.1;margin-bottom:4px;}
  .fig span{font-size:12.5px;color:var(--muted);}
  .grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(212px,1fr));
        gap:16px;margin:22px 0 10px;}
  .card{background:var(--card);border:1px solid rgba(213,160,71,.22);
        border-radius:16px;overflow:hidden;text-decoration:none;
        color:var(--text);display:flex;flex-direction:column;}
  .card:hover{border-color:rgba(213,160,71,.5);}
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
  .callout{background:var(--card);border:1px solid rgba(213,160,71,.22);
           border-radius:16px;padding:18px 20px;margin:24px 0;}
  .callout strong{color:var(--gold2);}
  .note{font-size:13px;color:var(--muted);}
  .others{margin:34px 0 0;font-size:15px;}
  footer{margin-top:50px;padding-top:22px;
         border-top:1px solid rgba(213,160,71,.14);color:var(--muted);
         font-size:13px;}
  footer a{color:var(--muted);}
  @media(max-width:600px){ h1{font-size:30px;} .standfirst{font-size:17px;} }
"""


def build(key, meta, items, all_depts, stamp):
    items = [i for i in items if fit(i)]
    checkable = []
    for i in items:
        p, o = num(i.get("price")), num(i.get("original_price"))
        if p and o and o > p:
            checkable.append((i, p, o, (o - p) / o * 100.0))

    median = statistics.median([d for _, _, _, d in checkable]) if checkable else None
    best = max((d for _, _, _, d in checkable), default=None)

    # Discounted items first, since they are what the page is for, then the
    # rest. Never random: a page that reorders itself every build asks Google
    # to re-evaluate it for no reason.
    disc = [i for i, _, _, _ in sorted(checkable, key=lambda x: -x[3])]
    disc_ids = {id(x) for x in disc}
    rest = sorted((i for i in items if id(i) not in disc_ids),
                  key=lambda i: (num(i.get("price")) or 0))
    shown = (disc + rest)[:MAX_CARDS]

    cards = []
    for i in shown:
        p, o = num(i.get("price")), num(i.get("original_price"))
        title = i.get("title") or "Deal"
        # Catalogue products have a deal page of their own, built by
        # build-deal-pages.py. The curated eBay and Amazon picks do NOT -- deal
        # pages are generated from catalog.json alone. Linking them to
        # /deal/<slug> would point every one of those cards at a 404, which is
        # the exact class of mistake that put phantom URLs in Google in
        # November. So an item that carries an offsite_url links straight out.
        offsite = i.get("offsite_url")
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
        cards.append(f"""      <a class="card" href="{esc(href)}"{rel}>
        <div class="shot">{shot}{badge}</div>
        <div class="info">
          <div class="name">{esc(title)}</div>
          <div class="store">{esc(i.get('store') or '')}</div>
          <div class="price">{money(p) if p else ''}{was}</div>
        </div>
      </a>""")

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
    else:
        arith = (f"<p>We are tracking {len(items):,} deals in this department. "
                 f"<strong>None of them arrived with a previous price</strong>, "
                 f"so there is nothing here we can honestly call a discount "
                 f"&mdash; only a price. That is worth knowing, and it is why "
                 f"we say so rather than printing a percentage.</p>")

    others = " &middot; ".join(
        f'<a href="/deals/{k}/">{esc(v["name"])}</a>'
        for k, v in sorted(all_depts.items(), key=lambda x: x[1]["name"])
        if k != key
    )
    guide_links = "".join(
        f'<li><a href="/guides/{s}">{t}</a></li>' for s, t in meta["guides"]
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
             "url": f"{SITE}/deal/{slug(i.get('title') or 'deal')}-{i.get('id')}",
             "name": (i.get("title") or "Deal")[:110]}
            for n, i in enumerate(shown, 1)
        ],
    }

    checked = stamp.strftime("%d %B %Y")
    desc = (f"{meta['lead']} {len(items):,} tracked, "
            f"{len(checkable)} with a verifiable previous price. "
            f"Checked {checked}.")[:300]

    body = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{esc(meta['heading'])} &mdash; Everyday Black Friday</title>
<meta name="description" content="{esc(desc)}">
<link rel="canonical" href="{SITE}/deals/{key}/">
<meta name="robots" content="index,follow,max-image-preview:large">
<link rel="icon" type="image/png" href="/assets/favicon-32.png">
<meta property="og:type" content="website">
<meta property="og:title" content="{esc(meta['heading'])}">
<meta property="og:description" content="{esc(desc)}">
<meta property="og:url" content="{SITE}/deals/{key}/">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&family=Playfair+Display:wght@600;700&display=swap" rel="stylesheet">
<style>{CSS}</style>
<link rel="stylesheet" href="/css/stage.css?{ASSET_V}">
<script type="application/ld+json">{json.dumps(crumb, ensure_ascii=False)}</script>
<script type="application/ld+json">{json.dumps(itemlist, ensure_ascii=False)}</script>
</head>
<body>
<div class="wrap">
  <header class="top">
    <a href="/" aria-label="Everyday Black Friday &mdash; Home"><img src="/assets/logo-ebf-128.png" alt="Everyday Black Friday"></a>
    <a class="home" href="/">&larr; All deals</a>
  </header>

  <p class="crumb"><a href="/">Home</a> &rsaquo; <a href="/categories">Departments</a> &rsaquo; {esc(meta['name'])}</p>

  <h1>{meta['heading']}</h1>
  <div class="updated">Prices checked {checked}</div>
  <p class="standfirst">{meta['lead']}</p>

  <div class="figs">
{chr(10).join('    ' + f for f in figs)}
  </div>
  <p class="note">Computed from our own catalogue when this page was built.</p>

  {arith}

{meta['body']}
  <h2>What we are tracking right now</h2>
  <p>{len(shown)} of {len(items):,}, discounted ones first. Each links to its
  own page, where the live price and whatever history we have recorded sit.</p>

  <div class="grid">
{chr(10).join(cards)}
  </div>

  <h2>Worth reading first</h2>
  <ul>{guide_links}</ul>

  <p class="others"><strong>Other departments:</strong> {others}</p>

  <footer>
    &copy; {stamp.year} Everyday Black Friday &middot;
    <a href="/standards.html">Our standards</a> &middot;
    <a href="/privacy.html">Privacy</a><br>
    As an Amazon Associate and affiliate partner we earn a commission when you
    buy through our links, at no extra cost to you. That never changes which
    deals appear here or what the numbers above say.
  </footer>
</div>
</body>
</html>
"""
    d = OUT / key
    d.mkdir(parents=True, exist_ok=True)
    io.open(d / "index.html", "w", encoding="utf-8", newline="").write(body)
    return len(items), len(checkable), len(shown)


EBAY_PICKS = ROOT / "data" / "ebay-picks.json"
AMAZON_PICKS = ROOT / "data" / "amazon-picks.json"


def extra_picks() -> list:
    """The curated eBay and Amazon listings, in the catalogue's own shape.

    These never reach catalog.json -- that file is built from the network
    product feeds, and these are individual listings chosen by hand. But they
    are real stock in real departments, and leaving them out is why
    /deals/shoes/, /deals/tools/ and /deals/appliances/ answered 404 while
    sitting on twelve listings each.

    Two different sets of rules apply, and they are not interchangeable:

      eBay    photo, title and price all go on the page. eBay permits it.
      Amazon  NAME AND LINK ONLY. No price, no photo, ever. Copying an
              Amazon price or hotlinking an Amazon image is what gets an
              Associates account closed, and the account is worth more than
              a prettier card. amazon-picks.json carries no price or image
              field at all, which is deliberate -- there is nothing here to
              accidentally render.

    Both get offsite_url, so the card renderer links them straight to the
    retailer instead of to a deal page that does not exist.
    """
    out = []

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
                # No price and no image on purpose. See the docstring.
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

    eligible = {k: DEPTS[k] for k in DEPTS
                if len(grouped.get(k, [])) >= MIN_ITEMS}
    skipped = [(k, len(grouped.get(k, []))) for k in DEPTS if k not in eligible]
    unwritten = [k for k in grouped
                 if k not in DEPTS and len(grouped[k]) >= MIN_ITEMS]

    stamp = datetime.now(timezone.utc)
    OUT.mkdir(parents=True, exist_ok=True)

    n_eb = sum(1 for i in picks if i.get("source") == "ebay")
    n_am = sum(1 for i in picks if i.get("source") == "amazon")
    print(f"Building department hubs (minimum {MIN_ITEMS} products)")
    print(f"  catalogue {len(items) - len(picks):,} + eBay {n_eb} + "
          f"Amazon {n_am} = {len(items):,} items\n")
    for key, meta in sorted(eligible.items()):
        n, c, shown = build(key, meta, grouped[key], eligible, stamp)
        print(f"  /deals/{key+'/':14} {n:>5} tracked  {c:>4} checkable  "
              f"{shown:>3} shown")

    if skipped:
        print("\n  no page (too few products, a thin page is worse than none):")
        for k, n in skipped:
            print(f"    {k:14} {n} item(s)")
    if unwritten:
        print("\n  NOTE: these departments are big enough but have no editorial")
        print("  written for them yet, so they get no page. Add them to DEPTS:")
        for k in unwritten:
            print(f"    {k:14} {len(grouped[k])} items")

    print(f"\nwrote {len(eligible)} hub pages into deals/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
