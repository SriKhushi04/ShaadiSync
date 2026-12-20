# ShaadiSync

**Winter-aware wedding seating optimization and adaptive live-event repair on AWS.**

ShaadiSync helps wedding planners seat large guest lists across complex winter venues while enforcing warmth, wheelchair accessibility, caregiver pairing, conflict separation, and capacity constraints. When real-world disruptions occur—such as a patio heater failing, a table being removed, or late RSVPs arriving—ShaadiSync computes a minimal-disruption repair plan and verifies every assignment with an independent plain-Python validator before publishing.

[![React](https://img.shields.io/badge/Frontend-React%2019%20%2B%20Vite%20%2B%20Tailwind-17473c)](frontend/package.json)
[![Node.js](https://img.shields.io/badge/API-Node.js%2020%20%2B%20Express-205a48)](api/package.json)
[![Python](https://img.shields.io/badge/Solver-Python%203.12%20%2B%20OR--Tools%20CP--SAT-cc481c)](solver/requirements.txt)
[![AWS](https://img.shields.io/badge/Cloud-AWS%20SAM%20%2B%20Amplify-232f3e)](infra/template.yaml)

---

## Problem Statement

Coordinating seating for a 400-guest winter wedding is fragile when managed manually in spreadsheets:

- **Scale & tight capacity**: Hundreds of guests across dozens of tables leave almost no slack for ad-hoc swaps.
- **Hard relationship constraints**: Conflicting guests must never share a table, while mandatory caregiver pairs must always sit together.
- **Accessibility & comfort**: Wheelchair users require verified accessible routes and dedicated slots; guests sensitive to cold require warm zones with working heaters or sheltered tables (`avoid_draught`).
- **Event-day disruptions**: A single failed heater, deactivated table, or late RSVP can invalidate an approved plan minutes before doors open—requiring rapid re-seating without uprooting already-seated guests.

---

## Our Solution

ShaadiSync models wedding seating as a **sparse constraint-programming problem (CP-SAT)** backed by **lexicographic optimization** and an **independent plain-Python validator**:

- **Zero-compromise hard rules**: Capacity, active/approved tables, working heaters for warmth-required guests, verified wheelchair routes/slots, conflicts, mandatory caregivers, and locked seats are never traded for preference scores.
- **Strict preference hierarchy**: Initial optimization minimizes unmet `avoid_draught` preferences first, then minimizes family splits, then maximizes weighted friend pairs.
- **Adaptive Repair (core differentiator)**: When inputs change after a plan is approved, **Repair** starts from the baseline plan, minimizes **weighted guest movements** (`not_arrived`: 1, `checked_in`: 5, `seated`: 10, `locked`: never moved) ahead of soft preferences, and surfaces exact before/after diffs.
- **Actionable shortage diagnostics**: When no valid plan exists, pre-solve checks report exact deficits (for example, short warm wheelchair-accessible positions) instead of failing silently.

---

## Key Features

- **Constraint-based seating optimizer**: Sparse-eligibility OR-Tools CP-SAT model for `optimize` and `repair` modes ([`solver/solver.py`](solver/solver.py)).
- **Independent plain-Python validator**: Zero OR-Tools imports; independently verifies every hard rule and recomputes all metrics before any plan can be marked `validated: true` ([`solver/validator.py`](solver/validator.py)).
- **Interactive SVG seating map & inspector**: Live table occupancy, zone/heater/draught/wheelchair states, table search, and per-table editing ([`frontend/src/components/SeatingMap.jsx`](frontend/src/components/SeatingMap.jsx), [`frontend/src/components/TableInspector.jsx`](frontend/src/components/TableInspector.jsx)).
- **Guest & relationship management**: Searchable roster, RSVP/arrival-state/lock editing, CSV/JSON preview & upload, and conflict/caregiver/friend pair management ([`frontend/src/components/GuestList.jsx`](frontend/src/components/GuestList.jsx), [`frontend/src/components/Editor.jsx`](frontend/src/components/Editor.jsx)).
- **Repair & diff review**: One-click heater toggles, late RSVP additions, weighted movement minimization, and a before/after guest movement table ([`frontend/src/components/Review.jsx`](frontend/src/components/Review.jsx)).
- **Versioned approvals & Reset Demo Data**: Optimistic revision checks, `409 Conflict` protection against stale approvals, and a confirmed **Reset Demo Data** flow (`POST /events/{id}/reset`) that restores the canonical 400-guest, 42-table dataset and clears prior plan pointers.

---

## How It Works

1. **Upload or load event data**: Planner loads `demo-winter` (or uploads `guests.csv`, `venue.json`, `relationships.json`).
2. **Validate & version**: Express API validates the schema (including `draught_exposed`) and stores the versioned input bundle.
3. **Async solve & independent validation**: `POST /optimize` or `POST /repair` returns `202` with a `job_id`; the Python Lambda runs diagnostics, solves via CP-SAT, and passes assignments to `validator.py`.
4. **Review & approve**: Frontend polls `GET /jobs/{id}`, renders the validated seating map and metrics, and allows plan approval (`POST /plans/{v}/approve`).
5. **Disrupt & repair**: Toggling a heater, deactivating a table, or adding a late RSVP increments `input_version` (marking old approvals stale); clicking **Repair** computes minimal-move reassignments and shows moved guests in **Review**.

```mermaid
flowchart LR
    U[Planner Browser<br/>React + Vite SVG UI] -->|HTTPS + CORS| APIGW[Amazon API Gateway<br/>HTTP API]
    APIGW --> API[AWS Lambda<br/>Node.js 20 Express]
    API -->|Metadata & Jobs| DDB[(Amazon DynamoDB<br/>EventsTable pk/sk)]
    API -->|Input & Plan JSON| S3[(Amazon S3<br/>PlansBucket)]
    API -->|Async Event Invoke| SOLVER[AWS Lambda Container<br/>Python 3.12 + OR-Tools]
    SOLVER -->|Read Input / Write Validated Plan| S3
    SOLVER -->|Update Job & Latest Plan| DDB
    SOLVER -.->|Pull Image| ECR[Amazon ECR]
    API -.->|Logs| CW[Amazon CloudWatch]
    SOLVER -.->|Logs| CW
```

---

## Technology Stack

| Layer | Technologies | Source |
| --- | --- | --- |
| **Frontend** | React 19, Vite 6, Tailwind CSS 4 | [`frontend/package.json`](frontend/package.json) |
| **Backend / API** | Node.js 20, Express 4, `serverless-http`, AWS SDK v3 | [`api/package.json`](api/package.json) |
| **Optimization Engine** | Python 3.12 / 3.13, Google OR-Tools CP-SAT, Pydantic v2 | [`solver/requirements.txt`](solver/requirements.txt) |
| **Database & Storage** | Amazon DynamoDB (single-table `pk`/`sk`), Amazon S3 | [`api/src/store/aws.js`](api/src/store/aws.js) |
| **AWS Infrastructure** | AWS SAM, AWS Amplify Hosting, API Gateway v2, Lambda (Zip + Container Image), ECR, CloudWatch | [`infra/template.yaml`](infra/template.yaml), [`amplify.yml`](amplify.yml) |
| **Testing & Tooling** | `pytest`, `jest`, `api/smoke.js`, `solver/benchmark.py`, Docker | [`tests/`](tests/), [`api/tests/api.test.js`](api/tests/api.test.js) |

---

## AWS Architecture

| Service | Role in ShaadiSync |
| --- | --- |
| **AWS Amplify** | Builds and hosts the React/Vite static frontend from `deploy/aws-demo` using [`amplify.yml`](amplify.yml) with `VITE_API_BASE_URL` injected at build time. |
| **Amazon API Gateway (HTTP API)** | Exposes 11 REST routes with CORS restricted to the Amplify origin and routes requests to `ApiFunction`. |
| **AWS Lambda (`ApiFunction`)** | Runs the Express API (`nodejs20.x`, 512 MB, 15s timeout), validates inputs, manages jobs/approvals, and asynchronously invokes `SolverFunction`. |
| **AWS Lambda (`SolverFunction`)** | Runs the Python 3.12 OR-Tools CP-SAT container image (`2048 MB`, 60s timeout) with the independent validator and writes validated plans back to S3/DynamoDB. |
| **Amazon DynamoDB (`EventsTable`)** | Single-table store (`pk`, `sk`, `PAY_PER_REQUEST`) tracking event metadata, `input_version`, `latest_plan_version`, `approved_plan_version`, and async job status. |
| **Amazon S3 (`PlansBucket`)** | Private, versioned bucket storing full input bundles (`events/{id}/inputs/v{n}.json`) and validated plan JSONs (`events/{id}/plans/v{n}.json`). |
| **Amazon ECR** | Hosts the Python 3.12 container image containing native OR-Tools wheels for `SolverFunction`. |
| **Amazon CloudWatch** | Captures execution logs for both `ApiFunction` and `SolverFunction`. |

---

## Demo Scenario

The canonical synthetic dataset in [`datasets/`](datasets/) (`venue_id`: `winter-courtyard-v2`, generated with [`datasets/generate.py`](datasets/generate.py) using strictly fictional IDs) represents:

- **400 confirmed guests** (plus 10 cancelled and 10 pending guests that must be excluded, 420 CSV rows total) across 80 families.
- **42 tables** (10 seats each, 420 total seats): **10 warm**, **22 normal**, **10 cold**.
- **Winter & accessibility rules**: 40 warmth-required guests, 8 wheelchair users (4 also requiring warmth), 6 warm wheelchair-accessible slots, 60 conflict pairs, and caregiver links.

**Heater H01 Failure Walkthrough**:
1. Run **Optimize** on `demo-winter` and approve the generated baseline plan.
2. Click heater **H01** in the Heaters bar to mark it `FAILED` (taking its warm tables out of heated service).
3. Click **Repair**: the solver keeps every hard constraint satisfied, minimizes weighted guest movements across arrival states, and displays the moved guests and movement cost in **Review**.
4. Click **Reset Demo Data** → **Confirm Reset** at any time to restore the original 400-guest, 42-table state and clear prior plan results.

---

## Live Demo

- **Public Web App**: https://shaadisync-b4hfho.amplify.app
- **Planner Direct Link**: https://shaadisync-b4hfho.amplify.app/#planner
- **Deployed API Endpoint**: `https://0easpxzzul.execute-api.us-east-1.amazonaws.com` (`GET /health`)

---

## Project Structure

```text
ShaadiSync/
├── amplify.yml                  # AWS Amplify monorepo build spec (appRoot: frontend)
├── README.md                    # Project documentation
├── TEAM_HANDOFF.md              # Team integration & deployment handoff notes
├── AI_DISCLOSURE.md             # AI-assisted development disclosure
├── Preview ShaadiSync.cmd       # One-click Windows local preview launcher
├── api/                         # Node.js + Express backend (local + AWS Lambda)
│   ├── demo-data/               # Canonical 400-guest demo bundle packaged for Lambda
│   ├── src/
│   │   ├── app.js               # Express routes (/events/*, /jobs/*, /health)
│   │   ├── demoDataset.js       # Canonical demo loader for seed & reset
│   │   ├── lambda.js            # serverless-http AWS Lambda entrypoint
│   │   ├── server.js            # Local Express dev server & --preview mode
│   │   ├── solverRunner.js      # Local Python subprocess & AWS Lambda async invoker
│   │   ├── validation.js        # Strict input contract validation
│   │   └── store/               # MemoryStore (local) & AwsStore (DynamoDB + S3)
│   ├── tests/api.test.js        # Jest API & Node<->Python integration tests
│   ├── seed.js                  # CLI script to seed demo-winter into a deployed API
│   └── smoke.js                 # Live HTTP E2E smoke test (optimize, repair, shortage)
├── datasets/                    # Canonical synthetic 400-guest dataset & generator
├── data/                        # Legacy fixture retained for backwards reference
├── frontend/                    # React + Vite + Tailwind web application
│   └── src/
│       ├── App.jsx              # Planner command centre, polling, modals, Reset Demo Data
│       ├── Landing.jsx          # Landing page, FAQs, and Bloom animation
│       ├── api.js               # REST client using VITE_API_BASE_URL
│       └── components/          # SeatingMap, TableInspector, GuestList, Review, MetricsBar, Editor
├── infra/
│   └── template.yaml            # AWS SAM template (Lambda, HttpApi, DynamoDB, S3)
├── solver/                      # Python OR-Tools CP-SAT solver & independent validator
│   ├── Dockerfile               # AWS Lambda Python 3.12 container image
│   ├── models.py                # Strict Pydantic v2 schemas & CSV/JSON parsers
│   ├── diagnostics.py           # Pre-solve shortage checks (zero OR-Tools imports)
│   ├── validator.py             # Independent plain-Python validator (zero OR-Tools imports)
│   ├── solver.py                # Sparse lexicographic CP-SAT optimize & repair solver
│   ├── handler.py               # AWS Lambda handler & stdin/stdout CLI runner
│   ├── benchmark.py             # 6-scenario 400-guest benchmark script
│   └── SOLVER_HANDOFF.md        # Solver JSON contract & CLI reference
├── test-inputs/                 # Additional sample scenarios for manual upload testing
└── tests/                       # Pytest suite (solver, diagnostics, validator, CSV import)
```

---

## Getting Started (Local Development)

### Prerequisites
- **Node.js** 20+ and **npm**
- **Python** 3.12 or 3.13 with `venv` and `pip`
- *(For AWS SAM container builds only)* **Docker**, **AWS CLI v2**, and **AWS SAM CLI**

### 1. Clone and install dependencies
```powershell
git clone https://github.com/SriKhushi04/ShaadiSync.git
cd ShaadiSync

python -m venv solver/.venv
solver/.venv/Scripts/python.exe -m pip install -r solver/requirements-dev.txt

npm ci --prefix api
npm ci --prefix frontend
```

*(On macOS/Linux, use `python3` and `solver/.venv/bin/python`.)*

### 2. Environment variables
No `.env` file is required for local development (in-memory storage and the Vite `/api` proxy work out of the box). See [`.env.example`](.env.example) for optional overrides (`PORT`, `SEED_DEMO`, `SOLVER_PYTHON`, `VITE_API_BASE_URL`, and AWS deployment variables).

### 3. Run locally
- **Option A (Two terminals, recommended for development)**:
  ```powershell
  # Terminal 1 — API on http://localhost:3001 (auto-seeds demo-winter)
  npm run start --prefix api

  # Terminal 2 — Frontend on http://localhost:5173 (proxies /api -> :3001)
  npm run dev --prefix frontend
  ```
- **Option B (Windows one-click preview)**: Run `Preview ShaadiSync.cmd` from the repo root.

---

## Testing

```powershell
# 1. Solver & independent validator suite (25 tests)
solver/.venv/Scripts/python.exe -m pytest -v tests

# 2. Backend API contract & Node<->Python integration suite (17 tests)
npm test --prefix api

# 3. Frontend production bundle check
npm run build --prefix frontend

# 4. Optional: 6-scenario 400-guest solver benchmark
solver/.venv/Scripts/python.exe -m solver.benchmark

# 5. Optional: Live HTTP E2E smoke test against a running API
node api/smoke.js http://127.0.0.1:3001
```

---

## Deployment (AWS SAM + Amplify)

1. **Validate, build, and deploy the backend** (with Docker running and an authenticated AWS CLI profile):
   ```powershell
   sam validate -t infra/template.yaml --profile <your-profile> --region us-east-1
   sam build -t infra/template.yaml
   sam deploy --guided --resolve-s3 --resolve-image-repos --capabilities CAPABILITY_IAM --profile <your-profile> --region us-east-1
   ```
2. **Seed `demo-winter` into DynamoDB & S3**:
   ```powershell
   node api/seed.js <ApiEndpoint> demo-winter
   ```
3. **Deploy the frontend on AWS Amplify**:
   - Connect the GitHub repository in AWS Amplify Console, select the target branch, enable monorepo mode with root directory `frontend` (using [`amplify.yml`](amplify.yml)), and set environment variable `VITE_API_BASE_URL=<ApiEndpoint>`.
4. **Lock CORS to your Amplify domain**:
   ```powershell
   sam deploy -t .aws-sam/build/template.yaml --stack-name shaadisync-demo --region us-east-1 --profile <your-profile> --resolve-s3 --resolve-image-repos --capabilities CAPABILITY_IAM --parameter-overrides "CorsOrigin=https://<your-amplify-domain>"
   ```

---

## Future Scope and Limitations

- **Single-planner trust model**: API endpoints are currently unauthenticated for rapid hackathon demonstration; adding Amazon Cognito or API key auth is recommended before multi-organizer production use.
- **20-second solver time budget**: Large 400-guest optimizations consistently reach validated `FEASIBLE` solutions within the 20s limit, though proving global optimality on soft family/friend tie-breakers may require longer budgets.
- **Cloud `SUPERSEDED` job status**: `MemoryStore.getJob()` reports `SUPERSEDED` when inputs advance mid-solve, whereas `AwsStore.getJob()` relies on frontend `input_version` checks to flag stale plans.
- **Custom event persistence**: Uploaded custom events persist in DynamoDB/S3 on AWS, while local mode stores them in memory until the local server restarts.

---

## Team and Acknowledgements

Built for **WeMakeDevs × AWS Winter Hacks 2026**.

- **Team Contributors**:
  - **Khushi Srivastava** — Initial architecture, Python solver core, independent validator, diagnostics, AWS SAM/Docker packaging, and cloud deployment.
  - **Parth Agrawal** — Product UI, landing page, guest/relationship/review workflows, API concurrency & validation hardening, and E2E verification.
- **Acknowledgements**: Thanks to WeMakeDevs and AWS for hosting Winter Hacks 2026, and to the open-source maintainers of Google OR-Tools, Pydantic, React, Vite, Tailwind CSS, and Express.
