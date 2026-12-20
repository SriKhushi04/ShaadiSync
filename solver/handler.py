"""AWS Lambda entry point and CLI runner for the ShaadiSync solver core.

Compatible with:
- Local subprocess invocation from api/src/solverRunner.js:
    python -m solver.handler --payload-json -
- Standalone CLI runs from a dataset directory:
    python -m solver.handler --data-dir datasets --mode optimize
- Python 3.12 AWS Lambda invocation (`solver.handler.lambda_handler`)
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from pydantic import ValidationError

from .models import SolverResult, load_event_from_dir, load_event_from_payload
from .solver import (
    DEFAULT_NUM_WORKERS,
    DEFAULT_SEED,
    DEFAULT_TIME_LIMIT_SECONDS,
    solve_event,
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _error_result(
    message: str,
    input_version: int = 1,
    plan_version: int = 1,
    solver_status: str = "MODEL_INVALID",
    errors: list[str] | None = None,
) -> dict:
    """Build a contract-compatible structured error dictionary."""
    safe_iv = input_version if isinstance(input_version, int) and not isinstance(input_version, bool) and input_version >= 1 else 1
    safe_pv = plan_version if isinstance(plan_version, int) and not isinstance(plan_version, bool) and plan_version >= 1 else 1
    result = SolverResult(
        assignments={},
        solver_status=solver_status,  # type: ignore[arg-type]
        metrics={},
        input_version=safe_iv,
        plan_version=safe_pv,
        validated=False,
        shortages=[],
        validation_errors=errors if errors is not None else [message],
    )
    out = result.model_dump()
    out["error"] = message
    return out


def _run_payload(payload: object) -> dict:
    """Validate payload, run optimize or repair, and return serialized dict."""
    if not isinstance(payload, dict):
        return _error_result("Solver payload must be a JSON object")

    raw_iv = payload.get("input_version", 1)
    raw_pv = payload.get("plan_version", 1)

    try:
        mode = payload.get("mode", "optimize")
        if mode not in ("optimize", "repair"):
            return _error_result(
                f"Invalid mode {mode!r}; expected 'optimize' or 'repair'",
                input_version=raw_iv,
                plan_version=raw_pv,
            )

        event, previous_assignments = load_event_from_payload(payload)
        if mode == "repair" and previous_assignments is None:
            return _error_result(
                "Repair mode requires 'previous_assignments' mapping",
                input_version=event.input_version,
                plan_version=raw_pv,
            )

        time_limit = float(payload.get("time_limit_seconds", DEFAULT_TIME_LIMIT_SECONDS))
        seed = int(payload.get("seed", DEFAULT_SEED))
        num_workers = int(payload.get("num_workers", DEFAULT_NUM_WORKERS))
        if isinstance(raw_pv, bool) or not isinstance(raw_pv, int) or raw_pv < 1:
            return _error_result(
                f"Invalid plan_version {raw_pv!r}; expected positive integer",
                input_version=event.input_version,
            )
        plan_version = raw_pv
    except ValidationError as exc:
        msgs = [f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}" for err in exc.errors()]
        return _error_result(
            "Input validation failed",
            input_version=raw_iv,
            plan_version=raw_pv,
            errors=msgs,
        )
    except (ValueError, TypeError) as exc:
        return _error_result(
            str(exc),
            input_version=raw_iv,
            plan_version=raw_pv,
        )

    result = solve_event(
        event=event,
        time_limit_seconds=time_limit,
        seed=seed,
        num_workers=num_workers,
        plan_version=plan_version,
        mode=mode,
        previous_assignments=previous_assignments,
    )
    return result.model_dump()


def lambda_handler(event: dict, context=None) -> dict:
    """Async AWS Lambda handler (Python 3.12) invoked by the API Lambda.

    Expected event keys:
        job_id, event_id, input_version, plan_version, mode ('optimize'|'repair'),
        input_s3_key (optional), previous_plan_s3_key (optional),
        time_limit_seconds (optional), seed (optional), num_workers (optional)
    """
    import boto3

    table_name = os.environ["EVENTS_TABLE"]
    bucket_name = os.environ["PLANS_BUCKET"]
    dynamo = boto3.resource("dynamodb").Table(table_name)
    s3 = boto3.client("s3")

    job_id = event["job_id"]
    event_id = event["event_id"]
    mode = event.get("mode", "optimize")
    input_version = int(event["input_version"])
    plan_version = int(event["plan_version"])

    try:
        dynamo.update_item(
            Key={"pk": f"JOB#{job_id}", "sk": "META"},
            UpdateExpression="SET #s = :running, updated_at = :now",
            ExpressionAttributeNames={"#s": "status"},
            ExpressionAttributeValues={":running": "RUNNING", ":now": _now_iso()},
        )

        input_key = event.get("input_s3_key") or f"events/{event_id}/inputs/v{input_version}.json"
        raw_input = json.loads(s3.get_object(Bucket=bucket_name, Key=input_key)["Body"].read())

        previous_assignments = None
        prev_key = event.get("previous_plan_s3_key")
        if prev_key:
            prev_plan = json.loads(s3.get_object(Bucket=bucket_name, Key=prev_key)["Body"].read())
            previous_assignments = prev_plan.get("assignments")

        payload = {
            **raw_input,
            "mode": mode,
            "input_version": input_version,
            "plan_version": plan_version,
            "previous_assignments": previous_assignments,
            "time_limit_seconds": event.get("time_limit_seconds", DEFAULT_TIME_LIMIT_SECONDS),
            "seed": event.get("seed", DEFAULT_SEED),
            "num_workers": event.get("num_workers", DEFAULT_NUM_WORKERS),
        }
        plan = _run_payload(payload)
        if event.get("previous_plan_version") is not None:
            plan["previous_plan_version"] = int(event["previous_plan_version"])

        # Publish ONLY independently validated feasible/optimal plans
        plan_key = None
        if plan["validated"] and plan["solver_status"] in ("OPTIMAL", "FEASIBLE"):
            plan_key = f"events/{event_id}/plans/v{plan_version}.json"
            s3.put_object(
                Bucket=bucket_name,
                Key=plan_key,
                Body=json.dumps(plan).encode("utf-8"),
                ContentType="application/json",
            )
            dynamo.put_item(
                Item={
                    "pk": f"EVENT#{event_id}",
                    "sk": f"PLAN#{plan_version:08d}",
                    "plan_version": plan_version,
                    "input_version": input_version,
                    "solver_status": plan["solver_status"],
                    "validated": True,
                    "s3_key": plan_key,
                    "metrics": json.dumps(plan["metrics"]),
                    "created_at": _now_iso(),
                }
            )
            try:
                dynamo.update_item(
                    Key={"pk": f"EVENT#{event_id}", "sk": "META"},
                    UpdateExpression="SET latest_plan_version = :pv, updated_at = :now",
                    ConditionExpression="input_version = :iv",
                    ExpressionAttributeValues={
                        ":pv": plan_version,
                        ":iv": input_version,
                        ":now": _now_iso(),
                    },
                )
            except Exception as cond_exc:
                if getattr(cond_exc, "response", {}).get("Error", {}).get("Code") != "ConditionalCheckFailedException":
                    raise

        dynamo.update_item(
            Key={"pk": f"JOB#{job_id}", "sk": "META"},
            UpdateExpression=(
                "SET #s = :done, solver_status = :ss, validated = :val, "
                "plan_version = :pv, shortages = :sh, validation_errors = :ve, "
                "#m = :m, plan_s3_key = :pk, updated_at = :now"
            ),
            ExpressionAttributeNames={"#s": "status", "#m": "metrics"},
            ExpressionAttributeValues={
                ":done": "COMPLETED" if plan["validated"] else "FAILED",
                ":ss": plan["solver_status"],
                ":val": plan["validated"],
                ":pv": plan_version,
                ":sh": json.dumps(plan.get("shortages", [])),
                ":ve": json.dumps(plan.get("validation_errors", [])),
                ":m": json.dumps(plan.get("metrics", {})),
                ":pk": plan_key or "",
                ":now": _now_iso(),
            },
        )
        return {
            "ok": plan["validated"],
            "job_id": job_id,
            "solver_status": plan["solver_status"],
            "plan_version": plan_version,
        }
    except Exception as exc:
        dynamo.update_item(
            Key={"pk": f"JOB#{job_id}", "sk": "META"},
            UpdateExpression="SET #s = :failed, #err = :msg, updated_at = :now",
            ExpressionAttributeNames={"#s": "status", "#err": "error"},
            ExpressionAttributeValues={":failed": "FAILED", ":msg": str(exc), ":now": _now_iso()},
        )
        raise


def main() -> None:
    parser = argparse.ArgumentParser(description="Run ShaadiSync solver via CLI or stdin JSON.")
    parser.add_argument("--payload-json", help="Path to JSON payload file (or '-' for stdin).")
    parser.add_argument("--data-dir", type=Path, help="Directory with guests.csv, venue.json, relationships.json.")
    parser.add_argument("--mode", choices=["optimize", "repair"], default="optimize")
    parser.add_argument("--previous-plan", type=Path, help="Path to previous plan JSON for repair mode.")
    parser.add_argument("--time-limit", type=float, default=DEFAULT_TIME_LIMIT_SECONDS)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--workers", type=int, default=DEFAULT_NUM_WORKERS)
    parser.add_argument("--output", type=Path, help="Optional output file path; prints JSON to stdout if omitted.")
    args = parser.parse_args()

    try:
        if args.payload_json:
            raw = (
                sys.stdin.read()
                if args.payload_json == "-"
                else Path(args.payload_json).read_text(encoding="utf-8")
            )
            try:
                payload = json.loads(raw)
            except json.JSONDecodeError as exc:
                plan = _error_result(f"Invalid JSON input: {exc}")
            else:
                plan = _run_payload(payload)
        elif args.data_dir:
            prev = None
            if args.previous_plan:
                prev_doc = json.loads(args.previous_plan.read_text(encoding="utf-8"))
                prev = prev_doc.get("assignments")
            if args.mode == "repair" and prev is None:
                plan = _error_result("Repair mode requires --previous-plan with 'assignments'")
            else:
                try:
                    event = load_event_from_dir(args.data_dir)
                except (ValidationError, ValueError, FileNotFoundError) as exc:
                    plan = _error_result(str(exc))
                else:
                    result = solve_event(
                        event=event,
                        time_limit_seconds=args.time_limit,
                        seed=args.seed,
                        num_workers=args.workers,
                        mode=args.mode,
                        previous_assignments=prev,
                    )
                    plan = result.model_dump()
        else:
            parser.error("Provide either --payload-json or --data-dir")
            return
    except Exception as exc:
        err_doc = _error_result(f"Unexpected solver error: {exc}")
        out = json.dumps(err_doc, indent=2)
        if args.output:
            args.output.write_text(out + "\n", encoding="utf-8")
        else:
            sys.stdout.write(out + "\n")
        sys.stderr.write(f"Unexpected solver error: {exc}\n")
        sys.exit(1)

    out = json.dumps(plan, indent=2)
    if args.output:
        args.output.write_text(out + "\n", encoding="utf-8")
    else:
        sys.stdout.write(out + "\n")


if __name__ == "__main__":
    main()
