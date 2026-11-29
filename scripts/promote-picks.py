#!/usr/bin/env python3
"""Turn the pick inbox into data/ebay-picks.json. Runs unattended.

THE PIPELINE THIS COMPLETES

  1. somebody clicks the EBF collect bookmark on an eBay search page
  2. every listing on that page posts into the pick inbox (Supabase)
  3. THIS SCRIPT reads the inbox, throws out the junk, ranks what is left,
     and writes the winners into data/ebay-picks.json
  4. build-department-hubs.py puts them on the department pages

Steps 2 to 4 need nobody. Step 1 is a click, because eBay has no API for us
-- the developer account was rejected -- and eBay blocks server requests, so
a human-held browser is the only honest way in.

WHY THIS IS A PROJECTION, NOT AN APPEND

Every run rebuilds each category's picks from the whole inbox rather than
adding to what is already there. That is deliberate: eBay listings end, and
a file that only ever grows fills up with dead links. Rebuilding means a
listing that has gone quiet simply stops being chosen, and the file is
self-healing. It also means this script is safe to run as often as you like.

NO CREDENTIALS

It reads a view, pick_inbox_export, with the site's own publishable key --
the one that already ships in the website's JavaScript. The view exposes
only columns that are about to be published anyway. The inbox table itself
stays closed. That is what lets this run in GitHub Actions with no secret
for somebody to add by hand.
"""
import json
import pathlib
import re
import sys
import urllib.error
import urllib.request
from datetime import date
from urllib.parse import parse_qsl, urlsplit

ROOT = pathlib.Path(__file__).resolve().parent.parent
CATS = ROOT / "data" / "ebay-categories.json"
OUT = ROOT / "data" / "ebay-picks.json"

SUPABASE = "https://ncdmhmgkurfphdrjvhin.supabase.co"
# Public by design: this key is in the site's own JavaScript. It can read the
# export view and nothing else.
PUBLISHABLE = "sb_publishable_JlZwPcWeKy6vgN8LH8jSFw_zXZUx_2j"

# A department page shows 48 cards. Keeping a bit more than that means a few
# listings can end between runs without the page thinning out, while still
# being a shortlist rather than a dump.
PER_CATEGORY = 60

TRACK_KEYS = ("mkcid", "mkrid", "siteid", "campid", "customid", "toolid", "mkevt")

# ---------------------------------------------------------------------------
# What gets thrown out.
#
# These patterns are the difference between a curated page and a dump. Every
# one of them is something that actually turned up in the first 5,600
# candidates, not a hypothetical.
# ---------------------------------------------------------------------------

# Third-party kit that borrows a brand name it does not carry. "Cordless
# Impact Wrench for Dewalt 20V Battery" is not a DeWalt tool, and a shopper
# who thinks it is will be disappointed by us, not by the seller.
BORROWED_BRAND = re.compile(
    r"\b(?:for|fits|fit|compatible\s+with|replacement\s+for|suits)\s+"
    r"(?:dewalt|milwaukee|makita|ryobi|bosch|black\s*\+?\s*decker|craftsman|"
    r"ridgid|hart|kobalt|porter[- ]cable|metabo|hilti|skil|dyson|shark|"
    r"kitchenaid|cuisinart|ninja|keurig|nespresso|iphone|samsung|apple)\b",
    re.I,
)

# Not a single buyable product.
NOT_ONE_PRODUCT = re.compile(
    r"\b(?:lot\s+of|job\s*lot|wholesale|bulk\s+lot|mystery|random\s+(?:colou?r|pick)|"
    r"you\s+choose|pick\s+your|assorted\s+lot|grab\s+bag|empty\s+box|"
    r"box\s+only|manual\s+only|instructions\s+only|for\s+parts|"
    r"not\s+working|as[- ]is|read\s+description)\b",
    re.I,
)

# Things we do not sell, per the store's own standards.
AGAINST_STANDARDS = re.compile(
    r"\b(?:vape|vaping|e[- ]?cig|cigarette|tobacco|hookah|shisha|bong|"
    r"knife|knives|dagger|machete|sword|katana|gun|rifle|pistol|ammo|"
    r"ammunition|holster|taser|pepper\s+spray|lingerie|thong|bikini|"
    r"fetish|adult\s+toy)\b",
    re.I,
)

# A nudge in the ranking, never a requirement: plenty of good listings in
# crafts or food carry no brand at all.
KNOWN_BRANDS = re.compile(
    r"\b(?:milwaukee|dewalt|makita|ryobi|bosch|craftsman|ridgid|kobalt|metabo|"
    r"nike|adidas|new\s+balance|asics|brooks|skechers|reebok|puma|converse|"
    r"vans|timberland|clarks|merrell|hoka|saucony|crocs|dr\.?\s*martens|"
    r"kitchenaid|cuisinart|ninja|instant\s+pot|breville|hamilton\s+beach|"
    r"keurig|vitamix|oster|whirlpool|frigidaire|nespresso|shark|dyson|"
    r"anker|ecoflow|jackery|bluetti|goal\s+zero|"
    r"lego|hasbro|mattel|fisher[- ]price|melissa\s*&?\s*doug|"
    r"samsonite|away|tumi|osprey|jansport|north\s+face|patagonia|columbia|"
    r"apple|samsung|sony|lg|dell|hp|lenovo|asus|acer|logitech|razer|"
    r"nintendo|playstation|xbox|"
    r"seiko|citizen|casio|fossil|timex|"
    r"graco|chicco|britax|uppababy|evenflo|"
    r"yamaha|fender|gibson|roland|shure|audio[- ]technica|sennheiser|jbl)\b",
    re.I,
)


