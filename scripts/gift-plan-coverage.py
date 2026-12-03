#!/usr/bin/env python3
"""Coverage check: for each gift-plan occasion, how many REAL stocked products
(with a real merchant photo, Amazon excluded) do we have per section?

A section with too few items means that plan has a hole a shopper would see.
"""
import json, glob, os, re, sys, collections

POOLS = ["catalog.json", "products.json", "ebay-picks.json", "rakuten-products.json"]
MIN_OK = 8          # below this a section looks thin on screen
MIN_USABLE = 3      # below this the section is effectively empty

def load():
    seen, out = set(), []
    for name in POOLS:
        p = os.path.join("data", name)
        if not os.path.exists(p):
            continue
        try:
            items = json.load(open(p))
        except Exception:
            continue
        if not isinstance(items, list):
            continue
        for it in items:
            if not isinstance(it, dict):
                continue
            store = str(it.get("store") or "")
            if "amazon" in store.lower():
                continue
            img = it.get("image") or it.get("img") or ""
            title = (it.get("title") or it.get("name") or "").strip()
            if not (isinstance(img, str) and img.startswith("http")) or not title:
                continue
            key = title.lower()[:70]
            if key in seen:
                continue
            seen.add(key)
            out.append({
                "title": title,
                "store": store,
                "price": it.get("price"),
                "was": it.get("original_price"),
                "cat": str(it.get("category") or ""),
                "sub": str(it.get("subcategory") or ""),
            })
    return out

# section -> regex of words that would appear in a real product title
S = lambda *w: re.compile("|".join(w), re.I)
OCCASIONS = {
    "New Baby": {
        "Sleep & nursery":  S(r"\bcrib\b", "bassinet", "nursery", "swaddle", "sleep sack", "baby monitor", "changing table"),
        "Feeding":          S("bottle warmer", "breast pump", "high ?chair", "baby bottle", "sippy", "nursing (pillow|bra|cover)"),
        "On the go":        S("stroller", "car seat", "baby carrier", "diaper (bag|backpack)", "\bpram\b", "travel system"),
        "Bath & care":      S("baby (bath|wash|lotion|shampoo|powder|oil)", "\bdiapers?\b", "baby wipes", "infant thermometer"),
        "Clothes":          S("onesie", "baby clothes", "\bromper\b", "booties", "infant (set|outfit|bodysuit)"),
        "Toys & play":      S("\brattle\b", "teether", "play ?mat", "baby toy", "activity gym", "stacking rings"),
    },
    "Wedding & New Home": {
        "Kitchen & cooking":S("cookware", "skillet", "saucepan", "knife set", "cutting board", "mixing bowl", "bakeware", "dutch oven", "\\bpan\\b", "\\bpot\\b"),
        "Small appliances": S("blender", "air fryer", "coffee ?maker", "espresso", "toaster", "mixer", "kettle", "slow cooker", "instant pot", "microwave"),
        "Dining & table":   S("dinnerware", "flatware", "wine ?glass", "tumbler", "serving", "placemat", "\\bmug\\b", "plate set", "silverware"),
        "Bedding & bath":   S("sheet set", "duvet", "comforter", "pillow", "towel", "mattress", "blanket", "shower curtain", "bath mat"),
        "Living & decor":   S("lamp", "rug\\b", "throw", "wall art", "mirror", "vase", "candle", "curtain", "picture frame", "shelf"),
        "Garden & outdoor": S("planter", "garden", "patio", "grill", "outdoor", "plant\\b", "seed", "hose", "lawn"),
        "Tools & fix-it":   S("drill", "tool set", "wrench", "screwdriver", "ladder", "hammer", "tool ?box", "saw\\b"),
        "Cleaning":         S("vacuum", "mop\\b", "cleaner", "detergent", "steam", "air purifier"),
    },
    "Birthday": {
        "Electronics":      S("headphone", "earbud", "speaker", "tablet", "watch\\b", "camera", "monitor", "keyboard", "charger", "console"),
        "Beauty":           S("perfume", "cologne", "fragrance", "serum", "moisturizer", "makeup", "lipstick", "skincare", "shampoo"),
        "Toys & games":      S("\\blego\\b", "puzzle", "board game", "figure", "plush", "\\btoy\\b", "\\bgame\\b", "\\bdoll\\b"),
        "Collectibles":     S("diecast", "die-cast", "collectible", "model car", "statue", "funko", "\\bscale\\b"),
        "Books & media":    S("\\bbook\\b", "vinyl", "\\bdvd\\b", "blu-?ray", "paperback", "\\bnovel\\b"),
        "Jewelry":          S("necklace", "bracelet", "earring", "\\bring\\b", "pendant", "\\bwatch\\b", "jewelry"),
        "Sports & fitness": S("dumbbell", "yoga", "treadmill", "bike\\b", "fitness", "resistance", "golf", "running"),
    },
    "New Pet": {
        "Food & treats":    S("dog food", "cat food", "pet food", "treat", "kibble", "chew"),
        "Health & meds":    S("flea", "tick\\b", "dewormer", "heartworm", "pet (vitamin|supplement)", "joint", "\\bvet\\b"),
        "Beds & crates":    S("dog bed", "cat bed", "pet bed", "dog crate", "\\bkennel\\b", "(pet|dog|cat) carrier", "cat tree", "cat tower"),
        "Toys":             S("dog toy", "cat toy", "pet toy", "chew toy", "catnip", "scratch"),
        "Grooming":         S("pet shampoo", "(pet|dog|cat) grooming", "(pet|dog|cat) (clipper|brush)", "deshed", "nail (trimmer|clipper) .*(pet|dog|cat)"),
        "Leash & collar":   S("leash", "collar", "harness", "\\btag\\b", "muzzle"),
    },
    "College Move-In": {
        "Bedding":          S("sheet set", "comforter", "pillow", "mattress pad", "blanket", "\\btwin xl\\b"),
        "Desk & study":     S("desk", "\\blamp\\b", "notebook", "backpack", "chair\\b", "planner", "\\bpen\\b"),
        "Electronics":      S("laptop", "headphone", "earbud", "monitor", "charger", "speaker", "power strip", "\\bhub\\b"),
        "Kitchen small":    S("mini fridge", "microwave", "kettle", "coffee ?maker", "\\bmug\\b", "water bottle", "tumbler"),
        "Storage":          S("storage", "organizer", "\\bbin\\b", "hanger", "shelf", "hamper", "\\bcaddy\\b"),
        "Personal care":    S("shampoo", "razor", "toothbrush", "deodorant", "towel", "first aid"),
    },
}

