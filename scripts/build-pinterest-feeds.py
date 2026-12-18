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
import urllib.error
import urllib.request
import published_outward
from datetime import datetime, timezone

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "feeds" / "pinterest"
SITE = "https://www.blackfridaydealseveryday.com"

PER_DEPT = 5          # see rule 3 above before touching this
MIN_DISCOUNT = 10     # percent; below this it is not worth a Pin

# At most this many items from any one store in a single feed. On 16 Dec 2026
# every one of the five electronics Pins was Rexing, because Rexing happened to
# have the deepest discounts -- so the board read as a Rexing catalogue rather
# than a deals board. Electronics alone carries five stores, so the variety was
# there and the sort was simply hiding it. This is the "better-chosen 5" the
# header asks for, and it changes WHICH five, never HOW MANY.
MAX_PER_STORE = 2

# Pinterest shows roughly this much of a title before truncating it in a grid.
TITLE_CHARS = 60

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

    # Drop products that would make the same Pin twice. The catalogue carries
    # genuine duplicates -- two "Verb T-Shirt" rows on 16 Dec 2026 shared a
    # title, a price AND an image URL, differing only in id. Pinning both puts
    # two identical pictures with identical text on one board, which is the
    # exact shape Pinterest's spam detection looks for. Same picture and same
    # words means it is one deal, so it gets one Pin.
    deduped, seen_key = [], set()
    for d, p in out:
        key = ((p.get("title") or "").strip().lower(),
               (p.get("image") or "").split("?")[0])
        if key in seen_key:
            continue
        seen_key.add(key)
        deduped.append((d, p))
    out = deduped

    # Spread the picks across stores. Deepest discount still wins, but once a
    # store has MAX_PER_STORE items in this feed the next one waits. If that
    # leaves the feed short, the held-back items fill it in discount order --
    # so this never returns fewer items than before, only a better mix.
    # A product whose picture does not load must never reach a feed. Pinterest
    # rejects the WHOLE feed over one dead image, so a single bad row silently
    # costs a board its Pins. Checked here, at the moment a product is about to
    # be taken, so at most a handful of requests are made per department
    # instead of one for every candidate in the catalogue.
    chosen, held, per_store = [], [], {}
    for d, p in out:
        store = (p.get("store") or "").strip().lower()
        if per_store.get(store, 0) >= MAX_PER_STORE:
            held.append((d, p))
            continue
        if image_live(p.get("image")) is False:
            continue
        per_store[store] = per_store.get(store, 0) + 1
        chosen.append((d, p))
        if len(chosen) == PER_DEPT:
            return chosen
    for d, p in held:
        if len(chosen) == PER_DEPT:
            break
        if image_live(p.get("image")) is False:
            continue
        chosen.append((d, p))
    return chosen[:PER_DEPT]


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


# Image URLs that are known to be dead, matched before any network call.
#
# 18 Dec 2026: every Pinterest feed error we have had reads "Pinterest can't
# find images in your feed", and every feed named in those emails contained at
# least one image that does not load. Testing all 56 images across the 15 live
# feeds found 31 dead, and 30 of those 31 were Geekbuying products whose image
# URL is a Google-signed `lh3.googleusercontent.com/docsubipk/...` link. Those
# links expire. All 269 Geekbuying rows in the catalogue carry one, so every
# one of them is a dead picture waiting to poison a feed.
#
# The site itself already hides a product whose image fails to load. The feed
# did not, because `pick()` only ever checked that the image FIELD was
# non-empty -- never that the image was actually there.
DEAD_IMAGE_MARKERS = ("lh3.googleusercontent.com/docsubipk/",)

_image_checked: dict = {}


def image_live(url: str):
    """True if the image loads, False if it definitely does not, None if we
    could not tell.

    None means keep the product: a flaky build machine must not be able to
    empty every feed. A definite 404 or a known-dead URL means drop it.
    """
    if not url:
        return False
    if any(m in url for m in DEAD_IMAGE_MARKERS):
        return False
    if url in _image_checked:
        return _image_checked[url]

    # A one-byte GET, not HEAD. Some CDNs refuse HEAD outright:
    # img.gkbcdn.com answers HEAD with 403 and GET with 206 image/jpeg for the
    # identical URL. With HEAD this function called 244 of Geekbuying's 262
    # live images dead, and because an HTTPError counted as a definite no, it
    # would have dropped every one of them from the feeds. Found 18 Dec while
    # recovering those same images.
    req = urllib.request.Request(url, method="GET", headers={
        # Some CDNs refuse an unidentified client; ask as a normal browser
        # would, which is also how Pinterest's crawler will arrive.
        "User-Agent": "Mozilla/5.0 (compatible; EverydayBlackFriday/1.0)",
        "Accept": "image/*,*/*;q=0.8",
        # Only the first byte: enough to learn the status and content type
        # without pulling thousands of full-size photographs every night.
        "Range": "bytes=0-0",
    })
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            ctype = (r.headers.get("Content-Type") or "").lower()
            ok = 200 <= r.status < 300 and (
                ctype.startswith("image/") or not ctype)
    except urllib.error.HTTPError:
        ok = False          # the host answered and said no
    except Exception:
        ok = None           # timeout, DNS, TLS: unknown, so keep it
    _image_checked[url] = ok
    return ok


