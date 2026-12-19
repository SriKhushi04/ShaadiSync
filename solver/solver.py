"""OR-Tools CP-SAT seating optimization and repair solver for ShaadiSync.

Mathematical formulation:
- Decision variables (sparse eligibility):
    x[g, t] in {0, 1} is created ONLY when confirmed guest `g` is eligible for
    table `t` (active, approved, capacity > 0, matches effective lock if set,
    warm + working heater if warmth_required, verified wheelchair slot > 0 if
    wheelchair_required).

- Hard constraints:
    1. Exactly one table per confirmed guest:
         sum_{t in E(g)} x[g, t] = 1
    2. Table capacity:
         sum_{g : t in E(g)} x[g, t] <= capacity(t)
    3. Wheelchair capacity (verified routes only):
         sum_{g : wc(g), t in E(g)} x[g, t] <= verified_wheelchair_slots(t)
    4. Conflict pairs never share a table:
         x[a, t] + x[b, t] <= 1   for all t in E(a) ∩ E(b)
    5. Mandatory caregiver pairs share a table:
         x[a, t] = x[b, t]        for all t in E(a) ∪ E(b) (0 if ineligible)
    6. Locked assignments (`locked_table`, plus `arrival_state='locked'` pinned
       to `previous_assignments[g]` during repair), inactive/unapproved tables,
       warmth/heater rules, and excluded cancelled/pending guests are enforced
       strictly by domain pruning in E(g).

- Lexicographic soft objectives (strict priority order, no arbitrary weights):
  * Optimize mode:
      1. Minimize unmet `avoid_draught`
           min  sum_{g: avoid_draught(g), t: draughty(t)} x[g, t]
         (draughty(t) := t.draught_exposed OR heater(t).working == False)
      2. Maximize family cohesion (minimize family splits)
           min  sum_{f, t} y[f, t] - |F_multi|   subject to x[g, t] <= y[f, t]
      3. Maximize weighted friend-pair satisfaction
           max  sum_{k, t} w_k * s[k, t]          subject to s[k,t] <= x[a,t], x[b,t]

  * Repair mode:
      1. Minimize weighted guest movements (not_arrived: 1, checked_in: 5,
         seated: 10; locked guests cannot move and are hard-pinned in E(g);
         newly confirmed late-RSVP guests incur cost 0)
           min  sum_{g in prev} cost(g) * (1 - x[g, prev[g]])
         (if prev[g] is no longer eligible for g, cost(g) is added as constant)
      2. Minimize unmet `avoid_draught`
      3. Maximize family cohesion (minimize family splits)
      4. Maximize weighted friend-pair satisfaction
"""

from __future__ import annotations

import time

from ortools.sat.python import cp_model

from .diagnostics import run_diagnostics
from .models import (
    EventInput,
    ShortageItem,
    SolverMode,
    SolverResult,
    SolverStatus,
    extract_caregiver_pairs,
    extract_conflict_pairs,
    extract_friend_pairs,
    move_cost_for_guest,
    resolve_effective_locks,
)
from .validator import validate_plan

STATUS_MAP: dict[int, SolverStatus] = {
    cp_model.OPTIMAL: "OPTIMAL",
    cp_model.FEASIBLE: "FEASIBLE",
    cp_model.INFEASIBLE: "INFEASIBLE",
    cp_model.UNKNOWN: "UNKNOWN",
    cp_model.MODEL_INVALID: "MODEL_INVALID",
}

DEFAULT_TIME_LIMIT_SECONDS = 20.0
DEFAULT_SEED = 42
DEFAULT_NUM_WORKERS = 4


def _make_cp_solver(
    deadline: float,
    phase_cap: float | None,
    seed: int,
    num_workers: int,
) -> cp_model.CpSolver:
    remaining = max(0.05, deadline - time.monotonic())
    limit = min(remaining, phase_cap) if phase_cap is not None else remaining
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = limit
    solver.parameters.random_seed = seed
    solver.parameters.num_search_workers = num_workers
    return solver


def _apply_hints(
    model: cp_model.CpModel,
    x_vars: dict[tuple[str, str], cp_model.IntVar],
    prev_solution: dict[tuple[str, str], int],
) -> None:
    model.ClearHints()
    for key, var in x_vars.items():
        if key in prev_solution:
            model.AddHint(var, prev_solution[key])


