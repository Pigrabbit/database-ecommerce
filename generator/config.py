from decimal import Decimal

SEED = 53001
VOLUMES = {
    "users": 11_000,
    "products": 5_500,
    "orders": 110_000,
    "abandoned_carts": 25_000,
    "active_carts": 3_000,
    "events": 550_000,
}
MINIMUMS = {"users": 10_000, "products": 5_000, "orders": 100_000, "events": 500_000}

SARAH_ID = 1
SARAH_NAME = "Sarah Miller"
SARAH_EMAIL = "sarah@example.com"

MYSQL_TABLES = [
    "users", "address", "payment_method", "category", "return_policy", "product", "product_variant",
    "cart", "cart_item", "shipping_option", "tax_rate", "orders", "order_item", "payment", "shipment",
    "shipment_item", "order_status_history", "shipment_status_history", "return_request", "return_item",
    "refund", "return_status_history", "notification",
]

CATEGORIES = [
    (1, "fashion", None), (2, "electronics", None), (3, "home décor", None), (4, "kitchen", None), (5, "books", None),
    (6, "dresses", 1), (7, "tops", 1), (8, "outerwear", 1),
    (9, "headphones", 2), (10, "speakers", 2),
    (11, "vases", 3), (12, "wall art", 3), (13, "lighting", 3),
    (14, "cookware", 4), (15, "utensils", 4),
    (16, "fiction", 5), (17, "technology", 5),
]
PARENT = {cid: parent for cid, _, parent in CATEGORIES}
CATEGORY_NAME = {cid: name for cid, name, _ in CATEGORIES}
SUBCATEGORY_SHARE = {6: 12, 7: 10, 8: 8, 9: 15, 10: 10, 11: 7, 12: 6, 13: 7, 14: 8, 15: 7, 16: 6, 17: 4}

RETURN_POLICIES = {
    1: (30, Decimal("0.0000")),
    2: (15, Decimal("0.1500")),
    3: (30, Decimal("0.1000")),
    4: (30, Decimal("0.0000")),
    5: (14, Decimal("0.0000")),
}

SHIPPING_OPTIONS = {
    1: ("Standard", Decimal("5.99"), 5, 7, True),
    2: ("Expedited", Decimal("12.99"), 2, 3, True),
    3: ("Overnight", Decimal("24.99"), 1, 1, True),
    4: ("Economy", Decimal("3.99"), 7, 10, False),
}

TAX_RATES = {
    state: Decimal(rate) for state, rate in {
        "AL": "0.0400", "AK": "0.0000", "AZ": "0.0560", "AR": "0.0650", "CA": "0.0725", "CO": "0.0290",
        "CT": "0.0635", "DE": "0.0000", "DC": "0.0600", "FL": "0.0600", "GA": "0.0400", "HI": "0.0400",
        "ID": "0.0600", "IL": "0.0625", "IN": "0.0700", "IA": "0.0600", "KS": "0.0650", "KY": "0.0600",
        "LA": "0.0445", "ME": "0.0550", "MD": "0.0600", "MA": "0.0625", "MI": "0.0600", "MN": "0.0688",
        "MS": "0.0700", "MO": "0.0423", "MT": "0.0000", "NE": "0.0550", "NV": "0.0685", "NH": "0.0000",
        "NJ": "0.0663", "NM": "0.0488", "NY": "0.0400", "NC": "0.0475", "ND": "0.0500", "OH": "0.0575",
        "OK": "0.0450", "OR": "0.0000", "PA": "0.0600", "RI": "0.0700", "SC": "0.0600", "SD": "0.0420",
        "TN": "0.0700", "TX": "0.0625", "UT": "0.0610", "VT": "0.0600", "VA": "0.0530", "WA": "0.0650",
        "WV": "0.0600", "WI": "0.0500", "WY": "0.0400",
    }.items()
}

DEVICES = {"MOBILE": 40, "DESKTOP": 25, "LAPTOP": 25, "TABLET": 10}
CARD_BRANDS = ["VISA", "MASTERCARD", "AMEX", "DISCOVER"]
BANKS = ["Chase", "Bank of America", "Wells Fargo", "Citibank", "U.S. Bank", "PNC", "Capital One"]
CARRIERS = ["UPS", "FEDEX", "USPS"]
CLICK_SOURCES = ["category", "recently_viewed", "recommendation"]

SIZES = ["XS", "S", "M", "L", "XL"]
FASHION_COLORS = [
    ("black", "BLK", "black"), ("white", "WHT", "white"), ("charcoal", "CHR", "gray"), ("heather gray", "HGR", "gray"),
    ("navy", "NVY", "blue"), ("aqua-blue", "AQU", "blue"), ("denim", "DNM", "blue"), ("cobalt", "CBT", "blue"),
    ("burgundy", "BRG", "red"), ("coral", "CRL", "red"), ("olive", "OLV", "green"), ("sage", "SAG", "green"),
    ("mustard", "MST", "yellow"), ("blush", "BLS", "pink"), ("lavender", "LAV", "purple"), ("camel", "CML", "brown"),
    ("chocolate", "CHC", "brown"), ("beige", "BEG", "beige"), ("ivory", "IVR", "beige"),
]
DEVICE_COLORS = [
    ("black", "BLK", "black"), ("white", "WHT", "white"), ("silver", "SLV", "gray"), ("navy", "NVY", "blue"),
    ("midnight blue", "MBL", "blue"), ("red", "RED", "red"), ("rose", "ROS", "pink"), ("sage", "SAG", "green"),
]

