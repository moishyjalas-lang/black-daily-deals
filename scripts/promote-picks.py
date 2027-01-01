#!/usr/bin/env python3
"""Turn the pick inbox into data/ebay-picks.json. Runs unattended.

THE PIPELINE THIS COMPLETES

  1. somebody clicks the EBF collect bookmark on an eBay search page
  2. every listing on that page posts into the pick inbox (Supabase)
  3. THIS SCRIPT reads the inbox, throws out the junk, ranks what is left,
     and writes the winners into data/ebay-picks.json
  4. build-department-hubs.py puts them on the department pages

Steps 2 to 4 need nobody. Step 1 is a click, because eBay has no API for us
-- the developer account was rejected -- and eBay blocks server requests, so
a human-held browser is the only honest way in.

WHY THIS IS A PROJECTION, NOT AN APPEND

Every run rebuilds each category's picks from the whole inbox rather than
adding to what is already there. That is deliberate: eBay listings end, and
a file that only ever grows fills up with dead links. Rebuilding means a
listing that has gone quiet simply stops being chosen, and the file is
self-healing. It also means this script is safe to run as often as you like.

NO CREDENTIALS

It reads a view, pick_inbox_export, with the site's own publishable key --
the one that already ships in the website's JavaScript. The view exposes
only columns that are about to be published anyway. The inbox table itself
stays closed. That is what lets this run in GitHub Actions with no secret
for somebody to add by hand.
"""
import json
import pathlib

from safe_write import write_json
import re
import sys
import urllib.error
import urllib.request
from datetime import date, timedelta
from urllib.parse import parse_qsl, urlsplit

ROOT = pathlib.Path(__file__).resolve().parent.parent
CATS = ROOT / "data" / "ebay-categories.json"
OUT = ROOT / "data" / "ebay-picks.json"

SUPABASE = "https://ncdmhmgkurfphdrjvhin.supabase.co"
# Public by design: this key is in the site's own JavaScript. It can read the
# export view and nothing else.
PUBLISHABLE = "sb_publishable_JlZwPcWeKy6vgN8LH8jSFw_zXZUx_2j"

# A department page shows 48 cards. Keeping a bit more than that means a few
# listings can end between runs without the page thinning out, while still
# being a shortlist rather than a dump.
PER_CATEGORY = 60

TRACK_KEYS = ("mkcid", "mkrid", "siteid", "campid", "customid", "toolid", "mkevt")

# ---------------------------------------------------------------------------
# What gets thrown out.
#
# These patterns are the difference between a curated page and a dump. Every
# one of them is something that actually turned up in the first 5,600
# candidates, not a hypothetical.
# ---------------------------------------------------------------------------

# Third-party kit that borrows a brand name it does not carry. "Cordless
# Impact Wrench for Dewalt 20V Battery" is not a DeWalt tool, and a shopper
# who thinks it is will be disappointed by us, not by the seller.
BORROWED_BRAND = re.compile(
    r"\b(?:for|fits|fit|compatible\s+with|replacement\s+for|suits)\s+"
    r"(?:dewalt|milwaukee|makita|ryobi|bosch|black\s*\+?\s*decker|craftsman|"
    r"ridgid|hart|kobalt|porter[- ]cable|metabo|hilti|skil|dyson|shark|"
    r"kitchenaid|cuisinart|ninja|keurig|nespresso|iphone|samsung|apple)\b",
    re.I,
)

# Not a single buyable product.
NOT_ONE_PRODUCT = re.compile(
    r"\blots?\b|\b(?:job\s*lot|wholesale|mystery|random\s+(?:colou?r|pick)|"
    r"you\s+choose|pick\s+your|assorted\s+lot|grab\s+bag|empty\s+box|"
    r"box\s+only|manual\s+only|instructions\s+only|for\s+parts|"
    r"not\s+working|as[- ]is|read\s+description)\b",
    re.I,
)

# Things we do not sell, per the store's own standards.
AGAINST_STANDARDS = re.compile(
    r"\b(?:vape|vaping|e[- ]?cig|cigarette|tobacco|hookah|shisha|bong|"
    r"knife|knives|dagger|machete|sword|katana|gun|rifle|pistol|ammo|"
    r"ammunition|holster|taser|pepper\s+spray|lingerie|thong|bikini|"
    r"fetish|adult\s+toy)\b",
    re.I,
)

