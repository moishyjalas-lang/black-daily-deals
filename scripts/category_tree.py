#!/usr/bin/env python3
"""The master category tree: departments, subcategories, product types.

WHY THIS FILE EXISTS

Until now a product's department came from whichever importer happened to
place it, and the subcategory vocabulary lived in whichever file needed it.
Adding a store meant touching code. This file is the one place that says what
shelves the shop has, so adding a store means adding rows to the mapping table
next door and nothing else.

THE RULES IT KEEPS

1. IDs are permanent. A node's `id` never changes and is never reused, so a
   label can be rewritten freely and no saved link dies. The id is derived
   from the slug at birth and then frozen -- renaming a department changes its
   NAME, never its id or its slug.

2. Nothing moves. Every department and subcategory that holds a product today
   is in this tree under exactly the name it already has. check-category-tree.py
   fails the gate if the live catalogue contains a pair this tree does not,
   which is what stops a tidy-up from quietly emptying a page.

3. Flags are not shelves. Sale, clearance, rollback, open-box, refurbished are
   states a product is in, not places it lives. Gender, age, size and brand are
   attributes. None of them are departments, because a product in two sales is
   still one product in one place.

4. Unmatched goes to the holding bin, never to a default department. See
   HOLDING below. A default department dressed up as an answer is the bug this
   whole file exists to prevent -- it is what put 36,000 perfumes in reach of
   rules written for power stations.

HOW IT GREW

The 30 departments here are the ones the site already runs on. The research of
8 Dec proposed 31 of its own; where its department already existed under
another name (its "Household Essentials" is our `everyday`, its "Grocery" is
our `food`) the existing slug won, because the alternative was moving live
products to satisfy a document. Where it named something we genuinely did not
have -- men's grooming, outdoors, home improvement -- it is new here.

Its subcategory and product-type lists are the real gain, and they are used
throughout: they are what the scrolling row on a department page shows, and
what the filters will read.
"""
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "category-tree.json"

# Products that match no mapping row land here. It is a real node so that
# nothing has to invent a department, and it is never shown to a shopper.
HOLDING = {
    "id": "d-holding",
    "slug": "holding",
    "name": "Holding: needs mapping",
    "hidden": True,
    "subcategories": [],
}

# Not departments. Written down so the next person does not add them as one.
FLAGS = ["sale", "clearance", "rollback", "open-box", "refurbished",
         "outlet", "member-deal", "flash-deal", "resold"]
ATTRIBUTES = ["gender", "age", "size", "brand", "color", "condition"]


def D(slug, name, subs):
    """A department. `subs` is a list of (subcategory name, [product types])."""
    return {
        "id": "d-" + slug,
        "slug": slug,
        "name": name,
        "subcategories": [
            {
                "id": "s-%s-%s" % (slug, _slug(sub)),
                "slug": _slug(sub),
                "name": sub,
                "types": types,
            }
            for sub, types in subs
        ],
    }


def _slug(name):
    s = name.lower().replace("&", "and")
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s


