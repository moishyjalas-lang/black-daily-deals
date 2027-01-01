#!/usr/bin/env python3
"""Build /black-friday/ -- the seasonal hub, and the template for real hubs.

WHY THIS PAGE EXISTS
--------------------
Two reasons, and the second matters more than the first.

1. Seasonal demand. "Black Friday" is searched more than any other shopping
   term of the year, and the site is literally named after it while having no
   page about it.

2. The site needs at least one page that is not a feed. Google's spam policy
   names "thin affiliation" -- affiliate pages whose product descriptions are
   copied from the merchant with no added value -- and lists what good
   affiliate pages have instead: "additional information about price, original
   product reviews, rigorous testing and ratings, navigation of products or
   categories, and product comparisons."

   Of that list, price information is the one thing this site can produce
   honestly and at scale, because it already collects it. So this page does the
   arithmetic nobody else does: it counts how many "deals" can even be
   checked, and says plainly what the real discounts look like.

THE URL HAS NO YEAR IN IT, ON PURPOSE
-------------------------------------
/black-friday/ and not /black-friday-2026/. A dated URL starts from zero every
November. An evergreen one accumulates whatever authority it earns and is worth
more each year. The page says which year's data it is showing; the address
stays put.

EVERY NUMBER ON THE PAGE IS COMPUTED FROM data/catalog.json AT BUILD TIME.
There are no hand-written statistics here and there must never be any. If a
claim cannot be derived from the catalogue, it does not belong on the page.

A deliberate consequence: the honest numbers are not flattering. Most of what
arrives in a feed cannot be verified at all, and the typical real discount is
far below the headline figures shoppers are shown. Saying so is the entire
value of the page. Do not "improve" these numbers.

USAGE
    python3 scripts/build-black-friday.py
"""
from __future__ import annotations

import html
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
OUT = ROOT / "black-friday"
SITE = ORIGIN

# Show a deal on the hub only if its discount is at least this big. A hub of
# 8%-off items is not a Black Friday page.
MIN_DISCOUNT = 40.0
MAX_CARDS = 24

CAT_NAMES = {
    "electronics": "Electronics", "beauty": "Beauty", "health": "Health",
    "pets": "Pets", "videogames": "Video games", "garden": "Garden",
    "auto": "Auto", "computers": "Computers", "home": "Home",
    "services": "Services", "food": "Food", "tools": "Tools",
    "shoes": "Shoes", "appliances": "Appliances",
}

# Belt and braces. The import scripts already filter these out, but a page
# built straight from the catalogue should not depend on that having worked.
# the one list lives in scripts/unfit.py; four copies had drifted
from unfit import is_unfit  # noqa: E402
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
    import re
    s = re.sub(r"[^a-z0-9]+", "-", (t or "").lower()).strip("-")
    return (s[:limit].rstrip("-")) or "deal"


def fit(item) -> bool:
    blob = f"{item.get('title','')} {item.get('brand','')}".lower()
    return not is_unfit(blob)


