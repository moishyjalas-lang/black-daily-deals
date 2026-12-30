#!/usr/bin/env python3
"""The Beauty showroom, built INTO the Beauty department page.

WHY IT WORKS THIS WAY, AND WHAT WENT WRONG FIRST
------------------------------------------------
The first version wrote a brand new page at /beauty/ and linked it from
nowhere. It was live, it worked, and no shopper on earth could reach it:
every Beauty link on the site -- 4,680 of them -- points at /deals/beauty/.
MJ clicked Beauty, got the old page, and was right that a professional
build does not ship a page with no door into it.

So the showroom is not a page of its own any more. It is what
/deals/beauty/ now is. That address already carries every link on the site
and whatever Google has indexed, so nothing needs rewiring and nobody has
to type a second address. One website.

WHAT IS KEPT FROM THE HUB, DELIBERATELY
---------------------------------------
This reads the hub that build-department-hubs.py just generated and keeps
its head (title, canonical, description), its header, its partner offers
and -- this matters -- its original editorial: "Why the discounts here look
so large" and "Three things worth knowing". That writing is the
department's search bet. Only the flat product grid in the middle is
replaced, because that is precisely what the showroom is a better version
of.

Which means ORDER MATTERS: this runs AFTER build-department-hubs.py, or the
hub overwrites the showroom later the same night and nobody notices until a
shopper does. Both workflows are wired that way, and check-reachable.py
fails the gate if the walk goes missing from the page.

MJ'S THREE RULES, WHICH THE LAYOUT SERVES
-----------------------------------------
One long experience that never cuts and moves at a stroll; three items a
line so the showroom stays visible at both sides; ten items down the page,
and then the turn IS the next page.
"""
import hashlib
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import pathlib as _pl, sys as _sys  # noqa: E402
_sys.path.insert(0, str(_pl.Path(__file__).resolve().parent))
import asset_stamp  # noqa: E402
HUB = ROOT / "deals" / "beauty" / "index.html"
ALIAS = ROOT / "beauty" / "index.html"

# Codex asked why only four tabs. Everything, Makeup and Tools are here now.
# Makeup and Tools hold no product we can show -- their stock is Amazon
# partner records with no image and no price -- but hiding the tab told a
# shopper the department does not exist, which is worse than telling them
# where it is sold. An empty shelf now shows the partner band instead.
SEGMENTS = [
    {"key": "all", "label": "Everything", "sub": None, "from": 1, "to": 29},
    {"key": "fragrance", "label": "Perfume", "sub": "Fragrance", "from": 1, "to": 12},
    {"key": "skincare", "label": "Skincare", "sub": "Skincare", "from": 13, "to": 18},
    {"key": "makeup", "label": "Makeup", "sub": "Makeup", "from": 19, "to": 23},
    {"key": "hair", "label": "Hair Care", "sub": "Hair Care", "from": 23, "to": 26},
    {"key": "tools", "label": "Tools & Accessories", "sub": "Tools & Accessories",
     "from": 24, "to": 26},
    {"key": "bath", "label": "Bath & Body", "sub": "Bath & Body", "from": 26, "to": 29},
]

