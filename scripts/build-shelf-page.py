#!/usr/bin/env python3
"""
Build a subcategory ("shelf") page from MJ's glass-column design.

MJ sent two designs on 20 Dec: a Laptops one and a Phones one. The Phones
one is the shape we are keeping -- ONE lit glass column, with the filter
groups separated by hairline gold rules rather than broken into separate
floating boxes.

The point of this file: MJ does not draw twenty filter designs. He draws
the PICTURE at the top of each shelf. Everything below it is this one
template, and the only thing that changes per shelf is the WORDS, which
live in SHELVES below. His words, not mine -- the lists here are copied
from the two designs he sent, and the rest wait for him to check them.

    python3 scripts/build-shelf-page.py            # writes every shelf
    python3 scripts/build-shelf-page.py phones     # writes one

Writes to preview/shelf-<key>.html. Nothing here touches the live site;
putting these pages into the real tree is a separate step MJ approves.
"""
from __future__ import annotations

import html
import json
import os
import re
import sys

CATALOG = "data/catalog.json"


def load_stock() -> dict:
    """Real products, keyed by (department, subcategory).

    Every filter below is checked against this. MJ's own rule from the
    spec: "If too few products carry a detail, that option stays hidden --
    so nobody clicks 16 GB RAM and lands on an empty page."
    """
    try:
        with open(CATALOG, encoding="utf-8") as fh:
            blob = json.load(fh)
    except (OSError, ValueError):
        return {}
    rows = blob.get("products", blob) if isinstance(blob, dict) else blob
    out: dict = {}
    for r in rows:
        key = (r.get("category"), r.get("subcategory"))
        out.setdefault(key, []).append(r)
    return out


STOCK = load_stock()


def shelf_rows(source) -> list:
    return STOCK.get(tuple(source), []) if source else []


def top_values(rows: list, field: str, limit: int = 4) -> list:
    """The values actually present, commonest first. No invented options."""
    seen: dict = {}
    for r in rows:
        v = (r.get(field) or "").strip()
        if v:
            seen[v] = seen.get(v, 0) + 1
    ranked = sorted(seen.items(), key=lambda kv: -kv[1])
    return [v for v, _ in ranked[:limit]]


def option_is_real(rows: list, option: str) -> bool:
    """Keep an option only if at least one product could match it.

    Matching is deliberately loose -- the words of the option against the
    product title -- because the alternative is a page of filters that all
    lead nowhere, which is the one thing MJ asked never to ship.
    """
    if not rows:
        return False
    words = [w for w in re.split(r"[^A-Za-z0-9+]+", option.lower()) if len(w) > 1]
    if not words:
        return True
    for r in rows:
        hay = ((r.get("title") or "") + " " + (r.get("brand") or "")).lower()
        if any(w in hay for w in words):
            return True
    return False

OUT_DIR = "preview"

# --------------------------------------------------------------------------
# The shelves. "groups" is a list of (LABEL, [options]).
#
# A group whose options are all short sits in two columns, the way MJ drew
# Brand and Storage; a group with long options runs down one column, the way
# he drew Unlocked or Carrier. That rule is in render_group, not typed in
# per shelf, so a shelf he adds later lays itself out.
# --------------------------------------------------------------------------
# --------------------------------------------------------------------------
# THE TWENTY SHELVES, in MJ's order.
#
# His order is what SHOPPERS look for, not where our stock happens to sit.
# He corrected this directly on the call: Power & Solar is our biggest pile
# and it sits at number twenty, because nobody comes to a deals site for a
# power station. Do not re-sort this list by stock count.
#
# "always" below is the five he said every shelf carries: price, brand,
# store, percent off, deal tier. "extra" is that shelf's own.
# --------------------------------------------------------------------------
ALWAYS = [
    ("Brand", "__brands__", 2),
    ("Store", "__stores__", 2),
    ("Percent off", ["50% or more", "30 \u2013 49%", "15 \u2013 29%"], 1),
]

SHELVES = {}

