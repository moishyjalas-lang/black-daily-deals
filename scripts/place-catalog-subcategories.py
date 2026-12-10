#!/usr/bin/env python3
"""Put the catalog products that are on no shelf onto the right one.

THE PROBLEM THIS FIXES
613 products sat in a department with no subcategory at all. A department
page shows a shelf only once that shelf holds something, so those products
were reachable only by scrolling the whole department, and 107 of the
tree's 227 shelves looked empty when stock for them was sitting right
there.

WHY STORE IDENTITY IS THE STRONGEST SIGNAL HERE
The big unshelved blocks each come from one single-subject merchant:

    Diecast        179 products   scale model cars, nothing else
    Flowers Fast   134 products   bouquets and floral gifts, nothing else
    Perfumania      32 products   fragrance, nothing else
    GameFly (toys)  70 products   anime statues and figures
    the vet shops   82 products   flea, tick, worming, joint care

Reading "CK One - 1.7 oz." off a title tells you very little. Knowing it
came from Perfumania, which sells fragrance and nothing else, tells you
everything. So the store decides first, and the title only refines it.

THE RULE THIS OBEYS
An empty shelf is honest; a product on the wrong shelf is not. Anything
this script cannot place with confidence keeps no subcategory and stays on
its department page, exactly where it is now. Nothing is guessed.

It also never overwrites a subcategory a product already has, so it is safe
to run again, and running it twice changes nothing.
"""
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from category_tree import TREE                                  # noqa: E402

CATALOG = ROOT / "data" / "catalog.json"

# (department, store-name regex) -> ordered (title regex | None, shelf)
# None as the title regex means "everything this store sells goes here".
BY_STORE = [
    ("collectibles-art", r"^diecast$", [
        (r"figurine|\bfigure\b|\bstatue\b", "Comics & Figures"),
        (None,                             "Models & Kits"),
    ]),
    ("garden", r"^flowers fast$", [
        (None, "Flowers & Plants"),
    ]),
    ("garden", r"^click & grow$", [
        (None, "Gardening"),
    ]),
    ("beauty", r"^perfumania", [
        (None, "Fragrance"),
    ]),
    ("toys", r"^gamefly$", [
        (r"statue|figurine|action figure|banpresto|nendoroid|funko|figma|\bfigure\b",
         "Action Figures & Vehicles"),
    ]),
    # The three vet pharmacies sell parasite control, joint care and
    # prescription medicine. "Pet Health" is the shelf and it was empty.
    ("pets", r"^(budget pet care|canada pet care|best vet care)$", [
        (r"flea|tick|\bworm|dewormer|heartworm|arthritis|joint|antibiotic|vaccin"
         r"|spot.?on|advantage|advocate|bravecto|frontline|nexgard|revolution"
         r"|seresto|milbemax|drontal|panacur|otic|ear drop|eye drop|tablet"
         r"|paste|\bdose|\bmg\b|\bml\b|powder|collar|supplement|wormer",
         "Pet Health"),
    ]),
]


def shelves():
    return {d["slug"]: {s["name"] for s in d.get("subcategories", [])} for d in TREE}


def main():
    dry = "--dry-run" in sys.argv
    items = json.loads(CATALOG.read_text(encoding="utf-8"))
    valid = shelves()
    placed, skipped, bad = 0, 0, []

    for p in items:
        if p.get("subcategory"):
            continue
        dept = p.get("category")
        store = (p.get("store") or "").strip().lower()
        title = (p.get("title") or "").lower()
        if not dept or not store:
            continue

        chosen = None
        for d, store_re, rules in BY_STORE:
            if d != dept or not re.search(store_re, store):
                continue
            for title_re, shelf in rules:
                if title_re is None or re.search(title_re, title):
                    chosen = shelf
                    break
            if chosen:
                break

        if not chosen:
            skipped += 1
            continue
        # A shelf that is not in the tree would make the page refuse the
        # product and the gate refuse the push. Never invent one.
        if chosen not in valid.get(dept, set()):
            bad.append((dept, chosen))
            continue
        if not dry:
            p["subcategory"] = chosen
        placed += 1

    if bad:
        print("REFUSED -- these shelves are not in the tree:")
        for d, c in sorted(set(bad)):
            print(f"   {d} / {c}")
        return 1

    if not dry:
        CATALOG.write_text(json.dumps(items, indent=1, ensure_ascii=False) + "\n",
                           encoding="utf-8")
    print(f"{'would place' if dry else 'placed'} {placed}; "
          f"left alone {skipped} that no rule could name with confidence")
    return 0


if __name__ == "__main__":
    sys.exit(main())
