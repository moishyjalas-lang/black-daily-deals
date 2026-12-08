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

    print("\nWho is switched on:")
    # Verb went on 7 Dec: 250 of its 270 rows carry a real was-price.
    check("Verb registered", "49434" in ir.MERCHANT_CATEGORIES, True)
    # FragranceNet went on 8 Dec on MJ's instruction. All 36,432 of its rows
    # are retail-only, so the thing that keeps it honest is no longer that it
    # is switched off -- it is the cap. Without a cap this store alone is
    # fifteen times the rest of the site. That is what this guards now.
    check("FragranceNet registered", "216" in ir.MERCHANT_CATEGORIES, True)
    check("FragranceNet capped", ir.MERCHANT_CAP.get("216", 0) > 0, True)
    check("the cap is a slice, not the whole store",
          ir.MERCHANT_CAP.get("216", 0) <= 5000, True)

    print("\nWaterdrop, mapped from its own file's categories:")
    wd = ir.WATERDROP_CATEGORY
    check("an under-sink RO system is a water filter",
          ir.classify("WD-G3P800 RO System", "Undersink RO System", wd),
          ("home", "Water Filters"))
    check("a replacement cartridge lands in the same place",
          ir.classify("Replacement Filter G3", "Replacement for G3", wd),
          ("home", "Water Filters"))
    check("a model code is still a water filter",
          ir.classify("Waterdrop filter", "fc_01", wd),
          ("home", "Water Filters"))
    check("gift cards are dropped",
          ir.classify("Waterdrop Gift Card", "Gift Cards", wd), None)
    check("every mapped category points at one subcategory",
          sorted({v[1] for v in wd.values() if v}), ["Water Filters"])

    print("\nThe shop a card names must be the shop:")
    check("FragranceNet rows say FragranceNet, not the brand",
          ir.STORE_NAME.get("216"), "FragranceNet.com")
    check("Waterdrop rows say Waterdrop, not a sentence",
          ir.STORE_NAME.get("53950"), "Waterdrop")

    print("\nVerb's real price shapes, which broke the run on 7 Dec:")
    def prow(sale, retail, disc, dtype="amount"):
        f = [""] * 26
        f[12], f[13], f[10], f[11] = sale, retail, disc, dtype
        return f
    # Ghost Shampoo: both columns 10.00, discount blank. No discount, and no
    # "was" price claimed -- not a swapped column.
    check("identical prices, blank discount -> no was-price",
          ir.prices(prow("10.00", "10.00", ""), "Ghost Shampoo"),
          (10.0, None, None))
    # A real markdown still reads as a real markdown.
    check("a genuine discount still works",
          ir.prices(prow("14.00", "20.00", "6.00"), "Verb Dry Shampoo"),
          (14.0, 20.0, 30))
    # Blank discount with DIFFERENT prices stays refused: which column is which?
    try:
        ir.prices(prow("8.00", "16.00", ""), "Mystery Oil")
        check("ambiguous row still refused", "allowed", "refused")
    except SystemExit:
        check("ambiguous row still refused", "refused", "refused")

    if FAILED:
        print("\n%d check(s) failed" % len(FAILED))
        return 1
    print("\nAll category checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
