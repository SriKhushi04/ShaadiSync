"""Pre-solve diagnostics and mathematically necessary shortage checks.

Plain Python only — ZERO OR-Tools imports.

Each shortage returned with `necessary=True` proves a mathematically necessary
violation of at least one hard constraint (so no feasible seating can exist).
Diagnostics do NOT claim global infeasibility unless at least one necessary
shortage is established. Combinatorial infeasibilities (e.g., dense conflict
graphs or bin-packing deadlocks) are left to CP-SAT.
"""

from __future__ import annotations

from collections import defaultdict, deque

from .models import (
    EventInput,
    ShortageItem,
    SolverMode,
    extract_caregiver_pairs,
    extract_conflict_pairs,
    resolve_effective_locks,
)


def _caregiver_components(
    confirmed_ids: set[str],
    caregiver_pairs: list[tuple[str, str]],
) -> list[list[str]]:
    adj: dict[str, set[str]] = defaultdict(set)
    for a, b in caregiver_pairs:
        if a in confirmed_ids and b in confirmed_ids:
            adj[a].add(b)
            adj[b].add(a)

    seen: set[str] = set()
    components: list[list[str]] = []
    for node in sorted(adj):
        if node in seen:
            continue
        comp: list[str] = []
        queue = deque([node])
        seen.add(node)
        while queue:
            cur = queue.popleft()
            comp.append(cur)
            for nxt in sorted(adj[cur]):
                if nxt not in seen:
                    seen.add(nxt)
                    queue.append(nxt)
        if len(comp) > 1:
            components.append(sorted(comp))
    return components


