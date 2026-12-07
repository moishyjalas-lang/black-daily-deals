#!/usr/bin/env python3
"""The merchant category maps, checked against the categories the feeds use.

Written when FragranceNet and Verb Products were mapped. The thing worth
testing is not the dictionary -- it is that classify() reads the MERCHANT'S
map. Before this it read ANKER_CATEGORY whatever merchant the row came from,
so a new store could pass the registry gate and still have every category
thrown away.
"""
import importlib.util
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("ir", HERE / "import-rakuten.py")
ir = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ir)

FAILED = []


def check(label, got, want):
    if got == want:
        print("  ok    %-54s %s" % (label, got))
    else:
        print("  FAIL  %-54s got %s, wanted %s" % (label, got, want))
        FAILED.append(label)


def main():
    fn = ir.FRAGRANCENET_CATEGORY
    verb = ir.VERB_CATEGORY

    print("FragranceNet, every category its feed actually uses:")
    for cat, want in (("Fragrance",    ("beauty", "Fragrance")),
                      ("Skincare",     ("beauty", "Skincare")),
                      ("Haircare",     ("beauty", "Hair Care")),
                      ("Candle",       ("beauty", "Bath & Body")),
                      ("Aromatherapy", ("beauty", "Bath & Body"))):
        check(cat, ir.classify("Bright Crystal Perfume 3.0 oz", cat, fn), want)

    print("\nVerb Products:")
    check("Health & Beauty", ir.classify("Verb Ghost Oil 2 oz", "Health & Beauty", verb),
          ("beauty", "Hair Care"))

    print("\nThe bug this guards: a merchant's categories must not be read")
    print("from Anker's map.")
    # "Fragrance" is not a key in ANKER_CATEGORY. If classify ever reads the
    # wrong map again, this stops being beauty.
    dept = (ir.classify("Bright Crystal Perfume 3.0 oz", "Fragrance", fn) or (None,))[0]
    check("perfume under its own map lands in beauty", dept, "beauty")

    print("\nAnker still classifies by its own categories:")
    check("C1000 power station", ir.classify("Anker SOLIX C1000 Portable Power Station",
          "C1000", ir.ANKER_CATEGORY, anker=True), ("electronics", "Power & Solar"))
    check("solar panel", ir.classify("Anker SOLIX 200W Solar Panel",
          "Solar Panel", ir.ANKER_CATEGORY, anker=True), ("electronics", "Power & Solar"))
    check("soundcore headphone", ir.classify("soundcore Space One Headphones",
          "headphone", ir.ANKER_CATEGORY, anker=True), ("electronics", "Audio"))

    print("\nAnker's title rules must not run on another merchant's titles:")
    # TITLE_OVERRIDES sends "Milk" to eufy nursing gear. A perfume feed is full
    # of words that mean something else in a power-station catalogue.
    got = ir.classify("Milk Makeup Hydro Grip Primer", "Skincare", fn)
    check("'Milk' in a beauty feed stays beauty", got, ("beauty", "Skincare"))

    # MJ switched both stores on on 7 Dec. They are registered now, and
    # FragranceNet is paced by store_rollout.py rather than withheld.
    print("\nBoth new stores are registered and live:")
    check("FragranceNet registered", "216" in ir.MERCHANT_CATEGORIES, True)
    check("Verb registered", "49434" in ir.MERCHANT_CATEGORIES, True)
    check("nothing left held back", dict(ir.HELD_PENDING_GO), {})

    if FAILED:
        print("\n%d check(s) failed" % len(FAILED))
        return 1
    print("\nAll category checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