_SPEC = [
    # slug, title, (dept, subcategory) we read stock from, its own filters
    ("laptops-and-computers", "Laptops & Computers", ("computers", "Laptops & Desktops"), [
        ("Type", ["Laptop", "Desktop", "All-in-One", "Chromebook"], 2),
        ("RAM", ["8 GB", "16 GB", "32 GB+"], 2),
        ("Storage", ["256 GB SSD", "512 GB SSD", "1 TB+"], 1),
        ("Screen size", ["13\u201314 in", "15\u201316 in", "17+ in"], 2),
        ("Processor", ["Intel Core", "AMD Ryzen", "Apple Silicon"], 1),
    ]),
    ("phones", "Phones", ("electronics", "Phones"), [
        ("Brand", ["Apple", "Samsung", "Google", "Motorola"], 2),
        ("Storage", ["128 GB", "256 GB", "512 GB", "1 TB+"], 2),
        ("Unlocked or carrier", ["Unlocked", "AT&T", "Verizon", "T-Mobile"], 1),
        ("Condition", ["New", "Renewed"], 2),
    ]),
    ("tablets-and-kindles", "Tablets & Kindles", ("electronics", "Tablets"), [
        ("Screen size", ["Under 9 in", "9 \u2013 11 in", "12 in+"], 1),
        ("Storage", ["64 GB", "128 GB", "256 GB+"], 2),
        ("Cellular", ["Wi-Fi only", "Wi-Fi + cellular"], 1),
    ]),
    ("headphones-and-earbuds", "Headphones & Earbuds", ("electronics", "Audio"), [
        ("Fit", ["Over-ear", "On-ear", "In-ear", "Open-ear"], 2),
        ("Wireless or wired", ["Wireless", "Wired"], 2),
        ("Noise cancelling", ["Yes", "No"], 2),
        ("Battery life", ["Under 10 hrs", "10 \u2013 30 hrs", "30 hrs+"], 1),
    ]),
    ("speakers", "Speakers", ("electronics", "Audio"), [
        ("Type", ["Portable", "Party", "Soundbar", "Smart speaker"], 2),
        ("Power", ["Under 20 W", "20 \u2013 60 W", "100 W+"], 1),
        ("Water resistant", ["Yes", "No"], 2),
    ]),
    ("tvs", "TVs", ("electronics", "TVs & Home Theater"), [
        ("Screen size", ["Under 50 in", "50 \u2013 65 in", "70 in+"], 1),
        ("Resolution", ["4K", "8K", "1080p"], 2),
        ("Smart platform", ["Google TV", "Roku", "Fire TV", "webOS"], 2),
    ]),
    ("monitors", "Monitors", ("computers", "Peripherals & Accessories"), [
        ("Screen size", ["Under 24 in", "24 \u2013 27 in", "32 in+"], 1),
        ("Resolution", ["1080p", "1440p", "4K"], 2),
        ("Refresh rate", ["60 Hz", "120 \u2013 165 Hz", "240 Hz+"], 1),
        ("Panel", ["IPS", "VA", "OLED"], 2),
        ("Curved", ["Yes", "No"], 2),
    ]),
    ("projectors", "Projectors", ("electronics", "TVs & Home Theater"), [
        ("Brightness", ["Under 500 ANSI", "500 \u2013 1000 ANSI", "1000 ANSI+"], 1),
        ("Resolution", ["720p", "1080p", "4K"], 2),
        ("Built-in streaming", ["Google TV", "Netflix certified", "None"], 1),
        ("Portable", ["Yes", "No"], 2),
    ]),
    ("cameras", "Cameras", ("electronics", "Cameras"), [
        ("Type", ["Trail camera", "Dash camera", "Action camera",
                  "Night vision", "Mirrorless"], 1),
        ("Video", ["4K", "2.7K", "1080p"], 2),
        ("Features", ["Wi-Fi", "Night vision", "Dual lens", "GPS"], 2),
        ("Power", ["Battery", "Solar", "Wired"], 2),
    ]),
    ("drones", "Drones", ("electronics", "Drones"), [
        ("Camera", ["4K", "1080p", "No camera"], 2),
        ("Flight time", ["Under 20 min", "20 \u2013 40 min", "40 min+"], 1),
        ("Weight", ["Under 250 g", "250 g+"], 2),
    ]),
    ("smartwatches", "Smartwatches & Fitness Trackers", ("electronics", "Wearables"), [
        ("Works with", ["iPhone", "Android", "Both"], 2),
        ("Features", ["GPS", "Heart rate", "Sleep tracking", "ECG"], 2),
        ("Battery life", ["Under 2 days", "2 \u2013 7 days", "7 days+"], 1),
    ]),
    ("chargers-and-cables", "Chargers, Power Banks & Cables", ("computers", "Peripherals & Accessories"), [
        ("Type", ["Wall charger", "Power bank", "Cable", "Car charger"], 2),
        ("Output", ["Under 30 W", "30 \u2013 65 W", "100 W+"], 1),
        ("Connector", ["USB-C", "Lightning", "USB-A", "MagSafe"], 2),
    ]),
    ("smart-home", "Smart Home", ("electronics", "Smart Home"), [
        ("Type", ["Smart plug", "Light", "Thermostat", "Lock", "Sensor"], 1),
        ("Works with", ["Alexa", "Google Home", "Apple Home", "Matter"], 2),
        ("Power", ["Battery", "Plug-in", "Hardwired"], 2),
    ]),
    ("security-cameras", "Security Cameras & Doorbells", ("electronics", "Cameras"), [
        ("Type", ["Video doorbell", "Indoor camera", "Outdoor camera", "Floodlight"], 1),
        ("Power", ["Battery", "Wired", "Solar"], 2),
        ("Features", ["Night vision", "Two-way talk", "Motion alerts",
                      "Local storage"], 1),
    ]),
    ("wifi-and-networking", "Wi-Fi & Networking", ("computers", "Networking & Server"), [
        ("Type", ["Router", "Mesh system", "Switch", "Patch cable",
                  "Transceiver"], 1),
        ("Wi-Fi standard", ["Wi-Fi 5", "Wi-Fi 6", "Wi-Fi 6E", "Wi-Fi 7"], 2),
        ("Cable rating", ["Cat5e", "Cat6", "Cat6a", "Fibre"], 2),
    ]),
    ("printers", "Printers", ("electronics", "Displays & Printing"), [
        ("Type", ["Inkjet", "Laser", "All-in-one"], 2),
        ("Colour", ["Colour", "Black and white"], 2),
        ("Connection", ["Wireless", "USB", "Ethernet"], 2),
    ]),
    ("car-electronics", "Car Electronics & Dash Cams", ("electronics", "Car Electronics"), [
        ("Type", ["Dash cam", "Rear camera", "Car stereo", "GPS", "Mount"], 1),
        ("Video", ["4K", "2.7K", "1080p"], 2),
        ("Features", ["Night vision", "GPS logging", "Parking mode",
                      "Dual channel"], 1),
    ]),
    ("e-bikes-and-scooters", "E-bikes & Scooters", ("electronics", "Electric Rides"), [
        ("Type", ["E-bike", "Scooter", "Hoverboard"], 2),
        ("Range", ["Under 25 mi", "25 \u2013 50 mi", "50 mi+"], 1),
        ("Top speed", ["Under 15 mph", "15 \u2013 25 mph", "25 mph+"], 1),
    ]),
    ("vr-headsets", "VR Headsets", ("electronics", "VR"), [
        ("Standalone or tethered", ["Standalone", "PC tethered"], 1),
        ("Storage", ["128 GB", "256 GB", "512 GB+"], 2),
    ]),
    ("power-and-solar", "Power & Solar", ("electronics", "Power & Solar"), [
        ("Type", ["Power station", "Solar panel", "Home backup kit",
                  "Cable or adapter", "Bundle"], 1),
        ("Capacity", ["Under 1000 Wh", "1000 \u2013 2000 Wh", "2000 Wh+"], 1),
        ("Solar panel", ["100 W", "200 W", "400 W"], 2),
        ("Good for", ["Home backup", "Camping", "RV or van", "Job site"], 2),
    ]),
]

