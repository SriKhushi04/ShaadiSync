# ShaadiSync Solver Integration & Handoff Guide

Canonical dataset source: `datasets/` (`guests.csv`, `venue.json`, `relationships.json`).  
*(Local startup in `api/src/server.js` seeds directly from `datasets/`.)*

## Runtime & Dependencies

- **Target AWS Lambda runtime**: Python `3.12` (local verification ran on Python `3.13.1`, OR-Tools `9.15.6755`, Pydantic `2.14.4`).
- **Production runtime deps** ([requirements.txt](requirements.txt)): `ortools>=9.10`, `pydantic>=2.0` (`boto3` is pre-installed in AWS Lambda Python 3.12).
- **Development/test deps** ([requirements-dev.txt](requirements-dev.txt)): `-r requirements.txt` + `pytest>=8.0`.
- **Architecture invariant**: `solver/models.py`, `solver/diagnostics.py`, and `solver/validator.py` contain **zero** OR-Tools imports.

## Input JSON Structure

Payload accepted by `solver/handler.py` (`--payload-json` / stdin / Lambda event after S3 fetch):

```json
{
  "guests_csv": "guest_id,family_id,rsvp,warmth_required,avoid_draught,wheelchair_required,caregiver_id,locked_table,arrival_state\nG0001,F001,confirmed,true,true,true,G0002,T01,seated",
  "venue": {
    "venue_id": "winter-courtyard-v2",
    "heaters": [{ "heater_id": "H01", "working": true }],
    "tables": [
      {
        "table_id": "T01",
        "x": 90,
        "y": 95,
        "zone": "warm",
        "capacity": 10,
        "wheelchair_slots": 2,
        "route_verified": true,
        "draught_exposed": false,
        "heater_id": "H01",
        "active": true,
        "approved": true
      }
    ]
  },
  "relationships": [
    { "a": "G0001", "b": "G0003", "type": "conflict", "mandatory": true, "weight": 100 }
  ],
  "input_version": 1,
  "plan_version": 1,
  "mode": "optimize",
  "previous_assignments": null,
  "time_limit_seconds": 20,
  "seed": 42,
  "num_workers": 4
}
```

> **Note**: `venue.tables[].draught_exposed` (`bool`) is **required** (approved contract addition). Omitting it returns `solver_status: "MODEL_INVALID"`, `validated: false`, and `validation_errors` naming the missing field.

## Output JSON Structure

```json
{
  "assignments": { "G0001": "T01", "G0002": "T01" },
  "solver_status": "OPTIMAL",
  "metrics": {
    "venue_id": "winter-courtyard-v2",
    "confirmed_guests": 2,
    "assigned_guests": 2,
    "tables_used": 1,
    "usable_capacity": 10,
    "occupancy_rate": 0.2,
    "unmet_avoid_draught": 0,
    "family_splits": 0,
    "family_cohesion_pairs": 1,
    "family_total_pairs": 1,
    "friend_pairs_satisfied": 0,
    "friend_pairs_total": 0,
    "friend_weight_satisfied": 0,
    "friend_weight_total": 0,
    "moved_guests": 0,
    "moved_guest_ids": [],
    "weighted_move_cost": 0,
    "newly_seated_count": 0,
    "newly_seated_guest_ids": [],
    "solver": {
      "mode": "optimize",
      "seed": 42,
      "num_workers": 4,
      "time_limit_seconds": 20.0,
      "elapsed_seconds": 0.04,
      "stopped_at_diagnostics": false,
      "infeasibility_source": null,
      "sparse_variables": 2,
      "phases": []
    }
  },
  "input_version": 1,
  "plan_version": 1,
  "validated": true,
  "shortages": [],
  "validation_errors": []
}
```

## Optimize vs Repair Modes

| Mode | Required extra field | Lexicographic objective priority (after hard constraints) |
| --- | --- | --- |
| `optimize` | None (`previous_assignments: null`) | 1. Minimize unmet `avoid_draught` -> 2. Maximize family cohesion (min splits) -> 3. Maximize weighted friend pairs |
| `repair` | `previous_assignments: { guest_id: table_id }` | 1. Minimize weighted moves -> 2. Minimize unmet `avoid_draught` -> 3. Maximize family cohesion -> 4. Maximize weighted friend pairs |

