"""OR-Tools CP-SAT solver for ShaadiSync (optimize & repair)."""

from __future__ import annotations

import time

from ortools.sat.python import cp_model

from .models import (
    EventInput,
    extract_caregiver_pairs,
    extract_conflict_pairs,
    extract_friend_pairs,
    move_cost_for_guest,
)
from .precheck import run_prechecks
from .validator import validate_plan

STATUS_NAMES = {
    cp_model.OPTIMAL: "OPTIMAL",
    cp_model.FEASIBLE: "FEASIBLE",
    cp_model.INFEASIBLE: "INFEASIBLE",
    cp_model.UNKNOWN: "UNKNOWN",
    cp_model.MODEL_INVALID: "MODEL_INVALID",
}

DEFAULT_TIME_LIMIT_SECONDS = 20.0
DEFAULT_SEED = 42
DEFAULT_NUM_WORKERS = 4


def _make_solver(deadline: float, phase_cap: float | None, seed: int, num_workers: int) -> cp_model.CpSolver:
    remaining = max(0.05, deadline - time.monotonic())
    limit = min(remaining, phase_cap) if phase_cap is not None else remaining
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = limit
    solver.parameters.random_seed = seed
    solver.parameters.num_search_workers = num_workers
    return solver


def _apply_hints(model: cp_model.CpModel, x_vars: dict[tuple[int, int], cp_model.IntVar], best_x: dict[tuple[int, int], int]) -> None:
    model.ClearHints()
    for key, var in x_vars.items():
        if key in best_x:
            model.AddHint(var, best_x[key])


