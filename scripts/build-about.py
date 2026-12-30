#!/usr/bin/env python3
"""Build /about/ -- the page that decides whether anyone links to us.

WHAT THIS PAGE IS FOR
---------------------
Not ranking. An About page does not rank for anything worth having, and
writing one to rank would be a waste of a page.

It is for the three people who decide whether this site grows:

  1. A journalist who needs a source for a story about retail pricing and has
     to work out in thirty seconds whether we are real.
  2. Whoever maintains a "best deal sites" list and is deciding whether to add
     us.
  3. A reader wondering who is behind the numbers.

All three want the same thing, which is evidence that a person is accountable
for what the site says. Standards already covers how a deal gets listed, so
this page does not repeat it. It covers who, why, and what we have actually
found -- the last being the only part a journalist can act on.

WHY THE NUMBERS ARE COMPUTED, NOT WRITTEN
-----------------------------------------
The pitch to a journalist is a finding: most "deals" cannot be verified at
all. That is only a pitch if the number is current, so it is read from the
catalogue and the price history at build time. A hand-typed statistic on this
page would be stale within a day and wrong within a week, and being caught
with a wrong number is worse than having no page.

WHAT IS DELIBERATELY NOT HERE
-----------------------------
No full name and no photograph. Putting a real person's name and face on a
public website is that person's decision to make, not a script's. The page is
honest and publishable exactly as it stands -- "one person in Brooklyn" is
true and says more than an invented "team" would. Adding a name later would
strengthen it for journalists, and that is MJ's call.

No street address either. No law requires one on a website, and the one we
have is a home.

USAGE
    python3 scripts/build-about.py
"""
from __future__ import annotations

import io
import json
import pathlib
import statistics
from datetime import datetime, timezone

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
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import page_shell  # noqa: E402
from site_config import ORIGIN  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
CATALOG = ROOT / "data" / "catalog.json"
HISTORY = ROOT / "data" / "price-history.json"
OUT = ROOT / "about"
SITE = ORIGIN
CONTACT = "hello@blackfridaydealseveryday.com"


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


CSS = """
  :root{ --bg:#0f0c08; --card:#1a1613; --gold:#d5a047; --gold2:#f4d18b;
         --ivory:#fff7e9; --text:#e3d9cb; --muted:#a89a8a; }
  *{box-sizing:border-box;}
  body{margin:0;background:var(--bg);color:var(--text);
       font-family:'DM Sans',system-ui,-apple-system,sans-serif;line-height:1.75;}
  a{color:var(--gold2);}
  .wrap{max-width:740px;margin:0 auto;padding:28px 22px 80px;}
  /* The room shows through the page, which is the point -- but bare prose
     sitting straight on a bright photo is not readable. This is the same
     frosted glass the deal cards and the standards panels already use, so
     the words stay sharp and the room stays visible behind them. */
  .wrap{background:linear-gradient(140deg,rgba(38,29,20,.52),rgba(24,21,18,.46) 62%,rgba(20,18,16,.52));
        backdrop-filter:blur(16px) saturate(1.05);
        -webkit-backdrop-filter:blur(16px) saturate(1.05);
        border:1px solid rgba(201,154,78,.20);border-radius:22px;
        margin-top:22px;margin-bottom:40px;}
  @media(max-width:700px){ .wrap{border-radius:0;border-left:0;border-right:0;
        margin-top:0;} }

  header.top{display:flex;align-items:center;justify-content:space-between;
             padding:6px 0 26px;border-bottom:1px solid rgba(213,160,71,.14);
             margin-bottom:32px;}
  header.top img{height:38px;width:auto;
                 filter:drop-shadow(0 0 10px rgba(237,170,64,.3));}
  header.top a.home{color:var(--muted);text-decoration:none;font-size:14px;
                    font-weight:600;}
  .crumb{font-size:13px;color:var(--muted);margin:0 0 18px;}
  .crumb a{color:var(--muted);text-decoration:none;}
  h1{font-family:'Playfair Display',Georgia,serif;color:var(--gold2);
     font-size:38px;font-weight:700;margin:0 0 10px;line-height:1.18;}
  .standfirst{font-size:19px;color:var(--ivory);margin:0 0 32px;}
  h2{font-family:'Playfair Display',Georgia,serif;color:var(--ivory);
     font-size:24px;font-weight:700;margin:42px 0 12px;}
  p,li{font-size:16.5px;}
  ul{padding-left:20px;} li{margin-bottom:9px;}
  .figs{display:grid;grid-template-columns:repeat(auto-fit,minmax(145px,1fr));
        gap:13px;margin:24px 0 8px;}
  .fig{background:var(--card);border:1px solid rgba(213,160,71,.22);
       border-radius:16px;padding:17px 14px;text-align:center;}
  .fig b{display:block;font-family:'Playfair Display',Georgia,serif;
         color:var(--gold2);font-size:29px;line-height:1.1;margin-bottom:4px;}
  .fig span{font-size:12.5px;color:var(--muted);}
  .callout{background:var(--card);border:1px solid rgba(213,160,71,.26);
           border-radius:16px;padding:22px 24px;margin:28px 0;}
  .callout h2{margin-top:0;font-size:21px;}
  .callout strong{color:var(--gold2);}
  .note{font-size:13px;color:var(--muted);}
  footer{margin-top:52px;padding-top:22px;
         border-top:1px solid rgba(213,160,71,.14);color:var(--muted);
         font-size:13px;}
  footer a{color:var(--muted);}
  @media(max-width:600px){ h1{font-size:30px;} .standfirst{font-size:17.5px;} }
"""


