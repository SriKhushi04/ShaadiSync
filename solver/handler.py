"""AWS Lambda entry point and CLI runner for the ShaadiSync solver."""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from .models import load_event_from_dir, load_event_from_payload
from .solver import DEFAULT_NUM_WORKERS, DEFAULT_SEED, DEFAULT_TIME_LIMIT_SECONDS, solve_event


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _run_payload(payload: dict) -> dict:
    event = load_event_from_payload(payload)
    mode = payload.get("mode", "optimize")
    time_limit = float(payload.get("time_limit_seconds", DEFAULT_TIME_LIMIT_SECONDS))
    seed = int(payload.get("seed", DEFAULT_SEED))
    num_workers = int(payload.get("num_workers", DEFAULT_NUM_WORKERS))
    plan_version = int(payload.get("plan_version", 1))
    return solve_event(
        event=event,
        mode=mode,
        time_limit_seconds=time_limit,
        seed=seed,
        num_workers=num_workers,
        input_version=event.input_version,
        plan_version=plan_version,
        previous_assignments=event.previous_assignments,
    )


def lambda_handler(event: dict, context=None) -> dict:
    """Async Lambda handler invoked by the API Lambda.

    Expects: {job_id, event_id, input_s3_key (optional), mode, input_version,
              plan_version, time_limit_seconds, seed, previous_plan_s3_key (optional)}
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

        # Load input bundle from S3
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
        }
        plan = _run_payload(payload)

        # Only publish validated plans as latest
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
            dynamo.update_item(
                Key={"pk": f"EVENT#{event_id}", "sk": "META"},
                UpdateExpression="SET latest_plan_version = :pv, updated_at = :now",
                ExpressionAttributeValues={":pv": plan_version, ":now": _now_iso()},
            )

        dynamo.update_item(
            Key={"pk": f"JOB#{job_id}", "sk": "META"},
            UpdateExpression=(
                "SET #s = :done, solver_status = :ss, validated = :val, "
                "plan_version = :pv, shortages = :sh, validation_errors = :ve, "
                "metrics = :m, plan_s3_key = :pk, updated_at = :now"
            ),
            ExpressionAttributeNames={"#s": "status"},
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
        return {"ok": plan["validated"], "job_id": job_id, "solver_status": plan["solver_status"]}
    except Exception as exc:
        dynamo.update_item(
            Key={"pk": f"JOB#{job_id}", "sk": "META"},
            UpdateExpression="SET #s = :failed, #err = :msg, updated_at = :now",
            ExpressionAttributeNames={"#s": "status", "#err": "error"},
            ExpressionAttributeValues={":failed": "FAILED", ":msg": str(exc), ":now": _now_iso()},
        )
        raise


def main() -> None:
    parser = argparse.ArgumentParser(description="Run ShaadiSync solver locally.")
    parser.add_argument("--payload-json", help="Path to JSON payload file (or '-' for stdin).")
    parser.add_argument("--data-dir", type=Path, help="Directory with guests.csv, venue.json, relationships.json.")
    parser.add_argument("--mode", choices=["optimize", "repair"], default="optimize")
    parser.add_argument("--previous-plan", type=Path, help="Path to previous plan JSON for repair mode.")
    parser.add_argument("--time-limit", type=float, default=DEFAULT_TIME_LIMIT_SECONDS)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--workers", type=int, default=DEFAULT_NUM_WORKERS)
    parser.add_argument("--output", type=Path, help="Optional output file path; prints JSON to stdout if omitted.")
    args = parser.parse_args()

    if args.payload_json:
        raw = sys.stdin.read() if args.payload_json == "-" else Path(args.payload_json).read_text(encoding="utf-8")
        plan = _run_payload(json.loads(raw))
    elif args.data_dir:
        prev = None
        if args.previous_plan:
            prev = json.loads(args.previous_plan.read_text(encoding="utf-8")).get("assignments")
        event = load_event_from_dir(args.data_dir, previous_assignments=prev)
        plan = solve_event(
            event=event,
            mode=args.mode,
            time_limit_seconds=args.time_limit,
            seed=args.seed,
            num_workers=args.workers,
            previous_assignments=prev,
        )
    else:
        parser.error("Provide either --payload-json or --data-dir")
        return

    out = json.dumps(plan, indent=2)
    if args.output:
        args.output.write_text(out + "\n", encoding="utf-8")
    else:
        sys.stdout.write(out + "\n")


if __name__ == "__main__":
    main()
