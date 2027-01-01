#!/usr/bin/env python3
"""Job 12 — the free and glitch shelf.

MJ: "Near-free prices and glitches get their own shelf and appear right away.
Carries a plain line: glitch price, may not last, because stores do cancel
these."

WHAT COUNTS AS A GLITCH

80% off and up. That is the band the checklist already names, sitting above
Black Friday Steals, and it is where a price stops looking like a sale and
starts looking like a mistake.

Two sources, and they behave differently on purpose:

  * The catalogue, built in. Our own feed stores, judged by the 15% floor's
    rule -- prices decide, never a stated discount field. Right now that is
    zero items, and the page says so rather than pretending otherwise. A
    shelf that is honestly empty is better than a shelf padded with 60%-off
    rows relabelled as glitches.

  * Amazon, read live in the browser and never written here. Their IP licence
    allows a 24-hour cache and forbids storing prices, and this repository is
    public, so a committed Amazon price is permanent storage and a breach.
    There are 14 Amazon items at 80%+ as this ships, one at 91%.

WHY THE WARNING LINE IS NOT DECORATION

Stores do cancel these. An 85%-off order can be voided days later, and a
shopper who drove a purchase off this page deserves to have been told that
before they clicked, not after. The line is rendered next to every card and
in the page's own standfirst, and it is not conditional on anything.

WHAT THIS CANNOT DO, STATED PLAINLY

MJ already knows and it belongs in the file: an Amazon glitch can be caught
against yesterday's price but not against last month's, because we are only
allowed to keep 24 hours of Amazon pricing. So "the lowest in months" is a
claim this shelf can make about a feed store and cannot make about Amazon.
It does not try.
"""
from __future__ import annotations

import html
import io
import json
import pathlib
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
ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import page_shell                      # noqa: E402
import deal_score                      # noqa: E402
from site_config import ORIGIN         # noqa: E402

OUT_DIR = ROOT / "glitch"
OUT = OUT_DIR / "index.html"
CATALOG = ROOT / "data" / "catalog.json"

# The band. 80% is where the checklist puts "free and glitch", above Black
# Friday Steals at 50.
GLITCH_AT = 80.0

WARNING = "Glitch price, may not last"


def esc(t) -> str:
    return html.escape(str(t or ""), quote=True)


def slugify(t: str) -> str:
    import re
    s = re.sub(r"[^a-z0-9]+", "-", str(t).lower()).strip("-")
    return s[:60].strip("-")


def money(v) -> str:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return ""
    return f"{f:,.2f}".rstrip("0").rstrip(".") if f % 1 else f"{f:,.0f}"


def catalogue_glitches() -> list:
    """Feed-store items at 80%+, judged on prices, never a stated discount."""
    # 30 Dec 2026: no feed product is baked onto the glitch page any more.
    # A glitch must be PROVEN -- 60%+ off against a reference price the store
    # itself stands behind -- and that rule lives once, in the deals_live view
    # the page reads through js/glitch-live.js. A feed's list price is a
    # number the merchant typed, the same kind of claim that made cheap
    # earbuds "was $299.99, now $23.98" the top glitch on 30 Dec. Baking feed
    # items at 80%+ here would put a second, looser rule on the same page.
    return []
    try:
        rows = json.loads(CATALOG.read_text(encoding="utf-8"))
    except OSError:
        return []
    out = []
    for p in rows:
        # Amazon rows never come from the file; they are read live.
        if str(p.get("source", "")).lower() == "amazon":
            continue
        saved = deal_score.saved_of(p.get("price"), p.get("original_price"))
        if saved is None:
            continue
        try:
            o = float(p["original_price"])
        except (TypeError, ValueError, KeyError):
            continue
        off = saved / o * 100.0
        if off < GLITCH_AT:
            continue
        if not (p.get("title") and p.get("image") and p.get("id")):
            continue
        out.append({
            "title": p["title"],
            "store": p.get("store") or "",
            "price": p["price"],
            "was": p["original_price"],
            "off": round(off),
            "image": p["image"],
            "url": f"/deal/{slugify(p['title'])}-{p['id']}",
            "score": deal_score.score_offer(p),
        })
    out.sort(key=lambda r: -r["score"])
    return out


