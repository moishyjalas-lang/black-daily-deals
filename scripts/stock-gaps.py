#!/usr/bin/env python3
"""What we don't sell: the shopping list of programs to go after.

WHERE THIS COMES FROM
The type dictionary knows 255 kinds of product. The catalogue stocks 106 of
them. The other 149 are not a failure of the classifier -- they are things a
shopper can search for and we cannot answer. That list is the affiliate-target
list, and it writes itself from the data rather than from anyone's opinion.

A gap matters more when:
  * the department around it is already stocked, so the hole is visible -- a
    pets department with no dog beds looks broken in a way an empty department
    does not;
  * a gift-plan occasion needs it (the baby, wedding and college templates from
    the 3 Dec research);
  * it is a thing people search by name -- crib, blender, dog bed.

WHAT THIS FILE MAY CONTAIN
Our own stock only. The advertiser queue lives in the Project, deliberately:
it used to sit at /claude/cj-apply-queue.json on the live site, which meant the
networks we were applying to could read our queue. Nothing about who we are
applying to goes in here.

OUTPUT: data/stock-gaps.json  (safe to publish -- data/type-index.json already
publishes have:0 for every type, so the search box can say "we do not carry
this" honestly)

Run:  python3 scripts/stock-gaps.py
"""
from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import product_types as pt  # noqa: E402
from safe_write import write_json_stable  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

# Types the 3 Dec research's occasion templates call for. A gap here blocks a
# whole section of a gift plan, which is worse than a gap nobody is looking for.
OCCASION_TYPES = {
    "new-baby": ["crib", "bassinet", "crib-mattress", "crib-sheet", "changing-table",
                 "changing-pad", "baby-monitor", "glider-chair", "stroller",
                 "travel-system", "infant-car-seat", "child-car-seat", "baby-carrier",
                 "diaper-bag", "high-chair", "bottle-warmer", "baby-bottle",
                 "breast-pump", "nursing-pillow", "baby-bath-tub", "diapers",
                 "baby-wipes", "baby-clothes", "baby-play-gym", "teether", "pacifier"],
    "wedding-new-home": ["cookware-set", "skillet", "saucepan", "dutch-oven", "bakeware",
                         "knife-set", "chef-knife", "cutting-board", "mixing-bowls",
                         "blender", "stand-mixer", "hand-mixer", "food-processor",
                         "air-fryer", "coffee-maker", "espresso-machine", "electric-kettle",
                         "toaster", "slow-cooker", "dinnerware-set", "flatware-set",
                         "wine-glasses", "drinking-glasses", "mug", "serving-platter",
                         "food-storage", "sheet-set", "comforter", "pillow",
                         "throw-pillow", "throw-blanket", "bath-towels", "shower-curtain",
                         "bath-mat", "area-rug", "curtains", "table-lamp", "wall-art",
                         "picture-frame", "mirror", "vase", "candle", "vacuum",
                         "grill", "patio-furniture", "tool-set", "luggage"],
    "college-move-in": ["sheet-set", "comforter", "pillow", "mattress-topper",
                        "mini-fridge", "microwave", "toaster", "electric-kettle",
                        "coffee-maker", "water-bottle", "mug", "desk", "office-chair",
                        "table-lamp", "backpack", "notebook-paper", "laptop",
                        "headphones", "earbuds", "surge-protector", "storage-bins",
                        "hangers", "laundry-hamper", "laundry-detergent", "bath-towels",
                        "shampoo", "first-aid-kit", "fan"],
    "new-pet": ["dog-food", "cat-food", "pet-treats", "flea-tick", "dewormer",
                "pet-supplement", "dog-bed", "cat-bed", "dog-crate", "pet-carrier",
                "cat-tree", "scratching-post", "litter-box", "cat-litter", "dog-toy",
                "cat-toy", "pet-shampoo", "pet-grooming-brush", "pet-clippers",
                "pet-nail-clippers", "dog-leash", "dog-collar", "dog-harness",
                "pet-bowl", "poop-bags", "puppy-pads", "pet-gate"],
    "birthday": ["headphones", "earbuds", "bluetooth-speaker", "smartwatch", "tablet",
                 "perfume", "lipstick", "makeup-brush", "lego-set", "puzzle",
                 "board-game", "action-figure", "plush-toy", "doll", "book",
                 "necklace", "bracelet", "earrings", "wristwatch", "dumbbells",
                 "yoga-mat", "bicycle"],
}


def stocked():
    """type -> how many products we actually carry, confidently typed."""
    seen, counts = set(), Counter()
    for name in ("catalog.json", "products.json", "rakuten-products.json",
                 "ebay-picks.json"):
        f = DATA / name
        if not f.exists():
            continue
        try:
            items = json.loads(f.read_text())
        except Exception:
            continue
        if not isinstance(items, list):
            continue
        for it in items:
            if not isinstance(it, dict) or it.get("ptype_status") != "ok":
                continue
            title = (it.get("title") or "").strip().lower()[:70]
            if not title or title in seen:
                continue
            seen.add(title)
            counts[it["ptype"]] += 1
    return counts


def main() -> int:
    have = stocked()
    needed_by = defaultdict(list)
    for occ, types in OCCASION_TYPES.items():
        for t in types:
            needed_by[t].append(occ)

    dept_stock = Counter()
    for slug, n in have.items():
        for dept in pt.TYPES[slug]["depts"][:1]:
            dept_stock[dept] += n

    gaps = []
    for slug, spec in pt.TYPES.items():
        if have.get(slug):
            continue
        dept = (spec["depts"] or ["other"])[0]
        occ = needed_by.get(slug, [])
        gaps.append({
            "type": slug,
            "name": spec["name"],
            "department": dept,
            "department_products": dept_stock.get(dept, 0),
            "blocks_occasions": occ,
            # a hole inside a stocked department is the visible kind
            "visible_hole": dept_stock.get(dept, 0) >= 50,
        })

    gaps.sort(key=lambda g: (-len(g["blocks_occasions"]),
                             -g["department_products"], g["name"]))

    # write_json_stable: this is rebuilt on every run and the only thing
    # that changed between most runs was its timestamp, which made it a
    # rebase conflict waiting for two jobs to overlap. See the note in
    # scripts/safe_write.py -- that is what killed the Rakuten run on
    # 22 Dec, on a field nothing reads.
    write_json_stable(DATA / "stock-gaps.json", {
        "note": "Kinds of product the type dictionary knows and the catalogue "
                "does not stock. Our own stock only -- no advertiser or "
                "application information belongs in this file.",
        "updated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "types_known": len(pt.TYPES),
        "types_stocked": len(have),
        "gaps": len(gaps),
        "missing": gaps,
    })

    print(f"{len(pt.TYPES)} types known, {len(have)} stocked, {len(gaps)} missing\n")
    print("gaps that block a gift-plan occasion, worst first:")
    for g in gaps[:22]:
        occ = ", ".join(g["blocks_occasions"]) or "-"
        flag = "VISIBLE" if g["visible_hole"] else "       "
        print(f"  {flag}  {g['name']:28} {g['department']:16} {occ}")
    print("\nhow many missing types per occasion:")
    for occ, types in sorted(OCCASION_TYPES.items()):
        miss = [t for t in types if not have.get(t)]
        print(f"  {occ:18} {len(miss):3} of {len(types):3} missing")
    print("\ndepartments by stocked products (where the holes show most):")
    for dept, n in dept_stock.most_common(12):
        holes = sum(1 for g in gaps if g["department"] == dept)
        print(f"  {n:5} products  {holes:3} missing types  {dept}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