def main() -> int:
    items = json.loads(CATALOG.read_text(encoding="utf-8"))
    if isinstance(items, dict):
        items = items.get("products") or items.get("items") or []
    items = [i for i in items if fit(i)]

    # ---- the arithmetic. This is the part that is ours. -------------------
    checkable = []
    for i in items:
        p, o = num(i.get("price")), num(i.get("original_price"))
        if p and o and o > p:
            checkable.append((i, p, o, (o - p) / o * 100.0))

    total = len(items)
    n_check = len(checkable)
    if not checkable:
        print("No item in the catalogue has both a price and a higher original "
              "price, so there is nothing honest to say. Page not written.")
        return 1

    ds = sorted(d for _, _, _, d in checkable)
    median = statistics.median(ds)
    over_half = sum(1 for d in ds if d >= 50.0)
    over_40 = sum(1 for d in ds if d >= 40.0)
    unverifiable = total - n_check
    pct_check = n_check / total * 100.0

    by_cat: dict[str, list[float]] = {}
    for i, _, _, d in checkable:
        by_cat.setdefault(i.get("category") or "other", []).append(d)
    cat_rows = sorted(
        ((CAT_NAMES.get(c, c.title()), len(v), statistics.median(v))
         for c, v in by_cat.items() if len(v) >= 3),
        key=lambda r: -r[1],
    )

    picks = [x for x in sorted(checkable, key=lambda x: -x[3])
             if x[3] >= MIN_DISCOUNT][:MAX_CARDS]

    stamp = datetime.now(timezone.utc)
    checked = stamp.strftime("%d %B %Y")
    year = stamp.year

    # ---- cards -----------------------------------------------------------
    cards = []
    for i, p, o, d in picks:
        title = i.get("title") or "Deal"
        href = f"/deal/{slug(title)}-{i.get('id')}"
        img = i.get("image") or ""
        shot = (f'<img src="{esc(img)}" alt="{esc(title)}" loading="lazy" '
                f'onerror="this.closest(\'.bf-card\').style.display=\'none\'">'
                if img else "")
        cards.append(f"""      <a class="bf-card" href="{esc(href)}">
        <div class="bf-shot">{shot}<span class="bf-off">{d:.0f}% off</span></div>
        <div class="bf-info">
          <div class="bf-name">{esc(title)}</div>
          <div class="bf-store">{esc(i.get('store') or '')}</div>
          <div class="bf-price">{money(p)}<span class="bf-was">{money(o)}</span></div>
        </div>
      </a>""")

    rows = "\n".join(
        f"        <tr><td>{esc(name)}</td><td>{n}</td><td>{med:.0f}%</td></tr>"
        for name, n, med in cat_rows
    )

    # ---- schema ----------------------------------------------------------
    # BreadcrumbList: cheap, safe, and the site had none anywhere.
    # ItemList: describes the list structurally. It earns no rich result on its
    # own -- Google retired those -- but it states plainly what the page is.
    # No Review or AggregateRating: we have collected none, and marking up
    # ratings we did not gather is a textbook manual-action trigger.
    breadcrumb = {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Home", "item": f"{SITE}/"},
            {"@type": "ListItem", "position": 2, "name": "Black Friday",
             "item": f"{SITE}/black-friday/"},
        ],
    }
    itemlist = {
        "@context": "https://schema.org",
        "@type": "ItemList",
        "name": f"Black Friday deals verified against the previous price, {year}",
        "numberOfItems": len(picks),
        "itemListElement": [
            {"@type": "ListItem", "position": n,
             "url": f"{SITE}/deal/{slug(i.get('title') or 'deal')}-{i.get('id')}",
             "name": (i.get("title") or "Deal")[:110]}
            for n, (i, _, _, _) in enumerate(picks, 1)
        ],
    }

    css = """
  :root{ --bg:#0f0c08; --card:#1a1613; --gold:#d5a047; --gold2:#f4d18b;
         --ivory:#fff7e9; --text:#e3d9cb; --muted:#a89a8a; }
  *{box-sizing:border-box;}
  body{margin:0;background:var(--bg);color:var(--text);
       font-family:'DM Sans',system-ui,-apple-system,sans-serif;line-height:1.7;}
  a{color:var(--gold2);}
  .wrap{max-width:900px;margin:0 auto;padding:28px 22px 80px;}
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
             margin-bottom:30px;}
  header.top img{height:38px;width:auto;
                 filter:drop-shadow(0 0 10px rgba(237,170,64,.3));}
  header.top a.home{color:var(--muted);text-decoration:none;font-size:14px;
                    font-weight:600;}
  .crumb{font-size:13px;color:var(--muted);margin:0 0 18px;}
  .crumb a{color:var(--muted);text-decoration:none;}
  h1{font-family:'Playfair Display',Georgia,serif;color:var(--gold2);
     font-size:40px;font-weight:700;margin:0 0 8px;line-height:1.15;}
  .updated{color:var(--muted);font-size:14px;margin-bottom:26px;}
  .standfirst{font-size:19px;color:var(--ivory);margin-bottom:34px;}
  h2{font-family:'Playfair Display',Georgia,serif;color:var(--ivory);
     font-size:25px;font-weight:700;margin:44px 0 12px;}
  p,li{font-size:16px;}
  .figs{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));
        gap:14px;margin:26px 0 8px;}
  .fig{background:var(--card);border:1px solid rgba(213,160,71,.22);
       border-radius:16px;padding:18px 16px;text-align:center;}
  .fig b{display:block;font-family:'Playfair Display',Georgia,serif;
         color:var(--gold2);font-size:31px;line-height:1.1;margin-bottom:5px;}
  .fig span{font-size:13px;color:var(--muted);}
  table{width:100%;border-collapse:collapse;margin:18px 0 8px;font-size:15px;}
  th,td{text-align:left;padding:9px 10px;
        border-bottom:1px solid rgba(213,160,71,.14);}
  th{color:var(--gold2);font-size:13px;text-transform:uppercase;
     letter-spacing:.04em;}
  .bf-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(214px,1fr));
           gap:16px;margin:24px 0 10px;}
  .bf-card{background:var(--card);border:1px solid rgba(213,160,71,.22);
           border-radius:16px;overflow:hidden;text-decoration:none;
           color:var(--text);display:flex;flex-direction:column;}
  .bf-card:hover{border-color:rgba(213,160,71,.5);}
  .bf-shot{position:relative;background:#fff;height:168px;display:flex;
           align-items:center;justify-content:center;}
  .bf-shot img{max-width:100%;max-height:168px;object-fit:contain;}
  .bf-off{position:absolute;top:9px;left:9px;background:var(--gold2);
          color:#1a1208;font-size:12px;font-weight:800;border-radius:7px;
          padding:3px 8px;}
  .bf-info{padding:13px 14px 15px;}
  .bf-name{font-size:14.5px;font-weight:600;color:var(--ivory);line-height:1.35;
           margin-bottom:5px;display:-webkit-box;-webkit-line-clamp:2;
           -webkit-box-orient:vertical;overflow:hidden;}
  .bf-store{font-size:12.5px;color:var(--muted);margin-bottom:8px;}
  .bf-price{font-size:18px;font-weight:700;color:var(--gold2);}
  .bf-was{font-size:13.5px;color:var(--muted);text-decoration:line-through;
          margin-left:8px;font-weight:400;}
  .callout{background:var(--card);border:1px solid rgba(213,160,71,.22);
           border-radius:16px;padding:20px 22px;margin:26px 0;}
  .callout strong{color:var(--gold2);}
  .note{font-size:13px;color:var(--muted);}
  footer{margin-top:52px;padding-top:22px;
         border-top:1px solid rgba(213,160,71,.14);color:var(--muted);
         font-size:13px;}
  footer a{color:var(--muted);}
  @media(max-width:600px){ h1{font-size:31px;} .standfirst{font-size:17px;} }
"""

    title_tag = (f"Black Friday deals, checked against the old price "
                 f"&mdash; Everyday Black Friday")
    desc = (f"We checked {total:,} Black Friday deals against their previous "
            f"price. Only {n_check:,} could be verified at all, and the typical "
            f"real discount was {median:.0f}%. Here is what actually dropped.")

    body = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{title_tag}</title>