# Political merchandise, of every side.
#
# The collectibles search turned up a "FREEDOM Coin, 1oz Golden Token,
# Signed" branded to a political movement. Two separate reasons to keep it
# off: a general deals site that sells campaign merchandise picks a fight
# with half of its own audience, and a novelty "golden token" sold beside
# real bullion is the exact thing the collectibles page warns readers about.
#
# This list names figures and movements from across the spectrum on purpose.
# A filter that caught one side would be a political act of its own.
POLITICAL = re.compile(
    r"\b(?:trump|maga|biden|kamala|harris\s+walz|obama|desantis|newsom|"
    r"aoc|pelosi|ramaswamy|vivek|hillary|clinton\s+campaign|bernie\s+sanders|"
    r"turning\s+point\s+usa|charlie\s+kirk|antifa|proud\s+boys|"
    r"make\s+america|let\s+freedom|patriot\s+coin|freedom\s+coin|"
    r"campaign\s+(?:coin|button|pin|hat|flag)|"
    r"(?:democrat|republican)\s+(?:party|campaign|coin|pin|hat|flag))\b",
    re.I,
)

# A nudge in the ranking, never a requirement: plenty of good listings in
# crafts or food carry no brand at all.
KNOWN_BRANDS = re.compile(
    r"\b(?:milwaukee|dewalt|makita|ryobi|bosch|craftsman|ridgid|kobalt|metabo|"
    r"nike|adidas|new\s+balance|asics|brooks|skechers|reebok|puma|converse|"
    r"vans|timberland|clarks|merrell|hoka|saucony|crocs|dr\.?\s*martens|"
    r"kitchenaid|cuisinart|ninja|instant\s+pot|breville|hamilton\s+beach|"
    r"keurig|vitamix|oster|whirlpool|frigidaire|nespresso|shark|dyson|"
    r"anker|ecoflow|jackery|bluetti|goal\s+zero|"
    r"lego|hasbro|mattel|fisher[- ]price|melissa\s*&?\s*doug|"
    r"samsonite|away|tumi|osprey|jansport|north\s+face|patagonia|columbia|"
    r"apple|samsung|sony|lg|dell|hp|lenovo|asus|acer|logitech|razer|"
    r"nintendo|playstation|xbox|"
    r"seiko|citizen|casio|fossil|timex|"
    r"graco|chicco|britax|uppababy|evenflo|"
    r"yamaha|fender|gibson|roland|shure|audio[- ]technica|sennheiser|jbl)\b",
    re.I,
)


# ---------------------------------------------------------------------------
# Does this listing actually belong in this department?
#
# This is the filter whose absence put vinyl stickers on the appliances page
# and pet styptic powder under health. The search queries were right -- "air
# fryer blender coffee maker", "vitamins supplements" -- but eBay matches a
# search loosely, and cheap high-volume accessories win on units sold. So
# nothing stopped a $6.95 sticker pack outranking a toaster.
#
# TITLE HEAD vs TITLE TAIL
# What a listing IS sits in the head of its title. What it FITS sits in the
# tail, after "for" or "compatible with". That is the same insight the
# borrowed-brand filter rests on, and it does the same work here:
#
#   "Kitchen Heat Resistant Mat for Air Fryer, Blender, Coffee Maker"
#      head = "Kitchen Heat Resistant Mat"      -> a mat, not an appliance
#   "Ninja AF101 Air Fryer 4 Qt Black"
#      head = the whole title                   -> an appliance
#
# So a department term has to appear in the HEAD. Matching the whole title
# would keep every mat, tray and cover that merely names the appliance it
# sits under.
# ---------------------------------------------------------------------------

FOR_TAIL = re.compile(r"\b(?:for|fits?|compatible\s+with|replacement\s+for|suits)\b", re.I)


def head_of(title: str) -> str:
    """The part of a title that says what the thing is."""
    m = FOR_TAIL.search(title)
    return title[:m.start()] if m else title


