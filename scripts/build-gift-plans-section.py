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
<!-- Built from data/catalog.json. Every photograph is a real merchant image of
     a product we sell today, every count is the real number of sellable deals
     in that department, and no Amazon image appears. Rebuild this whenever the
     catalogue is rebuilt; do not hand-edit it. -->
<section class="section gp-section" id="gift-plans" aria-labelledby="gp-h">
  <div class="gp-wrap">
    <div class="gp-head">
      <div>
        <p class="gp-kicker">Free</p>
        <h2 id="gp-h">Gift Planner</h2>
        <p class="gp-lede">
          One gift list the whole family can share. Pick the occasion, or name
          your own, and every section fills itself from the {total:,} deals we
          track &mdash; so nobody buys the same thing twice.
        </p>
      </div>
    </div>
    <div class="gp-grid">
{chr(10).join(tiles)}
    </div>
    <div class="gp-cta">
      <a class="gp-go" href="/plans/">Start a gift plan</a>
      <span class="gp-note">Free. Nothing is bought through us &mdash; you buy
        at the shop, in your own time.</span>
    </div>
  </div>
</section>
<style>
.gp-section{{padding:38px 0 42px}}
/* MJ asked for the whole planner to read as a wrapped present: a gold
   ribbon around it from every side, box edges, the gift ideas sitting
   inside the box. Nothing here is a drawing or an image -- the ribbon,
   the knot and the glow are gradients and shadow, built the same way the
   deal cards are, so it cannot look like clip art. */
.gp-wrap{{max-width:1180px;margin:0 auto;padding:34px 30px 36px;position:relative;
  border-radius:20px;
  border:1px solid rgba(228,186,110,.55);
  background:linear-gradient(180deg,rgba(44,35,24,.42),rgba(19,15,11,.60));
  -webkit-backdrop-filter:blur(8px) saturate(1.1);
  backdrop-filter:blur(8px) saturate(1.1);
  box-shadow:inset 0 0 0 1px rgba(250,228,180,.15),
             0 0 24px rgba(216,169,79,.22),
             0 18px 52px rgba(0,0,0,.45);}}
/* The ribbon. One band down the centre and one across the top, meeting
   where a real ribbon would be tied. Both sit behind the content and are
   kept low enough that they read as wrapping, not as stripes. */
.gp-wrap::before{{content:"";position:absolute;inset:0;border-radius:20px;
  pointer-events:none;z-index:0;
  background:
    linear-gradient(90deg,transparent calc(50% - 26px),
      rgba(244,209,139,.10) calc(50% - 26px),rgba(250,228,180,.20) 50%,
      rgba(244,209,139,.10) calc(50% + 26px),transparent calc(50% + 26px)),
    linear-gradient(180deg,transparent 78px,rgba(244,209,139,.10) 78px,
      rgba(250,228,180,.18) 100px,rgba(244,209,139,.10) 122px,transparent 122px);}}
/* The knot where the two bands cross, and the gold edge of the lid. */
.gp-wrap::after{{content:"";position:absolute;left:50%;top:100px;
  width:34px;height:34px;margin:-17px 0 0 -17px;border-radius:9px;
  transform:rotate(45deg);pointer-events:none;z-index:0;
  background:linear-gradient(135deg,rgba(250,228,180,.34),rgba(199,139,54,.16));
  box-shadow:0 0 16px rgba(244,209,139,.34),
             inset 0 0 0 1px rgba(250,228,180,.40);}}
