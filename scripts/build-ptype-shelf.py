#!/usr/bin/env python3
"""Which shelf does each product type belong on?

THE GAP THIS CLOSES (27 Dec 2026)
=================================

Shoppers complained that the subcategory strip on a department page did not
work: clicking Electronics did not narrow to a shelf, and the discount pins had
to be used first. MJ: "I want that you go to electric, you see all deals. You
click a subcategory, only the deals in that subcategory stay. Then you can
click a pin and it filters out further."

The filter was not broken. There was nothing for it to filter ON.

Measured: ZERO of the 5,368 catalogue products carried a subcategory. The
`category` field is flat -- all 268 electronics products say only
"electronics". The cards built onto a department page carry data-off,
data-price, data-store and data-dept, and no data-sub. The pin bar works
because data-off exists; a subcategory filter had nothing to read, which is
why the subcategory tiles had to be links to other pages instead.

And the shelves were never the problem. They already exist -- 233 of them --
and they already match the stock:

    perfume        1,346 products   ->  beauty/fragrance      already there
    moisturizer      279            ->  beauty/skincare       already there
    diecast-model    177            ->  collectibles-art/models-and-kits
    vitamins         121            ->  health/vitamins-and-supplements
    flea-tick        118            ->  pets/pet-health       already there
    water-filter      59            ->  home/water-filters    singular vs plural

So this file builds the missing link, and only that: product type -> shelf.

WHY NOT JUST MATCH ON THE NAME

The first attempt matched any shared word, and it put `pet-medication` on
`pets/small-pets` -- flea treatment filed under hamsters, because both contain
the word "pet". MJ's core rule is that nothing unrelated is ever shown to pad a
page out, so a matcher that mis-shelves is worse than no matcher.

Two guards, below: a shared word must be DISTINCTIVE (not a department-generic
word like "pet", "home" or "care") and at least four characters. Anything that
cannot be matched safely is reported rather than guessed at.

WHY THERE IS A HAND-WRITTEN TABLE AS WELL

MJ asked (3 Dec) that the system keep itself current without hand-tending. It
mostly does: a new product type that names its shelf is matched automatically
and needs nobody. But some names are judgement, not spelling -- "perfume" and
"fragrance" share no word at all, and no rule derives one from the other.

Those are in OVERRIDES, and every entry there is MJ's own decision, taken on a
call on 27 Dec, not a guess made here. Where a type needs a decision he has not
made, it stays in the report at the end of a run rather than being filed
somewhere plausible. An unplaced product is visible; a wrongly placed one is
not.
"""

import json
import pathlib
import re
import sys
from collections import Counter

ROOT = pathlib.Path(__file__).resolve().parent.parent
TREE = ROOT / "data" / "category-tree.json"
CATALOG = ROOT / "data" / "catalog.json"
OUT = ROOT / "data" / "ptype-shelf.json"

# MJ's own answers, given on a call on 27 Dec 2026. Each was read back to him
# and confirmed one at a time. Do not change these without asking him.
#
#   perfume            -> Beauty, then Fragrance            ("about 1,300 bottles")
#   shampoo            -> Hair Care
#   conditioner        -> Hair Care
#   deodorant          -> Bath and Body  (also already on the /deals/everyday
#                         page via its own STAPLES list, which he asked for too)
#   cleanser           -> Skincare       ("face cleaners under skincare, yes")
#   moisturizer        -> Skincare       (asked whether Skincare or
#                         Balms-and-Moisturizers; he chose Skincare)
#   flea-tick          -> Pet Health
#   dewormer           -> Pet Health
#   pet-medication     -> Pet Health
#   pet-supplement     -> Pet Health
OVERRIDES = {
    "perfume": "beauty/fragrance",
    "shampoo": "beauty/hair-care",
    "conditioner": "beauty/hair-care",
    "deodorant": "beauty/bath-body",
    "cleanser": "beauty/skincare",
    "moisturizer": "beauty/skincare",
    "flea-tick": "pets/pet-health",
    "dewormer": "pets/pet-health",
    "pet-medication": "pets/pet-health",
    "pet-supplement": "pets/pet-health",
}