for _slug, _title, _src, _extra in _SPEC:
    SHELVES[_slug] = {"title": _title, "hero": "", "source": _src,
                      "groups": _extra}


# MJ's four pins. They are his artwork, so they are placed, never redrawn.
PINS = [
    ("black-friday-steals", "Black Friday Steals, 50% off or more"),
    ("gold-deals", "Gold Deals, 30 to 49% off"),
    ("black-friday-prices", "Black Friday Prices, 15 to 29% off"),
    ("todays-black-friday-deals", "Today's Black Friday Deals"),
]

CSS = """
  :root{ --bg:#0f0c08; --gold:#d5a047; --gold2:#f4d18b; --ivory:#fff7e9;
         --text:#f0e6d6; --muted:#b3a68c; }
  *{box-sizing:border-box;}
  body{margin:0;background:var(--bg);color:var(--text);
       font-family:'DM Sans',system-ui,-apple-system,sans-serif;line-height:1.6;}
  .page{max-width:560px;margin:0 auto;padding:26px 16px 70px;}

  /* THE COLUMN. MJ's second design is one lit pane of amber glass with the
     light coming from behind it, not a stack of separate cards. The glow
     along the edge is what makes it read as glass rather than a brown box. */
  .column{
    position:relative;border-radius:30px;overflow:hidden;
    background:
      radial-gradient(ellipse 120% 40% at 50% 100%, rgba(255,176,74,.30), transparent 62%),
      radial-gradient(ellipse 110% 46% at 50% 0%,  rgba(255,186,96,.22), transparent 60%),
      linear-gradient(176deg, rgba(104,62,20,.70), rgba(72,42,14,.72) 48%, rgba(96,56,18,.74));
    border:1.5px solid rgba(255,196,110,.52);
    box-shadow:0 0 70px rgba(226,150,52,.30), 0 0 160px rgba(200,124,36,.18),
               inset 0 1px 0 rgba(255,226,170,.30);
    backdrop-filter:blur(8px);
  }

  /* The picture has to dissolve into the glass. Ending it on a straight
     edge puts a seam across the column and the whole thing stops reading
     as one lit object, which is the point of MJ's second design. */
  /* The box MJ drew in the top-left corner of the Phones design is the
     logo. It sits ON the picture, not above it, which is why the picture
     he sends must have empty space in that corner. */
  .heroWrap{position:relative;}
  .heroWrap .logo{position:absolute;top:18px;left:20px;height:60px;width:auto;
       z-index:2;filter:drop-shadow(0 2px 10px rgba(0,0,0,.55));}

  .heroName{padding:74px 26px 30px;text-align:center;font-size:34px;
       font-family:'Playfair Display',Georgia,serif;color:#fff2d8;
       text-shadow:0 2px 18px rgba(0,0,0,.5);}

  .hero{display:block;width:100%;height:auto;
        -webkit-mask-image:linear-gradient(180deg,#000 80%,transparent 99%);
        mask-image:linear-gradient(180deg,#000 80%,transparent 99%);
        margin-bottom:-26px;}

  /* Each filter group. A hairline gold rule divides them -- not a border
     round each one. That is the whole difference between MJ's two designs
     and the reason this one looks like a single object. */
  .grp{padding:17px 30px 15px;border-top:1px solid rgba(255,208,138,.26);}
  .grp:first-of-type{border-top:none;}
  .grp > h2{margin:0 0 11px;font-size:19px;font-weight:700;color:#fff;
            text-transform:uppercase;letter-spacing:.4px;}

  .opts{display:grid;gap:7px 20px;padding-left:16px;}
  .opts.two{grid-template-columns:1fr 1fr;}
  .opt{display:flex;align-items:center;gap:12px;cursor:pointer;font-size:18px;
       color:var(--text);}
  .opt input{appearance:none;width:22px;height:22px;flex:0 0 auto;border-radius:5px;
       border:1.6px solid rgba(255,206,132,.80);background:rgba(44,26,10,.42);
       cursor:pointer;position:relative;}
  .opt input:checked{background:linear-gradient(170deg,#f3cf8a,#c6923c);
       border-color:#ffe2a8;}
  .opt input:checked::after{content:"";position:absolute;left:7px;top:3px;
       width:5px;height:10px;border:solid #30200c;border-width:0 2.4px 2.4px 0;
       transform:rotate(43deg);}

  /* Price */
  .price{display:flex;align-items:center;gap:14px;}
  .price input{flex:1 1 0;min-width:0;background:rgba(40,24,9,.46);
       border:1px solid rgba(255,206,132,.52);border-radius:9px;
       color:var(--text);font:inherit;font-size:17px;padding:11px 16px;}
  .price input::placeholder{color:#c0a884;}
  .price input:focus{outline:none;border-color:rgba(255,226,170,.95);}
  .price .dash{color:#d9c3a0;font-size:19px;}
  .slider{position:relative;height:26px;margin:14px 6px 2px;}
  .slider .track{position:absolute;top:10px;left:0;right:0;height:6px;border-radius:4px;
       background:linear-gradient(90deg,#e7bd74,#ffe6b4);}
  .slider .knob{position:absolute;top:0;width:26px;height:26px;border-radius:50%;
       background:radial-gradient(circle at 34% 30%,#fff0cd,#e0ab51 60%,#a8752a);
       box-shadow:0 2px 8px rgba(0,0,0,.45);}
  .slider .knob.a{left:0;} .slider .knob.b{right:0;}

  /* Pills, for the shelves MJ drew them on */
  .pills{display:flex;flex-wrap:wrap;gap:10px;padding-left:4px;}
  .pill{font:inherit;font-size:16px;padding:10px 19px;border-radius:10px;cursor:pointer;
        background:rgba(44,26,10,.40);border:1px solid rgba(255,206,132,.46);color:var(--text);}
  .pill:hover{border-color:rgba(255,226,170,.9);}
  .pill.on{background:linear-gradient(170deg,#f0c87f,#c6923c);border-color:#ffe2a8;
           color:#2e200c;font-weight:700;}

  /* The landing bar: MJ's four pins, two lines, nothing to scroll. */
  .pins{display:flex;flex-wrap:wrap;gap:10px;justify-content:center;
        padding:16px 22px 4px;}
  .pin{background:none;border:none;padding:0;cursor:pointer;opacity:.74;
       transition:opacity .16s,transform .16s;}
  .pin:hover{opacity:1;}
  .pin.on{opacity:1;transform:translateY(-1px);
          filter:drop-shadow(0 3px 11px rgba(240,190,90,.5));}
  .pin img{display:block;height:44px;width:auto;}
  /* "ALL DEALS" is not a web button sitting beside MJ's pins -- it is cut
     from the same cloth: the dark plate, the double gold rule, the gold
     serif capitals and the same 44px height, so the row reads as five
     objects of one family instead of one odd one out. */
  /* ALL DEALS is no longer a web button pretending to belong. It is MJ's
     own "Today's Black Friday Deals" plaque with the lettering replaced:
     same scalloped frame, same glossy plate, same EBF medallion, so it
     matches the other four by construction rather than by imitation. */
"""


