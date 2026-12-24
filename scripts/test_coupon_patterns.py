"""The coupon reader must see what a shopper sees, not the page's source.

24 Dec: the reader read 176 Amazon pages, found zero coupons, and reported
that Amazon had reworded its coupon box. Amazon had not. coupon_in() ran its
patterns against the RAW html and unescaped only the fragment it had already
matched, so a badge written with &nbsp; could never match -- \\s does not
match the seven characters "&nbsp;".

Every REAL case below is a shape Amazon is known to send. Every DECOY must
stay unmatched, because a false coupon on a card is worse than a missing one.
"""
import importlib.util
import pathlib
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
spec = importlib.util.spec_from_file_location("fac", HERE / "fetch-amazon-coupons.py")
fac = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fac)


REAL = [
    # plain, the shape that always worked
    ('<span>Apply $5 coupon</span>', 'money', 5.0),
    ('<span>Save $12.50 with coupon</span>', 'money', 12.5),
    ('<span>Save 20% with coupon</span>', 'percent', 20.0),
    ('<span>Apply 15% coupon</span>', 'percent', 15.0),
    # THE REGRESSION: non-breaking spaces, which is why it went blind
    ('<span>Apply&nbsp;$5&nbsp;coupon</span>', 'money', 5.0),
    ('<span>Save&nbsp;20%&nbsp;with&nbsp;coupon</span>', 'percent', 20.0),
    ('<span>Apply&#160;$7.25&#160;coupon</span>', 'money', 7.25),
    # a real non-breaking space character rather than the entity
    ('<span>Apply\u00a0$9\u00a0coupon</span>', 'money', 9.0),
    # thin and narrow spaces, which Amazon uses around currency
    ('<span>Apply\u2009$3.40\u2009coupon</span>', 'money', 3.4),
    ('<span>Save\u202f30%\u202fwith coupon</span>', 'percent', 30.0),
    # line breaks and indentation inside the badge markup
    ('<span>Apply\n          $4.00\n          coupon</span>', 'money', 4.0),
    # the "extra" variant
    ('<span>Save an extra $6 with coupon</span>', 'money', 6.0),
    ('<span>Save an extra 10% with coupon</span>', 'percent', 10.0),
    # US-prefixed currency
    ('<span>Apply US$8.99 coupon</span>', 'money', 8.99),
    # thousands separator
    ('<span>Apply $1,200 coupon</span>', 'money', 1200.0),
]

DECOYS = [
    'Coupons and deals',                      # a nav link
    'Save with coupon',                       # no number -- unquantifiable
    'coupon code required at checkout',       # not a clip coupon
    '<span>Clip coupon</span>',               # no amount
    'Terms apply. Coupon valid while stocks last.',
    'See all coupons',
]


class RealCoupons(unittest.TestCase):
    def test_every_real_shape_is_found(self):
        for html, kind, value in REAL:
            with self.subTest(html=html[:46]):
                text = fac.coupon_in(html)
                self.assertIsNotNone(text, "not matched at all")
                k, v = fac.amount_of(text)
                self.assertEqual(k, kind)
                self.assertAlmostEqual(v, value, places=2)

    def test_nbsp_entity_was_the_regression(self):
        """The exact case that made it go blind."""
        self.assertIsNotNone(fac.coupon_in('Apply&nbsp;$5&nbsp;coupon'))


class Decoys(unittest.TestCase):
    def test_decoys_stay_unmatched(self):
        for html in DECOYS:
            with self.subTest(html=html[:46]):
                self.assertIsNone(fac.coupon_in(html))


class Context(unittest.TestCase):
    def test_reports_wording_when_nothing_matched(self):
        doc = '<div class="x">Grab this coupon thing in a brand new wording we do not know</div>'
        out = fac.coupon_context(doc)
        self.assertTrue(out)
        self.assertIn('coupon', out[0].lower())

    def test_strips_tags(self):
        out = fac.coupon_context('<b>something</b> about a <i>coupon</i> here in the page')
        self.assertTrue(out)
        self.assertNotIn('<', out[0])

    def test_caps_at_three(self):
        doc = ' '.join('a coupon number %d in this page' % i for i in range(20))
        self.assertLessEqual(len(fac.coupon_context(doc)), 3)

    def test_quiet_when_no_coupon_word(self):
        self.assertEqual(fac.coupon_context('nothing of interest here at all'), [])


if __name__ == "__main__":
    unittest.main(verbosity=1)