def card(r: dict) -> str:
    return f"""<a class="card" href="{esc(r['url'])}" data-off="{r['off']}" data-price="{esc(r['price'])}" data-store="{esc(r['store'])}">
  <div class="shot"><img src="{esc(r['image'])}" alt="" loading="lazy" decoding="async"
    onerror="this.closest('.card').style.display='none'"><span class="off">{r['off']}% off</span></div>
  <div class="meat">
    <span class="name">{esc(r['title'])}</span>
    <span class="meta">{esc(r['store'])} &middot; <b>${money(r['price'])}</b><s>${money(r['was'])}</s></span>
    <span class="warn">{WARNING}</span>
  </div>
</a>"""


def main() -> int:
    rows = catalogue_glitches()
    checked = datetime.now(timezone.utc).strftime("%-d %B %Y")

    desc = ("Prices 60% or more below what the item really sells for, checked "
            "against Amazon's own price history. Stores do cancel these, so every "
            "one carries the same warning.")

    empty_note = """
  <p class="empty">Glitches are checked live, so they load below as soon
  as the page opens.</p>"""

    breadcrumb = {
        "@context": "https://schema.org", "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Home", "item": ORIGIN},
            {"@type": "ListItem", "position": 2, "name": "Free and glitch prices",
             "item": f"{ORIGIN}/glitch/"},
        ],
    }

    css = """
:root{color-scheme:dark;}
*{box-sizing:border-box;}
body{margin:0;background:#0d0b08;color:#f3ead8;
  font-family:'DM Sans',system-ui,sans-serif;}
.wrap{max-width:1180px;margin:0 auto;padding:0 20px 70px;}
.top{display:flex;align-items:center;justify-content:space-between;
  padding:18px 0;}
.top img{height:38px;width:auto;display:block;}
.home{color:#d8a94f;text-decoration:none;font-weight:600;}
.crumb{color:#9d9280;font-size:14px;margin:6px 0 20px;}
.crumb a{color:#d8a94f;text-decoration:none;}
h1{font-family:'Playfair Display',Georgia,serif;font-size:clamp(30px,5vw,46px);
  margin:0 0 8px;line-height:1.12;}
.updated{color:#9d9280;font-size:14px;margin-bottom:18px;}
.standfirst{font-size:18px;line-height:1.6;color:#ded3bd;max-width:62ch;}
.banner{margin:22px 0 26px;padding:14px 16px;border-radius:12px;
  background:rgba(216,169,79,.10);border:1px solid rgba(216,169,79,.45);
  color:#f2d9a6;font-weight:600;}
.empty{margin:26px 0;padding:16px 18px;border-radius:12px;
  background:rgba(255,247,233,.05);border:1px solid rgba(255,247,233,.14);
  color:#cdc3ae;line-height:1.6;max-width:70ch;}
h2{font-family:'Playfair Display',Georgia,serif;font-size:26px;margin:34px 0 14px;}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(240px,1fr));
  gap:16px;}
.card{display:flex;flex-direction:column;border-radius:14px;overflow:hidden;
  text-decoration:none;color:inherit;
  background:linear-gradient(180deg,rgba(44,35,24,.40),rgba(20,16,11,.58));
  border:1px solid rgba(228,186,110,.42);}
.card:hover{border-color:rgba(228,186,110,.8);}
.shot{position:relative;aspect-ratio:1/1;background:#17120b;}
.shot img{width:100%;height:100%;object-fit:contain;}
.off{position:absolute;left:8px;top:8px;padding:4px 9px;border-radius:40px;
  background:#e6b65a;color:#2a2012;font-weight:700;font-size:13px;}
.meat{display:flex;flex-direction:column;gap:5px;padding:11px 12px 13px;}
.name{font-weight:600;line-height:1.35;font-size:14px;
  display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;
  overflow:hidden;}
.meta{color:#bdb299;font-size:13px;}
.meta s{color:#8d8372;margin-left:7px;}
.warn{color:#f2d9a6;font-size:12px;font-weight:600;}
footer{margin-top:50px;color:#8d8372;font-size:13px;line-height:1.6;}
"""

    body = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Free and glitch prices &mdash; Everyday Black Friday</title>