def fingerprint(title: str) -> str:
    """Collapse near-duplicates. Two sellers listing the same drill with
    slightly different wording are one deal to a reader, and showing both
    wastes a card."""
    t = re.sub(r"\([^)]*\)", " ", title.lower())
    t = re.sub(r"\b\d+(\.\d+)?\s*(oz|ml|l|g|kg|lb|lbs|pack|pcs?|ct|count|"
               r"piece|inch|in|ft|mm|cm|v|volt|ah|nm|rpm)\b", " ", t)
    t = re.sub(r"[^a-z0-9]+", " ", t).strip()
    return " ".join(t.split()[:6])


def money(price: str):
    try:
        return float(re.sub(r"[^0-9.]", "", price or ""))
    except ValueError:
        return None


def tracking() -> str:
    """The EPN parameters, taken off links EPN itself generated. Never typed
    from memory: a wrong campid is a link that earns nothing, and it would
    look fine."""
    rows = json.loads(CATS.read_text(encoding="utf-8"))
    for row in rows:
        q = dict(parse_qsl(urlsplit(row.get("url", "")).query, keep_blank_values=True))
        if q.get("campid"):
            return "&".join(f"{k}={q.get(k, '')}" for k in TRACK_KEYS)
    sys.exit("No campid in ebay-categories.json -- refusing to write links "
             "that would earn nothing.")


def fetch_inbox() -> list:
    """Read the export view, in pages. PostgREST caps a response at 1,000
    rows, so a plain select silently returns part of the inbox -- the same
    trap that made alerts-sweep think half the catalogue was brand new."""
    rows, page = [], 1000
    for start in range(0, 100_000, page):
        url = (f"{SUPABASE}/rest/v1/pick_inbox_export"
               f"?source=eq.ebay"
               f"&select=category,item_id,title,price,image_id,units_sold,discount_shown"
               f"&order=category.asc,item_id.asc")
        req = urllib.request.Request(url, headers={
            "apikey": PUBLISHABLE,
            "Authorization": f"Bearer {PUBLISHABLE}",
            "Range-Unit": "items",
            "Range": f"{start}-{start + page - 1}",
        })
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                batch = json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            sys.exit(f"inbox read failed: {e.code} {e.read()[:300]!r}")
        rows.extend(batch)
        if len(batch) < page:
            break
    return rows


def rank_key(row):
    title = row.get("title") or ""
    return (
        0 if row.get("discount_shown") else 1,
        -(row.get("units_sold") or 0),
        0 if KNOWN_BRANDS.search(title) else 1,
        -(money(row.get("price")) or 0),
    )


def choose(rows: list) -> dict:
    by_cat: dict[str, list] = {}
    dropped = {"borrowed_brand": 0, "not_one_product": 0,
               "against_standards": 0, "short_title": 0, "duplicate": 0,
               "no_price": 0}

    for r in rows:
        title = (r.get("title") or "").strip()
        if len(title) < 15:
            dropped["short_title"] += 1; continue
        if not money(r.get("price")):
            dropped["no_price"] += 1; continue
        if BORROWED_BRAND.search(title):
            dropped["borrowed_brand"] += 1; continue
        if NOT_ONE_PRODUCT.search(title):
            dropped["not_one_product"] += 1; continue
        if AGAINST_STANDARDS.search(title):
            dropped["against_standards"] += 1; continue
        by_cat.setdefault(r["category"], []).append(r)

    chosen = {}
    for cat, items in by_cat.items():
        items.sort(key=rank_key)
        seen, keep = set(), []
        for it in items:
            fp = fingerprint(it["title"])
            if fp and fp in seen:
                dropped["duplicate"] += 1
                continue
            seen.add(fp)
            keep.append(it)
            if len(keep) >= PER_CATEGORY:
                break
        chosen[cat] = keep
    return chosen, dropped


def main() -> int:
    track = tracking()
    rows = fetch_inbox()
    if not rows:
        print("inbox is empty -- nothing to promote, nothing written.")
        return 0

    chosen, dropped = choose(rows)
    today = date.today().isoformat()

    picks = []
    for cat in sorted(chosen):
        for it in chosen[cat]:
            if not (it.get("image_id") and it.get("item_id")):
                continue
            picks.append({
                "id": it["item_id"],
                "title": it["title"],
                "price": it["price"],
                "img": f"https://i.ebayimg.com/images/g/{it['image_id']}/s-l500.jpg",
                "category": cat,
                "url": f"https://www.ebay.com/itm/{it['item_id']}?{track}",
                "checked": today,
            })

    if len(picks) < 20:
        sys.exit(f"only {len(picks)} picks survived filtering -- refusing to "
                 "overwrite ebay-picks.json with that. Something is wrong "
                 "with the inbox or the filters.")

    OUT.write_text(json.dumps(picks, indent=1, ensure_ascii=False) + "\n",
                   encoding="utf-8")

    print(f"inbox: {len(rows)} candidates")
    print("dropped: " + ", ".join(f"{k} {v}" for k, v in dropped.items() if v))
    print(f"wrote {len(picks)} picks across {len(chosen)} departments\n")
    for cat in sorted(chosen):
        n = sum(1 for p in picks if p["category"] == cat)
        print(f"  {cat:<18} {n:>3}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
