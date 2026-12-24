#!/usr/bin/env python3
"""
Pull real products from the CJ stores EBF is approved for and write them
into data/products.json.

Why it runs HERE and not in the browser: the CJ token is a secret. CJ's own
page says never put it in client-side code or a public repo. So we fetch at
build time and ship only the finished products - picture, price, tracked link.

Run:  python3 scripts/import-cj.py
Token: scripts/.cj-token  (gitignored, never committed)
"""
import json
import datetime as dt      # module level: the outage helpers below need it,
                           # and the two local 'import datetime as _dt' lines
                           # further down only existed inside their own
                           # functions. Writing dt.* outside them raised
                           # NameError the first time CJ went dark.
import offer_rules, subprocess, sys, os, re, html, hashlib
from pathlib import Path
from collections import Counter
from safe_write import write_text
from classify import classify

ROOT = Path(__file__).resolve().parent.parent
CID  = "8132289"        # CJ company id
PID  = "101933046"      # CJ website property id - this is what makes a link ours
ENDPOINT = "https://ads.api.cj.com/query"

# Stores we are approved for that have a feed worth using.
# cap   = most products to take from that store
# dept  = NO LONGER USED. Left in place only as a record of what each feed
#         looked like when it was added; every product is sorted by what it is.
# only  = if set, keep a product ONLY if it lands in one of these departments
# scan  = how many rows to look through (CJ stops serving past ~10,000)
STORES = [
    # name,                  advertiserId, cap,  dept,          only, scan
    # Tech For Less sends no Google category at all, so the department is forced.
    ("Tech For Less",        "3297514",    140,  "electronics"),
    ("FragranceShop.com",    "7287203",    140,  "beauty"),
    ("GameFly",              "1132500",    120,  "videogames"),
    ("Canada Pet Care",      "4247933",     90,  "pets"),
    ("Best Vet Care",        "4247934",     90,  "pets"),
    # Cap raised 30 Nov from 94 to the whole feed: 55% of Rexing rows carry a
    # real sale price, which makes it one of only three stores on the whole
    # account that can produce a genuine discount.
    ("Rexing",               "5357356",    183,  "auto"),
    ("Click & Grow",         "4297609",     80,  "garden"),
    # Mowrator (13 Dec 2026). Robotic and remote-control lawn mowers, built by
    # a team out of DJI. Sale 5%-6%, which clears MJ's floor for a brand nobody
    # has heard of (5%), and its EPC is healthy - $26.42 over three months,
    # $41.92 over seven days, so the traffic CJ does send it converts.
    #
    # The catalogue is narrow by nature: a mower brand sells mowers and a few
    # accessories, not thousands of lines. The cap is set to 60 as a ceiling
    # rather than a target, and the first run will say what is really there.
    # If CJ turns out to carry no product feed for them, this entry costs one
    # empty query and the link tools are still usable by hand.
    ("Mowrator",             "7824417",     60,  "garden"),
    # DHGate has 6.2 million products and would otherwise become most of the
    # site. MJ's call: a few departments only. Home and Crafts are where
    # cheap-and-cheerful belongs and where counterfeits are least likely.
    # Apparel and jewellery are deliberately excluded - see BLOCK below.
    # Crafts only yielded four tin signs, which reads as an abandoned
    # department. Home only until there is enough to fill a page properly.
    ("DHGate",               "3992613",    200,  None, {"home"}, 6000),
    # Approved since launch but never imported, so the site showed nothing
    # from them. Perfumania sends no Google category at all, so beauty is
    # forced the same way Tech For Less forces electronics.
    # Cap raised 30 Nov from 140 to 400. Measured against CJ's own feed,
    # 91% of Perfumania rows carry a real sale price - by far the highest on
    # the account - and there are 5,788 of them. The site had 1,452 products
    # but only 149 at 25% off or better, and three stores held 97% of those.
    # This is the cheapest way to multiply real discounts. Held at 400 rather
    # than taking thousands so beauty does not swamp the other departments.
    ("Perfumania.com",       "904674",     400,  "beauty"),
    # SwitchBot's feed is mostly the European store: of the first 100 rows
    # only 19 are priced in dollars. The currency guard above drops the rest,
    # so the scan budget is raised to find the US ones.
    ("SwitchBot",            "5661292",     40,  "electronics", None, 400),
    # zChocolat is joined but its CJ feed returns totalCount 0 - there are no
    # products to import. Nothing to add until they publish a feed.
    # Approved since launch and never imported. Corel sends a real Google
    # category ("Software") but ships German and French editions of the same
    # product in the same feed, which english_only() drops. Department is
    # forced because "Software" maps nowhere on its own.
    ("Corel Corporation",    "998086",     160,  "computers"),
    # Three subscription rows and no Google category at all, so services is
    # forced. This is the whole feed, not a sample.
    ("NordVPN",              "4837117",     10,  "services"),
    # Approved 23 Nov. A medical-supply retailer: knee and ankle braces,
    # walking boots, compression wraps, neuropathy socks. Google sends
    # "Health & Beauty" for nearly every row, which CATMAP would file under
    # beauty, so health is forced - it is a brace shop, not a cosmetics one.
    ("BraceAbility",         "5725175",    140,  "health"),
    # Approved 24 Nov. 434 products of herbal supplements, vitamins, bulk
    # herbs and natural beauty. CJ files most of it under Health & Beauty,
    # which CATMAP would send to beauty, so health is forced - as with
    # BraceAbility, this is a supplements shop, not a cosmetics one.
    ("Botanic Choice",       "1723937",    140,  "health"),
    # Approved 24 Nov. A German software house, so the same trap as Corel:
    # the feed ships German editions beside the English ones and
    # english_only() drops them. 98 rows in total, so the cap is the feed.
    ("Abelssoft Int",        "6260179",     98,  "computers"),
    # Five stores we were already approved for and simply were not importing.
    # check-approved.py had been reporting them as "worth adding" in every
    # six-hourly run; nobody read it. 12,302 products between them.
    ("Diecast",              "2357926",    180,  "collectibles-art"),
    ("Flowers Fast",         "231679",     140,  "garden"),
    ("Budget Pet Care",      "4250177",    160,  "pets"),
    # 54 rows in the whole feed, so the cap is the feed.
    ("GroundLuxe",           "7681501",     54,  "home"),
    # Abracadabra NYC (7889430) is joined and has 28,974 products, but the
    # feed is a costume shop and a large share of it is lingerie and
    # "sexy" costumes - bra tops, see-through vests, leg garters. Left out
    # deliberately: this is a family deals site. Not a volume problem.
    # Trinity Road Websites (2871603) is joined and has 38,974 products, but
    # the feed is Catholic devotional goods - rosaries, crucifixes, chasubles,
    # clergy shirts. CJ files those under Apparel & Accessories, so importing
    # it would fill the fashion department with rosary beads. Left out on
    # MJ's call, not for lack of volume.
]

# DHGate carries a lot of "Designer"/"Luxury" branded goods at pocket-money
# prices. We are not putting likely counterfeits on the site: it is a legal
# risk for MJ and the kind of thing that gets an affiliate account closed.
# Some advertisers ship one feed for every locale they sell in, so the same
# product appears in German, French and Spanish alongside the English row.
# readable() only rejects non-ASCII, and "Bildbearbeitungssoftware" is pure
# ASCII, so those rows sail through and the card is unreadable to a US
# shopper. These are words that only appear in the non-English editions.
NON_EN = (
    "logiciel", "bildbearbeitung", "bearbeitungssoftware", "videobearbeitung",
    "fotobearbeitung", "grafikdesign-software", "programa", "fotoeditor",
    "software de", "logiciels", " und ", " fur windows", " pour ",
    " et mac", "vollversion", "francais", "deutsch", "espanol",
)

def english_only(title):
    """True when the title is the English edition of the product."""
    low = " " + title.lower() + " "
    return not any(w in low for w in NON_EN)

