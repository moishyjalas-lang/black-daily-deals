"""Subcategory rules for the eBay and Amazon picks.

Why this file exists. `search.html` already loads data/ebay-picks.json and
data/amazon-picks.json, and already filters the grid with
`x.subcategory === activeSub`. The picks simply never carried a
`subcategory` field: they were sorted to a department and no further. So of
the 226 subcategories in the tree, only the 51 that CJ's own TITLE_SUBS
could name had anything on them. The other 175 were empty shelves with
stock sitting one level above them.

import-cj.py's TITLE_SUBS covers 9 departments. These are the rest, written
against the real pick titles rather than guessed.

The rule that governs every line here is the one import-cj.py already
states: **never guess**. A pick whose title matches nothing stays on the
department page where it already is. An empty subcategory is honest; a
product on the wrong shelf is not.

Patterns are lowercase regular expressions tried in order, first match wins,
so put the specific before the general.
"""

RULES = {
 "appliances": [
   (r"\b(refrigerator|fridge|freezer|ice maker|wine cooler)s?\b", "Refrigerators & Freezers"),
   (r"\b(washer|dryer|laundry centre|laundry center)s?\b", "Laundry"),
   (r"\bdishwasher\b", "Dishwashers"),
   (r"\b(range|oven|cooktop|stove|air fryer oven)s?\b", "Ranges & Ovens"),
   (r"\bmicrowave\b", "Microwaves"),
   (r"\b(vacuum|robot vac|steam mop|carpet clean|floor care)s?\b", "Vacuums & Floor Care"),
   (r"\b(air conditioner|dehumidifier|humidifier|space heater|air purifier|portable ac)s?\b",
    "Heating, Cooling & Air"),
 ],
 "mattresses": [
   (r"\b(mattress topper|topper|mattress protector|protector|encasement)s?\b", "Toppers & Protectors"),
   (r"\b(pillow)s?\b", "Pillows"),
   (r"\b(bed frame|platform bed|headboard|box spring|bed base|foundation)s?\b", "Bed Frames & Bases"),
   (r"\b(mattress)s?\b", "Mattresses"),
 ],
 "everyday": [
   (r"\b(paper towel|toilet paper|napkin|paper plate|plastic cup|cutlery|foil|cling|parchment)s?\b",
    "Paper & Plastic"),
   (r"\b(detergent|fabric softener|dryer sheet|stain remover|laundry)s?\b", "Laundry"),
   (r"\b(trash bag|garbage bag|bin liner|trash can)s?\b", "Trash & Bags"),
   (r"\b(batteries|battery|light bulb|led bulb|flashlight)s?\b", "Batteries & Bulbs"),
   (r"\b(storage bin|organizer|shelf liner|container set|tote)s?\b", "Storage & Organization"),
   (r"\b(air freshener|odor|deodorizer|candle|diffuser)s?\b", "Air Care"),
   (r"\b(cleaner|cleaning|disinfect|bleach|wipes|sponge|mop|broom)s?\b", "Cleaning Supplies"),
 ],
 "tools": [
   (r"\b(drill|impact driver|circular saw|miter saw|angle grinder|sander|nail gun|power tool|jigsaw|router)s?\b",
    "Power Tools"),
   (r"\b(tool box|tool chest|tool bag|tool storage|rolling cabinet)s?\b", "Tool Storage"),
   (r"\b(tape measure|level|laser measure|square|caliper|stud finder)s?\b", "Measuring & Layout"),
   (r"\b(safety glass|hard hat|work glove|respirator|ear muff|knee pad|coverall)s?\b",
    "Safety & Workwear"),
   (r"\b(glue|adhesive|epoxy|caulk|sealant|duct tape|tape\b)", "Glues, Tapes & Sealants"),
   (r"\b(screw|bolt|nail|anchor|hinge|bracket|fastener|washer set)s?\b", "Hardware"),
   (r"\b(wrench|screwdriver|plier|hammer|socket set|hand tool|utility knife|chisel)s?\b", "Hand Tools"),
 ],
 "seasonal": [
   (r"\b(grill|smoker|bbq|barbecue|griddle)s?\b", "Grills & Smokers"),
   (r"\b(patio set|patio furniture|outdoor sofa|adirondack|lounger|bistro set)s?\b", "Patio Furniture"),
   (r"\b(fire pit|patio heater|chiminea)s?\b", "Fire Pits & Heaters"),
   (r"\b(umbrella|canopy|gazebo|pergola|shade sail)s?\b", "Shade & Umbrellas"),
   (r"\b(pool|hot tub|spa|inflatable pool)s?\b", "Pools & Hot Tubs"),
   (r"\b(shed|deck box|outdoor storage)s?\b", "Sheds & Outdoor Storage"),
   (r"\b(christmas|xmas|holiday light|wreath|garland|nativity)s?\b", "Christmas"),
   (r"\b(halloween|pumpkin|costume)s?\b", "Halloween"),
   (r"\b(party|balloon|banner|confetti|tableware set)s?\b", "Party Supplies"),
 ],
 "fashion": [
   (r"\b(men'?s|mens)s?\b.*\b(shirt|jacket|coat|pant|jean|hoodie|sweater|suit|short)s?\b",
    "Men's Clothing"),
   (r"\b(coverall|workwear|hi-?vis|carhartt|work shirt|work pant)s?\b", "Men's Workwear"),
   (r"\b(women'?s|womens|ladies)s?\b.*\b(dress|blouse|skirt|top|jacket|coat|pant|jean|sweater)s?\b",
    "Women's Clothing"),
   (r"\b(kids|girls|boys|toddler|youth)s?\b.*\b(shirt|jacket|pant|dress|set)s?\b", "Kids' Clothing"),
   (r"\b(backpack|luggage|suitcase|duffel|tote bag|handbag|purse)s?\b", "Bags & Luggage"),
   (r"\b(belt|scarf|hat|cap|gloves|sunglasses|tie\b)", "Accessories"),
 ],
 "shoes": [
   (r"\b(work boot|safety toe|steel toe|composite toe)s?\b", "Work & Safety Boots"),
   (r"\b(running shoe|trainer|sneaker|athletic|cleat|basketball shoe)s?\b", "Athletic Shoes"),
   (r"\b(slipper|house shoe)s?\b", "Slippers & House Shoes"),
   (r"\b(kids|boys|girls|toddler|youth)s?\b.*\b(shoe|boot|sandal)s?\b", "Kids' Shoes"),
   (r"\b(women'?s|womens|ladies)s?\b.*\b(shoe|boot|sandal|heel|flat)s?\b", "Women's Shoes"),
   (r"\b(men'?s|mens)s?\b.*\b(shoe|boot|sandal|loafer|oxford)s?\b", "Men's Shoes"),
 ],
 "jewelry-watches": [
   (r"\b(watch|smartwatch|chronograph)s?\b", "Watches"),
   (r"\b(wallet|card holder|money clip|leather small)s?\b", "Wallets & Small Leather"),
   (r"\b(diamond|14k|18k|gold chain|solid gold|platinum)s?\b", "Fine Jewelry"),
   (r"\b(men'?s|mens)s?\b.*\b(ring|chain|bracelet|cufflink|necklace)s?\b", "Men's Jewelry"),
   (r"\b(necklace|earring|bracelet|ring|pendant|anklet|brooch)s?\b", "Women's Jewelry"),
 ],
 "baby": [
   (r"\b(stroller|pram|pushchair|travel system)s?\b", "Strollers"),
   (r"\b(car seat|booster seat|infant seat)s?\b", "Car Seats"),
   (r"\b(diaper|nappy|wipes|changing (pad|station|table))s?\b", "Diapering"),
   (r"\b(bottle|formula|high ?chair|bib|breast pump|sippy)s?\b", "Feeding"),
   (r"\b(crib|bassinet|nursery|swaddle|changing table|glider)s?\b", "Nursery"),
   (r"\b(baby monitor|monitor|safety gate|cabinet lock|outlet cover)s?\b", "Monitors & Safety"),
   (r"\b(carrier|bouncer|swing|playard|pack ?n ?play|walker|diaper bag)s?\b", "Baby Gear"),
 ],
 "toys": [
   (r"\b(lego|building set|brick set|magnetic tile|construction set)s?\b", "Building Sets"),
   (r"\b(doll|barbie|playset|dollhouse)s?\b", "Dolls & Playsets"),
   (r"\b(action figure|die ?cast|rc car|remote control car|hot wheels|truck toy)s?\b",
    "Action Figures & Vehicles"),
   (r"\b(board game|puzzle|card game|jigsaw)s?\b", "Board Games & Puzzles"),
   (r"\b(swing set|trampoline|sandbox|water table|ride-?on|scooter)s?\b", "Outdoor Play"),
   (r"\b(stem|science kit|robot kit|coding|microscope|telescope kit|educational)s?\b",
    "Learning & STEM"),
   (r"\b(preschool|toddler toy|infant toy|stacking|shape sorter)s?\b", "Preschool"),
 ],
 "sports": [
   (r"\b(dumbbell|kettlebell|weight bench|treadmill|elliptical|squat rack|home gym|resistance band)s?\b",
    "Home Gym"),
   (r"\b(bike|bicycle|cycling|helmet|bike rack)s?\b", "Cycling"),
   (r"\b(golf|driver|putter|golf ball|golf club)s?\b", "Golf"),
   (r"\b(football|basketball|baseball|soccer|hockey|lacrosse|volleyball)s?\b", "Team Sports"),
   (r"\b(kayak|paddle board|snorkel|swim|wetsuit|life vest|surfboard)s?\b", "Water Sports"),
   (r"\b(jersey|fan |team logo|memorabilia)s?\b", "Fan Shop"),
   (r"\b(yoga|pilates|foam roller|massage gun|recovery|stretch)s?\b", "Yoga & Recovery"),
 ],
 "food": [
   (r"\b(coffee|k-?cup|espresso|tea\b|tea bag)s?\b", "Coffee & Tea"),
   (r"\b(chips|crackers|popcorn|pretzel|jerky|snack|nuts|granola bar)s?\b", "Snacks"),
   (r"\b(soda|juice|water bottle pack|drink mix|energy drink|sparkling)s?\b", "Beverages"),
   (r"\b(cereal|oatmeal|pancake|syrup|breakfast)s?\b", "Breakfast"),
   (r"\b(candy|chocolate|gummy|lollipop|sweets)s?\b", "Candy"),
   (r"\b(bulk|case of|warehouse pack|\d+ ?pack\b)", "Bulk & Warehouse Packs"),
   (r"\b(pasta|rice|sauce|canned|flour|sugar|spice|oil\b|seasoning)s?\b", "Pantry"),
 ],
 "office-school": [
   (r"\b(printer|ink|toner|cartridge)s?\b", "Printers & Ink"),
   (r"\b(desk|office chair|filing cabinet|bookcase)s?\b", "Office Furniture"),
   (r"\b(backpack|notebook|binder|pencil|crayon|school supply|lunch box)s?\b", "School Supplies"),
   (r"\b(shipping|mailer|bubble wrap|packing tape|label|envelope)s?\b", "Shipping & Mailing"),
   (r"\b(pen\b|stapler|paper\b|folder|tape dispenser|calculator|whiteboard|sticky note)s?\b",
    "Office Supplies"),
 ],
 "crafts": [
   (r"\b(cricut|silhouette cameo|cutting machine|die cut)s?\b", "Cutting Machines"),
   (r"\b(sewing|fabric|quilting|thread|sewing machine)s?\b", "Sewing & Fabric"),
   (r"\b(yarn|knitting|crochet|needlework|embroidery)s?\b", "Yarn & Needlework"),
   (r"\b(scrapbook|sticker|cardstock|album|washi)s?\b", "Scrapbooking"),
   (r"\b(paint|brush set|canvas|marker|craft kit|glitter|bead|art set|drawing)s?\b", "Arts & Crafts"),
 ],
 "books": [
   (r"\b(cookbook|recipes|cooking book)s?\b", "Cookbooks"),
   (r"\b(bible|torah|judaica|siddur|haggadah|prayer book|religious)s?\b", "Religious & Judaica"),
   (r"\b(kids|children'?s|picture book|board book|young reader)s?\b", "Kids' Books"),
   (r"\b(novel|fiction|paperback \| contemporary|thriller|romance|mystery)s?\b", "Fiction"),
   (r"\b(history|biography|memoir|guide|handbook|nonfiction|constitution|textbook)s?\b",
    "Nonfiction"),
 ],
 "music": [
   (r"\b(guitar|piano|keyboard|drum|violin|ukulele|saxophone|trumpet|flute|instrument)s?\b",
    "Musical Instruments"),
   (r"\b(audio interface|studio monitor|condenser mic|microphone|mixer|recording)s?\b",
    "Studio & Recording"),
   (r"\b(vinyl|lp\b|record album|cd\b|box set)s?\b", "Vinyl & CDs"),
   (r"\b(dj |turntable|controller ddj|dj mixer)s?\b", "DJ Equipment"),
   (r"\b(sheet music|music stand|strings|reed|capo|metronome|instrument case)s?\b",
    "Sheet Music & Accessories"),
 ],
 "collectibles-art": [
   (r"\b(trading card|pokemon|topps|panini|booster|tcg)s?\b", "Trading Cards"),
   (r"\b(autograph|signed|memorabilia|game.?used)s?\b", "Sports Memorabilia"),
   (r"\b(coin|currency|bullion|silver round|banknote)s?\b", "Coins & Currency"),
   (r"\b(model kit|die ?cast|scale model|revell|model car)s?\b", "Models & Kits"),
   (r"\b(comic|funko|figure\b|statue|collectible figure)s?\b", "Comics & Figures"),
   (r"\b(wall art|print|poster|canvas art|framed)s?\b", "Wall Art & Prints"),
 ],
 "travel": [
   (r"\b(suitcase|luggage|spinner|carry.?on|checked bag)s?\b", "Luggage"),
   (r"\b(backpack|duffel|weekender)s?\b", "Backpacks & Duffels"),
   (r"\b(adapter|converter|power bank|travel router|noise cancel)s?\b", "Travel Tech"),
   (r"\b(packing cube|neck pillow|toiletry|luggage tag|travel bottle|tsa lock)s?\b",
    "Travel Accessories"),
 ],
 "power": [
   (r"\b(power station|portable power|solar generator)s?\b", "Power Stations"),
   (r"\b(solar panel|pv panel|foldable solar)s?\b", "Solar Panels"),
   (r"\b(home backup|whole home|transfer switch|standby generator)s?\b", "Home Backup"),
   (r"\b(power bank|portable charger|battery pack)s?\b", "Power Banks"),
 ],
 "business-industrial": [
   (r"\b(commercial sink|prep table|restaurant|food service|steam table|commercial kitchen)s?\b",
    "Restaurant & Food Service"),
   (r"\b(hand truck|dolly|pallet jack|cart\b|material handling)s?\b", "Material Handling"),
   (r"\b(safety|ppe|hard hat|hi-?vis|respirator|first aid)s?\b", "Safety & PPE"),
   (r"\b(label printer|shrink wrap|packaging|retail display|shopping bag|price gun)s?\b",
    "Retail & Packaging"),
   (r"\b(shelving|workbench|shop equipment|compressor|tool cabinet|storage rack)s?\b",
    "Shop Equipment"),
 ],
}

