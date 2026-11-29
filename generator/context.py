import random
import uuid
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

from faker import Faker

from generator.config import CHICAGO_HOUR_WEIGHTS, DEVICES, volumes

CENT = Decimal("0.01")
CHICAGO = ZoneInfo("America/Chicago")


def money(value: Decimal) -> Decimal:
    return value.quantize(CENT, ROUND_HALF_UP)


class Ctx:
    def __init__(self, now: datetime, seed: int, scale: float):
        self.now = now
        self.start = now - timedelta(days=365)
        self.open = self.start + timedelta(days=7)
        self.seed = seed
        self.scale = scale
        self.volumes = volumes(scale)
        self.rng = random.Random(seed)
        self.fake = Faker("en_US")
        self.fake.seed_instance(seed)

    def between(self, lo: datetime, hi: datetime) -> datetime:
        span = int((hi - lo).total_seconds())
        return lo if span <= 0 else lo + timedelta(seconds=self.rng.randint(0, span))

    def clamp(self, t: datetime) -> datetime:
        return min(t, self.now)

    def device(self) -> str:
        return self.rng.choices(list(DEVICES), weights=list(DEVICES.values()))[0]

    def session_id(self) -> str:
        return str(uuid.UUID(int=self.rng.getrandbits(128), version=4))

    def hex(self, digits: int) -> str:
        return f"{self.rng.getrandbits(digits * 4):0{digits}x}"

    def local_time(self, lo: datetime, hi: datetime) -> datetime:
        for _ in range(10):
            day = self.between(lo, hi).astimezone(CHICAGO)
            hour = self.rng.choices(range(24), weights=CHICAGO_HOUR_WEIGHTS)[0]
            t = datetime(day.year, day.month, day.day, hour, self.rng.randint(0, 59), self.rng.randint(0, 59), tzinfo=CHICAGO).astimezone(UTC)
            if lo <= t <= hi:
                return t
        return self.between(lo, hi)
