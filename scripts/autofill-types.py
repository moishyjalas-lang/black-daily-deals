#!/usr/bin/env python3
"""Give every shelf a product type, so nothing Amazon sends gets dropped.

WHY THIS EXISTS
---------------
MJ, 25 Dec: "Every subcategory doesn't have items from the zip I gave you has
to be filled. Automatic. So when I give you more subcategories, you also fill."

The chain that fills a shelf is: search Amazon for the shelf's name -> classify
each product into a product type -> match the type to a shelf. The middle step
was the bottleneck and it was invisible. data/product-types.json knew 264
things. It had no type for a hammer, pliers, a hex key, a sander or a nailer,
and "grinder" meant only a coffee grinder. So the collector went and fetched
claw hammers -- it does search the shelf name -- the hammers came back, matched
no type we knew, and were dropped on the floor. tools/claw-hammers sat at ZERO
while Amazon had plenty.

That is the same failure as the pets one on 24 Dec, and MJ called that one
right too: "Amazon doesn't have shampoo, nail clippers? I don't believe you."
He was right then and right now. Both times the stock existed and our own
sorter threw it away.

WHAT THIS DOES
--------------
For every shelf that has no product type able to serve it, it writes one,
derived from the shelf's own name. "Claw Hammers" in tools becomes the type
claw-hammer, phrases "claw hammer" and "claw hammers", department tools.

That makes the fill automatic in the sense MJ asked for: he adds a
subcategory, this runs in the nightly rebuild, the type appears, the collector
searches it, and the shelf fills. Nobody has to notice the gap first.

WHAT IT WILL NOT DO
-------------------
It never touches a type that already exists, so every hand-written type, with
its negative phrases and its careful wording, is left exactly as it is. It
only adds, and only where there is nothing.
"""

import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
TYPES = ROOT / "data" / "product-types.json"
TREE = ROOT / "data" / "category-tree.json"

# A product type has to name an OBJECT, not a section of the shop. The first
# version of this script generated 606 types and most were junk: "phone",
# "audio", "computer", "display printing". A type whose phrase is "phone"
# matches phone cases, phone chargers and phone mounts, so one bad type
# poisons several shelves at once. Worse than the gap it was closing.
#
# Two rules keep that from happening, and both err towards doing nothing:
#
#   1. The name must be at least two words. "Claw Hammers" names a thing;
#      "Audio" names an aisle. Single words are left to hand-written types.
#   2. No word in the name may be one of the aisle words below.
#
# Anything rejected here is not lost -- it just needs a human-written type,
# which is the right answer for a shelf whose name is a department.
VAGUE = {
    "accessories", "accessory", "other", "more", "essentials", "supplies",
    "gear", "deals", "shop", "sale", "new", "all", "misc", "miscellaneous",
    "featured", "top", "picks", "best", "sellers", "gifts", "kits", "sets",
    "parts", "care", "home", "basics", "extras", "brands", "audio", "video",
    "electronics", "computers", "computer", "phone", "phones", "smart",
    "storage", "networking", "printing", "display", "power", "solar",
    "theater", "wearable", "wearables", "ride", "rides", "service",
    "services", "supply", "goods", "products", "items", "collection",
    "department", "shopping", "online", "store",
}


def slugify(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def singular(word):
    """Crude but safe: only the endings that are unambiguous in English."""
    if word.endswith("ies") and len(word) > 4:
        return word[:-3] + "y"
    if word.endswith(("ches", "shes", "sses", "xes", "zes")):
        return word[:-2]
    if word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-1]
    return word


def phrases_for(name):
    """The singular and plural of the shelf's name, and nothing invented."""
    plain = name.replace("&", " ").replace("/", " ")
    plain = re.sub(r"\s+", " ", plain).strip().lower()
    if not plain:
        return []
    words = plain.split()
    sing = " ".join(singular(w) for w in words)
    out = [sing]
    if plain != sing:
        out.append(plain)
    return out


def main():
    try:
        doc = json.loads(TYPES.read_text(encoding="utf-8"))
        tree = json.loads(TREE.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        sys.exit("autofill-types: %s" % e)

    types = doc["types"]
    before = len(types)

    # Every phrase we can already recognise, so we never shadow a real type.
    known = set()
    for spec in types.values():
        for p in spec.get("phrases", []):
            known.add(p.lower().strip())

    added, skipped_vague, already = [], [], []
    for dept in tree.get("departments", []):
        dslug = dept.get("slug")
        for sub in dept.get("subcategories", []):
            name = (sub.get("name") or "").strip()
            if not name:
                continue
            # Hyphens count as spaces. "Tip-Ups" and "Air-Dried" passed the
            # two-word test as single words and became types with a one-word
            # phrase, which is exactly what that test exists to stop. They
            # happened to be harmless (0, 0 and 7 products), but the next one
            # might not be.
            words = re.sub(r"[^a-z0-9]+", " ", name.lower()).split()
            if (len(words) < 2
                    or any(w in VAGUE for w in words)
                    or name.lower() in VAGUE):
                skipped_vague.append("%s/%s" % (dslug, sub.get("slug")))
                continue

            ph = phrases_for(name)
            if not ph:
                continue
            if any(p in known for p in ph):
                already.append(name)
                continue

            slug = slugify(ph[0])
            if not slug or slug in types:
                already.append(name)
                continue

            types[slug] = {
                "name": ph[0][:1].upper() + ph[0][1:],
                "phrases": ph,
                "depts": [dslug] if dslug else [],
                "neg": [],
                "auto": True,          # written by this script, not by hand
            }
            for p in ph:
                known.add(p)
            added.append((slug, dslug, ph[0]))

    doc["types"] = dict(sorted(types.items()))
    TYPES.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n",
                     encoding="utf-8")

    print("product types: %d -> %d" % (before, len(doc["types"])))
    print("  added            %d" % len(added))
    print("  already covered  %d" % len(already))
    print("  too vague to use %d" % len(skipped_vague))
    if added:
        print("\n  a few of the new ones:")
        for slug, dslug, ph in added[:12]:
            print("    %-28s %-14s \"%s\"" % (slug, dslug or "-", ph))
    return 0


if __name__ == "__main__":
    sys.exit(main())
