#!/usr/bin/env python3
"""The tree must contain every shelf that holds a product today.

This is the guard that makes the tree safe to introduce. A category tree is
exactly the kind of change that looks tidy in a diff and quietly empties a
page: rename "Bedding & Bath" to "Bed & Bath" in the tree, and 49 products
stop matching their own department.

So the test is not "is the tree well formed". It is "does the live catalogue
still fit in it". Run it against data/catalog.json before every push.
"""
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import category_tree  # noqa: E402


def main():
    cat = json.loads((ROOT / "data" / "catalog.json").read_text(encoding="utf-8"))
    depts, subs = category_tree.index()

    missing_dept, missing_sub = {}, {}
    for p in cat:
        d = (p.get("category") or "").strip()
        s = (p.get("subcategory") or "").strip()
        if not d:
            continue
        if d not in depts:
            missing_dept[d] = missing_dept.get(d, 0) + 1
            continue
        # A product with no subcategory sits at the department's front page,
        # which is allowed -- it has somewhere to be.
        if s and (d, s) not in subs:
            missing_sub[(d, s)] = missing_sub.get((d, s), 0) + 1

    if missing_dept or missing_sub:
        print("The tree does not cover what is live today.")
        for d, n in sorted(missing_dept.items(), key=lambda kv: -kv[1]):
            print("  department %-22s %5d products have nowhere to go" % (d, n))
        for (d, s), n in sorted(missing_sub.items(), key=lambda kv: -kv[1]):
            print("  %-18s / %-28s %5d products" % (d, s, n))
        print("\nAdd these to scripts/category_tree.py with their exact names.")
        print("Do NOT rename the live ones to match the tree: that moves real")
        print("products off the pages they are on today.")
        return 1

    placed = sum(1 for p in cat if (p.get("category") or "").strip() in depts)
    print("category tree covers the live catalogue: %d of %d products placed"
          % (placed, len(cat)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
