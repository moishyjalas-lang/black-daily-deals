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
        """Without the department Amazon has no aisle to look in.

        Uses a shelf with no entry in SHELF_TERMS, since a named shelf
        leads with its real shop word instead -- see RealShopWords."""
        for q in D.shelf_queries("computers/gaming-keyboards"):
            self.assertTrue(q.startswith("computers "), q)

    def test_head_noun_is_tried_alone(self):
        """Compound slugs are ours. The first word is the real product noun."""
        self.assertIn("pets bowls", D.shelf_queries("pets/bowls-hydration"))
        self.assertIn("tools combination",
                      D.shelf_queries("tools/combination-wrenches"))

    def test_slug_alone_is_never_the_query(self):
        """The exact bug: the bare slug used to be the whole query."""
        for shelf in ("pets/bowls-hydration", "outdoors/nippers-snips",
                      "computers/gaming-keyboards"):
            bare = shelf.split("/")[1].replace("-", " ")
            self.assertNotIn(bare, D.shelf_queries(shelf))

    def test_single_word_shelf_makes_one_query(self):
        """Nothing to split, so no pointless duplicate."""
        self.assertEqual(len(D.shelf_queries("tools/hammers")), 1)


class RealShopWords(unittest.TestCase):
    """The 35 that survived the department fix had slugs that are OUR
    invention: "bowls-hydration" is not a phrase anyone sells under. Those
    shelves name the ordinary shop word instead."""

    def test_a_named_shelf_leads_with_its_real_term(self):
        self.assertEqual(D.shelf_queries("pets/bowls-hydration")[0],
                         "dog bowl water")
        self.assertEqual(D.shelf_queries("tools/combination-wrenches")[0],
                         "wrench set")

    def test_it_still_keeps_a_fallback(self):
        """If the shop word misses, the old guess still gets a turn."""
        self.assertEqual(len(D.shelf_queries("pets/bowls-hydration")), 2)

    def test_unnamed_shelves_use_the_department_rule(self):
        self.assertEqual(D.shelf_queries("computers/gaming-keyboards"),
                         ["computers gaming keyboards", "computers gaming"])

    def test_every_named_shelf_points_at_a_real_shelf_path(self):
        for key in D.SHELF_TERMS:
            self.assertIn("/", key, key)
            self.assertFalse(key.startswith("gift-cards/"), key)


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
