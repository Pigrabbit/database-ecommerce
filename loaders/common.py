import argparse
import json
from collections.abc import Iterator
from pathlib import Path

BATCH_SIZE = 5000


def parse_args(store: str) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog=f"python -m loaders.{store}", description=f"Clear {store} and load the generator output.")
    parser.add_argument("--data", type=Path, default=Path("data"), help="generator output (default: data/, or generator/samples)")
    return parser.parse_args()


def read_jsonl(path: Path) -> Iterator[dict]:
    with path.open(encoding="utf-8") as f:
        for line in f:
            if line.strip():
                yield json.loads(line)


def report(counts: list[tuple[str, int, int]], elapsed: float) -> int:
    width = max(len(name) for name, _, _ in counts)
    print(f"{'name':<{width}}  {'file':>8}  {'db':>8}")
    mismatched = 0
    for name, expected, actual in counts:
        status = "OK" if expected == actual else "MISMATCH"
        mismatched += status != "OK"
        print(f"{name:<{width}}  {expected:>8}  {actual:>8}  {status}")
    print(f"\n{len(counts)} loaded in {elapsed:.1f}s, {mismatched} mismatched")
    return 1 if mismatched else 0