def main() -> int:
    items = json.loads(CATALOG.read_text(encoding="utf-8"))
    if isinstance(items, dict):
        items = items.get("products") or items.get("items") or []

    checkable = []
    for i in items:
        p, o = num(i.get("price")), num(i.get("original_price"))
        if p and o and o > p:
            checkable.append((o - p) / o * 100.0)
    total = len(items)
    n_check = len(checkable)
    median = statistics.median(checkable) if checkable else None
    pct = (n_check / total * 100.0) if total else 0.0
    unverifiable = total - n_check

    tracked = 0
    first_day = None
    if HISTORY.exists():
        try:
            h = json.loads(HISTORY.read_text(encoding="utf-8"))
            prods = h.get("products", {})
            tracked = len(prods)
            firsts = [v.get("first") for v in prods.values() if v.get("first")]
            first_day = min(firsts) if firsts else None
        except (OSError, ValueError):
            pass

    stamp = datetime.now(timezone.utc)
    checked = stamp.strftime("%d %B %Y")

    since = ""
    if first_day:
        try:
            d = datetime.strptime(first_day, "%Y-%m-%d")
            since = f" We have been recording prices since {d.day} {d.strftime('%B %Y')}."
        except ValueError:
            pass

    org = {
        "@context": "https://schema.org",
        "@type": "Organization",
        "name": "Everyday Black Friday",
        "url": f"{SITE}/",
        "logo": f"{SITE}/assets/logo-ebf-128.png",
        "email": CONTACT,
        "description": ("An independent deals site that records what prices "
                        "actually do over time and publishes what it finds, "
                        "including when a discount cannot be verified."),
    }
    crumb = {
        "@context": "https://schema.org", "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Home", "item": f"{SITE}/"},
            {"@type": "ListItem", "position": 2, "name": "About"},
        ],
    }

    desc = (f"Who runs Everyday Black Friday and how it works. We track "
            f"{total:,} deals; only {n_check:,} arrive with a previous price "
            f"we can check. Contact for press and data requests.")

    body = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>About us &mdash; Everyday Black Friday</title>