def solve_event(
    event: EventInput,
    mode: str = "optimize",
    time_limit_seconds: float = DEFAULT_TIME_LIMIT_SECONDS,
    seed: int = DEFAULT_SEED,
    num_workers: int = DEFAULT_NUM_WORKERS,
    input_version: int | None = None,
    plan_version: int = 1,
    previous_assignments: dict[str, str] | None = None,
) -> dict:
    """Solve seating optimization or repair and independently validate the output.

    Returns a plan object adhering to the ShaadiSync data contract:
    {
        "assignments": {guest_id: table_id},
        "solver_status": "OPTIMAL" | "FEASIBLE" | "INFEASIBLE" | "UNKNOWN" | "MODEL_INVALID",
        "metrics": {...},
        "input_version": int,
        "plan_version": int,
        "validated": bool,
        "shortages": [...],
        "validation_errors": [...],
    }
    """
    if mode not in {"optimize", "repair"}:
        raise ValueError(f"Unsupported mode: {mode!r}")

    eff_input_version = input_version if input_version is not None else event.input_version
    prev = previous_assignments if previous_assignments is not None else event.previous_assignments
    start_time = time.monotonic()
    deadline = start_time + max(0.5, float(time_limit_seconds))

    # 1. Prechecks before building CP-SAT model
    precheck = run_prechecks(
        EventInput(
            guests=event.guests,
            venue=event.venue,
            relationships=event.relationships,
            input_version=eff_input_version,
            previous_assignments=prev,
        ),
        mode=mode,
    )
    if not precheck["feasible"]:
        elapsed = round(time.monotonic() - start_time, 4)
        return {
            "assignments": {},
            "solver_status": "INFEASIBLE",
            "metrics": {
                "venue_id": event.venue.venue_id,
                "confirmed_guests": precheck["summary"]["confirmed_guests"],
                "solver": {
                    "mode": mode,
                    "seed": seed,
                    "num_workers": num_workers,
                    "time_limit_seconds": time_limit_seconds,
                    "elapsed_seconds": elapsed,
                    "stopped_at_precheck": True,
                    "phases": [],
                },
            },
            "input_version": eff_input_version,
            "plan_version": plan_version,
            "validated": False,
            "shortages": precheck["shortages"],
            "validation_errors": [],
        }

    venue = event.venue
    confirmed = event.confirmed_guests
    usable_tables = [t for t in venue.tables.values() if venue.is_table_usable(t)]
    usable_tables.sort(key=lambda t: t.table_id)
    confirmed.sort(key=lambda g: g.guest_id)

    if not confirmed:
        empty_val = validate_plan(event, {}, mode=mode, previous_assignments=prev)
        empty_val["metrics"]["solver"] = {
            "mode": mode,
            "seed": seed,
            "num_workers": num_workers,
            "time_limit_seconds": time_limit_seconds,
            "elapsed_seconds": round(time.monotonic() - start_time, 4),
            "stopped_at_precheck": False,
            "phases": [],
        }
        return {
            "assignments": {},
            "solver_status": "OPTIMAL",
            "metrics": empty_val["metrics"],
            "input_version": eff_input_version,
            "plan_version": plan_version,
            "validated": empty_val["valid"],
            "shortages": [],
            "validation_errors": empty_val["errors"],
        }

    g_index = {g.guest_id: i for i, g in enumerate(confirmed)}
    t_index = {t.table_id: j for j, t in enumerate(usable_tables)}

    model = cp_model.CpModel()

    # Determine eligible tables per guest (domain reduction)
    effective_locks: dict[str, str] = {}
    for g in confirmed:
        if g.locked_table:
            effective_locks[g.guest_id] = g.locked_table
        elif mode == "repair" and prev and g.arrival_state == "locked" and g.guest_id in prev:
            effective_locks[g.guest_id] = prev[g.guest_id]

    eligible_by_g: dict[int, list[int]] = {}
    x: dict[tuple[int, int], cp_model.IntVar] = {}
    for gi, g in enumerate(confirmed):
        lock_tid = effective_locks.get(g.guest_id)
        elig: list[int] = []
        for tj, t in enumerate(usable_tables):
            if lock_tid and t.table_id != lock_tid:
                continue
            if g.warmth_required and not venue.is_table_warm_working(t):
                continue
            if g.wheelchair_required and venue.verified_wheelchair_slots(t) <= 0:
                continue
            elig.append(tj)
            x[(gi, tj)] = model.NewBoolVar(f"x_{gi}_{tj}")
        eligible_by_g[gi] = elig
        if not elig:
            elapsed = round(time.monotonic() - start_time, 4)
            return {
                "assignments": {},
                "solver_status": "INFEASIBLE",
                "metrics": {
                    "venue_id": venue.venue_id,
                    "confirmed_guests": len(confirmed),
                    "solver": {
                        "mode": mode,
                        "seed": seed,
                        "num_workers": num_workers,
                        "time_limit_seconds": time_limit_seconds,
                        "elapsed_seconds": elapsed,
                        "stopped_at_precheck": False,
                        "phases": [],
                    },
                },
                "input_version": eff_input_version,
                "plan_version": plan_version,
                "validated": False,
                "shortages": [
                    {
                        "category": "guest_no_eligible_table",
                        "required": 1,
                        "available": 0,
                        "short_by": 1,
                        "message": f"Guest {g.guest_id} has no eligible table satisfying all hard requirements",
                    }
                ],
                "validation_errors": [],
            }

    # Hard constraint 1: every confirmed guest at exactly one table
    for gi in range(len(confirmed)):
        model.Add(sum(x[(gi, tj)] for tj in eligible_by_g[gi]) == 1)

    # Hard constraint 2 & 3: capacity and verified wheelchair slots
    for tj, t in enumerate(usable_tables):
        table_vars = [x[(gi, tj)] for gi in range(len(confirmed)) if (gi, tj) in x]
        if table_vars:
            model.Add(sum(table_vars) <= t.capacity)
        wc_vars = [
            x[(gi, tj)]
            for gi, g in enumerate(confirmed)
            if g.wheelchair_required and (gi, tj) in x
        ]
        if wc_vars:
            model.Add(sum(wc_vars) <= venue.verified_wheelchair_slots(t))

    # Hard constraint 4: conflict pairs never share a table
    for a, b in extract_conflict_pairs(event):
        ga, gb = g_index[a], g_index[b]
        common = set(eligible_by_g[ga]) & set(eligible_by_g[gb])
        for tj in common:
            model.Add(x[(ga, tj)] + x[(gb, tj)] <= 1)

    # Hard constraint 5: caregiver pairs share a table
    for a, b in extract_caregiver_pairs(event):
        if a in g_index and b in g_index:
            ga, gb = g_index[a], g_index[b]
            all_t = set(eligible_by_g[ga]) | set(eligible_by_g[gb])
            for tj in all_t:
                va = x.get((ga, tj))
                vb = x.get((gb, tj))
                if va is not None and vb is not None:
                    model.Add(va == vb)
                elif va is not None:
                    model.Add(va == 0)
                elif vb is not None:
                    model.Add(vb == 0)

    # Objective expressions
    draught_terms = [
        x[(gi, tj)]
        for gi, g in enumerate(confirmed)
        if g.avoid_draught
        for tj in eligible_by_g[gi]
        if venue.is_table_draughty(usable_tables[tj])
    ]
    draught_expr = sum(draught_terms) if draught_terms else 0

    move_terms = []
    move_const = 0
    if mode == "repair" and prev:
        for gi, g in enumerate(confirmed):
            old_tid = prev.get(g.guest_id)
            if not old_tid:
                continue
            cost = move_cost_for_guest(g)
            old_tj = t_index.get(old_tid)
            if old_tj is not None and (gi, old_tj) in x:
                move_terms.append(cost * (1 - x[(gi, old_tj)]))
            else:
                move_const += cost
    move_expr = (sum(move_terms) + move_const) if (move_terms or move_const) else 0

    # Family cohesion: minimize extra tables beyond 1 per family
    family_members: dict[str, list[int]] = {}
    for gi, g in enumerate(confirmed):
        family_members.setdefault(g.family_id, []).append(gi)

    family_y_vars: list[cp_model.IntVar] = []
    multi_families = 0
    for fid, members in sorted(family_members.items()):
        if len(members) < 2:
            continue
        multi_families += 1
        candidate_tables: set[int] = set()
        for gi in members:
            candidate_tables.update(eligible_by_g[gi])
        for tj in sorted(candidate_tables):
            yv = model.NewBoolVar(f"fam_{fid}_{tj}")
            family_y_vars.append(yv)
            for gi in members:
                if (gi, tj) in x:
                    model.Add(x[(gi, tj)] <= yv)
    family_splits_expr = (sum(family_y_vars) - multi_families) if multi_families else 0

    # Friend pairs: maximize weighted co-seated pairs
    friend_terms = []
    friend_pairs = extract_friend_pairs(event)
    for idx, (a, b, w) in enumerate(friend_pairs):
        ga, gb = g_index[a], g_index[b]
        common = sorted(set(eligible_by_g[ga]) & set(eligible_by_g[gb]))
        for tj in common:
            sv = model.NewBoolVar(f"fr_{idx}_{tj}")
            model.Add(sv <= x[(ga, tj)])
            model.Add(sv <= x[(gb, tj)])
            friend_terms.append(w * sv)
    friend_expr = sum(friend_terms) if friend_terms else 0

    # Lexicographic multi-phase solve respecting total deadline
    phases_log: list[dict] = []
    best_x: dict[tuple[int, int], int] = {}
    best_assignments: dict[str, str] = {}
    all_optimal = True
    last_status = cp_model.UNKNOWN

    def extract_solution(solver: cp_model.CpSolver) -> tuple[dict[tuple[int, int], int], dict[str, str]]:
        sol_x: dict[tuple[int, int], int] = {}
        sol_map: dict[str, str] = {}
        for gi, g in enumerate(confirmed):
            for tj in eligible_by_g[gi]:
                val = int(solver.Value(x[(gi, tj)]))
                sol_x[(gi, tj)] = val
                if val == 1:
                    sol_map[g.guest_id] = usable_tables[tj].table_id
        return sol_x, sol_map

    phase_plan: list[tuple[str, str, object, float | None]] = [
        ("comfort_avoid_draught", "min", draught_expr, max(4.0, time_limit_seconds * 0.4)),
    ]
    if mode == "repair" and prev:
        phase_plan.append(("repair_move_cost", "min", move_expr, max(3.0, time_limit_seconds * 0.3)))
    phase_plan.append(("family_cohesion", "min", family_splits_expr, max(3.0, time_limit_seconds * 0.35)))
    if friend_terms:
        phase_plan.append(("friend_pairs", "max", friend_expr, None))

    for phase_name, direction, expr, phase_cap in phase_plan:
        if best_x and (deadline - time.monotonic()) < 0.25:
            all_optimal = False
            phases_log.append({"phase": phase_name, "status": "SKIPPED_TIME_BUDGET"})
            break

        if isinstance(expr, int):
            # Constant expression — skip extra solve unless we have no solution yet
            if best_x:
                phases_log.append({"phase": phase_name, "status": "TRIVIAL", "value": expr})
                continue

        if best_x:
            _apply_hints(model, x, best_x)

        if direction == "min":
            model.Minimize(expr)
        else:
            model.Maximize(expr)

        p_start = time.monotonic()
        solver = _make_solver(deadline, phase_cap, seed, num_workers)
        status = solver.Solve(model)
        p_elapsed = round(time.monotonic() - p_start, 4)
        status_str = STATUS_NAMES.get(status, "UNKNOWN")
        last_status = status

        if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            val = int(round(solver.ObjectiveValue()))
            best_x, best_assignments = extract_solution(solver)
            phases_log.append(
                {
                    "phase": phase_name,
                    "status": status_str,
                    "value": val,
                    "elapsed_seconds": p_elapsed,
                }
            )
            if status != cp_model.OPTIMAL:
                all_optimal = False
            # Lock this phase's best achieved value for subsequent phases
            if not isinstance(expr, int):
                if direction == "min":
                    model.Add(expr <= val)
                else:
                    model.Add(expr >= val)
        else:
            phases_log.append(
                {
                    "phase": phase_name,
                    "status": status_str,
                    "elapsed_seconds": p_elapsed,
                }
            )
            if not best_x:
                elapsed = round(time.monotonic() - start_time, 4)
                shortages = []
                if status == cp_model.INFEASIBLE:
                    shortages.append(
                        {
                            "category": "solver_infeasible",
                            "required": len(confirmed),
                            "available": precheck["summary"]["total_capacity"],
                            "short_by": 0,
                            "message": "No seating assignment satisfies all combined hard rules "
                            "(check overlapping capacity, conflicts, caregivers, and locked tables).",
                        }
                    )
                return {
                    "assignments": {},
                    "solver_status": status_str,
                    "metrics": {
                        "venue_id": venue.venue_id,
                        "confirmed_guests": len(confirmed),
                        "solver": {
                            "mode": mode,
                            "seed": seed,
                            "num_workers": num_workers,
                            "time_limit_seconds": time_limit_seconds,
                            "elapsed_seconds": elapsed,
                            "stopped_at_precheck": False,
                            "phases": phases_log,
                        },
                    },
                    "input_version": eff_input_version,
                    "plan_version": plan_version,
                    "validated": False,
                    "shortages": shortages,
                    "validation_errors": [],
                }
            # Keep previous valid solution if a later soft phase timed out
            all_optimal = False
            break

    final_status = "OPTIMAL" if all_optimal and last_status == cp_model.OPTIMAL else "FEASIBLE"
    elapsed = round(time.monotonic() - start_time, 4)

    # Independent validation — NEVER reads solver variables
    validation = validate_plan(
        EventInput(
            guests=event.guests,
            venue=event.venue,
            relationships=event.relationships,
            input_version=eff_input_version,
            previous_assignments=prev,
        ),
        best_assignments,
        mode=mode,
        previous_assignments=prev,
    )
    metrics = dict(validation["metrics"])
    metrics["solver"] = {
        "mode": mode,
        "seed": seed,
        "num_workers": num_workers,
        "time_limit_seconds": time_limit_seconds,
        "elapsed_seconds": elapsed,
        "stopped_at_precheck": False,
        "phases": phases_log,
    }

    if not validation["valid"]:
        # Never publish an unvalidated plan
        return {
            "assignments": {},
            "solver_status": "MODEL_INVALID",
            "metrics": metrics,
            "input_version": eff_input_version,
            "plan_version": plan_version,
            "validated": False,
            "shortages": [],
            "validation_errors": validation["errors"],
        }

    return {
        "assignments": best_assignments,
        "solver_status": final_status,
        "metrics": metrics,
        "input_version": eff_input_version,
        "plan_version": plan_version,
        "validated": True,
        "shortages": [],
        "validation_errors": [],
    }
