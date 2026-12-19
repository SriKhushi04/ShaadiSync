#!/usr/bin/env python3
"""Deterministic synthetic dataset generator for ShaadiSync.

Generates strictly fictional IDs only (no real names or personal data):
- guests.csv
- venue.json
- relationships.json
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import random
from pathlib import Path

GUEST_COLUMNS = [
    "guest_id",
    "family_id",
    "rsvp",
    "warmth_required",
    "avoid_draught",
    "wheelchair_required",
    "caregiver_id",
    "locked_table",
    "arrival_state",
]


def build_venue(
    rng: random.Random,
    venue_id: str,
    num_tables: int,
    base_capacity: int,
) -> dict:
    """Create a synthetic winter courtyard venue as pure data."""
    num_heaters = max(2, math.ceil(num_tables / 7))
    heaters = [
        {"heater_id": f"H{idx:02d}", "working": True}
        for idx in range(1, num_heaters + 1)
    ]

    cols = max(1, math.ceil(math.sqrt(num_tables * 1.65)))
    rows = max(1, math.ceil(num_tables / cols))

    # Reserve roughly left/center-left for warm zone, middle for normal, right edge for cold.
    warm_rows = max(1, round(rows * 0.45))
    normal_rows = max(1, round(rows * 0.35))

    x_pad, x_span = 90, 920
    y_pad, y_span = 95, 520

    tables = []
    for i in range(num_tables):
        r = i // cols
        c = i % cols
        # Slight serpentine centering for last row
        x_step = x_span / max(1, cols - 1) if cols > 1 else 0
        y_step = y_span / max(1, rows - 1) if rows > 1 else 0
        x = round(x_pad + c * x_step)
        y = round(y_pad + r * y_step)

        if r < warm_rows:
            zone = "warm"
            heater_pool = heaters[: max(1, len(heaters) // 2)]
        elif r < warm_rows + normal_rows:
            zone = "normal"
            heater_pool = heaters[max(0, len(heaters) // 2) : max(1, len(heaters) - 1)]
        else:
            zone = "cold"
            heater_pool = heaters[-1:] if heaters else []

        heater_id = heater_pool[i % len(heater_pool)]["heater_id"] if heater_pool else None

        # Slight capacity variety while keeping data-driven average near base_capacity
        capacity = max(4, base_capacity + (0 if i % 7 else 2))

        if zone == "warm" and c in (0, 1, 2):
            wheelchair_slots = min(capacity, 2)
            route_verified = True
        elif zone == "normal" and c == 0:
            wheelchair_slots = min(capacity, 2)
            route_verified = True
        elif i % 11 == 0:
            wheelchair_slots = min(capacity, 2)
            route_verified = False  # Unverified route — must NOT satisfy wheelchair_required
        else:
            wheelchair_slots = 0
            route_verified = zone != "cold" or rng.random() > 0.5

        tables.append(
            {
                "table_id": f"T{i + 1:02d}",
                "x": x,
                "y": y,
                "zone": zone,
                "capacity": capacity,
                "wheelchair_slots": wheelchair_slots,
                "route_verified": route_verified,
                "heater_id": heater_id,
                "active": True,
                "approved": True,
            }
        )

    return {
        "venue_id": venue_id,
        "heaters": heaters,
        "tables": tables,
    }


def generate_dataset(
    seed: int = 42,
    venue_id: str = "winter-pavilion-v1",
    num_tables: int = 42,
    base_capacity: int = 10,
    confirmed_guests: int = 396,
    cancelled_guests: int = 14,
    pending_guests: int = 10,
) -> tuple[list[dict], dict, list[dict]]:
    rng = random.Random(seed)
    venue = build_venue(rng, venue_id, num_tables, base_capacity)

    warm_tables = [t for t in venue["tables"] if t["zone"] == "warm" and t["active"] and t["approved"]]
    warm_wc_tables = [t for t in warm_tables if t["route_verified"] and t["wheelchair_slots"] > 0]
    wc_tables = [
        t
        for t in venue["tables"]
        if t["active"] and t["approved"] and t["route_verified"] and t["wheelchair_slots"] > 0
    ]

    total_warm_cap = sum(t["capacity"] for t in warm_tables)
    total_warm_wc = sum(t["wheelchair_slots"] for t in warm_wc_tables)
    total_wc = sum(t["wheelchair_slots"] for t in wc_tables)

    # Keep demand comfortably feasible with realistic tightness
    target_warm_wc = min(max(2, total_warm_wc - 4), max(2, confirmed_guests // 40))
    target_wc_only = min(max(0, total_wc - total_warm_wc - 2), max(0, confirmed_guests // 80))
    target_warm_only = min(
        max(10, int(total_warm_cap * 0.58) - target_warm_wc),
        max(10, confirmed_guests // 5),
    )

    # Create families for confirmed guests
    guests: list[dict] = []
    families: dict[str, list[str]] = {}
    guest_num = 1
    fam_num = 1
    remaining = confirmed_guests
    while remaining > 0:
        size = rng.choice([2, 3, 4, 4, 5, 6, 7, 8])
        size = min(size, remaining)
        fid = f"F{fam_num:03d}"
        families[fid] = []
        for _ in range(size):
            gid = f"G{guest_num:04d}"
            guests.append(
                {
                    "guest_id": gid,
                    "family_id": fid,
                    "rsvp": "confirmed",
                    "warmth_required": False,
                    "avoid_draught": False,
                    "wheelchair_required": False,
                    "caregiver_id": "",
                    "locked_table": "",
                    "arrival_state": rng.choices(
                        ["not_arrived", "checked_in", "seated"],
                        weights=[0.5, 0.3, 0.2],
                    )[0],
                }
            )
            families[fid].append(gid)
            guest_num += 1
        remaining -= size
        fam_num += 1

    guest_by_id = {g["guest_id"]: g for g in guests}
    confirmed_ids = [g["guest_id"] for g in guests]
    shuffled_ids = list(confirmed_ids)
    rng.shuffle(shuffled_ids)

    idx = 0
    # Overlapping warmth + wheelchair guests
    for _ in range(target_warm_wc):
        if idx >= len(shuffled_ids):
            break
        g = guest_by_id[shuffled_ids[idx]]
        g["warmth_required"] = True
        g["wheelchair_required"] = True
        g["avoid_draught"] = True
        idx += 1

    # Wheelchair-only guests
    for _ in range(target_wc_only):
        if idx >= len(shuffled_ids):
            break
        g = guest_by_id[shuffled_ids[idx]]
        g["wheelchair_required"] = True
        g["avoid_draught"] = rng.random() < 0.5
        idx += 1

    # Warmth-only guests
    for _ in range(target_warm_only):
        if idx >= len(shuffled_ids):
            break
        g = guest_by_id[shuffled_ids[idx]]
        g["warmth_required"] = True
        g["avoid_draught"] = rng.random() < 0.75
        idx += 1

    # Additional avoid_draught guests
    draught_target = min(len(confirmed_ids) - idx, max(10, confirmed_guests // 6))
    for _ in range(draught_target):
        if idx >= len(shuffled_ids):
            break
        guest_by_id[shuffled_ids[idx]]["avoid_draught"] = True
        idx += 1

    # Pair caregivers inside families of size >= 2 (disjoint pairs so no giant chains)
    relationships: list[dict] = []
    paired: set[str] = set()
    multi_fams = [fids for fids in families.values() if len(fids) >= 2]
    rng.shuffle(multi_fams)
    caregiver_pair_count = 0
    max_caregiver_pairs = max(4, confirmed_guests // 28)

    for fids in multi_fams:
        if caregiver_pair_count >= max_caregiver_pairs:
            break
        # Prefer pairing a guest who needs warmth or wheelchair with another family member
        special = [gid for gid in fids if guest_by_id[gid]["wheelchair_required"] or guest_by_id[gid]["warmth_required"]]
        a = special[0] if special else fids[0]
        others = [gid for gid in fids if gid != a and gid not in paired]
        if not others or a in paired:
            continue
        b = others[0]
        paired.add(a)
        paired.add(b)
        if caregiver_pair_count % 2 == 0:
            # Record via guests.csv caregiver_id
            guest_by_id[a]["caregiver_id"] = b
        else:
            # Record via relationships.json type=caregiver
            relationships.append(
                {
                    "a": a,
                    "b": b,
                    "type": "caregiver",
                    "mandatory": True,
                    "weight": 100,
                }
            )
        caregiver_pair_count += 1

    # Lock a small feasible VIP subset on warm/verified tables
    lock_count = 0
    locked_per_table: dict[str, int] = {}
    locked_wc_per_table: dict[str, int] = {}
    if warm_wc_tables:
        vip_wc = [
            g for g in guests
            if g["wheelchair_required"] and g["warmth_required"] and g["guest_id"] not in paired
        ]
        for g in vip_wc[:2]:
            t = warm_wc_tables[0]
            tid = t["table_id"]
            if locked_wc_per_table.get(tid, 0) < t["wheelchair_slots"] and locked_per_table.get(tid, 0) < t["capacity"]:
                g["locked_table"] = tid
                g["arrival_state"] = "seated"
                locked_per_table[tid] = locked_per_table.get(tid, 0) + 1
                locked_wc_per_table[tid] = locked_wc_per_table.get(tid, 0) + 1
                lock_count += 1

    normal_tables = [t for t in venue["tables"] if t["zone"] == "normal" and t["active"] and t["approved"]]
    plain_candidates = [
        g for g in guests
        if not g["warmth_required"]
        and not g["wheelchair_required"]
        and not g["locked_table"]
        and g["guest_id"] not in paired
    ]
    rng.shuffle(plain_candidates)
    for g in plain_candidates[:6]:
        if not normal_tables:
            break
        t = normal_tables[lock_count % len(normal_tables)]
        tid = t["table_id"]
        if locked_per_table.get(tid, 0) < t["capacity"]:
            g["locked_table"] = tid
            g["arrival_state"] = "seated"
            locked_per_table[tid] = locked_per_table.get(tid, 0) + 1
            lock_count += 1

    # Add conflict pairs across different families (avoid locked-same-table & caregiver pairs)
    used_pairs: set[tuple[str, str]] = set()
    conflict_target = max(6, confirmed_guests // 35)
    attempts = 0
    while sum(1 for r in relationships if r["type"] == "conflict") < conflict_target and attempts < 500:
        attempts += 1
        a, b = rng.sample(confirmed_ids, 2)
        ga, gb = guest_by_id[a], guest_by_id[b]
        if ga["family_id"] == gb["family_id"]:
            continue
        if ga["locked_table"] and ga["locked_table"] == gb["locked_table"]:
            continue
        if ga["caregiver_id"] == b or gb["caregiver_id"] == a:
            continue
        pair = (min(a, b), max(a, b))
        if pair in used_pairs:
            continue
        # Ensure we don't conflict a caregiver-relationship pair
        if any(r["type"] == "caregiver" and {r["a"], r["b"]} == {a, b} for r in relationships):
            continue
        used_pairs.add(pair)
        relationships.append(
            {
                "a": pair[0],
                "b": pair[1],
                "type": "conflict",
                "mandatory": True,
                "weight": 100,
            }
        )

    # Add weighted friend pairs across different families
    friend_target = max(12, confirmed_guests // 12)
    attempts = 0
    while sum(1 for r in relationships if r["type"] == "friends") < friend_target and attempts < 800:
        attempts += 1
        a, b = rng.sample(confirmed_ids, 2)
        ga, gb = guest_by_id[a], guest_by_id[b]
        if ga["family_id"] == gb["family_id"]:
            continue
        pair = (min(a, b), max(a, b))
        if pair in used_pairs:
            continue
        used_pairs.add(pair)
        relationships.append(
            {
                "a": pair[0],
                "b": pair[1],
                "type": "friends",
                "mandatory": False,
                "weight": rng.choice([1, 2, 3, 5]),
            }
        )

    # Add cancelled and pending guests (must be excluded by solver & validator)
    for status, count in (("cancelled", cancelled_guests), ("pending", pending_guests)):
        for _ in range(count):
            fid = f"F{fam_num:03d}"
            guests.append(
                {
                    "guest_id": f"G{guest_num:04d}",
                    "family_id": fid,
                    "rsvp": status,
                    "warmth_required": rng.random() < 0.2,
                    "avoid_draught": rng.random() < 0.3,
                    "wheelchair_required": rng.random() < 0.05,
                    "caregiver_id": "",
                    "locked_table": "",
                    "arrival_state": "not_arrived",
                }
            )
            guest_num += 1
            fam_num += 1

    return guests, venue, relationships


def write_dataset(out_dir: Path, guests: list[dict], venue: dict, relationships: list[dict]) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    csv_path = out_dir / "guests.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=GUEST_COLUMNS)
        writer.writeheader()
        for g in guests:
            row = {k: g[k] for k in GUEST_COLUMNS}
            for flag in ("warmth_required", "avoid_draught", "wheelchair_required"):
                row[flag] = "true" if row[flag] else "false"
            writer.writerow(row)

    (out_dir / "venue.json").write_text(json.dumps(venue, indent=2) + "\n", encoding="utf-8")
    (out_dir / "relationships.json").write_text(
        json.dumps(relationships, indent=2) + "\n", encoding="utf-8"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate synthetic ShaadiSync wedding dataset.")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--venue-id", default="winter-pavilion-v1")
    parser.add_argument("--tables", type=int, default=42)
    parser.add_argument("--capacity", type=int, default=10)
    parser.add_argument("--guests", type=int, default=396)
    parser.add_argument("--cancelled", type=int, default=14)
    parser.add_argument("--pending", type=int, default=10)
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=Path(__file__).resolve().parent / "fixtures" / "winter_wedding_400",
    )
    args = parser.parse_args()

    guests, venue, relationships = generate_dataset(
        seed=args.seed,
        venue_id=args.venue_id,
        num_tables=args.tables,
        base_capacity=args.capacity,
        confirmed_guests=args.guests,
        cancelled_guests=args.cancelled,
        pending_guests=args.pending,
    )
    write_dataset(args.out_dir, guests, venue, relationships)
    print(
        f"Generated seed={args.seed} venue_id={venue['venue_id']} "
        f"tables={len(venue['tables'])} confirmed={args.guests} "
        f"total_rows={len(guests)} relationships={len(relationships)} -> {args.out_dir}"
    )


if __name__ == "__main__":
    main()
