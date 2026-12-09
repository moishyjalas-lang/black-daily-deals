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
   (r"\b(refrigerator|fridge|freezer|ice maker|wine cooler)\b", "Refrigerators & Freezers"),
   (r"\b(washer|dryer|laundry centre|laundry center)\b", "Laundry"),
   (r"\bdishwasher\b", "Dishwashers"),
   (r"\b(range|oven|cooktop|stove|air fryer oven)\b", "Ranges & Ovens"),
   (r"\bmicrowave\b", "Microwaves"),
   (r"\b(vacuum|robot vac|steam mop|carpet clean|floor care)\b", "Vacuums & Floor Care"),
   (r"\b(air conditioner|dehumidifier|humidifier|space heater|air purifier|portable ac)\b",
    "Heating, Cooling & Air"),
 ],
 "mattresses": [
   (r"\b(mattress topper|topper|mattress protector|protector|encasement)\b", "Toppers & Protectors"),
   (r"\b(pillow)\b", "Pillows"),
   (r"\b(bed frame|platform bed|headboard|box spring|bed base|foundation)\b", "Bed Frames & Bases"),
   (r"\b(mattress)\b", "Mattresses"),
 ],
 "everyday": [
   (r"\b(paper towel|toilet paper|napkin|paper plate|plastic cup|cutlery|foil|cling|parchment)\b",
    "Paper & Plastic"),
   (r"\b(detergent|fabric softener|dryer sheet|stain remover|laundry)\b", "Laundry"),
   (r"\b(trash bag|garbage bag|bin liner|trash can)\b", "Trash & Bags"),
   (r"\b(batteries|battery|light bulb|led bulb|flashlight)\b", "Batteries & Bulbs"),
   (r"\b(storage bin|organizer|shelf liner|container set|tote)\b", "Storage & Organization"),
   (r"\b(air freshener|odor|deodorizer|candle|diffuser)\b", "Air Care"),
   (r"\b(cleaner|cleaning|disinfect|bleach|wipes|sponge|mop|broom)\b", "Cleaning Supplies"),
 ],
 "tools": [
   (r"\b(drill|impact driver|circular saw|miter saw|angle grinder|sander|nail gun|power tool|jigsaw|router)\b",
    "Power Tools"),
   (r"\b(tool box|tool chest|tool bag|tool storage|rolling cabinet)\b", "Tool Storage"),
   (r"\b(tape measure|level|laser measure|square|caliper|stud finder)\b", "Measuring & Layout"),
   (r"\b(safety glass|hard hat|work glove|respirator|ear muff|knee pad|coverall)\b",
    "Safety & Workwear"),
   (r"\b(glue|adhesive|epoxy|caulk|sealant|duct tape|tape\b)", "Glues, Tapes & Sealants"),
   (r"\b(screw|bolt|nail|anchor|hinge|bracket|fastener|washer set)\b", "Hardware"),
   (r"\b(wrench|screwdriver|plier|hammer|socket set|hand tool|utility knife|chisel)\b", "Hand Tools"),
 ],
 "seasonal": [
   (r"\b(grill|smoker|bbq|barbecue|griddle)\b", "Grills & Smokers"),
   (r"\b(patio set|patio furniture|outdoor sofa|adirondack|lounger|bistro set)\b", "Patio Furniture"),
   (r"\b(fire pit|patio heater|chiminea)\b", "Fire Pits & Heaters"),
   (r"\b(umbrella|canopy|gazebo|pergola|shade sail)\b", "Shade & Umbrellas"),
   (r"\b(pool|hot tub|spa|inflatable pool)\b", "Pools & Hot Tubs"),
   (r"\b(shed|deck box|outdoor storage)\b", "Sheds & Outdoor Storage"),
   (r"\b(christmas|xmas|holiday light|wreath|garland|nativity)\b", "Christmas"),
   (r"\b(halloween|pumpkin|costume)\b", "Halloween"),
   (r"\b(party|balloon|banner|confetti|tableware set)\b", "Party Supplies"),
 ],
 "fashion": [
   (r"\b(men'?s|mens)\b.*\b(shirt|jacket|coat|pant|jean|hoodie|sweater|suit|short)\b",
    "Men's Clothing"),
   (r"\b(coverall|workwear|hi-?vis|carhartt|work shirt|work pant)\b", "Men's Workwear"),
   (r"\b(women'?s|womens|ladies)\b.*\b(dress|blouse|skirt|top|jacket|coat|pant|jean|sweater)\b",
    "Women's Clothing"),
   (r"\b(kids|girls|boys|toddler|youth)\b.*\b(shirt|jacket|pant|dress|set)\b", "Kids' Clothing"),
   (r"\b(backpack|luggage|suitcase|duffel|tote bag|handbag|purse)\b", "Bags & Luggage"),
   (r"\b(belt|scarf|hat|cap|gloves|sunglasses|tie\b)", "Accessories"),
 ],
 "shoes": [
   (r"\b(work boot|safety toe|steel toe|composite toe)\b", "Work & Safety Boots"),
   (r"\b(running shoe|trainer|sneaker|athletic|cleat|basketball shoe)\b", "Athletic Shoes"),
   (r"\b(slipper|house shoe)\b", "Slippers & House Shoes"),
   (r"\b(kids|boys|girls|toddler|youth)\b.*\b(shoe|boot|sandal)\b", "Kids' Shoes"),
   (r"\b(women'?s|womens|ladies)\b.*\b(shoe|boot|sandal|heel|flat)\b", "Women's Shoes"),
   (r"\b(men'?s|mens)\b.*\b(shoe|boot|sandal|loafer|oxford)\b", "Men's Shoes"),
 ],
 "jewelry-watches": [
   (r"\b(watch|smartwatch|chronograph)\b", "Watches"),
   (r"\b(wallet|card holder|money clip|leather small)\b", "Wallets & Small Leather"),
   (r"\b(diamond|14k|18k|gold chain|solid gold|platinum)\b", "Fine Jewelry"),
   (r"\b(men'?s|mens)\b.*\b(ring|chain|bracelet|cufflink|necklace)\b", "Men's Jewelry"),
   (r"\b(necklace|earring|bracelet|ring|pendant|anklet|brooch)\b", "Women's Jewelry"),
 ],
 "baby": [
   (r"\b(stroller|pram|pushchair|travel system)\b", "Strollers"),
   (r"\b(car seat|booster seat|infant seat)\b", "Car Seats"),
   (r"\b(diaper|nappy|wipes|changing (pad|station|table))\b", "Diapering"),
   (r"\b(bottle|formula|high ?chair|bib|breast pump|sippy)\b", "Feeding"),
   (r"\b(crib|bassinet|nursery|swaddle|changing table|glider)\b", "Nursery"),
   (r"\b(baby monitor|monitor|safety gate|cabinet lock|outlet cover)\b", "Monitors & Safety"),
   (r"\b(carrier|bouncer|swing|playard|pack ?n ?play|walker|diaper bag)\b", "Baby Gear"),
 ],
 "toys": [
   (r"\b(lego|building set|brick set|magnetic tile|construction set)\b", "Building Sets"),
   (r"\b(doll|barbie|playset|dollhouse)\b", "Dolls & Playsets"),
   (r"\b(action figure|die ?cast|rc car|remote control car|hot wheels|truck toy)\b",
    "Action Figures & Vehicles"),
   (r"\b(board game|puzzle|card game|jigsaw)\b", "Board Games & Puzzles"),
   (r"\b(swing set|trampoline|sandbox|water table|ride-?on|scooter)\b", "Outdoor Play"),
   (r"\b(stem|science kit|robot kit|coding|microscope|telescope kit|educational)\b",
    "Learning & STEM"),
   (r"\b(preschool|toddler toy|infant toy|stacking|shape sorter)\b", "Preschool"),
 ],
 "sports": [
   (r"\b(dumbbell|kettlebell|weight bench|treadmill|elliptical|squat rack|home gym|resistance band)\b",
    "Home Gym"),
   (r"\b(bike|bicycle|cycling|helmet|bike rack)\b", "Cycling"),
   (r"\b(golf|driver|putter|golf ball|golf club)\b", "Golf"),
   (r"\b(football|basketball|baseball|soccer|hockey|lacrosse|volleyball)\b", "Team Sports"),
   (r"\b(kayak|paddle board|snorkel|swim|wetsuit|life vest|surfboard)\b", "Water Sports"),
   (r"\b(jersey|fan |team logo|memorabilia)\b", "Fan Shop"),
   (r"\b(yoga|pilates|foam roller|massage gun|recovery|stretch)\b", "Yoga & Recovery"),
 ],
 "food": [
   (r"\b(coffee|k-?cup|espresso|tea\b|tea bag)\b", "Coffee & Tea"),
   (r"\b(chips|crackers|popcorn|pretzel|jerky|snack|nuts|granola bar)\b", "Snacks"),
   (r"\b(soda|juice|water bottle pack|drink mix|energy drink|sparkling)\b", "Beverages"),
   (r"\b(cereal|oatmeal|pancake|syrup|breakfast)\b", "Breakfast"),
   (r"\b(candy|chocolate|gummy|lollipop|sweets)\b", "Candy"),
   (r"\b(bulk|case of|warehouse pack|\d+ ?pack\b)", "Bulk & Warehouse Packs"),
   (r"\b(pasta|rice|sauce|canned|flour|sugar|spice|oil\b|seasoning)\b", "Pantry"),
 ],
 "office-school": [
   (r"\b(printer|ink|toner|cartridge)\b", "Printers & Ink"),
   (r"\b(desk|office chair|filing cabinet|bookcase)\b", "Office Furniture"),
   (r"\b(backpack|notebook|binder|pencil|crayon|school supply|lunch box)\b", "School Supplies"),
   (r"\b(shipping|mailer|bubble wrap|packing tape|label|envelope)\b", "Shipping & Mailing"),
   (r"\b(pen\b|stapler|paper\b|folder|tape dispenser|calculator|whiteboard|sticky note)\b",
    "Office Supplies"),
 ],
 "crafts": [
   (r"\b(cricut|silhouette cameo|cutting machine|die cut)\b", "Cutting Machines"),
   (r"\b(sewing|fabric|quilting|thread|sewing machine)\b", "Sewing & Fabric"),
   (r"\b(yarn|knitting|crochet|needlework|embroidery)\b", "Yarn & Needlework"),
   (r"\b(scrapbook|sticker|cardstock|album|washi)\b", "Scrapbooking"),
   (r"\b(paint|brush set|canvas|marker|craft kit|glitter|bead|art set|drawing)\b", "Arts & Crafts"),
 ],
 "books": [
   (r"\b(cookbook|recipes|cooking book)\b", "Cookbooks"),
   (r"\b(bible|torah|judaica|siddur|haggadah|prayer book|religious)\b", "Religious & Judaica"),
   (r"\b(kids|children'?s|picture book|board book|young reader)\b", "Kids' Books"),
   (r"\b(novel|fiction|paperback \| contemporary|thriller|romance|mystery)\b", "Fiction"),
   (r"\b(history|biography|memoir|guide|handbook|nonfiction|constitution|textbook)\b",
    "Nonfiction"),
 ],
 "music": [
   (r"\b(guitar|piano|keyboard|drum|violin|ukulele|saxophone|trumpet|flute|instrument)\b",
    "Musical Instruments"),
   (r"\b(audio interface|studio monitor|condenser mic|microphone|mixer|recording)\b",
    "Studio & Recording"),
   (r"\b(vinyl|lp\b|record album|cd\b|box set)\b", "Vinyl & CDs"),
   (r"\b(dj |turntable|controller ddj|dj mixer)\b", "DJ Equipment"),
   (r"\b(sheet music|music stand|strings|reed|capo|metronome|instrument case)\b",
    "Sheet Music & Accessories"),
 ],
 "collectibles-art": [
   (r"\b(trading card|pokemon|topps|panini|booster|tcg)\b", "Trading Cards"),
   (r"\b(autograph|signed|memorabilia|game.?used)\b", "Sports Memorabilia"),
   (r"\b(coin|currency|bullion|silver round|banknote)\b", "Coins & Currency"),
   (r"\b(model kit|die ?cast|scale model|revell|model car)\b", "Models & Kits"),
   (r"\b(comic|funko|figure\b|statue|collectible figure)\b", "Comics & Figures"),
   (r"\b(wall art|print|poster|canvas art|framed)\b", "Wall Art & Prints"),
 ],
 "travel": [
   (r"\b(suitcase|luggage|spinner|carry.?on|checked bag)\b", "Luggage"),
   (r"\b(backpack|duffel|weekender)\b", "Backpacks & Duffels"),
   (r"\b(adapter|converter|power bank|travel router|noise cancel)\b", "Travel Tech"),
   (r"\b(packing cube|neck pillow|toiletry|luggage tag|travel bottle|tsa lock)\b",
    "Travel Accessories"),
 ],
 "power": [
   (r"\b(power station|portable power|solar generator)\b", "Power Stations"),
   (r"\b(solar panel|pv panel|foldable solar)\b", "Solar Panels"),
   (r"\b(home backup|whole home|transfer switch|standby generator)\b", "Home Backup"),
   (r"\b(power bank|portable charger|battery pack)\b", "Power Banks"),
 ],
 "business-industrial": [
   (r"\b(commercial sink|prep table|restaurant|food service|steam table|commercial kitchen)\b",
    "Restaurant & Food Service"),
   (r"\b(hand truck|dolly|pallet jack|cart\b|material handling)\b", "Material Handling"),
   (r"\b(safety|ppe|hard hat|hi-?vis|respirator|first aid)\b", "Safety & PPE"),
   (r"\b(label printer|shrink wrap|packaging|retail display|shopping bag|price gun)\b",
    "Retail & Packaging"),
   (r"\b(shelving|workbench|shop equipment|compressor|tool cabinet|storage rack)\b",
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
   (r"\b(wimpy kid|dr\.? seuss|seuss|wings of fire|no, david|asterix|flower fables|graphic novel)\b",
    "Kids' Books"),
   (r"\b(onyx storm|rebecca yarros|empyrean|fourth wing|iron flame|karamazov|little stranger"
    r"|little liar|off-?campus|game changers|novel|fiction)\b", "Fiction"),
 ],
 "toys": [
   (r"\b(rc |r/c |remote control|rock crawler|crawler|drift car|rc car|rc truck|off-?road"
    r"|action figure)\b", "Action Figures & Vehicles"),
 ],
 "health": [
   (r"\b(whey|protein powder|protein isolate|creatine|bcaa|pre-?workout|mass gainer)\b",
    "Vitamins & Supplements"),
 ],
 "business-industrial": [
   (r"\b(stainless steel table|breading table|dough mixer|cheese melter|salamander|broiler"
    r"|meat mixer|sausage mixer|work table|prep station|utility sink)\b",
    "Restaurant & Food Service"),
   (r"\b(thermal printer|label maker)\b", "Retail & Packaging"),
 ],
 "everyday": [
   (r"\b(trash can|trashcan|garbage can|waste bin|trash bin|step trash|garbage waste)\b",
    "Trash & Bags"),
   (r"\b(storage cabinet|storage drawer|toolbox|storage box|storage basket|utility tub"
    r"|wash basin|organizing|organizer)\b", "Storage & Organization"),
 ],
 "office-school": [
   (r"\b(marker|paint pen|copic|alcohol marker|brush pen)\b", "School Supplies"),
 ],
 "garden": [
   (r"\b(hose reel|garden hose|watering)\b", "Watering"),
   (r"\b(solar pathway|pathway light|solar light|landscape light)\b", "Outdoor Lighting"),
   (r"\b(planter|plant pot|garden trowel|garden statue|yard decoration|garden hand)\b",
    "Gardening"),
 ],
 "home": [
   (r"\b(area rug|rug\b|carpet)\b", "Home Décor & Lighting"),
   (r"\b(knife set|cookware|cutlery|dinnerware)\b", "Kitchen & Dining"),
 ],
 "tools": [
   (r"\b(saw blade|circular saw|concrete cutter|cut-?off saw|saw kit|\bsaw\b)\b", "Power Tools"),
   (r"\b(mechanics tool set|socket set|wrench set|tool set)\b", "Hand Tools"),
   (r"\b(combo kit|cordless|v20|18v|20v|brushless)\b", "Power Tools"),
 ],
 "beauty": [
   (r"\b(night cream|marine cream|pro-?collagen|cleansing water|makeup eraser|serum"
    r"|moisturizer|moisturiser)\b", "Skincare"),
   (r"\b(spa gift basket|self-?care|body wash|bath set)\b", "Bath & Body"),
 ],
 "jewelry-watches": [
   (r"\b(earring|hoop|stud)\b", "Women's Jewelry"),
 ],
 "baby": [
   (r"\b(car seat|snugride|snug ride|infant car)\b", "Car Seats"),
   (r"\b(sound machine|baby monitor)\b", "Monitors & Safety"),
   (r"\b(food maker|bottle|feeding)\b", "Feeding"),
 ],
 "food": [
   (r"\b(cookie|biscuit|turkish delight|yakgwa|snack|wafer)\b", "Snacks"),
 ],
 "sports": [
   (r"\b(dumbbell|barbell|kettlebell|weight bench|strength training|home gym|squat rack)\b",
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