def main():
    items = load()
    print(f"Real non-Amazon products with merchant photos: {len(items)}\n")
    verdicts = []
    for occ, sections in OCCASIONS.items():
        rows, thin, empty = [], 0, 0
        for name, rx in sections.items():
            hits = [i for i in items if rx.search(i["title"])]
            rows.append((name, len(hits), hits[:3]))
            if len(hits) < MIN_USABLE:
                empty += 1
            elif len(hits) < MIN_OK:
                thin += 1
        total = sum(r[1] for r in rows)
        verdicts.append((occ, total, empty, thin, len(sections)))
        print("=" * 72)
        print(f"{occ}   total {total} items across {len(sections)} sections")
        print("=" * 72)
        for name, n, samples in sorted(rows, key=lambda r: -r[1]):
            flag = "EMPTY " if n < MIN_USABLE else ("thin  " if n < MIN_OK else "ok    ")
            print(f"  {flag} {name:20} {n:5}")
            if n and n < MIN_OK:
                for s in samples:
                    print(f"           e.g. {s['store'][:18]:18} {s['title'][:46]}")
        print()
    print("=" * 72)
    print("VERDICT — which plans we can actually run today")
    print("=" * 72)
    for occ, total, empty, thin, n in sorted(verdicts, key=lambda v: (v[2], -v[1])):
        state = "READY" if empty == 0 and thin <= 1 else ("PARTIAL" if empty <= 1 else "NOT YET")
        print(f"  {state:8} {occ:22} {total:5} items   empty sections {empty}/{n}, thin {thin}/{n}")

if __name__ == "__main__":
    main()