BLOCK = ("designer", "luxury", "replica", "aaa quality", "mirror quality",
         "1:1", "gucci", "chanel", "rolex", "nike", "adidas", "prada",
         "dior", "hermes", "balenciaga", "versace", "louis vuitton",
         # Any well-known brand name on a cut-price marketplace listing is
         # far more likely to be a knock-off than the real thing.
         "starbucks", "yeti", "stanley", "disney", "apple ", "airpod",
         "samsung", "lego", "north face", "patagonia", "ray-ban", "rayban")

# Nothing in here belongs on a family deals site, whatever it earns.
UNFIT = ("banger", "dab rig", "dabber", "bong", "vape", "e-cig", "hookah",
         "shisha", "rolling paper", "smoking pipe", "ashtray", "nectar collector",
         "sexy", "erotic", "adult toy", "lingerie",
         # Adult products. Two DHgate sex toys reached Home & Living on
         # 2026-11-24 because their titles used none of the words above.
         "sex toy", "vibrator", "dildo", "masturbat", "cock ring", "penis",
         "clitoris", "butt plug", "anal plug", "g-spot", "g spot",
         "nipple clamp")

# Whole stores that never belong here, whatever they are selling.
#
# UNice: a hair-and-wig store whose product photography is consistently
# immodest. MJ saw our own Pinterest boards filling with it under his name
# and said he would not look again. It is also the store behind the flat
# "80% off" against a list price nobody ever charged. Blocking the store
# rather than guessing at words in titles is the only reliable way: its
# listings include earrings and other items that no wig keyword would catch,
# and all of it arrives with the same photography.
#
# The cost of this is small and was measured before it was done: 120 of
# 4,418 catalogue products, 2.7%. Beauty stays large without it -
# FragranceNet, Perfumania and Verb are 2,170 products between them.
BLOCK_STORES = ("unice",)


# A price this low on a marketplace is nearly always junk or a sample
# listing, and it makes the whole page look cheap.
MIN_MARKETPLACE_PRICE = 12.0

# Sorting lives in scripts/classify.py now, and it is the same for every
# store. Until 2 Dec 2026 each store here was pinned to a department and every
# product it sent went there whatever it actually was - Flowers Fast's
# chocolate gift baskets into Garden, GameFly's action figures and DVDs into
# Video games, Tech For Less's Cisco routers into Electronics. Patching that
# store by store does not hold: the next feed arrives with the same problem.
#
# What stays here is the safety gate, which is a different question from
# sorting. "only" says which departments we are willing to take from a given
# marketplace at all, and that is a judgement about counterfeits and fitness,
# not about what a product is.

# Products that must never appear on the site, regardless of category.
# DHGate smoking paraphernalia confirmed in the feed.
ID_BLOCKLIST = {
    "l3992613-3f97574d1efb",   # Pyrex Glass Bowl / smoking pipe
    "l3992613-6d405c13a25d",   # Glass water pipe / bong
    # DHGate adult sex toys found in Home & Living, removed 2026-11-24.
    "l3992613-cf49fa41a2b6",
    "l3992613-8e00ab116e9d",
    "l3992613-7909be898853",
}

# Tech For Less is a refurbished-IT liquidator, so the tail of its feed is
# whatever else came off the pallet. The music CDs and the drum skin used to
# be dropped for want of a shelf; the sorter files them under Music now. What
# is still worth refusing is a row whose whole title is a part number.
PART_NUMBER_GUARD = {"Tech For Less"}


def mostly_part_number(title):
    words = [w for w in re.findall(r"[A-Za-z]+", title or "") if len(w) >= 3]
    return len(words) < 2

def readable(title):
    """Marketplace feeds are full of keyword soup and half-translated titles.
    A card the shopper cannot read is worse than no card."""
    if len(title) < 15 or len(title) > 110:
        return False
    if len(title.split()) < 3:
        return False
    letters = [c for c in title if c.isalpha()]
    if not letters:
        return False
    # mostly plain English letters, or it is not a title our shopper can read
    if sum(c.isascii() for c in letters) / len(letters) < 0.95:
        return False
    return True

# Google product category -> our department. Most specific first.
CATMAP = [
    ("animals & pet supplies",                 "pets"),
    ("baby & toddler",                         "baby"),
    ("apparel & accessories > shoes",          "fashion"),
    ("apparel & accessories > jewelry",        "fashion"),
    ("apparel & accessories",                  "fashion"),
    ("luggage & bags",                         "travel"),
    ("health & beauty > personal care",        "beauty"),
    ("health & beauty > health care",          "health"),
    ("health & beauty",                        "beauty"),
    ("electronics > computers",                "computers"),
    ("electronics > video game consoles",      "videogames"),
    ("electronics",                            "electronics"),
    ("cameras & optics",                       "electronics"),
    ("software > video game software",         "videogames"),
    ("software",                               "services"),
    ("media > books",                          "books"),
    ("media",                                  "books"),
    ("toys & games > games",                   "family"),
    ("toys & games",                           "family"),
    # Fragrance is Beauty, not Home. Google files it under Home > Decor,
    # which was dropping marketplace perfume into the Home department next
    # to the dutch ovens - and we already have a real fragrance store.
    ("home & garden > decor > home fragrances", "beauty"),
    ("home & garden > lawn & garden",          "garden"),
    ("home & garden > kitchen & dining",       "home"),
    ("home & garden",                          "home"),
    ("furniture",                              "home"),
    ("hardware",                               "tools"),
    ("vehicles & parts",                       "auto"),
    ("sporting goods",                         "sports"),
    ("food, beverages & tobacco",              "food"),
    ("office supplies",                        "computers"),
    ("arts & entertainment > hobbies",         "crafts"),
    ("arts & entertainment",                   "books"),
    ("musical instruments",                    "music"),
]

# Second level of the Google category -> a subcategory name our catalog knows.
# Keys are lowercased substrings of the Google product category path.
# The first matching key wins, so put more specific strings before broader ones.
SEEN_AT = offer_rules.now_utc()

SUBMAP = {
    "pets": {
        "pet food":                "Pet Food",
        
    },
    "beauty": {
        "cosmetics":               "Fragrance",
        "fragrances":              "Fragrance",
        "personal care":           "Bath & Body",
        "hair care":               "Hair Care",
        "bath & body":             "Bath & Body",
        "skin care":               "Skincare",
        "oral care":               "Bath & Body",
        "eye care":                "Skincare",
    },
    "electronics": {
        # Phones
        "mobile phones":           "Phones",
        "cell phones":             "Phones",
        "smartphones":             "Phones",
        "phone accessories":       "Phones",
        "mobile phone accessories":"Phones",
        "communications":          "Phones",
        # Tablets & Readers
        "tablets":                 "Tablets & Readers",
        "e-readers":               "Tablets & Readers",
        "ereaders":                "Tablets & Readers",
        # Audio
        "audio":                   "Audio",
        "headphones":              "Audio",
        "earphones":               "Audio",
        "speakers":                "Audio",
        "sound":                   "Audio",
        "microphone":              "Audio",
        # Displays & Printing
        "video":                   "Displays & Printing",
        "televisions":             "Displays & Printing",
        "monitors":                "Displays & Printing",
        "projectors":              "Displays & Printing",
        "printers":                "Displays & Printing",
        "print":                   "Displays & Printing",
        # Gaming
        "video game consoles":     "Gaming",
        "gaming":                  "Gaming",
        "game controllers":        "Gaming",
        # Cameras
        "cameras":                 "Cameras",
        "optics":                  "Cameras",
        "drones":                  "Cameras",
        # Smart Home
        "smart home":              "Smart Home",
        "home automation":         "Smart Home",
        "security systems":        "Smart Home",
        "surveillance":            "Smart Home",
        # Wearables
        "wearable":                "Wearables",
        "smartwatch":              "Wearables",
        "fitness tracker":         "Wearables",
        "activity tracker":        "Wearables",
        # Storage & Networking
        "data storage":            "Storage & Networking",
        "storage":                 "Storage & Networking",
        "networking":              "Storage & Networking",
        "routers":                 "Storage & Networking",
        "memory":                  "Storage & Networking",
        # Computer Accessories (broad catch — below specific ones)
        "computer":                "Computer Accessories",
    },
    "computers": {
        # Laptops & desktops come before generic "computer"
        "laptop":                  "Computers",
        "laptops":                 "Computers",
        "desktop":                 "Computers",
        "desktops":                "Computers",
        "notebook":                "Computers",
        "chromebook":              "Computers",
        # Storage
        "data storage":            "Storage & Networking",
        "storage":                 "Storage & Networking",
        "memory":                  "Storage & Networking",
        # Networking
        "networking":              "Storage & Networking",
        # Printers land here sometimes
        "printers":                "Displays & Printing",
        "print":                   "Displays & Printing",
        # Monitors
        "monitor":                 "Displays & Printing",
        "display":                 "Displays & Printing",
        # Accessories catch-all
        "keyboards":               "Computer Accessories",
        "mice":                    "Computer Accessories",
        "webcam":                  "Computer Accessories",
        "computer accessories":    "Computer Accessories",
        "computers":               "Computers",
    },
    "videogames": {
        # The catalog's video game subs are Consoles, Games, Accessories and
        # PC Gaming. "Gaming" is an electronics sub, so tagging a game with
        # it put those products in a bucket the filters never show.
        "video game consoles":     "Consoles",
        "video game software":     "Games",
        "gaming":                  "Games",
        "game":                    "Games",
    },
}

