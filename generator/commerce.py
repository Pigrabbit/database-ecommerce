from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal

from generator import sarah
from generator.catalog import Catalog, Variant
from generator.config import RETURN_POLICIES, RETURN_REASONS, SARAH_ID, SHIPPING_OPTIONS, TAX_RATES
from generator.context import Ctx, money
from generator.people import People, User

ZERO = Decimal("0.00")
COMPANION_ODDS = [0.35, 0.25, 0.15]
RETURN_SHARE = 0.05
REFUND_SHARE = 0.55
TABLES = ["cart", "cart_item", "orders", "order_item", "payment", "return_request", "return_item", "refund"]


@dataclass(slots=True, eq=False)
class CartItem:
    variant: Variant
    quantity: int
    added_at: datetime


@dataclass(slots=True, eq=False)
class Cart:
    cart_id: int
    user_id: int
    device: str
    created_at: datetime
    updated_at: datetime
    items: list[CartItem]


@dataclass(slots=True, eq=False)
class Order:
    order_id: int
    user_id: int
    ordered_at: datetime
    status: str
    shipping_option_id: int
    address: tuple[int, str]
    items: list[tuple[int, int]] = field(default_factory=list)


@dataclass(slots=True, eq=False)
class Return:
    return_id: int
    user_id: int
    status: str
    requested_at: datetime
    completed_at: datetime | None


@dataclass
class Commerce:
    converted: list[Cart]
    open_carts: list[Cart]
    orders: list[Order]
    returns: list[Return]
    sarah: list[tuple[Cart, list[str]]]
    rows: dict[str, list[dict]]


def order_status(ctx: Ctx, ordered_at: datetime) -> str:
    rng = ctx.rng
    age = ctx.now - ordered_at
    if age < timedelta(days=1):
        return rng.choices(["PENDING", "PAID"], weights=[3, 7])[0]
    if rng.random() < 0.02:
        return "CANCELLED"
    if age < timedelta(days=3):
        return rng.choices(["PAID", "PARTIALLY_SHIPPED", "SHIPPED"], weights=[3, 2, 5])[0]
    if age < timedelta(days=10):
        return rng.choice(["SHIPPED", "DELIVERED"])
    return "DELIVERED"


def return_status(ctx: Ctx, requested_at: datetime, refund: bool) -> str:
    rng = ctx.rng
    age = ctx.now - requested_at
    if age < timedelta(days=2):
        return rng.choice(["REQUESTED", "APPROVED"])
    if age < timedelta(days=7):
        return rng.choice(["IN_TRANSIT", "RECEIVED"])
    return "REJECTED" if refund and rng.random() < 0.1 else "COMPLETED"


