#!/usr/bin/env python3
"""Build /coupons/ -- every code we hold, in one place.

WHY

MJ reported /coupons/ as a 404 on 24 Dec. It was: there has never been a
coupons page anywhere on the site. The 32 other dead paths he reported in the
same breath were fixed with a redirect, but this one had nothing to point at,
and a redirect to somewhere unrelated would have been a lie.

The data exists and is already live on the cards: four store-wide codes from
CJ and eight Amazon clip coupons, measured 24 Dec. They travel with their
deals (59 coupon buttons on /deals/pets/ alone, verified by clicking one and
reading the clipboard back). What was missing was the page a shopper reaches
by typing the obvious address or searching "<site> coupons".

THE AMAZON LICENCE LINE, WHICH DECIDES THE SHAPE OF THIS PAGE

Amazon's Operating Agreement, clause 2(h): titles, prices and images may be
cached for 24 hours only; ASINs may be kept indefinitely. This repository is
the public website root, so anything written into a file here is published
and kept. A build that baked Amazon titles into /coupons/index.html would be
a breach, and it is exactly the breach that had to be undone on 20 Dec.

So the page is split by what each half is allowed to be:

  store codes   written into the page. CJ's data, ours to publish.
  Amazon        ASINs written in, nothing else. The titles and prices arrive
                in the browser from live_prices_fresh, the same view every
                other page reads, and are never stored here.

That is why the Amazon half is a script and the store half is HTML.
"""
import datetime as dt
import html
import json
import pathlib
import sys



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
ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import page_shell                      # noqa: E402
from site_config import ORIGIN         # noqa: E402

OUT_DIR = ROOT / "coupons"
OUT = OUT_DIR / "index.html"
STORE_COUPONS = ROOT / "data" / "store-coupons.json"
AMAZON_COUPONS = ROOT / "data" / "amazon-coupons.json"


def esc(t) -> str:
    return html.escape(str(t or ""), quote=True)


def live_store_coupons():
    """Store-wide codes that have not expired."""
    if not STORE_COUPONS.exists():
        return []
    data = json.loads(STORE_COUPONS.read_text(encoding="utf-8"))
    now = dt.datetime.now(dt.timezone.utc)
    out = []
    for c in data.get("stores", {}).values():
        ends = c.get("ends") or ""
        when = None
        if ends:
            try:
                when = dt.datetime.fromisoformat(ends)
                if when.tzinfo is None:
                    when = when.replace(tzinfo=dt.timezone.utc)
            except ValueError:
                when = None
        if when and when <= now:
            continue                      # expired: it does not go on the page
        out.append({
            "store": c.get("store") or "",
            "code": c.get("code") or "",
            "title": c.get("title") or "",
            "link": c.get("link") or "",
            "ends": when,
        })
    out.sort(key=lambda c: c["store"].lower())
    return out


PRODUCT_FEEDS = [("Geekbuying", ROOT / "data" / "geekbuying-products.json")]
# 24 Dec, MJ: "I want a lot more coupons on our site."
#
# This was 24, and that number was never a judgement about the page -- it
# was a safety rail from the first build, when nobody knew how many of
# Geekbuying's codes would survive the join to the catalogue. Measured
# today: the feed carries 271 codes, all 271 are unexpired, and all 271
# join to a catalogue row that has a title, an image and a real price. The
# rail was throwing away 247 working coupons to guard against a problem
# that does not exist.
#
# It stays a number rather than becoming unlimited, because the page builds
# a card per code and a feed that suddenly returns thousands should not
# silently become a thousand-card page. 400 is well above what the feed has
# ever carried and well below anything that would hurt.
MAX_PRODUCT_CODES = 400


