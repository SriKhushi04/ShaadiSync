"""Independent plain-Python plan validator for ShaadiSync.

CRITICAL INVARIANT: This module MUST NOT import ortools or solver.py, and MUST
NOT read any solver variables. It verifies every hard rule solely from the raw
event input and the serialized {guest_id: table_id} assignment dictionary.
"""

from __future__ import annotations

from collections import defaultdict

from .models import (
    EventInput,
    extract_caregiver_pairs,
    extract_conflict_pairs,
    extract_friend_pairs,
    move_cost_for_guest,
)


def validate_plan(
    event: EventInput,
    assignments: dict[str, str],
    mode: str = "optimize",
    previous_assignments: dict[str, str] | None = None,
) -> dict:
    """Validate a seating assignment map against all hard rules and recompute metrics.

    Returns:
        {"valid": bool, "errors": list[str], "metrics": dict}
    """
    errors: list[str] = []
    venue = event.venue
    guest_map = event.guest_map
    confirmed = event.confirmed_guests
    confirmed_ids = {g.guest_id for g in confirmed}
    prev = previous_assignments if previous_assignments is not None else event.previous_assignments

    if not isinstance(assignments, dict):
        return {
            "valid": False,
            "errors": ["assignments must be a mapping of guest_id -> table_id"],
            "metrics": {},
        }

    # 1. Exactly confirmed guests are assigned; cancelled/pending guests are excluded
    for gid in sorted(confirmed_ids):
        if gid not in assignments or not assignments[gid]:
            errors.append(f"Confirmed guest {gid} is missing a table assignment")

    for gid, tid in sorted(assignments.items()):
        g = guest_map.get(gid)
        if g is None:
            errors.append(f"Unknown guest {gid} appears in assignments")
            continue
        if not g.is_confirmed:
            errors.append(f"Non-confirmed guest {gid} (rsvp={g.rsvp}) must not be assigned a table")
            continue
        if tid not in venue.tables:
            errors.append(f"Guest {gid} assigned to unknown table {tid}")

    # Group assigned confirmed guests by table
    by_table: dict[str, list[str]] = defaultdict(list)
    wc_by_table: dict[str, int] = defaultdict(int)
    for gid in sorted(confirmed_ids):
        tid = assignments.get(gid)
        if not tid or tid not in venue.tables:
            continue
        g = guest_map[gid]
        table = venue.tables[tid]
        by_table[tid].append(gid)

        # Table usability
        if not venue.is_table_usable(table):
            errors.append(
                f"Guest {gid} assigned to unusable table {tid} "
                f"(active={table.active}, approved={table.approved}, capacity={table.capacity})"
            )

        # Warmth requirement
        if g.warmth_required and not venue.is_table_warm_working(table):
            errors.append(
                f"Warmth-required guest {gid} assigned to table {tid} "
                f"(zone={table.zone}, heater_id={table.heater_id}, heater_working={venue.heater_working(table)})"
            )

        # Wheelchair requirement (count + verified route check)
        if g.wheelchair_required:
            wc_by_table[tid] += 1
            if not table.route_verified or table.wheelchair_slots <= 0:
                errors.append(
                    f"Wheelchair-required guest {gid} assigned to table {tid} without verified wheelchair slots"
                )

        # Locked assignment check
        if g.locked_table and tid != g.locked_table:
            errors.append(
                f"Locked guest {gid} assigned to {tid} instead of locked_table {g.locked_table}"
            )
        if mode == "repair" and g.arrival_state == "locked" and prev and gid in prev:
            if tid != prev[gid]:
                errors.append(
                    f"Locked-state guest {gid} moved from {prev[gid]} to {tid} during repair"
                )

    # 2. Capacity & wheelchair slot limits per table
    for tid, gids in sorted(by_table.items()):
        table = venue.tables[tid]
        if len(gids) > table.capacity:
            errors.append(f"Table {tid} exceeds capacity ({len(gids)}/{table.capacity})")
        wc_used = wc_by_table.get(tid, 0)
        wc_avail = venue.verified_wheelchair_slots(table)
        if wc_used > wc_avail:
            errors.append(
                f"Table {tid} exceeds verified wheelchair slots ({wc_used}/{wc_avail})"
            )

    # 3. Conflict pairs never share a table
    for a, b in extract_conflict_pairs(event):
        ta = assignments.get(a)
        tb = assignments.get(b)
        if ta and tb and ta == tb:
            errors.append(f"Conflict pair ({a}, {b}) share table {ta}")

    # 4. Caregiver pairs share a table
    for a, b in extract_caregiver_pairs(event):
        ga = guest_map.get(a)
        gb = guest_map.get(b)
        if not ga or not gb or not ga.is_confirmed or not gb.is_confirmed:
            errors.append(f"Caregiver pair ({a}, {b}) includes an unknown or unconfirmed guest")
            continue
        ta = assignments.get(a)
        tb = assignments.get(b)
        if ta and tb and ta != tb:
            errors.append(f"Caregiver pair ({a}, {b}) split across tables {ta} and {tb}")

    # Recompute metrics purely from assignments + raw data
    unmet_avoid_draught = 0
    families_tables: dict[str, set[str]] = defaultdict(set)
    family_cohesion_pairs = 0
    family_total_pairs = 0
    family_members_at_table: dict[tuple[str, str], int] = defaultdict(int)
    family_member_counts: dict[str, int] = defaultdict(int)

    for gid in sorted(confirmed_ids):
        tid = assignments.get(gid)
        if not tid or tid not in venue.tables:
            continue
        g = guest_map[gid]
        table = venue.tables[tid]
        if g.avoid_draught and venue.is_table_draughty(table):
            unmet_avoid_draught += 1
        families_tables[g.family_id].add(tid)
        family_members_at_table[(g.family_id, tid)] += 1
        family_member_counts[g.family_id] += 1

    family_splits = sum(max(0, len(ts) - 1) for ts in families_tables.values())
    for count in family_member_counts.values():
        family_total_pairs += count * (count - 1) // 2
    for count in family_members_at_table.values():
        family_cohesion_pairs += count * (count - 1) // 2

    friend_pairs = extract_friend_pairs(event)
    friend_pairs_satisfied = 0
    friend_weight_satisfied = 0
    friend_weight_total = sum(w for _, _, w in friend_pairs)
    for a, b, w in friend_pairs:
        ta = assignments.get(a)
        tb = assignments.get(b)
        if ta and tb and ta == tb:
            friend_pairs_satisfied += 1
            friend_weight_satisfied += w

    moved_guests = 0
    weighted_move_cost = 0
    moved_ids: list[str] = []
    if prev:
        for gid in sorted(confirmed_ids):
            if gid in prev and gid in assignments and assignments[gid] != prev[gid]:
                moved_guests += 1
                weighted_move_cost += move_cost_for_guest(guest_map[gid])
                moved_ids.append(gid)

    total_usable_cap = sum(t.capacity for t in venue.tables.values() if venue.is_table_usable(t))
    tables_used = len(by_table)

    metrics = {
        "venue_id": venue.venue_id,
        "confirmed_guests": len(confirmed_ids),
        "assigned_guests": sum(1 for gid in confirmed_ids if gid in assignments),
        "tables_used": tables_used,
        "usable_capacity": total_usable_cap,
        "occupancy_rate": round(len(confirmed_ids) / total_usable_cap, 4) if total_usable_cap else 0.0,
        "unmet_avoid_draught": unmet_avoid_draught,
        "family_splits": family_splits,
        "family_cohesion_pairs": family_cohesion_pairs,
        "family_total_pairs": family_total_pairs,
        "friend_pairs_satisfied": friend_pairs_satisfied,
        "friend_pairs_total": len(friend_pairs),
        "friend_weight_satisfied": friend_weight_satisfied,
        "friend_weight_total": friend_weight_total,
        "moved_guests": moved_guests,
        "weighted_move_cost": weighted_move_cost,
        "moved_guest_ids": moved_ids,
    }

    return {
        "valid": len(errors) == 0,
        "errors": errors,
        "metrics": metrics,
    }