CSS = """
<style id="showroom-css">
/* The walk sits behind everything. Two layers leapfrog; both are moving
   whenever they are on screen, and the handover lands mid-push, which is
   what makes it read as travel rather than a slideshow. */
#walk{position:fixed;inset:0;z-index:0;overflow:hidden;background:#0c0b0a;}
/* Oversized on purpose. The incoming frame starts BEHIND the viewer -- it
   scales up from about 0.88 as it arrives -- so at 112% its edges would
   creep into shot. 136% keeps the frame full at every point of the push. */
#walk img{position:absolute;top:50%;left:50%;width:136%;height:136%;object-fit:cover;
  transform:translate(-50%,-50%) scale(1);will-change:transform,opacity;}
/* MJ, 8 Dec: "not one place should be black over there". The brief says the
   same thing -- warm translucent glass, no blacked-out backgrounds. So this
   is a warm amber veil, barely there, only enough to keep the ivory cards
   sitting on something. It is not a black vignette and it must not become
   one again. */
#walk::after{content:'';position:absolute;inset:0;pointer-events:none;
  background:radial-gradient(ellipse at 50% 44%,rgba(74,48,20,.06),rgba(58,38,18,.30) 78%);}
body.walk-still #walk img{transform:translate(-50%,-50%) scale(1)!important;}
body > *:not(#walk){position:relative;z-index:2;}

/* The hub's own header sits on bright sky now that the showroom is behind
   it. Give the top of the page a soft scrim so the title, the updated line
   and the partner heading stay readable, rather than shouting with a heavier
   text shadow. */
.wrap > .top, .wrap > h1, .wrap > .updated, .wrap > section:first-of-type{position:relative;}
.wrap::before{content:none;}
.wrap{position:relative;}
.wrap > *{position:relative;z-index:1;}
/* MJ, 8 Dec: "The lead is not professional, it's not like the rest of the
   website with the bars all the way to the side." The department hub ships
   with a minimal header -- a logo and an "All deals" link -- while every
   other page on the site carries the full navigation bar across the top.
   On a page that is now the showroom, that reads as a different website.
   So the real nav goes on, and the hub's little header comes off. */
nav{position:sticky;top:0;z-index:100;display:flex;align-items:center;height:72px;
  padding:0 24px;gap:16px;
  background:linear-gradient(180deg,rgba(46,34,20,.80),rgba(32,24,16,.72));
  backdrop-filter:blur(16px);border-bottom:1px solid rgba(226,184,106,.45);}
.nav-logo{display:flex;align-items:center;gap:11px;flex-shrink:0;padding-right:22px;
  border-right:1px solid rgba(226,184,106,.4);text-decoration:none;}
.nav-logo img{height:38px;width:auto;object-fit:contain;}
.nav-logo-wm{display:flex;flex-direction:column;line-height:.98;}
.nav-logo-wm .w1{font-family:'Playfair Display',Georgia,serif;font-size:13px;font-weight:600;color:#f6efe3;}
.nav-logo-wm .w2{font-family:'Playfair Display',Georgia,serif;font-size:16px;font-weight:700;color:#f4d18b;}
.nav-links{display:flex;gap:4px;flex:1;min-width:0;overflow:hidden;}
.nav-link{color:#e4d8c2;text-decoration:none;font-size:14px;padding:8px 11px;
  border-radius:9px;white-space:nowrap;}
.nav-link:hover{color:#f4d18b;background:rgba(224,164,59,.14);}
.nav-search{display:flex;align-items:center;gap:8px;background:rgba(40,30,18,.55);
  border:1px solid rgba(226,184,106,.45);border-radius:999px;padding:8px 14px;
  width:min(300px,24vw);color:#c7b89d;}
.nav-search input{background:none;border:none;outline:none;color:#f0e5cf;font-size:13px;width:100%;}
.nav-right{display:flex;align-items:center;gap:10px;flex-shrink:0;}
.nav-alert-btn,.signin-btn{display:flex;align-items:center;gap:7px;border-radius:999px;
  padding:9px 15px;font-size:13px;font-weight:600;text-decoration:none;cursor:pointer;
  background:rgba(40,30,18,.55);border:1px solid rgba(226,184,106,.5);color:#f4d18b;
  font-family:inherit;}
.wrap > .top{display:none;}
@media (max-width:1100px){ .nav-search{display:none;} }
@media (max-width:860px){ .nav-links{overflow-x:auto;} }

/* Legibility without a dark box: the type carries its own soft warm halo. */
/* Scoped to the page furniture ONLY. The first version said ".wrap a",
   which caught every product card -- dark text on ivory wearing a dark
   halo, so the titles and prices read as smudged and faded. The cards are
   their own light surface and want no shadow at all. */
.wrap > h1,.wrap > .updated,.wrap > .crumb,.wrap > .top,.wrap > .top a,
.wrap > nav,.wrap > nav a,.wrap > p{
  text-shadow:0 1px 2px rgba(38,24,9,.95),0 2px 10px rgba(32,20,8,.85),
              0 4px 26px rgba(28,17,7,.70);}
/* Pale gold on a pale showroom is unreadable however much shadow it wears.
   The title goes white, like the mockup's, and the breadcrumb and date go
   bright enough to read. The halo does the rest -- no dark box. */
.wrap > h1{color:#ffffff!important;}
.wrap > .crumb,.wrap > .crumb a,.wrap > .updated{color:#f0e3cb!important;}
.scard,.scard *{text-shadow:none!important;}


.cat-tabs{display:flex;flex-wrap:wrap;gap:9px;justify-content:center;margin:4px 0 18px;}
/* Each tab carries a coin of the real product photo, so the row at the top
   looks like the showroom rather than four identical gold pills. */
.cat-tab{display:flex;align-items:center;gap:10px;padding:7px 20px 7px 7px;
  border-radius:999px;border:1px solid rgba(226,184,106,.52);
  background:linear-gradient(150deg,rgba(84,64,40,.60),rgba(50,38,27,.56));
  backdrop-filter:blur(11px);color:#eadcc2;font-size:14.5px;
  font-weight:600;cursor:pointer;font-family:inherit;
  box-shadow:0 8px 22px rgba(44,28,12,.32),inset 0 1px rgba(255,255,255,.12);}
.cat-tab img{width:40px;height:40px;border-radius:50%;object-fit:cover;flex-shrink:0;
  box-shadow:0 2px 8px rgba(30,18,8,.45),0 0 0 1px rgba(246,212,142,.55);}
.cat-tab:hover{border-color:#d5a047;color:#f4d18b;}
.cat-tab.active{background:linear-gradient(110deg,#c78b36,#f7d891 48%,#d39a42);
  color:#241b10;border-color:transparent;
  box-shadow:0 10px 26px rgba(186,118,40,.40),inset 0 1px rgba(255,255,255,.5);}
.cat-tab.active img{box-shadow:0 2px 8px rgba(30,18,8,.4),0 0 0 2px rgba(255,255,255,.75);}

/* MEASURED OFF CODEX'S MOCKUP, not guessed. On its 1536px canvas:
     filter panel   x 172 -> 458      286 wide
     gap to grid                       43
     three cards    x 501 -> 1422     293 each, 22 apart
     scenery kept                     114 clear at the right
   which totals 1250px of content. The hub ships .wrap at max-width 900px,
   so everything was being squeezed into two thirds of the width -- that is
   why it read as too small. The arithmetic checks out at 1250:
   (1250 - 286 - 43 - 44) / 3 = 292, against 293 measured. */
.wrap{max-width:1250px!important;}
.show-wrap{display:flex;gap:43px;align-items:flex-start;margin:0 0 10px;}
.fpanel{width:286px;flex-shrink:0;position:sticky;top:18px;border-radius:22px;
  border:1px solid rgba(232,192,114,.30);
  /* The brief asks for warm translucent glass with diffused lavender, green,
     honey-gold and pearl-blue glows inside it -- that streak of colour is
     what makes it the showroom's panel and not a grey sidebar. Each glow is
     a soft blob well under the surface, never a luminous tube. */
  background:
    radial-gradient(120px 90px at 14% 8%,rgba(190,156,236,.40),transparent 70%),
    radial-gradient(130px 96px at 88% 26%,rgba(148,210,160,.34),transparent 72%),
    radial-gradient(150px 110px at 20% 62%,rgba(246,212,142,.40),transparent 72%),
    radial-gradient(130px 100px at 82% 88%,rgba(158,198,232,.34),transparent 72%),
    /* Codex: "too solid and crowded ... warmer transparent glass, softer
       coloured edges, more breathing room." The fill drops from .52/.50 to
       .34/.30 so the showroom reads through it, the blur goes up to carry
       the legibility the opacity used to, and the hard gold rule becomes a
       soft coloured halo instead of a drawn line. */
    linear-gradient(160deg,rgba(84,64,40,.34),rgba(46,36,26,.30));
  backdrop-filter:blur(26px) saturate(1.2);
  box-shadow:0 20px 60px rgba(40,25,10,.34),
             inset 0 1px rgba(255,255,255,.20),
             0 0 0 1px rgba(232,192,114,.16),
             0 0 34px rgba(214,170,250,.10);
  overflow:hidden;}
.fpanel h2{font-family:'Playfair Display',Georgia,serif;font-size:21px;margin:0;
  padding:17px 19px 11px;color:#f7dba0;font-weight:700;}
.shelf{display:flex;align-items:flex-end;justify-content:center;height:58px;
  padding:0 12px 7px;border-bottom:1px solid rgba(226,184,106,.22);}
.shelf img{height:100%;width:auto;object-fit:contain;filter:drop-shadow(0 4px 10px rgba(0,0,0,.5));}
.fgrp{padding:15px 19px;border-bottom:1px solid rgba(226,184,106,.10);}
.fgrp:last-child{border-bottom:none;}
.fgrp h4{margin:0 0 11px;font-size:11.5px;letter-spacing:.09em;text-transform:uppercase;
  color:#f4d18b;font-weight:700;}
.fchips{display:flex;flex-wrap:wrap;gap:8px;}
.fchip{padding:7px 13px;border-radius:999px;border:1px solid rgba(232,192,114,.26);
  background:rgba(28,22,15,.40);color:#eadcc2;font-size:12.5px;cursor:pointer;
  font-family:inherit;backdrop-filter:blur(6px);}
.fchip:hover{border-color:#d5a047;}
.fchip.on{background:linear-gradient(110deg,#c78b36,#f7d891 48%,#d39a42);color:#241b10;
  border-color:transparent;font-weight:700;}
.fchip i{font-style:normal;opacity:.62;font-size:11px;margin-left:3px;}
.prow{display:flex;gap:7px;}
.bsearch{width:100%;margin:0 0 9px;background:rgba(16,13,10,.6);
  border:1px solid rgba(139,99,47,.5);border-radius:9px;padding:7px 10px;
  color:#e9ddc7;font-size:13px;outline:none;font-family:inherit;}
.bsearch::placeholder{color:#9b8f7d;}
.bsearch:focus{border-color:var(--gold,#d5a047);}
.prow input{width:100%;background:rgba(16,13,10,.6);border:1px solid rgba(139,99,47,.5);
  border-radius:9px;padding:7px 9px;color:#e9ddc7;font-size:13px;outline:none;font-family:inherit;}
.facts{padding:11px 17px;display:flex;gap:9px;}
.btn-reset,.btn-show{flex:1;border-radius:999px;padding:10px;font-size:13px;font-weight:700;
  cursor:pointer;font-family:inherit;}
.btn-reset{background:rgba(16,13,10,.6);border:1px solid rgba(139,99,47,.55);color:#e2d6c0;}
.btn-show{flex:1.3;border:none;background:linear-gradient(110deg,#c78b36,#f7d891 48%,#d39a42);color:#241b10;}

.shop{flex:1;min-width:0;}
.applied{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:12px;}
.achip{display:flex;align-items:center;gap:7px;padding:6px 12px;border-radius:999px;
  background:rgba(22,18,13,.70);border:1px solid rgba(139,99,47,.55);color:#e9ddc7;font-size:12.5px;}
.achip button{background:none;border:none;color:#bda87f;cursor:pointer;font-size:13px;padding:0;}
/* Three across. MJ's second rule: never block the side view. */
#show-grid{display:grid;grid-template-columns:repeat(3,1fr);gap:22px;}
/* Codex: "the white product-photo blocks overpower the scenery." The
   merchant photo itself is untouched -- it has to be accurate -- but the
   card around it stops being a white slab: warmer, a little translucent,
   and a soft edge instead of a hard rectangle. */
/* Whitish and see-through: the room should read through the card, not be
   blocked by it. Light cream-white, well under half opaque, with enough
   blur behind it that the text stays crisp against a busy showroom. */
.scard{background:linear-gradient(165deg,rgba(255,253,248,.46),rgba(250,246,237,.38));
  border-radius:17px;overflow:hidden;backdrop-filter:blur(17px) saturate(1.08);
  box-shadow:0 16px 38px rgba(34,20,8,.34),inset 0 1px rgba(255,255,255,.5),
             0 0 0 1px rgba(232,192,114,.22);
  display:flex;flex-direction:column;text-decoration:none;color:#241b10;}
/* The photo keeps a clean light ground so the product reads true, but it
   is warmed very slightly and no longer pure #fff, which is what made it
   punch a hole in the showroom. */
.scard .pic{height:200px;background:linear-gradient(180deg,rgba(255,255,255,.42),rgba(252,248,240,.30));
  display:flex;align-items:center;justify-content:center;padding:13px;}
.scard .pic img{max-width:100%;max-height:100%;object-fit:contain;}
.scard .body{padding:10px 12px 12px;display:flex;flex-direction:column;gap:5px;flex:1;}
.scard .ttl{font-size:13px;line-height:1.33;font-weight:500;display:-webkit-box;
  -webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;}
.scard .store{font-size:10.5px;color:#5f513c;text-transform:uppercase;letter-spacing:.05em;}
/* The hub paints .price in gold, which is right on its dark cards and
   unreadable on the showroom's ivory ones. State the colour here. */
.scard .price{font-size:16.5px;font-weight:700;color:#241b0e;}
.scard .was{font-size:12px;color:#6b5e49;text-decoration:line-through;margin-left:6px;font-weight:400;}
.scard .view{margin-top:auto;text-align:center;padding:9px;border-radius:999px;
  background:linear-gradient(110deg,#c78b36,#f7d891 48%,#d39a42);color:#241b10;font-weight:700;font-size:13px;}

.turnbar{margin-top:26px;display:flex;justify-content:center;gap:12px;}
.turn{display:flex;align-items:center;gap:9px;padding:13px 26px;border-radius:999px;border:none;
  background:linear-gradient(110deg,#c78b36,#f7d891 48%,#d39a42);color:#241b10;font-size:15px;
  font-weight:700;cursor:pointer;box-shadow:0 8px 26px rgba(186,118,40,.35);font-family:inherit;}
.turn.back{background:rgba(22,18,13,.72);border:1px solid rgba(139,99,47,.6);color:#e4d8c2;}
.pagenote{text-align:center;color:#cdc0a9;font-size:13px;margin-top:10px;}
body.turning .shop{opacity:.14;transition:opacity .5s;}
.sempty{padding:36px;text-align:center;color:#dcd0ba;background:rgba(22,18,13,.64);
  border:1px solid rgba(139,99,47,.45);border-radius:15px;}
.motionbar{position:fixed;right:16px;bottom:16px;z-index:60;display:flex;gap:8px;}
.motionbar button{padding:8px 14px;border-radius:999px;border:1px solid rgba(139,99,47,.6);
  background:rgba(18,15,11,.84);backdrop-filter:blur(8px);color:#e2d6c0;font-size:12.5px;
  cursor:pointer;font-family:inherit;}
/* Everything the hub painted in near-black now sits over the showroom, and
   MJ's rule is that no part of this page is black. The partner notice, the
   figure tiles, the callout and the editorial all become the same warm
   translucent glass as the filter panel, so the walk shows through them
   instead of being covered by a slab. */
/* :not(.scard) matters. These selectors target the partner notices by their
   affiliate domains -- and the moment the product cards got their real
   affiliate links, every card started matching too and turned translucent,
   so the store name and the old price vanished into the showroom. The cards
   are a light surface of their own and must never be caught by this. */
.wrap .callout,.wrap .fig,.wrap .readmore,
.wrap a[href*="jdoqocy"]:not(.scard),.wrap a[href*="dpbolvw"]:not(.scard),
.wrap a[href*="kqzyfj"]:not(.scard),.wrap a[href*="tkqlhce"]:not(.scard),
.wrap a[href*="anrdoezrs"]:not(.scard){
  background:linear-gradient(158deg,rgba(84,64,40,.56),rgba(50,38,27,.52))!important;
  border:1px solid rgba(232,192,114,.42)!important;
  backdrop-filter:blur(15px) saturate(1.1);
  box-shadow:0 14px 38px rgba(44,28,12,.34),inset 0 1px rgba(255,255,255,.13);}
#walk{background:#1d1408;}
.motionbar button{background:linear-gradient(150deg,rgba(84,64,40,.78),rgba(52,40,28,.74));}

@media (max-width:980px){
  .show-wrap{flex-direction:column;}
  .fpanel{width:100%;position:static;}
  #show-grid{grid-template-columns:repeat(2,1fr);}
}
@media (max-width:620px){ #show-grid{grid-template-columns:1fr;} }
@media (prefers-reduced-motion:reduce){
  #walk img{transform:translate(-50%,-50%) scale(1)!important;}
}
</style>
"""

