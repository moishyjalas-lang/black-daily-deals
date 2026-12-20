"""Amazon browse node -> one of OUR shelves. The mapping table, and nothing else.

WHY THIS FILE IS SEPARATE FROM THE TWO SCRIPTS THAT USE IT

scripts/place-amazon-products.py places products with it, and
scripts/report-unmapped-amazon-nodes.py reports what it cannot place. Those
two must never disagree about what is mapped, so the table lives here once --
the same reason scripts/build-category-map.py reads import-rakuten.py's
merchant maps instead of restating them.

THE SHAPE OF THE PROBLEM

scripts/fetch-amazon-prices.py asks for `browseNodeInfo.browseNodes` and keeps
two fields off each node:

    {"id": "12097479011", "name": "Portable Bluetooth Speakers"}

`name` is Amazon's displayName, falling back to contextFreeName. The fetcher
does NOT keep the ancestor chain, so a node arrives with no parent and the
only thing to match on is its own name. That is why this table is keyed by
name, not by id: an id is stable but unreadable, and we have never seen a real
response, so writing ids down would be writing them from memory. The ids that
come back are reported, never matched, until real ones are in hand.

HOW A ROW GETS HERE, AND THE ONE RULE

1. SHELVES rows name a shelf that already exists in scripts/category_tree.py.
   validate() refuses to let either script run if a row names one that does
   not -- the same refusal place-catalog-subcategories.py makes.
2. ROOTS rows are Amazon's top-level stores ("Electronics", "Pet Supplies").
   They answer a department and nothing more, so a product placed by a root
   row gets the department and an EMPTY subcategory. It sits on the front of
   its department page, which is where a Rakuten product with no shelf sits
   today. A department is a fact here; a shelf would be a guess.
3. DROP rows are things that are not stock for us. Only gift cards so far:
   Amazon pays 0% on them flat, and category_tree.py says in writing not to
   count them as stock.
4. Anything not in any of the three is NOT placed. It goes to the held list
   and report-unmapped-amazon-nodes.py counts it by name, which is how the
   next rows get written. An empty shelf is honest; a product on the wrong
   shelf is not.

AMBIGUOUS ROOTS ARE LEFT OUT ON PURPOSE

"Tools & Home Improvement" spans our `tools` AND `home-improvement`.
"Sports & Outdoors" spans `sports` AND `outdoors`. "Clothing, Shoes &
Jewelry" spans three. "Health & Household" spans `health` and `everyday`.
"Patio, Lawn & Garden" spans `garden` and `seasonal`. A root like that cannot
answer a department, so it is not in ROOTS. Products whose only mapped node is
one of those are held and reported, which is the correct answer, not a gap.

WHERE THE NAMES ON THE AMAZON SIDE COME FROM

Amazon's own public browse-node names. We have no live response yet --
eligibility review was still running when this was written (18 Dec 2026) --
so these are names, not observations. That is safe in one direction only: a
name Amazon never sends simply never matches and places nothing, while a name
it does send that is missing here shows up in the report with a count. The
report is the instrument; this table is the first draft it corrects.
"""
import re

# ---------------------------------------------------------------- normalising
#
# Spelling only. "Pet Supplies", "pet supplies" and "Pet  Supplies" are one
# node name. Plurals are NOT folded ("Mattress" is not made equal to
# "Mattresses"), because that is no longer spelling, it is guessing.


def key(name):
    s = (name or "").strip().lower().replace("&", " and ")
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


# ------------------------------------------------------------------- the rows
#
# Amazon browse node name -> (our department slug, our subcategory name).

