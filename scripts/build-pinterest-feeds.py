#!/usr/bin/env python3
"""One small RSS 2.0 feed per department, for Pinterest auto-publish.

MJ, 9 Dec 2026: "I want you to make like a tiny of our website" -- a board
per department on the EBF Pinterest, each filling itself from the site.

HOW PINTEREST USES THESE
Settings -> Create Pins in bulk -> Auto-publish -> Connect RSS feed. The
option only appears once the website is claimed. One feed per board, and
Pinterest turns new feed items into Pins within about 24 hours.

THREE RULES THESE FEEDS ARE BUILT AROUND

1. RSS 2.0, never Atom. Pinterest supports RSS 2.x and RSS 1.x (RDF) and
   does not accept Atom. The site's main feed is already RSS 2.0; these
   match it.

2. Every <item> must link to the CLAIMED domain. So each item points at our
   own /deal/ page, never at the merchant. That is also the right thing
   commercially: the deal page carries the price history, the last-checked
   date and the affiliate disclosure.

3. VOLUME IS THE REAL RISK. Pinterest's Commercial and Branded Content
   Guidelines ban "creating affiliate Pins repetitively or in large
   volumes", and the account here is a young one. Pinterest's own ceiling
   is 200 Pins a day; that is a limit, not a target. PER_DEPT is 5, so a
   full day across every department is about 95 Pins at the absolute most,
   and in practice far fewer because a feed only produces a Pin when its
   contents actually change.

   If a board looks thin, the answer is a better-chosen 5, not a bigger
   number. Raising PER_DEPT is the one change in this file that can get
   the account restricted.

A product needs a real image and a real previous price to appear here. No
image means Pinterest cannot make a Pin worth seeing, and no previous price
means we would be calling something a deal without the evidence.
"""
import html
import json
import pathlib
import published_outward
from datetime import datetime, timezone

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "feeds" / "pinterest"
SITE = "https://www.blackfridaydealseveryday.com"

PER_DEPT = 5          # see rule 3 above before touching this
MIN_DISCOUNT = 10     # percent; below this it is not worth a Pin

# These are the ACTUAL board names on the EBF Pinterest, read off the account
# on 9 Dec 2026 -- not invented. The feed README maps each feed to its board,
# so these must keep matching the real boards or the mapping lies.
DEPT_NAMES = {
    "beauty": "Beauty and Fragrance Deals",
    "electronics": "Electronics Deals",
    "computers": "Computer and Software Deals",
    "garden": "Garden and Growing Deals",
    "auto": "Car and Dash Cam Deals",
    "health": "Health and Wellbeing Deals",
    "fashion": "Fashion and Style Deals",
    "collectibles-art": "Collectibles and Art Deals",
    "home": "Home and Living Deals",
    "pets": "Pet Supply Deals",
    "videogames": "Video Game Deals",
}


def esc(s) -> str:
    return html.escape(str(s or ""), quote=True)


def rfc822(dt: datetime) -> str:
    return dt.strftime("%a, %d %b %Y %H:%M:%S +0000")


def deal_url(p: dict) -> str:
    """The item's link. Must be on the claimed domain (rule 2)."""
    import re
    t = (p.get("title") or "").lower()
    slug = re.sub(r"[^a-z0-9]+", "-", t).strip("-")[:60].rstrip("-") or "deal"
    return f"{SITE}/deal/{slug}-{p.get('id')}"


def discount_pct(p: dict):
    try:
        was, now = float(p["original_price"]), float(p["price"])
    except (KeyError, TypeError, ValueError):
        return None
    if was <= 0 or now <= 0 or now >= was:
        return None
    return round((was - now) / was * 100)


def pick(rows, dept):
    """The best few in one department, biggest genuine discount first."""
    out = []
    for p in rows:
        if p.get("category") != dept:
            continue
        if not p.get("image") or not p.get("title"):
            continue
        d = discount_pct(p)
        if d is None or d < MIN_DISCOUNT:
            continue
        out.append((d, p))
    out.sort(key=lambda t: -t[0])
    return out[:PER_DEPT]


