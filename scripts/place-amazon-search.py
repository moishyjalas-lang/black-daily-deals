#!/usr/bin/env python3
"""Decide which searched Amazon products are fit for the site, and which shelf.

THE TWO JOBS

1. Reject anything that is not honestly a deal we can show.
2. Put the rest on a shelf the tree already has, deciding from the TITLE.

WHY THE TITLE AND NOT AMAZON'S CATEGORY

Amazon's browse nodes are not a taxonomy. Checked against the live response on
19 Dec: the node "Cleansers" carried 234 products including Bumble and bumble
hair styling cream; "Face" carried Body Butter; "Skin Care" carried body wash.
A product's own title does not lie in that way.

The search that found a product is a strong hint -- something returned by
searching "laptop" in Electronics is usually a laptop -- so the search's shelf
is the starting point. The title then confirms it or moves it. The keyword
"phone charger" was my own choice and it pulled power banks under Phones; the
title is what catches that.

WHAT GETS REJECTED, AND WHY EACH ONE

no was-price      a deals site with no proof of a discount is just a shop.
                  Amazon's own savingBasis or nothing.
no image          every page here hides broken images, so a product with no
                  photograph is an invisible row that still costs page weight.
not buyable now   OUT_OF_STOCK, UNAVAILABLE, AVAILABLE_DATE and LEADTIME mean
                  a shopper clicks through to disappointment.
renewed           171 of the 2,194 are "Renewed" or refurbished. They are
                  legitimate products and Amazon sells them openly, but a
                  deals site that shows a renewed iPhone beside new stock
                  without saying so is the kind of thing MJ has said he will
                  not do. They are held, not deleted, and can be published
                  later as their own clearly-labelled shelf.
no shelf          if the title does not confirm a shelf the tree has, the
                  product is held. A wrong shelf is worse than no shelf.
"""
import json
import os
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from category_tree import TREE                                  # noqa: E402

SRC = ROOT / "data" / "amazon-search.json"
OUT = ROOT / "data" / "amazon-search-placed.json"

BUYABLE = {"IN_STOCK", "IN_STOCK_SCARCE"}
RENEWED = re.compile(r"\brenewed\b|\brefurbish", re.I)

# Title rules that OVERRIDE the shelf the search came from, in order. Each one
# was written after reading the real titles that came back, not from guessing
# what Amazon might return.
OVERRIDES = [
    # Power banks arrived under Phones because "phone charger" was one of my
    # keywords. Power & Solar is where the Anker stock already lives.
    (re.compile(r"power bank|portable charger", re.I),
     ("electronics", "Power & Solar")),
    # A cable or a screen protector is an accessory, whatever it plugs into.
    # A charger is a charger even when its title says "for iPhone". Caught in
    # review: an Anker 45W USB-C charger had landed on the Phones shelf,
    # because the Phones rule matches "iPhone" and the title mentions it. The
    # override has to run before the confirm step, and name the thing the
    # product IS rather than the thing it plugs into.
    (re.compile(r"\bcharger\b|charging (station|dock|pad)|wall plug", re.I),
     ("electronics", "Power & Solar")),
    # The tree's "Phones" shelf was created on 17 Dec for Torras stock and
    # its own product types are phone cases, magsafe cases, phone stands and
    # screen protectors. So a screen protector belongs there, not with the
    # computer accessories -- the tree already answered this question.
    (re.compile(r"screen protector", re.I), ("electronics", "Phones")),
    (re.compile(r"\b(cable|cord|adapter|hub|dock)\b", re.I),
     ("electronics", "Computer Accessories")),
    (re.compile(r"\b(sleeve|stand|mount|bracket|tripod)\b", re.I),
     ("electronics", "Computer Accessories")),
]

