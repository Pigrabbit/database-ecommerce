from bisect import bisect_right
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from itertools import accumulate
from random import Random

from generator.config import (
    CATEGORY_NAME, DEVICE_COLORS, FASHION_COLORS, PARENT, SIZES, SUBCATEGORIES, SUBCATEGORY_SHARE,
)
from generator.context import Ctx

POPULARITY_EXPONENT = 0.7
LOW_STOCK_SHARE = 0.10


@dataclass(slots=True, eq=False)
class Variant:
    variant_id: int
    product: "Product"
    price: Decimal


@dataclass(slots=True, eq=False)
class Product:
    product_id: int
    category_id: int
    created_at: datetime
    weight: float
    variants: list[Variant] = field(default_factory=list)

    @property
    def top_id(self) -> int:
        return PARENT[self.category_id]


class Pool:
    def __init__(self, products: list[Product]):
        self.products = products
        self.created = [p.created_at for p in products]
        self.cum = list(accumulate(p.weight for p in products))

    def pick(self, rng: Random, t: datetime) -> Product:
        n = max(1, bisect_right(self.created, t))
        i = bisect_right(self.cum, rng.random() * self.cum[n - 1])
        return self.products[min(i, n - 1)]


@dataclass
class Catalog:
    products: list[Product]
    variants: list[Variant]
    pool: Pool
    by_sub: dict[int, Pool]
    companions: list[Product]
    rows: dict[str, list[dict]]


def price(ctx: Ctx, lo: int, hi: int) -> Decimal:
    return Decimal(f"{ctx.rng.randint(lo, hi - 1)}.{ctx.rng.choice(['99', '90', '00', '50'])}")


def fashion(ctx: Ctx, noun: str) -> tuple:
    rng = ctx.rng
    material = rng.choice(["linen", "cotton", "silk", "wool", "polyester", "viscose", "denim", "cashmere"])
    fit = rng.choice(["slim", "regular", "relaxed", "oversized"])
    season = rng.choice(["spring", "summer", "fall", "winter", "all-season"])
    attributes = {
        "material": material,
        "care": rng.choice(["hand wash cold", "machine wash cold", "machine wash warm", "dry clean only"]),
        "fit": fit,
        "season": season,
    }
    colors = rng.sample(FASHION_COLORS, rng.choices([1, 2, 3], weights=[3, 4, 3])[0])
    first = rng.randint(0, 3)
    sizes = SIZES[first:rng.randint(first + 1, len(SIZES))]
    options = []
    for i, (color, code, family) in enumerate(colors):
        delta = Decimal(0) if i == 0 else Decimal(rng.choice([0, 0, 5]))
        options += [({"color": color, "size": size}, f"{code}-{size}", family, delta) for size in sizes]
    description = f"{fit.capitalize()}-fit {noun.lower()} in {material}, made for {season}."
    return attributes, options, description


def electronics(ctx: Ctx, noun: str, headphones: bool) -> tuple:
    rng = ctx.rng
    attributes = {}
    if rng.random() < 0.85:
        battery = rng.randint(8, 60)
        attributes |= {"battery_life_h": battery, "connectivity": "bluetooth", "bluetooth_version": rng.choice(["5.0", "5.1", "5.2", "5.3"])}
        description = f"{noun} with up to {battery} hours of battery life."
    else:
        attributes["connectivity"] = "wired"
        description = f"Wired {noun.lower()} with a detachable cable."
    attributes["weight_g"] = rng.randint(150, 400) if headphones else rng.randint(300, 4000)
    if headphones:
        attributes["noise_cancelling"] = rng.random() < 0.5
    colors = rng.sample(DEVICE_COLORS, rng.choices([1, 2, 3], weights=[3, 4, 3])[0])
    options = [({"color": color}, code, family, Decimal(0) if i == 0 else Decimal(rng.choice([0, 0, 10])))
               for i, (color, code, family) in enumerate(colors)]
    return attributes, options, description


def home_decor(ctx: Ctx, sub: int, noun: str) -> tuple:
    rng = ctx.rng
    materials = {11: ["ceramic", "glass"], 12: ["canvas", "paper", "metal"], 13: ["brass", "rattan", "ceramic", "marble", "paper"]}
    material = rng.choice(materials[sub])
    attributes = {"dimensions_cm": {"h": rng.randint(10, 120), "w": rng.randint(10, 90), "d": rng.randint(2, 40)}, "material": material}
    if sub == 11 and material == "ceramic":
        attributes["ceramic_type"] = rng.choice(["stoneware", "porcelain", "earthenware"])
    attributes["weight_g"] = rng.randint(200, 6000)
    attributes["care"] = rng.choice(["wipe with a damp cloth", "dust regularly", "spot clean only"])
    return attributes, [({}, "", None, Decimal(0))], f"{noun} in {material}."


