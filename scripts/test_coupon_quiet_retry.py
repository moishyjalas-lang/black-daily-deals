"""The coupon reader must not email MJ every two hours about Amazon.

24 Dec: Amazon reworded its coupon box, the reader found nothing on every
run, and returned 1 each time. Six failed-run emails in one morning for a
problem that is not ours. These tests pin the behaviour he asked for: wait
and look again, quietly, and say something once a day at most.
"""
import datetime as dt
import importlib.util
import json
import pathlib
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
spec = importlib.util.spec_from_file_location("fac", HERE / "fetch-amazon-coupons.py")
fac = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fac)


class BlindClock(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        fac.BLIND_FLAG = pathlib.Path(self.tmp.name) / "blind.json"

    def tearDown(self):
        self.tmp.cleanup()

    def test_no_flag_reads_as_fresh(self):
        since, alerted = fac.read_blind_flag()
        self.assertIsNone(since)
        self.assertFalse(alerted)

    def test_round_trip(self):
        t0 = dt.datetime(2026, 12, 24, 6, 0, tzinfo=dt.timezone.utc)
        fac.write_blind_flag(t0, False)
        since, alerted = fac.read_blind_flag()
        self.assertEqual(since, t0)
        self.assertFalse(alerted)

    def test_alerted_sticks(self):
        t0 = dt.datetime(2026, 12, 24, 6, 0, tzinfo=dt.timezone.utc)
        fac.write_blind_flag(t0, True)
        self.assertTrue(fac.read_blind_flag()[1])

    def test_clear(self):
        fac.write_blind_flag(dt.datetime.now(dt.timezone.utc), False)
        fac.clear_blind_flag()
        self.assertIsNone(fac.read_blind_flag()[0])

    def test_clear_is_safe_when_absent(self):
        fac.clear_blind_flag()   # must not raise

    def test_corrupt_flag_reads_as_fresh(self):
        fac.BLIND_FLAG.write_text("{not json", encoding="utf-8")
        self.assertIsNone(fac.read_blind_flag()[0])
        # a corrupt flag must not make the reader shout; it starts the clock over

    def test_threshold_is_a_full_day(self):
        self.assertEqual(fac.BLIND_ALERT_H, 24)

    def test_twelve_quiet_runs_before_one_word(self):
        """Runs every 2h, so 24h is twelve retries before a single alert."""
        self.assertGreaterEqual(fac.BLIND_ALERT_H / 2, 12)


if __name__ == "__main__":
    unittest.main(verbosity=2)