# Words that appear in a shelf name but say nothing about what a product IS.
# Matching on one of these is what filed pet medication under small pets.
GENERIC = {
    "and", "the", "of", "for", "with", "all", "other", "more", "new",
    "pet", "pets", "home", "care", "supplies", "accessories", "essentials",
    "general", "misc", "items", "goods", "products", "set", "sets",
    "kit", "kits", "tool", "tools", "part", "parts", "gear", "wear",
}

MIN_WORD = 4          # a shared word shorter than this is not distinctive
MIN_COVERAGE = 0.40   # below this the mapping is not worth publishing


def norm(s):
    return re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-")


def words(*parts):
    out = set()
    for p in parts:
        out |= set(norm(p).split("-"))
    return {w for w in out if w}


def variants(w):
    """A word and its obvious singular/plural, so water-filter meets
    water-filters without a table entry for it."""
    out = {w}
    if w.endswith("ies") and len(w) > 4:
        out.add(w[:-3] + "y")
    if w.endswith("es") and len(w) > 3:
        out.add(w[:-2])
    if w.endswith("s") and len(w) > 2:
        out.add(w[:-1])
    out.add(w + "s")
    out.add(w + "es")
    return out


def disk_shelves():
    """The shelf slugs that actually exist, read from deals/ on disk.

    data/category-tree.json and the built folders disagree on 182 of 636
    slugs. The tree writes `models-and-kits`; the folder is
    `deals/collectibles-art/models-kits/`. Trusting the tree put 314 cards on
    shelves that do not exist, and the same ampersand has now been got wrong
    in both directions on three separate nights.

    A folder is the only thing a shopper's click can land on, so the folders
    decide and the tree is read for labels only. Nothing here reconstructs a
    slug from a name -- that reconstruction IS the bug.
    """
    out = {}
    base = ROOT / "deals"
    if not base.is_dir():
        return out
    for dept in base.iterdir():
        if dept.is_dir():
            out[dept.name] = {p.name for p in dept.iterdir()
                              if p.is_dir() and (p / "index.html").exists()}
    return out


DISK = disk_shelves()


def real_slug(dept, slug):
    """The tree's slug corrected to the folder that exists, or None.

    None means the tree declares a shelf that was never built, so there is no
    page to send anyone to and the type is better left unplaced than pointed
    at a 404.
    """
    have = DISK.get(dept, ())
    if slug in have:
        return slug
    trimmed = slug.replace("-and-", "-")
    if trimmed in have:
        return trimmed
    return None


def load():
    tree = json.loads(TREE.read_text())
    cat = json.loads(CATALOG.read_text())
    items = cat if isinstance(cat, list) else cat.get(
        "products", cat.get("items", []))
    return tree, items


def shelves_by_dept(tree):
    out = {}
    for d in tree.get("departments", []):
        rows = []
        for s in (d.get("subcategories") or []):
            built = real_slug(d["slug"], s["slug"])
            if not built:
                continue
            w = {x for x in words(s.get("slug"), s.get("name"))
                 if x not in GENERIC and len(x) >= MIN_WORD}
            rows.append((built, w))
        out[d["slug"]] = rows
    return out


def declared_types(tree):
    """The tree already says which product types sit on which shelf -- every
    subcategory carries its own `types` list. Reading it is not guessing, it is
    the answer, so it is tried before any name matching.

    Missing this cost real coverage on the first run: `headphones` and
    `earbuds` came out unplaced while the tree had been declaring them under
    electronics/audio the whole time. Matching only on shelf NAMES could never
    see it, because "headphones" and "audio" share no word.
    """
    out = {}
    for d in tree.get("departments", []):
        for s in (d.get("subcategories") or []):
            built = real_slug(d["slug"], s["slug"])
            if not built:
                continue
            for ty in (s.get("types") or []):
                slug = ty.get("slug") if isinstance(ty, dict) else ty
                name = ty.get("name") if isinstance(ty, dict) else ty
                for v in (slug, name):
                    if v:
                        # First declaration wins, so a type named under two
                        # shelves lands where the tree lists it first rather
                        # than wherever the walk happened to end.
                        out.setdefault(norm(v), "%s/%s" % (d["slug"], built))
    return out


