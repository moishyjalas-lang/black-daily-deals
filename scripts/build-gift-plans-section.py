#!/usr/bin/env python3
"""
The gift-planner section on the homepage, built from real stock.

Written INTO index.html at build time, the same way scripts/build-daily-bests.py
writes the Daily Bests strip, and for the same two reasons:

  * Googlebot downloads index.html and does not run our JavaScript, so a block
    assembled in the browser is an empty grid as far as Search is concerned.
  * a photograph has to be a REAL merchant photograph of something we actually
    sell today. The first version of this section was hand-written with three
    text-only cards and no pictures, which is both dull and against the rule
    that nothing on this site stands in for a real image.

Every tile here is a department we genuinely stock, with a real product
photograph from that department and the real number of deals in it. If a
department is thin it does not get a tile, so the section cannot advertise a
shelf we cannot fill.

Amazon products are excluded. Amazon images may only be used through the
Product Advertising API, which we do not have, so none of their photographs
appear anywhere we build.

  python3 scripts/build-gift-plans-section.py     # after build-catalog.py
"""
from __future__ import annotations

import collections
import html
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
CATALOG = ROOT / "data" / "catalog.json"
PAGE = ROOT / "index.html"

HOME_NOTE = ("<!-- The gift-planner promo band was removed from the home page\n"
             "     on 20 Dec 2026. The planner itself is at /plans/ and is\n"
             "     linked from the nav, categories, search, alerts, profile\n"
             "     and membership. -->")

BEGIN = "<!-- BEGIN Gift plans - scripts/build-gift-plans-section.py -->"
END = "<!-- END Gift plans -->"

# Where the section is placed when the markers are not there yet: immediately
# before the Daily Bests strip, which puts it under the hero and the statement
# line without touching either.
ANCHOR = "<!-- BEGIN EBF Daily Bests - scripts/build-daily-bests.py -->"

# Plain English for a department slug, and the gift it suggests. The wording is
# ours; the photograph and the count underneath it come from the catalogue.
DEPARTMENTS = {
    "beauty": ("Beauty and fragrance", "Perfume, skincare, the good stuff"),
    "pets": ("For the pet", "Beds, toys, food and treats"),
    "health": ("Health and vitamins", "Supplements and everyday care"),
    "garden": ("Garden and plants", "Living plants, flowers, tools"),
    "electronics": ("Electronics", "Headphones, cameras, gadgets"),
    "computers": ("Computers and office", "Laptops, screens, desk kit"),
    "collectibles-art": ("Collectibles and art", "Models, prints, figures"),
    "home": ("For the home", "Kitchen, bedroom, bathroom"),
    "auto": ("Car and garage", "Dash cams, chargers, tools"),
    "toys": ("Toys and games", "For the little ones"),
    "videogames": ("Video games", "Consoles, games, controllers"),
    "books": ("Books", "Something to read"),
    "food": ("Food and treats", "Hampers, chocolate, coffee"),
    "music": ("Music", "Instruments and records"),
    "tools": ("Tools", "For the person who fixes things"),
    "sports": ("Sport and outdoors", "Kit for getting out"),
    "baby": ("For the baby", "Everything a new arrival needs"),
}

# A department needs this many sellable products before it gets a tile. Below
# it the tile leads somewhere nearly empty, which looks broken to a shopper and
# reads as a soft 404 to Google.
MIN_STOCK = 20
MAX_TILES = 12

# A photograph has to be a real hosted image. A data: URI or a relative path is
# not a merchant photo.
GOOD_IMG = re.compile(r"^https://", re.I)

# Amazon's own image CDNs. Excluding the Amazon STORE is not enough: a feed
# from another merchant can carry a photograph hosted on Amazon's servers, and
# hotlinking one of those is the same breach whoever is selling the product.
# Exactly one product in the catalogue does this today -- a Corel title whose
# image sits on images-na.ssl-images-amazon.com -- and the first run of this
# script picked it as the hero for Computers.
AMAZON_IMG_HOSTS = (
    "ssl-images-amazon.com", "images-amazon.com", "media-amazon.com",
    "m.media-amazon.com", "images-na.ssl-images-amazon.com",
)