def kitchen(ctx: Ctx, sub: int, noun: str) -> tuple:
    rng = ctx.rng
    if sub == 14:
        material = rng.choice(["cast iron", "stainless steel", "aluminum", "carbon steel", "enameled cast iron"])
        attributes = {"material": material, "capacity_l": round(rng.uniform(1, 8), 1)}
        diameters = sorted(rng.sample([20, 24, 26, 28, 30], rng.randint(1, 3)))
        options = [({"diameter_cm": d}, str(d), None, Decimal(4 * i)) for i, d in enumerate(diameters)]
    else:
        material = rng.choice(["bamboo", "silicone", "olive wood", "stainless steel", "walnut", "nylon"])
        attributes = {"material": material}
        options = [({}, "", None, Decimal(0))]
    attributes["dishwasher_safe"] = rng.random() < 0.6
    attributes["weight_g"] = rng.randint(50, 6000) if sub == 14 else rng.randint(30, 600)
    return attributes, options, f"{noun} made of {material}."


def book(ctx: Ctx, product_id: int, authors: list[str]) -> tuple:
    rng = ctx.rng
    attributes = {
        "author": rng.choice(authors),
        "isbn": f"978{product_id:010d}",
        "pages": rng.randint(120, 900),
        "language": "en" if rng.random() < 0.95 else "es",
    }
    options = [({"format": "paperback"}, "PB", None, Decimal(0))]
    if rng.random() < 0.5:
        options.append(({"format": "hardcover"}, "HC", None, Decimal(15)))
    return attributes, options, f"A book by {attributes['author']}, {attributes['pages']} pages."


def created_times(ctx: Ctx, n: int) -> list[datetime]:
    rng = ctx.rng
    early, mid = ctx.open, ctx.start + timedelta(days=60)
    times = []
    for _ in range(n):
        r = rng.random()
        lo, hi = (ctx.start, early) if r < 0.3 else (early, mid) if r < 0.85 else (mid, ctx.now - timedelta(days=7))
        times.append(ctx.between(lo, hi))
    return sorted(times)


def pick_companions(products: list[Product], open_at: datetime) -> list[Product]:
    def ranked(sub: int) -> list[Product]:
        return sorted((p for p in products if p.category_id == sub), key=lambda p: (p.created_at > open_at, -p.weight))
    speakers, tech = ranked(10), ranked(17)
    picks = speakers[:1] + tech[:1] + speakers[1:2]
    rest = sorted((p for p in products if p.category_id != 9 and p not in picks), key=lambda p: (p.created_at > open_at, -p.weight))
    return (picks + rest)[:3]


def build_catalog(ctx: Ctx) -> Catalog:
    rng = ctx.rng
    n = ctx.volumes["products"]
    authors = [ctx.fake.name() for _ in range(max(20, n // 20))]
    subs = rng.choices(list(SUBCATEGORY_SHARE), weights=list(SUBCATEGORY_SHARE.values()), k=n)
    ranks = list(range(1, n + 1))
    rng.shuffle(ranks)
    rows = {"product": [], "product_variant": [], "products": []}
    products, variants = [], []
    for product_id, (sub, created_at, rank) in enumerate(zip(subs, created_times(ctx, n), ranks), 1):
        prefix, (lo, hi), adjectives, nouns = SUBCATEGORIES[sub]
        adjective, noun = rng.choice(adjectives), rng.choice(nouns)
        name = f"{adjective} {noun}"
        top = PARENT[sub]
        if top == 1:
            attributes, options, description = fashion(ctx, noun)
        elif top == 2:
            attributes, options, description = electronics(ctx, noun, sub == 9)
        elif top == 3:
            attributes, options, description = home_decor(ctx, sub, noun)
        elif top == 4:
            attributes, options, description = kitchen(ctx, sub, noun)
        else:
            attributes, options, description = book(ctx, product_id, authors)
        base = price(ctx, lo, hi)
        product = Product(product_id, sub, created_at, rank ** -POPULARITY_EXPONENT)
        docs = []
        for opts, suffix, family, delta in options:
            variant = Variant(len(variants) + 1, product, base + delta)
            sku = f"{prefix}-{product_id}" + (f"-{suffix}" if suffix else "")
            stock = rng.randint(0, 4) if rng.random() < LOW_STOCK_SHARE else rng.randint(5, 250)
            rows["product_variant"].append({"variant_id": variant.variant_id, "product_id": product_id, "sku": sku, "price": variant.price, "stock_qty": stock})
            doc = {"variant_id": variant.variant_id, "sku": sku, "price": variant.price}
            if family:
                doc["color_family"] = family
            doc["options"] = opts
            docs.append(doc)
            product.variants.append(variant)
            variants.append(variant)
        base_price = min(v.price for v in product.variants)
        rows["product"].append({"product_id": product_id, "category_id": sub, "name": name, "base_price": base_price, "created_at": created_at})
        rows["products"].append({
            "_id": product_id, "category_id": sub, "category": CATEGORY_NAME[top], "subcategory": CATEGORY_NAME[sub],
            "name": name, "description": description, "base_price": base_price, "attributes": attributes,
            "variants": docs, "created_at": created_at,
        })
        products.append(product)
    by_sub = {sub: Pool([p for p in products if p.category_id == sub]) for sub in SUBCATEGORY_SHARE if any(p.category_id == sub for p in products)}
    return Catalog(products, variants, Pool(products), by_sub, pick_companions(products, ctx.open), rows)
