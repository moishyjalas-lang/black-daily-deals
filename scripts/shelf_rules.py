"""The rules that decide which shelf a product belongs on.

One definition, used by scripts/stamp-product-types.py (which stores each
product's shelves in catalog_items) and by discovery. Moved here on 31 Dec
2026 from build-amazon-subcats.py, which wrote data/amazon-subcats.json -- a
list of ASINs per shelf rebuilt from that day's discounts -- and is retired:
shelf pages now read deals_live live, so that list went stale and nothing
needed it.

A shelf matches a title when every meaningful word of the shelf's slug is in
it (plural tolerated), within Amazon's own department for the product. Shelves
named "A & B" also match on A or on B when the part is specific (see
stamp-product-types.py).
"""
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent

# Shelves this small read as a fault, not a shelf; their band hides itself.
MIN_PER_SHELF = 6

GENERIC = {
    "other", "misc", "miscellaneous", "accessories", "more", "all", "general",
    "supplies", "essentials", "parts", "sets", "kits", "items", "products",
    "gifts", "deals", "new", "best", "top", "sale", "clearance", "featured",
}

# Words that are noise inside a slug: they never help identify a product and
# their presence would make the all-words rule impossible to satisfy.

STOP = {"and", "or", "for", "the", "with", "a", "an", "of", "in", "to", "s"}


def shelves():
    """Every subcategory shelf on disk, as (dept, slug).

    Read from the filesystem rather than from a list in code, so a shelf MJ
    adds tomorrow is picked up without anyone remembering to edit this file.
    """
    out = []
    for dept_dir in sorted((ROOT / "deals").glob("*/")):
        if not dept_dir.is_dir():
            continue
        dept = dept_dir.name
        for sub_dir in sorted(dept_dir.glob("*/")):
            if sub_dir.is_dir() and (sub_dir / "index.html").exists():
                out.append((dept, sub_dir.name))
    return out


def slugify(text):
    """A subcategory name as it is spelled on disk.

    The same rule the shelves were created with: "Women's Shoes" is the
    directory women-s-shoes, apostrophe and all, not womens-shoes.
    """
    return re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")


def words_of(slug):
    """The meaningful words in a slug, or [] if there are none."""
    raw = [w for w in re.split(r"[-_]+", slug.lower()) if w]
    if not raw or any(w in GENERIC for w in raw):
        return []
    words = [w for w in raw if w not in STOP and len(w) >= 3]
    return words


def pattern_for(words):
    """All words must appear, each on a word boundary, plural tolerated.

    Returns a list of compiled patterns; a title must satisfy every one.
    'headsets' also matches 'headset', and 'headset' also matches 'headsets',
    because a feed writes either.
    """
    pats = []
    for w in words:
        stem = w[:-1] if w.endswith("s") and len(w) > 3 else w
        pats.append(re.compile(r"\b%ss?\b" % re.escape(stem), re.I))
    return pats
