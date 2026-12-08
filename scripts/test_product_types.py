#!/usr/bin/env python3
"""A part for a thing is not the thing.

MJ found this on the live gift planner: the "Screens and gadgets" section
showed a laptop battery, a replacement notebook screen and a circuit board,
because the laptop type matched the word "laptop" anywhere in a title. A
shopper opening a gift list for screens and gadgets was being shown spare
parts, which is worse than showing nothing -- it reads as a site that does
not know what it sells.

The fix was negative words, which the type file already supported and these
types simply did not carry. This test is what stops them being lost again,
because the next person to widen a phrase list will not know this happened.
"""
import importlib.util
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location(
    "pt", ROOT / "scripts" / "product_types.py")
pt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pt)

fails = []


def check(label, got, want):
    ok = got == want
    print("  %-4s %-58s %s" % ("ok" if ok else "FAIL", label, got))
    if not ok:
        fails.append("%s: got %r, wanted %r" % (label, got, want))


def kind(title, dept=None):
    out = pt.classify_type(title, dept)
    return out["type"] if out else None


def main():
    print("\nParts and accessories must not claim to be the product:")
    check("a laptop battery is not a laptop",
          kind("Dell M0TN3 53.5 Watt-Hour 3 Cell Lithium-Ion Laptop Battery",
               "computers"), None)
    check("a replacement screen is not a laptop",
          kind("Dell 60X2T 13.3 Inches Full HD Notebook LCD Screen",
               "computers"), None)
    check("a laptop graphics card is not a laptop",
          kind("Nvidia RTX 2000 Ada 16GB GDDR6 Laptop Graphics Card",
               "computers"), None)
    check("a laptop cart is not a laptop",
          kind("Ergotron Neo-Flex 24-205-214 Laptop Cart", "computers"), None)
    check("a solar panel for a trail camera is not a generator",
          kind("Rexing Universal Solar Panel For Trail Cameras",
               "electronics"), None)

    print("\nThe real products still match, which is the other half of it:")
    check("a Dell Latitude is a laptop",
          kind("Dell Latitude 5440 1FC3X 14 Inches Full HD Laptop",
               "computers"), "laptop")
    check("an Alienware is a laptop",
          kind("Dell AWM18-1237BLK-PUS Alienware M18 R1 Gaming Laptop",
               "computers"), "laptop")
    check("a monitor is a monitor",
          kind("Dell Pro P1917SE 19 Inches SXGA LCD Monitor",
               "computers"), "monitor")
    check("a power station is a solar generator",
          kind("Anker SOLIX C1000 Gen 2 Portable Power Station 1024Wh",
               "electronics"), "solar-generator")

    if fails:
        print("\n%d FAILED" % len(fails))
        for f in fails:
            print("   " + f)
        return 1
    print("\nAll product type checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