# ---------------------------------------------------------------------------
# Second pass, 9 Dec. The first pass left 290 picks unplaced. Reading those
# titles showed two different things, and they must not be confused:
#
#   1. Stock that simply needed a rule. Those rules are below.
#   2. Stock whose department has no shelf for it at all. Keurigs and
#      KitchenAids sitting in `appliances`, which has no small-appliance
#      shelf; tents in `sports`, where camping lives under `garden`; sheets
#      in `mattresses`, which has no Sheets shelf; OBD2 scanners in `auto`,
#      which has no tools shelf; unisex sandals in `shoes`, which splits by
#      gender and has no Sandals shelf.
#
# The second kind is a gap in the tree, not a missing rule, and inventing a
# rule for it would put the product on a shelf a shopper would not look on.
# Those stay unplaced on purpose. Fixing them means changing the tree or the
# product's department, which is MJ's call, not a regex's.
# ---------------------------------------------------------------------------

EXTRA = {
 "books": [
   (r"\b(wimpy kid|dr\.? seuss|seuss|wings of fire|no, david|asterix|flower fables|graphic novel)s?\b",
    "Kids' Books"),
   (r"\b(onyx storm|rebecca yarros|empyrean|fourth wing|iron flame|karamazov|little stranger"
    r"|little liar|off-?campus|game changers|novel|fiction)s?\b", "Fiction"),
 ],
 "toys": [
   (r"\b(rc |r/c |remote control|rock crawler|crawler|drift car|rc car|rc truck|off-?road"
    r"|action figure)s?\b", "Action Figures & Vehicles"),
 ],
 "health": [
   (r"\b(whey|protein powder|protein isolate|creatine|bcaa|pre-?workout|mass gainer)s?\b",
    "Vitamins & Supplements"),
 ],
 "business-industrial": [
   (r"\b(stainless steel table|breading table|dough mixer|cheese melter|salamander|broiler"
    r"|meat mixer|sausage mixer|work table|prep station|utility sink)s?\b",
    "Restaurant & Food Service"),
   (r"\b(thermal printer|label maker)s?\b", "Retail & Packaging"),
 ],
 "everyday": [
   (r"\b(trash can|trashcan|garbage can|waste bin|trash bin|step trash|garbage waste)s?\b",
    "Trash & Bags"),
   (r"\b(storage cabinet|storage drawer|toolbox|storage box|storage basket|utility tub"
    r"|wash basin|organizing|organizer)s?\b", "Storage & Organization"),
 ],
 "office-school": [
   (r"\b(marker|paint pen|copic|alcohol marker|brush pen)s?\b", "School Supplies"),
 ],
 "garden": [
   (r"\b(hose reel|garden hose|watering)s?\b", "Watering"),
   (r"\b(solar pathway|pathway light|solar light|landscape light)s?\b", "Outdoor Lighting"),
   (r"\b(planter|plant pot|garden trowel|garden statue|yard decoration|garden hand)s?\b",
    "Gardening"),
 ],
 "home": [
   (r"\b(area rug|rug\b|carpet)s?\b", "Home Décor & Lighting"),
   (r"\b(knife set|cookware|cutlery|dinnerware)s?\b", "Kitchen & Dining"),
 ],
 "tools": [
   (r"\b(saw blade|circular saw|concrete cutter|cut-?off saw|saw kit|\bsaw\b)s?\b", "Power Tools"),
   (r"\b(mechanics tool set|socket set|wrench set|tool set)s?\b", "Hand Tools"),
   (r"\b(combo kit|cordless|v20|18v|20v|brushless)s?\b", "Power Tools"),
 ],
 "beauty": [
   (r"\b(night cream|marine cream|pro-?collagen|cleansing water|makeup eraser|serum"
    r"|moisturizer|moisturiser)s?\b", "Skincare"),
   (r"\b(spa gift basket|self-?care|body wash|bath set)s?\b", "Bath & Body"),
 ],
 "jewelry-watches": [
   (r"\b(earring|hoop|stud)s?\b", "Women's Jewelry"),
 ],
 "baby": [
   (r"\b(car seat|snugride|snug ride|infant car)s?\b", "Car Seats"),
   (r"\b(sound machine|baby monitor)s?\b", "Monitors & Safety"),
   (r"\b(food maker|bottle|feeding)s?\b", "Feeding"),
 ],
 "food": [
   (r"\b(cookie|biscuit|turkish delight|yakgwa|snack|wafer)s?\b", "Snacks"),
 ],
 "sports": [
   (r"\b(dumbbell|barbell|kettlebell|weight bench|strength training|home gym|squat rack)s?\b",
    "Home Gym"),
 ],
 # Gender is stated in most of these titles. "unisex" is not a gender, so a
 # title carrying it is left alone rather than pushed onto one side.
 "fashion": [
   (r"^(?!.*\bunisex\b).*\bwomen'?s?\b", "Women's Clothing"),
   (r"^(?!.*\bunisex\b).*\bmen'?s?\b", "Men's Clothing"),
 ],
 "shoes": [
   (r"^(?!.*\bunisex\b).*\bwomen'?s?\b", "Women's Shoes"),
   (r"^(?!.*\bunisex\b).*\bmen'?s?\b", "Men's Shoes"),
 ],
}