# At least one of these has to appear in the head of the title. They are
# deliberately broad -- this is a gate against the obviously-wrong department,
# not a whitelist of approved products.
DEPT_TERMS = {
    "appliances": r"air\s?fry|blender|coffee\s*maker|espresso|microwave|toaster|stand\s*mixer|hand\s*mixer|kettle|juicer|slow\s*cooker|pressure\s*cooker|instant\s*pot|vacuum|dishwasher|refrigerator|fridge|freezer|washer|dryer|oven|range\b|food\s*processor|rice\s*cooker|griddle|waffle|ice\s*maker|humidifier|air\s*purifier|dehumidifier|space\s*heater|garbage\s*disposal|cooktop|grill\b",
    "auto": r"\bcar\b|truck|vehicle|\bauto|dash\s*cam|tire|wheel|brake|headlight|tail\s*light|seat\s*cover|floor\s*mat|\bobd|jump\s*starter|motor\s*oil|wiper|coolant|spark\s*plug|alternator|radiator|\bsuv\b|jeep|trailer\s*hitch",
    "baby": r"baby|infant|toddler|newborn|stroller|car\s*seat|crib|bassinet|diaper|nursing|pacifier|high\s*chair|baby\s*carrier|swaddle|playpen|\bbib\b|breast\s*pump|changing\s*(?:pad|table)|nursery",
    "beauty": r"makeup|lipstick|mascara|eyeshadow|foundation|concealer|skincare|serum|moisturi[sz]|cleanser|toner|shampoo|conditioner|perfume|fragrance|cologne|nail\s*(?:polish|kit)|body\s*lotion|face\s*(?:cream|mask)|hair\s*(?:dryer|straight|curl)|clipper|trimmer|razor|\bspa\b|palette|cosmetic",
    "books": r"\bbook|hardcover|paperback|cookbook|novel|textbook|box(?:ed)?\s*set|encyclopedia|biography|\bmanga\b|comic",
    "business-industrial": r"shelving|pallet|hand\s*truck|\bdolly\b|workbench|work\s*bench|safety\s*(?:glass|goggle|vest|helmet)|hard\s*hat|work\s*gloves|respirator|ear\s*muffs|\bcommercial\b|industrial|label\s*printer|thermal\s*printer|cash\s*(?:register|drawer)|\bcasters\b|storage\s*rack|\bbin\b|conveyor|hose\s*reel|floor\s*(?:scrubber|sweeper)|utility\s*cart|\bsteamer\b|\bfryer\b|griddle|prep\s*table|stainless\s*steel\s*table",
    "collectibles-art": r"funko|\bpop!?\b|trading\s*cards?|booster|\bgraded\b|\bpsa\b|\bbgs\b|\bcgc\b|\bcoins?\b|bullion|\bsilver\b|\bbar\b|numismatic|antique|vintage|memorabilia|figurine|\bstatue\b|collectible|\bprint\b|canvas|poster|wall\s*art|\bpainting\b|lithograph|sculpture|\bstamps?\b|autograph|signed\b|\bbobblehead\b|\bdiecast\b",
    "computers": r"laptop|desktop|chromebook|macbook|\bimac\b|monitor|keyboard|\bmouse\b|\bssd\b|hard\s*drive|\bhdd\b|\bram\b|memory|graphics\s*card|\bgpu\b|\bcpu\b|processor|motherboard|docking|printer|scanner|router|webcam|\bnas\b|thunderbolt|\busb-?c\b|\bpc\b",
    "crafts": r"yarn|thread|fabric|sewing|knit|crochet|\bbead|scrapbook|\bpaint|paint\s*brush|canvas|glue|craft|embroider|quilt|rubber\s*stamp|die\s*cut|resin|polymer\s*clay|cricut|vinyl\s*sheet|cross\s*stitch|macrame|loom",
    "electronics": r"\btv\b|television|headphone|earbud|speaker|soundbar|tablet|\bipad\b|camera|drone|smart\s*watch|projector|\bconsole\b|bluetooth|phone|smartphone|\bkindle\b|webcam|microphone|turntable|radio|\bgps\b|e-?reader|streaming\s*(?:stick|device)|\bhdmi\b",
    "everyday": r"storage|organi[sz]er|caddy|\bbin\b|container|cleaning|trash|laundry|hanger|basket|\bcart\b|drawer|paper\s*towel|\bsoap\b|detergent|batter(?:y|ies)|light\s*bulb|broom|\bmop\b|dust\s*pan|shelving|hook",
    "fashion": r"jacket|coat|\bshirt|t-?shirt|sweater|hoodie|sweatshirt|jeans|pants|trousers|dress\b|skirt|blouse|\bsuit\b|blazer|\bvest\b|shorts|\bhat\b|\bcap\b|beanie|scarf|glove|\bbelt\b|\bsocks?\b|handbag|purse|wallet|parka|windbreaker|cardigan|leggings",
    "food": r"coffee|\btea\b|snack|cand(?:y|ies)|chocolate|cookie|biscuit|cereal|sauce|spice|seasoning|honey|syrup|\bnuts?\b|jerky|pasta|noodle|\brice\b|flour|olive\s*oil|vinegar|jam\b|peanut\s*butter|protein\s*bar|popcorn|chips\b|gift\s*basket",
    "garden": r"garden|lawn|planter|\bplant\b|seeds?\b|potting\s*soil|mower|\bhose\b|sprinkler|patio|solar\s*light|bird\s*(?:feeder|bath|house)|greenhouse|pruner|shears|trellis|\byard\b|compost|wheelbarrow|hedge|fertili[sz]er|outdoor\s*(?:decor|statue|light)",
    "health": r"vitamin|supplement|\bprotein\b|collagen|omega[- ]?3|probiotic|magnesium|melatonin|fish\s*oil|multivitamin|blood\s*pressure|thermometer|pulse\s*oximeter|first\s*aid|massager|heating\s*pad|\bbrace\b|compression\s*(?:sock|sleeve)|bathroom\s*scale|glucose|\bbiotin\b|\bzinc\b|turmeric|ashwagandha|electrolyte",
    "home": r"\blamp\b|\brug\b|curtain|furniture|sofa|couch|\bchair\b|\btable\b|shelf|shelves|bedding|pillow|blanket|towel|cookware|\bpan\b|\bpot\b|dinnerware|\bplates?\b|\bvase\b|mirror|\bclock\b|wall\s*art|cushion|\bdecor\b|dresser|nightstand|bookcase|ceiling\s*(?:fan|light)",
    "jewelry-watches": r"\bwatch(?:es)?\b|\bring\b|necklace|bracelet|earring|pendant|\bchain\b|brooch|anklet|cufflink|\bgold\b|sterling\s*silver|diamond|\bpearl\b|gemstone|\bcharm\b|wristwatch",
    "mattresses": r"mattress|\btopper\b|pillow|\bsheets?\b|bedding|duvet|comforter|bed\s*frame|box\s*spring|mattress\s*protector|quilt|\bbedspread\b|headboard",
    "music": r"guitar|\bbass\b|piano|\bkeyboard\b|\bdrum|violin|ukulele|\bamp(?:lifier)?\b|microphone|audio\s*interface|\bmidi\b|synth|effects?\s*pedal|cymbal|saxophone|trumpet|flute|clarinet|turntable|\bdj\b|studio\s*monitor|metronome|capo|\bstrings\b",
    "office-school": r"\bdesk\b|office\s*chair|printer|\bpaper\b|\bpens?\b|pencil|notebook|binder|calculator|stapler|laminator|whiteboard|shredder|filing|planner|marker|highlighter|backpack|folder|label\s*maker|monitor\s*(?:stand|arm)|\btoner\b|\bink\b",
    "pets": r"\bdog|\bcat\b|puppy|kitten|\bpet\b|aquarium|fish\s*tank|\bbird\b|hamster|rabbit|litter|leash|\bcollar\b|kennel|\bcrate\b|chew\s*toy|catnip|\bharness\b|grooming|\bkibble\b|scratching\s*post",
    "power": r"power\s*station|generator|solar\s*panel|inverter|\bups\b|portable\s*power|jump\s*starter|power\s*bank|lithium\s*battery|lifepo4|battery\s*backup|solar\s*kit|charge\s*controller|\bwatt",
    "seasonal": r"christmas|\bxmas\b|holiday|halloween|thanksgiving|easter|valentine|wreath|ornament|garland|christmas\s*tree|pumpkin|costume|string\s*lights?|inflatable|stocking|advent|menorah|nutcracker|snowman|\bfestive\b",
    "shoes": r"\bshoes?\b|sneaker|\bboots?\b|sandal|slipper|\bcleats?\b|loafer|\bheels?\b|trainers?\b|running\s*shoe|oxford|\bmule\b|flip\s*flop|\bclogs?\b|moccasin|\bpumps\b",
    "sports": r"dumbbell|kettlebell|\bweights?\b|barbell|treadmill|exercise\s*bike|\byoga\b|resistance\s*band|weight\s*bench|\bgolf\b|tennis|basketball|football|soccer|baseball|\bbike\b|bicycle|helmet|fitness|workout|camping|\btent\b|fishing|kayak|skate|snowboard|\bski\b|pickleball|boxing",
    "tools": r"\bdrill\b|impact\s*driver|\bsaw\b|wrench|socket|screwdriver|hammer|\bpliers?\b|sander|grinder|multimeter|tool\s*(?:set|kit|box)|\blevel\b|tape\s*measure|\bclamp\b|ratchet|air\s*compressor|torque|nail\s*gun|stud\s*finder|\bchisel\b|\bvise\b|caulk|work\s*light",
    "toys": r"\blego\b|\btoys?\b|\bdoll\b|action\s*figure|puzzle|board\s*game|playset|\bplush\b|stuffed\s*animal|building\s*block|\brc\s|remote\s*control\s*(?:car|truck)|train\s*set|play\s*kitchen|\bnerf\b|figurine|minifig|card\s*game",
    "travel": r"luggage|suitcase|carry[- ]on|backpack|duffel|\btravel\b|packing\s*cube|passport|neck\s*pillow|toiletry|garment\s*bag|spinner|\btsa\b|\btote\b|\bcarryon\b",
    "videogames": r"nintendo|\bswitch\b|playstation|\bps[45]\b|xbox|controller|video\s*game|\bgaming\b|steam\s*deck|joy-?con|\bdualsense\b|\bgamecube\b|\bwii\b|headset",
}
DEPT_TERMS = {k: re.compile(v, re.I) for k, v in DEPT_TERMS.items()}

