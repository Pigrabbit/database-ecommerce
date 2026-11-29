from datetime import datetime, timedelta

from generator.catalog import Catalog, Product
from generator.commerce import Cart, Commerce
from generator import sarah
from generator.config import CLICK_SOURCES, SARAH_ID, SEARCH_TERMS, SUBCATEGORY_SHARE
from generator.context import Ctx
from generator.encode import dumps
from generator.people import People

CART_EVENT_SHARE = 0.15


class Events:
    def __init__(self, ctx: Ctx, catalog: Catalog):
        self.ctx = ctx
        self.rng = ctx.rng
        self.catalog = catalog
        self.lines: list[tuple[datetime, str]] = []
        self.cart_events = 0

    def emit(self, ts: datetime, user_id: int, kind: str, device: str, session_id: str, **fields: object) -> None:
        event = {"ts": ts, "meta": {"user_id": user_id, "type": kind, "device": device}, "session_id": session_id} | fields
        self.lines.append((ts, dumps(event)))
        if kind.startswith("cart_"):
            self.cart_events += 1

    def duration(self) -> int:
        return min(1800, max(3, int(self.rng.lognormvariate(3.8, 0.9))))

    def cart_session(self, cart: Cart) -> None:
        ctx, rng = self.ctx, self.rng
        session = ctx.session_id()
        emit = lambda ts, kind, **f: self.emit(ts, cart.user_id, kind, cart.device, session, **f)
        for item in cart.items:
            product = item.variant.product
            ids = {"cart_id": cart.cart_id, "product_id": product.product_id, "variant_id": item.variant.variant_id}
            emit(max(ctx.start, item.added_at - timedelta(seconds=rng.randint(20, 300))), "view", product_id=product.product_id, duration_sec=self.duration())
            if item.quantity > 1 and rng.random() < 0.5:
                emit(item.added_at, "cart_add", **ids, quantity=1)
                emit(ctx.between(item.added_at, cart.updated_at), "cart_update", **ids, quantity=item.quantity)
            else:
                emit(item.added_at, "cart_add", **ids, quantity=item.quantity)
        if rng.random() < 0.08:
            variant = rng.choice(self.catalog.pool.pick(rng, cart.created_at).variants)
            if all(item.variant is not variant for item in cart.items):
                ids = {"cart_id": cart.cart_id, "product_id": variant.product.product_id, "variant_id": variant.variant_id}
                added = ctx.between(cart.created_at, cart.updated_at)
                emit(added, "cart_add", **ids, quantity=1)
                emit(ctx.between(added, cart.updated_at), "cart_remove", **ids, quantity=1)

    def sarah(self, carts: list[tuple[Cart, list[str]]]) -> None:
        ctx, rng = self.ctx, self.rng
        for cart, devices in carts:
            last = None
            for item, device in zip(cart.items, devices):
                if device != last:
                    session, last = ctx.session_id(), device
                product = item.variant.product
                self.emit(item.added_at - timedelta(seconds=rng.randint(30, 240)), SARAH_ID, "view", device, session, product_id=product.product_id, duration_sec=self.duration())
                self.emit(item.added_at, SARAH_ID, "cart_add", device, session, cart_id=cart.cart_id, product_id=product.product_id,
                          variant_id=item.variant.variant_id, quantity=item.quantity)
        for days, (hour, minute), device, term, sub in sarah.SEARCHES:
            ts, session = sarah.local(ctx, days, hour, minute), ctx.session_id()
            self.emit(ts, SARAH_ID, "search", device, session, term=term, results_count=rng.randint(8, 120))
            product = self.catalog.by_sub[sub].pick(rng, ts)
            ts += timedelta(seconds=rng.randint(5, 40))
            self.emit(ts, SARAH_ID, "click", device, session, product_id=product.product_id, source="search", position=rng.randint(1, 8))
            ts += timedelta(seconds=rng.randint(1, 5))
            self.emit(ts, SARAH_ID, "view", device, session, product_id=product.product_id, duration_sec=self.duration())

    def browse_session(self, user_id: int, start: datetime, budget: int) -> int:
        ctx, rng = self.ctx, self.rng
        session, device = ctx.session_id(), ctx.device()
        subs = list(self.catalog.by_sub)
        weights = [SUBCATEGORY_SHARE[s] for s in subs]
        ts = start
        emitted = 0

        def emit(kind: str, **fields: object) -> None:
            nonlocal emitted
            self.emit(ctx.clamp(ts), user_id, kind, device, session, **fields)
            emitted += 1

        def click_and_view(product: Product, source: str, position: int) -> None:
            nonlocal ts
            emit("click", product_id=product.product_id, source=source, position=position)
            ts += timedelta(seconds=rng.randint(1, 5))
            emit("view", product_id=product.product_id, duration_sec=self.duration())

        for _ in range(rng.choices(range(1, 9), weights=[20, 18, 15, 13, 11, 9, 8, 6])[0]):
            if emitted >= budget or ts > ctx.now:
                break
            r = rng.random()
            if r < 0.2:
                sub = rng.choices(subs, weights=weights)[0]
                results = rng.randint(0, 300)
                emit("search", term=rng.choice(SEARCH_TERMS[sub]), results_count=results)
                if results and rng.random() < 0.7:
                    ts += timedelta(seconds=rng.randint(3, 40))
                    click_and_view(self.catalog.by_sub[sub].pick(rng, ts), "search", rng.randint(1, min(20, results)))
            elif r < 0.45:
                click_and_view(self.catalog.pool.pick(rng, ts), rng.choice(CLICK_SOURCES), rng.randint(1, 12))
            else:
                emit("view", product_id=self.catalog.pool.pick(rng, ts).product_id, duration_sec=self.duration())
            ts += timedelta(seconds=rng.randint(15, 180))
        return emitted


def build_events(ctx: Ctx, people: People, catalog: Catalog, commerce: Commerce) -> list[str]:
    rng = ctx.rng
    target = ctx.volumes["events"]
    events = Events(ctx, catalog)
    events.sarah(commerce.sarah)
    converted = list(commerce.converted)
    rng.shuffle(converted)
    for cart in commerce.open_carts + converted:
        if events.cart_events >= target * CART_EVENT_SHARE:
            break
        events.cart_session(cart)
    shoppers = people.shoppers
    weights = [u.weight + 0.3 for u in shoppers]
    while len(events.lines) < target:
        user = rng.choices(shoppers, weights=weights)[0]
        start = ctx.local_time(user.active_from, ctx.now - timedelta(minutes=1))
        events.browse_session(user.user_id, start, target - len(events.lines))
    events.lines.sort(key=lambda e: e[0])
    return [line for _, line in events.lines]
