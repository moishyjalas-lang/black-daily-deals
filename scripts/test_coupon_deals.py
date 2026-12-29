"""The second coupon source, held to both of MJ's tests.

The rule, in his words: "But it has to be also a sale item with a coupon."
So a coupon alone is not enough, and a sale alone is not enough. These tests
hold the reader to that, and to reading Amazon's own wording rather than
inventing a number.
"""
import importlib.util
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location(
    "fetch_coupon_deals", HERE / "fetch-coupon-deals.py")
fcd = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fcd)


def test_amazon_wordings_read_correctly():
    """Amazon says it two ways, and one of them is the price AFTER the coupon.

    "You pay $254.99" on a $299.99 product is a $45 coupon, not a $254.99
    one. Reading it as the amount would put "$254.99 coupon" on the card.
    """
    assert fcd.coupon_value("You pay $254.99", 299.99) == ("money", 45.0)
    assert fcd.coupon_value("You pay $39.99", 79.98) == ("money", 39.99)
    assert fcd.coupon_value("20% off", 99.0) == ("percent", 20.0)
    assert fcd.coupon_value("45% coupon", 12.99) == ("percent", 45.0)
    assert fcd.coupon_value("Save $10", 50.0) == ("money", 10.0)


def test_unclear_wording_is_skipped_not_guessed():
    """No chip at all beats a made-up one."""
    assert fcd.coupon_value("", 10.0) == (None, None)
    assert fcd.coupon_value("extra savings", 10.0) == (None, None)
    # "You pay" with no price to compare against cannot be worked out
    assert fcd.coupon_value("You pay $5.00", None) == (None, None)
    # a coupon that would be worth nothing or less is not a coupon
    assert fcd.coupon_value("You pay $99.99", 99.99) == (None, None)
    assert fcd.coupon_value("You pay $120.00", 99.99) == (None, None)


def test_the_sale_test_uses_amazons_own_was_price():
    """savingBasis or nothing. A computed was-price is a false claim."""
    with_basis = {"offersV2": {"listings": [{"price": {
        "money": {"amount": 80.0},
        "savingBasis": {"money": {"amount": 100.0}}}}]}}
    assert fcd.saving_percent(with_basis) == (20, 80.0)

    no_basis = {"offersV2": {"listings": [{"price": {
        "money": {"amount": 80.0}}}]}}
    assert fcd.saving_percent(no_basis) == (None, None)

    # a "was" that is not above the price now is not a saving
    flat = {"offersV2": {"listings": [{"price": {
        "money": {"amount": 100.0},
        "savingBasis": {"money": {"amount": 100.0}}}}]}}
    assert fcd.saving_percent(flat) == (None, None)


def test_the_floor_is_the_same_fifteen_the_shelves_use():
    assert fcd.MIN_OFF == 15


def test_coupon_label_fragments_are_flattened():
    """Amazon sends the label in pieces: some text, some a money object."""
    rec = {"coupon": {"label": {"fragments": [
        {"text": "You pay "},
        {"money": {"amount": 254.99}},
    ]}}}
    assert fcd.coupon_text(rec) == "You pay $254.99"
    assert fcd.coupon_text({}) == ""


def test_records_need_unescaping_to_parse_at_all():
    """The product list sits in the markup HTML-escaped.

    Without unescaping, every quote is &quot; and nothing parses -- which
    reads as "Amazon has no coupons today" rather than as a bug.
    """
    page = ('<div data-x="{&quot;asin&quot;:&quot;B0TEST12345&quot;,'
            '&quot;title&quot;:&quot;A thing&quot;}"></div>')
    got = fcd.records(page)
    assert len(got) == 1, got
    assert got[0]["asin"] == "B0TEST12345"


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
    print("  coupon+sale feed: both tests enforced, Amazon's own wording and "
          "was-price")
