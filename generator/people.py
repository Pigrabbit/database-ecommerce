import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from generator.config import BANKS, CARD_BRANDS, SARAH_EMAIL, SARAH_ID, SARAH_NAME, TAX_RATES
from generator.context import Ctx
from generator.sarah import ADDRESS, PAYMENT_METHODS

BCRYPT_ALPHABET = "./ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"
NO_ORDER_SHARE = 0.05


@dataclass(slots=True, eq=False)
class User:
    user_id: int
    created_at: datetime
    active_from: datetime
    weight: float
    buys: bool
    addresses: list[tuple[int, str]] = field(default_factory=list)
    payment_methods: list[int] = field(default_factory=list)


@dataclass
class People:
    users: list[User]
    shoppers: list[User]
    rows: dict[str, list[dict]]


def password_hash(ctx: Ctx) -> str:
    return "$2b$12$" + "".join(ctx.rng.choices(BCRYPT_ALPHABET, k=53))


def slug(text: str) -> str:
    return re.sub(r"[^a-z]", "", text.lower())


def build_people(ctx: Ctx) -> People:
    rng, fake = ctx.rng, ctx.fake
    first_names = sorted({fake.first_name() for _ in range(3000)} - {"Sarah"})
    last_names = sorted({fake.last_name() for _ in range(2000)})
    streets = [fake.street_address() for _ in range(3000)]
    cities = [fake.city() for _ in range(1000)]
    states = list(TAX_RATES)
    rows = {"users": [], "address": [], "payment_method": []}

    sarah_created = ctx.start + timedelta(days=5)
    rows["users"].append({"user_id": SARAH_ID, "email": SARAH_EMAIL, "name": SARAH_NAME, "password_hash": password_hash(ctx), "created_at": sarah_created})
    sarah = User(SARAH_ID, sarah_created, max(sarah_created, ctx.open), 1.0, True)
    rows["address"].append({"address_id": 1, "user_id": SARAH_ID} | ADDRESS)
    sarah.addresses.append((1, ADDRESS["state"]))
    for payment_method_id, (days, method) in enumerate(PAYMENT_METHODS, 1):
        card = method["type"] == "CARD"
        rows["payment_method"].append({
            "payment_method_id": payment_method_id, "user_id": SARAH_ID, **method, "exp_year": ctx.now.year + 3 if card else None,
            "created_at": sarah_created + timedelta(days=days, minutes=10),
        })
        sarah.payment_methods.append(payment_method_id)
    users = [sarah]

    span = ctx.now - timedelta(days=1) - ctx.start
    for user_id in range(2, ctx.volumes["users"] + 1):
        first, last = rng.choice(first_names), rng.choice(last_names)
        name = f"{first} {last}"
        created_at = ctx.start + span * rng.random() ** 2
        created_at = created_at.replace(microsecond=0)
        user = User(user_id, created_at, max(created_at, ctx.open) + timedelta(hours=1), rng.lognormvariate(0, 0.8), rng.random() >= NO_ORDER_SHARE)
        rows["users"].append({
            "user_id": user_id, "email": f"{slug(first)}.{slug(last)}{user_id}@example.com", "name": name,
            "password_hash": password_hash(ctx), "created_at": created_at,
        })
        for i in range(rng.choices([1, 2], weights=[75, 25])[0]):
            address_id = len(rows["address"]) + 1
            state = rng.choice(states)
            rows["address"].append({
                "address_id": address_id, "user_id": user_id, "recipient_name": name, "line1": rng.choice(streets),
                "line2": f"Apt {rng.randint(1, 30)}{rng.choice('ABCD')}" if rng.random() < 0.25 else None,
                "city": rng.choice(cities), "state": state, "postal_code": f"{rng.randint(1001, 99950):05d}",
                "country": "US", "is_default": i == 0,
            })
            user.addresses.append((address_id, state))
        for _ in range(rng.choices([1, 2], weights=[70, 30])[0]):
            payment_method_id = len(rows["payment_method"]) + 1
            card = rng.random() < 0.85
            rows["payment_method"].append({
                "payment_method_id": payment_method_id, "user_id": user_id, "type": "CARD" if card else "BANK_ACCOUNT",
                "provider": "stripe", "provider_token": f"{'pm' if card else 'ba'}_{payment_method_id:08d}{ctx.hex(12)}",
                "brand": rng.choice(CARD_BRANDS) if card else rng.choice(BANKS), "last4": f"{rng.randint(0, 9999):04d}",
                "exp_month": rng.randint(1, 12) if card else None, "exp_year": ctx.now.year + rng.randint(0, 5) if card else None,
                "created_at": ctx.between(created_at, min(created_at + timedelta(days=30), user.active_from)),
            })
            user.payment_methods.append(payment_method_id)
        users.append(user)
    return People(users, users[1:], rows)