def product_coupons():
    """Per-product codes from the store feeds that carry them.

    MJ, 24 Dec: "we got an email from Geekbuying, something also from their
    coupons ... the coupons page doesn't have them."

    He was right. Every one of Geekbuying's 272 products carries its own
    coupon_code -- 272 distinct codes, none expired -- and this page read
    only store-coupons.json and amazon-coupons.json. Not one of them reached
    a shopper looking for a code.

    These are not store-wide: each code belongs to one product, so they are
    shown as product cards with the code on them rather than as tickets.

    The title, price and image come from catalog.json, which is where the
    store's own feed already lives. Nothing here is Amazon, so there is no
    24-hour caching question -- these are the merchant's own feed values and
    ours to publish.
    """
    cat_path = ROOT / "data" / "catalog.json"
    if not cat_path.exists():
        return []
    try:
        cat = json.loads(cat_path.read_text(encoding="utf-8"))
    except Exception:
        return []
    cat = cat if isinstance(cat, list) else (cat.get("products") or [])
    by_id = {str(r.get("id")): r for r in cat if r.get("id") is not None}

    now = dt.datetime.now(dt.timezone.utc)
    out = []
    for store, path in PRODUCT_FEEDS:
        if not path.exists():
            continue
        try:
            rows = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        rows = rows if isinstance(rows, list) else (rows.get("products") or [])
        for r in rows:
            code = (r.get("coupon_code") or "").strip()
            if not code:
                continue
            ends = (r.get("coupon_ends") or "").strip()
            if ends:
                try:
                    when = dt.datetime.fromisoformat(ends.replace("Z", "+00:00"))
                    if when.tzinfo is None:
                        when = when.replace(tzinfo=dt.timezone.utc)
                    if when <= now:
                        continue            # expired: it does not go on the page
                except ValueError:
                    pass
            full = by_id.get(str(r.get("id")))
            if not full or not full.get("title") or not full.get("image"):
                continue                     # no picture, no card
            try:
                price = float(full.get("price") or 0)
            except (TypeError, ValueError):
                continue
            if price <= 0:
                continue
            try:
                was = float(full.get("original_price") or 0)
            except (TypeError, ValueError):
                was = 0.0
            off = 0
            if was > price:
                off = int(round((1 - price / was) * 100))
            out.append({"store": store, "code": code, "title": full["title"],
                        "image": full["image"], "price": price,
                        "was": was if was > price else 0, "off": off,
                        "url": full.get("affiliate_url") or r.get("affiliate_url") or ""})
    # biggest saving first, so the page leads with the strongest code
    out.sort(key=lambda x: (-(x["off"] or 0), x["price"]))
    return out[:MAX_PRODUCT_CODES]


def coupon_asins():
    """ASINs only. Never a title, never a price -- see the licence note above."""
    if not AMAZON_COUPONS.exists():
        return [], 0
    data = json.loads(AMAZON_COUPONS.read_text(encoding="utf-8"))
    max_age = float(data.get("maxAgeHours") or 24)
    now = dt.datetime.now(dt.timezone.utc)
    fresh = []
    for asin, c in (data.get("products") or {}).items():
        seen = c.get("seen") or ""
        try:
            at = dt.datetime.fromisoformat(seen.replace("Z", "+00:00"))
        except ValueError:
            continue
        if (now - at).total_seconds() <= max_age * 3600:
            fresh.append({"asin": asin, "text": c.get("text") or "Coupon"})
    fresh.sort(key=lambda x: x["asin"])
    return fresh, max_age


def store_card(c):
    ends = ""
    if c["ends"]:
        ends = f'<div class="cp-ends">Ends {c["ends"]:%-d %B %Y}</div>'
    title = f'<div class="cp-what">{esc(c["title"])}</div>' if c["title"] else ""
    link = (f'<a class="cp-go" href="{esc(c["link"])}" target="_blank" '
            f'rel="sponsored nofollow noopener">Shop {esc(c["store"])}</a>'
            ) if c["link"] else ""
    return f"""      <li class="cp-card">
        <div class="cp-store">{esc(c["store"])}</div>
        {title}
        <button type="button" class="ebf-coupon cp-pill" data-coupon="{esc(c["code"])}"
                aria-label="Copy coupon code {esc(c["code"])}"
                title="Copy this code"><img src="/assets/design/card/coupon-pill-wide.webp" srcset="/assets/design/card/coupon-pill-wide.webp 380w, /assets/design/card/coupon-pill@2x.webp 760w" sizes="(max-width: 640px) 90vw, 330px" alt="Coupon" width="380" height="115" decoding="async"></button>
        {ends}
        {link}
      </li>"""


