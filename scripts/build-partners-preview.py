#!/usr/bin/env python3
"""The "where our deals come from" section, as a preview only.

Two decisions are baked in here, both from claude/partner-logo-rules-7-dec.md:

NO LOGO IMAGES. We hold no licensed logo asset for any of these stores.
eBay's own rules require either a written trademark licence or the exact
unmodified file from EPN's Creative Gallery, and we have neither -- eBay is
not even approved yet. Amazon is likewise restricted. The 21 CJ and Rakuten
merchants each set their own creative terms. Writing a shop's name in text to
say where a deal came from is nominative use and is fine; a redrawn logo is a
worse problem than no logo, so there are none here and no placeholder boxes
standing in for them either.

NOT CALLED "PARTNERS". eBay's brand guidelines specifically forbid any use
that implies you are sponsored by, affiliated with or endorsed by eBay, and a
wall of company logos under "Our partners" is close to exactly that. We are an
affiliate publisher; these shops have not endorsed us. The honest heading says
where the deals come from, which is true and carries no claim.

Output goes OUTSIDE the site tree by default, so nothing reaches the live site
or the sitemap until MJ has looked at it.
"""
import html
import json
import pathlib
import sys
from datetime import datetime, timezone

ROOT = pathlib.Path(__file__).resolve().parent.parent
STORES = ROOT / "data" / "stores-screen.json"   # written by build-store-registry.py
DEFAULT_OUT = pathlib.Path("/home/claude/preview-where-deals-come-from.html")

# Plain words for the registry's three states. "Approved" never means
# "working", which is why the registry tracks them separately.
GROUPS = [
    ("ready", "Live now",
     "Products on the site today, refreshed on a schedule."),
    ("preview_only", "Connected, products not published yet",
     "We are approved to earn and we can read their catalogue. Their stock "
     "is not on the storefront yet."),
    ("needs_access", "Approved to earn, no product feed",
     "We can earn from these, but they give us no usable product source, so "
     "there is nothing honest to list."),
]

CSS = """
:root{color-scheme:dark}
*{box-sizing:border-box}
body{margin:0;padding:48px 20px 72px;background:#15110b;color:#f3e6cf;
 font:16px/1.65 -apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif}
.wrap{max-width:960px;margin:0 auto}
h1{font-family:'Playfair Display',Georgia,serif;font-weight:600;
 font-size:clamp(28px,5vw,40px);line-height:1.15;margin:0 0 14px}
.lede{color:#9c8d77;max-width:60ch;margin:0 0 40px;font-size:17px}
h2{font-family:'Playfair Display',Georgia,serif;font-weight:600;
 font-size:22px;margin:40px 0 4px;color:#f3e6cf}
.note{color:#9c8d77;font-size:15px;margin:0 0 18px;max-width:62ch}
ul{list-style:none;margin:0;padding:0;display:grid;gap:10px;
 grid-template-columns:repeat(auto-fill,minmax(216px,1fr))}
li{background:#231a10;border:1px solid #3a2e1e;border-radius:10px;
 padding:13px 15px;min-height:46px;display:flex;flex-direction:column;
 justify-content:center}
.name{font-weight:600;letter-spacing:.1px}
.via{color:#8a7b66;font-size:13px;margin-top:3px}
.count{color:#c78b36;font-size:13px;margin-top:3px}
.empty{color:#9c8d77;font-style:italic}
footer{margin-top:52px;padding-top:22px;border-top:1px solid #3a2e1e;
 color:#8a7b66;font-size:14px;max-width:64ch}
a{color:#e8b352}
@media(max-width:700px){body{padding:30px 16px 56px}ul{grid-template-columns:1fr}}
"""


def esc(s):
    return html.escape(str(s or ""), quote=True)


def build(stores):
    by_state = {}
    for s in stores["stores"]:
        by_state.setdefault(s["state"], []).append(s)

    out = ["<!DOCTYPE html>", '<html lang="en"><head><meta charset="utf-8">',
           '<meta name="viewport" content="width=device-width,initial-scale=1">',
           '<meta name="robots" content="noindex,nofollow">',
           "<title>Where our deals come from - preview</title>",
           "<style>%s</style></head><body><div class='wrap'>" % CSS,
           "<h1>Where our deals come from</h1>",
           "<p class='lede'>Every deal on this site is a link to a shop that "
           "pays us a commission if you buy. These are the shops. We are not "
           "endorsed by any of them, and we do not sell anything ourselves.</p>"]

    for state, title, note in GROUPS:
        group = sorted(by_state.get(state, []), key=lambda s: s["store"].lower())
        out.append("<h2>%s <span class='via'>(%d)</span></h2>" % (esc(title), len(group)))
        out.append("<p class='note'>%s</p>" % esc(note))
        if not group:
            out.append("<p class='empty'>None yet.</p>")
            continue
        out.append("<ul>")
        for s in group:
            out.append("<li><span class='name'>%s</span>" % esc(s["store"]))
            if s.get("network"):
                out.append("<span class='via'>via %s</span>" % esc(s["network"]))
            n = s.get("products")
            if isinstance(n, int) and n > 0:
                out.append("<span class='count'>%s products</span>" % format(n, ","))
            out.append("</li>")
        out.append("</ul>")

    out.append(
        "<footer>No shop logos appear here on purpose. We hold no licensed "
        "logo file for any of them: eBay requires either a written trademark "
        "licence or its own unmodified file from a programme we have not been "
        "approved for, Amazon's terms are similarly restricted, and each CJ "
        "and Rakuten merchant sets its own. A redrawn logo would be a worse "
        "problem than no logo, so there are none, and no grey boxes pretending "
        "to be them either. Built %s. Preview only.</footer>"
        % datetime.now(timezone.utc).strftime("%d %b %Y %H:%M UTC"))
    out.append("</div></body></html>")
    return "\n".join(out)


def main():
    out = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_OUT
    stores = json.loads(STORES.read_text())
    page = build(stores)
    out.write_text(page)
    k = stores["counts"]
    print("%d stores: %d live, %d connected, %d no feed"
          % (k["stores"], k["ready"], k["preview_only"], k["needs_access"]))
    print("no logo images: %s" % ("confirmed" if "<img" not in page else "FAILED"))
    print("noindex: %s" % ("yes" if "noindex" in page else "no"))
    print("written to %s" % out)
    return 0 if "<img" not in page else 1


if __name__ == "__main__":
    sys.exit(main())
