#!/usr/bin/env python3
"""Write a real page for every product, so a post can link to the deal itself.

Until now every link we put on X landed on the homepage, and the shopper had to
go and find the thing the post was about. That is the single biggest hole in the
site: the traffic arrives and then has nowhere to go.

Each page carries og: and twitter: tags with the product's own photograph, so an
X post showing the link renders a card with the picture, the name and the price
instead of a bare URL. That is also the cheapest fix for "we have been posting
text only".

Amazon products are deliberately excluded. amazon-partners.json carries no image
and no price, because Amazon forbids storing their images and forbids displaying
a price typed in by hand. A deal page for one would be an empty page, and
filling it would risk the account.

The markup reuses the site's own tokens and the card's own class names. It is
not a new design, it is the existing one laid out at one-product size.

Run from the repo root:  python3 scripts/build-deal-pages.py
"""

import html
import json
import re
import shutil
import sys
from pathlib import Path

# price_history lives beside this script. Make scripts/ importable so the
# builder works whether it is run from the repo root or from scripts/.
import pathlib
sys.path.insert(0, str(Path(__file__).resolve().parent))
import price_history  # noqa: E402

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from site_config import ORIGIN  # noqa: E402
import subscribe_block  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "deal"
SITE = ORIGIN
CACHE_V = "20261127e"

BEGIN_SM = "<!-- BEGIN generated deal pages - scripts/build-deal-pages.py -->"
END_SM = "<!-- END generated deal pages -->"


def esc(t) -> str:
    return html.escape(str(t if t is not None else ""), quote=True)


def slug(t: str, limit: int = 60) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (t or "").lower()).strip("-")
    return (s[:limit].rstrip("-")) or "deal"


def _pretty_day(iso: str) -> str:
    """'2026-12-09' -> 'on 09 December 2026', the same wording the hubs use."""
    from datetime import date as _date
    d = _date.fromisoformat(iso)
    return "on " + d.strftime("%d %B %Y")


def money(v) -> str:
    try:
        return f"${float(v):,.2f}"
    except (TypeError, ValueError):
        return ""


LD_NAME_MAX = 150


def ld_name(title: str) -> str:
    """The product name for structured data, capped at LD_NAME_MAX.

    Cuts at the last space before the limit so a word is never left broken,
    and trims a trailing comma or dash so the result does not end mid-clause.
    Falls back to a hard cut when a single token is longer than the limit.
    Nothing visible on the page uses this -- see the note at the ld dict.
    """
    t = (title or "").strip()
    if len(t) <= LD_NAME_MAX:
        return t
    cut = t[:LD_NAME_MAX]
    space = cut.rfind(" ")
    if space > 0:
        cut = cut[:space]
    return cut.rstrip(" ,;:-–—")


def dept_url(cat: str) -> str:
    """Link a department to its real hub when one exists, otherwise to the
    search view.

    Checking the filesystem rather than hard-coding a list means this stays
    correct on its own: a department that grows past the hub builder's minimum
    starts getting linked the moment its page appears, and one that is removed
    stops. build-department-hubs.py therefore has to run BEFORE this script.
    """
    if cat and (ROOT / "deals" / str(cat) / "index.html").exists():
        return f"/deals/{cat}/"
    return f"/search?cat={cat}"


def shelf_url(cat: str, sub: str) -> str | None:
    """The shelf page this product sits on, when one was built.

    MJ, 20 Dec: "once you go into a deal it's very hard to get back."
    The crumb only ever reached the department, so a shopper three shelves
    deep landed back at the top of a department with 288 cards. Checked on
    the filesystem for the same reason dept_url does it: a shelf that grows
    its own page starts being linked the moment the page exists.
    """
    if not cat or not sub:
        return None
    rel = ROOT / "deals" / str(cat) / slug(sub) / "index.html"
    return f"/deals/{cat}/{slug(sub)}/" if rel.exists() else None

