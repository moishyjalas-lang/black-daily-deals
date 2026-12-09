#!/usr/bin/env python3
"""Put the sponsored slot at the bottom of the pages that are allowed one.

MJ, on the call of 9 Dec 2026, after asking where ads could go without
spoiling anything: "So you're saying you'll put them all on the bottom
where it won't bother anybody." Yes. That is the whole design.

WHERE A SLOT GOES
    Guides          the end of the article, under the subscribe block
    Department hubs the same place, under the products and the subscribe
                    block, above the footer
    Homepage        the same place

WHERE ONE NEVER GOES, and why

    deals/beauty/   The showroom. He spent two days on the walk through
                    it and said plainly it should stay premium. An ad in
                    there cheapens the one page built to impress.
    deal/*.html     A deal page exists to get the click to the store.
                    AdSense pays a fraction of a cent; an affiliate click
                    on that page can pay several dollars. Putting an ad
                    next to the View deal button trades the second for
                    the first, which is a bad trade at any traffic level.
    membership,     The checkout path. Never advertise to somebody who
    plans           is in the middle of paying us.

NOTHING IS EMITTED UNTIL THERE IS A REAL AD UNIT.
data/ads-config.json carries the unit id AdSense issues. While it is
empty this script REMOVES any slot it previously wrote and emits none.
There is no placeholder, no empty bordered box, no "ad goes here" --
a slot with nothing behind it is a hole in the page, and MJ's standing
rule is that nothing fake goes on the site.
"""
import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent
CONFIG = ROOT / "data" / "ads-config.json"

START = "<!-- EBF-AD-SLOT -->"
END = "<!-- /EBF-AD-SLOT -->"
BLOCK = re.compile(re.escape(START) + r".*?" + re.escape(END) + r"\s*", re.S)
SCRIPT_RE = re.compile(r'\s*<script src="[^"]*js/ads\.js[^"]*"[^>]*></script>')

# The same warm glass and soft gold edge the rest of the site uses
# (build-department-hubs.py --glass / --glass-edge). Written out rather
# than referenced, because the guides and the homepage do not define
# those custom properties and the panel has to look identical on all
# three.
CSS = """<style id="ebf-ad-css">
.ebf-ad{max-width:1180px;margin:34px auto 6px;padding:14px 16px 16px;
  background:linear-gradient(158deg,rgba(84,64,40,.56),rgba(50,38,27,.52));
  backdrop-filter:blur(13px);-webkit-backdrop-filter:blur(13px);
  border:1px solid rgba(232,192,114,.42);border-radius:16px;
  box-shadow:0 10px 30px rgba(0,0,0,.22);}
.ebf-ad[hidden]{display:none;}
.ebf-ad__label{display:block;margin:0 0 9px;font-size:10.5px;letter-spacing:.14em;
  text-transform:uppercase;color:rgba(232,192,114,.72);font-weight:600;}
.ebf-ad ins{display:block;min-height:90px;}
@media(max-width:620px){.ebf-ad{margin:26px 12px 4px;border-radius:13px;}}
</style>"""


def slot_html(client: str, unit: str, js_rel: str) -> str:
    # hidden until js/ads.js has established the visitor is not a paying
    # Everyday Plus member. See the long note at the top of that file:
    # the script is not fetched at all for a member.
    return (
        f'{START}\n'
        f'{CSS}\n'
        f'<aside class="ebf-ad" data-ad-slot="{unit}" hidden>\n'
        f'  <span class="ebf-ad__label">Sponsored</span>\n'
        f'  <ins class="adsbygoogle" style="display:block"\n'
        f'       data-ad-client="{client}" data-ad-slot="{unit}"\n'
        f'       data-ad-format="auto" data-full-width-responsive="true"></ins>\n'
        f'</aside>\n'
        f'<script src="{js_rel}" defer></script>\n'
        f'{END}\n'
    )


def targets():
    """Every page allowed a slot, with the relative path back to /js."""
    out = []
    idx = ROOT / "index.html"
    if idx.exists():
        out.append((idx, "/js/ads.js"))
    for p in sorted((ROOT / "guides").glob("*.html")):
        out.append((p, "../js/ads.js"))
    for p in sorted((ROOT / "deals").glob("*/index.html")):
        if p.parent.name == "beauty":          # the showroom. never.
            continue
        out.append((p, "/js/ads.js"))
    return out


def strip(html: str) -> str:
    html = BLOCK.sub("", html)
    return SCRIPT_RE.sub("", html)


def main() -> int:
    cfg = {}
    if CONFIG.exists():
        cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    client = (cfg.get("client") or "").strip()
    unit = (cfg.get("unit_id") or "").strip()

    # Two conditions, not one: the unit must exist AND be switched on.
    # Google serves nothing on an unapproved site, so a slot built before
    # approval is an empty panel on every page it touches.
    live = bool(client and unit and cfg.get("enabled"))
    written = removed = 0

    for path, js_rel in targets():
        html = path.read_text(encoding="utf-8")
        before = html
        html = strip(html)
        if html != before:
            removed += 1

        if live:
            i = html.rfind("<footer")
            if i == -1:
                print("  no footer, skipped: %s" % path.relative_to(ROOT))
            else:
                html = html[:i] + slot_html(client, unit, js_rel) + "  " + html[i:]
                written += 1

        if html != before:
            path.write_text(html, encoding="utf-8")

    if not live:
        why = "not switched on yet" if (client and unit) else "no ad unit yet"
        print("data/ads-config.json: %s, so no slot is written." % why)
        print("Removed a previously written slot from %d page(s)." % removed)
        print("Set enabled to true there once Google approves the site, then run this again.")
        return 0

    print("Sponsored slot on %d page(s): homepage, guides, department hubs." % written)
    print("Left out on purpose: the beauty showroom, every /deal/ page, membership and plans.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