SITE_NAV = """
<nav>
  <a class="nav-logo" href="/" aria-label="Everyday Black Friday — Home">
    <img src="/assets/logo-ebf-128.png" alt="Everyday Black Friday logo" width="128" height="128">
    <span class="nav-logo-wm"><span class="w1">Everyday</span><span class="w2">Black Friday</span></span>
  </a>
  <div class="nav-links">
    <a class="nav-link" href="/">Home</a>
    <a class="nav-link" href="/black-friday/">Black Friday</a>
    <a class="nav-link" href="/about/">About</a>
    <a class="nav-link" href="/categories">Categories</a>
    <a class="nav-link" href="/search">Deals</a>
    <a class="nav-link" href="/guides/">Guides</a>
    <a class="nav-link" href="/alerts">Alerts</a>
    <a class="nav-link" href="/plans/">Gift Plans</a>
    <a class="nav-link" href="/membership">Pro</a>
  </div>
  <div class="nav-search">
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="11" cy="11" r="8"/><path d="m21 21-4.35-4.35"/></svg>
    <input type="text" id="searchInput" placeholder="Search for deals, categories, and more" autocomplete="off" onkeydown="if(event.key==='Enter'){var q=this.value.trim();if(q)location.href='/search.html?q='+encodeURIComponent(q);}">
  </div>
  <div class="nav-right">
    <a class="nav-alert-btn" href="/alerts">
      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M18 8A6 6 0 0 0 6 8c0 7-3 9-3 9h18s-3-2-3-9"/><path d="M13.73 21a2 2 0 0 1-3.46 0"/></svg>
      Deal Alerts
    </a>
    <!-- NO SIGN-IN BUTTON HERE, deliberately.
         This header used to carry one wired to EBF.openSignInModal(). That
         function lives in js/shared.js, and page_shell.py does NOT load
         shared.js on department hubs -- MJ's instruction of 6 Dec was that
         the sign-in popups stay where they already are rather than spreading
         to pages that never had one. So the button threw "EBF is not
         defined" on every click and signed nobody in. No other department
         hub has a Sign In control; this one is now consistent with them.
         If sign-in should reach the hubs, that is a deliberate change to
         page_shell.py, not a button that silently fails. -->
  </div>
</nav>
"""

