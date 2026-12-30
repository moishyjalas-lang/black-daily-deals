"""Nothing sits on a shelf in a department Amazon does not file it under.

30 December. Measured on the live site: 9,456 of 26,115 product slots -- 36%
-- were in the wrong department, because a shelf matched on a single shared
word in the title.

What a shopper actually saw:

    auto/body             CeraVe body lotion, Hempz body mist, a Laura
                          Geller makeup brush set. A car's "body" and a
                          "body lotion" share a word.
    jewelry-watches/ball  flying orb toys and hacky sacks
    baby/bowls            fourteen DOG bowls -- while pets/bowls-hydration
                          sat empty, waiting for exactly those products

Someone who finds moisturiser under Auto stops believing the rest of the
site. MJ's rule from the start: a shelf with the wrong stock on it is worse
than a shelf that says it is empty.

The seed carries Amazon's own browse-node department for every product. Where
that disagrees with the shelf, Amazon is right and one shared word is not
evidence.
"""
import json
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


def load():
    subs = json.loads((ROOT / "data" / "amazon-subcats.json").read_text())
    shelves = subs.get("shelves") or {}
    seed = {}
    try:
        for r in json.loads((ROOT / "data" / "amazon-asins.json").read_text())["asins"]:
            if r.get("asin") and r.get("category"):
                seed[r["asin"]] = r["category"]
    except (OSError, ValueError, KeyError):
        pass
    return shelves, seed


class DepartmentsAgree(unittest.TestCase):
    def test_no_product_is_in_the_wrong_department(self):
        shelves, seed = load()
        if not shelves or not seed:
            self.skipTest("shelves or seed not built")
        wrong = []
        for shelf, asins in shelves.items():
            dept = shelf.split("/")[0]
            for a in asins:
                amz = seed.get(a)
                if amz and amz != dept:
                    wrong.append("%s holds %s (Amazon: %s)" % (shelf, a, amz))
        self.assertEqual(
            wrong[:20], [],
            "%d products in the wrong department; first 20 shown" % len(wrong))

    def test_the_three_that_were_visibly_wrong(self):
        """Named because a shopper could see each one."""
        shelves, seed = load()
        if not shelves or not seed:
            self.skipTest("not built")
        for shelf, foreign in (("auto/body", "beauty"),
                               ("jewelry-watches/ball", "toys"),
                               ("baby/bowls", "pets")):
            for a in shelves.get(shelf, []):
                self.assertNotEqual(
                    seed.get(a), foreign,
                    "%s is holding a %s product again" % (shelf, foreign))


if __name__ == "__main__":
    unittest.main()
