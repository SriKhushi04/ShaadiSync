# ShaadiSync

ShaadiSync seats guests at a winter wedding, checks every mandatory rule, and repairs the plan when the guest list or venue changes. The sample contains **400 confirmed guests, 42 tables and 420 usable seats**. All sample guests are fictional.

**Handoff / 20 December 2026**

The React planner, Express API, local storage, Python solver and independent validator run together locally. The next owner is the AWS teammate. Review the [AWS integration checklist](#aws-integration-checklist) before deploying. See [TEAM_HANDOFF.md](TEAM_HANDOFF.md) for contributor ownership, deployment order and acceptance checks.

## Run locally

From the repository root, use Node.js with npm and Python with pip. The verified Windows environment used Node 24.13.1, Python 3.13.12 and OR-Tools 9.15.6755. Check versions with `node -v` and `python --version`.

```powershell
python -m venv solver/.venv
solver/.venv/Scripts/python.exe -m pip install -r solver/requirements-dev.txt
npm.cmd ci --prefix api
npm.cmd ci --prefix frontend
```

**Windows preview:** Double-click [Preview ShaadiSync.cmd](Preview%20ShaadiSync.cmd). It builds the frontend, seeds the demo, serves the API and UI on one loopback port and opens the browser. Keep the terminal open. If the browser does not launch, use the printed URL. Ctrl+C stops the server.

**Development:** In separate terminals run `npm run start --prefix api` and `npm run dev --prefix frontend`. Visit [localhost:5173](http://localhost:5173). Vite forwards `/api` to Express on port 3001. On macOS/Linux use `python3` to create the environment, `solver/.venv/bin/python` for Python commands and `npm` in place of `npm.cmd`.

Local mode keeps the event, plans and jobs in memory. Reloading the browser preserves saved data while the API runs. Restarting the API clears it. The launcher rebuilds on each start. Use a single running instance for a demo.

| Setting | Local behavior |
| --- | --- |
| `SOLVER_PYTHON` | Optional Python executable override. Defaults to the repo virtual environment, then Python on PATH. |
| `PORT` | Development API port, default 3001. Update the Vite proxy if changing it. The Windows preview chooses an available loopback port. |
| `SEED_DEMO` | Defaults to seeding `demo-winter` at local startup. Set to `false` to skip. |
| `VITE_API_BASE_URL` | Defaults to `/api`. Set at frontend build time for a hosted API. |
| `EVENTS_TABLE`, `PLANS_BUCKET`, `SOLVER_FUNCTION_NAME` | Leave all three unset locally. Configure together for AWS. |

## Planner walkthrough

1. Choose **Try the sample wedding**. The landing animation illustrates how seating changes. The planner reads real event inputs and runs the solver on demand.
2. **Venue** shows the SVG map, occupancy, heater state, wheelchair slots and draught exposure. Search or select a table and use **Save table** to edit it. New tables start unapproved. Set their X/Y coordinates and verify capacity, heating and accessibility before approval. Use **Active** to take a table out of service.
3. **Guests** supports guest, table and family search, family and RSVP filters, individual requirements, caregivers, locks and arrival states. Expand Relationships to add or remove conflicts, mandatory caregivers or weighted friendships. Guest CSV caregiver links are edited on the guest record.
4. **Optimize** creates a validated draft. Inspect the map and Review, then **Approve plan**. Input changes mark the old plan stale. Another operator's conflicting save returns 409. Reload before retrying.
5. **+ Late RSVP** adds one guest or a family in a single revision. For the demo add two confirmed guests under a new family ID. Use **Repair**. The button identifies the baseline. **Review** shows the old and new tables, new and removed guests, moves, weighted cost and solver phases. Approve the repair.
6. To demonstrate a shortage after that repair, deactivate T40, T41 and T42, saving each edit. Repair now reports 402 confirmed guests versus 390 seats, a deficit of 12. The last approved plan remains available and stale. Reactivate the tables to recover.
7. For a separate event, choose **Upload input** and preview the files. Creating the event opens its own URL with a unique event ID. Save the URL to return during the current API session. Use **Sample wedding** to switch back.

## Data and solver rules

The canonical sample lives in [datasets](datasets/). `python datasets/generate.py --seed 42` regenerates it and overwrites those three sample files. The older `data/fixtures/winter_wedding_400` venue lacks required draught flags. Use the current files for imports and AWS seeding.

| File | Contract |
| --- | --- |
| [guests.csv](datasets/guests.csv) | Required headers: `guest_id,family_id,rsvp,warmth_required,avoid_draught,wheelchair_required,caregiver_id,locked_table,arrival_state`. Use unique IDs and empty optional references. RSVP is confirmed, pending or cancelled. |
| [venue.json](datasets/venue.json) | `venue_id`, `heaters` with heater_id and working, and `tables` with table_id, x, y, zone (warm, normal, cold), capacity, wheelchair_slots, route_verified, draught_exposed, heater_id, active and approved. Slot counts must fit capacity. |
| [relationships.json](datasets/relationships.json) | Optional array of `{a,b,type,mandatory,weight}`. Use different existing guest IDs, a boolean mandatory flag, and a nonnegative integer weight. Types are conflict, caregiver and friends. |

Only confirmed guests receive a table. Hard constraints enforce capacity, active and approved tables, working heat in warm zones for mandatory warmth, verified wheelchair routes and slots, caregiver groups, conflicts and locks. [Diagnostics](solver/diagnostics.py) check overlapping needs before CP-SAT. The [independent validator](solver/validator.py) checks assignments and recomputes metrics without importing OR-Tools.

**Optimize** minimizes unmet draught preferences, then family splits, then maximizes weighted friend pairs. **Repair** runs a global CP-SAT solve with weighted movement first, followed by the same preferences. Moving a guest costs 1 for `not_arrived`, 5 for `checked_in` and 10 for `seated`. `locked` fixes an existing guest to their prior table during repair. Explicit table locks always apply. Newly seated and removed guests add no movement cost.

Only validated FEASIBLE or OPTIMAL plans can be published. FEASIBLE leaves some objective quality unproven. INFEASIBLE indicates a proven contradiction or shortage. UNKNOWN indicates an inconclusive solve. MODEL_INVALID signals a rejected model or failed validation. A subprocess timeout is a failed job with an error message. The default solver budget is 20 seconds, with 10 seconds of extra process headroom.

## API handoff

The [React client](frontend/src/api.js) calls [Express](api/src/app.js). Locally, [the runner](api/src/solverRunner.js) starts `python -X utf8 -m solver.handler --payload-json -` and sends a JSON snapshot over stdin. The [memory store](api/src/store/memory.js) tracks revisions. The AWS runner instead asynchronously invokes [solver.handler.lambda_handler](solver/handler.py) with job metadata and S3 keys.

| Method and path | Behavior |
| --- | --- |
| GET `/health` | API liveness |
| GET `/events/{id}/input` | Current input, parsed guests, counts, input revision, latest and approved versions |
| POST `/events/{id}/input/preview` | Validate the input and return normalized data and counts without writing |
| PUT `/events/{id}/input` | Save `{guests_csv,venue,relationships,expected_input_version}`. Use 0 for creation and the last read revision for edits. Legacy callers can omit the precondition. Invalid data returns 400. A mismatched revision returns 409 locally. |
| POST `/events/{id}/optimize` | Accept `{"seed":42,"time_limit_seconds":20,"expected_input_version":1}`. Returns 202 with job_id, event_id, input_version, plan_version, mode and status. |
| POST `/events/{id}/repair` | Same options plus `expected_baseline_version`. Defaults to the approved version or latest validated draft. An explicit `previous_plan_version` overrides that choice. Missing or changed baseline returns 409. |
| GET `/jobs/{id}` | Poll for QUEUED, RUNNING, COMPLETED, FAILED or SUPERSEDED. Inspect solver_status, validated, error, shortages, validation_errors and metrics. The UI retries transient failures and offers Resume job tracking. |
| GET `/events/{id}/plans/latest` | Latest validated draft, possibly stale. Compare its input_version with the current input. |
| GET `/events/{id}/plans/approved` or `/events/{id}/plans/{v}` | Approved plan or exact version. Use the job's plan_version to retrieve that job's result. Repair plans include previous_plan_version locally. |
| POST `/events/{id}/plans/{v}/approve` | Require current input and current latest plan. Returns 200 on success, 409 on stale or superseded versions. |

## Verification and measured results

Run from the repository root. The smoke test requires a running API. It creates a new synthetic event on every run, including when pointed at a hosted test stack.

```powershell
solver/.venv/Scripts/python.exe -m pytest -q tests
npm.cmd --prefix api test
npm.cmd --prefix frontend run build
solver/.venv/Scripts/python.exe -m solver.benchmark
node api/smoke.js http://127.0.0.1:3001
```

Local checks passed on Windows: **25 pytest cases, 17 Jest cases, the Vite production build and the live HTTP smoke test** (pytest and Jest re-verified on Python 3.13.5 / OR-Tools 9.15.6755; Vite build and live HTTP smoke test from the earlier integration pass). The pytest suite now includes cancellation freeing a seat with zero existing moves and orphaned-caregiver diagnostics. The Jest suite includes a live Node → Python → validator end-to-end test covering optimize, approval, late RSVP + cancellation repair, and an infeasible repair preserving the approved plan. The smoke script covers preview, upload, optimization, approval, stale approval rejection, late-family repair, an independently counted assignment diff, an impossible repair and retention of the prior plan.

Headless Edge also exercised the built UI through import, approval, adding two guests, repair, review, reapproval and the 12-seat shortage. Narrow-window checks covered search, guest edits, relationship creation, table creation and positioning, and keyboard selection. These browser checks were session runs. The test commands above cover the API, solver and production build.

One local benchmark run on Python 3.13.5, OR-Tools 9.15.6755, seed 42, four workers, 20-second solve budget. Times measure wall time around the solver call. Every result below passed independent validation with zero hard violations.

| Scenario | Status | Seconds | Existing guests moved | Weighted cost |
| --- | --- | ---: | ---: | ---: |
| Initial 400 guests | FEASIBLE | 20.17 | — | — |
| Unchanged repair | OPTIMAL | 5.62 | 0 | 0 |
| H01 fails | FEASIBLE | 16.88 | 30 | 69 |
| T11 deactivated | OPTIMAL | 3.50 | 12 | 32 |
| Late family of two, repair | OPTIMAL | 3.14 | 1 | 1 |
| Same family, fresh optimize | FEASIBLE | 18.51 | 383 | 1505 |

Each disruption starts from the original assignment. The final two rows use identical changed inputs. Movement is recomputed against the original plan for both. Fresh optimization has no movement objective. Parallel search and time limits can change the results on repeated runs. AWS performance is unmeasured.

## AWS integration checklist

The [SAM template](infra/template.yaml), [Lambda API wrapper](api/src/lambda.js), [AWS store](api/src/store/aws.js) and solver Lambda handler are starting points. The cloud path still needs the following work.

1. **Package and smoke-test the native solver.** The template points the Python build at the repository root while requirements live under solver/. Package the solver module and its dependencies for the target Lambda runtime and architecture. Verify native OR-Tools imports, a small solve, and the 400-guest case. Check that both configured runtimes are supported before deploying.
2. **Expose the newer routes.** Add POST `/events/{id}/input/preview` and GET `/events/{id}/plans/{v}` to API Gateway. The latter must also reach the approved alias. Keep the existing literal latest route. Configure EVENTS_TABLE and PLANS_BUCKET on both functions and SOLVER_FUNCTION_NAME on Express.
3. **Match local revision semantics.** AwsStore.putInput must enforce expected_input_version atomically and return a conflict on mismatch. Upload to an immutable unique key before making a revision visible. Publish the correct input key to readers and jobs. Use conditional writes to prevent older jobs or obsolete revisions replacing the latest pointer. Preserve previous_plan_version on the saved plan, expose supersession and handle duplicate Lambda deliveries. Update the approval pointer and approval metadata transactionally.
4. **Secure and observe the deployment.** Restrict event and job access to authorized planners, narrow IAM permissions, keep S3 private, set CORS to the actual frontend origin, and log job IDs and status transitions. Handle failed invocations and timed-out jobs so polling always reaches a terminal state.
5. **Seed the hosted sample once.** The Lambda wrapper does not run local startup seeding. From the repo root, set the deployed API endpoint below and use an authorized session. Add the stack's authorization headers when configured. Run only against a fresh event after implementing the creation precondition.

```powershell
$apiBase = 'https://YOUR-API-ENDPOINT'
$sample = @{
  expected_input_version = 0
  guests_csv = Get-Content -Raw datasets/guests.csv
  venue = Get-Content -Raw datasets/venue.json | ConvertFrom-Json
  relationships = Get-Content -Raw datasets/relationships.json | ConvertFrom-Json
} | ConvertTo-Json -Depth 12
Invoke-RestMethod -Method Put -Uri "$apiBase/events/demo-winter/input" -ContentType 'application/json' -Body $sample
```

6. **Build and verify the hosted planner.** Set VITE_API_BASE_URL to the API endpoint, build frontend/ and serve frontend/dist on Amplify. Run `node api/smoke.js <API-endpoint>` against an isolated test stack with appropriate authentication configured. Repeat the walkthrough in the deployed browser, including concurrent edits, interrupted polling, stale approvals and an inaccessible warm table. Record hosted timings and URLs separately.
7. **Submission owner:** confirm repository visibility and licensing, add final credits and live links, and record the deployed flow for the under-three-minute demo. Keep the [AI disclosure](AI_DISCLOSURE.md) current.

## Credits

The implementation uses React, Vite, Tailwind CSS, Express, serverless-http, the AWS SDK, Google OR-Tools, Pydantic, pytest and Jest. See the [frontend manifest](frontend/package.json), [API manifest](api/package.json) and [Python requirements](solver/requirements-dev.txt). The marigold and seating illustrations are drawn procedurally. Sample data comes from the repository's [synthetic generator](datasets/generate.py).
