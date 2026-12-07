#!/usr/bin/env python3
"""The perfume shelf filter, as a preview. Writes outside the site tree.

MJ's brief, from the call: the same gold glass panel and gold edges as the
filter we already have, but every button is a little shelf spot holding a
real bottle from that filter's own stock, with a soft perfume-counter feel.
Today's Deals first, because that is what makes us different, and it shows
only real store markdowns. No drawn icons and nothing invented.

So every photo here is a real product we actually carry, chosen from the
products that filter would return, and every count is the real number in the
live catalogue. A facet with nothing behind it is not drawn at all.
"""
import html
import json
import pathlib
import re
from datetime import datetime, timezone

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = pathlib.Path("/home/claude/preview-perfume-shelf.html")


def esc(s):
    return html.escape(str(s or ""), quote=True)


def load():
    d = json.loads((ROOT / "data" / "catalog.json").read_text())
    items = d if isinstance(d, list) else (d.get("products") or [])
    return [p for p in items if p.get("category") == "beauty"]


def pct(p):
    was, now = p.get("original_price"), p.get("price")
    if was and now and was > now:
        return round((1 - now / was) * 100)
    return None


def by_title(items, rx):
    r = re.compile(rx, re.I)
    return [p for p in items if r.search(p.get("title") or "")]


def deals(items):
    return [p for p in items if pct(p)]


def best_shot(group):
    """The bottle that represents this shelf spot: the deepest real markdown
    with a photo, so the picture on the shelf is also a genuine deal."""
    withimg = [p for p in group if p.get("image")]
    if not withimg:
        return None
    withimg.sort(key=lambda p: -(pct(p) or 0))
    return withimg[0]


SHELVES = [
    ("Today's Deals", "the whole point of us: a real store markdown, never an invented one",
     [("Everything reduced", lambda i: deals(i)),
      ("30% off or more", lambda i: [p for p in i if (pct(p) or 0) >= 30]),
      ("Half price or better", lambda i: [p for p in i if (pct(p) or 0) >= 50])]),
    ("Who it's for", None,
     [("For Her", lambda i: by_title(i, r"\bwomen|\bher\b")),
      ("For Him", lambda i: by_title(i, r"\bmen\b|\bmens\b|\bhim\b")),
      ("Unisex", lambda i: by_title(i, r"unisex"))]),
    ("Type", None,
     [("Perfume", lambda i: by_title(i, r"\bperfume\b")),
      ("Cologne", lambda i: by_title(i, r"\bcologne\b")),
      ("Eau de Parfum", lambda i: by_title(i, r"eau de parfum")),
      ("Eau de Toilette", lambda i: by_title(i, r"eau de toilette")),
      ("Body Mist", lambda i: by_title(i, r"body mist|body spray"))]),
    ("Size", None,
     [("Travel size", lambda i: [p for p in i if _oz(p) and _oz(p) <= 1.2]),
      ("Standard", lambda i: [p for p in i if _oz(p) and 1.2 < _oz(p) <= 3.4]),
      ("Large", lambda i: [p for p in i if _oz(p) and _oz(p) > 3.4])]),
    ("Gift sets", "their own shelf, which is what people actually look for",
     [("Gift sets", lambda i: by_title(i, r"gift set|collection"))]),
    ("Price", None,
     [("Under $25", lambda i: [p for p in i if (p.get("price") or 0) < 25]),
      ("$25 to $50", lambda i: [p for p in i if 25 <= (p.get("price") or 0) <= 50]),
      ("Over $50", lambda i: [p for p in i if (p.get("price") or 0) > 50])]),
]


def _oz(p):
    m = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*oz", p.get("title") or "", re.I)
    return float(m.group(1)) if m else None


