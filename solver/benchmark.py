#!/usr/bin/env python3
"""Reproducible benchmark runner for the 400-guest synthetic dataset."""

from __future__ import annotations

import argparse
import platform
import time
from pathlib import Path

import ortools

from .models import load_event_from_dir
from .solver import DEFAULT_NUM_WORKERS, DEFAULT_SEED, DEFAULT_TIME_LIMIT_SECONDS, solve_event
from .validator import validate_plan


def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark the ShaadiSync CP-SAT solver.")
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
    t0 = time.monotonic()
    result = solve_event(
        event,
        time_limit_seconds=args.time_limit,
        seed=args.seed,
        num_workers=args.workers,
    )
    wall_elapsed = round(time.monotonic() - t0, 4)

    # Re-run independent validation explicitly for benchmark reporting
    val = validate_plan(event, result.assignments)
    m = result.metrics
    solver_meta = m.get("solver", {})

    print("=== ShaadiSync Solver Benchmark ===")
    print(f"Python:             {platform.python_version()}")
    print(f"OR-Tools:           {ortools.__version__}")
    print(f"Dataset:            {args.data_dir}")
    print(f"Venue ID:           {event.venue.venue_id}")
    print(f"Confirmed guests:   {len(event.confirmed_guests)}")
    print(f"Tables:             {len(event.venue.tables)}")
    print(f"Seed:               {args.seed}")
    print(f"Workers:            {args.workers}")
    print(f"Time limit (s):     {args.time_limit}")
    print(f"Sparse variables:   {solver_meta.get('sparse_variables', 'N/A')}")
    print(f"Solver status:      {result.solver_status}")
    print(f"Validated flag:     {result.validated}")
    print(f"Elapsed wall (s):   {wall_elapsed}")
    print(f"Assignments count:  {len(result.assignments)}")
    print(f"Hard violations:    {len(val['violations'])}")
    if val["violations"]:
        for v in val["violations"][:10]:
            print(f"  - {v}")
    print(f"Unmet draught:      {m.get('unmet_avoid_draught', 'N/A')}")
    print(f"Family splits:      {m.get('family_splits', 'N/A')}")
    print(
        f"Family cohesion:    {m.get('family_cohesion_pairs', 'N/A')}"
        f"/{m.get('family_total_pairs', 'N/A')} pairs"
    )
    print(
        f"Friend pairs:       {m.get('friend_pairs_satisfied', 'N/A')}"
        f"/{m.get('friend_pairs_total', 'N/A')} "
        f"(weight {m.get('friend_weight_satisfied', 'N/A')}/{m.get('friend_weight_total', 'N/A')})"
    )
    print("Phases:")
    for ph in solver_meta.get("phases", []):
        print(f"  - {ph}")


if __name__ == "__main__":
    main()