# ---------------------------------------------------------------------------
# The tree.
#
# A subcategory marked with a trailing comment "live" holds products today and
# must keep its exact name. The rest are shelves waiting for stock, which is
# the point: a store we get approved for next month already has somewhere to go.
# ---------------------------------------------------------------------------
TREE = [
    D("electronics", "Electronics", [
        ("Audio", ["headphones", "earbuds", "bluetooth speakers", "soundbars"]),           # live
        ("Cameras", ["mirrorless", "action cameras", "drones", "lenses",
                "camera lens"]),                 # live
        ("Smart Home", ["video doorbells", "security cameras", "smart plugs", "mesh wifi"]),  # live
        ("Displays & Printing", ["projectors", "monitors", "printers", "ink"]),            # live
        ("Storage & Networking", ["external drives", "routers", "memory cards",
                "external hard drive"]),          # live
        ("Power & Solar", ["power stations", "solar panels", "power banks", "chargers"]),  # live
        ("TVs & Home Theater", ["tvs", "streaming devices", "av receivers"]),
        ("Phones & Wearables", ["unlocked phones", "cases", "smartwatches", "trackers"]),
        ("Car Electronics", ["dash cams", "car stereos", "gps"]),
        ("Electric Rides", ["e-bikes", "scooters", "hoverboards"]),
        # Arrived from a feed refresh on 9 Dec. Added with the live name
        # exactly as the catalogue spells it: renaming the live subcategory to
        # match a tidier tree would move real products off the page they are
        # on today, which is the failure check-category-tree.py exists to stop.
        ("Computer Accessories", ["keyboards", "mice", "webcams", "docking stations",
                                  "laptop stands", "usb hubs"]),
        # Arrived from a feed refresh between 16 and 18 Dec 2026: 15 live
        # products, all Torras phone cases and stands. The tree already has a
        # tidier "Phones & Wearables", but the catalogue spells this one
        # "Phones", and the live spelling is the one that must be listed --
        # renaming it here would move those 15 products off the page they are
        # on today. Same rule as "Computer Accessories" above.
        # Arrived from a feed refresh on 19 Dec: one Tech For Less product, a
        # Targus 140W USB-C laptop power bank, filed under the live spelling
        # "Computers". The tree already has "Computer Accessories" and a whole
        # `computers` department, but the live spelling is the one that must be
        # listed -- renaming it here would move that product off the page it is
        # on today. Same rule as "Phones" below.
        ("Computers", ["laptop power banks", "laptop chargers", "docking stations",
                       "laptop accessories"]),
        ("Phones", ["phone cases", "magsafe cases", "phone stands",
                    "screen protectors", "unlocked phones"]),
        # Arrived from a feed refresh on 20 Dec: one Torras product, a GlassGo
        # screen protector for the iPad Mini 6/7, filed under the live spelling
        # "Tablets & Readers". Added with that exact spelling for the same
        # reason as "Phones" and "Computers" above -- renaming it to something
        # tidier would move the product off the page it is on today.
        ("Tablets & Readers", ["tablet screen protectors", "tablet cases",
                               "e-readers", "tablet stands"]),
    ]),
    D("computers", "Computers", [
        ("Laptops & Desktops", ["laptops", "chromebooks", "desktops", "all-in-ones"]),     # live
        ("Parts & Upgrades", ["graphics cards", "processors", "memory", "ssds", "cases"]), # live
        ("Peripherals & Accessories", ["keyboards", "mice", "webcams", "docks"]),          # live
        ("Networking & Server", ["routers", "switches", "nas"]),                           # live
        ("Storage & Memory", ["ssds", "hard drives", "usb drives"]),                       # live
        ("Security & Privacy", ["antivirus", "password managers", "vpn"]),                 # live
        ("Photo, Video & Audio", ["editing software", "capture cards", "microphones"]),    # live
        ("PC Tune-Up & Repair", ["utilities", "recovery tools"]),                          # live
        ("Backup & File Management", ["backup software", "cloud storage"]),                # live
        ("Office & PDF", ["office suites", "pdf editors"]),                                # live
        ("Design & Creative", ["photo editors", "3d tools"]),                              # live
        ("Tablets & E-readers", ["tablets", "e-readers", "styluses"]),
    ]),
    D("videogames", "Video Games", [
        ("Games", ["console games", "pc games"]),                                          # live
        ("Consoles", ["home consoles", "handhelds", "vr headsets"]),
        ("Controllers & Accessories", ["controllers", "charging docks", "headsets"]),
        ("PC Gaming Gear", ["gaming mice", "gaming keyboards", "gaming headsets"]),
        ("Gaming Chairs & Desks", ["gaming chairs", "desks"]),
    ]),
    D("appliances", "Appliances", [
        ("Refrigerators & Freezers", ["fridges", "chest freezers", "wine fridges"]),
        ("Laundry", ["washers", "dryers", "washer dryer sets"]),
        ("Dishwashers", ["built-in dishwashers", "portable dishwashers"]),
        ("Ranges & Ovens", ["ranges", "wall ovens", "cooktops"]),
        ("Microwaves", ["countertop microwaves", "over-range microwaves"]),
        ("Vacuums & Floor Care", ["robot vacuums", "stick vacuums", "carpet cleaners"]),
        ("Heating, Cooling & Air", ["air conditioners", "fans", "heaters",
                                    "air purifiers", "dehumidifiers"]),
    ]),
    D("home", "Home", [
        ("Home Safety", ["smoke detectors", "carbon monoxide detectors",
                         "home safes", "fire extinguishers"]),
        ("Water Filters", ["under-sink systems", "countertop systems",
                           "whole-house systems", "replacement filters"]),                 # live
        ("Bedding & Bath", ["sheet sets", "comforters", "towels", "bath mats"]),           # live
        ("Home Décor & Lighting", ["lamps", "rugs", "wall art", "mirrors", "curtains",
                "vase"]),   # live
        ("Furniture", ["sofas", "beds", "dining tables", "desks", "tv stands"]),           # live
        ("Cleaning & Organization", ["storage bins", "shelving", "closet systems",
                "dish soap"]),       # live
        ("Kitchen & Dining", ["cookware", "knives", "dinnerware", "food storage",
                "dutch oven", "saucepan", "chef knife", "wine glasses"]),        # live
        ("Home Improvement", ["faucets", "paint", "flooring", "door hardware"]),           # live
        ("Small Kitchen Appliances", ["air fryers", "blenders", "coffee makers",
                                      "espresso machines", "toasters", "mixers",
                "electric kettle", "hand mixer", "food processor"]),
        ("Candles & Home Fragrance", ["candles", "diffusers", "room sprays"]),
    ]),
    D("mattresses", "Mattresses", [
        ("Mattresses", ["memory foam", "hybrid", "innerspring"]),
        ("Toppers & Protectors", ["mattress toppers", "protectors"]),
        ("Pillows", ["memory foam pillows", "down pillows", "cooling pillows"]),
        ("Bed Frames & Bases", ["bed frames", "adjustable bases", "headboards"]),
    ]),
    D("everyday", "Household Essentials", [
        ("Paper & Plastic", ["toilet paper", "paper towels", "disposable plates"]),
        ("Laundry", ["detergent", "pods", "fabric softener", "dryer sheets"]),
        ("Cleaning Supplies", ["all-purpose sprays", "wipes", "mops", "sponges"]),
        ("Trash & Bags", ["trash bags", "kitchen bins", "food storage bags"]),
        ("Batteries & Bulbs", ["aa batteries", "aaa batteries", "led bulbs"]),
        ("Storage & Organization", ["storage bins", "garage shelving", "closet organizers"]),
        ("Air Care", ["air fresheners", "hvac filters"]),
    ]),
    D("tools", "Tools & Hardware", [
        ("Power Tools", ["drills", "impact drivers", "circular saws",
                         "combo kits", "tool batteries"]),
        ("Hand Tools", ["wrenches", "socket sets", "hammers", "screwdrivers", "pliers"]),
        ("Tool Storage", ["tool chests", "tool bags", "workbenches"]),
        ("Hardware", ["fasteners", "hooks", "locks", "hinges"]),
        ("Measuring & Layout", ["tape measures", "levels", "laser levels", "stud finders"]),
        ("Safety & Workwear", ["work gloves", "safety glasses", "work boots", "hi-vis"]),
        ("Glues, Tapes & Sealants", ["adhesives", "caulk", "duct tape"]),
    ]),
    D("home-improvement", "Home Improvement", [
        ("Bath & Plumbing", ["faucets", "toilets", "vanities", "water heaters", "showerheads"]),
        ("Kitchen Remodel", ["sinks", "cabinet hardware", "countertops"]),
        ("Electrical", ["outlets", "switches", "extension cords", "generators"]),
        ("Paint & Supplies", ["paint", "primer", "brushes", "rollers", "drop cloths"]),
        ("Flooring", ["vinyl plank", "laminate", "tile", "underlayment"]),
        ("Doors & Windows", ["door hardware", "weatherstripping", "blinds"]),
        ("Heating & Cooling", ["thermostats", "mini-splits", "hvac filters"]),
        ("Building Materials", ["lumber", "drywall", "roofing"]),
    ]),
    D("garden", "Lawn & Garden", [
        ("Grills & Outdoor Cooking", ["gas grills", "charcoal grills", "smokers",
                                    "pizza ovens", "grill accessories"]),
        ("Gardening", ["seeds", "soil", "planters", "fertilizer", "garden tools"]),        # live
        # Flowers Fast sends 134 bouquets, centerpieces and floral gift
        # baskets. None of them is gardening -- a shopper buying a bouquet is
        # not buying seeds -- and the rest of this department is equipment.
        # They sat in no shelf at all rather than being filed somewhere wrong.
        ("Flowers & Plants", ["bouquets", "centerpieces", "floral gifts", "house plants"]),
        ("Camping & Outdoor", ["tents", "sleeping bags", "camp stoves", "coolers"]),       # live
        ("Outdoor Lighting", ["string lights", "solar lights", "path lights"]),            # live
        ("Mowers", ["push mowers", "riding mowers", "robot mowers"]),
        ("Trimmers & Blowers", ["string trimmers", "leaf blowers", "chainsaws"]),
        ("Watering", ["hoses", "sprinklers", "hose reels", "nozzles"]),
        ("Pest & Weed Control", ["weed killer", "insect spray", "traps"]),
        ("Snow Removal", ["snow blowers", "snow shovels", "ice melt"]),
        ("Pressure Washers & Generators", ["pressure washers", "portable generators"]),
        # Arrived live 9 Dec on a product from the refresh, and the gate caught
        # it the same hour. Added with the exact live name rather than renamed
        # to seasonal's "Shade & Umbrellas": renaming would move the product
        # off the page it is on today.
        ("Shade & Décor", ["shade sails", "garden décor", "statues", "wind chimes"]),
    ]),
    D("seasonal", "Patio, Grills & Seasonal", [
        ("Grills & Smokers", ["gas grills", "charcoal grills", "pellet grills", "griddles"]),
        ("Patio Furniture", ["patio sets", "outdoor chairs", "loungers"]),
        ("Fire Pits & Heaters", ["fire pits", "patio heaters"]),
        ("Shade & Umbrellas", ["patio umbrellas", "gazebos", "canopies"]),
        ("Pools & Hot Tubs", ["above-ground pools", "hot tubs", "pool chemicals"]),
        ("Sheds & Outdoor Storage", ["sheds", "deck boxes"]),
        ("Christmas", ["artificial trees", "string lights", "ornaments"]),
        ("Halloween", ["costumes", "outdoor decor"]),
        ("Party Supplies", ["balloons", "tableware", "gift wrap"]),
    ]),
    D("auto", "Auto & Garage", [
        ("Car Accessories", ["floor mats", "seat covers", "phone mounts",
                             "roof racks", "car covers"]),                                 # live
        ("Tires & Wheels", ["all-season tires", "winter tires", "wheels"]),
        ("Car Care & Detailing", ["wash soap", "wax", "car vacuums", "microfiber cloths"]),
        ("Oil & Fluids", ["motor oil", "coolant", "wiper fluid"]),
        ("Batteries & Jump Starters", ["car batteries", "jump packs", "battery chargers"]),
        ("Parts", ["brake pads", "air filters", "wiper blades", "bulbs"]),
        ("Motorcycle & Powersports", ["helmets", "riding gear", "atv parts"]),
    ]),
    D("fashion", "Clothing & Shoes", [
        ("Men's Clothing", ["t-shirts", "polos", "jeans", "chinos", "hoodies",
                            "jackets", "suits", "socks", "underwear"]),
        ("Men's Workwear", ["work pants", "work jackets", "flannel shirts"]),
        ("Women's Clothing", ["tops", "dresses", "jeans", "leggings",
                              "coats", "sleepwear", "swimwear"]),
        ("Kids' Clothing", ["baby bodysuits", "toddler sets", "boys tops",
                            "girls dresses", "school uniforms"]),
        ("Bags & Luggage", ["backpacks", "carry-on luggage", "checked luggage", "totes"]),
        ("Accessories", ["belts", "hats", "scarves", "gloves", "sunglasses"]),
    ]),
    D("shoes", "Shoes", [
        ("Men's Shoes", ["sneakers", "boots", "dress shoes", "sandals"]),
        ("Women's Shoes", ["sneakers", "boots", "heels", "sandals", "flats"]),
        ("Kids' Shoes", ["kids sneakers", "kids boots"]),
        ("Work & Safety Boots", ["steel toe boots", "waterproof work boots"]),
        ("Athletic Shoes", ["running shoes", "trail shoes", "training shoes"]),
        ("Slippers & House Shoes", ["slippers"]),
    ]),
    D("jewelry-watches", "Jewelry & Watches", [
        ("Watches", ["men's watches", "women's watches", "watch bands"]),
        ("Men's Jewelry", ["chains", "signet rings", "cufflinks"]),
        ("Women's Jewelry", ["necklaces", "earrings", "bracelets", "rings"]),
        ("Fine Jewelry", ["gold", "diamond", "gemstone"]),
        ("Wallets & Small Leather", ["wallets", "card holders", "keychains"]),
    ]),
    D("mens-grooming", "Men's Grooming", [
        ("Shavers & Trimmers", ["electric shavers", "beard trimmers", "hair clippers"]),
        ("Razors & Shaving", ["razors", "blades", "shave cream", "aftershave"]),
        ("Beard Care", ["beard oil", "beard balm", "beard combs"]),
        ("Men's Skincare", ["face wash", "moisturizer", "sunscreen"]),
        ("Men's Hair Care", ["shampoo", "pomade", "styling clay"]),
        ("Cologne", ["eau de toilette", "eau de parfum", "gift sets"]),
        ("Body & Deodorant", ["body wash", "deodorant", "antiperspirant"]),
    ]),
    D("beauty", "Beauty", [
        ("Fragrance", ["eau de parfum", "eau de toilette", "gift sets"]),                  # live
        ("Hair Care", ["shampoo", "conditioner", "treatments", "styling"]),                # live
        ("Skincare", ["cleansers", "serums", "moisturizers", "sunscreen"]),                # live
        ("Bath & Body", ["body lotion", "body wash", "scrubs", "candles"]),                # live
        ("Makeup", ["foundation", "lipstick", "eyeshadow", "mascara"]),
        ("Hair Tools", ["hair dryers", "straighteners", "curling irons"]),
        ("Nails", ["nail polish", "nail tools"]),
    ]),
    D("health", "Health & Wellness", [
        ("Vitamins & Supplements", ["multivitamins", "protein powder",
                                    "fish oil", "probiotics"]),                            # live
        ("Knee", ["knee braces", "knee sleeves", "knee straps"]),                          # live
        ("Back", ["back braces", "lumbar supports", "posture correctors"]),                # live
        ("Ankle & Foot", ["ankle braces", "insoles", "compression socks"]),                # live
        ("Hand & Wrist", ["wrist braces", "thumb supports"]),                              # live
        ("Elbow & Arm", ["elbow braces", "arm sleeves"]),                                  # live
        ("Shoulder & Neck", ["shoulder braces", "neck supports"]),                         # live
        ("Compression", ["compression sleeves", "compression socks"]),                     # live
        ("Daily Living Aids", ["grab bars", "shower chairs", "reachers"]),                 # live
        ("Baby & Nursing", ["nursing supports", "maternity belts"]),                       # live
        ("Aromatherapy & Body Oils", ["essential oils", "diffusers", "massage oils"]),     # live
        # Added 9 Dec 2026 because a live BraceAbility product (a jade facial
        # roller / gua sha tool) already sits in this subcategory and the gate
        # refused the push until the tree covered it. Name copied exactly from
        # the live data -- renaming the live one instead would move a real
        # product off the page it is on today.
        ("Fitness & Recovery", ["massage tools", "gua sha", "foam rollers",
                                "recovery"]),                                              # live
        ("Oral Care", ["electric toothbrushes", "water flossers", "whitening"]),
        ("Health Monitors", ["blood pressure monitors", "thermometers", "scales"]),
        ("Massage & Recovery", ["massage guns", "heating pads", "foam rollers"]),
    ]),
    D("baby", "Baby", [
        ("Strollers", ["travel systems", "jogging strollers", "umbrella strollers"]),
        ("Car Seats", ["infant seats", "convertible seats", "boosters"]),
        ("Diapering", ["diapers", "wipes", "changing pads", "diaper bags"]),
        ("Feeding", ["bottles", "high chairs", "breast pumps", "formula"]),
        ("Nursery", ["cribs", "gliders", "dressers", "crib mattresses",
                "crib mattress", "changing table", "nursing pillow", "glider chair"]),
        ("Baby Gear", ["carriers", "swings", "play yards", "bouncers",
                "baby bathtub", "activity gym", "play mat"]),
        ("Monitors & Safety", ["baby monitors", "safety gates", "outlet covers"]),
    ]),
    D("toys", "Toys & Games", [
        ("Arts & Crafts for Kids", ["kids craft kits", "colouring sets",
                                    "play dough", "kids painting sets"]),
        ("Building Sets", ["brick sets", "magnetic tiles", "marble runs"]),
        ("Dolls & Playsets", ["dolls", "dollhouses", "figure playsets"]),
        ("Action Figures & Vehicles", ["action figures", "rc cars", "die-cast"]),
        ("Board Games & Puzzles", ["family games", "card games", "jigsaw puzzles"]),
        ("Outdoor Play", ["ride-ons", "trampolines", "swing sets", "balance bikes"]),
        ("Learning & STEM", ["science kits", "coding toys", "microscopes"]),
        ("Preschool", ["stacking toys", "push toys", "shape sorters"]),
    ]),
    D("sports", "Sports & Fitness", [
        ("Running", ["running shoes", "running watches", "hydration vests",
                     "compression socks"]),
        ("Racket Sports", ["tennis rackets", "pickleball paddles",
                           "badminton sets", "table tennis"]),
        ("Home Gym", ["dumbbells", "kettlebells", "benches", "squat racks",
                      "treadmills", "exercise bikes"]),
        ("Cycling", ["bikes", "helmets", "bike locks", "lights"]),
        ("Golf", ["golf clubs", "golf balls", "rangefinders", "golf bags"]),
        ("Team Sports", ["basketballs", "footballs", "baseball gloves", "soccer balls"]),
        ("Water Sports", ["kayaks", "paddleboards", "life vests"]),
        ("Fan Shop", ["team jerseys", "team caps"]),
        ("Yoga & Recovery", ["yoga mats", "foam rollers", "resistance bands"]),
    ]),
    D("outdoors", "Outdoors", [
        ("Camping & Hiking", ["tents", "sleeping bags", "backpacks", "camp stoves"]),
        ("Fishing", ["rods", "reels", "tackle boxes", "lures"]),
        ("Hunting Gear", ["trail cameras", "blinds", "camo clothing"]),
        ("Coolers & Drinkware", ["hard coolers", "soft coolers", "tumblers", "water jugs"]),
        ("Knives & Multi-tools", ["pocket knives", "multi-tools", "fixed blades"]),
        ("Optics & Lights", ["binoculars", "headlamps", "flashlights", "lanterns"]),
        ("Outdoor Clothing & Boots", ["hiking boots", "rain jackets", "base layers"]),
    ]),
    D("pets", "Pet Supplies", [
        ("Travel & Carriers", ["pet carriers", "dog car seats", "travel crates",
                               "pet strollers"]),
        ("Dog", ["dog food", "dog treats", "dog beds", "leashes", "crates", "dog toys",
                "dog collar", "dog harness", "dog crate", "puppy pads"]),  # live
        ("Cat", ["cat food", "cat litter", "cat trees", "cat toys",
                "cat litter box"]),                      # live
        ("Food & Treats", ["dry food", "wet food", "treats",
                "pet bowl"]),                             # live
        ("Fish & Aquatic", ["aquariums", "filters", "fish food"]),
        ("Small Pets", ["cages", "bedding", "small pet food"]),
        ("Birds", ["bird cages", "bird seed", "wild bird feeders"]),
        ("Reptiles", ["terrariums", "heat lamps"]),
        ("Horse & Farm", ["horse care", "chicken supplies", "livestock feed"]),
        ("Pet Health", ["flea and tick", "joint supplements", "grooming",
                "pet shampoo", "pet grooming brush", "pet nail clippers", "pet clippers"]),
    ]),
    D("food", "Grocery & Snacks", [
        ("Snacks", ["chips", "protein bars", "nuts", "jerky"]),
        ("Beverages", ["bottled water", "soda", "sports drinks", "energy drinks"]),
        ("Coffee & Tea", ["coffee beans", "coffee pods", "tea"]),
        ("Pantry", ["pasta", "sauces", "canned goods", "oils"]),
        ("Breakfast", ["cereal", "oatmeal", "granola"]),
        ("Candy", ["chocolate", "gummies", "gum"]),
        ("Bulk & Warehouse Packs", ["multipacks", "value packs"]),
    ]),
    D("office-school", "Office & School", [
        ("Office Supplies", ["pens", "paper", "notebooks", "organizers"]),
        ("School Supplies", ["backpacks", "binders", "folders", "lunch boxes"]),
        ("Office Furniture", ["office chairs", "standing desks", "bookcases"]),
        ("Printers & Ink", ["printers", "ink cartridges", "toner"]),
        ("Shipping & Mailing", ["boxes", "labels", "packing tape"]),
    ]),
    D("crafts", "Crafts & Sewing", [
        ("Arts & Crafts", ["paints", "markers", "sketchbooks", "craft kits"]),
        ("Cutting Machines", ["cutting machines", "vinyl", "blades"]),
        ("Sewing & Fabric", ["sewing machines", "fabric", "thread"]),
        ("Yarn & Needlework", ["yarn", "knitting needles", "crochet hooks"]),
        ("Scrapbooking", ["paper", "stickers", "albums"]),
    ]),
    D("books", "Books", [
        ("Fiction", ["novels", "mystery", "science fiction"]),
        ("Nonfiction", ["biography", "history", "business"]),
        ("Kids' Books", ["board books", "picture books", "early readers"]),
        ("Cookbooks", ["cookbooks"]),
        ("Religious & Judaica", ["religious texts", "commentary"]),
    ]),
    D("music", "Music & Instruments", [
        ("Musical Instruments", ["guitars", "keyboards", "drums", "ukuleles"]),
        ("Studio & Recording", ["microphones", "audio interfaces", "studio monitors"]),
        ("Vinyl & CDs", ["vinyl records", "turntables", "cds"]),
        ("DJ Equipment", ["controllers", "mixers"]),
        ("Sheet Music & Accessories", ["stands", "cases", "strings"]),
    ]),
    D("collectibles-art", "Collectibles & Art", [
        ("Trading Cards", ["sports cards", "game cards", "sealed boxes"]),
        ("Sports Memorabilia", ["signed items", "display cases"]),
        ("Coins & Currency", ["coins", "bullion", "banknotes"]),
        ("Models & Kits", ["model kits", "model trains", "rc models"]),
        ("Comics & Figures", ["comics", "statues", "collectible figures"]),
        ("Wall Art & Prints", ["prints", "posters", "framed art"]),
    ]),
    D("travel", "Travel", [
        ("Luggage", ["carry-on", "checked luggage", "luggage sets"]),
        ("Travel Accessories", ["packing cubes", "travel pillows", "adapters"]),
        ("Backpacks & Duffels", ["travel backpacks", "duffel bags"]),
        ("Travel Tech", ["portable chargers", "noise cancelling headphones"]),
    ]),
    D("power", "Power & Solar", [
        ("Power Stations", ["portable power stations", "solar generators"]),
        ("Solar Panels", ["portable solar panels", "roof panels"]),
        ("Home Backup", ["home batteries", "transfer switches"]),
        ("Power Banks", ["power banks", "wireless chargers"]),
    ]),
    D("business-industrial", "Business & Industrial", [
        ("Shop Equipment", ["workbenches", "shop vacuums", "air compressors"]),
        ("Safety & PPE", ["safety glasses", "respirators", "hearing protection"]),
        ("Material Handling", ["hand trucks", "dollies", "casters"]),
        ("Restaurant & Food Service", ["food prep", "serving"]),
        ("Retail & Packaging", ["shipping supplies", "display fixtures"]),
    ]),
    D("services", "Services", [
        ("Home Services", ["installation", "repair"]),                                     # live
        ("Subscriptions", ["software subscriptions", "memberships"]),
    ]),
    # Gift cards. Added 13 Dec, the day the Giftcards.com partnership went live
    # (Rakuten MID 44432, SID 4782524).
    #
    # READ THIS BEFORE FILLING THESE SHELVES. Not every gift card earns, and the
    # difference is large enough to decide what goes on the page. Off the live
    # offer terms (offer 2037511):
    #
    #   One4all / multi-store SKUs ....... 3%
    #   Closed loop / single merchant .... between
    #   Giftcards.com eGift .............. 0%
    #   Giant Eagle, Foot Locker ......... 0%
    #   bought with a promo code ......... excluded entirely
    #
    # So Multi-Store is the shelf worth filling, and a page built out of
    # Giftcards.com's own eGifts earns nothing at all. Amazon pays 0% on gift
    # cards too, flat, so Amazon gift cards are a service to the reader and
    # never income -- do not count them as stock.
    #
    # The reason this is a department and not a corner of Seasonal: a gift card
    # is what somebody buys when they do not know what to buy, which is a
    # question the Gift Planner asks on every single occasion. It also never
    # goes out of stock and never expires, so unlike every other shelf here it
    # costs nothing to keep accurate.
    D("gift-cards", "Gift Cards", [
        ("Multi-Store Gift Cards", ["one4all", "multi-store cards",
                                    "visa gift cards", "mastercard gift cards"]),
        ("Store Gift Cards", ["retailer gift cards", "closed loop cards"]),
        ("Restaurant & Dining Cards", ["restaurant gift cards", "coffee cards"]),
        ("Entertainment & Gaming Cards", ["game store cards", "streaming cards",
                                          "cinema cards"]),
    ]),
]


