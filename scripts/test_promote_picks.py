#!/usr/bin/env python3
"""The date beside an eBay price must be the day the listing was really seen."""
import importlib.util
import io
import pathlib
import sys
import unittest
import urllib.error
from unittest import mock

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
spec = importlib.util.spec_from_file_location("promote", HERE / "promote-picks.py")
promote = importlib.util.module_from_spec(spec)
spec.loader.exec_module(promote)

NAMES = ("Alpha", "Bravo", "Delta", "Echo", "Golf")
KINDS = ("Coffee Maker", "Blender", "Toaster", "Microwave", "Espresso Machine")


def rows(**extra):
    return [{"category": "appliances", "item_id": str(1000 + 10 * i + j),
             "title": f"{a} {k} Stainless Steel", "price": "$50.00",
             "image_id": "abc", "units_sold": 1, "discount_shown": False, **extra}
            for i, a in enumerate(NAMES) for j, k in enumerate(KINDS)]


def http_error(code, body):
    return urllib.error.HTTPError("u", code, "x", {}, io.BytesIO(body))


def written(inbox):
    with mock.patch.object(promote, "fetch_inbox", return_value=inbox), \
         mock.patch.object(promote, "write_json") as out:
        promote.main()
    return out.call_args[0][1]


class CheckedDate(unittest.TestCase):
    def test_uses_the_day_it_was_collected(self):
        day = (promote.date.today() - promote.timedelta(days=2)).isoformat()
        picks = written(rows(collected_at=day + "T18:00:00+00:00"))
        self.assertEqual({p["checked"] for p in picks}, {day})

    def test_listings_older_than_the_limit_are_not_shown(self):
        # MJ, 1 Jan 2027: a month-old eBay price is not shown at all.
        old = (promote.date.today() - promote.timedelta(days=promote.MAX_AGE_DAYS + 1)).isoformat()
        self.assertEqual(written(rows(collected_at=old + "T18:00:00+00:00")), [])

    def test_unknown_date_cannot_prove_it_is_fresh(self):
        self.assertEqual(written(rows()), [])

    def test_view_without_the_column_still_works(self):
        missing = http_error(400, b'column collected_at does not exist')
        with mock.patch.object(promote, "read_view", side_effect=[missing, rows()]):
            self.assertEqual(len(promote.fetch_inbox()), 25)

    def test_other_failures_still_stop_the_run(self):
        for err in (http_error(500, b"down"), http_error(400, b"bad range")):
            with mock.patch.object(promote, "read_view", side_effect=[err]):
                with self.assertRaises(SystemExit):
                    promote.fetch_inbox()


if __name__ == "__main__":
    unittest.main()