SUBCATEGORIES = {
    6: ("DRS", (30, 180), ["Linen", "Floral", "Pleated", "Satin", "Cotton", "Knit", "Tiered", "Ruffled", "Smocked", "Velvet"],
        ["Summer Dress", "Midi Dress", "Maxi Dress", "Slip Dress", "Shirt Dress", "Wrap Dress", "Shift Dress"]),
    7: ("TOP", (15, 90), ["Classic", "Relaxed", "Cropped", "Striped", "Oversized", "Ribbed", "Silk", "Linen", "Organic Cotton"],
        ["T-Shirt", "Blouse", "Tank Top", "Sweater", "Cardigan", "Polo", "Turtleneck", "Camisole"]),
    8: ("OUT", (60, 350), ["Quilted", "Wool", "Waterproof", "Denim", "Leather", "Puffer", "Lightweight", "Sherpa-Lined", "Packable"],
        ["Jacket", "Coat", "Parka", "Blazer", "Vest", "Anorak", "Bomber"]),
    9: ("HPH", (29, 399), ["Aero", "Pulse", "Nova", "Echo", "Studio", "Drift", "Halo", "Vibe", "Orbit", "Zen"],
        ["ANC Wireless Headphones", "Wireless Earbuds", "Over-Ear Headphones", "Sport Earbuds", "On-Ear Headphones", "Noise Cancelling Earbuds"]),
    10: ("SPK", (39, 499), ["Aero", "Pulse", "Nova", "Echo", "Studio", "Drift", "Halo", "Vibe", "Orbit", "Zen"],
         ["Portable Speaker", "Bluetooth Speaker", "Smart Speaker", "Soundbar", "Bookshelf Speakers", "Waterproof Speaker"]),
    11: ("VAS", (18, 150), ["Glazed", "Speckled", "Hand-Thrown", "Fluted", "Minimalist", "Amphora", "Ribbed", "Frosted", "Matte"],
         ["Vase", "Bud Vase", "Floor Vase", "Table Vase"]),
    12: ("ART", (25, 300), ["Abstract", "Botanical", "Coastal", "Mid-Century", "Monochrome", "Vintage Map", "Watercolor", "Geometric"],
         ["Canvas Print", "Framed Print", "Poster", "Wall Tapestry", "Metal Wall Art"]),
    13: ("LGT", (35, 400), ["Rattan", "Brass", "Arc", "Mushroom", "Pleated", "Industrial", "Globe", "Paper", "Marble"],
         ["Table Lamp", "Floor Lamp", "Pendant Light", "Desk Lamp", "Wall Sconce"]),
    14: ("CKW", (25, 350), ["Cast Iron", "Stainless Steel", "Nonstick", "Enameled", "Carbon Steel", "Copper Core", "Tri-Ply"],
         ["Skillet", "Saucepan", "Dutch Oven", "Stock Pot", "Sauté Pan", "Wok", "Grill Pan"]),
    15: ("UTN", (6, 60), ["Bamboo", "Silicone", "Olive Wood", "Stainless", "Walnut", "Heat-Resistant", "Acacia"],
         ["Spatula", "Ladle", "Whisk", "Tongs", "Utensil Set", "Slotted Spoon", "Serving Spoons"]),
    16: ("FIC", (9, 30), ["The Silent", "The Last", "A Distant", "The Hidden", "The Winter", "The Glass", "The Midnight", "The Salt"],
         ["Orchard", "Lighthouse", "River", "Garden", "Kingdom", "Harbor", "Letters", "Station", "Archive"]),
    17: ("TEC", (25, 70), ["Designing", "Practical", "Modern", "Understanding", "Mastering", "Scaling", "Learning", "Effective"],
         ["Data Systems", "Databases", "Distributed Systems", "Python", "SQL", "Graph Algorithms", "Machine Learning", "System Design"]),
}

SEARCH_TERMS = {
    6: ["summer dress", "midi dress", "linen dress", "maxi dress", "blue dress"],
    7: ["white t-shirt", "silk blouse", "cardigan", "striped shirt"],
    8: ["rain jacket", "wool coat", "puffer jacket", "denim jacket"],
    9: ["wireless headphones", "noise cancelling headphones", "earbuds", "sport earbuds"],
    10: ["bluetooth speaker", "soundbar", "portable speaker"],
    11: ["ceramic vase", "glass vase", "bud vase"],
    12: ["canvas print", "botanical poster", "framed art"],
    13: ["table lamp", "floor lamp", "pendant light"],
    14: ["cast iron skillet", "dutch oven", "nonstick pan"],
    15: ["spatula", "utensil set", "whisk"],
    16: ["mystery novel", "fantasy books", "bestseller fiction"],
    17: ["python book", "database book", "system design"],
}

RETURN_REASONS = {
    "REFUND": ["Changed my mind", "Arrived damaged", "Not as described", "Does not match my room", "Better price elsewhere", "Poor quality"],
    "EXCHANGE": ["Too small", "Too large", "Wrong color", "Defective", "Prefer a different size"],
}

CHICAGO_HOUR_WEIGHTS = [1, 0.6, 0.4, 0.3, 0.3, 0.5, 1, 1.5, 2, 2.2, 2.3, 2.5, 2.8, 2.6, 2.4, 2.4, 2.6, 3, 3.6, 4, 4, 3.6, 2.8, 1.8]


def volumes(scale: float) -> dict[str, int]:
    return {name: max(1, round(base * scale)) for name, base in VOLUMES.items()}