SHOWROOM = """
<div class="cat-tabs" id="cat-tabs"></div>
<div class="show-wrap">
  <aside class="fpanel">
    <h2>Filters</h2>
    <div class="shelf" id="shelf"></div>
    <div id="fbody"></div>
    <div class="facts">
      <button class="btn-reset" onclick="SHOW.reset()">Reset</button>
      <button class="btn-show" onclick="SHOW.apply()">Show results</button>
    </div>
  </aside>
  <section class="shop">
    <div class="applied" id="applied"></div>
    <div id="show-grid"></div>
    <div class="turnbar" id="turnbar"></div>
    <div class="pagenote" id="pagenote"></div>
  </section>
</div>
<div class="motionbar">
  <button id="tour-play" onclick="SHOW.playTour()">Play the tour</button>
  <button onclick="SHOW.skipStop()">Skip ahead</button>
  <button id="motion-toggle" onclick="SHOW.toggleMotion()">Freeze the view</button>
</div>
"""

# /beauty/ was published earlier tonight, so it must not start returning a
# 404 for anyone who already has the address.
ALIAS_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<title>Beauty &amp; Personal Care &mdash; Everyday Black Friday</title>
<link rel="canonical" href="https://www.blackfridaydealseveryday.com/deals/beauty/">
<meta name="robots" content="noindex,follow">
<meta http-equiv="refresh" content="0;url=/deals/beauty/">
<script>location.replace('/deals/beauty/');</script>
</head>
<body><p>The Beauty showroom is at <a href="/deals/beauty/">/deals/beauty/</a>.</p></body>
</html>
"""


def main():
    if not HUB.exists():
        print("deals/beauty/index.html is missing -- run build-department-hubs.py first")
        return 1
    html = HUB.read_text(encoding="utf-8")

    if 'id="walk"' in html:
        # The showroom is already injected, but showroom.js may have changed
        # since. The cache-bust string is content-hashed off that file, so it
        # MUST be re-stamped here -- otherwise a JS fix ships to the repo and
        # never reaches a browser, which has bitten this build once already.
        jsv = asset_stamp.stamp_of("js/showroom.js")
        fresh = re.sub(r'/js/showroom\.js\?v=[0-9a-f]+',
                       "/js/showroom.js?v=" + jsv, html)
        if fresh != html:
            HUB.write_text(fresh, encoding="utf-8")
            print("showroom.js changed -- cache version re-stamped to " + jsv)
        else:
            print("hub already carries the showroom, version already current")
        return 0

    frames = json.loads((ROOT / "data" / "showroom-frames.json").read_text())
    jsv = asset_stamp.stamp_of("js/showroom.js")

    # The hub now puts its partner message at the bottom by itself, and adds
    # a shelf-tile section under the grid, so this no longer moves anything.
    # It did until 8 Dec, and the moment the hub changed, that slicing
    # duplicated the whole editorial -- two "Three things worth knowing" on
    # a live page. Replace the flat product grid and nothing else.
    # The grid carries id="deals" since 20 Dec, when the pin bar began
    # filtering it in place. Match either spelling rather than the exact
    # string -- an exact match here broke the whole showroom build the
    # moment one attribute was added to that tag.
    # Replace the whole shopping block, not just the grid. Since 20 Dec the
    # grid is wrapped in <div class="shoprow"><aside Filters><div gridwrap>,
    # so cutting from the grid alone left shoprow and gridwrap opened and
    # never closed -- two unbalanced divs on the live Beauty page, plus an
    # orphan Filters rail with no grid to filter. Falls back to the bare grid
    # for a page built before that wrapper existed.
    m = re.search(r'<div class="shoprow">', html)
    if not m:
        m = re.search(r'<div class="grid"(?: id="deals")?>', html)
    if not m:
        raise SystemExit("build-showroom: no product grid found in " + str(path))
    start = m.start()
    # Search for the end marker AFTER the grid, not from the top of the file.
    # On 20 Dec the hub moved "Everything inside X" ABOVE the grid, so
    # html.index() found that section before `start`, end came out lower than
    # start, and the splice duplicated everything between them -- two product
    # grids and two Filters rails on the live Beauty page, with duplicate
    # element ids. Anchoring the search to `start` makes the slice correct
    # wherever that section sits.
    end = None
    # "Everything inside X" now sits ABOVE the grid, so it is no longer the
    # first thing after it; the prose below the products is.
    for marker in ('<p class="standfirst">', '<div class="readmore">',
                   '<section class="shelves">'):
        at = html.find(marker, start)
        if at != -1:
            end = at
            break
    if end is None:
        raise SystemExit(
            "build-showroom: no section found after the grid in " + str(path))
    html = html[:start] + SHOWROOM + "\n  " + html[end:]

    html = html.replace("</head>", CSS + "</head>", 1)
    html = re.sub(r"(<body[^>]*>)",
                  r'\1\n<div id="walk" aria-hidden="true"></div>\n' + SITE_NAV.strip(),
                  html, count=1)
    tail = ('<script>window.SHOWROOM_FRAMES=%s;window.SHOWROOM_SEGMENTS=%s;</script>\n'
            '<script src="/js/showroom.js?v=%s"></script>\n</body>'
            % (json.dumps(frames, separators=(",", ":")),
               json.dumps(SEGMENTS, separators=(",", ":")), jsv))
    html = html.replace("</body>", tail, 1)

    HUB.write_text(html, encoding="utf-8")
    ALIAS.parent.mkdir(parents=True, exist_ok=True)
    ALIAS.write_text(ALIAS_PAGE, encoding="utf-8")
    print("showroom built into deals/beauty/index.html (%.0f KB, %d frames, "
          "%d shoppable categories); /beauty/ redirects there"
          % (len(html) / 1024, len(frames), len(SEGMENTS)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