# Things that pass the term gate but still do not belong. Checked against the
# WHOLE title, because here the giveaway is usually in the tail.
DEPT_EXCLUDE = {
    # A pet first-aid kit is a pet product. It says "first aid", so the gate
    # above lets it through; this is what sends it back.
    "health": r"first\s*aid\s*beauty|\bdogs?\b|\bcats?\b|puppy|kitten|\bpets?\b|\bvet\b|equine|\bhorse\b",
    # The pool is full of jewellery storage. A department of 48 jewellery
    # boxes is not a jewellery department.
    "jewelry-watches": r"jewelry\s*(?:box|organi[sz]er|case|stand|holder|roll|pouch|tray)|display\s*case|watch\s*(?:box|case|stand|winder|band|strap)|cleaning\s*cloth|(?:jewelry|jewellery)\s*(?:and|&)\s*watch|watch\s*(?:and|&)\s*(?:jewelry|jewellery)|storage\s*box",
    # Appliance accessories, which outnumber appliances in the search results.
    # Appliance repair parts are an enormous eBay category and they swamp
    # any appliance search. A compressor relay is not a refrigerator, and an
    # OEM part number in the title is the surest sign of one.
    "appliances": r"\bparts?\b|\bmotor\b|\brelay\b|overload|\bstarters?\b|"
                  r"\bswitch\b|assembly|\bvalve\b|thermostat|\bpumps?\b|"
                  r"\bbelts?\b|bearing|heating\s*element|control\s*board|"
                  r"igniter|solenoid|capacitor|compressor|\bfuse\b|"
                  r"\blatch\b|\bcatch\b|\bstrike\b|\bhinge\b|\bseal\b|"
                  r"\blegs?\b|\bfeet\b|\bfoot\b|repair\s*kit|\bgenuine\s+oem|"
                  r"\boem\b|\bap\d{5,}\b|"
                  r"\bps\d{6,}\b|\bw1\d{6,}\b|\bwr\d{2}[a-z]\d|"
                  r"\brollers?\b|\bmovers?\b|\bbanner\b|\bsigns?\b|\bdolly\b|\bmat\b|\btray\b|\bcover\b|\bfilter\b|\bknob\b|\bgasket\b|\bhose\b|\bliner\b|\bsleeve\b|parchment|\bbasket\b|\bshelf\b|replacement",
    "mattresses": r"\bpet\b|\bdog\b|\bcat\b|crib|doll",
    "baby": r"\bdog\b|\bcat\b|\bpet\b",
    # These are the storage and display trade that rides along with every
    # collectibles search. A card sleeve is not a collectible.
    "collectibles-art": r"\bsleeves?\b|top\s*loader|toploader|card\s*saver|"
                        r"binder|\balbum\b|display\s*(?:case|stand|shelf)|"
                        r"acrylic\s*case|\bframe\b|\beasel\b|storage\s*box|"
                        r"\bmagnifier\b|\btweezers\b",
    "business-industrial": r"\bdecals?\b|\bstickers?\b|\bbanner\b",
}
DEPT_EXCLUDE = {k: re.compile(v, re.I) for k, v in DEPT_EXCLUDE.items()}