SHELVES = {

    # -- added 19 Dec from the FIRST LIVE RESPONSE, not from Amazon's public
    # -- category names. Every one of these was checked against the actual
    # -- product titles that carried the node before it was written down.
    #
    # Deliberately NOT mapped, though they are the highest-count nodes in the
    # whole response, because the node disagrees with its own products:
    #   "Cleansers" (234)  holds Bumble and bumble HAIR STYLING cream and a
    #                      body exfoliant as well as face cleansers
    #   "Face" (20)        holds Body Smoother Lotion and Body Butter
    #   "Skin Care" (12)   holds Ultra Rich BODY WASH
    #   "Creams" (13)      holds Happy BODY Cream and Body Butter
    #   "Sun Protection"   holds sunscreen body cream and facial SPF together
    # Mapping those by name would file body wash on the Skincare shelf. They
    # need the title to decide, which is a different pass; a wrong shelf is
    # worse than no shelf, so they stay held and reported.
    "Serums": ("beauty", "Skincare"),
    "Toners & Astringents": ("beauty", "Skincare"),
    "Washes": ("beauty", "Skincare"),
    "Face Treatments": ("beauty", "Skincare"),
    "Masks": ("beauty", "Skincare"),
    "Eyes": ("beauty", "Makeup"),
    "Concealers & Neutralizers": ("beauty", "Makeup"),
    "Foundation & Concealer": ("beauty", "Makeup"),
    "Foundation & Concealers": ("beauty", "Makeup"),
    "Foundation": ("beauty", "Makeup"),
    "Lip Glosses": ("beauty", "Makeup"),
    # DREAM PAIRS women's boots and heels, every title checked.
    "Knee-High": ("shoes", "Women's Shoes"),
    "Pumps": ("shoes", "Women's Shoes"),
    # -- electronics ---------------------------------------------------------
    "Headphones": ("electronics", "Audio"),
    "Over-Ear Headphones": ("electronics", "Audio"),
    "On-Ear Headphones": ("electronics", "Audio"),
    "Earbud Headphones": ("electronics", "Audio"),
    "In-Ear Headphones": ("electronics", "Audio"),
    "Noise Cancelling Headphones": ("electronics", "Audio"),
    "Portable Bluetooth Speakers": ("electronics", "Audio"),
    "Bluetooth Speakers": ("electronics", "Audio"),
    "Sound Bars": ("electronics", "Audio"),
    "Home Audio Speakers": ("electronics", "Audio"),
    "Camera & Photo": ("electronics", "Cameras"),
    "Digital Cameras": ("electronics", "Cameras"),
    "Mirrorless Cameras": ("electronics", "Cameras"),
    "DSLR Cameras": ("electronics", "Cameras"),
    "Point & Shoot Digital Cameras": ("electronics", "Cameras"),
    "Action Cameras": ("electronics", "Cameras"),
    "Camera Lenses": ("electronics", "Cameras"),
    "Drones & Accessories": ("electronics", "Cameras"),
    "Quadcopters & Multirotors": ("electronics", "Cameras"),
    "Smart Home": ("electronics", "Smart Home"),
    "Video Door Bells": ("electronics", "Smart Home"),
    "Smart Locks": ("electronics", "Smart Home"),
    "Smart Plugs": ("electronics", "Smart Home"),
    "Smart Home Lighting": ("electronics", "Smart Home"),
    "Surveillance Cameras": ("electronics", "Smart Home"),
    "Home Security Systems": ("electronics", "Smart Home"),
    "Video Projectors": ("electronics", "Displays & Printing"),
    "Projection Screens": ("electronics", "Displays & Printing"),
    "Computer Monitors": ("electronics", "Displays & Printing"),
    "Printers": ("electronics", "Displays & Printing"),
    "Laser & Inkjet Printers": ("electronics", "Displays & Printing"),
    "External Hard Drives": ("electronics", "Storage & Networking"),
    "Memory Cards": ("electronics", "Storage & Networking"),
    "Routers": ("electronics", "Storage & Networking"),
    "Mesh Wifi Systems": ("electronics", "Storage & Networking"),
    "Wireless Access Points": ("electronics", "Storage & Networking"),
    # Power stations, solar and power banks go HERE and not to the `power`
    # department, because electronics / Power & Solar is the shelf that holds
    # the Anker stock today. See the note in the report: the tree has both and
    # one of them should go, but splitting the same goods across two
    # departments while that is decided is the worse of the two.
    "Portable Power Stations": ("electronics", "Power & Solar"),
    "Solar & Wind Power": ("electronics", "Power & Solar"),
    "Solar Panels": ("electronics", "Power & Solar"),
    "Portable Power Banks": ("electronics", "Power & Solar"),
    "Wall Chargers": ("electronics", "Power & Solar"),
    "Wireless Chargers": ("electronics", "Power & Solar"),
    "Televisions": ("electronics", "TVs & Home Theatre"),
    "LED & LCD TVs": ("electronics", "TVs & Home Theatre"),
    "OLED TVs": ("electronics", "TVs & Home Theatre"),
    "Streaming Media Players": ("electronics", "TVs & Home Theatre"),
    "Audio & Video Receivers": ("electronics", "TVs & Home Theatre"),
    "Unlocked Cell Phones": ("electronics", "Phones & Wearables"),
    "Smartwatches": ("electronics", "Phones & Wearables"),
    "Activity & Fitness Trackers": ("electronics", "Phones & Wearables"),
    "Cell Phone Basic Cases": ("electronics", "Phones"),
    "Cell Phone Cases & Covers": ("electronics", "Phones"),
    "Screen Protectors": ("electronics", "Phones"),
    "Cell Phone Stands": ("electronics", "Phones"),
    "Car Electronics": ("electronics", "Car Electronics"),
    "On-Dash Cameras": ("electronics", "Car Electronics"),
    "Car Stereo Receivers": ("electronics", "Car Electronics"),
    "Vehicle GPS": ("electronics", "Car Electronics"),
    "Electric Bicycles": ("electronics", "Electric Rides"),
    "Electric Scooters": ("electronics", "Electric Rides"),
    "Hoverboards": ("electronics", "Electric Rides"),
    "Computer Keyboards": ("electronics", "Computer Accessories"),
    "Computer Mice": ("electronics", "Computer Accessories"),
    "Webcams": ("electronics", "Computer Accessories"),
    "Laptop Docking Stations": ("electronics", "Computer Accessories"),
    "Laptop Stands": ("electronics", "Computer Accessories"),
    "USB Hubs": ("electronics", "Computer Accessories"),

    # -- computers -----------------------------------------------------------
    "Laptops": ("computers", "Laptops & Desktops"),
    "Traditional Laptop Computers": ("computers", "Laptops & Desktops"),
    "Chromebooks": ("computers", "Laptops & Desktops"),
    "Desktop Computers": ("computers", "Laptops & Desktops"),
    "All-in-One Computers": ("computers", "Laptops & Desktops"),
    "Graphics Cards": ("computers", "Parts & Upgrades"),
    "CPU Processors": ("computers", "Parts & Upgrades"),
    "Computer Memory": ("computers", "Parts & Upgrades"),
    "Motherboards": ("computers", "Parts & Upgrades"),
    "Computer Cases": ("computers", "Parts & Upgrades"),
    "Internal Solid State Drives": ("computers", "Parts & Upgrades"),
    "Network Attached Storage": ("computers", "Networking & Server"),
    "Network Switches": ("computers", "Networking & Server"),
    "Internal Hard Drives": ("computers", "Storage & Memory"),
    "USB Flash Drives": ("computers", "Storage & Memory"),
    "External Solid State Drives": ("computers", "Storage & Memory"),
    "Antivirus & Security": ("computers", "Security & Privacy"),
    "Office Suites": ("computers", "Office & PDF"),
    "Video Editing Software": ("computers", "Photo, Video & Audio"),
    "Video Capture Cards": ("computers", "Photo, Video & Audio"),
    "Photo Editing Software": ("computers", "Design & Creative"),
    "Backup Software": ("computers", "Backup & File Management"),
    "Utilities Software": ("computers", "PC Tune-Up & Repair"),
    "Tablets": ("computers", "Tablets & E-readers"),
    "Fire Tablets": ("computers", "Tablets & E-readers"),
    "eBook Readers": ("computers", "Tablets & E-readers"),
    "Tablet Styluses": ("computers", "Tablets & E-readers"),

    # -- videogames ----------------------------------------------------------
    "PlayStation 5 Games": ("videogames", "Games"),
    "Xbox Series X & S Games": ("videogames", "Games"),
    "Nintendo Switch Games": ("videogames", "Games"),
    "PC Games": ("videogames", "Games"),
    "PlayStation 5 Consoles": ("videogames", "Consoles"),
    "Xbox Series X & S Consoles": ("videogames", "Consoles"),
    "Nintendo Switch Consoles": ("videogames", "Consoles"),
    "Virtual Reality Headsets": ("videogames", "Consoles"),
    "PlayStation 5 Controllers": ("videogames", "Controllers & Accessories"),
    "Xbox Series X & S Controllers": ("videogames", "Controllers & Accessories"),
    "Nintendo Switch Controllers": ("videogames", "Controllers & Accessories"),
    "Charging Stations & Docks": ("videogames", "Controllers & Accessories"),
    "PC Gaming Mice": ("videogames", "PC Gaming Gear"),
    "PC Gaming Keyboards": ("videogames", "PC Gaming Gear"),
    "PC Gaming Headsets": ("videogames", "PC Gaming Gear"),
    "Gaming Chairs": ("videogames", "Gaming Chairs & Desks"),
    "Gaming Desks": ("videogames", "Gaming Chairs & Desks"),

    # -- appliances ----------------------------------------------------------
    "Refrigerators": ("appliances", "Refrigerators & Freezers"),
    "Freezers": ("appliances", "Refrigerators & Freezers"),
    "Wine Cellars": ("appliances", "Refrigerators & Freezers"),
    "Washing Machines": ("appliances", "Laundry"),
    "Clothes Dryers": ("appliances", "Laundry"),
    "Washer & Dryer Sets": ("appliances", "Laundry"),
    "Dishwashers": ("appliances", "Dishwashers"),
    "Freestanding Ranges": ("appliances", "Ranges & Ovens"),
    "Wall Ovens": ("appliances", "Ranges & Ovens"),
    "Cooktops": ("appliances", "Ranges & Ovens"),
    "Countertop Microwave Ovens": ("appliances", "Microwaves"),
    "Over-the-Range Microwave Ovens": ("appliances", "Microwaves"),
    "Robotic Vacuums": ("appliances", "Vacuums & Floor Care"),
    "Stick Vacuums & Electric Brooms": ("appliances", "Vacuums & Floor Care"),
    "Upright Vacuums": ("appliances", "Vacuums & Floor Care"),
    "Canister Vacuums": ("appliances", "Vacuums & Floor Care"),
    "Carpet Cleaners": ("appliances", "Vacuums & Floor Care"),
    "Air Conditioners": ("appliances", "Heating, Cooling & Air"),
    "Portable Air Conditioners": ("appliances", "Heating, Cooling & Air"),
    "Space Heaters": ("appliances", "Heating, Cooling & Air"),
    "Air Purifiers": ("appliances", "Heating, Cooling & Air"),
    "Dehumidifiers": ("appliances", "Heating, Cooling & Air"),
    "Household Fans": ("appliances", "Heating, Cooling & Air"),
    "Tower Fans": ("appliances", "Heating, Cooling & Air"),

    # -- home ----------------------------------------------------------------
    "Water Filtration & Softeners": ("home", "Water Filters"),
    "Under-Sink Water Filtration Systems": ("home", "Water Filters"),
    "Countertop Water Filters": ("home", "Water Filters"),
    "Whole House Water Filtration Systems": ("home", "Water Filters"),
    "Replacement Water Filters": ("home", "Water Filters"),
    "Bedding": ("home", "Bedding & Bath"),
    "Sheet & Pillowcase Sets": ("home", "Bedding & Bath"),
    "Comforters & Sets": ("home", "Bedding & Bath"),
    "Duvet Covers": ("home", "Bedding & Bath"),
    "Bath Towels": ("home", "Bedding & Bath"),
    "Bath Rugs": ("home", "Bedding & Bath"),
    "Table Lamps": ("home", "Home Décor & Lighting"),
    "Floor Lamps": ("home", "Home Décor & Lighting"),
    "Ceiling Light Fixtures": ("home", "Home Décor & Lighting"),
    "Area Rugs": ("home", "Home Décor & Lighting"),
    "Wall Art": ("home", "Home Décor & Lighting"),
    "Wall Mirrors": ("home", "Home Décor & Lighting"),
    "Curtains & Drapes": ("home", "Home Décor & Lighting"),
    "Sofas & Couches": ("home", "Furniture"),
    "Dining Tables": ("home", "Furniture"),
    "Dining Chairs": ("home", "Furniture"),
    "TV Stands & Entertainment Centers": ("home", "Furniture"),
    "Accent Chairs": ("home", "Furniture"),
    "Storage & Organization": ("home", "Cleaning & Organization"),
    "Storage Bins": ("home", "Cleaning & Organization"),
    "Shelving Units": ("home", "Cleaning & Organization"),
    "Closet Systems": ("home", "Cleaning & Organization"),
    "Cookware Sets": ("home", "Kitchen & Dining"),
    "Pots & Pans": ("home", "Kitchen & Dining"),
    "Kitchen Knives & Cutlery": ("home", "Kitchen & Dining"),
    "Dinnerware Sets": ("home", "Kitchen & Dining"),
    "Food Storage Containers": ("home", "Kitchen & Dining"),
    "Bakeware": ("home", "Kitchen & Dining"),
    "Drinkware": ("home", "Kitchen & Dining"),
    "Air Fryers": ("home", "Small Kitchen Appliances"),
    "Countertop Blenders": ("home", "Small Kitchen Appliances"),
    "Coffee Machines": ("home", "Small Kitchen Appliances"),
    "Espresso Machines": ("home", "Small Kitchen Appliances"),
    "Toasters": ("home", "Small Kitchen Appliances"),
    "Toaster Ovens": ("home", "Small Kitchen Appliances"),
    "Stand Mixers": ("home", "Small Kitchen Appliances"),
    "Slow Cookers": ("home", "Small Kitchen Appliances"),
    "Pressure Cookers": ("home", "Small Kitchen Appliances"),
    "Electric Kettles": ("home", "Small Kitchen Appliances"),
    "Candles": ("home", "Candles & Home Fragrance"),
    "Reed Diffusers": ("home", "Candles & Home Fragrance"),
    "Room Sprays": ("home", "Candles & Home Fragrance"),

    # -- mattresses ----------------------------------------------------------
    "Mattresses": ("mattresses", "Mattresses"),
    "Memory Foam Mattresses": ("mattresses", "Mattresses"),
    "Hybrid Mattresses": ("mattresses", "Mattresses"),
    "Innerspring Mattresses": ("mattresses", "Mattresses"),
    "Mattress Toppers & Pads": ("mattresses", "Toppers & Protectors"),
    "Mattress Protectors": ("mattresses", "Toppers & Protectors"),
    "Bed Pillows": ("mattresses", "Pillows"),
    "Bed Frames": ("mattresses", "Bed Frames & Bases"),
    "Adjustable Bed Bases": ("mattresses", "Bed Frames & Bases"),
    "Headboards": ("mattresses", "Bed Frames & Bases"),

    # -- everyday (Household Essentials) -------------------------------------
    "Toilet Paper": ("everyday", "Paper & Plastic"),
    "Paper Towels": ("everyday", "Paper & Plastic"),
    "Disposable Plates": ("everyday", "Paper & Plastic"),
    "Laundry Detergent": ("everyday", "Laundry"),
    "Fabric Softener": ("everyday", "Laundry"),
    "Dryer Sheets": ("everyday", "Laundry"),
    "All-Purpose Cleaners": ("everyday", "Cleaning Supplies"),
    "Cleaning Wipes": ("everyday", "Cleaning Supplies"),
    "Mops": ("everyday", "Cleaning Supplies"),
    "Sponges": ("everyday", "Cleaning Supplies"),
    "Trash Bags": ("everyday", "Trash & Bags"),
    "Trash Cans": ("everyday", "Trash & Bags"),
    "Food Storage Bags": ("everyday", "Trash & Bags"),
    "Alkaline Batteries": ("everyday", "Batteries & Bulbs"),
    "Rechargeable Batteries": ("everyday", "Batteries & Bulbs"),
    "LED Bulbs": ("everyday", "Batteries & Bulbs"),
    "Air Fresheners": ("everyday", "Air Care"),

    # -- tools ---------------------------------------------------------------
    "Power Tools": ("tools", "Power Tools"),
    "Cordless Drills": ("tools", "Power Tools"),
    "Impact Drivers": ("tools", "Power Tools"),
    "Circular Saws": ("tools", "Power Tools"),
    "Power Tool Combo Kits": ("tools", "Power Tools"),
    "Power Tool Batteries & Chargers": ("tools", "Power Tools"),
    "Hand Tools": ("tools", "Hand Tools"),
    "Wrenches": ("tools", "Hand Tools"),
    "Sockets & Socket Sets": ("tools", "Hand Tools"),
    "Hammers": ("tools", "Hand Tools"),
    "Screwdrivers": ("tools", "Hand Tools"),
    "Pliers": ("tools", "Hand Tools"),
    "Tool Chests & Cabinets": ("tools", "Tool Storage"),
    "Tool Bags": ("tools", "Tool Storage"),
    "Tool Boxes": ("tools", "Tool Storage"),
    "Fasteners": ("tools", "Hardware"),
    "Padlocks": ("tools", "Hardware"),
    "Hinges": ("tools", "Hardware"),
    "Hooks": ("tools", "Hardware"),
    "Tape Measures": ("tools", "Measuring & Layout"),
    "Levels": ("tools", "Measuring & Layout"),
    "Laser Levels": ("tools", "Measuring & Layout"),
    "Stud Finders": ("tools", "Measuring & Layout"),
    "Work Gloves": ("tools", "Safety & Workwear"),
    "Safety Glasses & Goggles": ("tools", "Safety & Workwear"),
    "High Visibility Clothing": ("tools", "Safety & Workwear"),
    "Glues & Adhesives": ("tools", "Glues, Tapes & Sealants"),
    "Caulk": ("tools", "Glues, Tapes & Sealants"),
    "Duct Tape": ("tools", "Glues, Tapes & Sealants"),

    # -- home-improvement ----------------------------------------------------
    "Bathroom Faucets": ("home-improvement", "Bath & Plumbing"),
    "Kitchen Faucets": ("home-improvement", "Bath & Plumbing"),
    "Toilets": ("home-improvement", "Bath & Plumbing"),
    "Bathroom Vanities": ("home-improvement", "Bath & Plumbing"),
    "Water Heaters": ("home-improvement", "Bath & Plumbing"),
    "Shower Heads": ("home-improvement", "Bath & Plumbing"),
    "Kitchen Sinks": ("home-improvement", "Kitchen Remodel"),
    "Cabinet Hardware": ("home-improvement", "Kitchen Remodel"),
    "Countertops": ("home-improvement", "Kitchen Remodel"),
    "Electrical Outlets": ("home-improvement", "Electrical"),
    "Light Switches": ("home-improvement", "Electrical"),
    "Extension Cords": ("home-improvement", "Electrical"),
    "Interior Paint": ("home-improvement", "Paint & Supplies"),
    "Exterior Paint": ("home-improvement", "Paint & Supplies"),
    "Primers": ("home-improvement", "Paint & Supplies"),
    "Paint Brushes": ("home-improvement", "Paint & Supplies"),
    "Paint Rollers": ("home-improvement", "Paint & Supplies"),
    "Drop Cloths": ("home-improvement", "Paint & Supplies"),
    "Vinyl Plank Flooring": ("home-improvement", "Flooring"),
    "Laminate Flooring": ("home-improvement", "Flooring"),
    "Floor Tiles": ("home-improvement", "Flooring"),
    "Flooring Underlayment": ("home-improvement", "Flooring"),
    "Door Hardware & Locks": ("home-improvement", "Doors & Windows"),
    "Weatherstripping": ("home-improvement", "Doors & Windows"),
    "Blinds & Shades": ("home-improvement", "Doors & Windows"),
    "Thermostats": ("home-improvement", "Heating & Cooling"),
    "Mini Split Systems": ("home-improvement", "Heating & Cooling"),
    "Lumber": ("home-improvement", "Building Materials"),
    "Drywall": ("home-improvement", "Building Materials"),
    "Roofing": ("home-improvement", "Building Materials"),

    # -- garden --------------------------------------------------------------
    "Plant Seeds": ("garden", "Gardening"),
    "Soils": ("garden", "Gardening"),
    "Planters": ("garden", "Gardening"),
    "Fertilizers": ("garden", "Gardening"),
    "Garden Hand Tools": ("garden", "Gardening"),
    "Pruning Shears": ("garden", "Gardening"),
    "Live Indoor Plants": ("garden", "Flowers & Plants"),
    "Fresh Cut Flowers": ("garden", "Flowers & Plants"),
    "String Lights": ("garden", "Outdoor Lighting"),
    "Outdoor Solar Lighting": ("garden", "Outdoor Lighting"),
    "Landscape Path Lights": ("garden", "Outdoor Lighting"),
    "Push Lawn Mowers": ("garden", "Mowers"),
    "Riding Lawn Mowers": ("garden", "Mowers"),
    "Robotic Lawn Mowers": ("garden", "Mowers"),
    "String Trimmers": ("garden", "Trimmers & Blowers"),
    "Leaf Blowers & Vacuums": ("garden", "Trimmers & Blowers"),
    "Chainsaws": ("garden", "Trimmers & Blowers"),
    "Garden Hoses": ("garden", "Watering"),
    "Lawn Sprinklers": ("garden", "Watering"),
    "Hose Reels": ("garden", "Watering"),
    "Hose Nozzles": ("garden", "Watering"),
    "Weed Killers": ("garden", "Pest & Weed Control"),
    "Insect & Pest Repellents": ("garden", "Pest & Weed Control"),
    "Pest Control Traps": ("garden", "Pest & Weed Control"),
    "Snow Blowers": ("garden", "Snow Removal"),
    "Snow Shovels": ("garden", "Snow Removal"),
    "Ice Melt": ("garden", "Snow Removal"),
    "Pressure Washers": ("garden", "Pressure Washers & Generators"),
    "Portable Generators": ("garden", "Pressure Washers & Generators"),
    "Garden Statues": ("garden", "Shade & Décor"),
    "Wind Chimes": ("garden", "Shade & Décor"),

    # -- seasonal ------------------------------------------------------------
    "Gas Grills": ("seasonal", "Grills & Smokers"),
    "Charcoal Grills": ("seasonal", "Grills & Smokers"),
    "Pellet Grills": ("seasonal", "Grills & Smokers"),
    "Outdoor Griddles": ("seasonal", "Grills & Smokers"),
    "Smokers": ("seasonal", "Grills & Smokers"),
    "Patio Furniture Sets": ("seasonal", "Patio Furniture"),
    "Patio Chairs": ("seasonal", "Patio Furniture"),
    "Chaise Lounges": ("seasonal", "Patio Furniture"),
    "Fire Pits": ("seasonal", "Fire Pits & Heaters"),
    "Patio Heaters": ("seasonal", "Fire Pits & Heaters"),
    "Patio Umbrellas": ("seasonal", "Shade & Umbrellas"),
    "Gazebos": ("seasonal", "Shade & Umbrellas"),
    "Canopies": ("seasonal", "Shade & Umbrellas"),
    "Above-Ground Pools": ("seasonal", "Pools & Hot Tubs"),
    "Hot Tubs": ("seasonal", "Pools & Hot Tubs"),
    "Pool Chemicals": ("seasonal", "Pools & Hot Tubs"),
    "Storage Sheds": ("seasonal", "Sheds & Outdoor Storage"),
    "Deck Boxes": ("seasonal", "Sheds & Outdoor Storage"),
    "Artificial Christmas Trees": ("seasonal", "Christmas"),
    "Christmas Ornaments": ("seasonal", "Christmas"),
    "Christmas Lights": ("seasonal", "Christmas"),
    "Halloween Costumes": ("seasonal", "Halloween"),
    "Halloween Decorations": ("seasonal", "Halloween"),
    "Balloons": ("seasonal", "Party Supplies"),
    "Party Tableware": ("seasonal", "Party Supplies"),
    "Gift Wrap": ("seasonal", "Party Supplies"),

    # -- auto ----------------------------------------------------------------
    "Automotive Floor Mats": ("auto", "Car Accessories"),
    "Automotive Seat Covers": ("auto", "Car Accessories"),
    "Cell Phone Car Mounts": ("auto", "Car Accessories"),
    "Roof Racks": ("auto", "Car Accessories"),
    "Car Covers": ("auto", "Car Accessories"),
    "Tires": ("auto", "Tires & Wheels"),
    "All-Season Tires": ("auto", "Tires & Wheels"),
    "Winter Tires": ("auto", "Tires & Wheels"),
    "Automotive Wheels": ("auto", "Tires & Wheels"),
    "Car Wash Soaps": ("auto", "Car Care & Detailing"),
    "Car Waxes": ("auto", "Car Care & Detailing"),
    "Automotive Vacuums": ("auto", "Car Care & Detailing"),
    "Microfiber Towels": ("auto", "Car Care & Detailing"),
    "Motor Oils": ("auto", "Oil & Fluids"),
    "Antifreezes & Coolants": ("auto", "Oil & Fluids"),
    "Windshield Washer Fluid": ("auto", "Oil & Fluids"),
    "Automotive Batteries": ("auto", "Batteries & Jump Starters"),
    "Jump Starters": ("auto", "Batteries & Jump Starters"),
    "Automotive Battery Chargers": ("auto", "Batteries & Jump Starters"),
    "Brake Pads": ("auto", "Parts"),
    "Engine Air Filters": ("auto", "Parts"),
    "Windshield Wiper Blades": ("auto", "Parts"),
    "Automotive Replacement Bulbs": ("auto", "Parts"),
    "Motorcycle Helmets": ("auto", "Motorcycle & Powersports"),
    "Motorcycle Protective Gear": ("auto", "Motorcycle & Powersports"),
    "ATV Parts": ("auto", "Motorcycle & Powersports"),

    # -- fashion -------------------------------------------------------------
    "Men's T-Shirts": ("fashion", "Men's Clothing"),
    "Men's Polos": ("fashion", "Men's Clothing"),
    "Men's Jeans": ("fashion", "Men's Clothing"),
    "Men's Pants": ("fashion", "Men's Clothing"),
    "Men's Hoodies & Sweatshirts": ("fashion", "Men's Clothing"),
    "Men's Jackets & Coats": ("fashion", "Men's Clothing"),
    "Men's Suits": ("fashion", "Men's Clothing"),
    "Men's Socks": ("fashion", "Men's Clothing"),
    "Men's Underwear": ("fashion", "Men's Clothing"),
    "Men's Work Pants": ("fashion", "Men's Workwear"),
    "Men's Work Jackets": ("fashion", "Men's Workwear"),
    "Women's Tops & Tees": ("fashion", "Women's Clothing"),
    "Women's Dresses": ("fashion", "Women's Clothing"),
    "Women's Jeans": ("fashion", "Women's Clothing"),
    "Women's Leggings": ("fashion", "Women's Clothing"),
    "Women's Coats & Jackets": ("fashion", "Women's Clothing"),
    "Women's Sleepwear": ("fashion", "Women's Clothing"),
    "Women's Swimsuits": ("fashion", "Women's Clothing"),
    "Boys' Clothing": ("fashion", "Kids' Clothing"),
    "Girls' Clothing": ("fashion", "Kids' Clothing"),
    "Baby Clothing": ("fashion", "Kids' Clothing"),
    "School Uniforms": ("fashion", "Kids' Clothing"),
    "Casual Daypacks": ("fashion", "Bags & Luggage"),
    "Totes": ("fashion", "Bags & Luggage"),
    "Men's Belts": ("fashion", "Accessories"),
    "Hats & Caps": ("fashion", "Accessories"),
    "Scarves": ("fashion", "Accessories"),
    "Gloves & Mittens": ("fashion", "Accessories"),
    "Sunglasses": ("fashion", "Accessories"),

    # -- shoes ---------------------------------------------------------------
    "Men's Fashion Sneakers": ("shoes", "Men's Shoes"),
    "Men's Boots": ("shoes", "Men's Shoes"),
    "Men's Oxfords": ("shoes", "Men's Shoes"),
    "Men's Sandals": ("shoes", "Men's Shoes"),
    "Women's Fashion Sneakers": ("shoes", "Women's Shoes"),
    "Women's Boots": ("shoes", "Women's Shoes"),
    "Women's Pumps": ("shoes", "Women's Shoes"),
    "Women's Sandals": ("shoes", "Women's Shoes"),
    "Women's Flats": ("shoes", "Women's Shoes"),
    "Boys' Shoes": ("shoes", "Kids' Shoes"),
    "Girls' Shoes": ("shoes", "Kids' Shoes"),
    "Work & Safety Footwear": ("shoes", "Work & Safety Boots"),
    "Men's Running Shoes": ("shoes", "Athletic Shoes"),
    "Women's Running Shoes": ("shoes", "Athletic Shoes"),
    "Trail Running Shoes": ("shoes", "Athletic Shoes"),
    "Slippers": ("shoes", "Slippers & House Shoes"),

    # -- jewelry-watches -----------------------------------------------------
    "Men's Watches": ("jewelry-watches", "Watches"),
    "Women's Watches": ("jewelry-watches", "Watches"),
    "Watch Bands": ("jewelry-watches", "Watches"),
    "Men's Necklaces": ("jewelry-watches", "Men's Jewelry"),
    "Men's Rings": ("jewelry-watches", "Men's Jewelry"),
    "Cufflinks": ("jewelry-watches", "Men's Jewelry"),
    "Women's Necklaces": ("jewelry-watches", "Women's Jewelry"),
    "Women's Earrings": ("jewelry-watches", "Women's Jewelry"),
    "Women's Bracelets": ("jewelry-watches", "Women's Jewelry"),
    "Women's Rings": ("jewelry-watches", "Women's Jewelry"),
    "Diamond Jewelry": ("jewelry-watches", "Fine Jewelry"),
    "Gemstone Jewelry": ("jewelry-watches", "Fine Jewelry"),
    "Wallets": ("jewelry-watches", "Wallets & Small Leather"),
    "Card Cases & Money Organizers": ("jewelry-watches", "Wallets & Small Leather"),
    "Keychains": ("jewelry-watches", "Wallets & Small Leather"),

    # -- mens-grooming -------------------------------------------------------
    "Electric Shavers": ("mens-grooming", "Shavers & Trimmers"),
    "Beard & Mustache Trimmers": ("mens-grooming", "Shavers & Trimmers"),
    "Hair Clippers": ("mens-grooming", "Shavers & Trimmers"),
    "Men's Razors": ("mens-grooming", "Razors & Shaving"),
    "Razor Blades": ("mens-grooming", "Razors & Shaving"),
    "Shaving Creams": ("mens-grooming", "Razors & Shaving"),
    "Aftershave": ("mens-grooming", "Razors & Shaving"),
    "Beard Oils": ("mens-grooming", "Beard Care"),
    "Beard Balms": ("mens-grooming", "Beard Care"),
    "Men's Cologne": ("mens-grooming", "Cologne"),
    "Men's Deodorants & Antiperspirants": ("mens-grooming", "Body & Deodorant"),

    # -- beauty --------------------------------------------------------------
    "Women's Fragrance": ("beauty", "Fragrance"),
    "Eau de Parfum": ("beauty", "Fragrance"),
    "Eau de Toilette": ("beauty", "Fragrance"),
    "Shampoo": ("beauty", "Hair Care"),
    "Conditioner": ("beauty", "Hair Care"),
    "Hair Styling Products": ("beauty", "Hair Care"),
    "Hair Treatments": ("beauty", "Hair Care"),
    "Facial Cleansers": ("beauty", "Skincare"),
    "Facial Serums": ("beauty", "Skincare"),
    "Face Moisturizers": ("beauty", "Skincare"),
    "Sunscreens": ("beauty", "Skincare"),
    "Body Lotions": ("beauty", "Bath & Body"),
    "Body Washes": ("beauty", "Bath & Body"),
    "Body Scrubs": ("beauty", "Bath & Body"),
    "Face Makeup": ("beauty", "Makeup"),
    "Lipstick": ("beauty", "Makeup"),
    "Eyeshadow": ("beauty", "Makeup"),
    "Mascara": ("beauty", "Makeup"),
    "Hair Dryers": ("beauty", "Hair Tools"),
    "Flat Irons": ("beauty", "Hair Tools"),
    "Curling Irons": ("beauty", "Hair Tools"),
    "Nail Polish": ("beauty", "Nails"),
    "Manicure & Pedicure Products": ("beauty", "Nails"),

    # -- health --------------------------------------------------------------
    "Vitamins & Dietary Supplements": ("health", "Vitamins & Supplements"),
    "Multivitamins": ("health", "Vitamins & Supplements"),
    "Protein Powders": ("health", "Vitamins & Supplements"),
    "Fish Oil Supplements": ("health", "Vitamins & Supplements"),
    "Probiotics": ("health", "Vitamins & Supplements"),
    "Knee Braces": ("health", "Knee"),
    "Back Braces": ("health", "Back"),
    "Lumbar Supports": ("health", "Back"),
    "Posture Correctors": ("health", "Back"),
    "Ankle Braces": ("health", "Ankle & Foot"),
    "Shoe Insoles": ("health", "Ankle & Foot"),
    "Wrist Braces": ("health", "Hand & Wrist"),
    "Thumb Supports": ("health", "Hand & Wrist"),
    "Elbow Braces": ("health", "Elbow & Arm"),
    "Shoulder Braces": ("health", "Shoulder & Neck"),
    "Neck Supports": ("health", "Shoulder & Neck"),
    "Compression Socks": ("health", "Compression"),
    "Compression Sleeves": ("health", "Compression"),
    "Grab Bars": ("health", "Daily Living Aids"),
    "Shower Chairs": ("health", "Daily Living Aids"),
    "Reachers & Grabbers": ("health", "Daily Living Aids"),
    "Maternity Support Belts": ("health", "Baby & Nursing"),
    "Essential Oils": ("health", "Aromatherapy & Body Oils"),
    "Essential Oil Diffusers": ("health", "Aromatherapy & Body Oils"),
    "Massage Oils": ("health", "Aromatherapy & Body Oils"),
    "Foam Rollers": ("health", "Fitness & Recovery"),
    "Gua Sha Tools": ("health", "Fitness & Recovery"),
    "Massage Guns": ("health", "Massage & Recovery"),
    "Heating Pads": ("health", "Massage & Recovery"),
    "Electric Toothbrushes": ("health", "Oral Care"),
    "Water Flossers": ("health", "Oral Care"),
    "Teeth Whitening Products": ("health", "Oral Care"),
    "Blood Pressure Monitors": ("health", "Health Monitors"),
    "Thermometers": ("health", "Health Monitors"),
    "Body Weight Scales": ("health", "Health Monitors"),

    # -- baby ----------------------------------------------------------------
    "Strollers": ("baby", "Strollers"),
    "Jogging Strollers": ("baby", "Strollers"),
    "Travel Systems": ("baby", "Strollers"),
    "Car Seats": ("baby", "Car Seats"),
    "Convertible Car Seats": ("baby", "Car Seats"),
    "Booster Car Seats": ("baby", "Car Seats"),
    "Diapers": ("baby", "Diapering"),
    "Baby Wipes": ("baby", "Diapering"),
    "Changing Pads": ("baby", "Diapering"),
    "Diaper Bags": ("baby", "Diapering"),
    "Baby Bottles": ("baby", "Feeding"),
    "High Chairs": ("baby", "Feeding"),
    "Breast Pumps": ("baby", "Feeding"),
    "Baby Formula": ("baby", "Feeding"),
    "Cribs": ("baby", "Nursery"),
    "Crib Mattresses": ("baby", "Nursery"),
    "Nursery Furniture": ("baby", "Nursery"),
    "Baby Carriers": ("baby", "Baby Gear"),
    "Baby Swings": ("baby", "Baby Gear"),
    "Play Yards": ("baby", "Baby Gear"),
    "Baby Bouncers": ("baby", "Baby Gear"),
    "Baby Monitors": ("baby", "Monitors & Safety"),
    "Safety Gates": ("baby", "Monitors & Safety"),
    "Outlet Covers": ("baby", "Monitors & Safety"),

    # -- toys ----------------------------------------------------------------
    "Building Toys": ("toys", "Building Sets"),
    "Magnetic Tiles": ("toys", "Building Sets"),
    "Marble Runs": ("toys", "Building Sets"),
    "Dolls": ("toys", "Dolls & Playsets"),
    "Dollhouses": ("toys", "Dolls & Playsets"),
    "Playsets": ("toys", "Dolls & Playsets"),
    "Action Figures": ("toys", "Action Figures & Vehicles"),
    "Remote & App Controlled Vehicles": ("toys", "Action Figures & Vehicles"),
    "Die-Cast Vehicles": ("toys", "Action Figures & Vehicles"),
    "Board Games": ("toys", "Board Games & Puzzles"),
    "Card Games": ("toys", "Board Games & Puzzles"),
    "Jigsaw Puzzles": ("toys", "Board Games & Puzzles"),
    "Ride-On Toys": ("toys", "Outdoor Play"),
    "Trampolines": ("toys", "Outdoor Play"),
    "Swing Sets": ("toys", "Outdoor Play"),
    "Balance Bikes": ("toys", "Outdoor Play"),
    "Science Kits & Toys": ("toys", "Learning & STEM"),
    "STEM Toys": ("toys", "Learning & STEM"),
    "Microscopes": ("toys", "Learning & STEM"),
    "Stacking Toys": ("toys", "Preschool"),
    "Push & Pull Toys": ("toys", "Preschool"),
    "Shape Sorters": ("toys", "Preschool"),

    # -- sports --------------------------------------------------------------
    "Dumbbells": ("sports", "Home Gym"),
    "Kettlebells": ("sports", "Home Gym"),
    "Weight Benches": ("sports", "Home Gym"),
    "Power Racks & Cages": ("sports", "Home Gym"),
    "Treadmills": ("sports", "Home Gym"),
    "Exercise Bikes": ("sports", "Home Gym"),
    "Mountain Bikes": ("sports", "Cycling"),
    "Road Bikes": ("sports", "Cycling"),
    "Bike Helmets": ("sports", "Cycling"),
    "Bike Locks": ("sports", "Cycling"),
    "Bike Lights": ("sports", "Cycling"),
    "Golf Clubs": ("sports", "Golf"),
    "Golf Balls": ("sports", "Golf"),
    "Golf Rangefinders": ("sports", "Golf"),
    "Golf Bags": ("sports", "Golf"),
    "Basketballs": ("sports", "Team Sports"),
    "Footballs": ("sports", "Team Sports"),
    "Baseball Gloves": ("sports", "Team Sports"),
    "Soccer Balls": ("sports", "Team Sports"),
    "Kayaks": ("sports", "Water Sports"),
    "Stand Up Paddleboards": ("sports", "Water Sports"),
    "Life Jackets": ("sports", "Water Sports"),
    "Sports Fan Jerseys": ("sports", "Fan Shop"),
    "Sports Fan Caps": ("sports", "Fan Shop"),
    "Yoga Mats": ("sports", "Yoga & Recovery"),
    "Resistance Bands": ("sports", "Yoga & Recovery"),

    # -- outdoors ------------------------------------------------------------
    "Tents": ("outdoors", "Camping & Hiking"),
    "Sleeping Bags": ("outdoors", "Camping & Hiking"),
    "Hiking Backpacks": ("outdoors", "Camping & Hiking"),
    "Camping Stoves": ("outdoors", "Camping & Hiking"),
    "Fishing Rods": ("outdoors", "Fishing"),
    "Fishing Reels": ("outdoors", "Fishing"),
    "Tackle Boxes": ("outdoors", "Fishing"),
    "Fishing Lures": ("outdoors", "Fishing"),
    "Trail Cameras": ("outdoors", "Hunting Gear"),
    "Hunting Blinds": ("outdoors", "Hunting Gear"),
    "Camouflage Clothing": ("outdoors", "Hunting Gear"),
    "Coolers": ("outdoors", "Coolers & Drinkware"),
    "Tumblers": ("outdoors", "Coolers & Drinkware"),
    "Water Jugs": ("outdoors", "Coolers & Drinkware"),
    "Pocket Knives": ("outdoors", "Knives & Multi-tools"),
    "Multitools": ("outdoors", "Knives & Multi-tools"),
    "Fixed-Blade Knives": ("outdoors", "Knives & Multi-tools"),
    "Binoculars": ("outdoors", "Optics & Lights"),
    "Headlamps": ("outdoors", "Optics & Lights"),
    "Flashlights": ("outdoors", "Optics & Lights"),
    "Lanterns": ("outdoors", "Optics & Lights"),
    "Hiking Boots": ("outdoors", "Outdoor Clothing & Boots"),
    "Rain Jackets": ("outdoors", "Outdoor Clothing & Boots"),
    "Base Layers": ("outdoors", "Outdoor Clothing & Boots"),

    # -- pets ----------------------------------------------------------------
    "Dog Food": ("pets", "Dog"),
    "Dog Treats": ("pets", "Dog"),
    "Dog Beds": ("pets", "Dog"),
    "Dog Leashes": ("pets", "Dog"),
    "Dog Crates": ("pets", "Dog"),
    "Dog Toys": ("pets", "Dog"),
    "Cat Food": ("pets", "Cat"),
    "Cat Litter": ("pets", "Cat"),
    "Cat Trees & Condos": ("pets", "Cat"),
    "Cat Toys": ("pets", "Cat"),
    "Aquariums": ("pets", "Fish & Aquatic"),
    "Aquarium Filters": ("pets", "Fish & Aquatic"),
    "Fish Food": ("pets", "Fish & Aquatic"),
    "Small Animal Cages": ("pets", "Small Pets"),
    "Small Animal Food": ("pets", "Small Pets"),
    "Bird Cages": ("pets", "Birds"),
    "Wild Bird Feeders": ("pets", "Birds"),
    "Bird Food": ("pets", "Birds"),
    "Terrariums": ("pets", "Reptiles"),
    "Reptile Heat Lamps": ("pets", "Reptiles"),
    "Horse Supplies": ("pets", "Horse & Farm"),
    "Poultry Supplies": ("pets", "Horse & Farm"),
    "Livestock Feed": ("pets", "Horse & Farm"),
    "Flea & Tick Control": ("pets", "Pet Health"),
    "Pet Joint Supplements": ("pets", "Pet Health"),
    "Dog Grooming Supplies": ("pets", "Pet Health"),

    # -- food ----------------------------------------------------------------
    "Potato Chips": ("food", "Snacks"),
    "Protein Bars": ("food", "Snacks"),
    "Nuts & Seeds": ("food", "Snacks"),
    "Jerky": ("food", "Snacks"),
    "Bottled Water": ("food", "Beverages"),
    "Soda": ("food", "Beverages"),
    "Sports Drinks": ("food", "Beverages"),
    "Energy Drinks": ("food", "Beverages"),
    "Ground Coffee": ("food", "Coffee & Tea"),
    "Whole Bean Coffee": ("food", "Coffee & Tea"),
    "Single-Serve Coffee Capsules": ("food", "Coffee & Tea"),
    "Tea": ("food", "Coffee & Tea"),
    "Pasta": ("food", "Pantry"),
    "Pasta Sauces": ("food", "Pantry"),
    "Canned Goods": ("food", "Pantry"),
    "Olive Oils": ("food", "Pantry"),
    "Breakfast Cereals": ("food", "Breakfast"),
    "Oatmeal": ("food", "Breakfast"),
    "Granola": ("food", "Breakfast"),
    "Chocolate": ("food", "Candy"),
    "Gummy Candy": ("food", "Candy"),
    "Chewing Gum": ("food", "Candy"),

    # -- office-school -------------------------------------------------------
    "Pens": ("office-school", "Office Supplies"),
    "Copy & Printing Paper": ("office-school", "Office Supplies"),
    "Notebooks & Writing Pads": ("office-school", "Office Supplies"),
    "Desk Organizers": ("office-school", "Office Supplies"),
    "Kids' Backpacks": ("office-school", "School Supplies"),
    "Binders": ("office-school", "School Supplies"),
    "File Folders": ("office-school", "School Supplies"),
    "Lunch Boxes": ("office-school", "School Supplies"),
    "Office Chairs": ("office-school", "Office Furniture"),
    "Standing Desks": ("office-school", "Office Furniture"),
    "Home Office Desks": ("office-school", "Office Furniture"),
    "Bookcases": ("office-school", "Office Furniture"),
    "Printer Ink & Toner": ("office-school", "Printers & Ink"),
    "Shipping Boxes": ("office-school", "Shipping & Mailing"),
    "Shipping Labels": ("office-school", "Shipping & Mailing"),
    "Packing Tape": ("office-school", "Shipping & Mailing"),

    # -- crafts --------------------------------------------------------------
    "Acrylic Paints": ("crafts", "Arts & Crafts"),
    "Markers": ("crafts", "Arts & Crafts"),
    "Sketchbooks": ("crafts", "Arts & Crafts"),
    "Craft Kits": ("crafts", "Arts & Crafts"),
    "Craft Cutting Machines": ("crafts", "Cutting Machines"),
    "Craft Vinyl": ("crafts", "Cutting Machines"),
    "Sewing Machines": ("crafts", "Sewing & Fabric"),
    "Fabric": ("crafts", "Sewing & Fabric"),
    "Sewing Thread": ("crafts", "Sewing & Fabric"),
    "Yarn": ("crafts", "Yarn & Needlework"),
    "Knitting Needles": ("crafts", "Yarn & Needlework"),
    "Crochet Hooks": ("crafts", "Yarn & Needlework"),
    "Scrapbooking Paper": ("crafts", "Scrapbooking"),
    "Stickers": ("crafts", "Scrapbooking"),
    "Photo Albums": ("crafts", "Scrapbooking"),

    # -- books ---------------------------------------------------------------
    "Literature & Fiction": ("books", "Fiction"),
    "Mystery, Thriller & Suspense": ("books", "Fiction"),
    "Science Fiction & Fantasy": ("books", "Fiction"),
    "Biographies & Memoirs": ("books", "Nonfiction"),
    "History": ("books", "Nonfiction"),
    "Business & Money": ("books", "Nonfiction"),
    "Children's Books": ("books", "Kids' Books"),
    "Board Books": ("books", "Kids' Books"),
    "Cookbooks, Food & Wine": ("books", "Cookbooks"),
    "Religion & Spirituality": ("books", "Religious & Judaica"),
    "Judaica": ("books", "Religious & Judaica"),

    # -- music ---------------------------------------------------------------
    "Acoustic Guitars": ("music", "Musical Instruments"),
    "Electric Guitars": ("music", "Musical Instruments"),
    "Electronic Keyboards": ("music", "Musical Instruments"),
    "Drums & Percussion": ("music", "Musical Instruments"),
    "Ukuleles": ("music", "Musical Instruments"),
    "Microphones": ("music", "Studio & Recording"),
    "Audio Interfaces": ("music", "Studio & Recording"),
    "Studio Monitors": ("music", "Studio & Recording"),
    "Vinyl Records": ("music", "Vinyl & CDs"),
    "Turntables": ("music", "Vinyl & CDs"),
    "CDs & Vinyl": ("music", "Vinyl & CDs"),
    "DJ Controllers": ("music", "DJ Equipment"),
    "DJ Mixers": ("music", "DJ Equipment"),
    "Music Stands": ("music", "Sheet Music & Accessories"),
    "Instrument Cases": ("music", "Sheet Music & Accessories"),
    "Guitar Strings": ("music", "Sheet Music & Accessories"),

    # -- collectibles-art ----------------------------------------------------
    "Sports Trading Cards": ("collectibles-art", "Trading Cards"),
    "Collectible Card Games": ("collectibles-art", "Trading Cards"),
    "Autographed Sports Memorabilia": ("collectibles-art", "Sports Memorabilia"),
    "Display Cases": ("collectibles-art", "Sports Memorabilia"),
    "Collectible Coins": ("collectibles-art", "Coins & Currency"),
    "Bullion": ("collectibles-art", "Coins & Currency"),
    "Collectible Paper Money": ("collectibles-art", "Coins & Currency"),
    "Model Kits": ("collectibles-art", "Models & Kits"),
    "Model Trains": ("collectibles-art", "Models & Kits"),
    "Comic Books": ("collectibles-art", "Comics & Figures"),
    "Collectible Statues": ("collectibles-art", "Comics & Figures"),
    "Collectible Figures": ("collectibles-art", "Comics & Figures"),
    "Posters & Prints": ("collectibles-art", "Wall Art & Prints"),
    "Framed Art": ("collectibles-art", "Wall Art & Prints"),

    # -- travel --------------------------------------------------------------
    "Carry-On Luggage": ("travel", "Luggage"),
    "Checked Luggage": ("travel", "Luggage"),
    "Luggage Sets": ("travel", "Luggage"),
    "Packing Organizers": ("travel", "Travel Accessories"),
    "Travel Pillows": ("travel", "Travel Accessories"),
    "Travel Adapters": ("travel", "Travel Accessories"),
    "Travel Duffel Bags": ("travel", "Backpacks & Duffels"),
    "Travel Backpacks": ("travel", "Backpacks & Duffels"),

    # -- business-industrial -------------------------------------------------
    "Wet-Dry Vacuums": ("business-industrial", "Shop Equipment"),
    "Air Compressors": ("business-industrial", "Shop Equipment"),
    "Workbenches": ("business-industrial", "Shop Equipment"),
    "Respirators": ("business-industrial", "Safety & PPE"),
    "Hearing Protection": ("business-industrial", "Safety & PPE"),
    "Hand Trucks": ("business-industrial", "Material Handling"),
    "Dollies": ("business-industrial", "Material Handling"),
    "Casters": ("business-industrial", "Material Handling"),
}

