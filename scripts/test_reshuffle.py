"""The homepage rail must actually reshuffle, and must never empty itself.

Two failures are possible here and only one of them is visible.

The invisible one happened first. EBF_CATALOG is {"cats": [{slug, name}]} --
a list. js/reshuffle.js read it as a map keyed by slug, got zero departments,
matched no products, and returned without touching the rail. The homepage
looked perfectly correct and simply never moved. Nothing in the console,
nothing in the gate, nothing on the page.

So this test reads the real js/catalog.js and the real js/reshuffle.js and
checks they agree about the shape, rather than trusting either on its own.
"""
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent
RESHUFFLE = ROOT / "js" / "reshuffle.js"
CATALOG_JS = ROOT / "js" / "catalog.js"


def test_catalog_is_still_a_list_of_cats():
    """If catalog.js ever changes shape, this is where it gets noticed."""
    src = CATALOG_JS.read_text(encoding="utf-8", errors="replace")
    i = src.find("EBF_CATALOG")
    assert i != -1, "EBF_CATALOG is gone from js/catalog.js"
    head = " ".join(src[i:i + 300].split())
    assert '"cats"' in head or "cats:" in head, \
        "EBF_CATALOG no longer exposes cats; reshuffle.js reads that key"
    assert '"slug"' in head or "slug:" in head, \
        "catalog entries no longer carry a slug"


def test_reshuffle_reads_that_shape_and_not_a_map():
    src = RESHUFFLE.read_text(encoding="utf-8", errors="replace")
    body = src[src.find("function deptNames("):src.find("function hourSeed(")]
    assert "cats" in body, \
        "deptNames() does not read EBF_CATALOG.cats -- it will find no " \
        "departments and the rail will silently never reshuffle"
    assert "Array.isArray" in body, \
        "deptNames() does not check it got a list; a shape change would " \
        "fail silently again"


def _code_only(src):
    """The script with its comments removed.

    Needed because this file's own explanation says the words it is looking
    for: the first version of the Math.random check matched the comment in
    reshuffle.js that says it deliberately does NOT use Math.random, and
    failed the gate on the strength of a sentence agreeing with it.
    """
    src = re.sub(r"/\*.*?\*/", "", src, flags=re.S)
    return re.sub(r"(?m)^\s*//.*$", "", src)


def test_the_seed_moves_with_the_hour_and_is_not_random():
    """Two shoppers loading the page a second apart must see the same rail."""
    src = RESHUFFLE.read_text(encoding="utf-8", errors="replace")
    body = src[src.find("function hourSeed("):src.find("function card(")]
    assert "getUTCHours" in body, "the seed does not change with the hour"
    assert "Math.random" not in _code_only(src), \
        "the rail must not be randomised per visitor; it rotates on the hour"


def test_it_refuses_to_empty_the_rail():
    """A homepage with yesterday's real deals beats an empty one."""
    src = RESHUFFLE.read_text(encoding="utf-8", errors="replace")
    body = src[src.find("function reshuffle("):src.find("function load(")]
    assert "MIN_CARDS" in body, \
        "nothing stops a short pick from wiping the rail"
    assert re.search(r"if\s*\(\s*!rail", body), \
        "reshuffle() does not check the rail exists before writing to it"


def test_the_rail_says_what_it_actually_does():
    """The page's own words have to match the code underneath them.

    The rail said "chosen fresh each day" for hours after it started
    reshuffling hourly. The opposite mistake is worse and nearly shipped:
    the Deal of the Day rail below it carries almost the same sentence and
    is NOT hourly, so changing both would have put a false claim on the
    homepage.
    """
    home = (ROOT / "index.html").read_text(encoding="utf-8", errors="replace")

    i = home.find('class="db-sub"')
    assert i != -1, "the Daily Bests strapline is gone"
    db = home[i:i + 240]
    assert "every hour" in db, \
        "the Daily Bests rail reshuffles hourly but does not say so"

    j = home.find('class="dotd-sub"')
    if j != -1:
        dotd = home[j:j + 240]
        assert "every hour" not in dotd, \
            "the Deal of the Day rail claims to be hourly; reshuffle.js only " \
            "replaces .db-rail, so that is a false claim"


def test_amazon_products_are_never_drawn_into_it():
    """Their images and prices are not ours to store."""
    body = RESHUFFLE.read_text(encoding="utf-8", errors="replace")
    pick = body[body.find("function pick("):body.find("function reshuffle(")]
    assert "'amazon'" in pick.lower(), \
        "pick() does not exclude Amazon products from the rail"


def test_an_unproven_saving_gets_no_badge():
    """A was-price we cannot prove is not shown as a saving."""
    body = RESHUFFLE.read_text(encoding="utf-8", errors="replace")
    pick = body[body.find("function pick("):body.find("function reshuffle(")]
    assert "proven" in pick, "pick() no longer separates proven savings"
    assert "was: proven ? wasRaw : null" in pick, \
        "an unproven was-price would be rendered as a real one"


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
    print("  reshuffle: reads the real catalogue shape, rotates hourly, "
          "never empties the rail")