def amazon_hosted(url: str) -> bool:
    try:
        host = url.split("/")[2].lower()
    except IndexError:
        return False
    return any(host == h or host.endswith("." + h) for h in AMAZON_IMG_HOSTS)


def esc(v: object) -> str:
    return html.escape(str(v or ""), quote=True)


def sellable(rows: list[dict]) -> list[dict]:
    out = []
    for r in rows:
        if not isinstance(r, dict):
            continue
        store = (r.get("store") or "").lower()
        if "amazon" in store:
            continue  # their images need the API we do not have
        img = r.get("image") or ""
        try:
            price = float(r.get("price") or 0)
        except (TypeError, ValueError):
            continue
        if price <= 0 or not r.get("affiliate_url") or not GOOD_IMG.match(img):
            continue
        if amazon_hosted(img):
            continue
        if not r.get("title"):
            continue
        out.append(r)
    return out


# A homepage photograph may not be heavier than this. The first build picked a
# 7.9 MB PNG for one tile and two more over 1 MB -- on a phone that is a slow,
# expensive page, and Core Web Vitals feed the same Search ranking we are
# trying to repair. Nothing here is worth 7.9 MB.
MAX_IMG_BYTES = 600_000
HEAD_TIMEOUT = 6


def image_bytes(url: str) -> int | None:
    """Content-Length from a HEAD request, or None if the host will not say.

    Deliberately forgiving: a host that refuses HEAD, answers slowly or omits
    the header must not cost us the tile. Unknown size is accepted -- the cap
    is here to catch the 7.9 MB outlier, not to police every photograph.
    """
    try:
        import urllib.request
        req = urllib.request.Request(url, method="HEAD",
                                     headers={"User-Agent": "EBF-build/1.0"})
        with urllib.request.urlopen(req, timeout=HEAD_TIMEOUT) as r:
            n = r.headers.get("Content-Length")
            return int(n) if n and n.isdigit() else None
    except Exception:
        return None


def pick_photo(items: list[dict]) -> dict | None:
    """One product to stand for the department.

    Preferred: a settled product type and a genuine merchant was-price, which
    in practice is the listing whose photography is a proper studio shot
    rather than a phone picture on a white wall. Dearest first, for the same
    reason -- then the first candidate whose file is not absurdly heavy.
    """
    settled = [i for i in items if i.get("ptype_status") == "ok"]
    pool = settled or items
    withwas = [i for i in pool if i.get("original_price")]
    pool = withwas or pool
    ranked = sorted(pool, key=lambda i: -float(i.get("price") or 0))

    # Check a handful, not the whole department: this runs for every tile and
    # a HEAD request each is enough latency already.
    for cand in ranked[:12]:
        size = image_bytes(cand["image"])
        if size is None or size <= MAX_IMG_BYTES:
            return cand
    return ranked[0] if ranked else None


