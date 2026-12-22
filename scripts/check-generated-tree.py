#!/usr/bin/env python3
"""data/category-tree.json must be exactly what category_tree.py produces.

WHY THIS CHECK EXISTS

On 22 Dec, 399 new shelves were written straight into
data/category-tree.json. That file is an OUTPUT of scripts/category_tree.py,
where the tree lives as Python literals. Two things were then true at once,
and neither announced itself:

  1. Anything IMPORTING the module saw 224 shelves, not 623.
     scripts/fetch-amazon-all.py does `from category_tree import TREE`, so the
     nightly Amazon top-up could only ever see the old list. It worked 148
     shelves, reported success, and left 402 empty -- which happened to be
     exactly the shelves MJ's 113 new gold subcategory pictures belong to.
     The log line agreed with itself, because it counted shelves it knew
     about.

  2. Running `python3 scripts/category_tree.py` would have regenerated the
     JSON from the literals and DELETED all 399 silently.
     That had not happened yet. It was one command away, and nothing in the
     repo would have objected.

The module now absorbs anything the JSON holds that the literals do not, so
both halves agree. This check is what keeps them agreeing: if the file on
disk is not what the generator produces, someone has hand-edited a generated
file again and the next run of the generator will throw that work away.

WHY A DEDICATED CHECK AND NOT THE GENERIC ONE

check-all-committed.py catches a file the build CHANGED and nobody staged.
This catches the opposite: a file nobody has rebuilt, whose generator would
produce something different. The first is about forgetting to commit; this is
about an edit made in the wrong place entirely.
"""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "category-tree.json"


def shelves(doc):
    return {
        (d.get("slug"), s.get("slug"))
        for d in doc.get("departments", [])
        for s in d.get("subcategories", [])
    }


def main():
    if not OUT.exists():
        print("data/category-tree.json is missing")
        return 1

    on_disk = json.loads(OUT.read_text(encoding="utf-8"))

    # Ask the generator for the tree it would write, rather than making it
    # write one. tree() is the same value main() serialises, so this compares
    # exactly what a run would produce while touching no file at all -- a
    # check that rebuilt a generated file would be the very mistake it exists
    # to catch.
    r = subprocess.run(
        [sys.executable, "-I", "-c",
         "import sys, json; sys.path.insert(0, %r);"
         "import category_tree as ct; print(json.dumps(ct.tree()))"
         % str(ROOT / "scripts")],
        capture_output=True, text=True, cwd=str(ROOT),
    )
    if r.returncode != 0:
        print("category_tree.py could not be run to compare against:")
        print((r.stderr or r.stdout).strip()[-800:])
        return 1
    produced = json.loads(r.stdout)

    a, b = shelves(on_disk), shelves(produced)
    lost, gained = a - b, b - a

    if lost:
        print(
            "data/category-tree.json holds %d shelf/shelves that "
            "category_tree.py does NOT produce." % len(lost)
        )
        print("Running that script would delete them. Put them in the module:")
        for x in sorted(lost)[:12]:
            print("    %s / %s" % x)
        if len(lost) > 12:
            print("    ... and %d more" % (len(lost) - 12))
        return 1

    if gained:
        print(
            "category_tree.py produces %d shelf/shelves the committed file "
            "lacks -- rebuild and commit it:" % len(gained)
        )
        for x in sorted(gained)[:12]:
            print("    %s / %s" % x)
        print("    Run: python3 scripts/category_tree.py")
        return 1

    print(
        "category tree: %d shelves on disk, and the generator produces the same set"
        % len(a)
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
