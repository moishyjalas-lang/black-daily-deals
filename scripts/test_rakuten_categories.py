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


def test_geekbuying():
    """Geekbuying's sorting, checked against the traps in its real feed."""
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "gb", str(__import__("pathlib").Path(__file__).parent / "import-geekbuying.py"))
    gb = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gb)

    print("\nGeekbuying: the feed's own categories sort nothing")

    # The 162-row trap. Geekbuying files all of these as "Smart Home &
    # Garden"; not one of them belongs in a home department.
    check("a treadmill is not a home appliance",
          gb.classify("ROBORE SF20 Foldable Treadmill with 15% Incline"),
          ("sports", "Home Gym"))
    check("a walking pad is not a home appliance",
          gb.classify("Akluer 480L-A Walking Pad with Incline, 2.5HP"),
          ("sports", "Home Gym"))
    check("a desk chair is office furniture",
          gb.classify("NEWTRAL Standing-Mate Ergonomic Standing Desk Chair"),
          ("office-school", "Office Furniture"))

    # The plurals and filler words that broke the first draft.
    check("'Headphones' matches, not just 'headphone'",
          gb.classify("Tronsmart OpenFly 2 Pro Open-ear Headphones - Black"),
          ("electronics", "Audio"))
    check("'Cordless Stick Vacuum' matches",
          gb.classify("Vactidy V10 Pro Cordless Stick Vacuum, 45000Pa"),
          ("appliances", "Vacuums & Floor Care"))
    check("'Electric City Bike' matches",
          gb.classify("Touroll B1 Electric City Bike, 250W Motor"),
          ("sports", "Cycling"))

    # A laser bed is not a bed.
    check("a laser bed is a cutting machine, not bedding",
          gb.classify("ATOMSTACK F4N Laser Bed, 400x400x13mm"),
          ("crafts", "Cutting Machines"))

    # Spare parts are dropped rather than shelved.
    for junk in ["6Pcs Mop Pads for Narwal Freo X Ultra",
                 "JIMMY Rear Brush Roller for PW11 Pro",
                 "2Pcs Narwal Flow 2 Dust Bag",
                 "3Pcs Proscenic P20 OnePass Air Inlet HEPA Filter"]:
        check("dropped as a spare: %s" % junk[:34], gb.classify(junk), None)

    # But a real product that merely contains a part word survives.
    check("a real vacuum is not mistaken for a spare",
          gb.classify("Proscenic P20 OnePass Cordless Vacuum Cleaner"),
          ("appliances", "Vacuums & Floor Care"))

    # The affiliate id has to be on every link or the click earns nothing.
    check("the deep link carries affiliate 7870",
          "affid=7870" in gb.DEEPLINK % (gb.AFFID, "x"), True)

    # Images are asked for at full size, not left as 90px thumbnails.
    check("image size hint is upgraded",
          gb.bigger_image("https://lh3.googleusercontent.com/abc=s90-w90-h89"),
          "https://lh3.googleusercontent.com/abc=s400")

    # --- spare parts that actually went live on 13 Dec and had to be pulled ---
    # All three were published as products because the detector was a list of
    # part names and nobody had listed these particular words. They are the
    # reason the rule is now structural rather than a vocabulary. If any of
    # them passes again, that rule has regressed.
    for title in [
        "Proscenic Floor Brush for P20 OnePass",
        "Original Carpet Rolling Brush for JIMMY JV53/JV63/JV65 Plus/JV83",
        "2Pcs Robotic Vacuum Cleaner Filter Compatible For Roborock S7 / S7+",
    ]:
        check("went live once, must stay out", gb.is_spare_part(title), True)

    # --- and the real machines that must NOT be mistaken for parts ---
    # Every one of these names a part somewhere in its spec list, which is why
    # only the text before the first comma is read. These five are what the
    # structural rule would have cost us if it read the whole title.
    for title in [
        "MAMNV C3 Portable Fabric Cleaner, 13,000Pa Suction, 500W Brush Motor",
        "WYBOT A1 Cordless Pool Robot Vacuum, Double Filters, 120min Runtime",
        "SHUOHAO 8 In 1 Heat Press Machine, 15*15in, For Cap/Bag/Mouse/Pad",
        "Yaber P20 Cordless Vacuum Cleaner, 33kPa Powerful Suction, 400W Motor",
        "SCULPFUN iCube Ultra 12W Laser Engraver, Class 1 Enclosed Design",
    ]:
        check("a real machine, not a part", gb.is_spare_part(title), False)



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

    print("\nInsurance is not stock (80 Seel rows sat on the Water Filters shelf)")
    import classify as _c
    for t in ["Seel Product Protection", "Green Shipping Protection",
              "Extended Warranty", "Protection Plan 2 Year",
              "Allstate Protection Plan", "Purchase Protection"]:
        check("dropped: %s" % t[:38], _c.is_protection_plan(t), True)

    # The rows a careless version of this rule would also have deleted. The
    # Rexing doorbell is a real doorbell that throws in a warranty; the
    # Waterdrop system is a real filter sold with one. Both must survive.
    for t in ["Rexing SDB1 + Free 2 Year Warranty Smart Wireless Video Doorbell",
              "Waterdrop G3P800 Reverse Osmosis System with 2 Year Warranty",
              "Sun Protection Hat", "Screen Protector 3-Pack",
              "Anker SOLIX F3800 Portable Power Station"]:
        check("kept: %s" % t[:40], _c.is_protection_plan(t), False)

    # And the shared sorter refuses them too, for any caller that reaches it
    # without checking first.
    check("shared classify refuses a protection plan",
          _c.classify("Seel Product Protection", "")[1], "refused")
    check("shared classify still places a real product",
          _c.classify("Rexing SDB1 + Free 2 Year Warranty Smart Wireless "
                      "Video Doorbell", "")[1] != "refused", True)

    print("\nGiftcards.com: half the feed is two cards wearing 3,642 faces")
    check("Giftcards registered", "44432" in ir.MERCHANT_CATEGORIES, True)

    # The 3,642-row case. Every design of the Visa card is ONE card.
    visa = ["Personalize your visa with Donuts",
            "Personalize your visa with Pencils",
            "Personalize your visa with Blue Hydrangeas",
            "Personalize your visa with Congratulations, Graduate!"]
    check("every Visa design is one card",
          len({ir.giftcard_family(t) for t in visa}), 1)
    check("Visa and Mastercard are NOT the same card",
          ir.giftcard_family("Personalize your visa with Donuts")
          != ir.giftcard_family("Personalize your mastercard with Donuts"),
          True)

    # The trap: a multi-store card whose name contains a restaurant word.
    # Sorted by the restaurant rule it would leave Multi-Store empty of the
    # one card type that actually pays 3%.
    check("One4all Game & Grub is multi-store, not a restaurant",
          ir.giftcard_shelf("Shop One4all Game & Grub eGift at GiftCards. com"),
          ("gift-cards", "Multi-Store Gift Cards"))
    check("Domino's Pizza is a restaurant card",
          ir.giftcard_shelf("Domino's Pizza eGift Card Giftcards. com"),
          ("gift-cards", "Restaurant & Dining Cards"))
    check("Cinemark is an entertainment card",
          ir.giftcard_shelf("Cinemark eGift Card Giftcards. com"),
          ("gift-cards", "Entertainment & Gaming Cards"))
    check("a card we do not recognise is a store card",
          ir.giftcard_shelf("Wobblegong Hardware eGift Card Giftcards. com"),
          ("gift-cards", "Store Gift Cards"))
    check("no gift card ever lands outside the gift-cards department",
          {ir.giftcard_shelf(t)[0] for t in visa + [
              "Omaha Steaks eGift", "SiriusXM eGift", "Carrabba's Gift Card",
              "The Container Store Physical Gift Card Giftcards. com"]},
          {"gift-cards"})

    # The 104-duplicate case. Giftcards.com writes the same card with and
    # without a dash before its own name, and the first run published both.
    for brand in ["Aerie", "AMC Theatres", "Airbnb", "Autozone"]:
        check("%s is one card, dash or no dash" % brand,
              ir.giftcard_family("%s eGift Card - Giftcards. com" % brand)
              == ir.giftcard_family("%s eGift Card Giftcards. com" % brand),
              True)
    check("case alone never splits a card",
          ir.giftcard_family("BP Physical Gift Card - Giftcards. com")
          == ir.giftcard_family("Bp Physical Gift Card Giftcards. com"),
          True)
    check("'Shop X eGift at GiftCards. com' is the same card as 'X eGift Card'",
          ir.giftcard_family("Shop Applebee's eGift at GiftCards. com")
          == ir.giftcard_family("Applebee's eGift Card - Giftcards. com"),
          True)

    # Same brand, two forms: a posted card and an emailed one are not the
    # same present, so they stay as two listings.
    check("physical and digital stay apart",
          ir.giftcard_family("Regal Entertainment Group eGift Card Giftcards. com")
          != ir.giftcard_family("Regal Entertainment Group Physical Gift Card "
                                "Giftcards. com"),
          True)

    # The collapse keeps the CHEAPEST row, because the card's own page lets
    # the buyer pick the amount -- the lowest is the honest "from" price.
    rows = [{"id": "r3", "title": "Personalize your visa with Donuts",
             "price": 250.0},
            {"id": "r1", "title": "Personalize your visa with Pencils",
             "price": 25.0},
            {"id": "r2", "title": "Personalize your visa with Holiday Trees",
             "price": 100.0}]
    kept = ir.collapse_variants(rows, ir.giftcard_family)
    check("collapse keeps one row", len(kept), 1)
    check("collapse keeps the cheapest", kept[0]["price"], 25.0)

    test_geekbuying()

    if FAILED:
        print("\n%d check(s) failed" % len(FAILED))
        return 1
    print("\nAll category checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