# Stickers and decals flooded several departments: they are cheap, they sell
# in huge numbers, and they name whatever they are stuck to. They are a real
# product in crafts and seasonal, and noise everywhere else.
STICKER = re.compile(r"\bstickers?\b|\bdecals?\b|\bvinyl\s*(?:sticker|decal|graphic)|\bpatch(?:es)?\b", re.I)
STICKER_OK = {"crafts", "seasonal", "toys"}


# An accessory FOR a department's product is not a product OF that department.
#
# English puts the head noun last in a noun phrase, so the word order settles
# it: "Washer Dryer Stand" is a stand, "Mini Fridge Stand" is a stand,
# "Office Chair Casters" are casters. In each the department's own word comes
# FIRST and the accessory word comes after it -- the accessory is what is
# being sold. "Ninja Air Fryer" has no accessory word at all.
#
# Four departments are exempt, because there the accessory IS the product: a
# floor mat is a car product, a storage cart is an everyday product, craft
# supplies are supplies, and a dock or cable is a computer product.
ACCESSORY = re.compile(
    r"\b(?:stands?|pedestals?|risers?|bases?|rollers?|movers?|casters?|"
    r"mats?|trays?|covers?|liners?|sleeves?|holders?|brackets?|mounts?|"
    r"adapters?|replacements?|spare\s*parts?|filters?|knobs?|gaskets?|"
    r"cases?|protectors?|skins?|decals?|dollys?|dollies)\b",
    re.I,
)
ACCESSORY_IS_THE_PRODUCT = {"auto", "everyday", "crafts", "computers",
                            "mattresses"}


