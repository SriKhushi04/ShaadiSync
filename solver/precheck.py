"""Pre-solve feasibility and shortage checks (plain Python, no OR-Tools)."""

from __future__ import annotations

from collections import defaultdict, deque

from .models import (
    EventInput,
    extract_caregiver_pairs,
    extract_conflict_pairs,
)


def _shortage(category: str, required: int, available: int, message: str) -> dict:
    return {
        "category": category,
        "required": required,
        "available": available,
        "short_by": max(0, required - available),
        "message": message,
    }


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
        q = deque([node])
        seen.add(node)
        while q:
            cur = q.popleft()
            comp.append(cur)
            for nxt in sorted(adj[cur]):
                if nxt not in seen:
                    seen.add(nxt)
                    q.append(nxt)
        if len(comp) > 1:
            components.append(sorted(comp))
    return components


def run_prechecks(
    event: EventInput,
    mode: str = "optimize",
) -> dict:
    """Check data integrity, locked constraints, capacity, and overlapping needs.

    Returns:
        {"feasible": bool, "shortages": list[dict], "summary": dict}
    """
    shortages: list[dict] = []
    venue = event.venue

    # Duplicate guest IDs
    seen_ids: set[str] = set()
    for g in event.guests:
        if g.guest_id in seen_ids:
            shortages.append(
                _shortage("duplicate_guest", 1, 0, f"Duplicate guest_id {g.guest_id}")
            )
        seen_ids.add(g.guest_id)

    guest_map = event.guest_map
    confirmed = event.confirmed_guests
    confirmed_map = {g.guest_id: g for g in confirmed}
    confirmed_ids = set(confirmed_map)

    # Table data integrity (wheelchair_slots subset of capacity, heater_id reference)
    for table in venue.tables.values():
        if table.wheelchair_slots > table.capacity:
            shortages.append(
                _shortage(
                    "invalid_table_slots",
                    table.wheelchair_slots,
                    table.capacity,
                    f"Table {table.table_id} has {table.wheelchair_slots} wheelchair_slots "
                    f"exceeding capacity {table.capacity}",
                )
            )
        if table.heater_id and table.heater_id not in venue.heaters:
            shortages.append(
                _shortage(
                    "unknown_heater",
                    1,
                    0,
                    f"Table {table.table_id} references unknown heater_id {table.heater_id}",
                )
            )

    usable_tables = [t for t in venue.tables.values() if venue.is_table_usable(t)]

    # Aggregate capacities and overlapping supplies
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

    if total_required > total_capacity:
        short = total_required - total_capacity
        shortages.append(
            _shortage(
                "total_capacity",
                total_required,
                total_capacity,
                f"short {short} total seat(s) ({total_required} confirmed vs {total_capacity} usable capacity)",
            )
        )

    if warm_required > warm_capacity:
        short = warm_required - warm_capacity
        shortages.append(
            _shortage(
                "warm_capacity",
                warm_required,
                warm_capacity,
                f"short {short} warm seat(s) with working heaters "
                f"({warm_required} required vs {warm_capacity} available)",
            )
        )

    if wc_required > wc_slots:
        short = wc_required - wc_slots
        shortages.append(
            _shortage(
                "wheelchair_slots",
                wc_required,
                wc_slots,
                f"short {short} verified wheelchair-accessible position(s) "
                f"({wc_required} required vs {wc_slots} available)",
            )
        )

    if warm_wc_required > warm_wc_slots:
        short = warm_wc_required - warm_wc_slots
        shortages.append(
            _shortage(
                "warm_wheelchair_slots",
                warm_wc_required,
                warm_wc_slots,
                f"short {short} warm, wheelchair-accessible position(s) "
                f"({warm_wc_required} required vs {warm_wc_slots} available)",
            )
        )

    # Check warm + non-wheelchair demand against remaining warm seats when warm+wc guests are placed
    # Every warm+wc guest occupies a verified wc slot on a warm table (which is part of warm capacity).
    # If warm_tables have fewer non-wc seats + leftover wc slots than warm_only guests, warm_capacity catches it,
    # and we already checked warm_required <= warm_capacity.

    # Caregiver integrity checks
    caregiver_pairs = extract_caregiver_pairs(event)
    for a, b in caregiver_pairs:
        ga = guest_map.get(a)
        gb = guest_map.get(b)
        if not ga or not gb:
            missing = a if not ga else b
            shortages.append(
                _shortage(
                    "missing_caregiver",
                    1,
                    0,
                    f"Caregiver pair ({a}, {b}) references unknown guest {missing}",
                )
            )
            continue
        if ga.is_confirmed != gb.is_confirmed:
            unconfirmed = a if not ga.is_confirmed else b
            confirmed_g = b if not ga.is_confirmed else a
            shortages.append(
                _shortage(
                    "caregiver_unconfirmed",
                    1,
                    0,
                    f"Confirmed guest {confirmed_g} requires caregiver {unconfirmed}, who is not confirmed",
                )
            )

    # Resolve effective locked tables (in repair mode, arrival_state=='locked' pins previous assignment)
    prev = event.previous_assignments or {}
    effective_locks: dict[str, str] = {}
    for g in confirmed:
        if g.locked_table:
            effective_locks[g.guest_id] = g.locked_table
        elif mode == "repair" and g.arrival_state == "locked" and g.guest_id in prev:
            effective_locks[g.guest_id] = prev[g.guest_id]

    locked_counts: dict[str, int] = defaultdict(int)
    locked_wc_counts: dict[str, int] = defaultdict(int)

    for gid, tid in sorted(effective_locks.items()):
        g = confirmed_map[gid]
        table = venue.tables.get(tid)
        if not table:
            shortages.append(
                _shortage(
                    "locked_table_missing",
                    1,
                    0,
                    f"Guest {gid} is locked to unknown table {tid}",
                )
            )
            continue
        if not venue.is_table_usable(table):
            shortages.append(
                _shortage(
                    "locked_table_unavailable",
                    1,
                    0,
                    f"Guest {gid} is locked to inactive/unapproved table {tid}",
                )
            )
            continue
        if g.warmth_required and not venue.is_table_warm_working(table):
            shortages.append(
                _shortage(
                    "locked_warmth_violation",
                    1,
                    0,
                    f"Warmth-required guest {gid} is locked to table {tid}, which is not warm with a working heater",
                )
            )
        if g.wheelchair_required and venue.verified_wheelchair_slots(table) <= 0:
            shortages.append(
                _shortage(
                    "locked_wheelchair_violation",
                    1,
                    0,
                    f"Wheelchair-required guest {gid} is locked to table {tid}, which has no verified wheelchair slots",
                )
            )
        locked_counts[tid] += 1
        if g.wheelchair_required:
            locked_wc_counts[tid] += 1

    for tid, count in sorted(locked_counts.items()):
        table = venue.tables.get(tid)
        if table and venue.is_table_usable(table) and count > table.capacity:
            short = count - table.capacity
            shortages.append(
                _shortage(
                    "locked_over_capacity",
                    count,
                    table.capacity,
                    f"Table {tid} is over capacity by {short} locked guest(s) ({count}/{table.capacity})",
                )
            )

    for tid, count in sorted(locked_wc_counts.items()):
        table = venue.tables.get(tid)
        if table and venue.is_table_usable(table):
            avail = venue.verified_wheelchair_slots(table)
            if count > avail:
                short = count - avail
                shortages.append(
                    _shortage(
                        "locked_over_wheelchair_slots",
                        count,
                        avail,
                        f"Table {tid} is short {short} verified wheelchair slot(s) for locked guests ({count}/{avail})",
                    )
                )

    # Conflict pairs & locked conflicts
    conflict_pairs = extract_conflict_pairs(event)
    conflict_set = set(conflict_pairs)
    for a, b in conflict_pairs:
        if a in effective_locks and b in effective_locks and effective_locks[a] == effective_locks[b]:
            shortages.append(
                _shortage(
                    "locked_conflict",
                    1,
                    0,
                    f"Conflicting guests {a} and {b} are both locked to table {effective_locks[a]}",
                )
            )

    # Caregiver connected-component feasibility checks
    for comp in _caregiver_components(confirmed_ids, caregiver_pairs):
        # Internal conflict inside caregiver component
        for i in range(len(comp)):
            for j in range(i + 1, len(comp)):
                pair = tuple(sorted((comp[i], comp[j])))
                if pair in conflict_set:
                    shortages.append(
                        _shortage(
                            "caregiver_conflict",
                            1,
                            0,
                            f"Caregiver group {comp} contains conflicting pair {pair}",
                        )
                    )

        comp_locks = {effective_locks[g] for g in comp if g in effective_locks}
        if len(comp_locks) > 1:
            shortages.append(
                _shortage(
                    "caregiver_locked_split",
                    len(comp_locks),
                    1,
                    f"Caregiver group {comp} is locked to different tables: {sorted(comp_locks)}",
                )
            )

        need_warm = any(confirmed_map[g].warmth_required for g in comp)
        need_wc = sum(1 for g in comp if confirmed_map[g].wheelchair_required)
        size = len(comp)

        fitting_tables = [
            t
            for t in usable_tables
            if t.capacity >= size
            and (not need_warm or venue.is_table_warm_working(t))
            and venue.verified_wheelchair_slots(t) >= need_wc
        ]
        if not fitting_tables:
            shortages.append(
                _shortage(
                    "caregiver_group_unfit",
                    size,
                    0,
                    f"No single usable table fits caregiver group {comp} "
                    f"(size={size}, warm={need_warm}, wheelchair_slots={need_wc})",
                )
            )

    return {
        "feasible": len(shortages) == 0,
        "shortages": shortages,
        "summary": summary,
    }
