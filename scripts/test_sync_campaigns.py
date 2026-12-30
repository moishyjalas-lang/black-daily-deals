"""A campaign read from the browser becomes real cards, with no invented facts.

30 December. Measured before this was written:

    459 campaign products on file
     61 had a live price
    398 were a brand-name tile -- no photo, no price, because they were stored
        as text and never entered the price feed
     21 campaigns had no end date, so nothing could ever expire them

These hold the two things that must not slip: every ASIN reaches the price
feed, and nothing is ever filled in with a guess.
"""
import importlib.util
import json
import pathlib
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "sync", ROOT / "scripts" / "sync-campaigns.py")
S = importlib.util.module_from_spec(spec)
spec.loader.exec_module(S)


class Harness(unittest.TestCase):
    def sync(self, existing, incoming, seed=None):
        tmp = pathlib.Path(tempfile.mkdtemp())
        c, s, i = tmp / "c.json", tmp / "s.json", tmp / "i.json"
        c.write_text(json.dumps(existing))
        s.write_text(json.dumps({"asins": seed or []}))
        i.write_text(json.dumps(incoming))
        old = S.CAMPAIGNS, S.SEED
        S.CAMPAIGNS, S.SEED = c, s
        try:
            S.main(["sync", str(i)])
            return json.loads(c.read_text()), json.loads(s.read_text())["asins"]
        finally:
            S.CAMPAIGNS, S.SEED = old


class EveryAsinReachesThePriceFeed(Harness):
    def test_a_new_campaigns_products_go_into_the_feed(self):
        """The 398 bug: stored as text, never fed to the price engine."""
        _, seed = self.sync([], [{
            "brand": "Shark", "rate": 25, "ends": "2027-01-13",
            "dept": "appliances", "sub": "Vacuums Floor Care",
            "products": [["B01N5RCDSZ", "Shark Navigator"]]}])
        self.assertEqual([r["asin"] for r in seed], ["B01N5RCDSZ"])
        self.assertEqual(seed[0]["category"], "appliances")

    def test_products_already_on_file_are_backfilled_too(self):
        """Campaigns that predate this script still get their ASINs fed."""
        old = [{"brand": "Clinique", "rate": 30, "dept": "beauty",
                "sub": "Skincare", "products": [["B00OLD00001", "A serum"]]}]
        _, seed = self.sync(old, [])
        self.assertIn("B00OLD00001", [r["asin"] for r in seed])

    def test_no_shelf_means_no_feed_entry(self):
        """Without a department there is no honest place to put it."""
        _, seed = self.sync([], [{"brand": "X", "rate": 10,
                                  "products": [["B00NOSHELF", "A thing"]]}])
        self.assertEqual(seed, [])

    def test_an_asin_is_never_added_twice(self):
        seed = [{"asin": "B01N5RCDSZ", "category": "appliances",
                 "subcategory": "Vacuums Floor Care"}]
        _, out = self.sync([], [{
            "brand": "Shark", "rate": 25, "dept": "appliances",
            "sub": "Vacuums Floor Care",
            "products": [["B01N5RCDSZ", "Shark Navigator"]]}], seed)
        self.assertEqual(len(out), 1)


class NothingIsInvented(Harness):
    def test_a_campaign_with_no_end_date_gets_none(self):
        out, _ = self.sync([], [{"brand": "Undated", "rate": 15,
                                 "dept": "beauty", "sub": "Skincare",
                                 "products": []}])
        self.assertNotIn("ends", out[0], "an end date was invented")

    def test_a_real_date_fills_in_an_undated_campaign(self):
        """The 21: the date exists on Amazon, we just never captured it."""
        old = [{"brand": "KIKO Milano", "rate": 15, "dept": "beauty",
                "sub": "Makeup", "products": []}]
        out, _ = self.sync(old, [{"brand": "KIKO Milano", "rate": 15,
                                  "ends": "2027-02-01", "dept": "beauty",
                                  "sub": "Makeup", "products": []}])
        self.assertEqual(len(out), 1, "a duplicate campaign was created")
        self.assertEqual(out[0]["ends"], "2027-02-01")

    def test_it_reaches_no_network(self):
        src = (ROOT / "scripts" / "sync-campaigns.py").read_text()
        for forbidden in ("urllib.request", "requests.", "fetch("):
            self.assertNotIn(forbidden, src)