# The title must CONFIRM the shelf the search claimed. Unambiguous words only:
# anything that needs a judgement call is left for a human.
CONFIRM = {
    ("electronics", "Computers"): re.compile(
        r"\b(laptop|notebook|chromebook|macbook|desktop|all-in-one|pc\b|"
        r"thinkpad|thinkcentre|workstation)", re.I),
    ("electronics", "Phones"): re.compile(
        r"\b(iphone|galaxy|smartphone|cell phone|moto g|pixel|unlocked)\b|"
        r"phone case", re.I),
    ("electronics", "Audio"): re.compile(
        r"\b(headphone|earbud|earphone|speaker|soundbar|sound bar|"
        r"airpods|headset)\b", re.I),
    ("electronics", "TVs & Home Theater"): re.compile(
        r"\b(tv|television|fire tv|roku|streaming stick|projector)\b", re.I),
    ("electronics", "Displays & Printing"): re.compile(
        r"\b(monitor|display|printer|scanner|ink|toner)\b", re.I),
    ("electronics", "Phones & Wearables"): re.compile(
        r"\b(smartwatch|smart watch|fitness tracker|fitbit|apple watch|"
        r"galaxy watch|band)\b", re.I),
    ("electronics", "Smart Home"): re.compile(
        r"\b(smart plug|doorbell|security camera|smart bulb|smart lock|"
        r"thermostat|alexa|echo)\b", re.I),
    ("electronics", "Storage & Networking"): re.compile(
        r"\b(router|mesh|wifi|hard drive|ssd|flash drive|microsd|sd card|"
        r"nas|switch|extender)\b", re.I),
    ("electronics", "Power & Solar"): re.compile(
        r"\b(power bank|portable charger|power station|solar|generator|"
        r"charger)\b", re.I),
    ("electronics", "Computer Accessories"): re.compile(
        r"\b(cable|cord|adapter|hub|dock|sleeve|stand|mount|keyboard|mouse|"
        r"screen protector|case)\b", re.I),
}


def shelves_in_tree():
    out = set()
    for dept in TREE:
        for sub in dept["subcategories"]:
            out.add((dept["slug"], sub["name"]))
    return out


def decide(rec, valid):
    """(department, shelf, None) or (None, None, why it was held)."""
    title = rec.get("title") or ""

    if not rec.get("original_price"):
        return None, None, "no was-price from Amazon, so no provable discount"
    if not rec.get("image"):
        return None, None, "no image"
    if not rec.get("price"):
        return None, None, "no price"
    if (rec.get("availability") or "") not in BUYABLE:
        return None, None, f"not buyable now ({rec.get('availability')})"
    if RENEWED.search(title):
        return None, None, "renewed or refurbished; needs its own labelled shelf"

    shelf = tuple(rec.get("searchShelf") or ())
    for pattern, dest in OVERRIDES:
        if pattern.search(title):
            shelf = dest
            break

    if shelf not in valid:
        return None, None, f"shelf {shelf!r} is not in the tree"

    confirm = CONFIRM.get(shelf)
    if confirm and not confirm.search(title):
        return None, None, (f"title does not confirm {shelf[1]!r}")

    return shelf[0], shelf[1], None


def main():
    if not SRC.exists():
        print(f"{SRC} does not exist yet. Run fetch-amazon-search.py first.")
        return 0
    data = json.loads(SRC.read_text(encoding="utf-8"))
    items = list((data.get("items") or {}).values())
    if not items:
        print("no items in the search file. Nothing written.")
        return 0

    valid = shelves_in_tree()
    placed, held = [], []
    per_shelf, reasons = {}, {}

    for rec in items:
        dept, shelf, why = decide(rec, valid)
        if why:
            held.append({"asin": rec.get("asin"),
                         "title": (rec.get("title") or "")[:90], "why": why})
            key = why.split("(")[0].strip()
            reasons[key] = reasons.get(key, 0) + 1
            continue
        out = dict(rec)
        out["category"] = dept
        out["subcategory"] = shelf
        out.pop("searchShelf", None)
        placed.append(out)
        k = f"{dept} / {shelf}"
        per_shelf[k] = per_shelf.get(k, 0) + 1

    payload = {
        "note": "Amazon search products judged fit to show, with the shelf "
                "decided from the title. NOTHING READS THIS FILE YET.",
        "builtAt": data.get("fetchedAt"),
        "counts": {"read": len(items), "placed": len(placed),
                   "held": len(held), "perShelf": per_shelf,
                   "heldReasons": reasons},
        "items": placed,
        "held": held[:300],
    }
    tmp = OUT.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, indent=1, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    os.replace(tmp, OUT)

    print(f"read {len(items)}, placed {len(placed)}, held {len(held)}")
    for k, n in sorted(per_shelf.items(), key=lambda kv: -kv[1]):
        print(f"  {n:>5}  {k}")
    print("\nheld because:")
    for k, n in sorted(reasons.items(), key=lambda kv: -kv[1]):
        print(f"  {n:>5}  {k}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print(f"[place-amazon-search] unexpected: {type(e).__name__}: {e}")
        sys.exit(0)