def product_card(c):
    """A product card carrying its own code.

    The same .card shape the shelves use, so it inherits every style and the
    copy handler, with the code button where the price strip would sit.
    """
    was = (f'<span class="was">${c["was"]:.2f}</span>') if c["was"] else ""
    off = (f'<span class="off">{c["off"]}% off</span>') if c["off"] else ""
    return f"""      <a class="card cp-prod" href="{esc(c["url"])}" target="_blank"
         rel="sponsored nofollow noopener"
         data-store="{esc(c["store"])}" data-price="{c["price"]:.2f}">
        <div class="shot"><img src="{esc(c["image"])}" alt="" loading="lazy"
             onerror="this.closest('.card').style.display='none'">{off}</div>
        <div class="info">
          <div class="name">{esc(c["title"])}</div>
          <div class="store">{esc(c["store"])}</div>
        </div>
        <div class="price"><span class="now">${c["price"]:.2f}</span>{was}</div>
        <button type="button" class="ebf-coupon cp-pill" data-coupon="{esc(c["code"])}"
                aria-label="Copy coupon code {esc(c["code"])}"
                title="Copy this code"><img src="/assets/design/card/coupon-pill-wide.webp" srcset="/assets/design/card/coupon-pill-wide.webp 380w, /assets/design/card/coupon-pill@2x.webp 760w" sizes="(max-width: 640px) 90vw, 330px" alt="Coupon" width="380" height="115" decoding="async"></button>
      </a>"""


CSS = """
:root{--ink:#efe6d7;--muted:#8d8372;--gold:#e9bf72;--gold2:#f4d18b;}
*{box-sizing:border-box;}
body{margin:0;background:#15120f;color:var(--ink);
  font-family:"DM Sans",system-ui,-apple-system,sans-serif;}
.wrap{max-width:1080px;margin:0 auto;padding:22px 18px 60px;}
.top{display:flex;align-items:center;justify-content:space-between;gap:16px;}
.top img{height:38px;width:auto;}
.home{color:var(--gold);text-decoration:none;font-weight:600;font-size:14px;}
.crumb{color:var(--muted);font-size:13px;margin:18px 0 6px;}
.crumb a{color:var(--muted);}
h1{font-family:"Playfair Display",Georgia,serif;font-size:34px;font-weight:700;
  color:var(--gold2);margin:4px 0 10px;}
.standfirst{font-size:16px;line-height:1.6;max-width:62ch;color:#ded3c3;margin:0 0 6px;}
.updated{color:var(--muted);font-size:13px;margin-bottom:26px;}
h2{font-family:"Playfair Display",Georgia,serif;font-size:23px;color:var(--gold2);
  margin:34px 0 4px;}
.sub{color:var(--muted);font-size:14px;margin:0 0 16px;line-height:1.5;}
.cp-list{list-style:none;display:grid;gap:14px;padding:0;margin:0;
  grid-template-columns:repeat(auto-fill,minmax(250px,1fr));}
.cp-card{background:#211d19;border:1px solid rgba(213,160,71,.22);border-radius:16px;
  padding:18px 16px;display:flex;flex-direction:column;gap:8px;}
.cp-store{font-weight:700;font-size:17px;color:var(--gold2);}
.cp-what{font-size:14px;line-height:1.45;color:#ded3c3;}
.cp-code{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:16px;
  font-weight:700;letter-spacing:.06em;color:#2a2012;cursor:pointer;
  background:linear-gradient(180deg,#f4d699,#e6b65a);border:none;
  border-radius:10px;padding:11px 14px;width:100%;}
.cp-code:hover{filter:brightness(1.05);}
.cp-ends{font-size:12.5px;color:var(--muted);}
.cp-go{margin-top:auto;color:var(--gold);font-weight:600;font-size:14px;
  text-decoration:none;}
.cp-go:hover{text-decoration:underline;}
.deals-grid{display:grid;gap:14px;
  grid-template-columns:repeat(auto-fill,minmax(210px,1fr));}
@media(max-width:560px){.deals-grid{grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;}}
.cp-note{color:var(--muted);font-size:13px;line-height:1.6;margin-top:10px;max-width:62ch;}
footer{margin-top:52px;color:var(--muted);font-size:13px;line-height:1.6;}
footer a{color:var(--gold);}
"""