# ---------------------------------------------------------------------------
# SHELVES THAT WERE ADDED TO THE JSON AND NOT TO THIS FILE
#
# 22 Dec. 399 new shelves were written straight into
# data/category-tree.json. That file is an OUTPUT of this one, so two things
# were true at once and neither was obvious:
#
#   1. Anything reading this module saw 224 shelves and not 623. The nightly
#      Amazon top-up reads TREE, so it worked 148 shelves and never once
#      looked at the 402 that were empty -- which is exactly the shelves MJ's
#      113 new gold tiles belong to. It reported success every night.
#
#   2. Running `python3 scripts/category_tree.py` would have regenerated the
#      JSON from these literals and DELETED all 399 without a word.
#
# Rather than hand-copy 399 entries into this file, where they would drift
# again, this reads the JSON back and adds anything it holds that the
# literals do not. The literals stay the source for everything they define --
# ids, names, product types -- and nothing already here can be overwritten.
#
# A shelf absorbed this way carries no product types, so the top-up searches
# it by name alone. That is a weaker search than a shelf with its own types,
# and the fix is to give it some here, not to leave it out of the tree.
def _absorb_json_shelves():
    if not OUT.exists():
        return 0
    try:
        doc = json.loads(OUT.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return 0
    have = {d["slug"]: {s["slug"] for s in d.get("subcategories", [])} for d in TREE}
    byslug = {d["slug"]: d for d in TREE}
    added = 0
    for dept in doc.get("departments", []):
        slug = dept.get("slug")
        if slug not in byslug:
            continue                      # a department only the JSON knows is
                                          # not something to invent here
        for sub in dept.get("subcategories", []):
            if sub.get("slug") in have[slug]:
                continue
            byslug[slug]["subcategories"].append({
                "id": sub.get("id") or ("s-%s-%s" % (slug, sub.get("slug"))),
                "slug": sub.get("slug"),
                "name": sub.get("name"),
                "types": sub.get("types") or [],
            })
            have[slug].add(sub.get("slug"))
            added += 1
    return added


ABSORBED = _absorb_json_shelves()


def tree():
    return {"departments": TREE, "holding": HOLDING,
            "flags": FLAGS, "attributes": ATTRIBUTES}


def index():
    """slug -> department, and (dept slug, sub name) -> subcategory."""
    depts, subs = {}, {}
    for d in TREE:
        depts[d["slug"]] = d
        for s in d["subcategories"]:
            subs[(d["slug"], s["name"])] = s
    return depts, subs


def main():
    seen = set()
    for d in TREE:
        if d["id"] in seen:
            raise SystemExit("duplicate department id: %s" % d["id"])
        seen.add(d["id"])
        for s in d["subcategories"]:
            if s["id"] in seen:
                raise SystemExit("duplicate subcategory id: %s" % s["id"])
            seen.add(s["id"])
    OUT.write_text(json.dumps(tree(), indent=1), encoding="utf-8")
    nsub = sum(len(d["subcategories"]) for d in TREE)
    ntype = sum(len(s["types"]) for d in TREE for s in d["subcategories"])
    print("category tree: %d departments, %d subcategories, %d product types"
          % (len(TREE), nsub, ntype))
    print("  -> %s" % OUT.relative_to(ROOT))


if __name__ == "__main__":
    sys.exit(main())
