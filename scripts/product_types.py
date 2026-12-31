#!/usr/bin/env python3
"""What a product actually IS: crib, blender, dog bed, towel set.

WHY THIS EXISTS
---------------
classify.py answers "which department" and "which subcategory". Neither tells
a shopper what the thing is. Before this module the site had a `type` field
filled for 996 of 4,568 products, 948 of them "Perfume & Cologne", because the
only type rules ever written were for beauty. So "click crib, see our best
crib" could not be answered -- the data to answer it did not exist.

WHY NOT JUST MATCH KEYWORDS
---------------------------
Because it was tried and it failed, measurably. Counting products by searching
for a word anywhere in the title produced:

    "Cat Tree Tower ... Kitten Activity Center"   -> counted as a BABY TOY
    "Makeup Brush Set"                            -> counted as PET GROOMING
    "Russian Object 693 Armored Personnel Carrier"-> counted as a PET CRATE
    "Ninja ... Air Fryer with Thermometer"         -> counted as BABY BATH CARE

Every one of those is the same mistake: the matched word was not what the
product is. It was a word about the product's audience ("for Indoor Cats"), a
word for one part of it ("with Thermometer"), or a word that means something
else in another department ("Carrier").

THE FIX, IN ORDER
-----------------
1. TRAPS run first and can veto. A title carrying "1:18", "diecast" or
   "model kit" is a scale model, so only toy and collectible types may win --
   that is what stops the armoured personnel carrier.

2. THE HEAD SEGMENT. English puts the head noun before the qualifiers, so the
   title is cut at the first " for ", " with ", " w/ ", " compatible", " fits ",
   a dash or a pipe, and only the part BEFORE the cut can name the type. "Cat
   Tree Tower for Indoor Cats with Toy Ball" is matched on "Cat Tree Tower",
   where "toy" and "cats" no longer appear. Words after the cut describe who
   it is for or what comes with it, never what it is.

3. LONGEST PHRASE WINS, and a longer phrase beats a shorter one sitting inside
   it. "crib sheet" is longer than "crib", so a crib sheet is never a crib. On
   a tie the rightmost match wins, because the head noun comes last.

4. NEGATIVES are checked against the WHOLE title, not the head. A "Crib
   Mattress Protector" must be rejected as a crib even though the giveaway
   word sits past the cut.

5. THE DEPARTMENT GATE. A type only wins inside a department that permits it,
   so "monitor" cannot mean a computer display in the pets department.

6. NO ANSWER IS AN ANSWER. Anything unresolved returns None and goes to a
   review list. It is never pushed to the nearest type, because a quiet wrong
   answer on a "best crib" page is worse than a blank one.

WHAT THE STATUSES MEAN
----------------------
    ok           matched in the head segment and the department agrees.
                 Eligible for best-deal slots and plan sections.
    provisional  matched only past the cut, or the department is unknown.
                 Shows in browsing, never in a best-deal slot.
    None         no answer. Goes to review.

Run it against the real feed:
    python3 scripts/product_types.py            # self-test, then live coverage
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TYPES_FILE = ROOT / "data" / "product-types.json"

# ---------------------------------------------------------------------------
# Traps. These run before any type is considered and restrict which
# departments may supply the answer. Each is (name, regex, allowed departments).
# ---------------------------------------------------------------------------
TRAPS = [
    # A scale model of a thing is a model, not the thing. This is the rule that
    # keeps an armoured personnel carrier out of the pet crates.
    ("scale-model",
     re.compile(r"\b1[:/]\d{1,3}\b|\bdiecast\b|\bdie-cast\b|\bscale model\b"
                r"|\bmodel kit\b|\breplica\b|\bminiature\b", re.I),
     {"collectibles-art", "toys"}, "diecast-model"),
    # A toy version of a real product is a toy.
    ("toy-version",
     re.compile(r"\bplayset\b|\bpretend play\b|\bplay kitchen\b"
                r"|\bfor kids to\b|\btoy car seat\b", re.I),
     {"toys", "baby"}, None),
]

# Where the head noun stops and the qualifiers begin. Everything after the
# first of these is about audience, contents or compatibility -- never identity.
CUT = re.compile(
    r"\s+for\s+|\s+with\s+|\s+w/\s*|\s+compatible\b|\s+fits\b|\s+designed\s+for\b"
    r"|\s*[|/]\s*|\s+[-–—]\s+|,\s*", re.I)

# An accessory word after the matched phrase, inside the head segment, means
# this is a part FOR that product, not the product.
ACCESSORY_AFTER = re.compile(
    r"(?<![a-z0-9])(cover|covers|case|replacement|liner|liners|protector|sheet"
    r"|sheets|bag|mount|bracket|stand|filter|filters|strap|straps|tray|insert"
    r"|refill|refills|adapter|cable|cables|skin|decal|sticker|organizer"
    r"|attachment|accessory|accessories|kit for|parts|spare)(?![a-z0-9])", re.I)

# Things other products are MADE FOR. Only for these does "for <type>" mean
# "not a <type>". Measured 31 Dec on 39,000 titles: applied to every type the
# rule also stripped a dewormer "for Large Dogs ... Tablets", a roof rake "for
# Snow Removal" and elderberry syrup "with Vitamin C" -- purpose words, not
# hosts. Applied to these it removes DVD drives, speakers, bags and stands.
HOST_TYPES = {
    "laptop", "laptop-desktop", "desktop-computer", "tablet", "tablet-e-reader",
    "tablet-reader", "desk", "mirror", "luggage", "bag-luggage", "monitor",
    "printer", "camera", "game-console", "stroller", "notebook-paper",
}

# A connector shortly before the matched phrase: "for (pc or) laptop",
# "compatible with iphone", "fits most cars", "with laptop compartment".
FOR_BEFORE = re.compile(
    r"(?<![a-z0-9])(for|with|w/|compatible(\s+with)?|fits|designed\s+for|works\s+with)"
    r"(\s+[a-z0-9&'.-]+){0,3}\s+$", re.I)

# Dropped before matching: sizes, counts, measurements, model numbers.
NOISE = re.compile(
    r"\b\d+(\.\d+)?\s?(oz|ml|l|lb|lbs|kg|g|mg|ct|count|pack|pc|pcs|piece|pieces"
    r"|inch|in|ft|cm|mm|qt|quart|gal|gallon|w|watt|watts|v|volt|mah|gb|tb|mhz|ghz)\b"
    r"|\b\d+\s*[x×]\s*\d+\b|\(.*?\)|\[.*?\]|\bnew\b|\bbrand new\b", re.I)


# (department, subcategory lowercased) -> type. The merchant's own filing,
# used ONLY when the title names no type. Add an entry only where the
# subcategory can mean exactly one thing.
SUB_FALLBACK = {
    ("beauty", "fragrance"): "perfume",
    ("beauty", "skincare"): "moisturizer",
    ("health", "vitamins & supplements"): "vitamins",
    ("garden", "gardening"): "live-plant",
    ("collectibles-art", "games"): "board-game",
}


# (store, department) -> type, consulted LAST, only when the title and the
# subcategory have both failed.
#
# Some titles name nothing a reader could use. GameFly's film listings are
# literally "American Gangster" and "Belly (1998)" -- there is no word in them
# that says "film", and no dictionary can fix that. What IS known is that
# GameFly's books-department stock is films and its videogames-department stock
# is games. That is the merchant's own filing, the same class of evidence as
# the subcategory above, not a guess by us.
#
# An entry belongs here ONLY where a store's stock inside that one department
# is genuinely all one kind of thing. GameFly also sells statues, but those
# arrive in toys and collectibles, so they are untouched by these two rows.
STORE_FALLBACK = {
    ("gamefly", "books"): "movie",
    ("gamefly", "videogames"): "video-game",
    ("gamefly", "music"): "movie",
    ("abelssoft int", "computers"): "software",
}


def _load():
    d = json.loads(TYPES_FILE.read_text())
    types = d["types"]
    # Longest phrase first so a longer name is always tried before a shorter
    # one it contains. Built once at import, not per product.
    table = []
    for slug, spec in types.items():
        for phrase in spec["phrases"]:
            table.append((phrase.lower(), slug))
    table.sort(key=lambda r: -len(r[0]))
    compiled = {p: re.compile(r"(?<![a-z0-9])" + re.escape(p) + r"(?![a-z0-9])", re.I)
                for p, _ in table}
    return types, table, compiled


TYPES, PHRASE_TABLE, PHRASE_RE = _load()


def normalise(title: str) -> str:
    low = (title or "").lower()
    low = low.replace("&amp;", "&").replace("’", "'")
    low = NOISE.sub(" ", low)
    low = re.sub(r"[^a-z0-9&'\-–—|/,.:\s]", " ", low)
    return re.sub(r"\s+", " ", low).strip()


def head_segment(norm: str) -> str:
    """The part of the title that is allowed to name the product."""
    parts = CUT.split(norm, maxsplit=1)
    head = (parts[0] or "").strip()
    # A cut that leaves almost nothing means the separator was part of the name
    # ("3-in-1 ...", "Sheet, Fitted"). Fall back to the whole title rather than
    # matching on a fragment.
    return head if len(head) >= 6 else norm


def _matches(segment: str):
    """Every type phrase present, longest first, with its end position."""
    found = []
    for phrase, slug in PHRASE_TABLE:
        m = PHRASE_RE[phrase].search(segment)
        if m:
            found.append((len(phrase), m.end(), phrase, slug, m.start()))
    # longest phrase, then rightmost -- the head noun comes last in English
    found.sort(key=lambda r: (-r[0], -r[1]))
    return found


def _rejected(slug: str, full_norm: str) -> bool:
    for bad in TYPES[slug]["neg"]:
        if re.search(r"(?<![a-z0-9])" + re.escape(bad.lower()) + r"(?![a-z0-9])",
                     full_norm):
            return True
    return False


def classify_type(title: str, department: str | None = None,
                  subcategory: str | None = None, store: str | None = None):
    """Return {'type','name','status','reason'} or None when there is no answer.

    `department` is the slug classify.py already assigned and `subcategory` its
    second level. Passing them makes the answer stricter, never looser -- the
    department can only veto a type, and the subcategory is consulted only
    after the title has failed to name anything.
    """
    norm = normalise(title)
    if not norm:
        return None

    allowed = None
    trap_hit = None
    trap_default = None
    for name, rx, depts, fallback in TRAPS:
        if rx.search(norm):
            allowed, trap_hit, trap_default = depts, name, fallback
            break

    if department and allowed is not None and department not in allowed:
        # The feed's department and the trap disagree: a human decides.
        return None

    head = head_segment(norm)
    for segment, status in ((head, "ok"), (norm, "provisional")):
        for _, end, phrase, slug, start in _matches(segment):
            spec = TYPES[slug]
            if _rejected(slug, norm):
                continue
            # "DVD Drive ... for Laptop", "Speakers for PC or Laptop",
            # "Backpack with Laptop Compartment": a type named only AFTER a
            # connector is what the product is FOR, not what it IS. The head
            # pass never sees this (CUT stops there); the whole-title pass
            # did, and filed DVD drives and speakers as laptops (31 Dec).
            if (slug in HOST_TYPES and segment is not head
                    and FOR_BEFORE.search(segment[:start])):
                continue
            # a part FOR this thing, not this thing
            tail = head[end:] if segment is head else ""
            if tail and ACCESSORY_AFTER.search(tail):
                continue
            if allowed is not None and not (set(spec["depts"]) & allowed):
                continue
            if department and department not in spec["depts"]:
                continue
            if not department:
                status = "provisional"
            return {"type": slug, "name": spec["name"], "status": status,
                    "reason": f"matched '{phrase}'"
                              + (f", trap {trap_hit}" if trap_hit else "")}

    # A trap fired but nothing in the dictionary matched. "Armored Personnel
    # Carrier 1:72" names no type we hold, yet "1:72" settles what it is.
    if trap_default and (not department or department in TYPES[trap_default]["depts"]):
        return {"type": trap_default, "name": TYPES[trap_default]["name"],
                "status": "ok", "reason": f"trap {trap_hit} with no phrase match"}

    # The title named nothing. Fall back to the merchant's own filing.
    slug = SUB_FALLBACK.get((department or "", (subcategory or "").strip().lower()))
    if slug and not _rejected(slug, norm):
        if allowed is None or set(TYPES[slug]["depts"]) & allowed:
            return {"type": slug, "name": TYPES[slug]["name"], "status": "ok",
                    "reason": f"merchant filed it under {department}/{subcategory}"}

    # Last: what this shop sells in this department.
    slug = STORE_FALLBACK.get(((store or "").strip().lower(), department or ""))
    if slug and not _rejected(slug, norm):
        if allowed is None or set(TYPES[slug]["depts"]) & allowed:
            return {"type": slug, "name": TYPES[slug]["name"], "status": "ok",
                    "reason": f"everything {store} sells in {department} is this"}
    return None


# ---------------------------------------------------------------------------
# Self-test. Every case here is a real failure this module was written to stop,
# or a real product title from our own feed. Run before shipping any edit to
# the dictionary or the rules.
# ---------------------------------------------------------------------------
GOLDEN = [
    # (title, department, expected type or None)
    # 31 Dec: accessories FOR a laptop were filed as laptops
    ("BUNUD Ultra-Slim External CD DVD Drive, Plug & Play for Laptop Windows", "computers", None),
    ("Amazon Basics Stereo 2.0 Speakers for PC or Laptop with Volume Control", "computers", None),
    ("msi Cyborg 15 15.6\" FHD 144Hz Gaming Laptop, Intel Core 7-240H", "computers", "laptop"),
    ("HP 14'' Ultra Laptop 2027 Edition with 1-Year Office 365", "computers", "laptop"),
    ("Cat Tree Tower 70\" Multi-Level Kitten Activity Center", "pets", "cat-tree"),
    ("Makeup Brush Set for Foundation Blending", "beauty", "makeup-brush"),
    ("Russian (Object 693) Kurganets-25 Armored Personnel Carrier 1:72", "collectibles-art", "diecast-model"),
    ("Ninja DoubleStack XL Smart 10 Qt Air Fryer with Thermometer", "home", "air-fryer"),
    ("Floral Garden Watercolor Pink Linen 5-Piece Baby Crib Bedding Set", "baby", "crib-sheet"),
    ("Crib Mattress Protector Waterproof Fitted", "baby", None),
    ("Dog Grooming Brush for Shedding", "pets", "pet-grooming-brush"),
    # "Baby Car Seat" does not say infant or convertible, so the generic type
    # is the only honest answer from the title alone.
    ("Graco SnugRide SnugLock 35 LX Baby Car Seat", "baby", "child-car-seat"),
    ("Baby Stroller, Convertible Infant Stroller with Bassinet Mode", "baby", "stroller"),
    ("Blue Hydrangea Plant and Welcome Baby Lovepop Pop-Up Card", "garden", "live-plant"),
    ("Rexing BC500 Pro In-Car Baby Monitor/Car Cam 1080p IR Night Vision", "auto", "baby-monitor"),
    ("Vertiv NI30682 Geist rPDU Monitored", "computers", "surge-protector"),
    ("Lomani Cologne - 3.4 oz.", "beauty", "perfume"),
    # Click & Grow sells indoor grow kits of live herbs. This expected None
    # only while the dictionary had no phrase for it; live-plant is correct.
    ("Click & Grow Holiday Herb Bundle", "garden", "live-plant"),
    ("CoQ-10 Power Plex - 15 Capsules", "health", "vitamins"),
    ("Chief K1W220B Kontour Series Dynamic Wall Mount For Displays", "computers", "tv-mount"),
    ("Star Wars Instant Pot 6 qt Duo Pressure Cooker Mandalorian", "home", "slow-cooker"),
    ("BaBylissPRO Nano Titanium Oval Ionic Hot Air Brush Hair Dryer", "beauty", "hair-straightener"),
    ("Pediatric Elbow Immobilizer Splint and Arm Restraint for Kids", "health", None),
    ("TUBBZ Five Nights at Freddy's Circus Baby Mini Edition", "toys", None),
    ("40oz Tumblers Water Bottle Cups Ibiza Sunset", "home", "water-bottle"),
    ("Wireless Router AX3000 Mesh WiFi 6", "computers", "router"),
    ("Wood Router Table with Fence", "tools", None),
    ("Dog Bed Cover Replacement Washable", "pets", None),
    ("Elevated Dog Bed Orthopedic Memory Foam", "pets", "dog-bed"),
    # the clusters that made up most of the review pile
    ("Anker SOLIX E10 Battery Module (B6000) 2x B6000 Battery Module", "power", "home-battery"),
    ("Dell Latitude 7000 7440 14\" Notebook", "computers", "laptop"),
    ("10 ft Certified DisplayPort 1.2 Cable with Latches M/M", "computers", "network-cable"),
    ("APC AR8602A Cable Manager", "computers", "rack-gear"),
    ("ATP Electronics 06XFX7 Internal Solid State Drive", "computers", "internal-drive"),
    ("Anti-Embolism Stockings - Thigh-High Post Surgery Compression Socks", "health", "compression-socks"),
    ("Bicep Tendonitis Brace | Upper Arm, Tricep Compression Band", "health", "arm-brace"),
    ("CPAP Side Sleeper Pillow | Contoured Positional Wedge", "health", "wedge-pillow"),
    ("Rexing CCS to Tesla Charging Adapter", "auto", "ev-charging"),
    ("Rexing P2 FHD Body Camera 1080p Full HD With Type-C Port", "electronics", "body-camera"),
    ("GroundLuxe Grounding Sheet (Fitted) Beige / Queen", "home", "grounding-sheet"),
    ("GroundLuxe Eco-friendly Laundry Detergent Sheets", "home", "laundry-detergent"),
    ("5 Inch Pink Watercolor Orchid - FedEx", "garden", "live-plant"),
    ("Abelssoft Registry Cleaner 2025 | corrects Windows errors", "computers", "software"),
    # "Rexing Hard Travel Case Replacement" is an accessory and must stay unlabelled
    ("Rexing Hard Travel Case Replacement", "electronics", None),
]


def self_test(verbose=True):
    passed, failed = 0, []
    for row in GOLDEN:
        title, dept, want = row[0], row[1], row[2]
        store = row[3] if len(row) > 3 else None
        got = classify_type(title, dept, None, store)
        got_slug = got["type"] if got else None
        if got_slug == want:
            passed += 1
        else:
            failed.append((title, dept, want, got_slug,
                           got["reason"] if got else "-"))
    if verbose:
        print(f"self-test: {passed}/{len(GOLDEN)} passed")
        for title, dept, want, got_slug, why in failed:
            print(f"  FAIL  [{dept}] {title[:58]}")
            print(f"        wanted {want!r}  got {got_slug!r}  ({why})")
    return not failed


def coverage():
    pools = ["catalog.json", "products.json", "rakuten-products.json",
             "ebay-picks.json"]
    from collections import Counter
    status = Counter()
    per_type = Counter()
    unresolved = []
    seen = set()
    for name in pools:
        f = ROOT / "data" / name
        if not f.exists():
            continue
        for it in json.loads(f.read_text()):
            if not isinstance(it, dict):
                continue
            title = (it.get("title") or "").strip()
            if not title or title.lower()[:70] in seen:
                continue
            seen.add(title.lower()[:70])
            got = classify_type(title, it.get("category"),
                                it.get("subcategory"), it.get("store"))
            if got:
                status[got["status"]] += 1
                per_type[got["type"]] += 1
            else:
                status["none"] += 1
                if len(unresolved) < 25:
                    unresolved.append((it.get("category"), title[:62]))
    total = sum(status.values())
    print(f"\nlive coverage over {total} products")
    for k in ("ok", "provisional", "none"):
        n = status[k]
        print(f"  {k:12} {n:5}  {100*n/total:5.1f}%")
    print(f"\ntypes with at least one product: {len(per_type)} of {len(TYPES)}")
    print("\ntop types found:")
    for t, n in per_type.most_common(25):
        print(f"  {n:5}  {t}")
    print("\nsample of what found no type (these go to review):")
    for dept, title in unresolved:
        print(f"  [{dept}] {title}")
    return status, per_type


if __name__ == "__main__":
    ok = self_test()
    coverage()
    raise SystemExit(0 if ok else 1)
