#!/usr/bin/env python3
"""Seeded synthetic wedding dataset generator for ShaadiSync.

Generates a hidden reference seating arrangement FIRST so every requirement,
caregiver pair, conflict pair, and locked assignment is guaranteed mutually
consistent, then discards the reference seating before writing:
  - datasets/guests.csv
  - datasets/venue.json
  - datasets/relationships.json

Uses strictly fictional synthetic IDs (no real names or personal data).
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


def _make_family_sizes(rng: random.Random, total: int, target_families: int) -> list[int]:
    """Partition `total` confirmed guests into roughly `target_families` families."""
    if total <= 0:
        return []
    num_fams = max(1, min(total, target_families))
    sizes = [1] * num_fams
    remaining = total - num_fams
    # Distribute remaining seats randomly while preferring realistic sizes (<= 8)
    while remaining > 0:
        idx = rng.randrange(num_fams)
        if sizes[idx] < 8 or total > num_fams * 8:
            sizes[idx] += 1
            remaining -= 1
    rng.shuffle(sizes)
    return sizes


def build_venue(
    venue_id: str,
    num_warm: int,
    num_normal: int,
    num_cold: int,
    seats_per_table: int,
    warm_wc_slots_total: int,
    normal_wc_slots_total: int,
) -> dict:
    """Create venue.json as pure data including required `draught_exposed: bool`."""
    total_tables = num_warm + num_normal + num_cold
    num_warm_heaters = max(1, math.ceil(num_warm / 4)) if num_warm > 0 else 0
    num_normal_heaters = max(1, math.ceil(num_normal / 8)) if num_normal > 0 else 0
    num_cold_heaters = 1 if num_cold > 0 else 0

    heaters: list[dict] = []
    warm_heater_ids: list[str] = []
    normal_heater_ids: list[str] = []
    cold_heater_ids: list[str] = []

    h_idx = 1
    for _ in range(num_warm_heaters):
        hid = f"H{h_idx:02d}"
        heaters.append({"heater_id": hid, "working": True})
        warm_heater_ids.append(hid)
        h_idx += 1
    for _ in range(num_normal_heaters):
        hid = f"H{h_idx:02d}"
        heaters.append({"heater_id": hid, "working": True})
        normal_heater_ids.append(hid)
        h_idx += 1
    for _ in range(num_cold_heaters):
        hid = f"H{h_idx:02d}"
        heaters.append({"heater_id": hid, "working": True})
        cold_heater_ids.append(hid)
        h_idx += 1

    cols = max(1, math.ceil(math.sqrt(total_tables * 1.65)))
    rows = max(1, math.ceil(total_tables / cols))
    x_pad, x_span = 90, 920
    y_pad, y_span = 95, 520

    # Allocate warm verified wheelchair slots in chunks of 2 (capped by seats_per_table)
    warm_wc_alloc: list[int] = [0] * num_warm
    rem_warm_wc = warm_wc_slots_total
    for i in range(num_warm):
        if rem_warm_wc <= 0:
            break
        give = min(2, seats_per_table, rem_warm_wc)
        warm_wc_alloc[i] = give
        rem_warm_wc -= give

    # Allocate normal verified wheelchair slots in chunks of 2
    normal_wc_alloc: list[int] = [0] * num_normal
    rem_normal_wc = normal_wc_slots_total
    for i in range(num_normal):
        if rem_normal_wc <= 0:
            break
        give = min(2, seats_per_table, rem_normal_wc)
        normal_wc_alloc[i] = give
        rem_normal_wc -= give

    zone_specs = (
        [("warm", i) for i in range(num_warm)]
        + [("normal", i) for i in range(num_normal)]
        + [("cold", i) for i in range(num_cold)]
    )

    tables: list[dict] = []
    for t_idx, (zone, z_idx) in enumerate(zone_specs):
        r = t_idx // cols
        c = t_idx % cols
        x_step = x_span / max(1, cols - 1) if cols > 1 else 0
        y_step = y_span / max(1, rows - 1) if rows > 1 else 0
        x = round(x_pad + c * x_step)
        y = round(y_pad + r * y_step)

        if zone == "warm":
            heater_id = warm_heater_ids[z_idx % len(warm_heater_ids)] if warm_heater_ids else None
            wc_slots = warm_wc_alloc[z_idx]
            route_verified = wc_slots > 0 or z_idx % 2 == 0
            draught_exposed = False
        elif zone == "normal":
            heater_id = normal_heater_ids[z_idx % len(normal_heater_ids)] if normal_heater_ids else None
            wc_slots = normal_wc_alloc[z_idx]
            # Reserve the last normal table (when no verified slots allocated) as an unverified-route example
            if wc_slots == 0 and z_idx == num_normal - 1 and seats_per_table >= 2:
                wc_slots = 2
                route_verified = False
            else:
                route_verified = wc_slots > 0 or z_idx % 3 != 0
            # Edge normal tables near the cold zone are exposed to draught
            draught_exposed = z_idx >= max(0, num_normal - 4)
        else:
            heater_id = cold_heater_ids[z_idx % len(cold_heater_ids)] if cold_heater_ids else None
            wc_slots = 0
            route_verified = False
            draught_exposed = True

        tables.append(
            {
                "table_id": f"T{t_idx + 1:02d}",
                "x": x,
                "y": y,
                "zone": zone,
                "capacity": seats_per_table,
                "wheelchair_slots": wc_slots,
                "route_verified": route_verified,
                "draught_exposed": draught_exposed,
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
    venue_id: str = "winter-courtyard-v2",
    confirmed_guests: int = 400,
    num_warm_tables: int = 10,
    num_normal_tables: int = 22,
    num_cold_tables: int = 10,
    seats_per_table: int = 10,
    target_families: int = 80,
    target_conflicts: int = 60,
    target_warm_guests: int = 40,
    target_wc_users: int = 8,
    target_warm_wc_users: int = 4,
    warm_wc_slots: int = 6,
    normal_wc_slots: int = 6,
    target_caregiver_pairs: int = 6,
    target_locked: int = 6,
    target_friends: int = 35,
    cancelled_guests: int = 10,
    pending_guests: int = 10,
) -> tuple[list[dict], dict, list[dict]]:
    """Build a feasible synthetic dataset via a hidden reference seating, then discard it."""
    if target_warm_wc_users > warm_wc_slots:
        raise ValueError("target_warm_wc_users exceeds warm_wc_slots")
    if target_warm_wc_users > target_wc_users:
        raise ValueError("target_warm_wc_users exceeds target_wc_users")

    rng = random.Random(seed)
    venue = build_venue(
        venue_id=venue_id,
        num_warm=num_warm_tables,
        num_normal=num_normal_tables,
        num_cold=num_cold_tables,
        seats_per_table=seats_per_table,
        warm_wc_slots_total=warm_wc_slots,
        normal_wc_slots_total=normal_wc_slots,
    )

    tables = venue["tables"]
    table_by_id = {t["table_id"]: t for t in tables}
    warm_tables = [t["table_id"] for t in tables if t["zone"] == "warm"]
    normal_tables = [t["table_id"] for t in tables if t["zone"] == "normal"]
    cold_tables = [t["table_id"] for t in tables if t["zone"] == "cold"]
    all_table_ids = [t["table_id"] for t in tables]

    warm_wc_tables = [
        t["table_id"] for t in tables if t["zone"] == "warm" and t["route_verified"] and t["wheelchair_slots"] > 0
    ]
    normal_wc_tables = [
        t["table_id"] for t in tables if t["zone"] == "normal" and t["route_verified"] and t["wheelchair_slots"] > 0
    ]

    # Create confirmed guests grouped into ~target_families families
    fam_sizes = _make_family_sizes(rng, confirmed_guests, target_families)
    guests: list[dict] = []
    family_to_guests: dict[str, list[str]] = {}
    guest_num = 1
    for f_idx, size in enumerate(fam_sizes, start=1):
        fid = f"F{f_idx:03d}"
        family_to_guests[fid] = []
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
            family_to_guests[fid].append(gid)
            guest_num += 1

    guest_by_id = {g["guest_id"]: g for g in guests}

    # --- HIDDEN REFERENCE SEATING (discarded before returning!) ---
    ref_table: dict[str, str] = {}
    table_occ: dict[str, int] = {tid: 0 for tid in all_table_ids}
    table_wc_used: dict[str, int] = {tid: 0 for tid in all_table_ids}

    def can_place(tid: str, need_wc: bool = False) -> bool:
        t = table_by_id[tid]
        if table_occ[tid] >= t["capacity"]:
            return False
        if need_wc and (not t["route_verified"] or table_wc_used[tid] >= t["wheelchair_slots"]):
            return False
        return True

    def place(gid: str, tid: str, need_wc: bool = False) -> None:
        ref_table[gid] = tid
        table_occ[tid] += 1
        if need_wc:
            table_wc_used[tid] += 1

    # Shuffle families for realistic allocation
    fam_ids = list(family_to_guests.keys())
    rng.shuffle(fam_ids)

    # 1. Assign special guests: warm+wheelchair, wheelchair-only, warm-only
    all_confirmed_ids = [g["guest_id"] for g in guests]
    shuffled_ids = list(all_confirmed_ids)
    rng.shuffle(shuffled_ids)

    ptr = 0
    warm_wc_ids: list[str] = []
    for _ in range(target_warm_wc_users):
        gid = shuffled_ids[ptr]
        ptr += 1
        g = guest_by_id[gid]
        g["warmth_required"] = True
        g["wheelchair_required"] = True
        g["avoid_draught"] = True
        warm_wc_ids.append(gid)
        placed = False
        for tid in warm_wc_tables:
            if can_place(tid, need_wc=True):
                place(gid, tid, need_wc=True)
                placed = True
                break
        if not placed:
            raise RuntimeError("Failed to place warm+wheelchair guest in reference seating")

    wc_only_ids: list[str] = []
    for _ in range(target_wc_users - target_warm_wc_users):
        gid = shuffled_ids[ptr]
        ptr += 1
        g = guest_by_id[gid]
        g["wheelchair_required"] = True
        g["avoid_draught"] = rng.random() < 0.5
        wc_only_ids.append(gid)
        placed = False
        for tid in normal_wc_tables + warm_wc_tables:
            if can_place(tid, need_wc=True):
                place(gid, tid, need_wc=True)
                placed = True
                break
        if not placed:
            raise RuntimeError("Failed to place wheelchair guest in reference seating")

    warm_only_count = max(0, target_warm_guests - target_warm_wc_users)
    warm_only_ids: list[str] = []
    for _ in range(warm_only_count):
        if ptr >= len(shuffled_ids):
            break
        gid = shuffled_ids[ptr]
        ptr += 1
        g = guest_by_id[gid]
        g["warmth_required"] = True
        g["avoid_draught"] = rng.random() < 0.75
        warm_only_ids.append(gid)
        placed = False
        rng.shuffle(warm_tables)
        for tid in warm_tables:
            if can_place(tid, need_wc=False):
                place(gid, tid, need_wc=False)
                placed = True
                break
        if not placed:
            raise RuntimeError("Failed to place warm guest in reference seating")

    # 2. Pair caregivers BEFORE placing remaining guests so pairs always share a table
    relationships: list[dict] = []
    paired: set[str] = set()
    caregiver_pairs_made = 0
    # Prefer pairing special guests (wheelchair / warm) with an unplaced guest
    unplaced_pool = [gid for gid in shuffled_ids if gid not in ref_table]
    special_pool = warm_wc_ids + wc_only_ids + warm_only_ids
    rng.shuffle(unplaced_pool)

    for a in special_pool:
        if caregiver_pairs_made >= target_caregiver_pairs:
            break
        if a in paired or not unplaced_pool:
            continue
        tid = ref_table[a]
        if not can_place(tid, need_wc=False):
            continue
        b = unplaced_pool.pop()
        while b in paired and unplaced_pool:
            b = unplaced_pool.pop()
        if b in paired:
            break
        place(b, tid, need_wc=False)
        paired.add(a)
        paired.add(b)
        if caregiver_pairs_made % 2 == 0:
            guest_by_id[a]["caregiver_id"] = b
        else:
            relationships.append(
                {
                    "a": a,
                    "b": b,
                    "type": "caregiver",
                    "mandatory": True,
                    "weight": 100,
                }
            )
        caregiver_pairs_made += 1

    # 3. Place remaining guests grouped by family into tables with room
    remaining_by_fam = []
    for fid in fam_ids:
        members = [gid for gid in family_to_guests[fid] if gid not in ref_table]
        if members:
            remaining_by_fam.append(members)
    remaining_by_fam.sort(key=len, reverse=True)

    for members in remaining_by_fam:
        # Try tables with enough contiguous room first; otherwise split greedily
        candidates = [tid for tid in all_table_ids if table_by_id[tid]["capacity"] - table_occ[tid] >= len(members)]
        if candidates:
            # Prefer sheltered tables for non-warm families to mirror realistic planning
            sheltered = [tid for tid in candidates if not table_by_id[tid]["draught_exposed"]]
            tid = rng.choice(sheltered if sheltered else candidates)
            for gid in members:
                place(gid, tid, need_wc=False)
        else:
            open_tables = sorted(all_table_ids, key=lambda t: table_by_id[t]["capacity"] - table_occ[t], reverse=True)
            for gid in members:
                placed = False
                for tid in open_tables:
                    if can_place(tid, need_wc=False):
                        place(gid, tid, need_wc=False)
                        placed = True
                        break
                if not placed:
                    raise RuntimeError("Insufficient capacity in reference seating")

    assert len(ref_table) == confirmed_guests, "Reference seating did not cover all confirmed guests"

    # 4. Assign avoid_draught to additional sheltered guests
    draught_candidates = [
        gid for gid in all_confirmed_ids
        if not guest_by_id[gid]["avoid_draught"] and not table_by_id[ref_table[gid]]["draught_exposed"]
    ]
    rng.shuffle(draught_candidates)
    extra_draught = max(0, confirmed_guests // 10)
    for gid in draught_candidates[:extra_draught]:
        guest_by_id[gid]["avoid_draught"] = True

    # 5. Lock a small subset strictly matching the hidden reference seating
    lock_candidates = [gid for gid in all_confirmed_ids if gid not in paired]
    rng.shuffle(lock_candidates)
    for gid in lock_candidates[:target_locked]:
        guest_by_id[gid]["locked_table"] = ref_table[gid]
        guest_by_id[gid]["arrival_state"] = "seated"

    # 6. Generate conflict pairs strictly across DIFFERENT reference tables
    used_pairs: set[tuple[str, str]] = set()
    # Mark existing caregiver pairs so conflicts never collide
    for g in guests:
        if g["caregiver_id"]:
            used_pairs.add(tuple(sorted((g["guest_id"], g["caregiver_id"]))))
    for r in relationships:
        used_pairs.add(tuple(sorted((r["a"], r["b"]))))

    conflicts_added = 0
    attempts = 0
    max_attempts = max(2000, target_conflicts * 80)
    while conflicts_added < target_conflicts and attempts < max_attempts:
        attempts += 1
        a, b = rng.sample(all_confirmed_ids, 2)
        if ref_table[a] == ref_table[b]:
            continue
        pair = tuple(sorted((a, b)))
        if pair in used_pairs:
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
        conflicts_added += 1

    # 7. Generate weighted friend pairs (mix of same-family-external/cross-family)
    friends_added = 0
    attempts = 0
    while friends_added < target_friends and attempts < 2000:
        attempts += 1
        a, b = rng.sample(all_confirmed_ids, 2)
        if guest_by_id[a]["family_id"] == guest_by_id[b]["family_id"]:
            continue
        pair = tuple(sorted((a, b)))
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
        friends_added += 1

    # 8. Add cancelled & pending guests (excluded by solver & validator)
    next_fam = len(fam_sizes) + 1
    for status, count in (("cancelled", cancelled_guests), ("pending", pending_guests)):
        for _ in range(count):
            guests.append(
                {
                    "guest_id": f"G{guest_num:04d}",
                    "family_id": f"F{next_fam:03d}",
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
            next_fam += 1

    # Explicitly discard the hidden reference seating — never returned or saved!
    del ref_table
    return guests, venue, relationships


def write_dataset(out_dir: Path, guests: list[dict], venue: dict, relationships: list[dict]) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    with (out_dir / "guests.csv").open("w", newline="", encoding="utf-8") as f:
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
    parser.add_argument("--venue-id", default="winter-courtyard-v2")
    parser.add_argument("--guests", type=int, default=400)
    parser.add_argument("--out-dir", type=Path, default=Path(__file__).resolve().parent)
    args = parser.parse_args()

    guests, venue, relationships = generate_dataset(
        seed=args.seed,
        venue_id=args.venue_id,
        confirmed_guests=args.guests,
    )
    write_dataset(args.out_dir, guests, venue, relationships)

    confirmed = [g for g in guests if g["rsvp"] == "confirmed"]
    warm_req = sum(1 for g in confirmed if g["warmth_required"])
    wc_req = sum(1 for g in confirmed if g["wheelchair_required"])
    warm_wc_req = sum(1 for g in confirmed if g["warmth_required"] and g["wheelchair_required"])
    warm_wc_slots = sum(
        t["wheelchair_slots"] for t in venue["tables"] if t["zone"] == "warm" and t["route_verified"]
    )
    conflicts = sum(1 for r in relationships if r["type"] == "conflict")
    families = len({g["family_id"] for g in confirmed})
    print(
        f"Generated seed={args.seed} venue_id={venue['venue_id']} "
        f"confirmed={len(confirmed)} total_rows={len(guests)} families={families} "
        f"tables={len(venue['tables'])} (warm={sum(1 for t in venue['tables'] if t['zone']=='warm')}, "
        f"normal={sum(1 for t in venue['tables'] if t['zone']=='normal')}, "
        f"cold={sum(1 for t in venue['tables'] if t['zone']=='cold')}) "
        f"warm_req={warm_req} wc_req={wc_req} warm_wc_req={warm_wc_req} "
        f"warm_wc_slots={warm_wc_slots} conflicts={conflicts} -> {args.out_dir}"
    )


if __name__ == "__main__":
    main()