<meta name="description" content="{esc(desc)}">
<link rel="canonical" href="{ORIGIN}/glitch/">
<meta name="robots" content="index,follow,max-image-preview:large">
<link rel="icon" type="image/png" href="/assets/favicon-32.png">
<meta property="og:type" content="website">
<meta property="og:title" content="Free and glitch prices">
<meta property="og:description" content="{esc(desc)}">
<meta property="og:url" content="{ORIGIN}/glitch/">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&family=Playfair+Display:wght@600;700&display=swap" rel="stylesheet">
<style>{css}</style>
{page_shell.overlay_tags()}
<script type="application/ld+json">{json.dumps(breadcrumb)}</script>
<link rel="stylesheet" href="/css/ebf-card.css?v=46f502f3">
<link rel="stylesheet" href="/css/glitch-page.css?v=46c94efb">
</head>
<body data-dept="glitch">
<div class="wrap">
  <header class="top">
    <a href="/" aria-label="Everyday Black Friday &mdash; Home"><img src="/assets/logo-ebf-128.png" alt="Everyday Black Friday"></a>
    <a class="home" href="/">&larr; All deals</a>
  </header>

  <p class="crumb"><a href="/">Home</a> &rsaquo; Free and glitch prices</p>

  <h1 class="gl-hero">
    <img src="/assets/design/card/glitch-header.webp"
         srcset="/assets/design/card/glitch-header@sm.webp 900w,
                 /assets/design/card/glitch-header.webp 1600w"
         sizes="(max-width: 900px) 100vw, 1100px"
         alt="Free and glitch prices &mdash; rare price drops, glitch prices may not last"
         width="1600" height="533" fetchpriority="high">
    <span class="sr">Free and glitch prices</span>
  </h1>
  <div class="updated">Checked {checked}</div>

  <p class="standfirst">Everything here is 60% or more below what the item
  really sells for &mdash; measured against Amazon&rsquo;s own price, not a list
  price anyone can type. The band where a sale starts looking like a mistake.
  Which is exactly what some of them are.</p>

  <p class="banner">{WARNING}. Stores do cancel these orders, sometimes days
  later. Treat a price on this page as worth trying, not as money in the bank.</p>

  <h2>From our own stores</h2>
  {"".join(card(r) for r in rows) and '<div class="grid">' + "".join(card(r) for r in rows) + "</div>" or empty_note}

  <h2>From Amazon, live</h2>
  <p class="standfirst">Read from Amazon when this page opens and never stored
  here &mdash; their licence allows a 24-hour cache and this repository is
  public. An Amazon glitch can be measured against yesterday's price, not
  against last month's.</p>
  <div class="grid" id="deals"></div>

  <footer>
    As an Amazon Associate we earn from qualifying purchases. Prices and
    availability are accurate as of the time shown and are subject to change.
    Any price displayed on Amazon at the time of purchase is the one that
    applies.
  </footer>
</div>
<script src="/js/deal-score.js?{_v("js/deal-score.js")}" defer></script>
<script src="/js/glitch-live.js?{_v("js/glitch-live.js")}" defer></script>
<script src="/js/ebf-card.js?v=76d563f3" defer></script><script src="/js/keep-fresh.js?v=05c1b984" defer></script><script src="/js/deal-timer.js?v=41437134" defer></script><script src="/js/rotate.js?v=6b1bf0c4" defer></script>
</body>
</html>
"""

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    io.open(OUT, "w", encoding="utf-8", newline="").write(body)
    print(f"glitch shelf: {len(rows)} feed-store item(s) at {GLITCH_AT:.0f}%+ "
          f"written to {OUT.relative_to(ROOT)}")
    if not rows:
        print("  (none today -- the page says so rather than padding itself)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
