# ShaadiSync team handoff

**20 December 2026 | Local MVP verified | AWS integration pending**

The next owner is the AWS teammate. Start with the local smoke test, then package the solver and bring the hosted API up to the same behavior. The [README](README.md) contains setup, the full API contract, measurements and the hosted seed command.

## Ownership and contributions

| Team member | Scope | Status |
| --- | --- | --- |
| Khushi Srivastava | Original implementation, optimization engine and initial cloud scaffold | Delivered the baseline through the solver handoff |
| Parth Agrawal | Product UI, local backend integration, solver integration and verification, handoff | Completed the local implementation and testing pass |
| AWS teammate | Deployment, cloud persistence, access control and hosted verification | Next owner. Cloud behavior and performance remain unverified |

The original contributions below follow Git history. The integration work is attributed by team ownership and the changes in the working tree since baseline `b87dfdf`. That commit alone contains the earlier implementation. **Before the AWS teammate starts, share the updated branch and its commit SHA.** Confirm a fresh checkout includes [the smoke script](api/smoke.js), [GuestList](frontend/src/components/GuestList.jsx), [Review](frontend/src/components/Review.jsx), [test inputs](test-inputs/README.md) and this handoff. The local planning file is intentionally ignored.

### Khushi Srivastava | Original implementation

- **Project and data.** Scaffolded the repository, wrote the original data generator and created the current [synthetic dataset](datasets/) with a feasible reference arrangement discarded before export. See `b6239f4` and `08ee7b0`.
- **Solver.** Built the Pydantic models, hard constraints, sparse OR-Tools CP-SAT optimization, weighted repair, shortage diagnostics and independent [validator](solver/validator.py). Added CLI and Python Lambda entry points, the original five benchmark scenarios, solver tests and [solver handoff](solver/SOLVER_HANDOFF.md). See `e8eae75`, `08ee7b0` and `02310e4`.
- **API foundation.** Implemented the initial Express routes, async dispatch, Lambda wrapper, memory and DynamoDB/S3 stores, approval checks and five mocked Jest cases. See `0e01c54`.
- **Frontend and infrastructure foundation.** Built the initial React/Vite planner, SVG table map, inspector, status metrics, upload and late RSVP controls, plus the [SAM template](infra/template.yaml). See `5c221bf`.
- **Documentation.** Wrote the initial README and team handoff. See `bca3410` and `cd2dad9`.

### Parth Agrawal | Integration and completion

- **Frontend design.** Designed and implemented the responsive landing experience, layered marigold, scroll-linked particle and seating transitions, reduced-motion controls, FAQs and planner styling.
- **Planner workflows.** Added guest search, filters, RSVP and arrival editing, family entry, locks, caregiver and relationship management. Added table creation and positioning, draught indicators and controls, keyboard selection and a mobile inspector. Added the Review view with original and new tables, moved, added and removed guests, move costs and solver phases.
- **Backend and data integrity.** Switched local startup to the current 400-guest fixture. Aligned guest CSV parsing and cross-reference validation across the API and Python. Added import preview, isolated event creation, exact and approved plan retrieval, expected-version checks and approved-plan repair defaults.
- **Reliability.** Added subprocess timeout and error handling, plan-version checks, local stale-result protection, serialized polling with retries and a resume action. Updated the UI to distinguish drafts, approval and stale input.
- **Solver verification.** Extended Python CSV handling, added [cross-language import tests](tests/test_guest_import.py) and extended [the benchmark](solver/benchmark.py) to compare a fresh solve and repair on identical changed inputs. The existing global weighted CP-SAT repair remains the algorithm in use.
- **Delivery.** Added the [Windows launcher](Preview%20ShaadiSync.cmd), API regression coverage, a live HTTP smoke test and four uploadable scenario folders. Ran local browser walkthroughs and updated the README and [AI disclosure](AI_DISCLOSURE.md).

## Local verification and demo

After installing dependencies per the README, run these from the repository root. Keep the API in a separate terminal for the last command.

```powershell
solver/.venv/Scripts/python.exe -m pytest -q tests
npm.cmd --prefix api test
npm.cmd --prefix frontend run build
solver/.venv/Scripts/python.exe -m solver.benchmark
# Start in a second terminal: npm.cmd --prefix api start
node api/smoke.js http://127.0.0.1:3001
```