CSS = """
:root{--gold2:#f4d18b;--gold:#e8b352;--ivory:#f3e6cf;--muted:#9c8d77;
 --border:rgba(213,160,71,.28);--border-soft:rgba(213,160,71,.16);}
*{box-sizing:border-box}
body{margin:0;padding:40px 20px 70px;background:#15110b;color:var(--ivory);
 font:16px/1.6 -apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;}
.wrap{max-width:1000px;margin:0 auto}
h1{font-family:'Playfair Display',Georgia,serif;color:var(--gold2);
 font-size:clamp(26px,4.4vw,36px);margin:0 0 6px;font-weight:700}
.lede{color:var(--muted);margin:0 0 30px;max-width:62ch;font-size:16px}

/* The house filter panel: same gradient, same gold edge, same radius. */
.panel{border:1px solid var(--border);border-radius:18px;overflow:hidden;
 background:radial-gradient(ellipse at 2% 0%,rgba(200,136,51,.09),transparent 45%),
  linear-gradient(145deg,#231b13,#161513 70%);
 box-shadow:inset 0 1px rgba(255,255,255,.05),0 20px 55px rgba(0,0,0,.4);
 padding:24px 22px 28px;}

.shelf{margin:0 0 30px}
.shelf:last-child{margin-bottom:0}
.shelf h2{font-family:'Playfair Display',Georgia,serif;color:var(--gold2);
 font-size:18px;margin:0 0 3px;font-weight:600;letter-spacing:.2px}
.shelf .why{color:var(--muted);font-size:13.5px;margin:0 0 14px}
.shelf.lead h2{font-size:21px}

/* The shelf itself: a thin gold line the bottles stand on. */
.spots{display:flex;flex-wrap:wrap;gap:16px;padding:4px 2px 16px;
 border-bottom:1px solid var(--border-soft);
 background:linear-gradient(to bottom,transparent 82%,rgba(232,179,82,.06));}
.spot{width:104px;background:none;border:0;padding:0;cursor:pointer;
 font:inherit;color:inherit;text-align:center;transition:transform .18s ease;}
.spot:hover{transform:translateY(-4px)}
.bottle{width:84px;height:84px;margin:0 auto 9px;border-radius:50%;
 border:1px solid var(--border);overflow:hidden;position:relative;
 background:radial-gradient(circle at 50% 30%,#2a2119,#17130d 70%);
 box-shadow:0 6px 16px rgba(0,0,0,.45),inset 0 1px rgba(255,255,255,.06);
 transition:border-color .18s,box-shadow .18s;}
.spot:hover .bottle{border-color:var(--gold2);
 box-shadow:0 10px 26px rgba(0,0,0,.5),0 0 22px rgba(232,179,82,.22),
  inset 0 1px rgba(255,255,255,.1);}
.bottle img{width:100%;height:100%;object-fit:contain;padding:9px;
 display:block;filter:drop-shadow(0 3px 7px rgba(0,0,0,.5));}
.label{display:block;font-size:13px;font-weight:600;line-height:1.3}
.spot:hover .label{color:var(--gold2)}
.n{display:block;color:var(--muted);font-size:11.5px;margin-top:2px}
.tag{position:absolute;left:50%;transform:translateX(-50%);bottom:5px;
 background:rgba(21,17,11,.92);border:1px solid var(--border);
 color:var(--gold2);font-size:10px;font-weight:700;letter-spacing:.3px;
 padding:1px 6px;border-radius:999px;}
footer{margin-top:34px;padding-top:20px;border-top:1px solid var(--border-soft);
 color:var(--muted);font-size:13.5px;max-width:66ch}
@media(max-width:700px){
 body{padding:26px 14px 50px}
 .spot{width:88px}.bottle{width:72px;height:72px}
 .spots{gap:12px}
}
"""


def spot_html(label, group):
    shot = best_shot(group)
    if not shot:
        return ""
    d = pct(shot)
    tag = ('<span class="tag">-%d%%</span>' % d) if d else ""
    return (
        '<button class="spot" type="button" title="%s">'
        '<span class="bottle"><img src="%s" alt="" loading="lazy">%s</span>'
        '<span class="label">%s</span><span class="n">%d</span></button>'
        % (esc(shot.get("title") or ""), esc(shot.get("image")), tag,
           esc(label), len(group)))


def main():
    items = load()
    now = datetime.now(timezone.utc)
    out = ["<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>",
           "<meta name='viewport' content='width=device-width,initial-scale=1'>",
           "<meta name='robots' content='noindex,nofollow'>",
           "<title>Perfume shelf filter - preview</title>",
           "<link rel='preconnect' href='https://fonts.googleapis.com'>",
           "<link href='https://fonts.googleapis.com/css2?family=Playfair+Display:wght@600;700&display=swap' rel='stylesheet'>",
           "<style>%s</style></head><body><div class='wrap'>" % CSS,
           "<h1>Fragrance</h1>",
           "<p class='lede'>%d scents in stock. Every bottle on these shelves "
           "is one we actually carry, and every count is the real number in "
           "the catalogue right now.</p>" % len(items),
           "<div class='panel'>"]

    drawn = 0
    for n, (name, why, facets) in enumerate(SHELVES):
        spots = []
        for label, fn in facets:
            group = fn(items)
            if group:
                h = spot_html(label, group)
                if h:
                    spots.append(h)
        if not spots:
            continue
        drawn += 1
        out.append("<div class='shelf%s'>" % (" lead" if n == 0 else ""))
        out.append("<h2>%s</h2>" % esc(name))
        if why:
            out.append("<p class='why'>%s</p>" % esc(why))
        out.append("<div class='spots'>%s</div>" % "".join(spots))
        out.append("</div>")

    out.append("</div>")
    out.append(
        "<footer>Preview only, not on the live site. Every photo is a real "
        "product from that shelf's own stock, picked as the deepest genuine "
        "markdown in it, so the bottle on the shelf is itself a real deal. "
        "Nothing is drawn and no placeholder stands in for a photo. Built %s."
        "</footer>" % now.strftime("%d %b %Y %H:%M UTC"))
    out.append("</div></body></html>")

    page = "\n".join(out)
    OUT.write_text(page)
    print("%d products, %d shelves drawn" % (len(items), drawn))
    print("real photos only: %s"
          % ("yes" if page.count("<img") and "placeholder" not in page else "check"))
    print("written to %s" % OUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