def solve_event(
    event: EventInput,
    time_limit_seconds: float = DEFAULT_TIME_LIMIT_SECONDS,
    seed: int = DEFAULT_SEED,
    num_workers: int = DEFAULT_NUM_WORKERS,
    plan_version: int = 1,
    mode: SolverMode = "optimize",
    previous_assignments: dict[str, str] | None = None,
) -> SolverResult:
    """Solve seating optimization or repair using sparse CP-SAT and validate independently."""
    if mode not in ("optimize", "repair"):
        raise ValueError(f"Unsupported solver mode: {mode!r}")

    start_time = time.monotonic()
    deadline = start_time + max(0.5, float(time_limit_seconds))
    eff_prev = previous_assignments if mode == "repair" else None

    # Step 1: Necessary-condition prechecks before building CP-SAT model
    diag = run_diagnostics(event, mode=mode, previous_assignments=eff_prev)
    if diag["has_proven_shortage"]:
        elapsed = round(time.monotonic() - start_time, 4)
        return SolverResult(
            assignments={},
            solver_status="INFEASIBLE",
            metrics={
                "venue_id": event.venue.venue_id,
                "confirmed_guests": diag["summary"]["confirmed_guests"],
                "solver": {
                    "mode": mode,
                    "seed": seed,
                    "num_workers": num_workers,
                    "time_limit_seconds": time_limit_seconds,
                    "elapsed_seconds": elapsed,
                    "stopped_at_diagnostics": True,
                    "infeasibility_source": "diagnostics",
                    "phases": [],
                },
            },
            input_version=event.input_version,
            plan_version=plan_version,
            validated=False,
            shortages=diag["shortages"],
            validation_errors=[],
        )

    venue = event.venue
    confirmed = sorted(event.confirmed_guests, key=lambda g: g.guest_id)
    usable_tables = sorted(
        (t for t in venue.tables if venue.is_table_usable(t)),
        key=lambda t: t.table_id,
    )

    if not confirmed:
        check = validate_plan(event, {}, mode=mode, previous_assignments=eff_prev)
        check["metrics"]["solver"] = {
            "mode": mode,
            "seed": seed,
            "num_workers": num_workers,
            "time_limit_seconds": time_limit_seconds,
            "elapsed_seconds": round(time.monotonic() - start_time, 4),
            "stopped_at_diagnostics": False,
            "infeasibility_source": None,
            "phases": [],
        }
        return SolverResult(
            assignments={},
            solver_status="OPTIMAL",
            metrics=check["metrics"],
            input_version=event.input_version,
            plan_version=plan_version,
            validated=check["valid"],
            shortages=[],
            validation_errors=check["violations"],
        )

    effective_locks, _ = resolve_effective_locks(
        event, mode=mode, previous_assignments=eff_prev
    )

    model = cp_model.CpModel()

    # Step 2: Sparse eligibility variables x[(guest_id, table_id)]
    eligible_tables: dict[str, list[str]] = {}
    x: dict[tuple[str, str], cp_model.IntVar] = {}
    tmap = venue.table_map()

    for g in confirmed:
        lock_tid = effective_locks.get(g.guest_id)
        elig: list[str] = []
        for t in usable_tables:
            if lock_tid is not None and t.table_id != lock_tid:
                continue
            if g.warmth_required and not venue.is_table_warm_working(t):
                continue
            if g.wheelchair_required and venue.verified_wheelchair_slots(t) <= 0:
                continue
            elig.append(t.table_id)
            x[(g.guest_id, t.table_id)] = model.NewBoolVar(f"x_{g.guest_id}_{t.table_id}")
        eligible_tables[g.guest_id] = elig
        if not elig:
            elapsed = round(time.monotonic() - start_time, 4)
            return SolverResult(
                assignments={},
                solver_status="INFEASIBLE",
                metrics={
                    "venue_id": venue.venue_id,
                    "confirmed_guests": len(confirmed),
                    "solver": {
                        "mode": mode,
                        "seed": seed,
                        "num_workers": num_workers,
                        "time_limit_seconds": time_limit_seconds,
                        "elapsed_seconds": elapsed,
                        "stopped_at_diagnostics": False,
                        "infeasibility_source": "domain_pruning",
                        "phases": [],
                    },
                },
                input_version=event.input_version,
                plan_version=plan_version,
                validated=False,
                shortages=[
                    ShortageItem(
                        category="guest_no_eligible_table",
                        required=1,
                        available=0,
                        short_by=1,
                        necessary=True,
                        message=(
                            f"Confirmed guest {g.guest_id} has no eligible table satisfying "
                            f"all hard requirements."
                        ),
                    )
                ],
                validation_errors=[],
            )

    # Hard constraint 1: Every confirmed guest gets exactly one table
    for g in confirmed:
        model.Add(sum(x[(g.guest_id, tid)] for tid in eligible_tables[g.guest_id]) == 1)

    # Hard constraints 2 & 3: Capacity and verified wheelchair slots
    for t in usable_tables:
        tid = t.table_id
        cap_vars = [x[(g.guest_id, tid)] for g in confirmed if (g.guest_id, tid) in x]
        if cap_vars:
            model.Add(sum(cap_vars) <= t.capacity)

        wc_vars = [
            x[(g.guest_id, tid)]
            for g in confirmed
            if g.wheelchair_required and (g.guest_id, tid) in x
        ]
        if wc_vars:
            model.Add(sum(wc_vars) <= venue.verified_wheelchair_slots(t))

    # Hard constraint 4: Conflict pairs cannot share a table
    for a, b in extract_conflict_pairs(event):
        common = set(eligible_tables[a]) & set(eligible_tables[b])
        for tid in sorted(common):
            model.Add(x[(a, tid)] + x[(b, tid)] <= 1)

    # Hard constraint 5: Mandatory caregiver pairs must share a table
    gset_confirmed = {g.guest_id for g in confirmed}
    for a, b in extract_caregiver_pairs(event):
        if a in gset_confirmed and b in gset_confirmed:
            union_tables = set(eligible_tables[a]) | set(eligible_tables[b])
            for tid in sorted(union_tables):
                va = x.get((a, tid))
                vb = x.get((b, tid))
                if va is not None and vb is not None:
                    model.Add(va == vb)
                elif va is not None:
                    model.Add(va == 0)
                elif vb is not None:
                    model.Add(vb == 0)

    # Step 3: Build lexicographic objective expressions
    # Weighted guest movements (repair mode only)
    move_terms = []
    move_const = 0
    if mode == "repair" and eff_prev:
        for g in confirmed:
            prev_tid = eff_prev.get(g.guest_id)
            if not prev_tid:
                # Newly confirmed (late RSVP) guest incurs move cost 0
                continue
            cost = move_cost_for_guest(g)
            var = x.get((g.guest_id, prev_tid))
            if var is not None:
                move_terms.append(cost * (1 - var))
            else:
                # Previous table is unusable, deleted, or ineligible: guest must move
                move_const += cost
    move_expr = (sum(move_terms) + move_const) if (move_terms or move_const) else 0

    # Unmet avoid_draught preferences
    draught_terms = [
        x[(g.guest_id, tid)]
        for g in confirmed
        if g.avoid_draught
        for tid in eligible_tables[g.guest_id]
        if venue.is_table_draughty(tmap[tid])
    ]
    draught_expr = sum(draught_terms) if draught_terms else 0

    # Family cohesion (minimize extra tables beyond 1 per multi-member family)
    family_members: dict[str, list[str]] = {}
    for g in confirmed:
        family_members.setdefault(g.family_id, []).append(g.guest_id)

    family_y_vars: list[cp_model.IntVar] = []
    multi_family_count = 0
    for fid, members in sorted(family_members.items()):
        if len(members) < 2:
            continue
        multi_family_count += 1
        candidate_tids: set[str] = set()
        for gid in members:
            candidate_tids.update(eligible_tables[gid])
        for tid in sorted(candidate_tids):
            yv = model.NewBoolVar(f"fam_{fid}_{tid}")
            family_y_vars.append(yv)
            for gid in members:
                if (gid, tid) in x:
                    model.Add(x[(gid, tid)] <= yv)
    family_splits_expr = (sum(family_y_vars) - multi_family_count) if multi_family_count else 0

    # Weighted friend-pair satisfaction
    friend_terms = []
    for idx, (a, b, w) in enumerate(extract_friend_pairs(event)):
        common = sorted(set(eligible_tables[a]) & set(eligible_tables[b]))
        for tid in common:
            sv = model.NewBoolVar(f"fr_{idx}_{tid}")
            model.Add(sv <= x[(a, tid)])
            model.Add(sv <= x[(b, tid)])
            friend_terms.append(w * sv)
    friend_expr = sum(friend_terms) if friend_terms else 0

    # Step 4: Configure lexicographic phases
    if mode == "repair":
        phases: list[tuple[str, str, object, float | None]] = [
            ("repair_move_cost", "min", move_expr, max(4.0, time_limit_seconds * 0.35)),
            ("avoid_draught", "min", draught_expr, max(3.0, time_limit_seconds * 0.2)),
            ("family_cohesion", "min", family_splits_expr, max(3.0, time_limit_seconds * 0.25)),
        ]
    else:
        phases = [
            ("avoid_draught", "min", draught_expr, max(4.0, time_limit_seconds * 0.4)),
            ("family_cohesion", "min", family_splits_expr, max(4.0, time_limit_seconds * 0.35)),
        ]
    if friend_terms:
        phases.append(("friend_pairs", "max", friend_expr, None))

    phase_log: list[dict] = []
    best_x: dict[tuple[str, str], int] = {}
    best_assignments: dict[str, str] = {}
    all_optimal = True
    last_status_str: SolverStatus = "UNKNOWN"

    for phase_name, direction, expr, cap in phases:
        if best_x and (deadline - time.monotonic()) < 0.25:
            all_optimal = False
            phase_log.append({"phase": phase_name, "status": "SKIPPED_TIME_BUDGET"})
            break

        if isinstance(expr, int) and best_x:
            phase_log.append({"phase": phase_name, "status": "TRIVIAL", "value": expr})
            continue

        if best_x:
            _apply_hints(model, x, best_x)

        if direction == "min":
            model.Minimize(expr)
        else:
            model.Maximize(expr)

        p_start = time.monotonic()
        solver = _make_cp_solver(deadline, cap, seed, num_workers)
        raw_status = solver.Solve(model)
        p_elapsed = round(time.monotonic() - p_start, 4)
        status_str: SolverStatus = STATUS_MAP.get(raw_status, "UNKNOWN")
        last_status_str = status_str

        if raw_status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            obj_val = int(round(solver.ObjectiveValue()))
            best_x = {key: int(solver.Value(var)) for key, var in x.items()}
            best_assignments = {
                gid: tid for (gid, tid), val in best_x.items() if val == 1
            }
            phase_log.append(
                {
                    "phase": phase_name,
                    "status": status_str,
                    "value": obj_val,
                    "elapsed_seconds": p_elapsed,
                }
            )
            if raw_status != cp_model.OPTIMAL:
                all_optimal = False
            if not isinstance(expr, int):
                if direction == "min":
                    model.Add(expr <= obj_val)
                else:
                    model.Add(expr >= obj_val)
        else:
            phase_log.append(
                {
                    "phase": phase_name,
                    "status": status_str,
                    "elapsed_seconds": p_elapsed,
                }
            )
            if not best_x:
                # Never treat UNKNOWN or MODEL_INVALID as proof of infeasibility
                elapsed = round(time.monotonic() - start_time, 4)
                shortages: list[ShortageItem] = []
                infeas_source = None
                if status_str == "INFEASIBLE":
                    infeas_source = "cp_sat"
                    shortages.append(
                        ShortageItem(
                            category="cp_sat_infeasible",
                            required=len(confirmed),
                            available=diag["summary"]["total_capacity"],
                            short_by=0,
                            necessary=False,
                            message=(
                                "CP-SAT proved no seating assignment satisfies all combined hard "
                                "constraints (no single shortage precheck caught it; inspect "
                                "conflicting pairs, caregiver groups, and locked tables together)."
                            ),
                        )
                    )
                return SolverResult(
                    assignments={},
                    solver_status=status_str,
                    metrics={
                        "venue_id": venue.venue_id,
                        "confirmed_guests": len(confirmed),
                        "solver": {
                            "mode": mode,
                            "seed": seed,
                            "num_workers": num_workers,
                            "time_limit_seconds": time_limit_seconds,
                            "elapsed_seconds": elapsed,
                            "stopped_at_diagnostics": False,
                            "infeasibility_source": infeas_source,
                            "phases": phase_log,
                        },
                    },
                    input_version=event.input_version,
                    plan_version=plan_version,
                    validated=False,
                    shortages=shortages,
                    validation_errors=[],
                )
            # Keep previous valid solution if a later soft phase did not complete
            all_optimal = False
            break

    final_status: SolverStatus = (
        "OPTIMAL" if all_optimal and last_status_str == "OPTIMAL" else "FEASIBLE"
    )
    elapsed = round(time.monotonic() - start_time, 4)

    # Step 5: Independent plain-Python validation (never reads CP-SAT state)
    check = validate_plan(
        event,
        best_assignments,
        mode=mode,
        previous_assignments=eff_prev,
    )
    metrics = dict(check["metrics"])
    metrics["solver"] = {
        "mode": mode,
        "seed": seed,
        "num_workers": num_workers,
        "time_limit_seconds": time_limit_seconds,
        "elapsed_seconds": elapsed,
        "stopped_at_diagnostics": False,
        "infeasibility_source": None,
        "sparse_variables": len(x),
        "phases": phase_log,
    }

    if not check["valid"]:
        # Never publish a plan that fails independent validation
        return SolverResult(
            assignments={},
            solver_status="MODEL_INVALID",
            metrics=metrics,
            input_version=event.input_version,
            plan_version=plan_version,
            validated=False,
            shortages=[],
            validation_errors=check["violations"],
        )

    return SolverResult(
        assignments=best_assignments,
        solver_status=final_status,
        metrics=metrics,
        input_version=event.input_version,
        plan_version=plan_version,
        validated=True,
        shortages=[],
        validation_errors=[],
    )