# How much of a non-JSON body to quote back. Enough to recognise a Cloudflare
# interstitial or a gateway page; not so much that a run log becomes unreadable.
BODY_SNIPPET = 200


def interpret_cj_response(returncode, stdout, stderr=""):
    """What did CJ actually say? Returns the parsed reply, or {"_error": why}.

    Split out from gql() so it can be driven with fake replies: CJ_PAT is a
    GitHub secret, so the real API cannot be reached from a workstation, and
    these are exactly the paths that need testing. scripts/test_cj_transport.py
    covers all of them.

    The old code did `try: json.loads(stdout) except: {"_raw": ...}` and looked
    at neither curl's exit code nor the HTTP status. On 24 Dec that turned a
    dead CJ into three runs of "0 products" with a blank reason column, because
    a dict with no "data" and no "errors" reads to the caller exactly like an
    empty shelf.

    An EMPTY-BUT-VALID reply is deliberately not an error. Most stores are
    quiet most of the time, and crying wolf on those would train us to ignore
    the alarm that matters.
    """
    if returncode != 0:
        why = (stderr or "").strip().splitlines()
        return {"_error": "curl exited %d: %s"
                % (returncode, (why[-1][:160] if why else "no stderr"))}

    text = stdout if stdout is not None else ""
    status = ""
    head, sep, tail = text.rpartition("\n")
    if sep and tail.strip().isdigit():
        text, status = head, tail.strip()      # curl -w put the code last
    elif text.strip().isdigit() and len(text.strip()) == 3:
        text, status = "", text.strip()        # body was empty

    if status and status.isdigit() and int(status) >= 400:
        return {"_error": "CJ answered HTTP %s: %s"
                % (status, text.strip()[:BODY_SNIPPET] or "(empty body)")}

    try:
        data = json.loads(text)
    except Exception:                          # noqa: BLE001
        return {"_error": "CJ did not return JSON%s: %s"
                % (" (HTTP %s)" % status if status else "",
                   text.strip()[:BODY_SNIPPET] or "(empty body)")}

    if not isinstance(data, dict):
        return {"_error": "CJ returned %s, not an object" % type(data).__name__}

    if data.get("errors") and not data.get("data"):
        msgs = []
        for e in data["errors"]:
            if isinstance(e, dict) and e.get("message"):
                msgs.append(str(e["message"]))
            else:
                msgs.append(json.dumps(e))
        return {"_error": "CJ GraphQL error: " + "; ".join(msgs)[:BODY_SNIPPET]}

    return data


# How many runs in a row a store may fail before this stops calling it a
# blip. Three, because CJ refreshes every three hours: one failure is noise,
# three is nine hours of a store being dark and is no longer self-correcting.
ESCALATE_AT = 3
RUN_HEALTH = ROOT / "data" / "cj-run-health.json"


def update_run_health(previous, ok_stores, failed_stores, now_iso):
    """Fold this run's outcome into the ledger. Pure, so it can be tested.

    MJ, 24 Dec: "make sure that it works the whole time and it does what it
    has to do." A single failed run tells you almost nothing -- CJ hiccups.
    The number that means something is how many runs IN A ROW a store has
    failed, and nothing was counting it, so three failures in a row looked
    exactly like the first one.

    previous:      the ledger as last written, or {}
    ok_stores:     [name, ...] that returned a readable feed this run
    failed_stores: [(name, why), ...] that did not
    """
    stores = dict((previous or {}).get("stores") or {})
    # FAILURE WINS. On 24 Dec a failed store reached here in both lists,
    # because it was appended to `report` twice -- once with its error and
    # once clean. The ok pass reset its count to 0 and the failure pass put it
    # back to 1, on every run, so twenty-two stores sat at 1 through a wall of
    # 403s and nothing ever escalated. The caller was fixed; this is fixed too,
    # because the next caller will not know about that.
    failed_names = {n for n, _why in (failed_stores or [])}
    for name in [n for n in (ok_stores or []) if n not in failed_names]:
        was = stores.get(name) or {}
        stores[name] = {"consecutive_failures": 0,
                        "last_ok": now_iso,
                        "last_error": ""}
        # a store that was shouting and has recovered keeps its history out of
        # the file entirely: the alarm is over and the clutter helps nobody
        if was.get("consecutive_failures"):
            stores[name]["recovered_after"] = was["consecutive_failures"]
    for name, why in failed_stores:
        was = stores.get(name) or {}
        stores[name] = {
            "consecutive_failures": int(was.get("consecutive_failures") or 0) + 1,
            "last_ok": was.get("last_ok", ""),
            "last_error": str(why)[:200],
        }
    return {"updated": now_iso, "escalate_at": ESCALATE_AT, "stores": stores}


# One alert per CJ outage. See the note at the sys.exit below.
OUTAGE_FLAG = ROOT / "data" / "cj-outage.json"


def read_outage_flag():
    """(since, alerted) for the outage in progress, or (None, False)."""
    try:
        d = json.loads(OUTAGE_FLAG.read_text(encoding="utf-8"))
        return dt.datetime.fromisoformat(d["since"]), bool(d.get("alerted"))
    except (OSError, ValueError, KeyError):
        return None, False


def write_outage_flag(since, alerted):
    try:
        OUTAGE_FLAG.parent.mkdir(parents=True, exist_ok=True)
        OUTAGE_FLAG.write_text(json.dumps(
            {"since": since.isoformat(), "alerted": bool(alerted),
             "note": "Set while CJ cannot be read at all. It exists so an "
                     "outage costs one email at the start and one at the "
                     "end, instead of one every three hours."}) + "\n",
            encoding="utf-8")
    except OSError:
        pass


def clear_outage_flag():
    """Called the moment any store reads again."""
    try:
        since, alerted = read_outage_flag()
        OUTAGE_FLAG.unlink()
        if alerted and since is not None:
            down = (dt.datetime.now(dt.timezone.utc) - since).total_seconds() / 3600
            print("\n  CJ IS BACK after about %.0f hours." % down)
    except OSError:
        pass

def escalations(ledger):
    """[(name, runs_in_a_row, why)] for stores that are past a blip."""
    out = []
    for name, s in sorted((ledger or {}).get("stores", {}).items()):
        n = int(s.get("consecutive_failures") or 0)
        if n >= ESCALATE_AT:
            out.append((name, n, s.get("last_error") or ""))
    return out