def pin_title(p: dict, d: int) -> str:
    """A title a human would actually search for.

    Until 16 Dec 2026 this was the raw catalogue title, which reads like a
    stock-keeping code:

        Rexing A1 Two Way Action Camera Front & Back 1080p@30fps with Wi-Fi Connect

    Nobody types that into Pinterest, and Pinterest is a search engine before
    it is a feed. The catalogue already carries `ptype_name` -- a plain English
    product type such as "Trail camera" or "Projector" -- on about three in
    five products, so lead with that and state the saving, which is the part a
    shopper responds to:

        Trail camera - 67% off | Rexing USA

    The full original title moves into the description, where its keywords are
    still indexed and nothing is lost.
    """
    kind = (p.get("ptype_name") or "").strip()
    brand = (p.get("brand") or "").strip()
    if not kind:
        # No product type known: fall back to the real title, trimmed at a
        # word boundary rather than mid-word.
        t = (p.get("title") or "").strip()
        if len(t) > TITLE_CHARS:
            cut = t[:TITLE_CHARS]
            space = cut.rfind(" ")
            t = (cut[:space] if space > 0 else cut).rstrip(" ,;:-")
        return f"{t} - {d}% off" if t else f"{d}% off"
    out = f"{kind} - {d}% off"
    # Add the brand only when it is not already implied by the type, so the
    # five Pins on a board do not all read identically.
    if brand and brand.lower() not in kind.lower():
        out = f"{out} | {brand}"
    return out


def pin_description(p: dict, d: int) -> str:
    """The full product name first, then the deal facts.

    The title is now short, so this is where the long-tail keywords live. The
    price history line stays exactly as it was: a Pin and the page it opens
    must never disagree.
    """
    title = (p.get("title") or "").strip()
    store = p.get("store") or "our partner store"
    bits = []
    if title:
        bits.append(f"{esc(title)}.")
    bits.append(
        f"{d}% off at {esc(store)}. Was {money(p.get('original_price'))}, "
        f"now {money(p.get('price'))}."
    )
    bits.append("Price last checked by Everyday Black Friday.")
    return " ".join(bits)


def titles_for(picks) -> list:
    """One title per pick, guaranteed distinct inside this feed.

    `pin_title` deliberately generalises -- "Live plant - 33% off" -- which is
    what makes it searchable. The cost is collisions: two different plants at
    the same discount from the same brand produce the same line, and a board
    showing the same title twice reads as spam rather than as a deals board.

    Where that happens, fall back to the product's own title for the clashing
    items. Real product titles differ, so this always resolves, and it only
    gives up the generalisation where it was actually causing harm.
    """
    titles = [pin_title(p, d) for d, p in picks]
    seen = {}
    for i, t in enumerate(titles):
        seen.setdefault(t, []).append(i)
    for t, idxs in seen.items():
        if len(idxs) < 2:
            continue
        for i in idxs:
            d, p = picks[i]
            full = (p.get("title") or "").strip()
            if not full:
                continue
            if len(full) > TITLE_CHARS:
                cut = full[:TITLE_CHARS]
                space = cut.rfind(" ")
                full = (cut[:space] if space > 0 else cut).rstrip(" ,;:-")
            titles[i] = f"{full} - {d}% off"
    return titles


def feed_xml(dept: str, picks, now: datetime) -> str:
    name = DEPT_NAMES.get(dept, dept.replace("-", " ").title())
    items = []
    titles = titles_for(picks)
    for n, (d, p) in enumerate(picks):
        url = deal_url(p)
        desc = pin_description(p, d)
        items.append(
            "<item>"
            f"<title>{esc(titles[n])}</title>"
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
    written, skipped, emptied, total_items = [], [], [], 0

    for dept in depts:
        picks = pick(rows, dept)
        if not picks:
            skipped.append(dept)
            # If this department has had a feed before, it must not be left
            # standing with yesterday's contents. Pinterest re-reads the URL
            # on its own schedule, so a stale file keeps serving whatever was
            # wrong with it -- which is how dead images stayed in front of
            # Pinterest's crawler for days. An empty but valid channel keeps
            # the URL alive and gives the crawler nothing to choke on.
            existing = OUT / f"{dept}.xml"
            if existing.exists():
                existing.write_text(feed_xml(dept, [], now), encoding="utf-8")
                emptied.append(dept)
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
        print(f"no qualifying products ({MIN_DISCOUNT}%+ with a LOADING image): "
              + ", ".join(skipped))
    if emptied:
        print("emptied (stale feed replaced with an empty channel): "
              + ", ".join(emptied))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
