#!/usr/bin/env python3
"""The Beauty showroom: one continuous walk, ten products a page.

WHAT MJ ASKED FOR, IN HIS WORDS
-------------------------------
"make sure you do not cut the video ... it's 1 long experience compressed
that when you're rolling it doesn't go too fast you feel slowly like you're
strolling through"; "3 items on one line so you don't block the side view";
"it goes down for 10 items till you have the next page when you turn to the
next page that's the turning view".

So: three across, ten a page laid out 3 + 3 + 3 + 1, scenery left and right
of the cards at all times, and the background never cuts.

HOW THE WALK IS MADE, AND WHAT IT HONESTLY IS
---------------------------------------------
Codex's own GAP-REVIEW-v2.md is blunt about the 29 backgrounds: they share
art direction but they are not renders of one calibrated 3D scene, and
"simply crossfading all 29 images is not an acceptable substitute for the
requested walking effect." That is correct, and this build does not pretend
otherwise.

What it does instead is a chained dolly. Scroll position drives one
continuous number along the route. Every frame is slowly pushed toward the
viewer the whole time it is on screen, and the next frame begins its own
push while the previous one is still moving and fading. Because the motion
never stops and the handover happens mid-push rather than at rest, the eye
reads forward travel rather than a slideshow. It is a walk built out of
stills, and the places where Codex flagged that the geometry disagrees are
the places the dissolve is longest, so the eye is given least to compare.

That is an honest storyboard walk. It is not a calibrated camera path, and
the file does not claim to be one.

THE PACE
--------
One page of ten products spans roughly three frames of travel. A shopper
reading the cards moves at a stroll; a shopper who flings the scrollbar is
damped by SMOOTHING so the scenery still glides rather than strobes. Nothing
moves on its own: the brief's settled default is shopper-controlled motion,
and interacting with a filter or a card freezes the background outright.

STOCK IS REAL OR THE CATEGORY IS NOT OFFERED
--------------------------------------------
The mockups show makeup compacts and brush pots. We carry none. Measured on
the live catalogue:

    Fragrance 1,448 | Hair Care 440 | Skincare 338 | Bath & Body 65
    Makeup 0 | Tools & Accessories 0

Rule 10 of the brief says to use actual catalogue data and not to invent
products, and the acceptance checklist says unsupported attributes must not
become invented filters. So Makeup and Tools & Accessories are not offered
as shoppable tabs. The route still walks past their scenery -- the makeup
bend and the accessories alcove are part of the building -- but there is no
tab promising products behind them until stock exists.
"""
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
SRC = ROOT / "categories.html"
OUT = ROOT / "beauty" / "index.html"

# Each shoppable category owns a stretch of the route, so paging inside
# Perfume never wanders into Skincare -- the brief is explicit about that.
# The numbers are frame positions in data/showroom-frames.json.
SEGMENTS = [
    {"key": "fragrance", "label": "Perfume", "sub": "Fragrance", "from": 1, "to": 12},
    {"key": "skincare", "label": "Skincare", "sub": "Skincare", "from": 13, "to": 18},
    {"key": "hair", "label": "Hair Care", "sub": "Hair Care", "from": 23, "to": 26},
    {"key": "bath", "label": "Bath & Body", "sub": "Bath & Body", "from": 26, "to": 29},
]


def block(html, start_pat, end_tag):
    i = html.index(start_pat)
    j = html.index(end_tag, i) + len(end_tag)
    return html[i:j]


def main():
    src = SRC.read_text(encoding="utf-8")
    nav = block(src, "<nav>", "</nav>")
    footer = block(src, "<footer>", "</footer>")
    # The theme block, lifted rather than retyped, so a palette change on the
    # site reaches this page too.
    theme = block(src, ":root{", "}")
    head_links = "\n".join(
        l for l in src.splitlines()
        if ("fonts.googleapis" in l or "fonts.gstatic" in l or "preconnect" in l
            or 'rel="icon"' in l))
    nav = nav.replace('class="nav-link active"', 'class="nav-link"')
    # This page lives at /beauty/, so every relative link lifted from the
    # root-level page would resolve one folder too deep. Absolutise them.
    def absolutise(html):
        html = re.sub(r'(src|href)="(?!https?:|/|#|mailto:)', r'\1="/', html)
        return html.replace('"/search.html?', '"/search?')
    nav = absolutise(nav)
    footer = absolutise(footer)

    frames = json.loads((ROOT / "data" / "showroom-frames.json").read_text())

    # Cache-bust from the file's own contents. Hand-typed version strings get
    # forgotten exactly when they matter -- the shelf shipped and nobody saw
    # it, because the browser kept serving yesterday's script.
    import hashlib
    jsv = hashlib.sha1((ROOT / "js" / "showroom.js").read_bytes()).hexdigest()[:10]

    head_links = absolutise(head_links)
    page = PAGE.format(
        theme=theme, head_links=head_links, nav=nav, footer=footer,
        jsv=jsv, frames=json.dumps(frames, separators=(",", ":")),
        segments=json.dumps(SEGMENTS, separators=(",", ":")),
    )
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(page, encoding="utf-8")
    print("wrote %s (%.0f KB, %d frames, %d shoppable categories)"
          % (OUT.relative_to(ROOT), len(page) / 1024, len(frames), len(SEGMENTS)))
    return 0


PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Beauty &amp; Personal Care — walk the showroom — Everyday Black Friday</title>
<link rel="canonical" href="https://www.blackfridaydealseveryday.com/beauty/">
<meta name="description" content="Walk the Beauty showroom: perfume, skincare, hair care and bath, ten real deals a page, with filters for who it is for, concentration and bottle size.">
<meta name="theme-color" content="#0c0b0a">
{head_links}
<link href="https://fonts.googleapis.com/css2?family=Playfair+Display:wght@600;700&family=DM+Sans:wght@400;500;700&display=swap" rel="stylesheet">
<script src="/js/shared.js?v=20261208s" defer></script>
<style>
:root{theme}
*{{box-sizing:border-box;}}
body{{margin:0;background:var(--bg);color:var(--ivory,#f6efe3);font-family:'DM Sans',system-ui,sans-serif;}}

/* ---- The walk ---------------------------------------------------------
   Two stacked frames. Both are always being pushed toward the viewer; the
   incoming one fades up while the outgoing one is still moving. The handover
   happens mid-push, which is what makes it read as travel and not as a
   slideshow. */
#walk{{position:fixed;inset:0;z-index:0;overflow:hidden;background:#0c0b0a;}}
#walk img{{position:absolute;top:50%;left:50%;width:112%;height:112%;
  object-fit:cover;transform:translate(-50%,-50%) scale(1);will-change:transform,opacity;}}
#walk::after{{content:'';position:absolute;inset:0;pointer-events:none;
  background:radial-gradient(ellipse at 50% 45%,rgba(12,11,10,.30),rgba(12,11,10,.72) 72%);}}
.walk-still #walk img{{transform:translate(-50%,-50%) scale(1)!important;}}