**Repair movement costs**:
- `not_arrived`: `1`
- `checked_in`: `5`
- `seated`: `10`
- `locked` (`arrival_state == "locked"` or `locked_table != null`): **never moved** (hard-pinned; if their table becomes unusable/missing/non-warm/unverified, repair returns `INFEASIBLE` with shortage details).
- Guests present in the new input but absent from `previous_assignments` (late RSVPs): cost `0`, listed in `metrics.newly_seated_guest_ids`.

## Solver Statuses & Error Handling

- `OPTIMAL`: Proven optimal across all active lexicographic phases; independently validated when `validated: true`.
- `FEASIBLE`: Valid solution found within time limit, but at least one soft phase did not prove optimality.
- `INFEASIBLE`: Proven impossible — check `metrics.solver.infeasibility_source`:
  - `"diagnostics"`: Proven necessary shortage before CP-SAT (e.g., total capacity, warm seats, verified wheelchair slots, overlapping warm+WC slots, invalid/conflicting locks, caregiver group unfit).
  - `"domain_pruning"`: A confirmed guest has zero eligible tables.
  - `"cp_sat"`: Combinatorial infeasibility proved by CP-SAT (no simple shortage precheck caught it; `shortages[].necessary == false`).
- `UNKNOWN`: Solver stopped without finding a solution or proving infeasibility. **Never** treat as `INFEASIBLE`.
- `MODEL_INVALID`: Input validation failed, CP-SAT rejected the model, or the independent validator rejected the output. Invalid plans are **never** published (`assignments` is `{}` and `validated` is `false`).

For CLI `--payload-json -`:
- Invalid JSON, Pydantic validation failures, missing `previous_assignments`, and `INFEASIBLE` results return structured JSON on stdout with **exit code `0`** so `api/src/solverRunner.js` parses `shortages`, `validation_errors`, and `error` cleanly.
- Truly unexpected runtime exceptions emit structured error JSON on stdout, write a summary to stderr, and exit with code **`1`**.

## CLI Invocation Examples

```bash
# Local subprocess invocation (exact shape used by api/src/solverRunner.js)
python -m solver.handler --payload-json - < payload.json

# Optimize directly from datasets/
solver/.venv/Scripts/python.exe -m solver.handler --data-dir datasets --mode optimize --time-limit 20 --seed 42 --output plan_v1.json

# Repair from a previous plan JSON
solver/.venv/Scripts/python.exe -m solver.handler --data-dir datasets --mode repair --previous-plan plan_v1.json --time-limit 20 --seed 42 --output plan_v2.json

# Run 5-scenario 400-guest benchmark
solver/.venv/Scripts/python.exe -m solver.benchmark

# Run solver pytest suite
solver/.venv/Scripts/python.exe -m pytest -v tests/test_solver.py
```

## Node/Express Backend Integration Notes

- `api/src/solverRunner.js` already invokes `python -m solver.handler --payload-json -` with `{guests_csv, venue, relationships, input_version, plan_version, mode, previous_assignments, time_limit_seconds, seed}` and reads `{validated, solver_status, assignments, metrics, shortages, validation_errors}` — no change needed in `solverRunner.js`.
- **AWS Lambda (`solver.handler.lambda_handler`)** expects `{job_id, event_id, input_version, plan_version, mode, input_s3_key?, previous_plan_s3_key?, time_limit_seconds?, seed?, num_workers?}`, writes validated plans only to S3 (`events/{event_id}/plans/v{plan_version}.json`) and DynamoDB (`EVENT#{event_id}/PLAN#{v:08d}`), and updates `JOB#{job_id}/META`.
- **Resolved integration follow-ups**:
  1. `api/src/server.js` already seeds `demo-winter` from `datasets/`.
  2. `api/src/validation.js` already enforces `draught_exposed: bool` and accepts `relationships: null` as `[]`, matching `solver/models.py`.
  3. `frontend/src/components/TableInspector.jsx` already exposes the `draught_exposed` toggle.
  4. Remaining cloud deployment work (SAM build context, missing API Gateway routes, atomic `AwsStore` revisions) is tracked in [TEAM_HANDOFF.md](../TEAM_HANDOFF.md).