def accessory_of(title: str, cat: str) -> bool:
    if cat in ACCESSORY_IS_THE_PRODUCT:
        return False
    terms = DEPT_TERMS.get(cat)
    if not terms:
        return False
    head = head_of(title)
    t = terms.search(head)
    if not t:
        return False
    # Any accessory word in the head means the accessory is the product,
    # whichever side of the department's word it falls on. Word order caught
    # "Washer Dryer Stand"; it missed "1/4in Jack to 1/8in Mono Adapter Mic
    # Guitar Headset", which led the music page with a cable.
    #
    # The overlap guard is what keeps this honest: an accessory word that sits
    # INSIDE the department term is part of the product's own name. "Stand
    # Mixer" is an appliance, not a stand.
    for a in ACCESSORY.finditer(head):
        if a.end() <= t.start() or a.start() >= t.end():
            return True
    return False


def belongs(title: str, cat: str) -> bool:
    """Is this listing plausibly a product of this department?"""
    terms = DEPT_TERMS.get(cat)
    if terms and not terms.search(head_of(title)):
        return False
    bad = DEPT_EXCLUDE.get(cat)
    if bad and bad.search(title):
        return False
    if cat not in STICKER_OK and STICKER.search(title):
        return False
    if accessory_of(title, cat):
        return False
    return True