# Amazon's top-level stores. These answer a DEPARTMENT and nothing more, so a
# product placed by one of these gets an empty subcategory and sits on the
# front of its department page. Ambiguous roots are deliberately absent -- see
# the module docstring.
ROOTS = {
    # Live data: Clinique For Men shave cream AND face moisturiser under the
    # same node, so it names the department and not a shelf.
    "Men's Grooming": "mens-grooming",
    "Electronics": "electronics",
    "Computers & Accessories": "computers",
    "Video Games": "videogames",
    "Appliances": "appliances",
    "Home & Kitchen": "home",
    "Automotive": "auto",
    "Beauty & Personal Care": "beauty",
    "Baby Products": "baby",
    "Toys & Games": "toys",
    "Pet Supplies": "pets",
    "Grocery & Gourmet Food": "food",
    "Office Products": "office-school",
    "Arts, Crafts & Sewing": "crafts",
    "Books": "books",
    "Musical Instruments": "music",
    "Luggage & Travel Gear": "travel",
    "Cell Phones & Accessories": "electronics",
}

# Not stock for us. category_tree.py: "Amazon pays 0% on gift cards too, flat,
# so Amazon gift cards are a service to the reader and never income -- do not
# count them as stock."

# Nodes that are real in Amazon's tree but say nothing about what the product
# IS: merchandising shelves, seasonal deal pages, brand stores, and outright
# junk. They must never go in DROP, because a product whose only recognised
# node is "Premium Beauty" would then be deleted instead of held. lookup()
# reports them as noise so the placer skips them and the unmapped report stops
# calling them missing shelves. Taken from the 19 Dec live response.
NOISE = {
    # merchandising and seasonal
    "Premium Beauty", "Customers' Most-Loved: Beauty",
    "Customers' Most-Loved Beauty", "Most-loved beauty deals",
    "Deals on premium beauty", "Premium Cyber Monday Beauty deals",
    "Amazon.com: 15% off Professional Skin Care", "New Year Beauty",
    "Beauty New Arrivals", "Top sellers Women's", "Top sellers Women's Test",
    # brand stores
    "Clinique", "NASSIF MD", "It Cosmetics", "Bioderma",
    "Bumble and bumble.", "Lab Series",
    # junk that leaked into the live feed
    "Test Color", "935e7a06-ca2b-4ddf-a94d-320834cbcb3b_9701",
}