def recoveries(previous, ledger):
    """[(name, runs_it_had_failed)] for stores that just came back."""
    out = []
    for name, s in sorted((ledger or {}).get("stores", {}).items()):
        if s.get("recovered_after"):
            out.append((name, int(s["recovered_after"])))
    return out


# CJ's member site. During a maintenance window it answers 503 with a notice;
# normally it answers 200. This is the only way to tell CJ's two very
# different 403s apart -- see failure_hint().
MEMBERS_URL = "https://members.cj.com/"


def cj_in_maintenance(prober=None):
    """True if CJ's member site is showing a maintenance notice.

    None means "could not tell", which is a third answer and not a False.
    `prober` exists so the tests can drive this without a network.
    """
    def default_prober(url):
        r = subprocess.run(
            ["curl", "-sS", "--max-time", "20", "-w", "\n%{http_code}", url],
            capture_output=True, text=True)
        if r.returncode != 0:
            return None, ""
        head, sep, tail = (r.stdout or "").rpartition("\n")
        return (int(tail) if tail.strip().isdigit() else None), head

    try:
        status, body = (prober or default_prober)(MEMBERS_URL)
    except Exception:                              # noqa: BLE001
        return None
    if status is None:
        return None
    low = (body or "").lower()
    if status == 503:
        return True
    if "temporarily unavailable" in low or "routine maintenance" in low:
        return True
    if status == 200:
        return False
    return None


def failure_hint(failures, maintenance=None):
    """One line telling a human what to DO about these failures, or "".

    Pure, so scripts/test_cj_transport.py can check that a token expiry is
    never described as a rate limit. The wording matters: "CJ_PAT has expired"
    sends MJ to a login page, "rate limited" tells him to wait, and getting
    those two the wrong way round wastes his night.

    AND IT DID WASTE IT, 24 Dec. CJ answered 403 "Could not authenticate given
    token" to every request, this said the token had expired, and MJ was on his
    way to issue a new one when he found CJ's own notice: "Due to planned
    routine maintenance, the CJ Account Manager and data feeds are temporarily
    unavailable." Their maintenance window returns 403 rather than 503, so a
    perfectly good token looks revoked.

    A 403 alone cannot tell those apart, so this no longer pretends it can.
    `maintenance` is what cj_in_maintenance() found: True, False, or None for
    "could not tell", and each gets a different sentence. Guessing between two
    causes with opposite actions -- "go and log in" versus "do nothing" -- is
    worse than saying which one it is not sure about.
    """
    blob = " ".join(why for _, why in failures)
    if "401" in blob or "403" in blob:
        if maintenance is True:
            return ("CJ is in a maintenance window -- members.cj.com is "
                    "answering 503. Their feeds return 403 while they are down, "
                    "so this is NOT an expired token. Do nothing; the next run "
                    "after they are back will pick it up.")
        if maintenance is False:
            return ("Every failure is an auth refusal and CJ's member site is "
                    "up, so this is not maintenance. CJ_PAT has most likely "
                    "expired -- that is a login on CJ's site, no code change "
                    "will fix it.")
        return ("Every failure is an auth refusal. That is EITHER an expired "
                "CJ_PAT or a CJ maintenance window, which returns 403 as well. "
                "Could not reach members.cj.com to tell which -- check whether "
                "CJ is down before issuing a new token.")
    if "429" in blob:
        return ("Rate limited. Wait for the next scheduled run rather than firing "
                "more by hand, which is what causes this.")
    if "did not return JSON" in blob:
        return ("CJ answered with something that is not JSON -- usually a gateway "
                "or firewall page. Their end, not ours. It normally clears itself.")
    if "curl exited" in blob:
        return "The network never reached CJ. Their end or GitHub's."
    if "GraphQL error" in blob:
        return ("CJ accepted the request and rejected the query. A merchant id or "
                "the query shape has changed on their side.")
    return ""


def gql(query):
    r = subprocess.run(
        # -w puts the HTTP status on its own last line. Without it a 401 and a
        # 200 were the same thing to this function.
        ["curl", "-sS", "--max-time", "120", "-w", "\n%{http_code}", ENDPOINT,
         "-H", "Authorization: Bearer " + TOKEN,
         "-H", "Content-Type: application/json",
         "--data-binary", json.dumps({"query": query})],
        capture_output=True, text=True)
    return interpret_cj_response(r.returncode, r.stdout, r.stderr)

QUERY = """{ products(companyId:"%s", partnerStatus:JOINED, partnerIds:["%s"],
  limit:%d, offset:%d){
  totalCount count
  resultList{ ... on Shopping {
    advertiserName advertiserId title imageLink brand availability
    link gtin mpn
    googleProductCategory{name}
    price{amount currency} salePrice{amount currency} discountPercentage
    linkCode(pid:"%s"){clickUrl}
  } } } }"""

def stable_id(adv_id, gtin, mpn, link):
    """A product id that survives the next import.

    The old id was the row's position in the file, so every refresh
    reshuffled it and cj-42 became a different product. A permanent deal
    page needs a key the merchant owns, not our loop counter.

    Preference: the barcode, then the manufacturer part number, then a
    hash of the merchant's own product URL. All three come straight from
    CJ and stay put as long as the product does.
    """
    g = re.sub(r"[^0-9]", "", gtin or "")
    if len(g) >= 8:
        return "g" + g
    m = re.sub(r"[^a-z0-9]+", "-", (mpn or "").strip().lower()).strip("-")
    if m:
        return "m%s-%s" % (adv_id, m[:40])
    h = hashlib.sha1((link or "").strip().encode("utf-8")).hexdigest()[:12]
    return "l%s-%s" % (adv_id, h)


def dept_for(title, gcat):
    """Which department, and on what evidence. See scripts/classify.py."""
    return classify(title, gcat)

