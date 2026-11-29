from datetime import UTC, datetime, timedelta
from decimal import Decimal

from generator.context import CHICAGO, Ctx

STORY_WEIGHT = 0.5

STORY_PRODUCTS = [
    (6, "Linen Summer Dress", "Lightweight A-line summer dress in breathable linen.", Decimal("59.90"),
     {"material": "linen", "care": "hand wash cold", "fit": "regular", "season": "summer"},
     [({"color": "aqua-blue", "size": size}, f"AQU-{size}", "blue", Decimal(0)) for size in ["XS", "S", "M", "L", "XL"]]
     + [({"color": "coral", "size": size}, f"CRL-{size}", "red", Decimal(5)) for size in ["S", "M", "L"]],
     [6, 4, 3, 12, 8, 9, 0, 2]),
    (9, "Aero ANC Wireless Headphones", "Over-ear wireless headphones with active noise cancelling.", Decimal("199.00"),
     {"battery_life_h": 30, "connectivity": "bluetooth", "bluetooth_version": "5.3", "weight_g": 250, "noise_cancelling": True},
     [({"color": "black"}, "BLK", "black", Decimal(0)), ({"color": "navy"}, "NVY", "blue", Decimal(0))],
     [4, 25]),
    (11, "Glazed Ceramic Vase", "Hand-glazed stoneware vase for fresh or dried flowers.", Decimal("48.00"),
     {"dimensions_cm": {"h": 30, "w": 15, "d": 15}, "material": "ceramic", "ceramic_type": "stoneware", "weight_g": 1200, "care": "wipe with a damp cloth"},
     [({}, "", None, Decimal(0))],
     [7]),
    (14, "Cast Iron Skillet", "Pre-seasoned cast iron skillet for stovetop and oven.", Decimal("34.50"),
     {"material": "cast iron", "capacity_l": 2.5, "dishwasher_safe": False, "weight_g": 2300},
     [({"diameter_cm": 25}, "25", None, Decimal(0)), ({"diameter_cm": 30}, "30", None, Decimal(8))],
     [18, 2]),
    (17, "Designing Data Systems", "A practical guide to databases and distributed systems.", Decimal("39.99"),
     {"author": "J. Doe", "isbn": "9780000000005", "pages": 560, "language": "en"},
     [({"format": "paperback"}, "PB", None, Decimal(0)), ({"format": "hardcover"}, "HC", None, Decimal(15))],
     [40, 9]),
]

ADDRESS = {
    "recipient_name": "Sarah Miller", "line1": "5801 S Ellis Ave", "line2": "Apt 2B", "city": "Chicago",
    "state": "IL", "postal_code": "60637", "country": "US", "is_default": True,
}

# (days after sign-up, row)
PAYMENT_METHODS = [
    (0, {"type": "CARD", "provider": "stripe", "provider_token": "pm_1QsarahVisa4242", "brand": "VISA", "last4": "4242", "exp_month": 8}),
    (60, {"type": "BANK_ACCOUNT", "provider": "stripe", "provider_token": "ba_1QsarahChase6789", "brand": "Chase", "last4": "6789", "exp_month": None}),
]

# (days ago, Chicago time of checkout, shipping_option_id, payment_method_id, status, [(sku, quantity, minutes before checkout, device)])
ORDERS = [
    (330, (20, 10), 4, 1, "DELIVERED", [("TEC-5-PB", 1, 35, "LAPTOP"), ("CKW-4-25", 1, 20, "LAPTOP")]),
    (250, (21, 30), 1, 1, "DELIVERED", [("HPH-2-BLK", 1, 25, "TABLET")]),
    (170, (13, 15), 1, 2, "DELIVERED", [("VAS-3", 1, 15, "MOBILE")]),
    (95, (9, 40), 3, 1, "DELIVERED", [("CKW-4-30", 1, 10, "DESKTOP")]),
    (40, (19, 5), 2, 1, "DELIVERED", [("HPH-2-NVY", 1, 300, "TABLET"), ("DRS-1-AQU-M", 1, 30, "LAPTOP"), ("VAS-3", 1, 12, "LAPTOP")]),
    (6, (12, 50), 1, 2, "SHIPPED", [("TEC-5-HC", 1, 20, "MOBILE")]),
]

# (status, days ago, Chicago time of the last change, [(sku, quantity, minutes before the last change, device)])
CARTS = [
    ("ABANDONED", 18, (22, 40), [("DRS-1-CRL-M", 1, 25, "MOBILE")]),
    ("ACTIVE", 1, (21, 15), [("VAS-3", 1, 1500, "TABLET"), ("CKW-4-25", 1, 0, "LAPTOP")]),
]

# (index into ORDERS, type, reason, sku, quantity, exchange sku, days after the order, days to complete)
RETURNS = [
    (1, "REFUND", "Changed my mind", "HPH-2-BLK", 1, None, 10, 8),
    (4, "EXCHANGE", "Too small", "DRS-1-AQU-M", 1, "DRS-1-AQU-L", 12, 8),
]
EXCHANGE_AFTER_DAYS = 2

# (days ago, Chicago time, device, term, sub category the clicked result comes from)
SEARCHES = [
    (45, (14, 0), "TABLET", "summer dress", 6),
    (42, (19, 30), "LAPTOP", "linen dress", 6),
    (28, (13, 10), "TABLET", "summer dress", 6),
    (25, (20, 15), "TABLET", "wireless headphones", 9),
    (20, (8, 30), "LAPTOP", "noise cancelling headphones", 9),
    (14, (15, 45), "DESKTOP", "summer dress", 6),
    (12, (1, 40), "MOBILE", "wireless headphones", 9),
    (9, (2, 50), "MOBILE", "noise cancelling headphones", 9),
    (7, (10, 20), "TABLET", "ceramic vase", 11),
    (5, (16, 30), "LAPTOP", "cast iron skillet", 14),
    (3, (21, 5), "LAPTOP", "wireless headphones", 9),
]


def local(ctx: Ctx, days: int, hour: int, minute: int) -> datetime:
    day = (ctx.now - timedelta(days=days)).astimezone(CHICAGO)
    return min(datetime(day.year, day.month, day.day, hour, minute, tzinfo=CHICAGO).astimezone(UTC), ctx.now)
