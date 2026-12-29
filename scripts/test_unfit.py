"""The filter rule, locked down.

Two things broke before and must not break again:
  1. four copies of the list drifted, and the type pages kept 9 of 35 terms
  2. substring matching blocked real products ("Sexy Hair", "Riflesso")
"""
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from unfit import is_unfit  # noqa: E402

MUST_BLOCK = [
    "SMOK Nord 4 vape kit", "Glass bong 12 inch water pipe",
    "Rolling papers king size 32 leaves", "Adult toy discreet delivery",
    "Sex toys for couples", "Butt plug beginner set",
    "Beretta pistol grip replacement", "Online casino real money chips",
    "Slot machine bank coin", "Nicotine pouches 6mg",
    "Hookah shisha charcoal", "Nectar collector kit",
]

MUST_ALLOW = [
    "Trussardi Riflesso Gift Set for Men",
    "Sexy Hair Big Spray and Play volumizing hairspray",
    "Casino Royale Aston Martin DB5 die-cast model",
    "Cigar Cologne 3.4 oz by Perfumania",
    "Gunmetal grey silicone phone case",
    "Rode VideoMic Pro shotgun microphone",
    "Warhammer 40K Space Wolves Heavy Intercessor with Heavy Bolt Rifle",
    "Slot car racing track 20ft",
    "Lenovo IdeaPad 15.6 inch laptop 16GB RAM",
    "Stanley 8-inch chef knife",
]

BUILDERS = ("build-type-pages.py", "import-cj.py",
            "build-black-friday.py", "build-department-hubs.py")


def test_blocks_what_we_do_not_sell():
    for title in MUST_BLOCK:
        assert is_unfit(title), "should be blocked: %r" % title


def test_allows_real_products():
    for title in MUST_ALLOW:
        assert not is_unfit(title), "wrongly blocked: %r" % title


def test_no_builder_keeps_its_own_copy():
    """The drift that let guns onto the type pages. One list only."""
    here = pathlib.Path(__file__).parent
    for name in BUILDERS:
        src = (here / name).read_text()
        assert "from unfit import is_unfit" in src, \
            "%s does not use the shared list" % name
        assert not re.search(r'^UNFIT = \(', src, re.M), \
            "%s has its own copy of the list again" % name
        assert "for w in UNFIT" not in src, \
            "%s went back to substring matching" % name


if __name__ == "__main__":
    test_blocks_what_we_do_not_sell()
    test_allows_real_products()
    test_no_builder_keeps_its_own_copy()
    print("  filter: %d blocked, %d allowed, 4 builders share one list"
          % (len(MUST_BLOCK), len(MUST_ALLOW)))