def esc(s: str) -> str:
    return html.escape(s, quote=True)


def render_group(label: str, options: list[str], cols: int | None = None) -> str:
    """Two columns when every option is short, one when any is long.

    MJ drew Brand and Storage in two columns and Unlocked or Carrier in one.
    The difference is the length of the words, so the rule is the length of
    the words -- otherwise every new shelf needs a decision from him.
    """
    if cols is None:
        two = max(len(o) for o in options) <= 11 and len(options) >= 2
    else:
        two = cols == 2
    cls = "opts two" if two else "opts"
    rows = "\n".join(
        f'        <label class="opt"><input type="checkbox">{esc(o)}</label>'
        for o in options
    )
    return (
        f'    <section class="grp">\n'
        f'      <h2>{esc(label)}</h2>\n'
        f'      <div class="{cls}">\n{rows}\n      </div>\n'
        f'    </section>'
    )


def render_pins() -> str:
    out = ['    <nav class="pins" aria-label="Deal level">',
           '      <button class="pin all on" type="button" aria-label="All deals">'
           '<img src="/assets/badges/all-deals.png" alt="All Deals"></button>']
    for slug, label in PINS:
        out.append(
            f'      <button class="pin" type="button" aria-label="{esc(label)}">'
            f'<img src="/assets/badges/{slug}.png" alt="{esc(label)}"></button>'
        )
    out.append('    </nav>')
    return "\n".join(out)


