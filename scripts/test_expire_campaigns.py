"""A Creator campaign stops counting on its own end date.

30 December. Nothing checked these dates. IT Cosmetics ended on 17 December
and was still treated as a live 30% campaign thirteen days later; eight more
were due to end on 31 December with nothing watching; 21 had no end date at
all and could never expire.

The rate is never shown to a shopper, so an expired campaign does not lie to
anyone browsing. It lies to US -- we believe a product earns 30% when it earns
3%, and push the wrong brands on the strength of it.
"""
import datetime as dt
import importlib.util
import json
import pathlib
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "expire", ROOT / "scripts" / "expire-campaigns.py")
E = importlib.util.module_from_spec(spec)
spec.loader.exec_module(E)


def day(offset):
    return (dt.datetime.now(dt.timezone.utc)
            + dt.timedelta(days=offset)).strftime("%Y-%m-%d")


class ReadingDates(unittest.TestCase):
    def test_a_real_date_parses(self):
        self.assertIsNotNone(E.parse("2027-01-03"))

    def test_a_missing_date_is_none_not_a_guess(self):
        """21 campaigns have no date. Inventing one would be inventing a fact
        about someone else's brand agreement."""
        for empty in ("", "   ", None):
            self.assertIsNone(E.parse(empty))

    def test_a_broken_date_is_none_not_a_crash(self):
        self.assertIsNone(E.parse("whenever"))


class States(unittest.TestCase):
    """Run the real script over a temporary file and read back the states."""

    def run_on(self, campaigns):
        tmp = pathlib.Path(tempfile.mkdtemp())
        f = tmp / "amazon-campaigns.json"
        f.write_text(json.dumps(campaigns))
        old_c, old_r = E.CAMPAIGNS, E.REPORT
        E.CAMPAIGNS, E.REPORT = f, tmp / "campaign-status.json"
        try:
            E.main()
            return json.loads(f.read_text()), json.loads(E.REPORT.read_text())
        finally:
            E.CAMPAIGNS, E.REPORT = old_c, old_r

    def test_a_past_date_ends_the_campaign(self):
        out, rep = self.run_on([{"brand": "Gone", "rate": 30,
                                 "ends": day(-13), "products": []}])
        self.assertEqual(out[0]["status"], "ended")
        self.assertEqual(rep["counts"]["ended"], 1)

    def test_an_ended_campaign_records_when(self):
        out, _ = self.run_on([{"brand": "Gone", "rate": 30,
                               "ends": day(-1), "products": []}])
        self.assertIn("ended_on", out[0])

    def test_a_date_inside_a_week_warns(self):
        out, rep = self.run_on([{"brand": "Soon", "rate": 20,
                                 "ends": day(3), "products": []}])
        self.assertEqual(out[0]["status"], "ending")
        self.assertEqual(rep["counts"]["ending"], 1)

    def test_a_far_date_is_left_running(self):
        out, _ = self.run_on([{"brand": "Fine", "rate": 25,
                               "ends": day(90), "products": []}])
        self.assertEqual(out[0]["status"], "running")

    def test_no_date_is_reported_but_never_guessed(self):
        out, rep = self.run_on([{"brand": "Undated", "rate": 15,
                                 "products": []}])
        self.assertNotIn("status", out[0], "an undated campaign was given a state")
        self.assertNotIn("ends", out[0], "an end date was invented")
        self.assertEqual(rep["counts"]["noEndDate"], 1)

    def test_nothing_is_ever_deleted(self):
        """An ended campaign keeps its products: that record is how MJ decides
        which brands are worth re-accepting."""
        out, _ = self.run_on([{"brand": "Gone", "rate": 30, "ends": day(-5),
                               "products": [["B000000001", "A thing"]]}])
        self.assertEqual(len(out), 1)
        self.assertEqual(len(out[0]["products"]), 1)


class TouchesNothingOutside(unittest.TestCase):
    def test_it_does_not_call_amazon(self):
        """The whole point: it runs at night, when no browser is signed in."""
        src = (ROOT / "scripts" / "expire-campaigns.py").read_text()
        for forbidden in ("urllib", "requests", "amazon.com", "paapi", "fetch("):
            self.assertNotIn(forbidden, src)


if __name__ == "__main__":
    unittest.main()
