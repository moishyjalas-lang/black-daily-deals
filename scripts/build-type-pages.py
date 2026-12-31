#!/usr/bin/env python3
"""A page per product type: click crib, see our best crib.

WHY THIS PAGE EXISTS
--------------------
A department hub answers "show me pet deals". Nobody shops that way. They want
a crib, or a blender, or a dog bed, and they want our best one without reading
48 cards. stamp-types.py now puts a type on every product, so that question can
finally be answered: this builds /type/<slug>/ for each type we actually stock.

WHAT IT MAY AND MAY NOT CLAIM
-----------------------------
Price logging began 29 Nov 2026. A percentage saving is only honest once there
are about 20 observed days inside a 30-day window -- that is the EU's Article
6a standard and it also satisfies FTC 16 CFR 233.1, and it is the rule the
research settled on. We are nowhere near 20 days, so:

  * NO percentages anywhere on this page.
  * NO strikethrough prices.
  * NO use of the merchant's own "was" price, which is the number PriceSpy
    found inflated on roughly 15% of Black Friday listings.

What it may say is what we actually know:

  "Lowest price we track"      the cheapest one we hold for this type, right now
  "Lowest since <date>"        this product has never been cheaper in OUR OWN
                               recorded history, and that history is long
                               enough to mean something (MIN_DAYS below)
  "Price held at $X since ..."  handled by price_history.py on the deal page

Every one of those is checkable against data/price-history.json. When the
history matures the percentage claims switch on by themselves, in one place,
by raising nothing more than a date check.

ONLY CONFIDENT TYPES GET A SLOT
-------------------------------
A product counts here only if its type was settled with the department in
agreement (ptype_status == "ok"). "provisional" products are real products but
their type is a weaker guess, so they are never allowed to BE the best deal for
a type -- that is the one place a wrong label would be read as a promise.

Run:
    python3 scripts/build-type-pages.py
"""
from __future__ import annotations

import html
import io
import json
import pathlib
import re
import sys
from datetime import date, datetime, timezone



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
import page_shell  # noqa: E402
from site_config import ORIGIN  # noqa: E402
import subscribe_block  # noqa: E402
import product_types as pt  # noqa: E402
from safe_write import write_html_stable, write_json_stable  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
OUT = ROOT / "type"
SITE = ORIGIN

POOLS = ["catalog.json", "products.json", "rakuten-products.json",
         "ebay-picks.json"]

# A type needs this many confidently-typed products before it gets a page.
# Below it the page is one card and reads as a mistake.
MIN_PRODUCTS = 3
# A page carried by the live band alone needs enough to look like a shelf:
# 8 products filed under the type (MIN_FOR_PAGE in stamp-product-types.py,
# which writes the list this reads). js/type-amazon.js draws nothing below 3.
# A type that has been empty this long is not "temporarily out of stock", it
# is gone. At that point a redirect to its department is the honest signal to
# a search engine, and a better landing for a shopper, than a page that has
# said "nothing in stock" for a month.
REDIRECT_AFTER_DAYS = 30
EMPTY_STATE = ROOT / "data" / "type-empty-since.json"
MAX_CARDS = 36
# Days of our own recorded history before "lowest since <date>" means anything.
# At a 2-day window every product is trivially at its own low.
MIN_DAYS_FOR_LOW = 7

# the one list lives in scripts/unfit.py; four copies had drifted
from unfit import is_unfit  # noqa: E402
def esc(t) -> str:
    return html.escape(str(t if t is not None else ""), quote=True)


def num(v):
    """A price, from a number or from a string like "$79.99".

    The eBay pool stores prices as strings with a currency symbol, and a plain
    float() rejected every one of them -- all 789 eBay products vanished from
    these pages before the counts were checked against the data.
    """
    if isinstance(v, str):
        v = re.sub(r"[^0-9.]", "", v)
    try:
        f = float(v)
        return f if f > 0 else None
    except (TypeError, ValueError):
        return None