# Most stores send no Google product category at all, so sub_for had nothing
# to match on and 692 of 970 products ended up with no subcategory - they
# could not be filtered or browsed. These read the product title instead.
# Every value below is spelled exactly as the catalog spells it; anything
# else would be invisible in the filters, which is what "Pet Toys" was.
TITLE_SUBS = {
    # BraceAbility is a brace shop, so the useful split is by body part:
    # a shopper with a bad knee wants the knee section, not "Mobility".
    # Order matters. Compression socks and stockings are claimed first,
    # because "Closed-Toe Neuropathy Socks" contains "toe" and would
    # otherwise land in Ankle & Foot, and "Anti-Embolism Stockings" has
    # no body part in the title at all.
    "health": [
        (r"compression (sock|stocking)|anti.?embolism|\bstocking|neuropathy sock|diabetic sock", "Compression"),
        (r"\bknee\b|patella|meniscus|\bacl\b|\bmcl\b|\blcl\b|hinged knee", "Knee"),
        (r"\bankle\b|plantar|\bheel\b|bunion|achilles|arch support|orthotic|walking boot|\bfoot\b|\btoe\b|\bshoe\b", "Ankle & Foot"),
        (r"\bback\b|lumbar|\bspine\b|spinal|posture|abdominal binder|sacroiliac|\bsi belt\b|hernia|\brib\b|coccyx|\bgirdle\b", "Back"),
        (r"shoulder|clavicle|collarbone|\bneck\b|cervical", "Shoulder & Neck"),
        (r"\belbow\b|forearm|arm sling|\bsling\b|bicep|tricep", "Elbow & Arm"),
        (r"\bwrist\b|\bthumb\b|\bfinger\b|carpal|\bhand\b|\bglove", "Hand & Wrist"),
        # anything else that is compression gear but named no body part
        (r"compression|\bsleeve\b|\bwrap\b", "Compression"),
        # the department also holds non-brace health goods
        (r"vitamin|supplement|capsule|probiotic|omega|collagen", "Vitamins & Supplements"),
        (r"massage|foam roller|resistance band|exercise|fitness|recovery|\btens\b", "Fitness & Recovery"),
        (r"thermometer|blood pressure|nebulizer|heating pad|\broller\b|gua sha", "Personal Care Devices"),
        (r"kinesiolog|\bkt tape\b|athletic tape", "Fitness & Recovery"),
        # bibs, heated vests and pelvic support belts name no body part and
        # are not braces; without this they were the only unsorted rows.
        (r"\bbib\b|drool|clothing protector|heated vest|pelvic|prolapse", "Daily Living Aids"),
        # Botanic Choice sells a whole aromatherapy and body-oil range that
        # named no body part and no supplement word, so 22 of them came
        # through with no subcategory at all and sat in the department
        # ungrouped. Tested before the supplement catch-all below, because
        # "Organic Rosemary Oil" and "Super Fish Oil" both end in "oil".
        (r"aromatherapy|essential oil|body oil|floral oil|carrier|shea butter|"
         r"aloe vera|glycerine|jojoba|squalane|coconut oil|almond|callus|"
         r"moisturizing oil|rosemary oil|hair formula|hair oil", "Aromatherapy & Body Oils"),
        # and the supplements the keyword list missed: a bottle of softgels
        # or gummies rarely says "supplement" anywhere in its title.
        (r"softgel|tablets?\b|gummy|gummies|\bcaps?\b|fish oil|cod liver|"
         r"psyllium|oat fiber|\d+\s*mg\b|\bextract\b|\bct\b",
         "Vitamins & Supplements"),
    ],
    "beauty": [
        # Fragrance is tested first: these stores are fragrance
        # houses, and a title that says perfume or cologne is definitive.
        # Tested last, "Peony And Blush Suede Perfume" matched Makeup.
        (r"perfume|cologne|eau de|\bedt\b|\bedp\b|fragrance|body (spray|mist)|gift set", "Fragrance"),
        (r"shampoo|conditioner|hair (spray|oil|mask|serum)|scalp", "Hair Care"),
        (r"lipstick|mascara|foundation|eyeliner|eye ?shadow|concealer|blusher|lip gloss|nail polish", "Makeup"),
        (r"brush|razor|trimmer|clipper|tweezer|hair ?dryer|straighten|curling", "Grooming & Beauty Tools"),
        (r"cleanser|moisturiz|serum|retinol|sunscreen|\bspf\b|anti.?aging|face cream|facial|toner|scar", "Skincare"),
        (r"deodorant|body wash|shower gel|\bsoap\b|bath|hand cream|body lotion|body butter", "Bath & Body"),
    ],
    # Computers & Office is entirely downloadable software - 44 Abelssoft
    # titles and 17 Corel - and none of it carried a subcategory, so all 61
    # sat in one undivided list. These rules are title-driven because the CJ
    # feed sends no useful category for software.
    #
    # Order matters: "Screenphoto" and "PhotoSort" contain "photo" but are a
    # screenshot tool and a file sorter, so they are claimed before the
    # photo-editing rule. Likewise KeyDepot is a password manager, not a
    # file tool, and Win10/Win11 PrivacyFix are privacy, not tune-up.
    "computers": [
        (r"antilogger|antibrowserspy|antiransomware|filecryptor|cryptbox|"
         r"firewall|gclean|hackcheck|shredder|malware|routerguard|privacyfix|"
         r"keydepot|mykeyfinder|password", "Security & Privacy"),
        (r"screenphoto|screenvideo|recordify|moviecut|mp3 cutter|tagman|"
         r"converter4video|videostudio|paintshop|aftershot", "Photo, Video & Audio"),
        (r"photosort|file organizer|findmyfiles|syncmanager|easy backup|"
         r"data2pocket|everdoc|undeleter", "Backup & File Management"),
        (r"registry cleaner|checkdrive|file fusion|foldervisualizer|jetdrive|"
         r"pc fresh|ssd fresh|startupstar|washandgo|cleverprint", "PC Tune-Up & Repair"),
        (r"coreldraw|painter|happycard", "Design & Creative"),
        (r"pdf|wordperfect|office", "Office & PDF"),
        # Tech For Less moved into this department (see STORE_DEPT_RULES),
        # and it is hardware, not software. Without these the whole store
        # would sit in Computers with no subcategory and no way to browse it.
        # Tested after the software brand names above, which are specific,
        # and before the "ai" catch-all, which is not.
        (r"notebook|laptop|desktop|workstation|chromebook|macbook|"
         r"core ultra|\bvpro\b|thin client|all.in.one|\bpc\b",
         "Laptops & Desktops"),
        (r"ethernet|network|\brouter\b|transceiver|\bsfp\b|\bpatch\b|"
         r"fiber|rackmount|\brack\b|server|busbar|power distr|"
         r"transfer switch|caster kit|qsfp|antenna module|duplex|"
         r"multimode|lc-lc|cat5e|cat6|wi.?fi card", "Networking & Server"),
        (r"solid state|\bssd\b|hard d(isk|rive)|\bhdd\b|\bemmc\b|"
         r"storage drive|\bm\.2\b|flash card|memory (card|module)|"
         r"\bdimm\b|\bram\b|internal hard", "Storage & Memory"),
        (r"battery|\blcd\b|bezel|(bottom |base )assembly|d-shell|"
         r"lid back cover|\bhinge|wireless card|host bus|circuit board|"
         r"daughterboard|motherboard|riser card|processor|\bcpu\b|"
         r"heatsink|cooling fan|graphics card|\bgpu\b|air shroud|"
         r"screen assembly|touchscreen|power suppl|security card|"
         r"trusted platform|power button|palmrest|touchpad|chassis|"
         r"speakers? for", "Parts & Upgrades"),
        (r"keyboard|\bmouse\b|web ?cam|camera module|headset|printer|"
         r"toner|cartridge|scanner|monitor|displayport|\bhdmi\b|\bkvm\b|"
         r"usb (hub|extender|card)|\bups\b|docking|\bmount\b|mount arm|"
         r"privacy screen|\bcable\b|adapter|extension cord|thermal paper|"
         r"cash drawer|proximity (reader|tag)|fingerprint reader|"
         r"user station|\bvinyl\b|\blabel\b|card reader|rs-232|db-9|"
         r"rj-45|\bcase\b|\bink\b|stylus|controller",
         "Peripherals & Accessories"),
        (r"easy ai|\bai\b", "Office & PDF"),
    ],
    "electronics": [
        (r"switchbot|smart (home|plug|lock|bulb|humidifier)|hub mini|plug mini|meter|curtain|blind tilt|contact sensor|motion sensor|led strip", "Smart Home"),
        (r"watch|band|tracker|wearable", "Wearables"),
        (r"\bcam\b|camera|camcorder|lens|gopro|powershot", "Cameras"),
        (r"headphone|earphone|earbud|speaker|microphone|soundbar|audio", "Audio"),
        (r"toner|cartridge|printer|monitor|display|projector|\btv\b|television", "Displays & Printing"),
        (r"\bssd\b|hard drive|\bnas\b|router|switch|ethernet|network|storage|\busb\b.*drive", "Storage & Networking"),
        (r"cable|adapter|dock|keyboard|mouse|graphics card|\bgpu\b|memory|\bram\b|power supply|backplane", "Computer Accessories"),
        (r"laptop|notebook|desktop|workstation|chromebook|\bpc\b|server", "Computers"),
        (r"phone|voip|smartphone", "Phones"),
        (r"tablet|ipad|e.?reader|kindle", "Tablets & Readers"),
        (r"console|xbox|playstation|nintendo", "Gaming"),
    ],
    "pets": [
        (r"\bdog|canine|puppy", "Dog"),
        (r"\bcat\b|feline|kitten", "Cat"),
        (r"\bbed\b|crate|kennel|carrier", "Beds & Crates"),
        (r"food|treat|chew|kibble|supplement|vitamin", "Food & Treats"),
    ],
    "auto": [
        (r"dash ?cam|body camera|mount|charger|charging|solar panel|tire|wiper|seat|mat|visor", "Car Accessories"),
        (r"drill|saw|grinder|sander|impact", "Power Tools"),
        (r"wrench|screwdriver|plier|hammer|socket|hand tool", "Hand Tools"),
        (r"storage|toolbox|cabinet|bench", "Workshop & Storage"),
        (r"glove|goggle|helmet|safety|bolt|screw|fastener", "Hardware & Safety"),
    ],
    "garden": [
        (r"plant pod|seed|smart garden|grow|herb|tomato|basil|salad|flower", "Gardening"),
        (r"mower|lawn|trimmer|edger", "Lawn Care"),
        (r"grill|bbq|barbecue|smoker", "Grills & Outdoor Cooking"),
        (r"patio|outdoor (chair|table|sofa)", "Patio Furniture"),
        (r"outdoor light|string light|solar light|lantern", "Outdoor Lighting"),
        (r"umbrella|awning|canopy|shade", "Shade & Décor"),
    ],
    "home": [
        (r"quilt|duvet|sheet|pillow|bedding|towel|bath|tissue|shower", "Bedding & Bath"),
        (r"faucet|sink|tap|tile|paint|fixture|knob|handle", "Home Improvement"),
        (r"glass|mug|cup|plate|bowl|kitchen|cookware|teapot|drinking", "Kitchen & Dining"),
        (r"storage|organiz|basket|bin|rack|holder|hook", "Cleaning & Organization"),
        (r"lamp|light|candle|vase|mirror|decor|poster|frame", "Home Décor & Lighting"),
        (r"chair|table|sofa|desk|shelf|cabinet|stool", "Furniture"),
    ],
    "videogames": [
        (r"console|xbox|playstation|\bps[45]\b|nintendo|switch\b", "Consoles"),
        (r"controller|headset|accessor|magnetic|collectible|statue|figure|vinyl", "Accessories"),
        (r"\bpc\b|steam|windows", "PC Gaming"),
        (r"edition|collection|remaster|bundle", "Games"),
    ],
}