def fingerprint(title: str) -> str:
    """Collapse near-duplicates. Two sellers listing the same drill with
    slightly different wording are one deal to a reader, and showing both
    wastes a card."""
    t = re.sub(r"\([^)]*\)", " ", title.lower())
    t = re.sub(r"\b\d+(\.\d+)?\s*(oz|ml|l|g|kg|lb|lbs|pack|pcs?|ct|count|"
               r"piece|inch|in|ft|mm|cm|v|volt|ah|nm|rpm)\b", " ", t)
    t = re.sub(r"[^a-z0-9]+", " ", t).strip()
    return " ".join(t.split()[:6])


def money(price: str):
    try:
        return float(re.sub(r"[^0-9.]", "", price or ""))
    except ValueError:
        return None


def tracking() -> str:
    """The EPN parameters, taken off links EPN itself generated. Never typed
    from memory: a wrong campid is a link that earns nothing, and it would
    look fine."""
    rows = json.loads(CATS.read_text(encoding="utf-8"))
    for row in rows:
        q = dict(parse_qsl(urlsplit(row.get("url", "")).query, keep_blank_values=True))
        if q.get("campid"):
            return "&".join(f"{k}={q.get(k, '')}" for k in TRACK_KEYS)
    sys.exit("No campid in ebay-categories.json -- refusing to write links "
             "that would earn nothing.")


# eBay listings older than this are not shown (MJ, 1 Jan 2027).
MAX_AGE_DAYS = 7


# Everything the picks need. collected_at is asked for separately because the
# export view did not carry it at first; see fetch_inbox().
COLUMNS = "category,item_id,title,price,image_id,units_sold,discount_shown"


def seen_on(row):
    """The day somebody last actually saw this listing, or None if unknown.

    This used to be date.today(), so every rebuild relabelled every listing
    "price checked today" when nobody had looked at it since it was collected.
    The date is printed beside the price, so it has to be the real one, and
    no date at all is better than an invented one.
    """
    stamp = str(row.get("collected_at") or "")[:10]
    try:
        return date.fromisoformat(stamp).isoformat()
    except ValueError:
        return None


def fetch_inbox() -> list:
    """The inbox with collection dates, or without them if the view has none.

    PostgREST answers 400 when a requested column does not exist. Only that
    answer triggers the retry; any other failure still stops the run.
    """
    try:
        return read_view(COLUMNS + ",collected_at")
    except urllib.error.HTTPError as e:
        body = e.read()[:300]
        if e.code != 400 or b"collected_at" not in body:
            sys.exit(f"inbox read failed: {e.code} {body!r}")
    print("::warning::pick_inbox_export has no collected_at column, so eBay "
          "cards will show no 'price checked' date.")
    try:
        return read_view(COLUMNS)
    except urllib.error.HTTPError as e:
        sys.exit(f"inbox read failed: {e.code} {e.read()[:300]!r}")


def read_view(columns: str) -> list:
    """Read the export view, in pages. PostgREST caps a response at 1,000
    rows, so a plain select silently returns part of the inbox -- the same
    trap that made alerts-sweep think half the catalogue was brand new."""
    rows, page = [], 1000
    for start in range(0, 100_000, page):
        url = (f"{SUPABASE}/rest/v1/pick_inbox_export"
               f"?source=eq.ebay"
               f"&select={columns}"
               f"&order=category.asc,item_id.asc")
        req = urllib.request.Request(url, headers={
            "apikey": PUBLISHABLE,
            "Authorization": f"Bearer {PUBLISHABLE}",
            "Range-Unit": "items",
            "Range": f"{start}-{start + page - 1}",
        })
        with urllib.request.urlopen(req, timeout=60) as r:
            batch = json.loads(r.read().decode("utf-8"))
        rows.extend(batch)
        if len(batch) < page:
            break
    return rows