def build() -> str:
    rows = json.loads(CATALOG.read_text(encoding="utf-8"))
    items = sellable(rows)
    by_dept: dict[str, list[dict]] = collections.defaultdict(list)
    for i in items:
        if i.get("category"):
            by_dept[i["category"]].append(i)

    tiles = []
    for slug, group in sorted(by_dept.items(), key=lambda kv: -len(kv[1])):
        if slug not in DEPARTMENTS or len(group) < MIN_STOCK:
            continue
        label, blurb = DEPARTMENTS[slug]
        hero = pick_photo(group)
        if not hero:
            continue
        tiles.append(
            f'      <a class="gp-tile" href="/plans/">\n'
            f'        <span class="gp-shot"><img src="{esc(hero["image"])}" '
            f'alt="{esc(label)} — for example {esc(hero["title"])[:90]}" '
            f'loading="lazy" decoding="async" width="300" height="300"\n'
            f'          onerror="this.closest(\'.gp-tile\').style.display=\'none\'"></span>\n'
            f'        <span class="gp-txt"><strong>{esc(label)}</strong>'
            f'<em>{esc(blurb)}</em>'
            f'<b>{len(group):,} deals</b></span>\n'
            f'      </a>'
        )
        if len(tiles) >= MAX_TILES:
            break

    if not tiles:
        return ""

    total = sum(len(g) for s, g in by_dept.items()
                if s in DEPARTMENTS and len(g) >= MIN_STOCK)

    return f"""{BEGIN}
<!-- Built to the picture MJ sent on 10 Dec: a glass panel inside a glowing
     gold frame, three real photographed presents on pedestals, each with the
     dark gold-rimmed nameplate carrying the EBF seal, and the two buttons.
     The box photographs are real -- assets/plans/box-*.webp -- not drawings.
     Rebuild this whenever the catalogue is rebuilt; do not hand-edit it. -->
<section class="section gp-section" id="gift-plans" aria-labelledby="gp-h">
  <div class="gp-wrap">
    <h2 id="gp-h"><span>Gift Planner</span></h2>
    <p class="gp-lede">Plan it, share it, nobody buys the same thing twice.</p>

    <div class="gp-stage">
      <a class="gp-box" href="/plans/">
        <img src="/assets/plans/box-birthday.webp" alt="" width="200" height="200"
             loading="lazy" decoding="async">
        <span class="gp-plate"><i></i>Birthday</span>
      </a>
      <a class="gp-box gp-mid" href="/plans/">
        <img src="/assets/plans/box-wedding.webp" alt="" width="240" height="240"
             loading="lazy" decoding="async">
        <span class="gp-plate"><i></i>Wedding<br>&amp; New Home</span>
      </a>
      <a class="gp-box" href="/plans/">
        <img src="/assets/plans/box-college.webp" alt="" width="200" height="200"
             loading="lazy" decoding="async">
        <span class="gp-plate"><i></i>College Move-In</span>
      </a>
    </div>

    <div class="gp-cta">
      <a class="gp-go" href="/plans/">Start my plan</a>
      <a class="gp-go ghost" href="/plans/">Share the still-needed list</a>
    </div>
    <p class="gp-foot">Free &middot; 25 occasions &middot; {total:,} deals behind them
      &middot; your family never needs an account</p>
  </div>
</section>
<style>
.gp-section{{padding:40px 0 46px}}

/* The frame from the picture: a gold rounded rectangle with light inside it,
   over glass. No black fill -- the page shows through, which is the whole
   point MJ keeps making. */
.gp-wrap{{max-width:1180px;margin:0 auto;padding:40px 34px 38px;position:relative;
  border-radius:26px;text-align:center;
  background:linear-gradient(180deg,rgba(44,35,24,.34),rgba(20,16,11,.52));
  -webkit-backdrop-filter:blur(10px) saturate(1.1);backdrop-filter:blur(10px) saturate(1.1);
  border:1.5px solid rgba(232,194,118,.62);
  box-shadow:inset 0 0 0 1px rgba(252,236,198,.18),
             0 0 34px rgba(216,169,79,.22),
             0 20px 60px rgba(0,0,0,.42);}}

/* "Gift Planner" with a gold rule either side, as drawn. */
.gp-wrap h2{{display:flex;align-items:center;justify-content:center;gap:20px;
  margin:0 0 8px;font-family:'Playfair Display',Georgia,serif;font-weight:700;
  font-size:clamp(30px,4.4vw,50px);color:#f6e7c6;letter-spacing:.01em;
  text-shadow:0 2px 18px rgba(216,169,79,.35);}}
.gp-wrap h2::before,.gp-wrap h2::after{{content:"";height:1px;flex:1 1 60px;
  max-width:190px;background:linear-gradient(90deg,transparent,rgba(232,194,118,.85),transparent);}}
.gp-lede{{margin:0 0 30px;font-family:'Playfair Display',Georgia,serif;
  font-style:italic;font-size:clamp(15px,2vw,21px);color:#e7d3ac;}}

/* The three presents, the middle one raised, each on its own lit pedestal. */
.gp-stage{{display:flex;align-items:flex-end;justify-content:center;
  gap:clamp(14px,4vw,56px);flex-wrap:wrap;margin-bottom:30px;}}
.gp-box{{position:relative;display:flex;flex-direction:column;align-items:center;
  text-decoration:none;transition:transform .2s;}}
.gp-box:hover{{transform:translateY(-4px);}}
.gp-box img{{width:clamp(120px,17vw,200px);height:auto;display:block;
  filter:drop-shadow(0 16px 26px rgba(0,0,0,.5));}}
.gp-mid img{{width:clamp(146px,21vw,244px);}}
/* the larger box puts its ribbon higher, so its plate drops to match */
.gp-mid .gp-plate{{top:66%;}}
/* the pedestal: a lit ellipse under the box, not a drawn plinth */
.gp-box::after{{content:"";position:absolute;left:50%;bottom:-16px;
  transform:translateX(-50%);width:84%;height:20px;border-radius:50%;
  background:radial-gradient(ellipse at center,rgba(240,197,118,.42),transparent 70%);}}

/* The nameplate from the picture: dark plate, gold rim, the EBF seal on it. */
.gp-plate{{position:absolute;top:62%;left:50%;transform:translate(-50%,-50%);
  display:flex;flex-direction:column;align-items:center;gap:3px;
  padding:9px 15px;border-radius:7px;
  background:linear-gradient(180deg,rgba(28,22,15,.93),rgba(16,13,9,.95));
  border:1.5px solid rgba(232,194,118,.8);
  box-shadow:inset 0 0 0 1px rgba(252,236,198,.2),0 4px 14px rgba(0,0,0,.5);
  font-family:'Playfair Display',Georgia,serif;font-size:clamp(11px,1.5vw,15px);
  line-height:1.2;color:#f4e6c7;white-space:nowrap;}}
.gp-plate i{{display:block;width:17px;height:17px;border-radius:50%;
  background:url(/assets/logo-ebf-128.png) center/contain no-repeat;
  box-shadow:0 0 0 1.5px rgba(232,194,118,.75);}}

.gp-cta{{display:flex;gap:14px;justify-content:center;flex-wrap:wrap;margin-bottom:14px;}}
.gp-go{{display:inline-block;padding:13px 30px;border-radius:9px;
  font-family:'Playfair Display',Georgia,serif;font-size:16px;font-weight:700;
  text-decoration:none;transition:transform .15s,box-shadow .15s;
  background:linear-gradient(180deg,#f3dba4,#d8a94f);color:#241a0c;
  box-shadow:0 6px 20px rgba(216,169,79,.34);}}
.gp-go.ghost{{background:linear-gradient(180deg,rgba(44,35,24,.45),rgba(20,16,11,.6));
  color:#f0ddb4;border:1px solid rgba(232,194,118,.6);box-shadow:none;}}
.gp-go:hover{{transform:translateY(-2px);box-shadow:0 10px 26px rgba(216,169,79,.42);}}
.gp-foot{{margin:0;color:#b9a888;font-size:13px;}}

@media(max-width:620px){{
  .gp-wrap{{padding:28px 16px 26px;border-radius:18px;}}
  .gp-stage{{gap:10px;}}
  .gp-plate{{font-size:10.5px;padding:6px 9px;}}
  .gp-plate i{{width:13px;height:13px;}}
}}
@media(prefers-reduced-motion:reduce){{.gp-box,.gp-go{{transition:none}}}}
</style>
{END}"""


def main() -> int:
    if not CATALOG.exists():
        print("::warning::data/catalog.json is missing - run build-catalog.py")
        return 0
    block = build()
    if not block:
        print("no department cleared the stock bar - index.html left alone")
        return 0

    # MJ, 20 Dec: "the gift plan is also on the home page put it only by the
    # gift line." The planner has had its own page at /plans/ since it was
    # built; this was only a promo band advertising it from the home page,
    # which already carries the hero, the Daily Bests and Shop by category.
    # So the band comes off and nothing replaces it. /plans/ is still linked
    # from the home-page nav, categories, search, alerts, profile and
    # membership, so removing the band orphans nothing -- checked before
    # deleting, because check-reachable.py is the test that catches exactly
    # this and a live page nobody can click is worse than a cluttered home.
    if not PAGE.exists():
        return 0
    page = PAGE.read_text(encoding="utf-8")
    if BEGIN not in page or END not in page:
        print("no gift band on the home page - nothing to do")
        return 0
    page = re.sub(re.escape(BEGIN) + r".*?" + re.escape(END),
                  lambda _: HOME_NOTE, page, flags=re.S)
    PAGE.write_text(page, encoding="utf-8")
    print("gift band removed from index.html; the planner lives at /plans/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