.gp-wrap > *{{position:relative;z-index:1}}
.gp-kicker{{margin:0 0 8px;font-size:12px;letter-spacing:.16em;text-transform:uppercase;
  color:var(--gold2,#e6b65a);font-weight:700}}
/* Smaller than it was. This block sits at the top of the page, and at
   clamp(25px,3.6vw,37px) it was the loudest thing on the site before a
   shopper had seen a single deal. */
.gp-section h2{{margin:0 0 7px;font-size:clamp(21px,2.3vw,27px);line-height:1.15;
  color:var(--text,#fff7e9)}}
/* A real photograph of one of the gift boxes, so the block says what it is
   at a glance rather than only in words. */
.gp-head{{display:flex;align-items:flex-start;gap:16px;margin:0 0 18px}}
/* The drawn present box that used to sit here is gone: MJ asked for it
   out, and an illustration is exactly what his no-drawn-images rule is
   about. The heading carries the section instead, in the showroom's gold
   serif. The tiles below were already real product photographs. */
#gp-h{{font-family:'Playfair Display',Georgia,serif;
  font-size:clamp(26px,3vw,40px);font-weight:700;line-height:1.1;
  background:linear-gradient(180deg,#fbe9bf 8%,#f4d18b 42%,#c78b36 100%);
  -webkit-background-clip:text;background-clip:text;color:transparent;
  -webkit-text-fill-color:transparent;
  filter:drop-shadow(0 2px 14px rgba(216,169,79,.38));}}
#gp-h::after{{content:"";display:block;width:84px;height:2px;margin-top:11px;
  background:linear-gradient(90deg,#f4d18b,rgba(199,139,54,0));border-radius:2px;}}
.gp-box{{flex:0 0 auto;width:86px;height:auto;
  filter:drop-shadow(0 10px 14px rgba(0,0,0,.5))}}
.gp-lede{{margin:0;max-width:62ch;font-size:14.5px;line-height:1.55;
  color:var(--muted,#c9bda8)}}
.gp-grid{{display:grid;gap:12px;grid-template-columns:repeat(auto-fill,minmax(146px,1fr))}}
.gp-tile{{display:flex;flex-direction:column;border:1px solid rgba(228,186,110,.42);
  border-radius:13px;overflow:hidden;text-decoration:none;
  background:linear-gradient(180deg,rgba(44,35,24,.46),rgba(19,15,11,.62));
  -webkit-backdrop-filter:blur(5px);backdrop-filter:blur(5px);
  box-shadow:inset 0 0 0 1px rgba(250,228,180,.10);
  transition:border-color .16s,transform .16s,box-shadow .16s}}
.gp-tile:hover,.gp-tile:focus-visible{{border-color:#f7dc9f;transform:translateY(-2px);
  box-shadow:inset 0 0 0 1px rgba(250,228,180,.26),0 0 22px rgba(244,209,139,.40)}}
.gp-shot{{display:block;aspect-ratio:1/1;background:rgba(255,247,233,.07);overflow:hidden}}
.gp-shot img{{width:100%;height:100%;object-fit:cover;display:block}}
.gp-txt{{display:flex;flex-direction:column;gap:3px;padding:11px 13px 13px}}
.gp-txt strong{{color:var(--text,#fff7e9);font-size:14.5px;line-height:1.25}}
.gp-txt em{{font-style:normal;color:var(--muted,#c9bda8);font-size:12.5px;line-height:1.35}}
.gp-txt b{{color:var(--gold2,#e6b65a);font-size:12px;font-weight:700;margin-top:2px}}
.gp-cta{{display:flex;flex-wrap:wrap;align-items:center;gap:14px;margin-top:26px}}
.gp-go{{display:inline-block;background:var(--gold2,#e6b65a);color:#1a1509;font-weight:700;
  padding:13px 26px;border-radius:10px;text-decoration:none;font-size:15px}}
.gp-go:hover{{filter:brightness(1.07)}}
.gp-note{{font-size:13px;color:var(--muted,#c9bda8);max-width:44ch}}
@media (max-width:640px){{
  .gp-grid{{grid-template-columns:repeat(auto-fill,minmax(132px,1fr));gap:10px}}
  .gp-section{{padding:30px 0 34px}}
  .gp-wrap{{padding:26px 18px 28px;border-radius:16px}}
  .gp-box{{width:62px}}
}}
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

    page = PAGE.read_text(encoding="utf-8")
    if BEGIN in page and END in page:
        page = re.sub(re.escape(BEGIN) + r".*?" + re.escape(END), lambda _: block,
                      page, flags=re.S)
    elif ANCHOR in page:
        page = page.replace(ANCHOR, block + "\n\n" + ANCHOR, 1)
    else:
        print("::warning::could not find the Daily Bests anchor in index.html")
        return 0

    PAGE.write_text(page, encoding="utf-8")
    tiles = block.count('class="gp-tile"')
    print(f"Gift plans section: {tiles} departments with real photos "
          f"written into index.html")
    return 0


if __name__ == "__main__":
    sys.exit(main())