class KeepsCampaignsApart(Harness):
    def test_four_dream_pairs_campaigns_stay_four(self):
        """Brand alone is not identity: there are four of these on file."""
        inc = [{"brand": "Dream Pairs", "rate": 10, "ends": "2026-12-31",
                "dept": "shoes", "sub": "Women s Shoes", "products": []},
               {"brand": "Dream Pairs", "rate": 10, "ends": "2026-12-31",
                "dept": "shoes", "sub": "Men s Shoes", "products": []}]
        out, _ = self.sync([], inc)
        self.assertEqual(len(out), 2)


class TheSiteRulesStillApply(Harness):
    def test_an_unfit_product_never_gets_through(self):
        out, seed = self.sync([], [{
            "brand": "X", "rate": 10, "dept": "tools", "sub": "Hand Tools",
            "products": [["B00GOODONE", "A claw hammer"],
                         ["B00BADONE11", "Smith & Wesson handgun"]]}])
        titles = [t for _, t in out[0]["products"]]
        self.assertIn("A claw hammer", titles)
        self.assertNotIn("Smith & Wesson handgun", titles)

    def test_a_malformed_asin_is_dropped(self):
        out, _ = self.sync([], [{
            "brand": "X", "rate": 10, "dept": "tools", "sub": "Hand Tools",
            "products": [["not-an-asin", "A thing"]]}])
        self.assertEqual(out[0]["products"], [])



class CorrectsInsteadOfDuplicating(Harness):
    """Read live on 30 Dec: Amazon's dates and rates had moved under us."""

    def test_a_moved_end_date_corrects_the_same_row(self):
        old = [{"brand": "Levoit", "rate": 20, "ends": "2027-01-03",
                "dept": "appliances", "sub": "Heating Cooling Air",
                "products": []}]
        out, _ = self.sync(old, [{"brand": "Levoit", "rate": 20,
                                  "ends": "2027-02-02",
                                  "dept": "appliances",
                                  "sub": "Heating Cooling Air",
                                  "products": []}])
        self.assertEqual(len(out), 1, "a duplicate campaign was created")
        self.assertEqual(out[0]["ends"], "2027-02-02")

    def test_a_corrected_rate_sticks(self):
        old = [{"brand": "Dream Pairs", "rate": 10, "ends": "2026-12-31",
                "dept": "shoes", "sub": "Boots", "products": []}]
        out, _ = self.sync(old, [{"brand": "Dream Pairs", "rate": 15,
                                  "ends": "2026-12-31", "dept": "shoes",
                                  "sub": "Boots", "products": []}])
        self.assertEqual(out[0]["rate"], 15)

    def test_several_campaigns_on_one_shelf_are_not_merged(self):
        """Four Dream Pairs campaigns share a shelf. Guessing which one a
        read belongs to would be inventing a fact, so it becomes its own."""
        old = [{"brand": "Dream Pairs", "rate": 15, "ends": "2026-12-31",
                "dept": "shoes", "sub": "Boots", "products": []},
               {"brand": "Dream Pairs", "rate": 15, "ends": "2026-12-31",
                "dept": "shoes", "sub": "Boots", "products": []}]
        out, _ = self.sync(old, [{"brand": "Dream Pairs", "rate": 15,
                                  "ends": "2027-03-01", "dept": "shoes",
                                  "sub": "Boots", "products": []}])
        self.assertEqual(len(out), 3, "an ambiguous match was guessed")

if __name__ == "__main__":
    unittest.main()
