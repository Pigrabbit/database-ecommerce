import argparse
import time
from datetime import UTC, datetime
from pathlib import Path

from generator import generate, summary
from generator.config import SEED


def parse_now(value: str) -> datetime:
    return datetime.fromisoformat(value).astimezone(UTC).replace(microsecond=0)


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m generator", description="Write the generator contract's JSONL files.")
    parser.add_argument("--scale", type=float, default=1.0)
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument("--now", type=parse_now, default=None, help="UTC, ISO 8601, e.g. 2026-11-30T00:00:00Z")
    parser.add_argument("--out", type=Path, default=Path("data"))
    args = parser.parse_args()
    now = args.now or datetime.now(UTC).replace(microsecond=0)
    started = time.perf_counter()
    manifest = generate(args.out, now, args.seed, args.scale)
    print(summary(manifest))
    print(f"\nWrote {args.out}/ in {time.perf_counter() - started:.1f}s")


if __name__ == "__main__":
    main()
