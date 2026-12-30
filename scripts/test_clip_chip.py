"""The Amazon clip-coupon chip must be pressable, and must never claim a code.

MJ, 29 Dec: "there isn't even a coupon to copy over there. The whole effect
is gone."

He was right about what he saw. An Amazon clip coupon carries no code -- the
coupon is a tick-box on Amazon's own product page -- so the chip was built as
a plain <span> and was dead to the touch. His celebration fired on the 4 store
codes and on none of the 19 Amazon items that had a coupon.

The chip is now an <a> to the product on Amazon, with his full confetti-and-
coins celebration on press. These tests hold both halves of that: it must be
pressable, and it must still never offer to copy a code that does not exist.
"""
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
JS = (ROOT / "js" / "ebf-card.js").read_text()
CSS = (ROOT / "css" / "ebf-card.css").read_text()
BLOCK = JS[JS.index("var amz = amazonCoupon(card);"):][:3000]


class ChipIsPressable(unittest.TestCase):
    def test_it_is_a_link_when_there_is_a_url(self):
        self.assertIn("d.createElement(clipHref ? 'a' : 'span')", BLOCK)

    def test_it_opens_amazon_in_a_new_tab(self):
        self.assertIn("'target', '_blank'", BLOCK)

    def test_the_link_is_tagged_for_affiliate_rules(self):
        self.assertIn("nofollow sponsored noopener", BLOCK)

    def test_pressing_it_fires_mjs_celebration(self):
        self.assertIn("celebrate(tag)", BLOCK)

    def test_celebrate_exists_and_is_his_full_effect(self):
        body = JS[JS.index("function celebrate(btn)"):][:1600]
        self.assertIn("fxConfetti", body)
        self.assertIn("fxCoins", body)


class ChipNeverClaimsACode(unittest.TestCase):
    def test_it_is_not_a_copy_button(self):
        """No data-coupon: that attribute is what copyCoupon() reads."""
        self.assertNotIn("data-coupon", BLOCK)

    def test_it_does_not_open_the_copied_banner(self):
        """That artwork says a code is ready to paste. There is no code."""
        self.assertNotIn("couponPopup", BLOCK)


class LooksUnchanged(unittest.TestCase):
    def test_link_styling_only_removes_link_decoration(self):
        rule = re.search(r"a\.ebf-coupon-clip\{([^}]*)\}", CSS)
        self.assertIsNotNone(rule, "the <a> needs its own rule")
        body = rule.group(1)
        for banned in ("color", "background", "font-size", "padding", "border-radius"):
            self.assertNotIn(banned, body,
                             "the chip's look is MJ's; only link behaviour may be set")


if __name__ == "__main__":
    unittest.main()