for _dept, _rules in EXTRA.items():
    RULES.setdefault(_dept, []).extend(_rules)

# ---------------------------------------------------------------------------
# Third pass, 9 Dec late. Written against the 110 titles that still matched
# nothing, read one by one rather than guessed at.
# ---------------------------------------------------------------------------

EXTRA_3 = {
 "books": [
   (r"\b(cookbooks?|appetites|recipes?|bourdain)\b", "Cookbooks"),
   (r"\b(encyclopedia|comic club|dav pilkey|for children|ages \d)\b", "Kids' Books"),
   (r"\b(jane austen|dostoevsky|anne of green gables|dungeon crawler"
    r"|kings of sin|ana huang|box ?set|boxset|collection set)\b", "Fiction"),
 ],
 "shoes": [
   (r"\b(cleats?|football cleat|soccer cleat|running shoes?|trainers?"
    r"|basketball shoes?)\b", "Athletic Shoes"),
 ],
 "toys": [
   (r"\b(stunt cars?|flip car)\b", "Action Figures & Vehicles"),
 ],
 "collectibles-art": [
   (r"\b(wall decor|wall art|canvas print|inspirational art)\b", "Wall Art & Prints"),
   (r"\b(tokens?|coins?|currency|strike token)\b", "Coins & Currency"),
 ],
}