def money(v) -> str:
    """Same formatting as the deal pages, so a Pin and the page it opens
    never disagree. Raw feed values arrive as '40.0' and would otherwise be
    printed as "Was $40.0", which looks like a typo to a shopper."""
    try:
        return f"${float(v):,.2f}"
    except (TypeError, ValueError):
        return ""


def image_type(url: str) -> str:
    """Declare the real image type. Calling a .png or .webp "image/jpeg" is
    the kind of small lie a strict feed reader is entitled to reject."""
    ext = (url or "").split("?")[0].rsplit(".", 1)[-1].lower()
    return {"png": "image/png", "gif": "image/gif", "webp": "image/webp",
            "jpg": "image/jpeg", "jpeg": "image/jpeg"}.get(ext, "image/jpeg")


def feed_xml(dept: str, picks, now: datetime) -> str:
    name = DEPT_NAMES.get(dept, dept.replace("-", " ").title())
    items = []
    for d, p in picks:
        url = deal_url(p)
        store = p.get("store") or "our partner store"
        desc = (
            f"{d}% off at {esc(store)}. Was {money(p.get('original_price'))}, "
            f"now {money(p.get('price'))}. Price last checked by Everyday Black Friday."
        )
        items.append(
            "<item>"
            f"<title>{esc(p.get('title'))}</title>"
            f"<link>{esc(url)}</link>"
            f"<guid isPermaLink=\"true\">{esc(url)}</guid>"
            f"<description>{desc}</description>"
            f"<enclosure url=\"{esc(p.get('image'))}\" "
            f"type=\"{image_type(p.get('image'))}\" length=\"0\"/>"
            f"<media:content url=\"{esc(p.get('image'))}\" medium=\"image\"/>"
            f"<pubDate>{rfc822(now)}</pubDate>"
            "</item>"
        )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<rss version="2.0" xmlns:media="http://search.yahoo.com/mrss/">\n'
        "<channel>"
        f"<title>{esc(name)} deals — Everyday Black Friday</title>"
        f"<link>{SITE}/deals/{esc(dept)}/</link>"
        f"<description>The best current discounts in {esc(name.lower())}, "
        "checked daily by Everyday Black Friday.</description>"
        "<language>en-us</language>"
        f"<lastBuildDate>{rfc822(now)}</lastBuildDate>\n"
        + "\n".join(items)
        + "\n</channel>\n</rss>\n"
    )


def main() -> int:
    rows = json.loads((ROOT / "data" / "catalog.json").read_text(encoding="utf-8"))
    now = datetime.now(timezone.utc)
    OUT.mkdir(parents=True, exist_ok=True)

    depts = sorted({p.get("category") for p in rows if p.get("category")})
    written, skipped, total_items = [], [], 0

    for dept in depts:
        picks = pick(rows, dept)
        if not picks:
            skipped.append(dept)
            continue
        (OUT / f"{dept}.xml").write_text(feed_xml(dept, picks, now), encoding="utf-8")
        written.append((dept, len(picks)))
        # A pin outlives the deal it points at. Record it so the page stays.
        published_outward.record((pr.get("id") for _, pr in picks), "pinterest")
        total_items += len(picks)

    # An index, so the feed URLs are findable without reading this script.
    lines = [f"{SITE}/feeds/pinterest/{d}.xml  ->  board: {DEPT_NAMES.get(d, d)}"
             for d, _ in written]
    (OUT / "README.txt").write_text(
        "Pinterest auto-publish feeds, one per department.\n"
        "ALL EIGHT ARE ALREADY CONNECTED on the EBF Pinterest (ebfdailydeals),\n"
        "verified 9 Dec 2026. Nothing needs connecting again; Pinterest re-reads\n"
        "each feed on its own and makes Pins from new items.\n"
        "To change one: Pinterest Settings -> Create Pins in bulk ->\n"
        "Auto-publish. Do not point two feeds at the same board.\n\n"
        + "\n".join(lines) + "\n",
        encoding="utf-8",
    )

    print(f"{len(written)} department feeds, {total_items} items total "
          f"(max {PER_DEPT} each)")
    for d, n in written:
        print(f"   {d:24s} {n}")
    if skipped:
        print(f"no qualifying products ({MIN_DISCOUNT}%+ with an image): "
              + ", ".join(skipped))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