def run_diagnostics(
    event: EventInput,
    mode: SolverMode = "optimize",
    previous_assignments: dict[str, str] | None = None,
) -> dict:
    """Run necessary-condition prechecks before invoking CP-SAT.

    Returns:
        {
            "has_proven_shortage": bool,
            "shortages": list[ShortageItem],
            "summary": dict,
        }
    """
    shortages: list[ShortageItem] = []
    venue = event.venue
    gmap = event.guest_map()
    confirmed = event.confirmed_guests
    confirmed_map = {g.guest_id: g for g in confirmed}
    confirmed_ids = set(confirmed_map)
    tmap = venue.table_map()

    usable_tables = [t for t in venue.tables if venue.is_table_usable(t)]

    total_capacity = sum(t.capacity for t in usable_tables)
    warm_capacity = sum(t.capacity for t in usable_tables if venue.is_table_warm_working(t))
    wc_slots = sum(venue.verified_wheelchair_slots(t) for t in usable_tables)
    warm_wc_slots = sum(
        venue.verified_wheelchair_slots(t)
        for t in usable_tables
        if venue.is_table_warm_working(t)
    )

    total_required = len(confirmed)
    warm_required = sum(1 for g in confirmed if g.warmth_required)
    wc_required = sum(1 for g in confirmed if g.wheelchair_required)
    warm_wc_required = sum(
        1 for g in confirmed if g.warmth_required and g.wheelchair_required
    )

    summary = {
        "venue_id": venue.venue_id,
        "mode": mode,
        "confirmed_guests": total_required,
        "usable_tables": len(usable_tables),
        "total_capacity": total_capacity,
        "warm_working_capacity": warm_capacity,
        "verified_wheelchair_slots": wc_slots,
        "warm_wheelchair_slots": warm_wc_slots,
        "warmth_required": warm_required,
        "wheelchair_required": wc_required,
        "warm_and_wheelchair_required": warm_wc_required,
    }

    # 1. Total seats vs confirmed guests
    if total_required > total_capacity:
        short = total_required - total_capacity
        shortages.append(
            ShortageItem(
                category="total_capacity",
                required=total_required,
                available=total_capacity,
                short_by=short,
                necessary=True,
                message=(
                    f"The venue is short {short} seat(s) "
                    f"({total_required} confirmed guests vs {total_capacity} usable seats)."
                ),
            )
        )

    # 2. Warm seats with working heaters
    if warm_required > warm_capacity:
        short = warm_required - warm_capacity
        shortages.append(
            ShortageItem(
                category="warm_capacity",
                required=warm_required,
                available=warm_capacity,
                short_by=short,
                necessary=True,
                message=(
                    f"The venue is short {short} warm seat(s) with working heaters "
                    f"({warm_required} required vs {warm_capacity} available)."
                ),
            )
        )

    # 3. Verified wheelchair-accessible slots
    if wc_required > wc_slots:
        short = wc_required - wc_slots
        shortages.append(
            ShortageItem(
                category="wheelchair_slots",
                required=wc_required,
                available=wc_slots,
                short_by=short,
                necessary=True,
                message=(
                    f"The venue is short {short} verified wheelchair-accessible position(s) "
                    f"({wc_required} required vs {wc_slots} available)."
                ),
            )
        )

    # 4. Overlapping warmth AND wheelchair requirements
    if warm_wc_required > warm_wc_slots:
        short = warm_wc_required - warm_wc_slots
        shortages.append(
            ShortageItem(
                category="warm_wheelchair_slots",
                required=warm_wc_required,
                available=warm_wc_slots,
                short_by=short,
                necessary=True,
                message=(
                    f"The venue is short {short} warm, wheelchair-accessible position(s)."
                ),
            )
        )

    # 5. Effective locked assignments (explicit locked_table + locked arrival_state in repair)
    effective_locks, lock_conflicts = resolve_effective_locks(
        event, mode=mode, previous_assignments=previous_assignments
    )
    for gid, lock_tid, prev_tid in lock_conflicts:
        shortages.append(
            ShortageItem(
                category="locked_conflict_with_previous",
                required=1,
                available=0,
                short_by=1,
                necessary=True,
                message=(
                    f"Guest {gid} has arrival_state='locked' at previous table {prev_tid}, "
                    f"which conflicts with locked_table {lock_tid}."
                ),
            )
        )

    locked_counts: dict[str, int] = defaultdict(int)
    locked_wc_counts: dict[str, int] = defaultdict(int)

    for gid, tid in sorted(effective_locks.items()):
        g = confirmed_map[gid]
        table = tmap.get(tid)
        if table is None:
            shortages.append(
                ShortageItem(
                    category="locked_table_missing",
                    required=1,
                    available=0,
                    short_by=1,
                    necessary=True,
                    message=(
                        f"Locked guest {gid} references table {tid}, which no longer exists in venue."
                    ),
                )
            )
            continue
        if not venue.is_table_usable(table):
            shortages.append(
                ShortageItem(
                    category="locked_table_unavailable",
                    required=1,
                    available=0,
                    short_by=1,
                    necessary=True,
                    message=(
                        f"Guest {gid} is locked to table {tid}, which is inactive or unapproved."
                    ),
                )
            )
            continue
        if g.warmth_required and not venue.is_table_warm_working(table):
            shortages.append(
                ShortageItem(
                    category="locked_warmth_violation",
                    required=1,
                    available=0,
                    short_by=1,
                    necessary=True,
                    message=(
                        f"Warmth-required guest {gid} is locked to table {tid}, "
                        f"which is not a warm table with a working heater."
                    ),
                )
            )
        if g.wheelchair_required and venue.verified_wheelchair_slots(table) <= 0:
            shortages.append(
                ShortageItem(
                    category="locked_wheelchair_violation",
                    required=1,
                    available=0,
                    short_by=1,
                    necessary=True,
                    message=(
                        f"Wheelchair-required guest {gid} is locked to table {tid}, "
                        f"which lacks a verified accessible route or wheelchair slots."
                    ),
                )
            )
        locked_counts[tid] += 1
        if g.wheelchair_required:
            locked_wc_counts[tid] += 1

    for tid, count in sorted(locked_counts.items()):
        table = tmap[tid]
        if count > table.capacity:
            short = count - table.capacity
            shortages.append(
                ShortageItem(
                    category="locked_over_capacity",
                    required=count,
                    available=table.capacity,
                    short_by=short,
                    necessary=True,
                    message=(
                        f"Table {tid} is short {short} seat(s) for locked guests "
                        f"({count} locked vs {table.capacity} capacity)."
                    ),
                )
            )

    for tid, count in sorted(locked_wc_counts.items()):
        table = tmap[tid]
        avail = venue.verified_wheelchair_slots(table)
        if count > avail:
            short = count - avail
            shortages.append(
                ShortageItem(
                    category="locked_over_wheelchair_slots",
                    required=count,
                    available=avail,
                    short_by=short,
                    necessary=True,
                    message=(
                        f"Table {tid} is short {short} verified wheelchair-accessible position(s) "
                        f"for locked guests ({count} locked vs {avail} available)."
                    ),
                )
            )

    # 6. Locked conflicts
    conflict_pairs = extract_conflict_pairs(event)
    conflict_set = set(conflict_pairs)
    for a, b in conflict_pairs:
        if a in effective_locks and b in effective_locks and effective_locks[a] == effective_locks[b]:
            shortages.append(
                ShortageItem(
                    category="locked_conflict",
                    required=1,
                    available=0,
                    short_by=1,
                    necessary=True,
                    message=(
                        f"Conflicting guests {a} and {b} are both locked to table {effective_locks[a]}."
                    ),
                )
            )

    # 7. Mandatory caregiver integrity & single-table fit
    caregiver_pairs = extract_caregiver_pairs(event)
    for a, b in caregiver_pairs:
        ga, gb = gmap[a], gmap[b]
        if ga.is_confirmed != gb.is_confirmed:
            confirmed_id = a if ga.is_confirmed else b
            missing_id = b if ga.is_confirmed else a
            shortages.append(
                ShortageItem(
                    category="caregiver_unconfirmed",
                    required=1,
                    available=0,
                    short_by=1,
                    necessary=True,
                    message=(
                        f"Confirmed guest {confirmed_id} requires caregiver {missing_id}, "
                        f"whose RSVP is not confirmed."
                    ),
                )
            )

    for comp in _caregiver_components(confirmed_ids, caregiver_pairs):
        for i in range(len(comp)):
            for j in range(i + 1, len(comp)):
                pair = tuple(sorted((comp[i], comp[j])))
                if pair in conflict_set:
                    shortages.append(
                        ShortageItem(
                            category="caregiver_internal_conflict",
                            required=1,
                            available=0,
                            short_by=1,
                            necessary=True,
                            message=(
                                f"Mandatory caregiver group {comp} contains conflicting pair {pair}."
                            ),
                        )
                    )

        comp_locks = {effective_locks[gid] for gid in comp if gid in effective_locks}
        if len(comp_locks) > 1:
            shortages.append(
                ShortageItem(
                    category="caregiver_locked_split",
                    required=len(comp_locks),
                    available=1,
                    short_by=len(comp_locks) - 1,
                    necessary=True,
                    message=(
                        f"Mandatory caregiver group {comp} is locked across multiple tables: "
                        f"{sorted(comp_locks)}."
                    ),
                )
            )

        need_warm = any(confirmed_map[gid].warmth_required for gid in comp)
        need_wc = sum(1 for gid in comp if confirmed_map[gid].wheelchair_required)
        size = len(comp)

        fitting = [
            t
            for t in usable_tables
            if t.capacity >= size
            and (not need_warm or venue.is_table_warm_working(t))
            and venue.verified_wheelchair_slots(t) >= need_wc
        ]
        if not fitting:
            shortages.append(
                ShortageItem(
                    category="caregiver_group_unfit",
                    required=size,
                    available=0,
                    short_by=size,
                    necessary=True,
                    message=(
                        f"No single usable table can accommodate caregiver group {comp} "
                        f"(size={size}, warm={need_warm}, wheelchair_slots={need_wc})."
                    ),
                )
            )

    return {
        "has_proven_shortage": any(s.necessary for s in shortages),
        "shortages": shortages,
        "summary": summary,
    }