for _d, _r in EXTRA_3.items():
    RULES.setdefault(_d, []).extend(_r)

# ---------------------------------------------------------------------------
# Fourth pass, 10 Dec. Written against the 45 titles that still matched
# nothing, read one by one.
#
# What is NOT here matters as much as what is. These groups were read and
# deliberately left unplaced, because the tree has no shelf that is true:
#
#   * 10 OBD2 / bidirectional diagnostic scanners in `auto`. `auto` has
#     Car Accessories, Tires & Wheels, Car Care & Detailing, Oil & Fluids,
#     Batteries & Jump Starters, Parts, Motorcycle & Powersports. A scan
#     tool is none of those. It needs a Diagnostics & Tools shelf, which is
#     a tree change and MJ's call.
#   * 6 Birkenstock Arizona sandals in `shoes`, every title saying "unisex".
#     `shoes` has no Sandals shelf and unisex names no gender, so both ways
#     in are shut.
#   * 11 jackets, coats and windbreakers in `fashion` with no gender in the
#     title (North Face, Uniqlo, Niepce, two explicitly "Unisex"). The
#     gender rules above correctly decline these.
#   * 2 first-aid gels in `health`. No First Aid shelf exists.
#   * 2 Kindle e-readers filed under `books`. An e-reader is not a book.
#   * A pet grooming dryer in `pets` (no grooming shelf), hiking socks and
#     fur-lined clogs in `fashion`, an outdoor blanket and winter gloves in
#     `sports`, a portable water container in `everyday`. Each one sits
#     between two shelves with nothing in the title to decide it.
#
# Every one of those stays on its department page, where a shopper can still
# reach it. An empty shelf is honest; a product on the wrong shelf is not.
# ---------------------------------------------------------------------------

EXTRA_4 = {
 "shoes": [
   # Sneaker model lines. Named models, not a guess from "shoes".
   (r"\b(air force|air max|air jordan|dunk low|dunk high|new balance \d{3})\b",
    "Athletic Shoes"),
 ],
 "books": [
   # "4 Books Set", "Series 4 Books Set" -- the existing Fiction rule knows
   # "box set" and "collection set" but not this spelling.
   (r"\b(\d+ books? set|books? set by|series \d+ books?)\b", "Fiction"),
 ],
 "toys": [
   (r"\b(brain games?|puzzle cube|rubik)\b", "Board Games & Puzzles"),
 ],
 "auto": [
   # Kept in the car for an emergency. Not a diagnostic tool, which is the
   # group above that has nowhere to go.
   (r"\b(escape tool|window breaker|seat ?belt cutter)\b", "Car Accessories"),
 ],
}

for _d, _r in EXTRA_4.items():
    RULES.setdefault(_d, []).extend(_r)
