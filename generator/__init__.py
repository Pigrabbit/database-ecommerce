import json
from collections import Counter
from datetime import datetime
from pathlib import Path

from generator.catalog import build_catalog
from generator.commerce import build_commerce
from generator.config import (
    CATEGORIES, CATEGORY_NAME, MYSQL_TABLES, PARENT, RETURN_POLICIES, SARAH_ID, SHIPPING_OPTIONS, TAX_RATES,
)
from generator.context import Ctx
from generator.encode import encode, write_jsonl, write_lines
from generator.events import build_events
from generator.fulfillment import build_fulfillment
from generator.people import build_people


def fixed_rows() -> dict[str, list[dict]]:
    return {
        "category": [{"category_id": cid, "parent_id": parent, "name": name} for cid, name, parent in CATEGORIES],
        "return_policy": [
            {"return_policy_id": cid, "category_id": cid, "return_window_days": days, "restocking_fee_rate": rate}
            for cid, (days, rate) in RETURN_POLICIES.items()
        ],
        "shipping_option": [
            {"shipping_option_id": sid, "name": name, "fee": fee, "min_days": lo, "max_days": hi, "is_active": active}
            for sid, (name, fee, lo, hi, active) in SHIPPING_OPTIONS.items()
        ],
        "tax_rate": [{"state": state, "rate": rate} for state, rate in TAX_RATES.items()],
    }


def generate(out: Path, now: datetime, seed: int, scale: float) -> dict:
    ctx = Ctx(now, seed, scale)
    people = build_people(ctx)
    catalog = build_catalog(ctx)
    commerce = build_commerce(ctx, people, catalog)
    tables = people.rows | catalog.rows | commerce.rows | build_fulfillment(ctx, commerce) | fixed_rows()
    events = build_events(ctx, people, catalog, commerce)

    counts = {f"mysql/{table}": write_jsonl(out / "mysql" / f"{table}.jsonl", tables[table]) for table in MYSQL_TABLES}
    counts["mongo/products"] = write_jsonl(out / "mongo" / "products.jsonl", tables["products"])
    counts["mongo/events"] = write_lines(out / "mongo" / "events.jsonl", events)
    manifest = {"now": encode(now), "seed": seed, "scale": scale, "sarah_user_id": SARAH_ID, "counts": counts}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")

    ordered = [row["ordered_at"] for row in tables["orders"]]
    per_sub = Counter(row["category_id"] for row in tables["product"])
    manifest["summary"] = {
        "window": (encode(ctx.start), encode(now)),
        "orders": (encode(min(ordered)), encode(max(ordered))),
        "events": (json.loads(events[0])["ts"], json.loads(events[-1])["ts"]),
        "products": {CATEGORY_NAME[cid]: (CATEGORY_NAME[PARENT[cid]], n) for cid, n in sorted(per_sub.items())},
    }
    return manifest


def summary(manifest: dict) -> str:
    s = manifest["summary"]
    lines = [
        f"NOW {manifest['now']} · seed {manifest['seed']} · scale {manifest['scale']}",
        f"Window {s['window'][0]} – {s['window'][1]}",
        f"Orders {s['orders'][0]} – {s['orders'][1]}, events {s['events'][0]} – {s['events'][1]}",
        "",
        "| File | Rows |",
        "|---|---:|",
        *(f"| `{name}` | {count:,} |" for name, count in manifest["counts"].items()),
        "",
        "| Category | Sub category | Products |",
        "|---|---|---:|",
        *(f"| {top} | {sub} | {n:,} |" for sub, (top, n) in s["products"].items()),
    ]
    return "\n".join(lines)