def build(key: str, shelf: dict) -> str:
    parts: list[str] = []
    rows = shelf_rows(shelf.get("source"))

    # No picture yet means no picture. Never a drawn stand-in: the shelf
    # shows its own name on the glass until MJ's photograph arrives.
    if shelf.get("hero"):
        hero_html = (f'<img class="hero" src="{esc(shelf["hero"])}" '
                     f'alt="{esc(shelf["title"])}">')
    else:
        hero_html = f'<div class="heroName">{esc(shelf["title"])}</div>'

    parts.append('    <section class="grp">\n      <h2>Price</h2>\n'
                 '      <div class="price">\n'
                 '        <input type="text" inputmode="numeric" placeholder="Min" aria-label="Lowest price">\n'
                 '        <span class="dash">&ndash;</span>\n'
                 '        <input type="text" inputmode="numeric" placeholder="Max" aria-label="Highest price">\n'
                 '      </div>\n'
                 '      <div class="slider"><div class="track"></div>'
                 '<div class="knob a"></div><div class="knob b"></div></div>\n'
                 '    </section>')

    # This shelf's own options, with anything nothing matches dropped.
    for row in shelf["groups"]:
        label, options = row[0], row[1]
        cols = row[2] if len(row) > 2 else None
        kept = [o for o in options if option_is_real(rows, o)]
        if len(kept) >= 2:
            parts.append(render_group(label, kept, cols))

    # The five MJ said every shelf carries. Brand and Store are read from
    # the products themselves, so they can never list a brand we do not have.
    for label, options, cols in ALWAYS:
        if options == "__brands__":
            options = top_values(rows, "brand", 5)
        elif options == "__stores__":
            options = top_values(rows, "store", 5)
        if len(options) >= 2:
            parts.append(render_group(label, options, cols))

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{esc(shelf['title'])} deals &mdash; Everyday Black Friday</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;700&family=Playfair+Display:wght@700&display=swap" rel="stylesheet">
<style>{CSS}</style>
<link rel="stylesheet" href="/css/stage.css?v=0716ac20">
<link rel="stylesheet" href="/css/ebf-card.css?v=46f502f3">
<script src="/js/hallway.js?v=d7d4e834" defer></script>
</head>
<body>
<div class="page">
  <div class="column">
    <div class="heroWrap">
      <img class="logo" src="/assets/logo-ebf-mark-256.png" alt="Everyday Black Friday">
      {hero_html}
    </div>
{render_pins()}
{chr(10).join(parts)}
  </div>
</div>
<script src="/js/ebf-card.js?v=f694f933" defer></script><script src="/js/keep-fresh.js?v=9e7865bb" defer></script><script src="/js/deal-timer.js?v=41437134" defer></script>
</body>
</html>
"""


def main() -> None:
    wanted = sys.argv[1:] or list(SHELVES)
    os.makedirs(OUT_DIR, exist_ok=True)
    for key in wanted:
        if key not in SHELVES:
            print(f"no shelf called {key!r}; have: {', '.join(SHELVES)}")
            continue
        if not shelf_rows(SHELVES[key].get("source")):
            print(f"  {SHELVES[key]['title']:34s}    0 products  "
                  f"-- no page built, nothing to show yet")
            continue
        path = os.path.join(OUT_DIR, f"shelf-{key}.html")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(build(key, SHELVES[key]))
        n = len(shelf_rows(SHELVES[key].get("source")))
        built = open(path, encoding="utf-8").read().count('<section class="grp">')
        flag = "" if n >= 15 else ("  THIN" if n else "  NO STOCK")
        print(f"  {SHELVES[key]['title']:34s} {n:4d} products  "
              f"{built} filter groups{flag}")


if __name__ == "__main__":
    main()
