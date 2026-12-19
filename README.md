# ShaadiSync

A winter-aware wedding seating optimiser for the WeMakeDevs x AWS "Winter Hacks" hackathon.

ShaadiSync seats ~400 confirmed guests across ~42 venue tables while strictly enforcing comfort, accessibility, safety, and caregiver rules. Every generated plan is checked by an independent plain-Python validator (`solver/validator.py`, zero OR-Tools imports) before it can be published. When something changes on event day (late RSVP, removed table, heater failure), repair mode keeps comfort intact and minimises weighted moves. If a plan is impossible, prechecks report the exact shortages (for example, `short 2 warm, wheelchair-accessible position(s)`).

## Architecture

- **`data/generate_synthetic.py`**: Seeded synthetic data generator producing fictional IDs only (`G0001`, `F001`, `T01`, `H01`). No real names or personal data.
- **`solver/`** (Python + Google OR-Tools CP-SAT):
  - `models.py`: Plain-Python dataclasses and CSV/JSON parsers (no OR-Tools dependency).
  - `precheck.py`: Integrity, locked-table, caregiver-component, capacity, and overlapping-need shortage checks (no OR-Tools dependency).
  - `validator.py`: Independent plain-Python plan validator that recomputes all hard rules and metrics from raw input + `{guest_id: table_id}` only.
  - `solver.py`: Lexicographic CP-SAT optimiser (`optimize` and `repair` modes) with a strict total time deadline (default 20s).
  - `handler.py`: AWS Lambda entry point (DynamoDB + S3) and local CLI runner (`python -m solver.handler`).
- **`api/`** (Node.js + Express + `serverless-http`):
  - Single-table DynamoDB (`pk`/`sk`) + S3 adapter (`src/store/aws.js`) for AWS, plus in-memory store (`src/store/memory.js`) and Python subprocess runner (`src/solverRunner.js`) for zero-credential local development.
  - Rejects publishing unvalidated plans and returns `409 Conflict` when approving a stale or superseded plan version.
- **`frontend/`** (React + Vite + Tailwind):
  - Interactive SVG seating map with stable table IDs (`id="table-T01"`, `data-table-id="T01"`).
  - Heater failure toggles, table inspector (active, approved, route verified, zone, capacity, wheelchair slots, heater), late RSVP modal, file upload modal, shortage report panel, and optimize/repair/approve controls.
- **`infra/template.yaml`**: AWS SAM template provisioning DynamoDB, S3, `SolverFunction` (Python 3.12), `ApiFunction` (Node.js 20.x), and HTTP API Gateway.

## Data contract

- `guests.csv`: `guest_id,family_id,rsvp,warmth_required,avoid_draught,wheelchair_required,caregiver_id,locked_table,arrival_state`
- `venue.json`: `venue_id, heaters[{heater_id,working}], tables[{table_id,x,y,zone(warm|normal|cold),capacity,wheelchair_slots,route_verified,heater_id,active,approved}]`
- `relationships.json`: `[{a,b,type(conflict|caregiver|friends),mandatory,weight}]`
- Plan JSON: `{assignments:{guest_id:table_id}, solver_status, metrics, input_version, plan_version, validated}`
- `solver_status`: `OPTIMAL | FEASIBLE | INFEASIBLE | UNKNOWN | MODEL_INVALID`
- API endpoints:
  - `PUT /events/{id}/input`
  - `POST /events/{id}/optimize` (`202` + `job_id`)
  - `POST /events/{id}/repair` (`202` + `job_id`)
  - `GET /jobs/{id}`
  - `GET /events/{id}/plans/latest`
  - `POST /events/{id}/plans/{v}/approve` (`409` if stale)

Additional helper endpoints used by the UI: `GET /health` and `GET /events/{id}/input`.

## Hard rules & objective priority

Hard rules (never traded for score):
1. Every `confirmed` guest gets exactly one table; `cancelled` and `pending` guests are excluded.
2. Table `active` and `approved` flags and `capacity` are respected.
3. `warmth_required` guests are placed only at `zone="warm"` tables whose `heater_id` references a heater with `working=true`.
4. `wheelchair_required` guests are placed only where `route_verified=true` and within `wheelchair_slots` (`<= capacity`).
5. Conflict pairs never share a table.
6. Caregiver pairs (union of `guests.csv` `caregiver_id` and mandatory `relationships.json` `type="caregiver"`) share a table.
7. Locked assignments (`locked_table`, plus `arrival_state="locked"` during repair) are respected.

Soft preference order (lexicographic):
- **Optimize**: minimise unmet `avoid_draught` → minimise family splits → maximise weighted friend pairs.
- **Repair**: minimise unmet `avoid_draught` → minimise weighted moves (`not_arrived`: 1, `checked_in`: 5, `seated`: 10, `locked`: forbidden) → minimise family splits → maximise weighted friend pairs.

## Running locally

### 1. Solver & pytest
```bash
python -m venv solver/.venv
solver/.venv/Scripts/python.exe -m pip install -r solver/requirements.txt
solver/.venv/Scripts/python.exe -m pytest -v solver/tests
```

Regenerate the synthetic fixture (`data/fixtures/winter_wedding_400/`):
```bash
python data/generate_synthetic.py --seed 42 --tables 42 --capacity 10 --guests 396
```

### 2. API & Jest (in-memory mode, auto-seeds `demo-winter`)
```bash
cd api
npm install
npm test
npm start   # http://localhost:3001
```

### 3. Frontend (Vite proxies `/api` to `http://localhost:3001`)
```bash
cd frontend
npm install
npm run dev # http://localhost:5173
```

## Measured benchmark runs (synthetic fixture `winter-pavilion-v1`)

Dataset: `data/fixtures/winter_wedding_400/` (`seed=42`, `42` tables, `432` usable capacity, `396` confirmed guests, `420` total CSV rows, `51` relationships).
Solver settings: `seed=42`, `num_workers=4`, `time_limit_seconds=20.0`, OR-Tools `9.15.6755`, Python `3.13.1` (Windows).

| Scenario | Status | Validated | Elapsed | Unmet draught | Moved (cost) | Family splits | Friends seated (weight) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Optimize (baseline) | `FEASIBLE` | `true` | `20.1105s` | `0` (`OPTIMAL`) | `0` (`0`) | `60` | `21/33` (`73/99`) |
| Repair: Heater `H01` fails (locked warm guests on `T01`) | `INFEASIBLE` (precheck) | `false` | `0.0006s` | — | — | — | — |
| Repair: Heater `H02` fails (warm heater, no locked warm guests) | `FEASIBLE` | `true` | `13.3798s` | `0` (`OPTIMAL`) | `74` (`239`, `OPTIMAL`) | `92` | `18/33` (`68/99`) |
| Repair: Late RSVP (+2 confirmed: 1 warm+no-draught, 1 normal) | `OPTIMAL` | `true` | `3.0186s` | `0` (`OPTIMAL`) | `0` (`0`, `OPTIMAL`) | `61` | `21/33` (`73/99`) |

## AWS deployment notes

Deploy the backend stack with AWS SAM from `infra/`:
```bash
sam build -t infra/template.yaml
sam deploy --guided
```

Note on `SolverFunction`: OR-Tools binaries are compiled native libraries. Build on Amazon Linux / Docker (`sam build --use-container`) or package `solver/` as a Python 3.12 Lambda container image if the zipped deployment exceeds Lambda package size limits.

Host `frontend/` on AWS Amplify with `VITE_API_BASE_URL` set to the `ApiEndpoint` stack output.