nav{{position:sticky;top:0;z-index:100;background:linear-gradient(180deg,rgba(32,25,17,.72),rgba(24,19,14,.64));backdrop-filter:blur(16px);border-bottom:1px solid rgba(139,99,47,.45);height:72px;display:flex;align-items:center;padding:0 24px;gap:16px;}}
.nav-logo{{display:flex;align-items:center;gap:11px;flex-shrink:0;padding-right:22px;border-right:1px solid rgba(139,99,47,.4);text-decoration:none;}}
.nav-logo img{{height:38px;width:auto;object-fit:contain;}}
.nav-logo-wm{{display:flex;flex-direction:column;line-height:.98;}}
.nav-logo-wm .w1{{font-family:'Playfair Display',Georgia,serif;font-size:13px;font-weight:600;color:var(--ivory,#f6efe3);}}
.nav-logo-wm .w2{{font-family:'Playfair Display',Georgia,serif;font-size:16px;font-weight:700;color:var(--gold2);}}
.nav-links{{display:flex;gap:4px;flex:1;min-width:0;overflow:hidden;}}
.nav-link{{color:#d9cdb8;text-decoration:none;font-size:14px;padding:8px 11px;border-radius:9px;white-space:nowrap;}}
.nav-link:hover,.nav-link.active{{color:var(--gold2);background:rgba(224,164,59,.10);}}
.nav-search{{display:flex;align-items:center;gap:8px;background:rgba(20,17,13,.7);border:1px solid rgba(139,99,47,.5);border-radius:999px;padding:8px 14px;width:min(300px,26vw);color:#9b8f7d;}}
.nav-search input{{background:none;border:none;outline:none;color:#e9ddc7;font-size:13px;width:100%;}}
.nav-right{{display:flex;align-items:center;gap:10px;flex-shrink:0;}}
.nav-alert-btn,.signin-btn{{display:flex;align-items:center;gap:7px;border-radius:999px;padding:9px 15px;font-size:13px;font-weight:600;text-decoration:none;cursor:pointer;background:rgba(20,17,13,.7);border:1px solid rgba(139,99,47,.55);color:var(--gold2);}}

main{{position:relative;z-index:2;}}

/* ---- Top category navigation: once, across the top, per decision 4 ---- */
.show-head{{padding:30px 28px 10px;text-align:center;position:relative;}}
.show-head::before{{content:'';position:absolute;left:50%;top:0;transform:translateX(-50%);
  width:min(760px,92vw);height:100%;border-radius:50%/60%;pointer-events:none;
  background:radial-gradient(ellipse at 50% 45%,rgba(10,8,6,.72),rgba(10,8,6,.34) 58%,transparent 76%);}}
.show-head h1,.show-head p{{position:relative;}}
.show-head h1{{font-family:'Playfair Display',Georgia,serif;font-size:40px;margin:0 0 4px;color:#fff;text-shadow:0 2px 24px rgba(0,0,0,.6);}}
.show-head p{{margin:0;color:#dcd0ba;font-size:14.5px;text-shadow:0 1px 10px rgba(0,0,0,.7);}}
.cat-tabs{{position:relative;display:flex;flex-wrap:wrap;gap:9px;justify-content:center;padding:16px 20px 6px;}}
.cat-tab{{padding:9px 19px;border-radius:999px;border:1px solid rgba(139,99,47,.6);
  background:rgba(22,18,13,.62);backdrop-filter:blur(9px);color:#e4d8c2;font-size:14px;
  font-weight:600;cursor:pointer;transition:.15s;}}
.cat-tab:hover{{border-color:var(--gold);color:var(--gold2);}}
.cat-tab.active{{background:linear-gradient(110deg,#c78b36,#f7d891 48%,#d39a42);color:#241b10;border-color:transparent;}}

.show-wrap{{display:flex;gap:26px;align-items:flex-start;
  /* Scenery has to stay visible at BOTH sides -- that was MJ's second rule,
     so the shopping column is capped well short of the window. */
  max-width:1180px;margin:0 auto;padding:12px 24px 60px;}}

/* ---- Filters: narrow, warm translucent glass, thin gold edge ---------- */
.fpanel{{width:285px;flex-shrink:0;position:sticky;top:88px;border-radius:18px;
  border:1px solid rgba(226,184,106,.42);
  background:linear-gradient(160deg,rgba(54,42,28,.60),rgba(28,23,17,.58));
  backdrop-filter:blur(17px);box-shadow:0 18px 50px rgba(0,0,0,.45),inset 0 1px rgba(255,255,255,.10);
  overflow:hidden;}}
.fpanel h2{{font-family:'Playfair Display',Georgia,serif;font-size:21px;margin:0;padding:15px 18px 10px;color:var(--gold2);}}
.shelf{{display:flex;align-items:flex-end;justify-content:center;gap:6px;height:62px;padding:0 14px 8px;
  border-bottom:1px solid rgba(226,184,106,.22);}}
.shelf img{{height:100%;width:auto;object-fit:contain;filter:drop-shadow(0 4px 10px rgba(0,0,0,.5));}}
.fgrp{{padding:12px 18px;border-bottom:1px solid rgba(226,184,106,.16);}}
.fgrp:last-child{{border-bottom:none;}}
.fgrp h4{{margin:0 0 9px;font-size:11.5px;letter-spacing:.09em;text-transform:uppercase;color:var(--gold2);font-weight:700;}}
.fchips{{display:flex;flex-wrap:wrap;gap:7px;}}
.fchip{{padding:6px 11px;border-radius:999px;border:1px solid rgba(139,99,47,.55);
  background:rgba(16,13,10,.55);color:#e2d6c0;font-size:12.5px;cursor:pointer;}}
.fchip:hover{{border-color:var(--gold);}}
.fchip.on{{background:linear-gradient(110deg,#c78b36,#f7d891 48%,#d39a42);color:#241b10;border-color:transparent;font-weight:700;}}
.fchip i{{font-style:normal;opacity:.62;font-size:11px;margin-left:3px;}}
.prow{{display:flex;gap:7px;align-items:center;}}
.prow input{{width:100%;background:rgba(16,13,10,.6);border:1px solid rgba(139,99,47,.5);
  border-radius:9px;padding:7px 9px;color:#e9ddc7;font-size:13px;outline:none;}}
.facts{{padding:12px 18px;display:flex;gap:9px;}}
.btn-reset,.btn-show{{flex:1;border-radius:999px;padding:10px;font-size:13px;font-weight:700;cursor:pointer;}}
.btn-reset{{background:rgba(16,13,10,.6);border:1px solid rgba(139,99,47,.55);color:#e2d6c0;}}
.btn-show{{flex:1.3;border:none;background:linear-gradient(110deg,#c78b36,#f7d891 48%,#d39a42);color:#241b10;}}

/* ---- The shopping column: three across, 3+3+3+1 ---------------------- */
.shop{{flex:1;min-width:0;}}
.applied{{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:14px;min-height:0;}}
.achip{{display:flex;align-items:center;gap:7px;padding:6px 12px;border-radius:999px;
  background:rgba(22,18,13,.68);border:1px solid rgba(139,99,47,.55);color:#e9ddc7;font-size:12.5px;}}
.achip button{{background:none;border:none;color:#bda87f;cursor:pointer;font-size:13px;padding:0;}}
.grid{{display:grid;grid-template-columns:repeat(3,1fr);gap:18px;}}
.card{{background:linear-gradient(165deg,rgba(246,239,227,.96),rgba(236,227,210,.93));
  border-radius:16px;overflow:hidden;box-shadow:0 14px 34px rgba(0,0,0,.40);
  display:flex;flex-direction:column;text-decoration:none;color:#241b10;}}
.card .pic{{height:168px;background:#fff;display:flex;align-items:center;justify-content:center;padding:12px;}}
.card .pic img{{max-width:100%;max-height:100%;object-fit:contain;}}
.card .body{{padding:11px 13px 13px;display:flex;flex-direction:column;gap:6px;flex:1;}}
.card .ttl{{font-size:13.2px;line-height:1.34;font-weight:500;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;}}
.card .store{{font-size:11px;color:#6d5f49;text-transform:uppercase;letter-spacing:.05em;}}
.card .price{{font-size:17px;font-weight:700;}}
.card .was{{font-size:12.5px;color:#7d6f58;text-decoration:line-through;margin-left:6px;font-weight:400;}}
.card .view{{margin-top:auto;text-align:center;padding:9px;border-radius:999px;
  background:linear-gradient(110deg,#c78b36,#f7d891 48%,#d39a42);color:#241b10;font-weight:700;font-size:13px;}}

/* ---- The turn -------------------------------------------------------- */
.turnbar{{margin-top:30px;display:flex;align-items:center;justify-content:center;gap:12px;}}
.turn{{display:flex;align-items:center;gap:10px;padding:13px 27px;border-radius:999px;border:none;
  background:linear-gradient(110deg,#c78b36,#f7d891 48%,#d39a42);color:#241b10;
  font-size:15px;font-weight:700;cursor:pointer;box-shadow:0 8px 26px rgba(186,118,40,.35);}}
.turn[disabled]{{opacity:.4;cursor:default;box-shadow:none;}}
.turn.back{{background:rgba(22,18,13,.7);border:1px solid rgba(139,99,47,.6);color:#e4d8c2;}}
.pagenote{{text-align:center;color:#cdc0a9;font-size:13px;margin-top:11px;text-shadow:0 1px 8px rgba(0,0,0,.7);}}
.turning .shop{{opacity:.14;transition:opacity .5s;}}
.empty{{padding:40px;text-align:center;color:#dcd0ba;background:rgba(22,18,13,.6);
  border:1px solid rgba(139,99,47,.45);border-radius:16px;}}

footer{{position:relative;z-index:2;background:var(--surface,#141210);}}
.motionbar{{position:fixed;right:16px;bottom:16px;z-index:60;display:flex;gap:8px;}}
.motionbar button{{padding:8px 14px;border-radius:999px;border:1px solid rgba(139,99,47,.6);
  background:rgba(18,15,11,.82);backdrop-filter:blur(8px);color:#e2d6c0;font-size:12.5px;cursor:pointer;}}

@media (max-width:980px){{
  .show-wrap{{flex-direction:column;}}
  .fpanel{{width:100%;position:static;}}
  .grid{{grid-template-columns:repeat(2,1fr);}}
}}
@media (max-width:620px){{ .grid{{grid-template-columns:1fr;}} .show-head h1{{font-size:30px;}} }}
@media (prefers-reduced-motion:reduce){{
  #walk img{{transform:translate(-50%,-50%) scale(1)!important;transition:none!important;}}
}}
</style>
</head>
<body>
<div id="walk" aria-hidden="true"></div>
{nav}

<main>
  <div class="show-head">
    <h1>Beauty &amp; Personal Care</h1>
    <p>Walk the showroom. Ten deals a stop, then turn the corner.</p>
  </div>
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
      <div class="grid" id="grid"></div>
      <div class="turnbar" id="turnbar"></div>
      <div class="pagenote" id="pagenote"></div>
    </section>
  </div>
</main>

<div class="motionbar">
  <button id="motion-toggle" onclick="SHOW.toggleMotion()">Freeze the view</button>
</div>

{footer}

<script>window.SHOWROOM_FRAMES={frames};window.SHOWROOM_SEGMENTS={segments};</script>
<script src="/js/showroom.js?v={jsv}"></script>
<script src="/js/cookie-consent.js?v=20261207a"></script>
</body>
</html>
"""

if __name__ == "__main__":
    sys.exit(main())