DROP = {
    "Gift Cards",
    "Gift Cards by Occasion",
    "Amazon Gift Cards",
}

# ------------------------------------------------------------------- lookups

_SHELF_BY_KEY = {}
_ROOT_BY_KEY = {}
_DROP_BY_KEY = {}
_NOISE_BY_KEY = {}


def _build():
    for src, dest in ((SHELVES, _SHELF_BY_KEY), (ROOTS, _ROOT_BY_KEY)):
        for name, value in src.items():
            k = key(name)
            if k in dest and dest[k] != value:
                raise SystemExit(
                    "amazon_browse_nodes: %r is mapped twice, to %r and %r"
                    % (name, dest[k], value))
            dest[k] = value
    for name in DROP:
        _DROP_BY_KEY[key(name)] = name
    for name in NOISE:
        _NOISE_BY_KEY[key(name)] = name
    # A name cannot be both a shelf and noise: that would silently stop
    # placing something we do have a home for.
    clash = (set(_NOISE_BY_KEY) & set(_SHELF_BY_KEY)) | (set(_NOISE_BY_KEY) & set(_ROOT_BY_KEY))
    if clash:
        raise SystemExit("amazon_browse_nodes: in NOISE and a real mapping at "
                         "once: " + ", ".join(sorted(clash)))
    both = set(_SHELF_BY_KEY) & set(_ROOT_BY_KEY)
    if both:
        raise SystemExit("amazon_browse_nodes: in SHELVES and ROOTS at once: "
                         + ", ".join(sorted(both)))