def build():
    store = live_store_coupons()
    amazon, max_age = coupon_asins()
    products = product_coupons()
    checked = dt.datetime.now(dt.timezone.utc).strftime("%-d %B %Y, %H:%M UTC")
    # Counted, not claimed. The hero says how many codes are really here, so
    # the page cannot promise more than the list below it holds.
    total_codes = len(store) + len(amazon) + len(products)
    plural = "" if total_codes == 1 else "s"
    desc = (f"Every working coupon code we hold: {len(store)} store-wide "
            f"codes plus Amazon clip coupons, checked {checked}.")

    breadcrumb = {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Home", "item": ORIGIN + "/"},
            {"@type": "ListItem", "position": 2, "name": "Coupons",
             "item": ORIGIN + "/coupons/"},
        ],
    }

    if store:
        store_html = ('    <ul class="cp-list">\n'
                      + "\n".join(store_card(c) for c in store) + "\n    </ul>")
    else:
        # No invented filler. If there is nothing, the page says so plainly.
        store_html = ('    <p class="cp-note">No store-wide codes are live right '
                      'now. They come and go; this page is rebuilt on every '
                      'refresh, so it is worth another look later.</p>')

    product_section = ""
    if products:
        cards = "\n".join(product_card(c) for c in products)
        product_section = f"""
  <h2>Codes for one product</h2>
  <p class="sub">{len(products)} code{"s" if len(products) != 1 else ""} that
  work on the item shown, not across the shop. Tap the code to copy it.</p>
  <div class="deals-grid cp-prod-grid">
{cards}
  </div>"""

    amazon_section = ""
    if amazon:
        asins = json.dumps([a["asin"] for a in amazon])
        amazon_section = f"""
  <h2>Amazon clip coupons</h2>
  <p class="sub">{len(amazon)} product{"s" if len(amazon) != 1 else ""} with a
  coupon to tick on Amazon's own page &mdash; no code to type. Amazon withdraws
  these without notice, so we drop any we have not re-checked within
  {int(max_age)} hours.</p>
  <div class="deals-grid" id="cp-amazon"></div>
  <p class="cp-note" id="cp-amazon-note">Loading today's prices&hellip;</p>

  <script>
  /* Prices and titles are NOT stored in this page. Amazon's Operating
     Agreement allows a 24-hour cache; this repository is the live website
     root, so anything written here is published and kept. Only the ASINs are
     in the file -- those may be kept indefinitely -- and everything a shopper
     reads arrives from live_prices_fresh when the page opens. */
  /* Runs on DOMContentLoaded, not inline: amazon-feed.js is loaded at the
     end of <body>, so window.EBFAmazon does not exist yet at this point in
     the document. Caught by rendering the page before shipping it -- the
     section was simply empty, with no error anywhere. */
  document.addEventListener('DOMContentLoaded', function () {{
    var ASINS = {asins};
    var grid = document.getElementById('cp-amazon');
    var note = document.getElementById('cp-amazon-note');
    function give_up(msg) {{ if (note) note.textContent = msg; }}
    if (!window.EBFAmazon || !grid) return give_up('');
    /* rowsByIds, not load(): load() returns the best 600 by discount and a
       product with a clip coupon need not be among them. Asking for the
       exact ASINs is both correct and smaller. */
    window.EBFAmazon.rowsByIds(ASINS).then(function (rows) {{
      var deals = (rows || []).map(function (r) {{
        return window.EBFAmazon.toDeal(r);
      }});
      if (!deals.length) return give_up(
        'Those coupons are being re-checked. The deals they belong to are on the shelves.');
      deals.forEach(function (d) {{
        /* data-id must be the bare ASIN: amazonCoupon() in ebf-card.js looks
           the coupon up by exactly that, and reads it from
           /data/amazon-coupons.json at run time, inside that file's own
           freshness window. Nothing about the coupon is written into this
           page -- which is the point, because a static file would outlive
           the 24 hours Amazon's terms allow. */
        d.id = d.asin;
        grid.appendChild(window.EBFCard.make(d));
      }});
      window.EBFCard.upgrade(grid);
      note.textContent = '';
    }}).catch(function () {{
      give_up('Could not reach the price feed just now.');
    }});
  }});
  </script>"""

    body = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Coupon codes &mdash; Everyday Black Friday</title>