| Evidence from the local pass | Result |
| --- | --- |
| Python and Node suites | 25 pytest and 17 Jest tests passed. Includes cancellation + orphaned-caregiver repair coverage and a live Node → Python → validator end-to-end Jest test. |
| Built frontend and real HTTP workflow | Vite build passed. Smoke test exercised Express, Python and the independent validator. |
| Browser walkthrough | Edge completed import, optimize, approve, add two guests, repair, compare, approve again and diagnose a 12-seat shortage. Narrow-window editing and keyboard selection were exercised separately. |
| Six solver scenarios | Zero hard violations in the latest run (Python 3.13.5, OR-Tools 9.15.6755). Late-family repair took 3.14 s and moved 1 existing guest (cost 1). Fresh optimization took 18.51 s and moved 383 (cost 1505). See [benchmark settings](README.md#verification-and-measured-results) before quoting these numbers. |

**Demo inputs.** Use the three files from one [scenario folder](test-inputs/README.md) at a time. The 24-guest case demonstrates a late family. The 60-guest case demonstrates H01 failure. The other cases intentionally produce a shortage of two warm wheelchair positions and a shortage of 12 seats. The built-in 400-guest event comes from `datasets/`. The older `data/fixtures/winter_wedding_400/` omits the required draught flag.

**Local limits.** Each API restart clears memory-backed events and approvals. The preview uses one loopback port. Local browser checks were interactive session runs. The smoke script creates a new synthetic event each time. The app currently assumes a trusted local environment.

## AWS teammate | Work remaining in order

| Order | Work and files | Acceptance check |
| --- | --- | --- |
| 1. Package | Fix the solver build context in [template.yaml](infra/template.yaml). The template points to the repository root and dependencies live in [solver/requirements.txt](solver/requirements.txt). Include Linux-compatible native OR-Tools and Pydantic for the chosen Lambda runtime and architecture. Verify both configured runtime versions. | Import dependencies inside the artifact, run a small case, then run the 400-guest case within the configured timeout. |
| 2. Route and configure | Connect [Express Lambda](api/src/lambda.js), [dispatch](api/src/solverRunner.js) and [solver Lambda](solver/handler.py). Add the two missing API Gateway routes listed below. | Preview, upload, solve, poll, retrieve a specific plan and approve through the deployed HTTP API. |
| 3. Persist safely | Update [AwsStore](api/src/store/aws.js) and the Python publication path to match [MemoryStore](api/src/store/memory.js). Implement the invariants below. | Simultaneous edits, duplicate deliveries and out-of-order completions preserve the correct input, draft and approval. |
| 4. Protect and monitor | Scope planner access by event and job. Configure least-privilege IAM, private S3, allowed frontend origin, logs and timeout handling. Wire the chosen authentication method into the UI and test client. | Unauthorized requests fail. Operators can trace job IDs without guest data in logs. Failed invocations leave a terminal job state. |
| 5. Seed and host | Provision a fresh `demo-winter` using [the README seed command](README.md#aws-integration-checklist). Build `frontend/` with the deployed API URL and publish `frontend/dist/` to Amplify. | A fresh browser session opens the planner with 400 confirmed guests and 42 tables. A separate imported wedding survives reload and service restarts. |
| 6. Verify and return | Run the smoke test against an isolated hosted stack, then repeat the browser demo including shortage and recovery. | Share the deployment details and evidence below. |

### Integration details that affect correctness

- **Routes.** Add `POST /events/{id}/input/preview` and `GET /events/{id}/plans/{v}`. Route both numeric versions and the literal `approved` through the latter. Preserve the existing `latest` route. Preview validates without writing.
- **Configuration.** Supply `EVENTS_TABLE` and `PLANS_BUCKET` to both functions. Set `SOLVER_FUNCTION_NAME` on the API function. Set `VITE_API_BASE_URL` to the API endpoint at build time and `CorsOrigin` to the Amplify origin. The local Vite proxy and server seed are development conveniences.
- **Input writes.** Store immutable S3 objects under unique keys. Atomically advance the event metadata only if the expected input version matches, using 0 for creation. Ensure readers and dispatched jobs use the winning key. Two writes against the same revision must yield one success and one HTTP 409.
- **Job completion.** Persist the job's input, plan and previous plan versions. Make retries idempotent. A job based on old input or an older plan version must never move the latest pointer backwards. Return SUPERSEDED for obsolete results. Preserve the prior valid plan on failure.
- **Repair and approval.** Default to the approved baseline, falling back to a validated draft when there is no approval. Reject a mismatched expected baseline. Persist `previous_plan_version` in the plan JSON so Review can fetch its comparison. Atomically check input and latest-plan versions and write both approval records. A stale approval must return 409.
- **Status semantics.** Publish only independently validated FEASIBLE or OPTIMAL results. UNKNOWN and timeouts are inconclusive. Report INFEASIBLE only for a proven shortage or contradiction. Preserve structured shortages and validation errors for the frontend.

### Return to the team after deployment

- [ ] Record the deployed Git SHA, region, stack name, API endpoint and Amplify URL.
- [ ] Document deployment, configuration, rollback and teardown commands. Keep credentials out of the repository.
- [ ] Attach the hosted smoke result, solver timings, concurrency checks, known limitations and a link to the relevant logs.
- [ ] Confirm the demo event is ready before recording. Agree who will reset any edited demo data.

## Shared submission tasks

The team still needs to confirm repository visibility, licensing, third-party credits, member registration and eligibility. After deployment, update the architecture diagram and write-up with the services actually used. Record a public or unlisted demo under three minutes, verify the repository and video links while signed out, and confirm submission. Assign one person to submit on behalf of the team.