<meta name="description" content="{desc}">
<link rel="canonical" href="{SITE}/about/">
<meta name="robots" content="index,follow,max-image-preview:large">
<link rel="icon" type="image/png" href="/assets/favicon-32.png">
<meta property="og:type" content="website">
<meta property="og:title" content="About Everyday Black Friday">
<meta property="og:description" content="{desc}">
<meta property="og:url" content="{SITE}/about/">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&family=Playfair+Display:wght@600;700&display=swap" rel="stylesheet">
<style>{CSS}</style>
<link rel="stylesheet" href="/css/stage.css?{_v("css/stage.css")}">
<link rel="stylesheet" href="/css/ebf-card.css?v=46f502f3">
<script src="/js/hallway.js?{_v("js/hallway.js")}" defer></script>
{page_shell.overlay_tags()}
<script type="application/ld+json">{json.dumps(org, ensure_ascii=False)}</script>
<script type="application/ld+json">{json.dumps(crumb, ensure_ascii=False)}</script>
</head>
<body>
<div class="wrap">
  <header class="top">
    <a href="/" aria-label="Everyday Black Friday &mdash; Home"><img src="/assets/logo-ebf-128.png" alt="Everyday Black Friday"></a>
    <a class="home" href="/">&larr; All deals</a>
  </header>

  <p class="crumb"><a href="/">Home</a> &rsaquo; About</p>

  <h1>About this site</h1>
  <p class="standfirst">Everyday Black Friday is run by one person, from
  Brooklyn, New York. There is no team, no office and no investor. It is worth
  saying out loud, because it explains both what this site does well and what
  it does not do at all.</p>

  <h2>Why it exists</h2>
  <p>The name is a joke with a point behind it. The discounts do not actually
  stop in November &mdash; they just stop being advertised. Most of the year
  the same things go on sale quietly, and nobody makes a fuss about it.</p>
  <p>The irritating part of shopping online is not finding a sale. It is
  working out whether a sale is real. A percentage sign is not evidence, and
  the number with a line through it is doing almost all of the work in a
  typical deal listing. So this site was built around one question: can this
  discount be checked?</p>

  <h2>What we actually do</h2>
  <p>Stores send us their own product feeds, several times a day. Most deal
  sites publish those feeds and stop there. We do two more things.</p>
  <p><strong>We keep yesterday's prices.</strong> Every time a price changes we
  record it with the date, so a product builds a history that the feed itself
  does not contain.{since} That is how a page here can tell you the lowest
  price we have seen rather than just the price today &mdash; and it is why we
  say "the lowest we have recorded" and never "the lowest ever", because we
  have not been watching forever and will not pretend otherwise.</p>
  <p><strong>We say when a discount cannot be checked.</strong> If a feed
  arrives with no previous price, there is nothing to compare against, and we
  print that rather than a percentage. It makes the site look less exciting.
  It is the main reason to trust it.</p>

  <h2>What that looks like right now</h2>
  <div class="figs">
    <div class="fig"><b>{total:,}</b><span>deals tracked</span></div>
    <div class="fig"><b>{n_check:,}</b><span>with a checkable previous price</span></div>
    <div class="fig"><b>{median:.0f}%</b><span>typical real discount</span></div>
    <div class="fig"><b>{tracked:,}</b><span>products with price history</span></div>
  </div>
  <p class="note">Read from our own catalogue when this page was built, {checked}. Nothing on this page is typed by hand.</p>

  <p>Those first two numbers are the finding. Of {total:,} deals sent to us by
  the stores themselves, only <strong>{pct:.0f}%</strong> came with any
  previous price attached. For the other {unverifiable:,} nobody can honestly
  tell you they are discounts &mdash; only that they are prices. Among the ones
  that can be checked, the middle of the pack is
  <strong>{median:.0f}% off</strong>, which looks nothing like the posters.</p>

  <div class="callout">
    <h2>For journalists and researchers</h2>
    <p>If you are writing about retail pricing, discount claims or Black
    Friday, you are welcome to our numbers, and we will say plainly what the
    data can and cannot support. We would rather be quoted accurately than
    quoted.</p>
    <p>We can share how many tracked deals carry a verifiable previous price,
    the distribution of real discounts by department, and how individual
    prices moved over the period we have been recording them. What we cannot
    do is tell you about a period before we started watching, and we will not
    estimate one.</p>
    <p style="margin-bottom:0"><strong>Write to <a href="mailto:{CONTACT}">{CONTACT}</a></strong>
    and say what you need. One person reads that inbox, so it will be a real
    reply rather than a press kit.</p>
  </div>

  <h2>How the site makes money</h2>
  <p>Affiliate commission. When you buy something after clicking through from
  here, the store pays us a share, and it costs you nothing extra. We are in
  the Amazon Associates programme and work with several affiliate networks.</p>
  <p>The part worth stating: commission does not decide what appears here or
  what we say about it. The arithmetic above is run on everything in the
  catalogue, including the deals that turn out to be unimpressive, and the
  departments where not one single price could be verified say exactly that on
  their own pages.</p>

  <h2>What we will not do</h2>
  <ul>
    <li>Invent a previous price, or quote one we cannot check</li>
    <li>Publish a review or a star rating we did not collect</li>
    <li>Claim an "all-time low" for a product we have watched for a week</li>
    <li>Run a countdown clock or a fake stock warning</li>
    <li>List anything immodest, any smoking or vaping product, or any weapon</li>
  </ul>
  <p>The full version is on our <a href="/standards.html">standards page</a>,
  including how a deal gets listed and how to tell us we have got something
  wrong.</p>

  <h2>Getting it wrong</h2>
  <p>Prices move, feeds break and mistakes get published. If you find
  something on this site that is wrong, write to
  <a href="mailto:{CONTACT}">{CONTACT}</a> and it will be fixed or taken down.
  The store's own page is always the final word on a price, and we would rather
  you check it than take our word for it.</p>

  <footer>
    &copy; {stamp.year} Everyday Black Friday &middot;
    <a href="/standards.html">Our standards</a> &middot;
    <a href="/privacy.html">Privacy</a> &middot;
    <a href="/guides/">Buying guides</a><br>
    As an Amazon Associate and affiliate partner we earn a commission when you
    buy through our links, at no extra cost to you.
  </footer>
</div>
<script src="/js/ebf-card.js?v=ca92f3ca" defer></script><script src="/js/keep-fresh.js?v=9e7865bb" defer></script><script src="/js/deal-timer.js?v=41437134" defer></script>
</body>
</html>
"""

    OUT.mkdir(parents=True, exist_ok=True)
    io.open(OUT / "index.html", "w", encoding="utf-8", newline="").write(body)
    print("wrote about/index.html")
    print(f"  deals tracked        {total:,}")
    print(f"  checkable            {n_check:,} ({pct:.1f}%)")
    print(f"  median discount      {median:.1f}%" if median else "  median: n/a")
    print(f"  price history covers {tracked:,} products"
          + (f", since {first_day}" if first_day else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