# The catalog has a third level under each subcategory - Fragrance splits
# into Perfume & Cologne and Body Mist, and so on. search.html filters on
# product.type, but the importer never wrote that field, so every one of
# those tiles led to an empty page. Keys are (department, subcategory) and
# the values are spelled exactly as the catalog spells them.
TYPE_RULES = {
    ("beauty", "Fragrance"): [
        (r"body (mist|spray)|hair mist", "Body Mist"),
        (r"perfume|cologne|eau de|\bedt\b|\bedp\b|parfum|toilette|gift set", "Perfume & Cologne"),
    ],
    ("beauty", "Skincare"): [
        (r"sunscreen|\bspf\b|sun care|after ?sun", "Sun Care"),
        (r"cleanser|face wash|micellar|makeup remover", "Cleansers"),
        (r"serum|retinol|peel|acid|treatment|scar|spot|ampoule|essence", "Treatments"),
        (r"moistur|cream|lotion|balm|hydrat|\bgel\b", "Moisturizers"),
    ],
    ("beauty", "Hair Care"): [
        (r"dryer|blow.?dry", "Hair Dryers"),
        (r"straighten|curling|flat iron|hot brush|wand", "Styling Tools"),
        (r"shampoo|conditioner", "Shampoo & Conditioner"),
        (r"gel|mousse|spray|wax|pomade|styling|serum|oil", "Styling Products"),
    ],
    ("beauty", "Makeup"): [
        (r"brush|sponge|applicator|blender", "Brushes & Tools"),
        (r"lipstick|lip gloss|lip liner|\blip\b", "Lip Makeup"),
        (r"mascara|eyeliner|eye ?shadow|brow|\beye\b", "Eye Makeup"),
        (r"foundation|concealer|powder|blush|bronzer|primer|\bface\b", "Face Makeup"),
    ],
    ("beauty", "Bath & Body"): [
        (r"body wash|shower gel|\bsoap\b|bubble bath|bath", "Body Wash"),
        (r"lotion|body cream|body butter|moistur|hand cream", "Body Lotions"),
    ],
    ("beauty", "Grooming & Beauty Tools"): [
        (r"razor|shav|trimmer|clipper|beard", "Shaving & Trimming"),
        (r"tweezer|mirror|file|clipper|tool|brush|sponge", "Beauty Tools"),
    ],
}


def type_from_title(slug, sub, title):
    """The third level: which kind of thing inside the subcategory."""
    low = (title or "").lower()
    for pattern, kind in TYPE_RULES.get((slug, sub), []):
        if re.search(pattern, low):
            return kind
    return ""


def sub_from_title(slug, title):
    """Work the subcategory out of the product name.

    Used only when the store sent no Google category, which is most of them.
    """
    low = (title or "").lower()
    for pattern, sub in TITLE_SUBS.get(slug, []):
        if re.search(pattern, low):
            return sub
    return ""


def sub_for(slug, gcat):
    parts = [p.strip().lower() for p in (gcat or "").split(">")]
    table = SUBMAP.get(slug) or {}
    for p in parts[1:]:
        for key, val in table.items():
            if key in p:
                return val
    return ""

def money(v):
    try:
        return round(float(v), 2)
    except (TypeError, ValueError):
        return None

def secure(url):
    """A browser silently BLOCKS a plain http:// image on an https:// page,
    which left white cards with no picture on them. Every store we use
    serves the same file over https, so upgrade it."""
    if url and url.startswith("http://"):
        return "https://" + url[len("http://"):]
    return url


def clean(t):
    t = html.unescape(t or "").strip()
    return re.sub(r"\s+", " ", t)

def drop_dead_images(products, threads=24, timeout=12):
    """Remove products whose photograph no longer loads.

    Found 27 Nov 2026: 42 live products were showing a grey box because the
    merchant's CDN had dropped the file. The feed still advertised those URLs,
    so re-importing did not fix it -- CJ returned the identical dead link for
    all 35 of them that were still listed. The source is wrong, not our copy of
    it, which means the only place to catch it is here, on the way in.

    BraceAbility (19 URLs), SwitchBot (17) and Corel (2) were the offenders.
    A deals site showing a broken photo looks abandoned, and a product whose
    image the merchant has deleted is usually stale stock anyway.

    One HEAD per unique URL, falling back to a one-byte GET because some CDNs
    refuse HEAD. A network failure is NOT treated as a dead image -- only a
    real 4xx/5xx is -- so a blip cannot empty the catalogue.
    """
    import urllib.error
    import urllib.request
    from concurrent.futures import ThreadPoolExecutor

    urls = sorted({(p.get("image") or "").strip() for p in products
                   if (p.get("image") or "").strip().startswith("http")})
    if not urls:
        return products, 0

    def probe(u):
        for method in ("HEAD", "GET"):
            try:
                rq = urllib.request.Request(u, method=method, headers={
                    "User-Agent": "Mozilla/5.0 (compatible; EBF-import)",
                    **({"Range": "bytes=0-0"} if method == "GET" else {})})
                with urllib.request.urlopen(rq, timeout=timeout) as r:
                    if r.status < 400:
                        return u, True
            except urllib.error.HTTPError as e:
                if method == "GET" or e.code not in (403, 405):
                    return u, False               # the server answered: it is gone
            except Exception:                     # noqa: BLE001
                if method == "GET":
                    return u, True                # could not reach it: give it the benefit
        return u, True

    with ThreadPoolExecutor(max_workers=threads) as ex:
        alive = dict(ex.map(probe, urls))

    dead = {u for u, ok in alive.items() if not ok}
    if not dead:
        print("  images: all %d load" % len(urls))
        return products, 0
    kept = [p for p in products if (p.get("image") or "").strip() not in dead]
    removed = len(products) - len(kept)
    from collections import Counter
    by_store = Counter(p.get("store", "?") for p in products
                       if (p.get("image") or "").strip() in dead)
    print("  images: %d of %d URLs are dead -> dropped %d products (%s)" % (
        len(dead), len(urls), removed,
        ", ".join("%s %d" % (k, v) for k, v in by_store.most_common(4))))
    return kept, removed