def steady(n: int) -> str:
    """A count that does not tick.

    24 Dec. Every pull-request check was failing and emailing MJ "Run
    failed", and the whole cause was two numbers: type/index.html said
    "2,764 tracked deals" and type/software said "42 tracked options".
    Both come from the live catalogue, which moves while a branch is in
    flight, so CI rebuilt the pages, found them one apart from the commit,
    and refused the run. No branch could ever pass -- the page was not a
    pure function of anything, it was a snapshot of a moving number.

    Rounding down to a readable floor makes the page stable across the
    ordinary drift of a day, and "2,700+" is honest in a way "2,764" is
    not: by the time anyone reads it, 2,764 is already wrong.
    """
    if n < 20:
        return str(n)                       # small counts are exact and stable
    if n < 100:
        return "%d+" % (n // 10 * 10)
    if n < 1000:
        return "%d+" % (n // 50 * 50)
    return "{:,}+".format(n // 100 * 100)


def money(v) -> str:
    return f"${v:,.2f}".replace(".00", "") if v else ""


def slugify(t: str, limit: int = 60) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (t or "").lower()).strip("-")
    return s[:limit].strip("-") or "item"


def fit(item) -> bool:
    low = (item.get("title") or "").lower()
    return not is_unfit(low)


# The same product reaches us from more than one pool (catalog.json and
# products.json overlap heavily). Deduping on title alone and keeping whichever
# copy came first threw away confidently-typed products in favour of
# provisional duplicates of the same thing -- it cut the number of pages from
# 76 to 30 before anyone noticed. So a duplicate REPLACES the one already held
# when it is better: a settled type beats a provisional one, and at equal
# status the cheaper price wins, since that is what the page is for.
RANK = {"ok": 2, "provisional": 1}


def load_products():
    best = {}
    for name in POOLS:
        f = DATA / name
        if not f.exists():
            continue
        try:
            items = json.loads(f.read_text())
        except Exception:
            continue
        if not isinstance(items, list):
            continue
        for it in items:
            if not isinstance(it, dict) or not it.get("ptype"):
                continue
            title = (it.get("title") or "").strip()
            img = it.get("image") or it.get("img") or ""
            price = num(it.get("price"))
            if not title or not price or not fit(it):
                continue
            it["_img"] = img
            it["_price"] = price
            key = title.lower()[:70]
            held = best.get(key)
            if held is None:
                best[key] = it
                continue
            mine = (RANK.get(it.get("ptype_status"), 0), -price,
                    1 if img else 0)
            theirs = (RANK.get(held.get("ptype_status"), 0), -held["_price"],
                      1 if held["_img"] else 0)
            if mine > theirs:
                best[key] = it
    return list(best.values())


def load_matches():
    """product id -> what the same product costs at our other shops.

    From match-offers.py. This is the one saving on the site that needs no
    price history: both prices are live now, so "the same item is $8.75 less
    at Best Vet Care" is checkable by clicking two links. It is also the only
    place a figure in dollars may appear next to a product, because it is the
    only figure we can prove today.
    """
    f = DATA / "price-matches.json"
    if not f.exists():
        return {}
    try:
        groups = (json.loads(f.read_text()) or {}).get("groups") or []
    except Exception:
        return {}
    out = {}
    for g in groups:
        cheap = g.get("cheapest") or {}
        others = g.get("others") or []
        if cheap.get("id") is not None:
            out[str(cheap["id"])] = {"role": "cheapest",
                                     "shops": g.get("shops"),
                                     "saving": g.get("saving")}
        for o in others:
            if o.get("id") is None:
                continue
            out[str(o["id"])] = {"role": "dearer",
                                 "store": cheap.get("store"),
                                 "price": cheap.get("price"),
                                 "saving": round((o.get("price") or 0)
                                                 - (cheap.get("price") or 0), 2)}
    return out


def load_history():
    f = DATA / "price-history.json"
    if not f.exists():
        return {}
    try:
        return (json.loads(f.read_text()) or {}).get("products", {}) or {}
    except Exception:
        return {}


def low_note(item, history):
    """'Lowest since <date>' -- but only when our own history is long enough.

    Returns "" for everything today, by design: the longest window we hold is
    3 days. It starts producing notes on its own once products cross
    MIN_DAYS_FOR_LOW, with no code change.
    """
    h = history.get(str(item.get("id")))
    if not h:
        return ""
    first, last = h.get("first"), h.get("last")
    lo = h.get("lo") or []
    if not (first and last and lo):
        return ""
    try:
        span = (date.fromisoformat(last) - date.fromisoformat(first)).days
    except Exception:
        return ""
    if span < MIN_DAYS_FOR_LOW:
        return ""
    low_price = num(lo[0])
    if not low_price or item["_price"] > low_price + 0.005:
        return ""
    try:
        when = datetime.strptime(first, "%Y-%m-%d").strftime("%-d %B")
    except Exception:
        when = first
    return f"Lowest since {when}"


def card(item, history, is_best, matches=None):
    title = item.get("title") or "Deal"
    price = item["_price"]
    offsite = item.get("offsite_url") or item.get("url")
    # Keyed off `source` before, which is null on all 1,731 eBay picks, so
    # every pick fell through to a /deal/ page that build-deal-pages.py never
    # builds -- it works from catalog.json, and the picks are not in it.
    # affiliate_url is what actually tells the two apart.
    has_deal_page = bool(item.get("affiliate_url"))
    href = (offsite if offsite and not has_deal_page
            else f"/deal/{slugify(title)}-{item.get('id')}")
    rel = (' target="_blank" rel="sponsored nofollow noopener"'
           if href.startswith("http") else "")
    img = item["_img"]
    shot = (f'<img src="{esc(img)}" alt="{esc(title)}" loading="lazy" '
            f'onerror="this.closest(\'.card\').style.display=\'none\'">'
            if img else "")
    tag = ""
    if is_best:
        tag = '<span class="off">Lowest price we track</span>'
    else:
        note = low_note(item, history)
        if note:
            tag = f'<span class="off">{esc(note)}</span>'
    shot_block = f'<div class="shot">{shot}{tag}</div>' if shot else ""
    name_tag = "" if shot else tag

    # The same product at another of our shops. Both prices are live, so this
    # is stated in dollars -- no percentage, nothing historical.
    m = (matches or {}).get(str(item.get("id"))) or {}
    compare = ""
    if m.get("role") == "cheapest" and m.get("shops"):
        compare = (f'<div class="cmp good">Cheapest of the {m["shops"]} shops '
                   f'we have carrying it</div>')
    elif m.get("role") == "dearer" and m.get("store"):
        compare = (f'<div class="cmp">{money(m["saving"])} less at '
                   f'{esc(m["store"])}</div>')
    return f"""      <a class="card{'' if shot else ' noshot'}{' best' if is_best else ''}" href="{esc(href)}"{rel}>
        {shot_block}
        <div class="info">
          {name_tag}
          <div class="name">{esc(title)}</div>
          <div class="store">{esc(item.get('store') or '')}</div>
          <div class="price">{money(price)}</div>
          {compare}
        </div>
      </a>"""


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
  .grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(212px,1fr));
        gap:16px;margin:22px 0 10px;}
  .card{background:var(--card);border:1px solid rgba(213,160,71,.22);
        border-radius:16px;overflow:hidden;text-decoration:none;
        color:var(--text);display:flex;flex-direction:column;}
  .card:hover{border-color:rgba(213,160,71,.5);}
  /* The one we would point a friend at. A ring, not a different colour --
     it has to look like the same family of card. */
  .card.best{border-color:rgba(213,160,71,.62);
             box-shadow:0 0 0 1px rgba(230,182,90,.28),
                        0 10px 28px rgba(0,0,0,.42);}
  .card.noshot .info{padding:18px 14px;height:100%;display:flex;
                     flex-direction:column;justify-content:center;}
  .card.noshot .off{position:static;display:inline-block;margin-bottom:7px;}
  .shot{position:relative;background:#fff;height:166px;display:flex;
        align-items:center;justify-content:center;}
  .shot img{max-width:100%;max-height:166px;object-fit:contain;}
  .off{position:absolute;top:9px;left:9px;background:var(--gold2);
       color:#1a1208;font-size:11.5px;font-weight:800;border-radius:7px;
       padding:3px 8px;}
  .info{padding:13px 14px 15px;}
  .name{font-size:14.5px;font-weight:600;color:var(--ivory);line-height:1.35;
        margin-bottom:5px;display:-webkit-box;-webkit-line-clamp:2;
        -webkit-box-orient:vertical;overflow:hidden;}
  .store{font-size:12.5px;color:var(--muted);margin-bottom:8px;}
  .price{font-size:18px;font-weight:700;color:var(--gold2);}
  .cmp{font-size:12px;color:var(--muted);margin-top:6px;line-height:1.4;}
  .cmp.good{color:var(--gold2);font-weight:600;}
  .others,.readmore{margin:18px 0 0;font-size:14px;padding:16px 20px;
          background:linear-gradient(140deg,rgba(38,29,20,.52),rgba(24,21,18,.46) 62%,rgba(20,18,16,.52));
          backdrop-filter:blur(14px);-webkit-backdrop-filter:blur(14px);
          border:1px solid rgba(201,154,78,.18);border-radius:16px;}
  .readmore{margin-top:40px;padding:22px 22px 24px;border-radius:18px;}
  .readmore p,.readmore li{font-size:14px;color:var(--muted);}
  .readmore h2{font-size:17px;margin:22px 0 7px;color:var(--gold2);}
  .readmore strong{color:var(--text);}
  .tsearch{margin:26px 0 30px;padding:20px 22px;border-radius:18px;
           background:linear-gradient(140deg,rgba(38,29,20,.52),rgba(24,21,18,.46) 62%,rgba(20,18,16,.52));
           backdrop-filter:blur(14px);-webkit-backdrop-filter:blur(14px);
           border:1px solid rgba(201,154,78,.20);}
  .tsearch label{display:block;font-size:12.5px;font-weight:700;
                 color:var(--gold2);margin-bottom:8px;}
  .tsearch input{width:100%;box-sizing:border-box;background:#16130f;
                 border:1px solid #6b542f;color:var(--ivory);padding:13px 15px;
                 border-radius:10px;font-size:16px;font-family:inherit;}
  .tsearch input:focus{outline:none;border-color:var(--gold);}
  #tqout{margin-top:12px;}
  #tqout a{display:block;padding:9px 12px;border-radius:10px;
           border:1px solid rgba(213,160,71,.22);background:var(--card);
           text-decoration:none;color:var(--ivory);font-size:14.5px;
           font-weight:600;margin-bottom:7px;}
  #tqout a:hover{border-color:rgba(213,160,71,.5);}
  #tqout a span{display:block;font-size:12px;color:var(--muted);
                font-weight:400;margin-top:2px;}
  #tqout .none{font-size:14px;color:var(--muted);padding:4px 2px;}
  .tsearch .note{font-size:12.5px;color:var(--muted);margin:10px 0 0;}
  .tlist{display:grid;grid-template-columns:repeat(auto-fill,minmax(206px,1fr));
         gap:11px;margin:22px 0 10px;list-style:none;padding:0;}
  .tlist a{display:block;background:var(--card);
           border:1px solid rgba(213,160,71,.22);border-radius:13px;
           padding:13px 15px;text-decoration:none;color:var(--ivory);
           font-size:14.5px;font-weight:600;}
  .tlist a:hover{border-color:rgba(213,160,71,.5);}
  .tlist span{display:block;font-size:12px;color:var(--muted);font-weight:400;
              margin-top:2px;}
  .amz-note{display:block;margin-top:10px;font-size:11.5px;letter-spacing:.2px;
            color:#8d8273;line-height:1.5;}
  footer{margin-top:50px;padding-top:22px;color:var(--muted);font-size:13px;
         padding:18px 20px;border-radius:16px;
         background:linear-gradient(140deg,rgba(38,29,20,.52),rgba(24,21,18,.46) 62%,rgba(20,18,16,.52));
         backdrop-filter:blur(14px);-webkit-backdrop-filter:blur(14px);
         border:1px solid rgba(201,154,78,.16);}
  footer a{color:var(--muted);}
  @media(max-width:600px){ h1{font-size:30px;} .standfirst{font-size:17px;} }
"""

HOW_WE_PICK = """
    <h2>How we pick the one at the top</h2>
    <p>The card with the ring is simply <strong>the lowest price we hold for
    this exact kind of product right now</strong>. Nothing else decides it.
    Not commission, not the shop, not how much a store says you are
    saving.</p>
    <p>You will not see a percentage on this page, and that is deliberate. A
    saving is only true if it is measured against a price that really was
    charged for a decent stretch of time. We started recording our own prices
    on <strong>29 November 2026</strong>, and until we hold about a month of
    them, any percentage we printed would be guesswork dressed up as a fact.
    We also refuse to use the &ldquo;was&rdquo; price a shop sends us: when
    PriceSpy checked, around 15% of Black Friday listings had been marked up
    first so the discount would look bigger.</p>
    <p>So for now this page tells you the price, who is selling it, and
    nothing it cannot prove. As our own history fills in, honest notes start
    appearing here on their own &mdash; beginning with
    &ldquo;lowest since&rdquo; a date you can hold us to.</p>
"""


def page(type_slug, spec, items, history, stamp, siblings, matches):
    # Our own buying guide for this type, or an empty string.
    guide = guide_html(type_slug)
    items = sorted(items, key=lambda i: i["_price"])
    shown = items[:MAX_CARDS]

    # Always show a product we can compare across shops, even when it falls
    # outside the cheapest MAX_CARDS. /type/perfume/ holds 461 products and the
    # $50 barcode-proved gap sat at position 90-odd, so the single most
    # convincing thing on the page was invisible. A comparison is the only
    # saving this site can prove today; it does not get buried by a sort.
    if matches:
        on_page = {id(i) for i in shown}
        extra = [i for i in items[MAX_CARDS:]
                 if str(i.get("id")) in matches and id(i) not in on_page]
        if extra:
            extra.sort(key=lambda i: -(matches[str(i["id"])].get("saving") or 0))
            keep = extra[:6]
            shown = shown[:MAX_CARDS - len(keep)] + keep
            shown.sort(key=lambda i: i["_price"])
    best = shown[0] if shown else None
    cards = [card(it, history, is_best=(it is best), matches=matches)
             for it in shown]

    name = spec["name"]
    title_h = f"The best {name.lower()} deals we have"
    checked = stamp.strftime("%d %B %Y")
    cheapest = money(best["_price"]) if best else ""
    stores = sorted({(i.get("store") or "").strip() for i in items} - {""})

    lead = (f"We are tracking {steady(len(items))} "
            f"{'option' if len(items) == 1 else 'options'} for "
            f"{name.lower()}"
            + (f" across {len(stores)} shops" if len(stores) > 1 else "")
            + f". The cheapest right now is <strong>{cheapest}</strong>.")

    sib = " &middot; ".join(
        f'<a href="/type/{s}/">{esc(pt.TYPES[s]["name"])}</a>'
        for s in siblings[:14])

    desc = (f"Our best {name.lower()} deals, from {steady(len(items))} tracked "
            f"options. Cheapest {cheapest}. No invented percentages: "
            f"prices only. Checked {checked}.")[:300]

    crumb = {"@context": "https://schema.org", "@type": "BreadcrumbList",
             "itemListElement": [
                 {"@type": "ListItem", "position": 1, "name": "Home",
                  "item": SITE},
                 {"@type": "ListItem", "position": 2, "name": "Product types",
                  "item": f"{SITE}/type/"},
                 {"@type": "ListItem", "position": 3, "name": name,
                  "item": f"{SITE}/type/{type_slug}/"}]}
    itemlist = {"@context": "https://schema.org", "@type": "ItemList",
                "name": title_h, "numberOfItems": len(shown),
                "itemListElement": [
                    {"@type": "ListItem", "position": n,
                     "name": (i.get("title") or "Deal")[:110]}
                    for n, i in enumerate(shown, 1)]}

    body = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{esc(title_h)} &mdash; Everyday Black Friday</title>
<meta name="description" content="{esc(desc)}">
<link rel="canonical" href="{SITE}/type/{type_slug}/">
<meta name="robots" content="index,follow,max-image-preview:large">
<link rel="icon" type="image/png" href="/assets/favicon-32.png">
<meta property="og:type" content="website">
<meta property="og:title" content="{esc(title_h)}">
<meta property="og:description" content="{esc(desc)}">
<meta property="og:url" content="{SITE}/type/{type_slug}/">
<meta property="og:site_name" content="Everyday Black Friday">
<meta property="og:image" content="{SITE}/assets/hero-ebf.png">
<meta name="twitter:card" content="summary_large_image">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&family=Playfair+Display:wght@600;700&display=swap" rel="stylesheet">
<style>{CSS}</style>
<link rel="stylesheet" href="/css/stage.css?{_v("css/stage.css")}">
<link rel="stylesheet" href="/css/ebf-card.css?v=46f502f3">
<script src="/js/hallway.js?{_v("js/hallway.js")}" defer></script>
{page_shell.overlay_tags()}
{subscribe_block.head_tags()}
<script type="application/ld+json">{json.dumps(crumb, ensure_ascii=False)}</script>
<script type="application/ld+json">{json.dumps(itemlist, ensure_ascii=False)}</script>
</head>
<body data-ptype="{type_slug}">
<div class="wrap">
  <header class="top">
    <a href="/" aria-label="Everyday Black Friday &mdash; Home"><img src="/assets/logo-ebf-128.png" alt="Everyday Black Friday"></a>
    <a class="home" href="/">&larr; All deals</a>
  </header>

  <p class="crumb"><a href="/">Home</a> &rsaquo; <a href="/type/">Product types</a> &rsaquo; {esc(name)}</p>

  <h1>{esc(title_h)}</h1>{type_art(type_slug)}
  <div class="updated">Prices checked {checked}</div>

  <!-- MJ, 7 Dec: "there shouldn't be like a message right by the
       beginning... if there's a message, it's on the bottom." A shopper
       opening a category came for the products, so the products are the
       first thing. The sentence that used to sit here is below the grid. -->

  <div class="grid">
{chr(10).join(cards)}
  </div>

  <p class="standfirst">{lead}</p>
{guide_html(type_slug)}

  <div class="readmore">
{HOW_WE_PICK}
  </div>

  <p class="others"><strong>Looking for something else?</strong> {sib}
     &middot; <a href="/type/">see every type</a></p>

{subscribe_block.block()}

  <!-- Filled live by js/type-amazon.js from the database (deals_live, by
       product type). Nothing about a deal is written into this page: Amazon
       allows a 24-hour cache of titles and prices, and a baked list would go
       stale the moment prices moved. Starts hidden -- a
       heading with nothing under it is worse than no heading, so the script
       removes the whole band if the feed is silent, slow or thin. -->
  <section class="section type-amazon" id="type-amazon" hidden>
    <h2 class="type-amazon-head">More on Amazon</h2>
    <p class="type-amazon-sub">Live prices, checked as this page opened.</p>
    <div id="type-amazon-body"></div>
  </section>
{guide}

  <footer>
    &copy; {stamp.year} Everyday Black Friday &middot;
    <a href="/standards.html">Our standards</a> &middot;
    <a href="/privacy.html">Privacy</a><br>
    As an Amazon Associate and affiliate partner we earn a commission when you
    buy through our links, at no extra cost to you. That never changes which
    deals appear here or what the numbers above say.
    <!-- Required verbatim by the Amazon Associates Program Operating
         Agreement, clause 2(k), on every page where Product Advertising
         Content appears. All 292 type pages load js/type-amazon.js and draw
         live Amazon products; not one carried this until 27 Dec. The shelf
         pages have carried it since 20 Dec -- same wording, same class. -->
    <span class="amz-note">CERTAIN CONTENT THAT APPEARS ON THIS SITE COMES
    FROM AMAZON. THIS CONTENT IS PROVIDED &lsquo;AS IS&rsquo; AND IS SUBJECT
    TO CHANGE OR REMOVAL AT ANY TIME.</span>
  </footer>
</div>
{subscribe_block.script_tag()}
<script src="/js/ebf-card.js?v=76d563f3" defer></script><script src="/js/keep-fresh.js?v=9e7865bb" defer></script><script src="/js/deal-timer.js?v=41437134" defer></script>
<script src="/js/amazon-feed.js?v=1c9a7dae" defer></script>
<script src="/js/type-amazon.js?v=5cd3239d" defer></script>
</body>
</html>
"""
    d = OUT / type_slug
    d.mkdir(parents=True, exist_ok=True)
    write_html_stable(d / "index.html", body)


def index_page(built, stamp):
    """One page listing every type we stock, grouped by department."""
    by_dept = {}
    for slug, count in built:
        dept = (pt.TYPES[slug]["depts"] or ["other"])[0]
        by_dept.setdefault(dept, []).append((slug, count))

    blocks = []
    for dept in sorted(by_dept):
        rows = sorted(by_dept[dept], key=lambda r: pt.TYPES[r[0]]["name"])
        tiles = "\n".join(
            f'      <li><a href="/type/{s}/">{esc(pt.TYPES[s]["name"])}'
            f'<span>{n} tracked</span></a></li>' for s, n in rows)
        blocks.append(f'    <h2>{esc(dept.replace("-", " ").title())}</h2>\n'
                      f'    <ul class="tlist">\n{tiles}\n    </ul>')

    checked = stamp.strftime("%d %B %Y")
    total = sum(n for _, n in built)
    desc = (f"Every kind of product we track, {len(built)} of them across "
            f"{steady(total)} deals. Prices only, no invented percentages. "
            f"Checked {checked}.")[:300]

    body = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Every kind of product we track &mdash; Everyday Black Friday</title>
<meta name="description" content="{esc(desc)}">
<link rel="canonical" href="{SITE}/type/">
<meta name="robots" content="index,follow">
<link rel="icon" type="image/png" href="/assets/favicon-32.png">
<meta property="og:type" content="website">
<meta property="og:title" content="Every kind of product we track">
<meta property="og:description" content="{esc(desc)}">
<meta property="og:url" content="{SITE}/type/">
<meta property="og:site_name" content="Everyday Black Friday">
<meta property="og:image" content="{SITE}/assets/hero-ebf.png">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&family=Playfair+Display:wght@600;700&display=swap" rel="stylesheet">
<style>{CSS}</style>
<link rel="stylesheet" href="/css/stage.css?{_v("css/stage.css")}">
<link rel="stylesheet" href="/css/ebf-card.css?v=46f502f3">
<script src="/js/hallway.js?{_v("js/hallway.js")}" defer></script>
{page_shell.overlay_tags()}
{subscribe_block.head_tags()}
</head>
<body>
<div class="wrap">
  <header class="top">
    <a href="/" aria-label="Everyday Black Friday &mdash; Home"><img src="/assets/logo-ebf-128.png" alt="Everyday Black Friday"></a>
    <a class="home" href="/">&larr; All deals</a>
  </header>

  <p class="crumb"><a href="/">Home</a> &rsaquo; Product types</p>

  <h1>Every kind of product we track</h1>
  <div class="updated">Prices checked {checked}</div>
  <p class="standfirst">Not departments &mdash; actual things. {len(built)}
     kinds of product across {steady(total)} tracked deals. Pick the thing you
     want and see our cheapest one.</p>

  <p class="others"><strong>The only savings we can prove today:</strong>
     <a href="/compare/">the same thing, cheaper at another shop</a> &mdash;
     both prices live, checkable in two clicks.</p>

  <div class="tsearch">
    <label for="tq">What are you looking for?</label>
    <input id="tq" type="search" autocomplete="off" placeholder="crib, blender, dog bed, laptop&hellip;"
           aria-describedby="tqhelp">
    <div id="tqout" role="status" aria-live="polite"></div>
    <p id="tqhelp" class="note">Type a thing, not a department. If we do not
       carry it we will say so rather than show you an empty page.</p>
  </div>
  <script src="/js/type-search.js?{_v("js/type-search.js")}" defer></script>

{chr(10).join(blocks)}

  <div class="readmore">
{HOW_WE_PICK}
  </div>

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
         Content appears. All 292 type pages load js/type-amazon.js and draw
         live Amazon products; not one carried this until 27 Dec. The shelf
         pages have carried it since 20 Dec -- same wording, same class. -->
    <span class="amz-note">CERTAIN CONTENT THAT APPEARS ON THIS SITE COMES
    FROM AMAZON. THIS CONTENT IS PROVIDED &lsquo;AS IS&rsquo; AND IS SUBJECT
    TO CHANGE OR REMOVAL AT ANY TIME.</span>
  </footer>
</div>
{subscribe_block.script_tag()}
<script src="/js/ebf-card.js?v=76d563f3" defer></script><script src="/js/keep-fresh.js?v=9e7865bb" defer></script>
</body>
</html>
"""
    OUT.mkdir(parents=True, exist_ok=True)
    write_html_stable(OUT / "index.html", body)


def write_type_samples(eligible):
    """A tiny per-type sample file for the gift planner.

    The planner needs to SHOW a few real products inside each compartment,
    not just a count. It cannot load data/catalog.json to do it -- that file
    is 2.6 MB and the planner is a page people open on a phone. So this
    writes at most three products per type: the cheapest honest deal first,
    which is the one a gift list wants anyway.

    Only fields the compartment actually paints are written. No affiliate
    URL: the planner links by type page, and a click belongs to the product
    page where the disclosure sits.
    """
    out = {}
    for t, items in eligible.items():
        # price and discount arrive as strings from some feeds, so they are
        # coerced rather than trusted: sorting a mix of str and float raises,
        # and it raised here on the first run after a re-stamp.
        def num(v):
            try:
                return float(str(v).replace("$", "").replace(",", ""))
            except (TypeError, ValueError):
                return 0.0

        rows = sorted(items, key=lambda it: (-num(it.get("discount")),
                                             num(it.get("price"))))[:3]
        out[t] = [{
            "t": it.get("title", "")[:70],
            "img": it.get("image") or "",
            "p": it.get("price"),
            "s": it.get("store", ""),
        } for it in rows if it.get("image")]
    # write_json_stable, not write_text: this file is rebuilt on every run
    # and its "updated" field moved every time, so every rebuild rewrote it
    # even when the samples were identical. That is what killed the Refresh
    # Rakuten run on 22 Dec -- all its work done and green, then a rebase
    # conflict here on a field nothing reads. Now the file is left alone
    # unless the samples themselves changed.
    write_json_stable(DATA / "type-samples.json", {
        "note": "Up to three real products per product type, for the gift "
                "planner compartments. Rebuilt with the type pages.",
        "updated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "samples": out,
    })
    return sum(len(v) for v in out.values())


def write_search_index(built, groups):
    """The index the search box uses: every type, its words, and whether we
    actually carry it.

    The dictionary's phrases ARE the synonym list -- "cot bed" finds cribs,
    "crock pot" finds slow cookers -- so no second word list has to be kept in
    step with the first.

    Types we do NOT stock are included on purpose, with have:0. A shopper who
    searches for a blender should be told we have none rather than shown an
    empty page or nothing at all, and the list of what people search for and
    we lack is the affiliate-target list writing itself.
    """
    have = dict(built)
    rows = []
    for slug, spec in pt.TYPES.items():
        n = have.get(slug, 0)
        rows.append({
            "slug": slug,
            "name": spec["name"],
            "words": sorted({w.lower() for w in spec["phrases"]}
                            | {spec["name"].lower()}),
            "have": n,
            "url": f"/type/{slug}/" if n else "",
        })
    rows.sort(key=lambda r: (-r["have"], r["name"]))
    # Same reason as type-samples.json above: rebuilt every run, and the
    # only thing that changed between most runs was the timestamp.
    write_json_stable(DATA / "type-index.json", {
        "note": "Search index for the product-type box. 'have' is how many "
                "products we carry; 0 means we stock none and the box says so "
                "instead of pretending.",
        "updated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "types": rows,
    })
    return sum(1 for r in rows if not r["have"])


def compare_page(stamp):
    """/compare/ -- every product we hold at two or more shops.

    This page exists because it is the only page on the site that can state a
    saving in dollars today. Everything else has to wait for about 20 days of
    our own recorded price history before a percentage is honest. Here both
    prices are live, both links go to the real listings, and a reader can check
    the claim in two clicks.

    Nothing is ranked by commission. The order is the size of the gap.
    """
    f = DATA / "price-matches.json"
    if not f.exists():
        return 0
    try:
        data = json.loads(f.read_text())
    except Exception:
        return 0
    groups = data.get("groups") or []
    if not groups:
        return 0

    rows = []
    for g in groups:
        cheap, others = g["cheapest"], g["others"]
        alt = " &middot; ".join(
            f'<a href="{esc(o["url"])}" target="_blank" rel="sponsored nofollow noopener">'
            f'{esc(o["store"])} {money(o["price"])}</a>' for o in others)
        proof = ("Proved by barcode" if g.get("matched_by") == "barcode"
                 else "Same product name at both shops")
        rows.append(f"""    <div class="cmprow">
      <div class="cmptitle">{esc(g["title"])}</div>
      <div class="cmpwin"><a href="{esc(cheap["url"])}" target="_blank" rel="sponsored nofollow noopener">{esc(cheap["store"])} &mdash; {money(cheap["price"])}</a>
        <span class="save">{money(g["saving"])} less</span></div>
      <div class="cmpalt">also at {alt}</div>
      <div class="cmpwhy">{proof}</div>
    </div>""")

    checked = stamp.strftime("%d %B %Y")
    by_barcode = sum(1 for g in groups if g.get("matched_by") == "barcode")
    desc = (f"{len(groups)} products we carry at two or more shops, with the "
            f"cheaper one named. Both prices are live. Checked {checked}.")[:300]

    body = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>The same thing, cheaper at another shop &mdash; Everyday Black Friday</title>
<meta name="description" content="{esc(desc)}">
<link rel="canonical" href="{SITE}/compare/">
<meta name="robots" content="index,follow">
<link rel="icon" type="image/png" href="/assets/favicon-32.png">
<meta property="og:type" content="website">
<meta property="og:title" content="The same thing, cheaper at another shop">
<meta property="og:description" content="{esc(desc)}">
<meta property="og:url" content="{SITE}/compare/">
<meta property="og:site_name" content="Everyday Black Friday">
<meta property="og:image" content="{SITE}/assets/hero-ebf.png">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&family=Playfair+Display:wght@600;700&display=swap" rel="stylesheet">
<style>{CSS}
  .cmprow{{border:1px solid rgba(213,160,71,.22);border-radius:16px;
          background:var(--card);padding:16px 18px;margin-bottom:13px;}}
  .cmptitle{{font-size:15px;font-weight:600;color:var(--ivory);
            line-height:1.35;margin-bottom:9px;}}
  .cmpwin{{font-size:15.5px;font-weight:700;}}
  .cmpwin a{{color:var(--gold2);text-decoration:none;}}
  .cmpwin a:hover{{text-decoration:underline;}}
  .save{{display:inline-block;background:linear-gradient(180deg,#f4d699,#e6b65a);
        color:#2a2012;font-size:12px;font-weight:800;border-radius:7px;
        padding:3px 9px;margin-left:9px;}}
  .cmpalt{{font-size:13.5px;color:var(--muted);margin-top:7px;}}
  .cmpalt a{{color:var(--muted);}}
  .cmpwhy{{font-size:11.5px;color:#8d8275;margin-top:8px;
          letter-spacing:.03em;text-transform:uppercase;font-weight:700;}}
</style>
<link rel="stylesheet" href="/css/stage.css?{_v("css/stage.css")}">
<link rel="stylesheet" href="/css/ebf-card.css?v=46f502f3">
<script src="/js/hallway.js?{_v("js/hallway.js")}" defer></script>
{page_shell.overlay_tags()}
{subscribe_block.head_tags()}
</head>
<body>
<div class="wrap">
  <header class="top">
    <a href="/" aria-label="Everyday Black Friday &mdash; Home"><img src="/assets/logo-ebf-128.png" alt="Everyday Black Friday"></a>
    <a class="home" href="/">&larr; All deals</a>
  </header>

  <p class="crumb"><a href="/">Home</a> &rsaquo; Same thing, cheaper</p>

  <h1>The same thing, cheaper at another shop</h1>
  <div class="updated">Prices checked {checked}</div>
  <p class="standfirst">{len(groups)} products we carry at more than one shop,
     with the cheaper one named. Both prices are live right now, so you can
     check every line below in two clicks.</p>

{chr(10).join(rows)}

  <div class="readmore">
    <h2>Why this is the only page here with dollar savings on it</h2>
    <p>Everywhere else on this site we will not print a saving, because a
    saving is only true measured against a price that really was charged for a
    decent stretch of time. We began recording our own prices on
    <strong>29 November 2026</strong>, and until we hold about a month of them
    any percentage would be guesswork dressed up as a fact. We also refuse to
    use the &ldquo;was&rdquo; price a shop sends us: when PriceSpy checked,
    around 15% of Black Friday listings had been marked up first so the
    discount would look bigger.</p>
    <p>This page is different. It compares two prices that are both live now,
    at two shops we actually work with. Nothing historical, nothing anybody
    claimed. {by_barcode} of these {len(groups)} are matched by the
    manufacturer&rsquo;s barcode, which is proof the two listings are the same
    product even when the shops word the name differently. The rest match on
    an identical product name, quantity included &mdash; four doses is never
    compared against six.</p>
    <p>The order is the size of the gap. We earn a commission on some links and
    it never changes which shop we put first.</p>
  </div>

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
         Content appears. All 292 type pages load js/type-amazon.js and draw
         live Amazon products; not one carried this until 27 Dec. The shelf
         pages have carried it since 20 Dec -- same wording, same class. -->
    <span class="amz-note">CERTAIN CONTENT THAT APPEARS ON THIS SITE COMES
    FROM AMAZON. THIS CONTENT IS PROVIDED &lsquo;AS IS&rsquo; AND IS SUBJECT
    TO CHANGE OR REMOVAL AT ANY TIME.</span>
  </footer>
</div>
{subscribe_block.script_tag()}
<script src="/js/ebf-card.js?v=76d563f3" defer></script><script src="/js/keep-fresh.js?v=9e7865bb" defer></script>
</body>
</html>
"""
    d = ROOT / "compare"
    d.mkdir(parents=True, exist_ok=True)
    write_html_stable(d / "index.html", body)
    return len(groups)


# Our own buying guides, keyed by type slug. Loaded once.
#
# MIN_GUIDE_WORDS is the whole editorial policy in one number. A page with a
# real guide on it is worth indexing; a page whose only content arrives by
# JavaScript is empty to a crawler and gets noindex, as before. Google calls
# mass-produced thin pages "scaled content abuse" and acts on them, so the
# bar is a written guide, not a sentence of filler -- and the guides are
# written by hand, a few at a time, not generated for all 112 at once.
MIN_GUIDE_WORDS = 250


def _load_guides():
    try:
        doc = json.loads((ROOT / "data" / "type-guides.json")
                         .read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return doc.get("guides", {})


GUIDES = _load_guides()


def guide_words(type_slug):
    g = GUIDES.get(type_slug)
    if not g:
        return 0
    return sum(len(para.split()) for para in g.get("p", []))


def guide_html(type_slug):
    """The written guide, or nothing. Our words, so it is safe to keep."""
    g = GUIDES.get(type_slug)
    if not g or guide_words(type_slug) < MIN_GUIDE_WORDS:
        return ""
    paras = "\n".join("    <p>%s</p>" % esc(para) for para in g["p"])
    return ('\n  <section class="type-guide">\n    <h2>%s</h2>\n%s\n  </section>'
            % (esc(g.get("h", "What to look for")), paras))


def type_art(type_slug):
    """MJ's own picture for this type, or nothing.

    102 of these arrived in his zip on 23 Dec and sat unused for a day
    because the filenames are his category names and the site's slugs are
    not always the same word -- his "chefs-knife" is our "chef-knife". They
    are copied in under OUR slug by the step that placed them, so a simple
    existence check is all that is needed here.

    Nothing is drawn and nothing is substituted. A type with no picture of
    his gets no picture at all, which is his standing rule: an invented
    image is worse than none.
    """
    rel = "assets/categories/type/%s.webp" % type_slug
    if not (ROOT / rel).exists():
        return ""
    return ('\n  <img class="type-art" src="/%s" alt="" width="738" '
            'height="456" fetchpriority="high" decoding="async">' % rel)


def out_of_stock_page(type_slug, spec, stamp, siblings,
                      eligible=None, history=None, matches=None):
    """Write a real page for a type we have nothing in stock for.

    WHY THIS EXISTS, instead of deleting the directory.

    Stock moves constantly. A type that had four products this morning can
    have two tonight, and the old behaviour was to delete the page. That
    turned a URL Google had indexed into a 404, and it happened again every
    time stock moved -- so the site kept handing search engines dead pages it
    had published itself.

    Serving a real page that says we have nothing, carrying noindex,follow,
    is the honest answer and the one search engines are built for:

      * noindex  -- Google drops it from results instead of logging an error,
                    and build-sitemap.py reads each page's own robots meta, so
                    the page falls out of the sitemap with no change there.
      * follow   -- the links out still pass value to the department and to
                    the sibling types, which is where the shopper wants to go.

    When stock returns, page() overwrites this with the real thing and the
    index,follow tag comes back. Nothing has to remember that this happened.
    """

    # A written guide earns the page its place in Google. Without one the
    # page is empty to a crawler -- the deals arrive by JavaScript -- so it
    # stays noindex and build-sitemap.py leaves it out, which is what keeps
    # Search Console quiet.
    guide = guide_html(type_slug)
    robots_tag = ('<meta name="robots" content="index,follow">' if guide
                  else '<meta name="robots" content="noindex,follow">')
    name = spec["name"]
    title_h = f"{name} deals"
    desc = (f"We have no {name.lower()} deals in stock right now. "
            f"Here is where to look instead.")[:300]
    checked = stamp.strftime("%-d %B %Y")

    sib = " &middot; ".join(
        f'<a href="/type/{s}/">{esc(pt.TYPES[s]["name"])}</a>'
        for s in siblings[:14]) or '<a href="/type/">every product type</a>'

    # Related deals, so nobody lands on a page with nothing on it. These are
    # honestly labelled as related -- they are NOT the thing the shopper
    # searched for, and saying otherwise would be the kind of bait this site
    # exists not to do. Taken from sibling types in the same department,
    # cheapest first, at most two per type so one busy type cannot fill it.
    related = []
    if eligible:
        for sl in siblings:
            picked = sorted(eligible.get(sl, []),
                            key=lambda i: i.get("_price") or 0)[:2]
            for it in picked:
                related.append((sl, it))
            if len(related) >= 6:
                break
    related = related[:6]

    # MJ, 25 Dec: "And also pillows. I don't understand. You think Amazon
    # doesn't sell pillows?"
    #
    # /type/pillow/ carried 60 live Amazon pillow deals AND a block headed
    # "Related deals we do have" holding an espresso machine and lace
    # curtains. Those came from our own pools: we stock no pillows there, so
    # the block reached for anything sharing a department and found coffee.
    # It read as if the site had no pillows, directly above sixty of them.
    #
    # This template is only ever used for a type our own pools cannot fill.
    # Such a page either has Amazon stock, and needs no padding, or has
    # nothing, and should say so honestly. Either way unrelated products are
    # the wrong answer, so the block goes entirely.
    #
    # Deciding this by counting live Amazon rows, as the first version did,
    # also made the page non-deterministic: the count moves every rebuild,
    # so the page differed from its committed copy on every CI run and the
    # gate went red each time. That is what has been mailing him failure
    # notices. A rule with no live data in it cannot do that.
    related = []

    cards_html = ""
    if related:
        rendered = [card(it, history or {}, False, matches) for _, it in related]
        cards_html = (
            '\n  <h2 class="others"><strong>Related deals we do have</strong></h2>'
            '\n  <div class="grid">\n' + chr(10).join(rendered) + "\n  </div>")

    depts = " &middot; ".join(
        f'<a href="/deals/{d}/">{esc(d.replace("-", " ").title())}</a>'
        for d in spec.get("depts", [])[:4])

    crumb = {"@context": "https://schema.org", "@type": "BreadcrumbList",
             "itemListElement": [
                 {"@type": "ListItem", "position": 1, "name": "Home",
                  "item": f"{SITE}/"},
                 {"@type": "ListItem", "position": 2, "name": "Product types",
                  "item": f"{SITE}/type/"},
                 {"@type": "ListItem", "position": 3, "name": name,
                  "item": f"{SITE}/type/{type_slug}/"}]}

    body = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{esc(title_h)} &mdash; Everyday Black Friday</title>
<meta name="description" content="{esc(desc)}">
<link rel="canonical" href="{SITE}/type/{type_slug}/">
{robots_tag}
<link rel="icon" type="image/png" href="/assets/favicon-32.png">
<meta property="og:type" content="website">
<meta property="og:title" content="{esc(title_h)}">
<meta property="og:description" content="{esc(desc)}">
<meta property="og:url" content="{SITE}/type/{type_slug}/">
<meta property="og:site_name" content="Everyday Black Friday">
<meta name="twitter:card" content="summary">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&family=Playfair+Display:wght@600;700&display=swap" rel="stylesheet">
<style>{CSS}</style>
<link rel="stylesheet" href="/css/stage.css?{_v("css/stage.css")}">
<link rel="stylesheet" href="/css/ebf-card.css?v=46f502f3">
<script src="/js/hallway.js?{_v("js/hallway.js")}" defer></script>
{page_shell.overlay_tags()}
{subscribe_block.head_tags()}
<script type="application/ld+json">{json.dumps(crumb, ensure_ascii=False)}</script>
</head>
<body data-ptype="{type_slug}">
<div class="wrap">
  <header class="top">
    <a href="/" aria-label="Everyday Black Friday &mdash; Home"><img src="/assets/logo-ebf-128.png" alt="Everyday Black Friday"></a>
    <a class="home" href="/">&larr; All deals</a>
  </header>

  <p class="crumb"><a href="/">Home</a> &rsaquo; <a href="/type/">Product types</a> &rsaquo; {esc(name)}</p>

  <h1>{esc(title_h)}</h1>{type_art(type_slug)}
  <div class="updated">Checked {checked}</div>
  <!-- 24 Dec. This page used to title itself "nothing in stock right now"
       and say so in the standfirst. That was true when it was written, and
       a lie the moment the live Amazon band below it filled with 50 deals.
       The page cannot know at build time which it will be -- only the
       browser knows whether Amazon answered -- so it states the honest
       default and js/type-amazon.js rewrites this line when rows arrive. -->
  <p class="standfirst" id="type-standfirst">We have nothing from our own
  feeds right now. We would rather
     tell you that than show you an empty page or a deal that has ended.
     When a {esc(name.lower())} worth listing turns up, it will appear here.</p>

  {f'<p class="others"><strong>Browse the department:</strong> {depts}</p>' if depts else ''}
{cards_html}

  <p class="others"><strong>Or try a related type:</strong> {sib}
     &middot; <a href="/type/">see every type</a></p>

{subscribe_block.block()}

  <!-- THIS is the page that matters most for this band.
       122 types had nothing at all on 24 Dec while Amazon held the stock to
       fill them -- Pillow 403, Router 108, Mattress 60 -- because
       build-type-pages.py reads four pool files and Amazon is in none of
       them. An out-of-stock page that can show live Amazon deals is not an
       out-of-stock page any more. If the feed is silent the band removes
       itself and this stays the honest "we have nothing" page it was. -->
  <section class="section type-amazon" id="type-amazon" hidden>
    <h2 class="type-amazon-head">On Amazon right now</h2>
    <p class="type-amazon-sub">Live prices, checked as this page opened.</p>
    <div id="type-amazon-body"></div>
  </section>
{guide}

  <footer>
    &copy; {stamp.year} Everyday Black Friday &middot;
    <a href="/standards.html">Our standards</a> &middot;
    <a href="/privacy.html">Privacy</a><br>
    As an Amazon Associate and affiliate partner we earn a commission when you
    buy through our links, at no extra cost to you. That never changes which
    deals appear here or what the numbers above say.
    <!-- Required verbatim by the Amazon Associates Program Operating
         Agreement, clause 2(k), on every page where Product Advertising
         Content appears. All 292 type pages load js/type-amazon.js and draw
         live Amazon products; not one carried this until 27 Dec. The shelf
         pages have carried it since 20 Dec -- same wording, same class. -->
    <span class="amz-note">CERTAIN CONTENT THAT APPEARS ON THIS SITE COMES
    FROM AMAZON. THIS CONTENT IS PROVIDED &lsquo;AS IS&rsquo; AND IS SUBJECT
    TO CHANGE OR REMOVAL AT ANY TIME.</span>
  </footer>
</div>
{subscribe_block.script_tag()}
<script src="/js/ebf-card.js?v=76d563f3" defer></script><script src="/js/keep-fresh.js?v=9e7865bb" defer></script>
<script src="/js/amazon-feed.js?v=1c9a7dae" defer></script>
<script src="/js/type-amazon.js?v=5cd3239d" defer></script>
</body>
</html>
"""
    d = OUT / type_slug
    d.mkdir(parents=True, exist_ok=True)
    write_html_stable(d / "index.html", body)


RBEGIN = "# BEGIN type redirects - scripts/build-type-pages.py"
REND = "# END type redirects"


def write_type_redirects(retired):
    """Put 301s for long-dead type pages into _redirects, between markers.

    _redirects is hand-maintained -- 47 rules with comments explaining each.
    This only ever replaces the text between its own two markers, so nothing
    a person wrote can be clobbered, and removing the block by hand removes
    the feature.
    """
    path = ROOT / "_redirects"
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return

    if retired:
        lines = [RBEGIN,
                 "# Types with no stock for %d+ days. They come back here the"
                 % REDIRECT_AFTER_DAYS,
                 "# moment stock returns, because the page is rebuilt first",
                 "# and this block is rewritten from scratch every build."]
        lines += [f"/type/{t}/  /deals/{dep}/  301" for t, dep, _ in retired]
        lines.append(REND)
        block = chr(10).join(lines)
    else:
        block = ""

    if RBEGIN in text and REND in text:
        start = text.index(RBEGIN)
        end = text.index(REND) + len(REND)
        text = text[:start] + block + text[end:]
    elif block:
        text = text.rstrip(chr(10)) + chr(10) * 2 + block
    else:
        return
    # Removing the block leaves the blank lines that separated it. Normalise
    # the tail so the file does not grow a blank line on every build that has
    # nothing to retire.
    text = text.rstrip(chr(10)) + chr(10)
    path.write_text(text, encoding="utf-8")


def main() -> int:
    stamp = datetime.now(timezone.utc)
    products = load_products()
    history = load_history()
    matches = load_matches()

    groups = {}
    for it in products:
        # Only a confidently-typed product may stand for a type. A
        # "provisional" label is a weaker guess, and the top card on this page
        # reads as a promise.
        if it.get("ptype_status") != "ok":
            continue
        groups.setdefault(it["ptype"], []).append(it)

    eligible = {t: items for t, items in groups.items()
                if len(items) >= MIN_PRODUCTS and t in pt.TYPES}

    # AMAZON STOCK EARNS A PAGE TOO.
    #
    # MJ, 24 Dec: "all the subcategories that I gave you should be filled
    # with items."
    #
    # POOLS is catalog, products, rakuten and ebay. Amazon is in none of
    # them and cannot be -- its titles and prices may only be cached for 24
    # hours and this repository is the live site, kept for good. So a type
    # Amazon stocks fifty of, and the networks stock none of, had no page at
    # all. 70 of MJ's 102 categories were in exactly that position: artwork
    # ready, stock sitting in the database, nowhere for either to go.
    #
    # These pages carry noindex. They render for a shopper from the live
    # band and are empty to a crawler, and build-sitemap.py leaves anything
    # noindexed out -- which is what stops Search Console emailing about
    # submitted-but-blocked URLs, the thing MJ asked me not to repeat.
    # data/amazon-types.json is the list of types with enough products FILED
    # under them in the catalogue (scripts/stamp-product-types.py) -- not a
    # list of today's discounted ASINs. It changes only when a type crosses
    # the line, so the set of pages built here no longer moves with prices,
    # and the deals on each page are read live by js/type-amazon.js.
    amazon_only = []
    try:
        amz = json.loads((ROOT / "data" / "amazon-types.json")
                         .read_text(encoding="utf-8")).get("types", [])
    except (OSError, ValueError):
        amz = []
    if isinstance(amz, dict):          # the old per-ASIN format, never again
        raise SystemExit("data/amazon-types.json is in the old ASIN format; "
                         "run scripts/stamp-product-types.py")
    for slug in amz:
        if slug in pt.TYPES and slug not in eligible:
            amazon_only.append(slug)
    print("types carried by Amazon stock alone: %d" % len(amazon_only))
    order = sorted(eligible, key=lambda t: pt.TYPES[t]["name"])

    for t in order:
        siblings = [s for s in order if s != t
                    and set(pt.TYPES[s]["depts"]) & set(pt.TYPES[t]["depts"])]
        page(t, pt.TYPES[t], eligible[t], history, stamp, siblings,
             matches)

    # The Amazon-only pages. Same template as a type that has sold out --
    # it already carries noindex and the live band, which is exactly the
    # shape wanted here: nothing for a crawler, a full shelf for a shopper.
    # Siblings come from the pool-backed types ONLY, never from the
    # Amazon-carried set.
    #
    # amazon_only is derived from live stock, so it shifts on every rebuild.
    # Feeding it into sibling lists made every page on the site differ from
    # its committed copy on every run, which is what turned gate check 42
    # red again and again and mailed MJ a failure notice each time. `order`
    # comes from the committed pool files and holds still.
    all_slugs = sorted(order)
    for slug in sorted(amazon_only):
        sibs = [s for s in all_slugs if s != slug
                and set(pt.TYPES[s]["depts"]) & set(pt.TYPES[slug]["depts"])]
        out_of_stock_page(slug, pt.TYPES[slug], stamp, sibs,
                          eligible=eligible, history=history, matches=matches)

    built = [(t, len(eligible[t])) for t in order]
    index_page(built, stamp)
    no_stock = write_search_index(built, groups)
    samples = write_type_samples(eligible)
    compared = compare_page(stamp)

    # Remove pages for types that no longer qualify.
    #
    # A type can fall below the minimum between builds -- products sell out,
    # the feed drops them, or a dictionary change moves them elsewhere. The
    # page it built last time stays on disk and keeps serving, so the site
    # ends up with live URLs that no longer reflect anything. That is exactly
    # how phantom URLs got into Google in November: pages nobody meant to
    # publish, found and indexed because nothing removed them.
    #
    # Only directories directly under type/ are touched, only when they hold
    # nothing but the index.html this script wrote, and only when the slug is
    # a type we know. Anything else is left alone.
    # amazon_only pages are kept too: the sweep below deletes any type
    # directory it does not recognise, and these were just written.
    kept = {t for t, _ in built} | set(amazon_only)

    # How long each type has been empty. Without this the build cannot tell
    # "sold out this morning" from "gone since October", and those deserve
    # different answers.
    try:
        empty_since = json.loads(EMPTY_STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        empty_since = {}
    today = stamp.date()

    # Record any page that has just gone empty. Directories are only ever the
    # way a type ENTERS this state; everything after that is driven by the
    # state file, because a retired type has no directory left to notice and
    # the first version of this wiped its own redirect on the very next build.
    for d in sorted(OUT.iterdir()):
        if not d.is_dir() or d.name in kept or d.name not in pt.TYPES:
            continue
        files = list(d.iterdir())
        if files and {f.name for f in files} != {"index.html"}:
            continue          # something else lives here; do not touch it
        empty_since.setdefault(d.name, today.isoformat())

    emptied, retired = [], []
    for slug in sorted(empty_since):
        if slug not in pt.TYPES or slug in kept:
            continue
        d = OUT / slug
        files = list(d.iterdir()) if d.is_dir() else []
        if files and {f.name for f in files} != {"index.html"}:
            continue          # something else lives here; do not touch it

        first = empty_since[slug]
        try:
            days = (today - date.fromisoformat(first)).days
        except ValueError:
            days = 0
            empty_since[slug] = today.isoformat()

        depts = pt.TYPES[slug].get("depts") or []
        if days >= REDIRECT_AFTER_DAYS and depts:
            # Empty for a month is not a stock gap. Hand the URL to the
            # department: a 301 is a clean answer, where a page that has said
            # "nothing in stock" for thirty days is just clutter. The entry
            # stays in the state file so the redirect is rewritten on every
            # later build, and disappears only when stock actually returns.
            for f in files:
                f.unlink()
            if d.is_dir():
                d.rmdir()
            retired.append((slug, depts[0], days))
            continue

        sibs = [x for x in order
                if set(pt.TYPES[x]["depts"]) & set(depts)]
        out_of_stock_page(slug, pt.TYPES[slug], stamp, sibs,
                          eligible, history, matches)
        emptied.append((slug, days))

    # A type back in stock is no longer empty; forget it so the clock restarts
    # cleanly if it empties again later.
    for t in list(empty_since):
        if t in kept:
            empty_since.pop(t, None)
    EMPTY_STATE.parent.mkdir(parents=True, exist_ok=True)
    EMPTY_STATE.write_text(json.dumps(empty_since, indent=1, sort_keys=True),
                           encoding="utf-8")

    write_type_redirects(retired)

    if emptied:
        print(f"{len(emptied)} page(s) now say nothing is in stock "
              f"(noindex,follow with related deals, kept live rather than "
              f"404'd): " + ", ".join(f"/type/{t}/ ({n}d)" for t, n in emptied))
    if retired:
        print(f"{len(retired)} page(s) empty {REDIRECT_AFTER_DAYS}+ days now "
              f"301 to their department: "
              + ", ".join(f"/type/{t}/ -> /deals/{dep}/" for t, dep, _ in retired))

    shown_matches = sum(
        1 for items in eligible.values() for it in items
        if str(it.get("id")) in matches)
    print(f"built {len(built)} type pages at /type/<slug>/ plus /type/")
    print(f"cross-shop comparisons shown on cards: {shown_matches}")
    print(f"search index: {len(pt.TYPES)} types, {no_stock} of them with "
          f"nothing in stock (the box says so)")
    print(f"planner samples: {samples} products across "
          f"{len(eligible)} types")
    print(f"/compare/ built with {compared} cross-shop rows")
    print(f"products placed: {sum(n for _, n in built):,}")
    skipped = {t: len(i) for t, i in groups.items()
               if len(i) < MIN_PRODUCTS}
    print(f"types with fewer than {MIN_PRODUCTS} products (no page): {len(skipped)}")
    print("\nbiggest type pages:")
    for t, n in sorted(built, key=lambda r: -r[1])[:14]:
        print(f"  {n:5}  /type/{t}/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