def page(p, cat_name: str, history: dict | None = None,
         primary_path: str | None = None) -> str:
    title = p.get("title") or "Deal"
    _sub = (p.get("subcategory") or "").strip()
    _shelf = shelf_url(p.get("category", ""), _sub)
    shelf_crumb = (f' › <a href="{esc(_shelf)}">{esc(_sub)}</a>'
                   if _shelf else "")
    # Back goes to the narrowest real page above this one: the shelf if it
    # has its own page, otherwise the department, otherwise everything.
    back_href = _shelf or dept_url(p.get("category", "")) or "/"
    back_name = _sub if _shelf else (cat_name or "all deals")
    store = p.get("store") or ""
    img = p.get("image") or ""
    url = p.get("affiliate_url") or ""
    price = p.get("price")
    was = p.get("original_price")

    # Only ever the store's own was-price minus its own now-price. Nothing is
    # estimated, and a trivial saving is not dressed up as a discount -- the
    # same rule the cards use.
    saving = pct = 0.0
    show_save = False
    if was:
        try:
            saving = float(was) - float(price)
            pct = round((1 - float(price) / float(was)) * 100)
            show_save = saving >= 1 and pct >= 5
        except (TypeError, ValueError, ZeroDivisionError):
            show_save = False

    desc = f"{title} at {store} for {money(price)}"
    if show_save:
        desc += f", down from {money(was)} — save {money(saving)}"
    desc += ". Checked and listed on Everyday Black Friday."

    ld = {
        "@context": "https://schema.org",
        "@type": "Product",
        # Capped at 150 characters. Search Console raised "Invalid string
        # length in field 'name'" on 14 Dec 2026 against
        # /deal/y18-electric-motorcycle-2000w-motor-48v-20ah-battery-55km-h-gb531308
        # whose name is 156 characters. Google's merchant-listing page states
        # no limit for name, so the threshold was established from the report
        # itself: that 156-character name is flagged while the other 53
        # crawled items are valid, which matches the 150-character title limit
        # Merchant Center applies. 154 names in today's catalogue are over it;
        # Google has crawled one of them so far, so this grows as it crawls.
        # Non-critical today, but Google's own email warns such issues "could
        # be reclassified as critical in the future".
        #
        # Only the structured-data name is cut. The visible <h1>, the page
        # title and the card keep the merchant's full product name, so nothing
        # a shopper reads changes.
        "name": ld_name(title),
        # Search Console flagged "Missing field description" on 6 Dec 2026.
        # The text already exists -- it is the meta description built above --
        # it simply was never put in the structured data. Honest, from our own
        # data, no new claim. The other four fields Google asks for
        # (review, aggregateRating, offers.shippingDetails,
        # offers.hasMerchantReturnPolicy) are deliberately NOT added: we have
        # no reviews or ratings, and we neither ship the goods nor set the
        # returns policy. See claude/google-structured-data-warnings-6-dec.md.
        "description": desc,
        "image": [img] if img else [],
        "brand": {"@type": "Brand", "name": p.get("brand") or store},
        "offers": {
            "@type": "Offer",
            "url": url,
            "priceCurrency": "USD",
            "price": f"{float(price):.2f}" if price else None,
            "availability": "https://schema.org/InStock",
            "seller": {"@type": "Organization", "name": store},
        },
    }
    if not ld["offers"]["price"]:
        ld["offers"].pop("price")

    # BreadcrumbList. The site had no breadcrumb markup anywhere, on any page.
    # It mirrors the crumb that is actually VISIBLE below, and starts at
    # Categories for that reason -- Google requires the markup to match the
    # page, and the visible crumb has no Home step.
    #
    # The last item deliberately carries no "item" URL: it is the page the
    # reader is already on, which is how Google documents it.
    crumb_ld = {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Categories",
             "item": f"{SITE}/categories"},
            {"@type": "ListItem", "position": 2, "name": cat_name,
             "item": f"{SITE}{dept_url(p.get('category',''))}"},
            {"@type": "ListItem", "position": 3, "name": title},
        ],
    }

    # The page already said "when we last checked" without ever saying WHEN,
    # which is the half of the sentence that carries the trust. Every product
    # carries last_verified, so the date is ours to state plainly.
    #
    # The date is printed only when we can read it. A freshness claim we
    # cannot stand behind is worse than no claim, so a missing or unparseable
    # stamp prints nothing rather than today's date.
    checked_html = ""
    lv = (p.get("last_verified") or "")[:10]
    if lv:
        try:
            checked_html = ", " + _pretty_day(lv)
        except Exception:
            checked_html = ""

    was_html = f'<span class="price-was">{money(was)}</span>' if was else ""
    save_html = (f'<span class="price-save">Save {money(saving)}</span>'
                 if show_save else "")
    badge = (f'<span class="badge-off">{int(pct)}% OFF</span>'
             if show_save else "")

    # Google reported "Duplicate, Google chose different canonical than user"
    # on 14 Dec 2026. Some merchant feeds list the same offer many times over:
    # Verb Products ships 40 rows called "Date Night Bundle", all at $70.00,
    # with nothing in the title telling them apart. Forty identical pages
    # compete with each other, so Google picks a winner itself and ignores the
    # rest.
    #
    # Where the store, the title AND the price are all identical, it is the
    # same offer, and one page is named the primary for the group. The others
    # stay published -- deleting them would create exactly the 404s fixed
    # earlier today -- but they now point at the primary instead of claiming
    # to be their own page.
    #
    # Deliberately narrow. An earlier, looser rule grouped on a truncated
    # title and swept in FragranceNet's essential oils: Basil, Bergamot and
    # Camphor are different products at different prices and must keep their
    # own pages. Same title AND same price is the test that separates a
    # genuine duplicate from a product range.
    canonical = f"{SITE}/deal/{primary_path or (slug(title) + '-' + str(p['id']))}"

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{esc(title)} — {esc(store)} | Everyday Black Friday</title>
<meta name="description" content="{esc(desc)}">
<link rel="canonical" href="{canonical}">
<meta name="theme-color" content="#0c0b0a">
<link rel="icon" type="image/png" href="/assets/favicon-32.png">
<meta property="og:type" content="product">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(desc)}">
<meta property="og:url" content="{canonical}">
<meta property="og:site_name" content="Everyday Black Friday">
{f'<meta property="og:image" content="{esc(img)}">' if img else ''}
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:site" content="@EBFDailyde">
<meta name="twitter:title" content="{esc(title)}">
<meta name="twitter:description" content="{esc(desc)}">
{f'<meta name="twitter:image" content="{esc(img)}">' if img else ''}
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&family=Playfair+Display:wght@600;700&display=swap" rel="stylesheet">
{subscribe_block.head_tags()}
<script type="application/ld+json">{json.dumps(ld, ensure_ascii=False)}</script>
<script type="application/ld+json">{json.dumps(crumb_ld, ensure_ascii=False)}</script>
<style>
  :root{{ --bg:#0f0c08; --card:#1a1613; --gold:#d5a047; --gold2:#f4d18b;
         --ivory:#fff7e9; --text:#e3d9cb; --muted:#a89a8a; }}
  *{{box-sizing:border-box;}}
  body{{margin:0;background:var(--bg);color:var(--text);
        font-family:'DM Sans',system-ui,-apple-system,sans-serif;line-height:1.6;}}
  a{{color:var(--gold2);}}
  .wrap{{max-width:900px;margin:0 auto;padding:24px 20px 72px;}}
  header.top{{display:flex;align-items:center;justify-content:space-between;
             padding:6px 0 22px;border-bottom:1px solid rgba(213,160,71,.14);
             margin-bottom:28px;}}
  header.top img{{height:36px;width:auto;}}
  header.top a.home{{color:var(--muted);text-decoration:none;font-size:14px;font-weight:600;}}
  .crumb{{font-size:13.5px;color:var(--muted);margin:0 0 12px;}}
  /* Noticeable on purpose. The crumb above is grey-on-grey and reads as
     decoration; this is the control a shopper actually uses to get out. */
  .goback{{display:inline-flex;align-items:center;gap:8px;
           margin:0 0 20px;padding:10px 16px;border-radius:999px;
           background:linear-gradient(180deg,rgba(244,214,153,.20),
                      rgba(230,182,90,.14));
           border:1px solid rgba(230,182,90,.55);
           color:#f3dcab;text-decoration:none;font-size:14.5px;
           font-weight:600;transition:transform .14s,background .18s;}}
  .goback:hover{{background:linear-gradient(180deg,rgba(244,214,153,.30),
                 rgba(230,182,90,.22));transform:translateY(-1px);
                 color:#fff0cf;}}
  .goback:active{{transform:translateY(1px);}}
  .goback:focus-visible{{outline:2px solid #f4d18b;outline-offset:3px;}}
  .crumb a{{color:var(--muted);text-decoration:none;}}
  .crumb a:hover{{color:var(--gold2);}}
  .deal{{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:30px;
        background:var(--card);border:1px solid rgba(213,160,71,.18);
        border-radius:16px;padding:22px;}}
  @media(max-width:700px){{ .deal{{grid-template-columns:1fr;gap:20px;}} }}
  .shot{{position:relative;background:#fff;border-radius:12px;overflow:hidden;
        display:flex;align-items:center;justify-content:center;min-height:260px;}}
  .shot img{{width:100%;height:100%;object-fit:contain;max-height:420px;}}
  .badge-off{{position:absolute;top:10px;left:10px;background:linear-gradient(110deg,#c78b36,#f7d891 48%,#d39a42);
             color:#1a1208;font-weight:800;font-size:12.5px;letter-spacing:.02em;
             padding:5px 9px;border-radius:8px;}}
  h1{{font-family:'Playfair Display',Georgia,serif;color:var(--ivory);
      font-size:clamp(22px,3.4vw,30px);line-height:1.25;margin:0 0 10px;}}
  .store{{font-size:14px;color:var(--muted);margin:0 0 16px;}}
  .price-now{{font-size:30px;font-weight:700;color:var(--ivory);}}
  .price-was{{font-size:17px;color:var(--muted);text-decoration:line-through;margin-left:10px;}}
  .price-save{{display:inline-block;margin-left:10px;font-size:13.5px;font-weight:700;
              color:#1a1208;background:var(--gold2);border-radius:7px;padding:3px 8px;}}
  .btn-view{{display:block;text-align:center;margin:22px 0 12px;
            background:linear-gradient(110deg,#c78b36,#f7d891 48%,#d39a42);
            color:#1a1208;font-weight:800;font-size:16px;text-decoration:none;
            padding:14px 18px;border-radius:12px;}}
  .btn-view:hover{{filter:brightness(1.06);}}
  .note{{font-size:12.5px;color:var(--muted);margin:0;}}
{price_history.CSS}
  .more{{margin-top:30px;font-size:14.5px;}}
  /* Every deal page had a footer with no links in it at all -- 4,700 pages
     from which Contact Us, About, Privacy and our standards could not be
     reached. That is most of the site. */
  .fnav{{display:flex;flex-wrap:wrap;gap:8px 18px;margin:0 0 14px}}
  .fnav a{{color:#d5a047;text-decoration:none;font-size:13px}}
  .fnav a:hover{{color:#f4d18b;text-decoration:underline}}
  footer{{margin-top:38px;padding-top:18px;border-top:1px solid rgba(213,160,71,.14);
         font-size:12.5px;color:var(--muted);}}
</style>
</head>
<body>
<div class="wrap">
  <header class="top">
    <a href="/" aria-label="Everyday Black Friday — Home"><img src="/assets/logo-ebf-128.png" alt="Everyday Black Friday"></a>
    <a class="home" href="/">← All deals</a>
  </header>

  <p class="crumb"><a href="/categories">Categories</a> › <a href="{esc(dept_url(p.get('category','')))}">{esc(cat_name)}</a>{shelf_crumb}</p>

  <!-- MJ, 20 Dec: "once you go into a deal it's very hard to get back ... as
       long as when someone's back on this computer it goes back it's
       amazing." So this is a real button, not another grey crumb link, and
       it does the right thing twice over: a shopper who arrived from one of
       our own pages goes BACK through history, which restores their scroll,
       their pin and their filters. Someone who landed here cold from Google
       has no history to go back to, so the same button is an ordinary link
       to the shelf they would have come from. -->
  <a class="goback" id="goback" href="{esc(back_href)}" rel="nofollow">
    <span aria-hidden="true">&#8592;</span> Back to {esc(back_name)}</a>

  <div class="deal">
    <div class="shot">
      {f'<img src="{esc(img)}" alt="{esc(title)}">' if img else ''}
      {badge}
    </div>
    <div>
      <h1>{esc(title)}</h1>
      <p class="store">{esc(store)}</p>
      <div>
        <span class="price-now">{money(price)}</span>{was_html}{save_html}
      </div>
      <a href="{esc(url)}" target="_blank" rel="sponsored nofollow noopener" class="btn-view">View this deal at {esc(store)} →</a>
      <p class="note">Price shown is the one {esc(store)} listed when we last checked{checked_html}. Prices change — the store's page is always the final word.</p>
    </div>
  </div>

  {price_history.render(p.get("id"), history or {})}

  <p class="more">More in <a href="{esc(dept_url(p.get('category','')))}">{esc(cat_name)}</a>, or see <a href="/">today's deals</a>.</p>

{subscribe_block.block()}

  <footer>
    <nav class="fnav">
      <a href="/">Home</a>
      <a href="/categories">Categories</a>
      <a href="/guides/">Buying Guides</a>
      <a href="/about/">About</a>
      <a href="/contact.html">Contact Us</a>
      <a href="/standards.html">Our Standards</a>
      <a href="/privacy.html">Privacy</a>
    </nav>
    © <span>2026</span> Everyday Black Friday. As an Amazon Associate and affiliate partner, we may earn a commission when you buy through our links — at no extra cost to you.
  </footer>
</div>
<script>
/* SubID handoff. A post links here with ?s=<code>; we hand that code to the
   affiliate network on the outbound click, so the commission report tells us
   which post made the sale. The code is our own short post label -- never
   anything about the visitor. Appended as text so the existing click URL is
   never re-encoded and never broken. */
(function(){{
  try{{
    var s=new URLSearchParams(location.search).get('s');
    if(!s||!/^[A-Za-z0-9_-]{{1,64}}$/.test(s))return;
    var P=[[/(^|\.)(tkqlhce\.com|dpbolvw\.net|anrdoezrs\.net|jdoqocy\.com|kqzyfj\.com|qksrv\.net|emjcd\.com)$/,'sid'],
           [/(^|\.)linksynergy\.com$/,'u1'],
           [/(^|\.)(ebay\.com|ebay\.us)$/,'customid']];
    var a=document.querySelectorAll('a[rel~="sponsored"]');
    for(var i=0;i<a.length;i++){{
      var h=a[i].getAttribute('href')||'',host;
      try{{host=new URL(a[i].href).hostname;}}catch(e){{continue;}}
      for(var j=0;j<P.length;j++){{
        if(P[j][0].test(host)){{
          var k=P[j][1];
          if(!new RegExp('[?&]'+k+'=').test(h)){{
            a[i].setAttribute('href',h+(h.indexOf('?')>=0?'&':'?')+k+'='+encodeURIComponent(s));
          }}
          break;
        }}
      }}
    }}
  }}catch(e){{}}
}})();
/* Deal-died banner. check-dead-deals.py lists deals that have dropped out of
   the feed; if this one has, say so plainly instead of sending anyone to a
   page that no longer has the offer. */
(function(){{
  var ID='{esc(p['id'])}';
  fetch('/data/ended-deals.json',{{cache:'no-store'}}).then(function(r){{return r.ok?r.json():null;}}).then(function(j){{
    if(!j||!j.ended)return;
    for(var i=0;i<j.ended.length;i++){{
      if(String(j.ended[i].id)!==ID)continue;
      var a=document.querySelector('a.btn-view');
      var n=document.createElement('p');
      n.textContent='This deal has ended \u2014 the store no longer lists it. See today\u2019s deals instead.';
      n.style.cssText='margin:16px 0;padding:11px 13px;border:1px solid #6d4b2b;border-radius:10px;color:#d58a47;font-weight:600';
      if(a){{
        a.parentNode.insertBefore(n,a);
        a.removeAttribute('href');
        a.textContent='This deal has ended';
        a.style.opacity='.5';a.style.cursor='default';
      }}
      break;
    }}
  }}).catch(function(){{}});
}})();
</script>
<!-- Consent gate. Loads Google Analytics only if the visitor allows it. -->
<script defer src="/js/cookie-consent.js?v=8da3086f"></script>
<script defer src="/js/tracemark-notice.js?v=a2769eca"></script>
<script defer src="/js/signin-extras.js?v=55fab4be"></script>
<script defer src="/js/keep-fresh.js?v=05c1b984"></script><script src="/js/deal-timer.js?v=41437134" defer></script>
{subscribe_block.script_tag()}
<script>
/* The Back button. It is already a working link to the shelf before this
   runs -- if the script never runs, nothing is lost, same contract as the
   rest of the site.

   When the shopper came from one of OUR pages, history.back() is strictly
   better than the link: it restores where they were on the shelf, which pin
   they had lit and which filters they had ticked. A link would drop them at
   the top of an unfiltered shelf, which is the complaint this fixes.

   Checked against the referrer's origin, not a string match, so a site that
   merely has our name in its address cannot send a shopper backwards into
   its own pages. */
(function () {{
  var b = document.getElementById('goback');
  if (!b) return;
  var internal = false;
  try {{
    internal = !!document.referrer &&
               new URL(document.referrer).origin === location.origin &&
               history.length > 1;
  }} catch (e) {{ internal = false; }}
  if (!internal) return;
  b.addEventListener('click', function (e) {{
    if (e.metaKey || e.ctrlKey || e.shiftKey || e.button !== 0) return;
    e.preventDefault();
    history.back();
  }});
}})();
</script>
</body>
</html>
"""



def load_catalog() -> list:
    """Every priced product on the site, from data/catalog.json.

    That file is built by scripts/build-catalog.py, which merges each network's
    own importer output into one list. Read it rather than merging here: when
    this merge lived in every consumer, adding Rakuten meant editing seven
    places, five got edited, and the price alerts went blind to 340 products.

    Falls back to products.json if catalog.json is missing, so a checkout that
    has not run the builder yet still produces pages rather than nothing.
    """
    catalog = ROOT / "data" / "catalog.json"
    if catalog.exists():
        rows = json.loads(catalog.read_text(encoding="utf-8"))
        if isinstance(rows, list) and rows:
            return rows
        print("::warning::data/catalog.json is empty - falling back to products.json")
    else:
        print("::warning::data/catalog.json is missing - run scripts/build-catalog.py")
    return json.loads((ROOT / "data" / "products.json").read_text(encoding="utf-8"))

def main() -> int:
    products = load_catalog()
    src = (ROOT / "js" / "catalog.js").read_text(encoding="utf-8")
    i = src.index("{", src.index("window.EBF_CATALOG"))
    cat, _ = json.JSONDecoder().raw_decode(src[i:])
    names = {c["slug"]: c["name"] for c in cat["cats"]}
    aliases = cat.get("alias", {})

    if OUT.exists():
        shutil.rmtree(OUT)                 # stale pages must not outlive their product
    OUT.mkdir(parents=True)

    written = []
    # Price history, loaded once. Missing or unreadable is not fatal:
    # the renderer simply stays silent, which is its default anyway.
    history = {}
    hp = ROOT / "data" / "price-history.json"
    if hp.exists():
        try:
            history = json.loads(hp.read_text(encoding="utf-8")).get("products", {})
        except (OSError, ValueError) as e:
            print(f"  price history unreadable, skipping it: {e}")
    with_hist = sum(1 for v in history.values() if len(v.get("points", [])) >= 2)
    print(f"price history: {len(history)} products tracked, "
          f"{with_hist} with 2+ recorded prices")

    # Group the offers that are genuinely the same thing: same store, same
    # title, same price. See the note in page() for why the price has to be
    # part of the test.
    def _key(pr):
        return (pr.get("store"),
                " ".join(str(pr.get("title") or "").lower().split()),
                str(pr.get("price")))

    groups: dict[tuple, list] = {}
    for pr in products:
        if pr.get("id") and pr.get("affiliate_url"):
            groups.setdefault(_key(pr), []).append(pr)

    # The primary is chosen by sorted id, not by feed order, so the same page
    # wins on every run. A canonical that moves each rebuild is worse than
    # none: Google never settles.
    primary_of, merged = {}, 0
    for key, members in groups.items():
        if len(members) < 2:
            continue
        first = sorted(members, key=lambda pr: str(pr["id"]))[0]
        win = f"{slug(first.get('title'))}-{first['id']}"
        for pr in members:
            if str(pr["id"]) != str(first["id"]):
                primary_of[str(pr["id"])] = win
                merged += 1

    for p in products:
        if not p.get("id") or not p.get("affiliate_url"):
            continue
        c = aliases.get(p.get("category"), p.get("category"))
        name = names.get(c, p.get("category") or "")
        path = f"{slug(p.get('title'))}-{p['id']}"
        (OUT / f"{path}.html").write_text(
            page(p, name, history, primary_of.get(str(p["id"]))),
            encoding="utf-8")
        written.append(path)

    dup_groups = sum(1 for m in groups.values() if len(m) > 1)
    print(f"duplicate offers: {merged} page(s) across {dup_groups} group(s) "
          f"now point at a primary instead of competing with it")

    print(f"wrote {len(written)} deal pages into deal/")

    # The sitemap is no longer written here. scripts/build-sitemap.py owns it,
    # scans what is actually on disk, excludes noindex pages and carries an
    # honest <lastmod>. Run it after this script.
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