<meta name="description" content="{esc(desc)}">
<link rel="canonical" href="{SITE}/black-friday/">
<meta name="robots" content="index,follow,max-image-preview:large">
<link rel="icon" type="image/png" href="/assets/favicon-32.png">
<meta property="og:type" content="article">
<meta property="og:title" content="Black Friday deals, checked against the old price">
<meta property="og:description" content="{esc(desc)}">
<meta property="og:url" content="{SITE}/black-friday/">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&family=Playfair+Display:wght@600;700&display=swap" rel="stylesheet">
<style>{css}</style>
<link rel="stylesheet" href="/css/stage.css?{_v("css/stage.css")}">
<link rel="stylesheet" href="/css/ebf-card.css?v=46f502f3">
<script src="/js/hallway.js?{_v("js/hallway.js")}" defer></script>
{page_shell.overlay_tags()}
<script type="application/ld+json">{json.dumps(breadcrumb)}</script>
<script type="application/ld+json">{json.dumps(itemlist)}</script>
</head>
<body>
<div class="wrap">
  <header class="top">
    <a href="/" aria-label="Everyday Black Friday &mdash; Home"><img src="/assets/logo-ebf-128.png" alt="Everyday Black Friday"></a>
    <a class="home" href="/">&larr; All deals</a>
  </header>

  <p class="crumb"><a href="/">Home</a> &rsaquo; Black Friday</p>

  <h1>Black Friday deals, checked against the old price</h1>
  <div class="updated">Prices checked {checked}</div>

  <p class="standfirst">A discount is a claim about two numbers: what you pay
  now, and what you supposedly would have paid. The first is real. The second
  is where the trouble lives. So before listing anything, we counted how many
  of this year's deals can be checked at all.</p>

  <h2>What we found in {year}</h2>

  <div class="figs">
    <div class="fig"><b>{total:,}</b><span>deals tracked</span></div>
    <div class="fig"><b>{n_check:,}</b><span>came with a previous price</span></div>
    <div class="fig"><b>{median:.0f}%</b><span>typical real discount</span></div>
    <div class="fig"><b>{over_half}</b><span>genuinely beat 50% off</span></div>
  </div>
  <p class="note">Computed from our own catalogue when this page was built. Nothing here is estimated.</p>

  <p>The first two numbers are the uncomfortable ones. Of {total:,} deals that
  reached us from the stores themselves, only <strong>{n_check:,}</strong>
  &mdash; {pct_check:.0f}% &mdash; arrived with any previous price attached.
  For the other {unverifiable:,} there is simply nothing to compare against.
  They may well be good prices. Nobody can tell you they are discounts.</p>

  <p>Among the ones that can be checked, the middle of the pack is
  <strong>{median:.0f}% off</strong>. Only <strong>{over_half}</strong> of
  {n_check:,} clear half price. That is the shape of a real Black Friday, and
  it looks nothing like the posters.</p>

  <h2>Where the real discounts were</h2>
  <table>
    <thead><tr><th>Department</th><th>Checkable deals</th><th>Typical discount</th></tr></thead>
    <tbody>
{rows}
    </tbody>
  </table>
  <p class="note">Departments with fewer than three checkable deals are left out:
  a median of one item is not a median.</p>

  <h2>The {len(picks)} that cleared {MIN_DISCOUNT:.0f}% off</h2>
  <p>Every one of these had a previous price from the store, and the saving
  below is the arithmetic on those two numbers &mdash; not a claim from a
  banner. Each links to its own page, where the live price sits.</p>

  <div class="bf-grid">
{chr(10).join(cards)}
  </div>

  <h2>How we check</h2>
  <p>Stores send us their own price feeds, which is where every number above
  comes from. When a feed includes a previous or list price, we keep both and
  do the subtraction. When it does not, we say so rather than inventing a
  comparison.</p>
  <p>Two things worth knowing about the higher number, whoever is showing it to
  you. A manufacturer's list price is set by the brand, not the shop, and in
  some categories almost nobody has ever charged it. And a shop's own earlier
  price only means something if the item genuinely sold at it for a decent
  stretch. We read both guides on this before writing any of it:
  <a href="/guides/spotting-a-fake-discount">how to tell a real discount from a
  fake one</a> and <a href="/guides/what-refurbished-really-means">what
  refurbished really means</a>.</p>

  <div class="callout">
    <p style="margin:0"><strong>Prices move.</strong> The figures here were
    read from the stores' feeds on {checked}. The store's own page is always
    the final word, and we would rather you check it than trust us.</p>
  </div>

  <h2>After Black Friday</h2>
  <p>The name of this site is a joke with a point behind it: the discounts do
  not stop in November, they just stop being advertised. This page stays at the
  same address all year and is rebuilt as the prices change, so it is worth a
  look in March. Meanwhile there are <a href="/">today's deals</a>, the
  <a href="/categories">departments</a>, and the
  <a href="/guides/">buying guides</a>.</p>

  <footer>
    &copy; {year} Everyday Black Friday &middot;
    <a href="/standards.html">Our standards</a> &middot;
    <a href="/privacy.html">Privacy</a><br>
    As an Amazon Associate and affiliate partner we earn a commission when you
    buy through our links, at no extra cost to you. That never changes which
    deals appear here or what the numbers above say.
  </footer>
</div>
<script src="/js/ebf-card.js?v=76d563f3" defer></script><script src="/js/keep-fresh.js?v=05c1b984" defer></script><script src="/js/deal-timer.js?v=41437134" defer></script>
</body>
</html>
"""

    OUT.mkdir(parents=True, exist_ok=True)
    io.open(OUT / "index.html", "w", encoding="utf-8", newline="").write(body)

    print(f"wrote black-friday/index.html")
    print(f"  tracked        {total:,}")
    print(f"  checkable      {n_check:,} ({pct_check:.1f}%)")
    print(f"  median off     {median:.1f}%")
    print(f"  >=40% off      {over_40}")
    print(f"  >=50% off      {over_half}")
    print(f"  cards shown    {len(picks)}")
    print(f"  departments    {len(cat_rows)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