# A store approved and never added to STORES earns nothing. Perfumania was
# approved since launch and contributed nothing while all 140 perfumes on the
# site came from one other shop; nobody noticed for weeks. The hand-typed list
# above is the single remaining manual step in the whole pipeline, and it is
# the step that failed.
#
# So any advertiser check-approved.py has found approved, with products in its
# feed, and not already listed above is imported automatically. That report is
# written on every refresh and already does the hard parts: it excludes the
# advertisers refused on store policy (its REFUSED table) and the ones whose
# feed is genuinely empty, which CJ confirmed in writing for Tenergy,
# Trampoline Parts, SilverRushStyle, NordPass and Surfshark -- those have no
# product data and never will.
#
# It runs after this script in the workflow, so the list is one refresh old. A
# newly approved store therefore appears within hours rather than whenever
# somebody remembers. No department is set for an auto-added store: classify.py
# reads each product's own title and Google category, and anything it cannot
# place goes to needs-sorting rather than being guessed into a shelf.
AUTO_CAP = 120          # a new shop cannot flood the site on its first import
AUTO_SCAN = 1200
APPROVED_REPORT = ROOT / "data" / "approved-not-selling.json"


def auto_discovered(existing_ids):
    if not APPROVED_REPORT.exists():
        return []
    try:
        rows = (json.loads(APPROVED_REPORT.read_text()) or {}).get("worth_adding") or []
    except Exception:
        return []
    found = []
    for r in rows:
        aid = str(r.get("id") or "").strip()
        name = (r.get("name") or "").strip()
        if not aid or not name or aid in existing_ids:
            continue
        found.append((name, aid, AUTO_CAP, None, None, AUTO_SCAN))
    return found


