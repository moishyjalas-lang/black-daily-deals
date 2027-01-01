#!/usr/bin/env python3
"""One sorter for every store.

WHY THIS EXISTS
Until 2 Dec 2026 each store was pinned to a single department in the
importer's STORES list, and every product it sent went there whatever it
actually was. That is how Flowers Fast's chocolate gift baskets ended up in
Garden, how GameFly's action figures and DVDs ended up in Video games, and how
Tech For Less's Cisco routers ended up in Electronics. Fixing it store by
store does not work: the next feed we add arrives with the same problem, and
a product the feed adds next week lands wrong until somebody notices.

So nothing is sorted by which shop sent it. Every product is sorted by what it
is, using the same rules for every store - CJ today, Amazon or Walmart or Best
Buy later.

HOW A PRODUCT FINDS ITS SHELF
  1. Google's product category, which most feeds already carry. It is a
     standard taxonomy and it is the merchant's own description of the item,
     so it beats anything we could guess from the name.
  2. The product name, for the feeds that send no category at all - Perfumania,
     Diecast, Tech For Less, Click & Grow and SwitchBot send none whatsoever,
     which is 1,770 rows.
  3. Nothing. A product we cannot place goes on a needs-sorting list for a
     person to look at. It does NOT fall back to a department, because a quiet
     wrong answer is the thing this module exists to stop.

Run this file directly to check the rules against the real feed:
    python3 scripts/classify.py data/catalog.json
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# ---------------------------------------------------------------------------
# Google product category -> our department. Longest prefix wins, so the list
# is ordered most specific first and the matcher takes the first hit.
#
# Every slug on the right is checked against data/departments.json when this
# module loads. An earlier version of this map sent "toys & games" to a
# department called "family" that has never existed, so GameFly's 71 action
# figures had nowhere to go. A typo like that is now a loud error at import
# time instead of a silent hole in the catalogue.
# ---------------------------------------------------------------------------
CATMAP = [
    ("animals & pet supplies",                              "pets"),
    ("baby & toddler",                                      "baby"),

    ("apparel & accessories > shoes",                       "shoes"),
    ("apparel & accessories > jewelry > watches",           "jewelry-watches"),
    ("apparel & accessories > jewelry",                     "jewelry-watches"),
    ("apparel & accessories",                               "fashion"),

    # Fresh flowers are filed by Google under gift giving, which would send
    # them to Collectibles. They are plants; they belong with the plants.
    ("arts & entertainment > party & celebration > gift giving > fresh cut flowers", "garden"),
    ("arts & entertainment > party & celebration",          "seasonal"),
    ("arts & entertainment > hobbies & creative arts > musical instruments", "music"),
    ("arts & entertainment > hobbies & creative arts > collectibles", "collectibles-art"),
    ("arts & entertainment > hobbies & creative arts > arts & crafts", "crafts"),
    ("arts & entertainment > hobbies",                      "crafts"),
    ("arts & entertainment",                                "collectibles-art"),

    ("business & industrial",                               "business-industrial"),
    ("cameras & optics",                                    "electronics"),

    ("electronics > computers",                             "computers"),
    ("electronics > print, copying, scanning & faxing",     "computers"),
    ("electronics > video game console accessories",        "videogames"),
    ("electronics > video game consoles",                   "videogames"),
    ("electronics",                                         "electronics"),

    ("food, beverages & tobacco",                           "food"),

    ("furniture > beds & accessories",                      "mattresses"),
    ("furniture",                                           "home"),

    ("hardware > power & electrical supplies",              "power"),
    ("hardware > tools",                                    "tools"),
    ("hardware",                                            "tools"),

    ("health & beauty > health care",                       "health"),
    ("health & beauty > personal care > cosmetics",         "beauty"),
    ("health & beauty > personal care",                     "beauty"),
    ("health & beauty",                                     "beauty"),

    # Google files fragrance under Home > Decor, which used to drop perfume
    # into Home next to the dutch ovens. We have a fragrance department.
    ("home & garden > decor > home fragrances",             "beauty"),
    ("home & garden > household appliances",                "appliances"),
    ("home & garden > kitchen & dining > kitchen appliances", "appliances"),
    ("home & garden > kitchen & dining",                    "home"),
    ("home & garden > linens & bedding > bedding > mattress", "mattresses"),
    ("home & garden > lawn & garden",                       "garden"),
    ("home & garden > plants",                              "garden"),
    ("home & garden > pool & spa",                          "garden"),
    ("home & garden",                                       "home"),

    ("luggage & bags",                                      "travel"),

    ("media > music & sound recordings",                    "music"),
    ("media > books",                                       "books"),
    ("media",                                               "books"),

    ("office supplies",                                     "office-school"),

    ("software > video game software",                      "videogames"),
    ("software",                                            "computers"),

    ("sporting goods",                                      "sports"),

    ("toys & games",                                        "toys"),
    ("vehicles & parts",                                    "auto"),
]

# Google categories we will not sell from, whatever the store. These do not go
# to needs-sorting either - the answer is already known.
CATEGORY_REFUSED = (
    "mature",
    "religious & ceremonial",
)

# ---------------------------------------------------------------------------
# The product name, used only when the feed sends no Google category.
#
# These are universal: they are not keyed to a store, so the same rule that
# places Perfumania's bottles places a perfume from any future feed. Order
# matters - the first match wins - so specific things come before general
# ones. Each group names the stores that proved it was needed, because a rule
# nobody can explain is a rule nobody dares change.
# ---------------------------------------------------------------------------
TITLE_RULES = [
    # Order is priority. The first match wins, so the specific and the
    # dangerous-if-misread come first, and the broad nets come last.

    # -- Cars. Before the computer net, which would otherwise claim a Tesla
    # charging adapter on the word "adapter".
    (r"dash ?cam|dashboard camera|\bcar charger\b|\btesla\b|j1772|\bccs\b|"
     r"jump starter|tire inflator|\bobd\b|backup camera|fm transmitter|"
     r"windshield|\bwiper\b|motor oil|gps (module|logger)|hardwire kit|"
     r"multimedia receiver", "auto"),

    # -- Pet medicines and goods. Before the computer net so "Spot-On For
    # Large Cats" is not read as cabling, and after cars for the same reason.
    # "CAT" is Caterpillar on a model tractor and a cable grade on a patch
    # lead, so a bare cat or dog is not enough: the title has to say it is
    # FOR one, or name a treatment.
    (r"\bflea\b|\btick\b|\bdewormer\b|spot-?on\b|\bchewables?\b|"
     r"heartgard|nexgard|bravecto|frontline|\bpets?\b|"
     r"\bfor (large |medium |small |extra.large |x.large |senior |adult )*"
     r"(dogs?|cats?|pupp(y|ies)|kittens?)\b|"
     r"\bpupp(y|ies)\b|\bkittens?\b|\bcanine\b|\bfeline\b", "pets"),

    # -- Health and medical supplies.
    (r"\bbrace\b|\bsupport sleeve\b|compression\b|neuropathy|pain relief|"
     r"\bdiabetic\b|orthotic|walking boot|\bsupplement\b|\bvitamin\b|"
     r"\bprobiotic\b|\bcapsules?\b|\bsoftgel\b|\bgummies\b|"
     r"\btablets?\b|\bstockings?\b", "health"),

    # -- Scale models and collectible figures. Diecast sends no category at
    # all; a scale like 1/24 or 1:87 in a title is as good as one.
    (r"\bdiecast\b|die.cast|\b1[:/](8|10|12|16|18|24|25|32|35|43|48|50|64|72|76|87|144|700)\b|"
     r"\bscale model\b|"
     r"model (car|truck|motorcycle|tractor|plane|aircraft|bus)\b|"
     r"\bcollectible\b|\bfigurine\b|moveable figure|model kit|"
     r"\baircraft\b|\btank\b|\bsquadron\b|"
          r"action figure|fighter.?bomber|\bspitfire\b", "collectibles-art"),

    # -- Music. The site has a Music department, so a drum skin and a CD
    # have a shelf; they used to be dropped for want of one.
    (r"\bdrum (head|skin|kit)\b|\bcymbals?\b|\bguitars?\b|\bukulele\b|"
     r"\bkeyboard amp\b|\bvinyl record\b|\bcds?\b|\bvinyl lp\b", "music"),

    # -- Growing things.
    (r"plant (pod|cup|watering)|seed (kit|pack)|\bseeds\b|smart garden|"
     r"grow light|grow kit|\bherb(s| bundle| kit| mix)\b|herbal tea|"
     r"pollination|click & grow|\bsapling\b|\bbonsai\b|potting|fertiliz|"
     r"\bbug trap\b|reed straws?|"
     r"\b(flower|veggie|vegetable|salad|basil|tomato|chard|cilantro|"
     r"sunflower|garnish|lettuce|pepper|mint)\b[^.]{0,30}"
     r"\b(mix|kit|bundle|pack|pods?)\b", "garden"),

    # -- Connected home gear.
    (r"smart (home|plug|lock|bulb|switch|humidifier|blind|curtain)|"
     r"\bswitchbot\b|\bhub mini\b|blind tilt|contact sensor|motion sensor|"
     r"led strip|\bneon rope\b|robot vacuum|\brobot mop\b|video doorbell|"
     r"security camera|safety alarm|floodlight", "electronics"),

    # -- Consumer electronics generally. Before the computer net so a
    # surveillance camera is not filed as a computer part.
    (r"\bprojector\b|\btelevision\b|\btv\b|sound ?bar|\bspeakers?\b|"
     r"\bheadphones?\b|\bearbuds?\b|\bcamcorder\b|\bdrone\b|"
     r"action camera|trail ?cam|night vision|\bbinoculars?\b|body camera|"
     r"power bank|megapixel|\bdslr\b|mirrorless|smart thermostat|"
     r"surveillance", "electronics"),

    # -- Software sold as a licence, and services.
    (r"\bantivirus\b|\bvpn\b|password manager|\bsubscription\b|"
     r"installation service|\bwarranty\b", "services"),
    (r"wordperfect|paintshop|aftershot|videostudio|painter essentials|"
     r"office suite|photo editor|video editing|\bsoftware\b|\blicen[cs]e\b",
     "computers"),

    # -- Computer and network hardware. The broadest tech net, so it is last
    # of the tech rules. Tech For Less sends no category at all and its feed
    # is almost entirely this.
    (r"\bnotebook\b|\blaptop\b|\bdesktop\b|workstation|chromebook|macbook|"
     r"all.in.one pc|core ultra|\bvpro\b|thin client|"
     r"solid state drive|\bssd\b|hard d(isk|rive)|\bhdd\b|\bemmc\b|"
     r"flash card|memory (card|module)|\bdimm\b|\bram\b|card reader|"
     r"ethernet|\bnetwork\b|\brouter\b|rackmount|\brack\b|\bserver\b|"
     r"transceiver|\bsfp\b|\bqsfp\b|patch (cable|cord)|\bfiber\b|"
     r"cat ?5e|cat ?6|motherboard|riser card|processor|\bcpu\b|heatsink|"
     r"graphics card|\bgpu\b|\bkeyboard\b|\bmouse\b|web ?cam|\bheadset\b|"
     # "toner" on its own is a skin toner as often as a printer one.
     r"\bprinter\b|toner cartridge|\bcartridge\b|\bscanner\b|displayport|"
     r"\bhdmi\b|\bkvm\b|usb (hub|extender|card)|power (suppl|adapter)|"
     r"\bups\b|\blcd\b|\bbezel\b|(bottom |base )assembly|wireless card|"
     r"circuit board|daughterboard|docking|privacy screen|touchscreen|"
     r"screen assembly|palmrest|touchpad|trusted platform|security card|"
     r"cash drawer|proximity (reader|tag)|thermal paper|\bmount arms?\b|"
     r"\bcables?\b|\bsas\b|clamshell|fib(re|er) channel|host bus|air shroud|ceiling mount|\bsolid state\b|rs-232|db-9|rj-45|\bpatch\b|"
     r"wall mount|\badapter\b|\bbattery\b|\bvinyl\b|self-laminating",
     "computers"),

    # -- Flowers and arrangements.
    # "Black Orchid" and "Wild Rose" are perfumes, so a bare flower name is
    # not a florist signal. These are the words a bunch of flowers uses.
    (r"\bbouquet\b|\barrangement\b|\bwreath\b|\bcenterpiece\b|"
     r"\bplanter\b|fresh cut flowers|\bflower (basket|box|delivery)\b",
     "garden"),

    # -- Fragrance and cosmetics. Named scents carry no keyword at all
    # ("Baccarat Rouge 540 - 2.4 oz."), so these run last: anything the rules
    # above can identify has already been taken, and what is left in a
    # fragrance retailer's feed is a bottle.
    (r"\bperfume\b|\bcologne\b|eau de (parfum|toilette|cologne)|\bedt\b|"
     r"\bedp\b|body (spray|mist)\b|\bparfum\b|\bfragrances?\b|"
     r"\bgift set\b|\bfor (men|women|unisex)\b|hand cream|face cream|"
     r"body (lotion|butter|cream)|shower gel|\bdeodorant\b|\bmascara\b|"
     r"\blipstick\b|\bmoisturiz|\bserum\b|\bskincare\b", "beauty"),
    # The house format of a fragrance list: a name and a bottle size.
    (r"-\s*\d+(\.\d+)?\s*oz\.?\s*$", "beauty"),
]

# ---------------------------------------------------------------------------
# The few cases where the product name beats Google's own code.
#
# Google files a dash cam under Cameras & Optics, which is true and useless:
# nobody shopping for one looks under Electronics next to the headphones, they
# look under Auto. The name carries information the generic code does not.
# Keep this list short. Everything here is a universal rule about a kind of
# product, never about a shop - the moment it becomes "this store's stuff goes
# here" it is the bug this module was written to remove.
# ---------------------------------------------------------------------------
TITLE_BEATS_CATEGORY = [
    (r"dash ?cam|dashboard camera|\bcar charger\b|hardwire kit|"
     r"\bcarplay\b|backup camera|\bfor (your )?car\b", "auto"),
    # Google files horse wormers under Sporting Goods, because equestrian is a
    # sport. It is an animal medicine and it belongs with the other ones.
    (r"\b(de)?wormers?\b|\bdewormer\b|oral paste for horse", "pets"),
    # And a golf back brace under Golf. It is a back brace.
    (r"\b(back|knee|wrist|ankle|elbow|shoulder) brace\b|"
     r"\bsupport belt\b|\bimmobilizer\b", "health"),
]

_rules = [(re.compile(p, re.I), d) for p, d in TITLE_RULES]
_overrides = [(re.compile(p, re.I), d) for p, d in TITLE_BEATS_CATEGORY]


def _known_departments():
    """Departments the site HAS, from the category tree, plus any stocked one.

    1 Jan 2027: this read only data/departments.json, which lists departments
    that currently have stock. When the eBay cards came off, business-
    industrial and mattresses were empty for a day, dropped out of that file,
    and this check called the category map broken -- a department being
    empty today is not the same as it not existing.
    """
    known = set()
    try:
        tree = json.loads((ROOT / "data" / "category-tree.json").read_text(encoding="utf-8"))
        known |= {d.get("slug") for d in tree.get("departments", []) if isinstance(d, dict)}
    except Exception:
        pass
    try:
        known |= set(json.loads((ROOT / "data" / "departments.json").read_text(encoding="utf-8")))
    except Exception:
        pass
    known.discard(None)
    return known


def check_rules():
    """Every department this module can name must actually exist.

    Returns the list of problems; empty means the map is sound. Called on
    import so a bad slug stops the build instead of quietly emptying a shelf.
    """
    known = _known_departments()
    if not known:
        return []          # departments.json unreadable: do not block the build
    bad = []
    for prefix, dept in CATMAP:
        if dept not in known:
            bad.append("CATMAP %r -> unknown department %r" % (prefix, dept))
    for pattern, dept in TITLE_RULES + TITLE_BEATS_CATEGORY:
        if dept not in known:
            bad.append("TITLE_RULES %r -> unknown department %r" % (pattern[:40], dept))
    return bad


# ---------------------------------------------------------------------------
# Insurance sold alongside a product is not a product.
#
# On 13 Dec the Home department held 80 listings called "Seel Product
# Protection" at $3.99, $4.99, $5.99 and so on, every one of them shelved
# under Water Filters. They arrived through Waterdrop's feed, and Waterdrop's
# own category map matched them and filed them before any shared rule could
# look at the title. A shopper browsing water filters was being shown eighty
# identical insurance add-ons.
#
# Anker had the same thing and it was handled by hand, one merchant at a time
# ("Green Shipping Protection": None). That does not scale: every new feed
# brings its own version, and the hand-written rule only exists after someone
# has already seen the junk on the live site. This is the general rule, run
# for every merchant before any category map.
#
# THE CARE NEEDED HERE. A rule that drops anything containing "warranty"
# would also have dropped "Rexing SDB1 + Free 2 Year Warranty Smart Wireless
# Video Doorbell", which is a real doorbell that happens to throw in a
# warranty. The difference is whether the plan IS the row or is bundled with
# something real, so a bundling marker -- a plus sign, "free", "with",
# "includes", "bundle" -- protects the row.
_PROTECTION_PLAN = re.compile(
    r"\b(product protection|protection plan|protection program"
    r"|shipping protection|purchase protection|damage protection"
    r"|extended warranty|warranty plan|service contract"
    r"|accidental damage)\b", re.I)

_PLAN_VENDOR = re.compile(
    r"^\s*(seel|extend|clyde|mulberry|route|allstate|squaretrade)\b"
    r".*\bprotection\b", re.I)

_BUNDLED_WITH_SOMETHING_REAL = re.compile(
    r"\+|\bfree\b|\bwith\b|\bincludes?\b|\bbundle\b", re.I)


def is_protection_plan(title):
    """True when the row IS an insurance or warranty product, not a product
    that happens to come with one."""
    t = (title or "").strip()
    if not t:
        return False
    if _PLAN_VENDOR.search(t):
        return True
    if _PROTECTION_PLAN.search(t) and not _BUNDLED_WITH_SOMETHING_REAL.search(t):
        return True
    return False


def classify(title, google_category):
    """Return (department, how) for one product.

    how is "google", "title", "refused" or "unplaced". A caller that gets
    "unplaced" must put the product on the needs-sorting list rather than
    inventing a department for it.
    """
    if is_protection_plan(title):
        return None, "refused"

    low = (title or "").lower()
    for rx, dept in _overrides:
        if rx.search(low):
            return dept, "title"

    g = (google_category or "").strip().lower()
    if g:
        for word in CATEGORY_REFUSED:
            if g.startswith(word):
                return None, "refused"
        best, best_len = None, -1
        for prefix, dept in CATMAP:
            if g.startswith(prefix) and len(prefix) > best_len:
                best, best_len = dept, len(prefix)
        if best:
            return best, "google"

    for rx, dept in _rules:
        if rx.search(low):
            return dept, "title"

    return None, "unplaced"


_problems = check_rules()
if _problems:
    raise SystemExit("classify.py: " + "; ".join(_problems))


if __name__ == "__main__":
    import collections
    import sys

    path = sys.argv[1] if len(sys.argv) > 1 else "/tmp/feed_raw.jsonl"
    rows = []
    if path.endswith(".jsonl"):
        rows = [json.loads(l) for l in open(path, encoding="utf-8")]
    else:
        for p in json.loads(Path(path).read_text(encoding="utf-8")):
            rows.append({"store": p.get("store"), "title": p.get("title"), "gcat": ""})

    how = collections.Counter()
    per_store = collections.defaultdict(collections.Counter)
    unplaced = collections.defaultdict(list)
    for r in rows:
        dept, h = classify(r["title"], r.get("gcat"))
        how[h] += 1
        per_store[r["store"]][dept or ("(" + h + ")")] += 1
        if h == "unplaced":
            unplaced[r["store"]].append(r["title"])

    print("HOW EACH PRODUCT WAS PLACED:", dict(how))
    print()
    for store, tally in sorted(per_store.items(), key=lambda kv: -sum(kv[1].values())):
        n = sum(tally.values())
        print("%-22s %5d  %s" % (store[:22], n,
              ", ".join("%s:%d" % (k, v) for k, v in tally.most_common(8))))
    print()
    for store, titles in sorted(unplaced.items(), key=lambda kv: -len(kv[1])):
        print("--- UNPLACED %s (%d)" % (store, len(titles)))
        for t in titles[:10]:
            print("     ", t[:84])