_build()


def lookup(name):
    """What this browse node name means to us.

    Returns one of:
        ("shelf", (department slug, subcategory name))
        ("department", department slug)
        ("drop", the canonical name)
        ("noise", the canonical name)  -- real node, says nothing about the
                                          product; skip it, do not drop it
        None  -- we have no home for it; the caller must hold and report it.
    """
    k = key(name)
    if k in _SHELF_BY_KEY:
        return ("shelf", _SHELF_BY_KEY[k])
    if k in _ROOT_BY_KEY:
        return ("department", _ROOT_BY_KEY[k])
    if k in _DROP_BY_KEY:
        return ("drop", _DROP_BY_KEY[k])
    if k in _NOISE_BY_KEY:
        return ("noise", _NOISE_BY_KEY[k])
    return None


def validate(tree_module):
    """Every row must name a department and a shelf the tree already has.

    Returns a list of complaints; empty means the table fits the tree. Both
    scripts call this before they do anything, and refuse to run if it is not
    empty, because a shelf the tree does not have would make the department
    page refuse the product and the gate refuse the push.
    """
    depts, subs = tree_module.index()
    bad = []
    for name, (d, s) in sorted(SHELVES.items()):
        if d not in depts:
            bad.append("%s -> department %r is not in the tree" % (name, d))
        elif (d, s) not in subs:
            bad.append("%s -> %s / %s is not a shelf in the tree" % (name, d, s))
    for name, d in sorted(ROOTS.items()):
        if d not in depts:
            bad.append("%s -> department %r is not in the tree" % (name, d))
    return bad


def reach(tree_module):
    """(shelves this table can reach, shelves it cannot) as sorted lists."""
    reached = set(SHELVES.values())
    everything = {(d["slug"], s["name"])
                  for d in tree_module.TREE for s in d["subcategories"]}
    return sorted(reached & everything), sorted(everything - reached)