<meta name="description" content="{esc(desc)}">
<link rel="canonical" href="{ORIGIN}/coupons/">
<meta name="robots" content="index,follow,max-image-preview:large">
<link rel="icon" type="image/png" href="/assets/favicon-32.png">
<meta property="og:type" content="website">
<meta property="og:title" content="Coupon codes">
<meta property="og:description" content="{esc(desc)}">
<meta property="og:url" content="{ORIGIN}/coupons/">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&family=Playfair+Display:wght@600;700&display=swap" rel="stylesheet">
<style>{CSS}</style>
{page_shell.overlay_tags()}
<script type="application/ld+json">{json.dumps(breadcrumb)}</script>
<link rel="stylesheet" href="/css/ebf-card.css?{_v("css/ebf-card.css")}">
<!-- LAST on purpose. The copy buttons carry .ebf-coupon to inherit the
     card's clipboard behaviour, and that class sets padding:0 and
     line-height:0 for a button holding one <img>. A button holding TEXT
     collapses to height 0 under it -- measured on the live site, which
     is why nothing could be copied. This file takes the text case back. -->
<link rel="stylesheet" href="/css/coupons-page.css?{_v("css/coupons-page.css")}">
</head>
<body data-dept="coupons">
<!-- Behind everything, pointer-events:none, never eats a click. -->
<canvas id="ebf-confetti" aria-hidden="true"></canvas>
<div class="wrap">
  <header class="top">
    <a href="/" aria-label="Everyday Black Friday &mdash; Home"><img src="/assets/logo-ebf-128.png" alt="Everyday Black Friday"></a>
    <a class="home" href="/">&larr; All deals</a>
  </header>

  <p class="crumb"><a href="/">Home</a> &rsaquo; Coupons</p>

  <!-- MJ's header banner, used as the file he drew. 24 Dec: the hero here
       was a CSS coupon I had built "to match" his artwork, and then a badge
       I had placed myself. He sent the finished header and said plainly:
       don't design, use it. Nothing is drawn, cropped or overlaid -- the
       words are part of his image, so no text sits on top of it. -->
  <section class="cp-hero">
    <img class="cp-hero-img"
         src="/assets/design/card/coupons-here-header.webp"
         srcset="/assets/design/card/coupons-here-header@sm.webp 900w,
                 /assets/design/card/coupons-here-header.webp 1600w"
         sizes="(max-width: 900px) 100vw, 1100px"
         alt="Coupons here &mdash; copy a code, save a little more"
         width="1600" height="533" fetchpriority="high">
    <p class="cp-hero-sub">
      <span class="cp-hero-count">{total_codes}</span> working code{plural}
      right now. Tap one to copy it, then paste it at the checkout.
      We drop a code the day it expires rather than leaving it here to
      waste your time.
    </p>
  </section>
  <div class="updated">Checked {checked}</div>

  <h2>Store-wide codes</h2>
  <p class="sub">These work across the whole shop, not on one product.</p>
{store_html}
{product_section}
{amazon_section}

  <footer>
    Codes come from each store's own affiliate feed and are re-read on every
    refresh. If one has stopped working, it has usually been pulled early
    &mdash; <a href="/">browse today's deals</a> instead.
  </footer>
</div>
<script src="/js/ebf-card.js?{_v("js/ebf-card.js")}"></script>
<script src="/js/keep-fresh.js?{_v("js/keep-fresh.js")}" defer></script>
<script src="/js/amazon-feed.js?{_v("js/amazon-feed.js")}"></script>
<!-- A slow fall always, a burst when a code is copied. ebf-card.js
     still owns the clipboard and the COUPON COPIED banner, so there
     is one copy implementation on the site, not two. -->
<script src="/js/coupon-confetti.js?{_v("js/coupon-confetti.js")}"></script>
</body>
</html>
"""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    OUT.write_text(body, encoding="utf-8")
    print(f"  /coupons/  {len(store)} store-wide code(s), "
          f"{len(products)} product code(s), "
          f"{len(amazon)} Amazon clip coupon(s) (ASINs only)")
    return 0


if __name__ == "__main__":
    raise SystemExit(build())