def match(ptype, dept, shelves):
    """The shelf this type belongs on, or None if nothing is safe."""
    pw = {x for x in words(ptype) if x not in GENERIC and len(x) >= MIN_WORD}
    if not pw:
        return None
    expanded = set()
    for w in pw:
        expanded |= variants(w)
    for slug, sw in shelves.get(dept, []):
        shelf_expanded = set()
        for w in sw:
            shelf_expanded |= variants(w)
        if expanded & shelf_expanded:
            return "%s/%s" % (dept, slug)
    return None


def main():
    tree, items = load()
    shelves = shelves_by_dept(tree)
    declared = declared_types(tree)
    valid = {"%s/%s" % (d, s) for d, rows in shelves.items() for s, _ in rows}

    # Every override must name a shelf that exists, or it is a typo that would
    # file products onto a page nobody can reach.
    bad = {k: v for k, v in OVERRIDES.items() if v not in valid}
    if bad:
        print("  ! these overrides name a shelf that does not exist:")
        for k, v in bad.items():
            print("  !   %s -> %s" % (k, v))
        return 1

    mapping, how = {}, {}
    placed = Counter()
    unplaced = Counter()

    for p in items:
        pt = norm(p.get("ptype"))
        dept = norm(p.get("category"))
        if not pt:
            continue
        if pt in mapping:
            placed[mapping[pt]] += 1
            continue
        if pt in OVERRIDES:
            mapping[pt] = OVERRIDES[pt]
            how[pt] = "MJ"
            placed[mapping[pt]] += 1
            continue
        # The tree's own declaration comes before any name matching: it is the
        # answer rather than an inference from spelling. Singular and plural
        # count as the same declaration -- the catalogue says "projector" and
        # the tree says "projectors", and that difference is spelling, not
        # disagreement about where it goes.
        said = next((declared[v] for v in variants(pt) if v in declared), None)
        if said:
            mapping[pt] = said
            how[pt] = "tree"
            placed[said] += 1
            continue
        hit = match(pt, dept, shelves)
        if hit:
            mapping[pt] = hit
            how[pt] = "auto"
            placed[hit] += 1
        else:
            unplaced[pt] += 1

    # Count products, not types, so the share means what it says.
    n_products = sum(1 for p in items if p.get("ptype"))
    n_placed = sum(1 for p in items if norm(p.get("ptype")) in mapping)
    share = n_placed / n_products if n_products else 0

    print("  product types mapped to a shelf: %d" % len(mapping))
    print("    from MJ's own answers:      %d"
          % sum(1 for k in how if how[k] == "MJ"))
    print("    declared in the tree:      %d"
          % sum(1 for k in how if how[k] == "tree"))
    print("    matched on the shelf name: %d"
          % sum(1 for k in how if how[k] == "auto"))
    print("  products that now carry a shelf: %d of %d (%.0f%%)"
          % (n_placed, n_products, 100 * share))

    if share < MIN_COVERAGE:
        print("  ! only %.0f%% of products could be placed; not publishing."
              % (100 * share))
        return 1

    OUT.write_text(json.dumps({
        "note": "product type -> department/subcategory. Built by "
                "scripts/build-ptype-shelf.py. Entries marked MJ are his own "
                "decisions; do not change them without asking.",
        "built_from": "data/category-tree.json + data/catalog.json",
        "shelf_of": dict(sorted(mapping.items())),
        "decided_by": {k: how[k] for k in sorted(how)},
    }, indent=1) + "\n")
    print("  wrote %s" % OUT.relative_to(ROOT))

    if unplaced:
        print()
        print("  %d product types still have no shelf (%d products)."
              % (len(unplaced), sum(unplaced.values())))
        print("  These are NOT filed anywhere rather than guessed at -- a")
        print("  wrongly shelved product is invisible, an unplaced one is not.")
        for k, v in unplaced.most_common(15):
            print("    %-26s %5d" % (k, v))
    return 0


if __name__ == "__main__":
    sys.exit(main())