def rank_key(row):
    title = row.get("title") or ""
    return (
        0 if row.get("discount_shown") else 1,
        -(row.get("units_sold") or 0),
        0 if KNOWN_BRANDS.search(title) else 1,
        -(money(row.get("price")) or 0),
    )


def choose(rows: list) -> dict:
    by_cat: dict[str, list] = {}
    dropped = {"borrowed_brand": 0, "not_one_product": 0,
               "against_standards": 0, "short_title": 0, "duplicate": 0,
               "no_price": 0, "wrong_department": 0, "political": 0}

    for r in rows:
        title = (r.get("title") or "").strip()
        if len(title) < 15:
            dropped["short_title"] += 1; continue
        if not money(r.get("price")):
            dropped["no_price"] += 1; continue
        if BORROWED_BRAND.search(title):
            dropped["borrowed_brand"] += 1; continue
        if NOT_ONE_PRODUCT.search(title):
            dropped["not_one_product"] += 1; continue
        if AGAINST_STANDARDS.search(title):
            dropped["against_standards"] += 1; continue
        if POLITICAL.search(title):
            dropped["political"] += 1; continue
        if not belongs(title, r["category"]):
            dropped["wrong_department"] += 1; continue
        by_cat.setdefault(r["category"], []).append(r)

    chosen = {}
    for cat, items in by_cat.items():
        items.sort(key=rank_key)
        seen, keep = set(), []
        for it in items:
            fp = fingerprint(it["title"])
            if fp and fp in seen:
                dropped["duplicate"] += 1
                continue
            seen.add(fp)
            keep.append(it)
            if len(keep) >= PER_CATEGORY:
                break
        chosen[cat] = keep
    return chosen, dropped


def main() -> int:
    track = tracking()
    rows = fetch_inbox()
    if not rows:
        print("inbox is empty -- nothing to promote, nothing written.")
        return 0

    # FRESH ONLY (MJ, 1 Jan 2027). eBay listings end and change price, and we
    # cannot re-read them from a server. A listing not seen in the last
    # MAX_AGE_DAYS is not shown; one with no known date cannot prove it is
    # fresh, so it is not shown either. On 1 Jan every one of the 22,071 open
    # listings had been collected on 29-30 Nov, so this empties the eBay cards
    # until fresh ones are collected with the bookmark. That is the point: an
    # empty shelf is honest, a month-old price labelled as today's is not.
    cutoff = (date.today() - timedelta(days=MAX_AGE_DAYS)).isoformat()
    fresh = [r for r in rows if (seen_on(r) or "") >= cutoff]
    if not fresh:
        write_json(OUT, [])
        print(f"::notice::none of the {len(rows)} inbox listings was collected in the "
              f"last {MAX_AGE_DAYS} days -- eBay cards are off until fresh ones are "
              "collected with the bookmark. Wrote an empty ebay-picks.json.")
        return 0
    if len(fresh) < len(rows):
        print(f"  {len(rows) - len(fresh)} listing(s) older than {MAX_AGE_DAYS} days left out")
    rows = fresh

    chosen, dropped = choose(rows)
    picks = []
    for cat in sorted(chosen):
        for it in chosen[cat]:
            if not (it.get("image_id") and it.get("item_id")):
                continue
            pick = {
                "id": it["item_id"],
                "title": it["title"],
                "price": it["price"],
                "img": f"https://i.ebayimg.com/images/g/{it['image_id']}/s-l500.jpg",
                "category": cat,
                "url": f"https://www.ebay.com/itm/{it['item_id']}?{track}",
            }
            seen = seen_on(it)
            if seen:
                pick["checked"] = seen
            picks.append(pick)

    if len(picks) < 20:
        sys.exit(f"only {len(picks)} picks survived filtering -- refusing to "
                 "overwrite ebay-picks.json with that. Something is wrong "
                 "with the inbox or the filters.")

    write_json(OUT, picks)

    print(f"inbox: {len(rows)} candidates")
    print("dropped: " + ", ".join(f"{k} {v}" for k, v in dropped.items() if v))
    print(f"wrote {len(picks)} picks across {len(chosen)} departments\n")
    for cat in sorted(chosen):
        n = sum(1 for p in picks if p["category"] == cat)
        print(f"  {cat:<18} {n:>3}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