class Builder:
    def __init__(self, ctx: Ctx, people: People, catalog: Catalog):
        self.ctx = ctx
        self.rng = ctx.rng
        self.people = people
        self.users = {u.user_id: u for u in people.users}
        self.catalog = catalog
        self.rows = {table: [] for table in TABLES}
        self.carts_by_id: dict[int, Cart] = {}
        self.items_by_id: dict[int, dict] = {}
        self.payment_of: dict[int, int] = {}
        self.orders: list[Order] = []
        self.returns: list[Return] = []

    def pick_lines(self, t: datetime, count: int) -> list[tuple[Variant, int]]:
        lines: dict[Variant, int] = {}
        for _ in range(count * 3):
            if len(lines) == count:
                break
            variant = self.rng.choice(self.catalog.pool.pick(self.rng, t).variants)
            lines.setdefault(variant, self.rng.choices([1, 2, 3], weights=[8, 2, 1])[0])
        if any(v.product.category_id == 9 for v in lines):
            for companion, odds in zip(self.catalog.companions, COMPANION_ODDS):
                if companion.created_at <= t and self.rng.random() < odds:
                    lines.setdefault(self.rng.choice(companion.variants), 1)
        return list(lines.items())

    def add_cart(self, user_id: int, status: str, created_at: datetime, updated_at: datetime, lines: list[tuple[Variant, int]],
                 device: str | None = None, added: list[datetime] | None = None) -> Cart:
        cart_id = len(self.rows["cart"]) + 1
        device = device or self.ctx.device()
        added = added or sorted(self.ctx.between(created_at, updated_at) for _ in lines)
        items = [CartItem(variant, quantity, at) for (variant, quantity), at in zip(lines, added)]
        self.rows["cart"].append({"cart_id": cart_id, "user_id": user_id, "status": status, "last_device": device, "created_at": created_at, "updated_at": updated_at})
        for item in items:
            self.rows["cart_item"].append({"cart_id": cart_id, "variant_id": item.variant.variant_id, "quantity": item.quantity, "added_at": item.added_at})
        cart = Cart(cart_id, user_id, device, created_at, updated_at, items)
        self.carts_by_id[cart_id] = cart
        return cart

    def add_order(self, user: User, cart_id: int | None, address: tuple[int, str], shipping_option_id: int, ordered_at: datetime,
                  lines: list[tuple[Variant, int, Decimal]], status: str | None = None, payment_method_id: int | None = None) -> Order:
        order = Order(len(self.rows["orders"]) + 1, user.user_id, ordered_at, status or order_status(self.ctx, ordered_at), shipping_option_id, address)
        rate = TAX_RATES[address[1]]
        subtotal = tax = ZERO
        for variant, quantity, unit_price in lines:
            line_tax = money(unit_price * quantity * rate)
            row = {"order_item_id": len(self.rows["order_item"]) + 1, "order_id": order.order_id, "variant_id": variant.variant_id, "quantity": quantity, "unit_price": unit_price, "tax_amount": line_tax}
            self.rows["order_item"].append(row)
            self.items_by_id[row["order_item_id"]] = row | {"variant": variant}
            order.items.append((row["order_item_id"], quantity))
            subtotal += unit_price * quantity
            tax += line_tax
        fee = SHIPPING_OPTIONS[shipping_option_id][1] if cart_id is not None else ZERO
        self.rows["orders"].append({
            "order_id": order.order_id, "user_id": user.user_id, "cart_id": cart_id, "address_id": address[0],
            "shipping_option_id": shipping_option_id, "order_type": "PURCHASE" if cart_id is not None else "EXCHANGE",
            "status": order.status, "subtotal": subtotal, "tax_amount": tax, "shipping_fee": fee, "total": subtotal + tax + fee,
            "ordered_at": ordered_at,
        })
        if cart_id is not None:
            self.add_payments(user, order.order_id, subtotal + tax + fee, ordered_at, payment_method_id)
        self.orders.append(order)
        return order

    def add_payments(self, user: User, order_id: int, total: Decimal, ordered_at: datetime, method: int | None = None) -> None:
        methods = [method] if method else user.payment_methods
        attempts = ["APPROVED"] if method or self.rng.random() >= 0.02 else ["DECLINED", "APPROVED"]
        for i, status in enumerate(attempts):
            payment_id = len(self.rows["payment"]) + 1
            created_at = self.ctx.clamp(ordered_at + timedelta(seconds=i * 30))
            self.rows["payment"].append({
                "payment_id": payment_id, "order_id": order_id, "payment_method_id": methods[(i + 1) % len(methods)] if status == "DECLINED" else self.rng.choice(methods),
                "amount": total, "status": status, "provider_tx_id": f"pi_{payment_id:010d}{self.ctx.hex(12)}",
                "idempotency_key": f"order-{order_id}-payment-{payment_id}", "created_at": created_at,
                "approved_at": self.ctx.clamp(created_at + timedelta(seconds=self.rng.randint(1, 10))) if status == "APPROVED" else None,
            })
            if status == "APPROVED":
                self.payment_of[order_id] = payment_id

    def shipping_option(self, ordered_at: datetime) -> int:
        legacy = ordered_at < self.ctx.now - timedelta(days=180)
        return self.rng.choices([1, 2, 3, 4], weights=[60, 25, 8, 7 if legacy else 0])[0]

    def purchases(self) -> list[Cart]:
        ctx, rng = self.ctx, self.rng
        buyers = [u for u in self.people.shoppers if u.buys]
        assigned = rng.choices(buyers, weights=[u.weight for u in buyers], k=ctx.volumes["orders"])
        plans = sorted(((ctx.between(u.active_from, ctx.now - timedelta(minutes=2)), u) for u in assigned), key=lambda p: (p[0], p[1].user_id))
        converted = []
        for ordered_at, user in plans:
            created_at = max(user.active_from, ordered_at - timedelta(seconds=rng.randint(300, 3 * 86400)))
            lines = self.pick_lines(created_at, rng.choices([1, 2, 3, 4, 5], weights=[45, 28, 15, 8, 4])[0])
            cart = self.add_cart(user.user_id, "CONVERTED", created_at, ordered_at, lines)
            self.add_order(user, cart.cart_id, rng.choice(user.addresses), self.shipping_option(ordered_at), ordered_at, [(v, q, v.price) for v, q in lines])
            converted.append(cart)
        return converted

    def open_carts(self) -> list[Cart]:
        ctx, rng = self.ctx, self.rng
        shoppers = self.people.shoppers
        carts = []
        for user in rng.choices(shoppers, weights=[u.weight + 0.3 for u in shoppers], k=ctx.volumes["abandoned_carts"]):
            created_at = ctx.between(user.active_from, ctx.now - timedelta(days=1))
            updated_at = ctx.clamp(created_at + timedelta(seconds=rng.randint(600, 2 * 86400)))
            carts.append(self.add_cart(user.user_id, "ABANDONED", created_at, updated_at, self.pick_lines(created_at, rng.randint(1, 4))))
        for user in rng.sample(shoppers, min(len(shoppers), ctx.volumes["active_carts"])):
            recent = max(user.active_from, ctx.now - timedelta(days=30))
            created_at = ctx.between(recent, ctx.now - timedelta(hours=1)) if rng.random() < 0.85 else ctx.between(user.active_from, recent)
            updated_at = ctx.between(created_at, ctx.now - timedelta(minutes=1))
            carts.append(self.add_cart(user.user_id, "ACTIVE", created_at, updated_at, self.pick_lines(created_at, rng.randint(1, 4))))
        return carts

    def add_return(self, order: Order, items: list[dict], quantities: list[int], kind: str, reason: str, shipping_option_id: int | None,
                   requested_at: datetime, status: str, completed_at: datetime | None,
                   exchange_variants: list[Variant] | None = None, exchange_at: datetime | None = None, exchange_status: str | None = None) -> None:
        ctx, rng = self.ctx, self.rng
        refund = kind == "REFUND"
        return_id = len(self.rows["return_request"]) + 1
        exchange_order_id = None
        fee = ZERO
        if refund:
            fee = money(sum((q * item["unit_price"] * RETURN_POLICIES[item["variant"].product.top_id][1] for q, item in zip(quantities, items)), Decimal(0)))
        else:
            lines = [(v, q, ZERO) for v, q in zip(exchange_variants, quantities)]
            exchange_order_id = self.add_order(self.users[order.user_id], None, order.address, 1, exchange_at, lines, exchange_status).order_id
        self.rows["return_request"].append({
            "return_id": return_id, "order_id": order.order_id, "type": kind, "status": status,
            "reason": reason, "return_shipping_option_id": shipping_option_id,
            "return_tracking_number": f"1Z999AA1{return_id:010d}" if shipping_option_id and status != "REQUESTED" else None,
            "restocking_fee": fee, "exchange_order_id": exchange_order_id, "requested_at": requested_at, "completed_at": completed_at,
        })
        for item, quantity, exchange_variant in zip(items, quantities, exchange_variants or [None] * len(items)):
            self.rows["return_item"].append({
                "return_item_id": len(self.rows["return_item"]) + 1, "return_id": return_id, "order_item_id": item["order_item_id"],
                "quantity": quantity, "exchange_variant_id": exchange_variant.variant_id if exchange_variant else None,
            })
        if refund and status in ("RECEIVED", "COMPLETED"):
            gross = sum(q * (item["unit_price"] + item["tax_amount"] / item["quantity"]) for q, item in zip(quantities, items))
            refund_id = len(self.rows["refund"]) + 1
            done = status == "COMPLETED"
            created_at = max(requested_at, completed_at - timedelta(seconds=rng.randint(0, 2 * 86400))) if done else ctx.between(requested_at, ctx.now)
            self.rows["refund"].append({
                "refund_id": refund_id, "return_id": return_id, "payment_id": self.payment_of[order.order_id],
                "amount": money(gross - fee), "status": "COMPLETED" if done else "PENDING",
                "provider_refund_id": f"re_{refund_id:010d}{ctx.hex(12)}" if done else None,
                "created_at": created_at, "completed_at": completed_at,
            })
        self.returns.append(Return(return_id, order.user_id, status, requested_at, completed_at))

    def add_returns(self) -> None:
        ctx, rng = self.ctx, self.rng
        candidates = [o for o in self.orders if o.status == "DELIVERED" and o.user_id != SARAH_ID and rng.random() < RETURN_SHARE]
        for order in candidates:
            refund = rng.random() < REFUND_SHARE
            lines = rng.sample(order.items, min(len(order.items), rng.choice([1, 1, 2]) if refund else 1))
            items = [self.items_by_id[item_id] for item_id, _ in lines]
            window = min(RETURN_POLICIES[item["variant"].product.top_id][0] for item in items)
            latest = min(order.ordered_at + timedelta(days=window), ctx.now - timedelta(hours=1))
            if latest <= order.ordered_at + timedelta(days=3):
                continue
            requested_at = ctx.between(order.ordered_at + timedelta(days=3), latest)
            kind = "REFUND" if refund else "EXCHANGE"
            status = return_status(ctx, requested_at, refund)
            completed_at = ctx.clamp(requested_at + timedelta(seconds=rng.randint(5 * 86400, 12 * 86400))) if status == "COMPLETED" else None
            quantities = [rng.randint(1, item["quantity"]) for item in items]
            exchange_variants = exchange_at = None
            if not refund:
                exchange_variants = [rng.choice([v for v in item["variant"].product.variants if v is not item["variant"]] or [item["variant"]]) for item in items]
                exchange_at = ctx.clamp(requested_at + timedelta(seconds=rng.randint(86400, 3 * 86400)))
            shipping_option_id = 1 if rng.random() < 0.9 else None
            self.add_return(order, items, quantities, kind, rng.choice(RETURN_REASONS[kind]), shipping_option_id,
                            requested_at, status, completed_at, exchange_variants, exchange_at)

    def story_cart(self, status: str, anchor: datetime, lines: list[tuple], skus: dict[str, Variant]) -> tuple[Cart, list[str]]:
        added = [anchor - timedelta(minutes=before) for _, _, before, _ in lines]
        devices = [device for *_, device in lines]
        cart = self.add_cart(SARAH_ID, status, added[0] - timedelta(minutes=2), anchor, [(skus[sku], quantity) for sku, quantity, _, _ in lines], devices[-1], added)
        return cart, devices

    def sarah(self) -> list[tuple[Cart, list[str]]]:
        ctx = self.ctx
        user = self.users[SARAH_ID]
        story_ids = {p.product_id for p in self.catalog.products[: len(sarah.STORY_PRODUCTS)]}
        skus = {row["sku"]: self.catalog.variants[row["variant_id"] - 1] for row in self.catalog.rows["product_variant"] if row["product_id"] in story_ids}
        carts, orders = [], []
        for days, (hour, minute), shipping_option_id, payment_method_id, status, lines in sarah.ORDERS:
            ordered_at = sarah.local(ctx, days, hour, minute)
            cart, devices = self.story_cart("CONVERTED", ordered_at, lines, skus)
            lines = [(item.variant, item.quantity, item.variant.price) for item in cart.items]
            orders.append(self.add_order(user, cart.cart_id, user.addresses[0], shipping_option_id, ordered_at, lines, status, payment_method_id))
            carts.append((cart, devices))
        for status, days, (hour, minute), lines in sarah.CARTS:
            carts.append(self.story_cart(status, sarah.local(ctx, days, hour, minute), lines, skus))
        for index, kind, reason, sku, quantity, exchange_sku, after, takes in sarah.RETURNS:
            order = orders[index]
            item = next(self.items_by_id[i] for i, _ in order.items if self.items_by_id[i]["variant"] is skus[sku])
            requested_at = order.ordered_at + timedelta(days=after)
            exchange = [skus[exchange_sku]] if exchange_sku else None
            self.add_return(order, [item], [quantity], kind, reason, 1, requested_at, "COMPLETED", requested_at + timedelta(days=takes),
                            exchange, requested_at + timedelta(days=sarah.EXCHANGE_AFTER_DAYS), "DELIVERED")
        return carts


def build_commerce(ctx: Ctx, people: People, catalog: Catalog) -> Commerce:
    builder = Builder(ctx, people, catalog)
    story = builder.sarah()
    converted = builder.purchases()
    open_carts = builder.open_carts()
    builder.add_returns()
    return Commerce(converted, open_carts, builder.orders, builder.returns, story, builder.rows)
