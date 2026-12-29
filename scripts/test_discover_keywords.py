"""The search keywords an empty shelf is looked up with.

Why this test exists: 51 shelves sat empty for days while Amazon sold plenty
of what they were for. The cause was not the pipeline and not the budget --
it was that the shelf slug went to Amazon as the whole query. "bowls
hydration" is our name for a shelf, not a thing anyone sells, so it matched
nothing, run after run.

If someone later simplifies shelf_queries back to "just send the slug", these
tests fail and say why.
"""
import importlib.util
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "discover", ROOT / "scripts" / "discover-amazon.py")
D = importlib.util.module_from_spec(spec)
spec.loader.exec_module(D)


class Keywords(unittest.TestCase):
    def test_department_is_included(self):
        """Without the department Amazon has no aisle to look in."""
        for q in D.shelf_queries("pets/bowls-hydration"):
            self.assertTrue(q.startswith("pets "), q)

    def test_head_noun_is_tried_alone(self):
        """Compound slugs are ours. The first word is the real product noun."""
        self.assertIn("pets bowls", D.shelf_queries("pets/bowls-hydration"))
        self.assertIn("tools combination",
                      D.shelf_queries("tools/combination-wrenches"))

    def test_slug_alone_is_never_the_query(self):
        """The exact bug: the bare slug used to be the whole query."""
        for shelf in ("pets/bowls-hydration", "outdoors/nippers-snips"):
            bare = shelf.split("/")[1].replace("-", " ")
            self.assertNotIn(bare, D.shelf_queries(shelf))

    def test_single_word_shelf_makes_one_query(self):
        """Nothing to split, so no pointless duplicate."""
        self.assertEqual(len(D.shelf_queries("tools/hammers")), 1)


class NeverDiscounted(unittest.TestCase):
    def test_gift_cards_are_not_gaps(self):
        """A $50 Amazon gift card costs $50. It will never be 15% off."""
        self.assertFalse(D.fillable("gift-cards/store-gift-cards"))
        self.assertFalse(D.fillable("gift-cards/restaurant-dining-cards"))

    def test_real_shelves_still_fillable(self):
        for shelf in ("pets/bowls-hydration", "tools/combination-wrenches"):
            self.assertTrue(D.fillable(shelf))


if __name__ == "__main__":
    unittest.main()
