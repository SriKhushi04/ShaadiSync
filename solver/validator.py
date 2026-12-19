"""Independent plain-Python seating plan validator for ShaadiSync.

CRITICAL INVARIANT:
- Must NEVER import `ortools`, `solver.py`, or inspect CP-SAT variables/state.
- Receives ONLY the validated `EventInput` and the final `{guest_id: table_id}`
  assignment mapping (plus optional `mode` and `previous_assignments` for repair).
- Independently verifies every hard constraint and recomputes all metrics.
"""

from __future__ import annotations

from collections import defaultdict

from .models import (
    EventInput,
    SolverMode,
    extract_caregiver_pairs,
    extract_conflict_pairs,
    extract_friend_pairs,
    move_cost_for_guest,
)


def validate_plan(
    event: EventInput,
    assignments: dict[str, str],
    mode: SolverMode = "optimize",
    previous_assignments: dict[str, str] | None = None,
) -> dict:
    """Validate an assignment map against all hard rules and recompute metrics.

    Returns:
        {
            "valid": bool,
            "violations": list[str],
            "metrics": dict,
        }
    """
    violations: list[str] = []
    if not isinstance(assignments, dict):
        return {
            "valid": False,
            "violations": ["assignments must be a dict mapping guest_id -> table_id"],
            "metrics": {},
        }

    venue = event.venue
    gmap = event.guest_map()
    tmap = venue.table_map()
    confirmed = event.confirmed_guests
    confirmed_ids = {g.guest_id for g in confirmed}
    prev = previous_assignments or {}

    # 1. Exactly one assignment per confirmed guest; no pending/cancelled/unknown guests
    for gid in sorted(confirmed_ids):
        tid = assignments.get(gid)
        if not tid:
            violations.append(f"Confirmed guest {gid} has no table assignment")

    for gid, tid in sorted(assignments.items()):
        guest = gmap.get(gid)
        if guest is None:
            violations.append(f"Unknown guest {gid} appears in assignments")
            continue
        if not guest.is_confirmed:
            violations.append(
                f"Non-confirmed guest {gid} (rsvp={guest.rsvp}) must not be assigned a table"
            )
            continue
        if tid not in tmap:
            violations.append(f"Guest {gid} is assigned to unknown table {tid}")

    # 2. Per-guest & per-table checks
    by_table: dict[str, list[str]] = defaultdict(list)
    wc_by_table: dict[str, int] = defaultdict(int)

    for gid in sorted(confirmed_ids):
        tid = assignments.get(gid)
        if not tid or tid not in tmap:
            continue
        guest = gmap[gid]
        table = tmap[tid]
        by_table[tid].append(gid)

        # Table active & approved
        if not table.active or not table.approved:
            violations.append(
                f"Guest {gid} is assigned to unusable table {tid} "
                f"(active={table.active}, approved={table.approved})"
            )

        # Warmth + working heater requirement
        if guest.warmth_required:
            if table.zone != "warm" or not venue.heater_working(table):
                violations.append(
                    f"Warmth-required guest {gid} is assigned to table {tid} "
                    f"(zone={table.zone}, heater_id={table.heater_id}, "
                    f"heater_working={venue.heater_working(table)})"
                )

        # Wheelchair route verification & tracking
        if guest.wheelchair_required:
            wc_by_table[tid] += 1
            if not table.route_verified or table.wheelchair_slots <= 0:
                violations.append(
                    f"Wheelchair-required guest {gid} is assigned to table {tid} "
                    f"without verified accessible route or wheelchair slots "
                    f"(route_verified={table.route_verified}, slots={table.wheelchair_slots})"
                )

        # Locked assignment check (explicit locked_table)
        if guest.locked_table is not None and tid != guest.locked_table:
            violations.append(
                f"Locked guest {gid} is assigned to table {tid} "
                f"instead of locked_table {guest.locked_table}"
            )

        # Locked arrival_state check during repair
        if mode == "repair" and guest.arrival_state == "locked" and gid in prev:
            if tid != prev[gid]:
                violations.append(
                    f"Locked-state guest {gid} moved from previous table {prev[gid]} "
                    f"to {tid} during repair"
                )

    # 3. Capacity and wheelchair slot counts per table
    for tid, gids in sorted(by_table.items()):
        table = tmap[tid]
        if len(gids) > table.capacity:
            violations.append(
                f"Table {tid} exceeds capacity ({len(gids)}/{table.capacity})"
            )
        wc_used = wc_by_table.get(tid, 0)
        wc_avail = table.wheelchair_slots if table.route_verified else 0
        if wc_used > wc_avail:
            violations.append(
                f"Table {tid} exceeds verified wheelchair slots ({wc_used}/{wc_avail})"
            )

    # 4. Conflict pairs never share a table
    for a, b in extract_conflict_pairs(event):
        ta = assignments.get(a)
        tb = assignments.get(b)
        if ta and tb and ta == tb:
            violations.append(f"Conflict pair ({a}, {b}) share table {ta}")

    # 5. Mandatory caregiver pairs share a table
    for a, b in extract_caregiver_pairs(event):
        ga, gb = gmap[a], gmap[b]
        if not ga.is_confirmed or not gb.is_confirmed:
            violations.append(
                f"Mandatory caregiver pair ({a}, {b}) includes a non-confirmed guest"
            )
            continue
        ta = assignments.get(a)
        tb = assignments.get(b)
        if ta and tb and ta != tb:
            violations.append(
                f"Mandatory caregiver pair ({a}, {b}) are split across tables {ta} and {tb}"
            )

    # 6. Recompute all metrics purely from original input + final assignments
    unmet_avoid_draught = 0
    family_tables: dict[str, set[str]] = defaultdict(set)
    family_at_table: dict[tuple[str, str], int] = defaultdict(int)
    family_sizes: dict[str, int] = defaultdict(int)

    for gid in sorted(confirmed_ids):
        tid = assignments.get(gid)
        if not tid or tid not in tmap:
            continue
        guest = gmap[gid]
        table = tmap[tid]
        if guest.avoid_draught and venue.is_table_draughty(table):
            unmet_avoid_draught += 1
        family_tables[guest.family_id].add(tid)
        family_at_table[(guest.family_id, tid)] += 1
        family_sizes[guest.family_id] += 1

    family_splits = sum(max(0, len(ts) - 1) for ts in family_tables.values())
    family_total_pairs = sum(n * (n - 1) // 2 for n in family_sizes.values())
    family_cohesion_pairs = sum(n * (n - 1) // 2 for n in family_at_table.values())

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

    # 7. Recompute repair movement & newly seated metrics
    moved_guest_ids: list[str] = []
    newly_seated_guest_ids: list[str] = []
    weighted_move_cost = 0
    if previous_assignments is not None:
        for gid in sorted(confirmed_ids):
            tid = assignments.get(gid)
            if not tid:
                continue
            if gid in prev:
                if tid != prev[gid]:
                    moved_guest_ids.append(gid)
                    weighted_move_cost += move_cost_for_guest(gmap[gid])
            else:
                newly_seated_guest_ids.append(gid)

    usable_capacity = sum(t.capacity for t in venue.tables if venue.is_table_usable(t))
    assigned_confirmed = sum(
        1 for gid in confirmed_ids if gid in assignments and assignments[gid] in tmap
    )

    metrics = {
        "venue_id": venue.venue_id,
        "confirmed_guests": len(confirmed_ids),
        "assigned_guests": assigned_confirmed,
        "tables_used": len(by_table),
        "usable_capacity": usable_capacity,
        "occupancy_rate": round(len(confirmed_ids) / usable_capacity, 4) if usable_capacity else 0.0,
        "unmet_avoid_draught": unmet_avoid_draught,
        "family_splits": family_splits,
        "family_cohesion_pairs": family_cohesion_pairs,
        "family_total_pairs": family_total_pairs,
        "friend_pairs_satisfied": friend_pairs_satisfied,
        "friend_pairs_total": len(friend_pairs),
        "friend_weight_satisfied": friend_weight_satisfied,
        "friend_weight_total": friend_weight_total,
        "moved_guests": len(moved_guest_ids),
        "moved_guest_ids": moved_guest_ids,
        "weighted_move_cost": weighted_move_cost,
        "newly_seated_count": len(newly_seated_guest_ids),
        "newly_seated_guest_ids": newly_seated_guest_ids,
    }

    return {
        "valid": len(violations) == 0,
        "violations": violations,
        "metrics": metrics,
    }
