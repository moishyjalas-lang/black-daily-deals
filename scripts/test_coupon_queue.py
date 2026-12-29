"""The coupon reader must see more than the first thousand products.

29 Dec. The reader asked PostgREST for PER_RUN * 6 candidates -- 5,400 --
and PostgREST sent 1,000, because that is its hard ceiling and it does not
mention it. No error, no warning, a green run every time.

What that meant in practice: 17,434 Amazon products were 15%+ off, the
reader chose its 900 reads from the top 1,000 of them by discount, and so
it re-read the same products for days while 94% of what qualified had never
been checked once. The coupon count sat near 30 and looked like Amazon
having few coupons. It was this.

Two things are held here: that the query pages, and that paging is stable.
"""
import pathlib
import re

READER = pathlib.Path(__file__).resolve().parent / "fetch-amazon-coupons.py"


def _source():
    return READER.read_text(encoding="utf-8")


def test_the_candidate_query_pages():
    """One request can never return more than 1,000 rows, so it must loop."""
    src = _source()
    body = src.split("def live_and_wanted")[1].split("\ndef ")[0]
    assert "offset=" in body, \
        "the candidate query does not page; PostgREST will cap it at 1,000"
    assert re.search(r"while\s+len\(rows\)\s*<", body), \
        "no loop over pages in the candidate query"


def test_paging_order_is_deterministic():
    """Ordering by discount alone is not a total order.

    Thousands of products share a discount. With offset paging and a
    non-unique sort, one row comes back on two pages and another is skipped:
    6,000 rows arrived as 5,782 unique before external_id was added.
    """
    src = _source()
    body = src.split("def live_and_wanted")[1].split("\ndef ")[0]
    assert "external_id.asc" in body or "external_id.desc" in body, \
        "paging has no unique tiebreaker, so pages overlap and skip rows"


def test_the_fifteen_percent_floor_is_still_on_the_query():
    """Widening the pool must not have widened it past the floor."""
    body = _source().split("def live_and_wanted")[1].split("\ndef ")[0]
    assert "discount=gte.15" in body, \
        "the candidate query no longer asks Amazon's 15% floor of the data"


def test_a_partial_read_is_used_rather_than_thrown_away():
    """If page four fails, the three pages already in hand are still worth
    reading. Only an empty result skips the run."""
    body = _source().split("def live_and_wanted")[1].split("\ndef ")[0]
    assert "if not rows:" in body, \
        "a failure part-way through paging discards the pages already fetched"


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
    print("  coupon queue: pages, stable order, floor kept, partials used")
