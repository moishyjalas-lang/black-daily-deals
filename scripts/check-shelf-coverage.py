#!/usr/bin/env python3
"""Fail if products have fallen off their shelves since the last good build.

WHY THIS EXISTS

On 18 December I ran scripts/build-catalog.py by hand while recovering
Geekbuying's images. That regenerates data/catalog.json straight from the
importer outputs -- and those outputs carry NO subcategory. The shelves are
assigned afterwards, by place-picks-subcategories.py and
place-catalog-subcategories.py, on the next lines of the workflow.

I ran one line of a pipeline, and pushed the result.

Unsorted products went from 126 to 604. 478 products fell off their shelf,
including the whole 179-product Diecast block, and the shelves they came off
looked empty again. It was live for about half an hour.

Every one of the gate's other checks passed. The catalogue was valid, every
product had a real department, every page was committed, nothing 404'd. The
site was simply wrong, and nothing said so. I caught it by hand, counting
products on the live site, which is not a system -- it is luck plus a habit.

WHAT THIS CHECKS

Products that sit in a department with no subcategory are reachable only by
search or by scrolling a whole department, and the shelf they belong on looks
empty. Some of those are honest: place-catalog-subcategories.py deliberately
leaves anything it cannot name with confidence, because a wrong shelf is worse
than no shelf. So the number is never zero, and this does not demand zero.

It demands that the number has not JUMPED. A feed refresh adds a handful of
unplaceable products at a time. Skipping the placers adds hundreds at once.
Those two are easy to tell apart, which is the whole idea.

The baseline lives in data/shelf-baseline.json and is raised deliberately,
never automatically: a build that legitimately leaves more products unshelved
has to say so in a commit.
"""
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
CATALOG = ROOT / "data" / "catalog.json"
BASELINE = ROOT / "data" / "shelf-baseline.json"

# How far above the baseline is still a normal day. A feed refresh brings a few
# products nobody has a rule for yet; it does not bring fifty.
SLACK = 40


def unshelved(rows):
    return [p for p in rows
            if (p.get("category") or "").strip()
            and not (p.get("subcategory") or "").strip()]


def main() -> int:
    if not CATALOG.exists():
        print("no data/catalog.json; nothing to check")
        return 0
    rows = json.loads(CATALOG.read_text(encoding="utf-8"))
    if not rows:
        print("catalog.json is empty; another check owns that")
        return 0

    off = unshelved(rows)
    now = len(off)

    if not BASELINE.exists():
        BASELINE.write_text(json.dumps({
            "note": "Highest number of products legitimately left on no shelf. "
                    "Raise this deliberately, in a commit that says why. See "
                    "scripts/check-shelf-coverage.py.",
            "unshelved": now,
            "ofProducts": len(rows),
        }, indent=1) + "\n", encoding="utf-8")
        print(f"no baseline yet; recorded {now} of {len(rows)}")
        return 0

    base = json.loads(BASELINE.read_text(encoding="utf-8")).get("unshelved", 0)
    ceiling = base + SLACK

    print(f"products on no shelf: {now} of {len(rows)} "
          f"(baseline {base}, ceiling {ceiling})")

    if now <= ceiling:
        return 0

    by_dept = {}
    for p in off:
        by_dept[p["category"]] = by_dept.get(p["category"], 0) + 1

    print()
    print(f"   !  {now - base} MORE products are on no shelf than the baseline.")
    print("      Worst departments:")
    for dept, n in sorted(by_dept.items(), key=lambda kv: -kv[1])[:8]:
        print(f"         {n:>4}  {dept}")
    print()
    print("      This is almost always one cause: the catalogue was rebuilt")
    print("      WITHOUT the steps that put products on shelves. The importer")
    print("      outputs carry no subcategory -- the shelves are assigned")
    print("      after build-catalog.py, by these, in this order:")
    print("         python3 scripts/place-picks-subcategories.py")
    print("         python3 scripts/place-catalog-subcategories.py")
    print("         python3 scripts/build-category-fillers.py")
    print("      Run the pipeline as .github/workflows/refresh-products.yml")
    print("      runs it, from the catalogue build onward, then check again.")
    print()
    print("      If the products really cannot be shelved, raise 'unshelved'")
    print("      in data/shelf-baseline.json in a commit that says why.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
