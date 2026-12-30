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
    def test_pressing_it_fires_mjs_celebration(self):
        self.assertIn("celebrate(tag)", BLOCK)

    def test_celebrate_exists_and_is_his_full_effect(self):
        body = JS[JS.index("function celebrate(btn)"):][:1600]
        self.assertIn("fxConfetti", body)
        self.assertIn("fxCoins", body)


class ChipIsNotAnAnchor(unittest.TestCase):
    """The card is already an <a> to Amazon. An <a> inside an <a> is invalid,
    and the first build of this fix did exactly that -- then silently stayed a
    span, because it looked for an anchor INSIDE a card that was the anchor."""

    def test_it_is_always_a_span(self):
        self.assertIn("var tag = d.createElement('span');", BLOCK)
        self.assertNotIn("createElement(clipHref", BLOCK)

    def test_the_click_is_allowed_to_reach_the_card(self):
        """Stopping it would strand the shopper: the card is what opens Amazon."""
        handler = BLOCK[BLOCK.index("addEventListener('click'"):][:400]
        # the comment inside it names both on purpose; test the CODE
        code = re.sub(r"/\*.*?\*/", "", handler, flags=re.S)
        self.assertNotIn("stopPropagation", code)
        self.assertNotIn("preventDefault", code)


class ChipNeverClaimsACode(unittest.TestCase):
    def test_it_is_not_a_copy_button(self):
        """No data-coupon: that attribute is what copyCoupon() reads."""
        self.assertNotIn("data-coupon", BLOCK)

    def test_it_does_not_open_the_copied_banner(self):
        """That artwork says a code is ready to paste. There is no code."""
        self.assertNotIn("couponPopup", BLOCK)


class LooksUnchanged(unittest.TestCase):
    """The chip's look is MJ's artwork. Making it pressable may add a cursor
    and nothing else -- no colour, size, gradient or spacing."""

    def test_it_says_it_can_be_pressed(self):
        self.assertIn(".ebf-coupon-clip{ cursor:pointer; }", CSS)

    def test_the_press_styling_touches_nothing_visual(self):
        rule = re.search(r"\.ebf-coupon-clip\{ cursor:pointer; \}", CSS)
        self.assertIsNotNone(rule, "the cursor rule is missing")
        hover = re.search(r"\.ebf-coupon-clip:hover\{([^}]*)\}", CSS)
        self.assertIsNotNone(hover)
        for banned in ("color", "background", "font-size", "padding",
                       "border-radius", "border:"):
            self.assertNotIn(banned, hover.group(1))


if __name__ == "__main__":
    unittest.main()
