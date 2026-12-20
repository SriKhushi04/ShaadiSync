#!/usr/bin/env python3
"""Reproducible multi-scenario benchmark runner for the 400-guest synthetic dataset.

Runs real CP-SAT solves (never hardcoded numbers) for:
  1. 400-guest optimization (baseline)
  2. 400-guest repair (unchanged baseline stability)
  3. Heater failure repair (warm heater without locked warm guests)
  4. Table removal repair (deactivate a table with no locked guests)
  5. Late RSVP repair (+2 newly confirmed guests: 1 warm+no-draught, 1 normal)
  6. Fresh optimization of the identical late RSVP input, scored against the baseline
"""

from __future__ import annotations

import argparse
import platform
import time
from pathlib import Path

import ortools

from .models import EventInput, Guest, Heater, Table, Venue, load_event_from_dir
from .solver import DEFAULT_NUM_WORKERS, DEFAULT_SEED, DEFAULT_TIME_LIMIT_SECONDS, solve_event
from .validator import validate_plan


def _print_result(
    label: str,
    event: EventInput,
    result,
    wall_elapsed: float,
    mode: str,
    previous_assignments: dict[str, str] | None,
) -> None:
    val = validate_plan(event, result.assignments, mode=mode, previous_assignments=previous_assignments)
    if result.validated and not val["valid"]:
        raise RuntimeError(f"{label}: independent validation failed: {val['violations']}")
    m = {**result.metrics, **val["metrics"]}
    smeta = m.get("solver", {})
    print(f"\n--- {label} ---")
    print(f"  Solver status:        {result.solver_status}")
    print(f"  Validated flag:       {result.validated}")
    print(f"  Elapsed wall (s):     {wall_elapsed}")
    print(f"  Assignments count:    {len(result.assignments)}")
    print(f"  Hard violations:      {len(val['violations'])}")
    print(f"  Infeasibility source: {smeta.get('infeasibility_source')}")
    if result.shortages:
        for sh in result.shortages[:3]:
            print(f"  Shortage:             {sh.message}")
    if val["valid"]:
        print(f"  Unmet avoid_draught:  {m.get('unmet_avoid_draught')}")
        print(f"  Family splits:        {m.get('family_splits')} ({m.get('family_cohesion_pairs')}/{m.get('family_total_pairs')} pairs)")
        print(f"  Friend pairs:         {m.get('friend_pairs_satisfied')}/{m.get('friend_pairs_total')} (weight {m.get('friend_weight_satisfied')}/{m.get('friend_weight_total')})")
        print(f"  Moved guests:         {m.get('moved_guests')} (weighted cost {m.get('weighted_move_cost')})")
        print(f"  Newly seated:         {m.get('newly_seated_count')} {m.get('newly_seated_guest_ids')}")
    print(f"  Phases:               {smeta.get('phases', [])}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark ShaadiSync CP-SAT optimize & repair.")
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=Path(__file__).resolve().parent.parent / "datasets",
    )
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--time-limit", type=float, default=DEFAULT_TIME_LIMIT_SECONDS)
    parser.add_argument("--workers", type=int, default=DEFAULT_NUM_WORKERS)
    args = parser.parse_args()

    event = load_event_from_dir(args.data_dir)
    print("=== ShaadiSync Solver Benchmark (Optimize + Repair) ===")
    print(f"Python:           {platform.python_version()}")
    print(f"OR-Tools:         {ortools.__version__}")
    print(f"Dataset:          {args.data_dir}")
    print(f"Venue ID:         {event.venue.venue_id}")
    print(f"Confirmed guests: {len(event.confirmed_guests)}")
    print(f"Tables:           {len(event.venue.tables)}")
    print(f"Seed:             {args.seed}")
    print(f"Workers:          {args.workers}")
    print(f"Time limit (s):   {args.time_limit}")

    # 1. Baseline 400-guest optimization
    t0 = time.monotonic()
    opt = solve_event(
        event,
        time_limit_seconds=args.time_limit,
        seed=args.seed,
        num_workers=args.workers,
        mode="optimize",
    )
    _print_result("1. Optimize (400 guests baseline)", event, opt, round(time.monotonic() - t0, 4), "optimize", None)
    if not opt.validated:
        print("Baseline optimize failed validation; skipping repair scenarios.")
        raise SystemExit(1)

    base_assignments = opt.assignments

    # 2. Repair on unchanged baseline
    t0 = time.monotonic()
    rep_same = solve_event(
        event,
        time_limit_seconds=args.time_limit,
        seed=args.seed,
        num_workers=args.workers,
        mode="repair",
        previous_assignments=base_assignments,
    )
    _print_result("2. Repair (unchanged 400 guests)", event, rep_same, round(time.monotonic() - t0, 4), "repair", base_assignments)

    # 3. Heater failure repair (pick warm heater with no locked warm guests)
    tmap = event.venue.table_map()
    locked_warm_heaters = {
        tmap[g.locked_table].heater_id
        for g in event.confirmed_guests
        if g.locked_table and g.warmth_required and tmap[g.locked_table].heater_id
    }
    warm_heaters = sorted({t.heater_id for t in event.venue.tables if t.zone == "warm" and t.heater_id})
    target_heater = next((h for h in warm_heaters if h not in locked_warm_heaters), warm_heaters[0])
    failed_heaters = [
        Heater(heater_id=h.heater_id, working=(False if h.heater_id == target_heater else h.working))
        for h in event.venue.heaters
    ]
    ev_heater = EventInput(
        guests=event.guests,
        venue=Venue(venue_id=event.venue.venue_id, heaters=failed_heaters, tables=event.venue.tables),
        relationships=event.relationships,
        input_version=2,
    )
    t0 = time.monotonic()
    rep_heater = solve_event(
        ev_heater,
        time_limit_seconds=args.time_limit,
        seed=args.seed,
        num_workers=args.workers,
        mode="repair",
        previous_assignments=base_assignments,
    )
    _print_result(
        f"3. Repair (heater {target_heater} failure)",
        ev_heater,
        rep_heater,
        round(time.monotonic() - t0, 4),
        "repair",
        base_assignments,
    )

    # 4. Table removal repair (deactivate first occupied normal table with no locked guests)
    locked_tables = {g.locked_table for g in event.confirmed_guests if g.locked_table}
    locked_state_tables = {
        base_assignments[g.guest_id]
        for g in event.confirmed_guests
        if g.arrival_state == "locked" and g.guest_id in base_assignments
    }
    protected = locked_tables | locked_state_tables
    target_table = next(
        t.table_id
        for t in event.venue.tables
        if t.zone == "normal" and t.table_id not in protected and t.table_id in base_assignments.values()
    )
    mod_tables = [
        Table.model_validate({**t.model_dump(), "active": False}) if t.table_id == target_table else t
        for t in event.venue.tables
    ]
    ev_table = EventInput(
        guests=event.guests,
        venue=Venue(venue_id=event.venue.venue_id, heaters=event.venue.heaters, tables=mod_tables),
        relationships=event.relationships,
        input_version=3,
    )
    t0 = time.monotonic()
    rep_table = solve_event(
        ev_table,
        time_limit_seconds=args.time_limit,
        seed=args.seed,
        num_workers=args.workers,
        mode="repair",
        previous_assignments=base_assignments,
    )
    _print_result(
        f"4. Repair (table {target_table} removed / active=False)",
        ev_table,
        rep_table,
        round(time.monotonic() - t0, 4),
        "repair",
        base_assignments,
    )

    # 5. Late RSVP repair (+2 newly confirmed guests)
    extra_guests = [
        Guest(
            guest_id="G9001", family_id="F901", rsvp="confirmed",
            warmth_required=True, avoid_draught=True, wheelchair_required=False,
            caregiver_id=None, locked_table=None, arrival_state="not_arrived",
        ),
        Guest(
            guest_id="G9002", family_id="F901", rsvp="confirmed",
            warmth_required=False, avoid_draught=False, wheelchair_required=False,
            caregiver_id=None, locked_table=None, arrival_state="not_arrived",
        ),
    ]
    ev_rsvp = EventInput(
        guests=event.guests + extra_guests,
        venue=event.venue,
        relationships=event.relationships,
        input_version=4,
    )
    t0 = time.monotonic()
    rep_rsvp = solve_event(
        ev_rsvp,
        time_limit_seconds=args.time_limit,
        seed=args.seed,
        num_workers=args.workers,
        mode="repair",
        previous_assignments=base_assignments,
    )
    _print_result(
        "5. Repair (late RSVP +2 confirmed guests)",
        ev_rsvp,
        rep_rsvp,
        round(time.monotonic() - t0, 4),
        "repair",
        base_assignments,
    )


    # Score both methods against the same original guest assignments.
    t0 = time.monotonic()
    fresh = solve_event(ev_rsvp, time_limit_seconds=args.time_limit, seed=args.seed,
                        num_workers=args.workers, mode="optimize")
    _print_result("6. Full optimize (same late RSVP +2)", ev_rsvp, fresh,
                  round(time.monotonic() - t0, 4), "optimize", base_assignments)
    if not all(r.validated for r in (rep_same, rep_heater, rep_table, rep_rsvp, fresh)):
        raise SystemExit("One or more scenarios failed validation")


if __name__ == "__main__":
    main()
