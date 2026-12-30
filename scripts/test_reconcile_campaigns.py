"""Our campaign file agrees with Amazon's own Active list.

30 December. Amazon listed 19 active campaigns; our file held 40, and every
one of the 21 undated rows turned out to be in the 21 that were over. That is
why nothing could ever expire them.

The first attempt used sync-campaigns.py against the live list. It refuses to
guess when a brand has several rows on one shelf -- correct when ADDING -- so
it added a second Shark row at 25% beside the stale 18% one and turned 40
campaigns into 47. Reverted, and this was written instead.

Reconciling rests on a fact that adding does not have: Amazon's Active list is
the WHOLE truth about what is active. A brand absent from it is not active.
"""
import importlib.util
import json
import pathlib
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "reconcile", ROOT / "scripts" / "reconcile-campaigns.py")
R = importlib.util.module_from_spec(spec)
spec.loader.exec_module(R)


class Harness(unittest.TestCase):
    def run_on(self, ours, live):
        tmp = pathlib.Path(tempfile.mkdtemp())
        c, l = tmp / "c.json", tmp / "l.json"
        c.write_text(json.dumps(ours))
        l.write_text(json.dumps(live))
        old = R.CAMPAIGNS
        R.CAMPAIGNS = c
        try:
            code = R.main(["reconcile", str(l)])
            return code, json.loads(c.read_text())
        finally:
            R.CAMPAIGNS = old


class AmazonIsTheTruth(Harness):
    def test_a_brand_not_on_the_active_list_is_retired(self):
        _, out = self.run_on(
            [{"brand": "IT Cosmetics", "rate": 30, "products": []}],
            [{"brand": "Shark", "rate": 25, "ends": "2027-01-13"}])
        self.assertEqual(out[0]["status"], "ended")
        self.assertEqual(out[0]["ended_reason"], "not on Amazon's Active list")

    def test_a_stale_rate_is_corrected(self):
        _, out = self.run_on(
            [{"brand": "Shark", "rate": 18, "products": []}],
            [{"brand": "Shark", "rate": 25, "ends": "2027-01-13"}])
        self.assertEqual(out[0]["rate"], 25)

    def test_a_missing_end_date_is_filled_from_amazon(self):
        _, out = self.run_on(
            [{"brand": "KIKO Milano", "rate": 15, "products": []}],
            [{"brand": "KIKO Milano", "rate": 40, "ends": "2026-12-31"}])
        self.assertEqual(out[0]["ends"], "2026-12-31")
        self.assertEqual(out[0]["rate"], 40)

    def test_every_row_of_a_brand_is_corrected_not_duplicated(self):
        """The bug this replaced: four Dream Pairs rows became five."""
        ours = [{"brand": "Dream Pairs", "rate": 10, "products": []}
                for _ in range(4)]
        _, out = self.run_on(
            ours, [{"brand": "Dream Pairs", "rate": 15, "ends": "2026-12-31"}])
        self.assertEqual(len(out), 4, "rows were added instead of corrected")
        self.assertTrue(all(r["rate"] == 15 for r in out))


class RefusesToGuess(Harness):
    def test_two_rates_for_one_brand_stops_the_run(self):
        """Matching per brand is only safe while a brand has one rate."""
        code, out = self.run_on(
            [{"brand": "Shark", "rate": 18, "products": []}],
            [{"brand": "Shark", "rate": 25, "ends": "2027-01-13"},
             {"brand": "Shark", "rate": 30, "ends": "2027-02-01"}])
        self.assertEqual(code, 1, "it picked a rate instead of refusing")
        self.assertEqual(out[0]["rate"], 18, "the file was changed anyway")


class NothingIsLost(Harness):
    def test_a_retired_campaign_keeps_its_products(self):
        _, out = self.run_on(
            [{"brand": "Gone", "rate": 30,
              "products": [["B000000001", "A thing"]]}],
            [{"brand": "Shark", "rate": 25, "ends": "2027-01-13"}])
        self.assertEqual(len(out[0]["products"]), 1)

    def test_it_reaches_no_network(self):
        src = (ROOT / "scripts" / "reconcile-campaigns.py").read_text()
        for forbidden in ("urllib.request", "requests.", "fetch("):
            self.assertNotIn(forbidden, src)


if __name__ == "__main__":
    unittest.main()