def main():
    unplaced, placed_how = [], Counter()
    out, seen, report = [], set(), []
    # stores whose feed could not be READ, as opposed to stores that
    # genuinely had nothing today. The two must never be confused.
    failures = []
    auto = auto_discovered({str(r[1]) for r in STORES})
    if auto:
        print("auto-added from the approved list (no department forced):")
        for r in auto:
            print(f"  + {r[0]} ({r[1]}), cap {r[2]}")
    else:
        print("auto-discovery: no approved advertiser with a feed is missing "
              "from STORES")
    for row in list(STORES) + auto:
        name, adv_id, cap = row[0], row[1], row[2]
        only = row[4] if len(row) > 4 else None
        scan_budget = row[5] if len(row) > 5 else 1000
        kept, offset, scanned = 0, 0, 0
        store_failed = False
        while kept < cap and offset < scan_budget:
            d = gql(QUERY % (CID, adv_id, 100, offset, PID))
            # A reason, every time. Before 24 Dec a dead network, a rejected
            # token and a 502 HTML page all fell through to `rows = []` and
            # broke out of this loop recording nothing, so the run printed
            # "0        0" with the reason column blank and the catalogue went
            # stale with no way to tell why.
            if d.get("_error"):
                report.append((name, 0, 0, d["_error"]))
                failures.append((name, d["_error"]))
                store_failed = True
                break
            rows = ((d.get("data") or {}).get("products") or {}).get("resultList") or []
            if not rows:
                break
            for x in rows:
                if not x:
                    continue
                scanned += 1
                title = clean(x.get("title"))
                img   = x.get("imageLink")
                url   = (x.get("linkCode") or {}).get("clickUrl")
                # stores spell it differently: "in stock", "in_stock", "InStock"
                avail = (x.get("availability") or "").lower().replace("_", " ")
                # Every price on the site is shown as dollars, with no symbol
                # from the feed. A euro price would therefore be displayed as
                # if it were USD. SwitchBot sends mostly EUR, so anything that
                # is not US dollars is dropped rather than mislabelled.
                cur = ((x.get("price") or {}).get("currency")
                       or (x.get("salePrice") or {}).get("currency") or "USD")
                if cur.upper() != "USD":                 continue
                price = money((x.get("price") or {}).get("amount"))
                sale  = money((x.get("salePrice") or {}).get("amount"))
                # every one of these is a reason the card would look broken
                if not (title and img and url):          continue
                if avail and not ("in stock" in avail or "instock" in avail \
                                  or "available" in avail):  continue
                now = sale if (sale and price and 0 < sale < price) else price
                was = price if (sale and price and 0 < sale < price) else None
                if not now or now <= 0:                  continue
                key = (name, title, now)
                if key in seen:                          continue
                seen.add(key)
                pid  = stable_id(adv_id, x.get("gtin"), x.get("mpn"),
                                        x.get("link"))
                # Drop products that must never appear, whatever their category.
                if pid in ID_BLOCKLIST:                  continue
                if any(s in name.lower() for s in BLOCK_STORES):
                    continue
                gcat = (x.get("googleProductCategory") or {}).get("name")
                if name in PART_NUMBER_GUARD and mostly_part_number(title):
                    continue
                slug, how = dept_for(title, gcat)
                if how == "unplaced":
                    # Never guess. A product nobody can place goes on a list
                    # for a person to read, not onto the nearest shelf.
                    unplaced.append({"store": name, "title": title,
                                     "googleCategory": gcat or ""})
                    continue
                if not slug:                             continue
                if only and slug not in only:            continue
                placed_how[how] += 1
                low = title.lower()
                if any(w in low for w in BLOCK):         continue
                if any(w in low for w in UNFIT):         continue
                if not english_only(title):              continue
                # marketplace stores get a quality gate; real retailers do not
                if only is not None:
                    if now < MIN_MARKETPLACE_PRICE:      continue
                    if not readable(title):              continue
                # Which source to trust depends on the department. Beauty
                # stores send "personal care" for everything, which put 105
                # perfumes under Bath & Body, so there the title wins. Pets
                # and electronics send useful categories, so there the feed
                # wins - trusting titles everywhere cost those two accuracy.
                if slug == "beauty":
                    _sub = sub_from_title(slug, title) or sub_for(slug, gcat)
                else:
                    _sub = sub_for(slug, gcat) or sub_from_title(slug, title)
                disc = x.get("discountPercentage")
                offer = {
                    "id": pid,
                    "title": title,
                    "image": secure(img),
                    "affiliate_url": url,
                    "store": name,
                    "brand": clean(x.get("brand")) or None,
                    "price": now,
                    "original_price": was,
                    "discount": int(round(float(disc))) if disc else None,
                    "category": slug,
                    "subcategory": _sub,
                    "type": type_from_title(slug, _sub, title),
                    # The merchant's own Google category. Read since the first
                    # import to pick a department, then thrown away -- which
                    # meant the one trustworthy statement of what a product IS
                    # was discarded on every refresh, leaving the type layer to
                    # guess from titles. Kept now, raw and unparsed, because
                    # product_types.py gates every type guess against it.
                    "gpc": gcat or None,
                    # The barcode and the manufacturer's part number. Both were
                    # read on every import to build the stable id and then
                    # dropped -- the same mistake as the category above. A GTIN
                    # is the only thing that proves two listings in two
                    # different shops are the SAME product, which is what
                    # "who sells this cheapest" needs. Without it stored, no
                    # amount of matching code can work.
                    "gtin": (re.sub(r"[^0-9]", "", x.get("gtin") or "")
                             or None),
                    "mpn": ((x.get("mpn") or "").strip() or None),
                    "source": "cj",
                    # What CJ said, kept as said. Rows whose availability was
                    # not in stock were dropped further up, and a row that
                    # said nothing at all stays None rather than being
                    # promoted to "in stock" by us.
                    "availability": ("in_stock" if avail else None),
                }
                # When this offer was actually seen, and when we stop
                # trusting it. Without this every offer reads as "never
                # verified" and the eligibility rules hold the whole
                # catalogue back -- the 7 Dec report showed 2,366 products
                # and 0 publishable for exactly this reason. CJ is a network
                # feed, so it gets the shortest window of the three.
                offer_rules.stamp(offer, method="network_feed", seen_at=SEEN_AT)
                out.append(offer)
                kept += 1
                if kept >= cap:
                    break
            offset += len(rows)
        # Only if it did not already report a failure. Without this guard the
        # store lands in `report` TWICE -- once with its error and once clean
        # -- and the clean row made it look successful to the run-health
        # ledger, which reset the counter to 0 and then raised it to 1 again
        # on every single run. Another counter that could never count: it
        # would have sat at 1 through a week of 403s and never escalated.
        if not store_failed:
            report.append((name, kept, scanned, ""))

    # discounted products first, so the best deals lead each department
    out.sort(key=lambda p: (-(p["discount"] or 0), p["title"]))
    # Ids come from the merchant now, so they are NOT reassigned here.
    # Two listings can still share a barcode (same item, two sizes), so
    # the duplicates get a suffix and the first one keeps the clean id.
    seen = {}
    for p in out:
        base = p["id"]
        seen[base] = seen.get(base, 0) + 1
        if seen[base] > 1:
            p["id"] = "%s-%d" % (base, seen[base])

    # A product nobody can see a picture of does not belong on a deals site.
    out, _dropped = drop_dead_images(out)

    write_text(ROOT / "data" / "products.json",
        json.dumps(out, indent=1, ensure_ascii=False) + "\n")

    # Department counts now come from scripts/build-departments.py, which
    # reads every stock file -- this one, Rakuten, the Amazon campaigns and
    # the hand-placed offers -- rather than just products.json.
    #
    # It used to be inline here, which meant the Rakuten refresh could not
    # rebuild the counts without a second copy of the same rule, and two
    # copies of a counting rule drift apart. One file, both workflows.
    subprocess.run([sys.executable, str(ROOT / "scripts" / "build-departments.py")],
                   check=True)
    counts = json.loads(
        (ROOT / "data" / "departments.json").read_text(encoding="utf-8"))

    # When this last ran, so a stopped refresh is visible instead of silent.
    # GitHub's scheduler is best-effort: this job asks for every 3 hours and
    # has in practice been running about twice a day. Prices go stale in
    # between, which during Black Friday week means advertising a sale that
    # has ended -- the exact thing our own buying guide warns shoppers about.
    import datetime as _dt
    write_text(ROOT / "data" / "build-info.json",
        json.dumps({
            "generated_at": _dt.datetime.now(_dt.timezone.utc)
                               .strftime("%Y-%m-%dT%H:%M:%SZ"),
            "products": len(out),
            "departments": len(counts),
        }, indent=1) + "\n")

    print("%-22s %6s %8s" % ("STORE", "KEPT", "SCANNED"))
    for name, kept, scanned, err in report:
        print("%-22s %6d %8d %s" % (name, kept, scanned, err))
    by = {}
    for p in out:
        by[p["category"]] = by.get(p["category"], 0) + 1
    write_text(ROOT / "data" / "needs-sorting.json",
               json.dumps(unplaced, indent=1, ensure_ascii=False))
    print("\nSORTED BY: " + ", ".join("%s %d" % (k, v) for k, v in placed_how.most_common()))
    print("COULD NOT PLACE: %d  ->  data/needs-sorting.json" % len(unplaced))
    print("\nTOTAL PRODUCTS: %d  across %d departments" % (len(out), len(by)))
    for k, v in sorted(by.items(), key=lambda kv: -kv[1]):
        print("  %-14s %d" % (k, v))

    # ------------------------------------------------------------------
    # SAY IT OUT LOUD.
    #
    # 24 Dec: CJ returned nothing on three runs running. The downstream guard
    # refused to publish an empty file -- correctly -- and the error it printed
    # was "Only 0 products came back". True, and useless: it could not say
    # whether CJ was down, the token had expired, or every merchant had
    # genuinely sold out. Four hours passed before anyone could tell.
    #
    # A feed that could not be READ is a different event from a feed that was
    # read and was empty, and the two get different endings here.
    # ------------------------------------------------------------------
    # ------------------------------------------------------------------
    # The ledger runs on EVERY run, not only a bad one: a good run is what
    # clears the alarm, and an alarm nothing can switch off is one everybody
    # learns to ignore.
    # ------------------------------------------------------------------
    import datetime as _dt
    now_iso = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        was = json.loads(RUN_HEALTH.read_text()) if RUN_HEALTH.exists() else {}
    except Exception:                               # noqa: BLE001
        was = {}
    failed_names = {n for n, _why in failures}
    # belt and braces. The report shape has fooled this once already;
    # a store that reported a failure is not ok, whatever else is in
    # the list.
    ok_names = [n for n, _k, _s, err in report
                if not err and n not in failed_names]
    ledger = update_run_health(was, ok_names, failures, now_iso)
    write_text(RUN_HEALTH, json.dumps(ledger, indent=1) + "\n")

    for name, n in recoveries(was, ledger):
        print("\n  RECOVERED: %s is reading again after %d failed run(s)." % (name, n))

    hot = escalations(ledger)
    if hot:
        print("\n" + "!" * 62)
        print("NOT A BLIP -- %d STORE(S) DARK FOR %d RUNS OR MORE"
              % (len(hot), ESCALATE_AT))
        print("!" * 62)
        for name, n, why in hot:
            print("  %-22s %d runs in a row   %s" % (name, n, why[:70]))
        print("\n  CJ refreshes every three hours, so %d runs is about %d hours"
              % (ESCALATE_AT, ESCALATE_AT * 3))
        print("  of these shops being dark. This will not fix itself.")

    if failures:
        print("\n" + "=" * 62)
        print("COULD NOT READ %d OF %d STORE FEED(S)" % (len(failures), len(report)))
        print("=" * 62)
        for name, why in failures:
            print("  %-22s %s" % (name, why))
        # ask CJ whether it is down before blaming the token
        hint = failure_hint(failures, cj_in_maintenance())
        if hint:
            print("\n  " + hint)
        if not out:
            print("\n  Nothing was imported, so nothing will be published. The "
                  "site keeps\n  yesterday's catalogue, which is the right "
                  "outcome -- but it is now\n  going stale, and the reason is "
                  "the line(s) above.")

            # ONE EMAIL PER OUTAGE, NOT ONE PER RUN.
            #
            # MJ, 24 Dec: "I want my things to always spin... why can't you
            # design our system so it doesn't break every time something goes
            # wrong?"
            #
            # CJ went into planned maintenance and this exited 1 every three
            # hours, so he got the same failed-run email over and over about
            # somebody else's scheduled downtime. The outage is real and he
            # should hear about it -- once, when it starts, and once when it
            # ends. In between the run keeps the last good catalogue and says
            # so in the log, where it costs nobody anything to look.
            since, alerted = read_outage_flag()
            if not alerted:
                write_outage_flag(since or dt.datetime.now(dt.timezone.utc), True)
                print("\n  Saying this ONCE. While it stays down these runs "
                      "will pass\n  quietly and the log will keep the detail; "
                      "you get one more\n  line when it starts reading again.")
                sys.exit(1)
            down_h = (dt.datetime.now(dt.timezone.utc) - since).total_seconds() / 3600
            print("\n  Already reported %.0fh ago, so this run passes quietly. "
                  "Nothing\n  new to tell you until CJ answers again." % down_h)
            sys.exit(0)
        print("\n  %d product(s) did import, so the good stores still publish."
              % len(out))
        clear_outage_flag()

if __name__ == "__main__":
    # The token comes from the environment first, so GitHub Actions can
    # supply it from the repository's encrypted secrets and nothing has to
    # live on any one machine. The local file is only a fallback.
    TOKEN = (os.environ.get("CJ_PAT") or "").strip()
    if not TOKEN:
        tf = ROOT / "scripts" / ".cj-token"
        if not tf.exists():
            sys.exit("No CJ token: set CJ_PAT, or create scripts/.cj-token")
        TOKEN = tf.read_text().strip()
    main()
