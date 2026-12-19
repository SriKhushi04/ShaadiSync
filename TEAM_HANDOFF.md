# ShaadiSync — Team Handoff & Remaining Work Plan

**Baseline commit:** `02310e4` (`main`)  
**Solver handoff reference:** [`solver/SOLVER_HANDOFF.md`](solver/SOLVER_HANDOFF.md)  
**Target deadline:** `2026-12-20 23:59 IST`

---

## 1. Overall Project Status

| Component | Status | Evidence & Notes |
| --- | --- | --- |
| **Python Solver Core** (`solver/`, `datasets/`, `tests/`) | **Complete and tested** | `23/23` `pytest` tests pass (`49.57s`), 5-scenario 400-guest benchmark passes with `0` hard violations (`solver/benchmark.py`), `solver/handler.py` works via CLI stdin/stdout (`optimize` + `repair`) and includes Python 3.12 `lambda_handler`. |
| **Backend / API** (`api/`) | **Partially implemented** | Express app, 6 contract routes + `/health` + `/events/:id/input`, `MemoryStore`, and `serverless-http` pass `5/5` Jest tests **with a mocked solver runner** (`api/tests/api.test.js`). However: `api/src/server.js` still seeds from legacy `data/fixtures/winter_wedding_400/` (missing `draught_exposed`), `api/src/validation.js` does not validate `draught_exposed` or cross-references, and `AwsStore` (`api/src/store/aws.js`) + Lambda invocation have **never** been tested against AWS. |
| **Frontend** (`frontend/`) | **Partially implemented** | React + Vite + Tailwind app builds cleanly (`vite build`), implements SVG seating map (`SeatingMap.jsx`), `MetricsBar.jsx`, `TableInspector.jsx`, heater toggles, `+ Late RSVP` modal, file upload modal, shortage banner, and `api.js` polling. Missing `draught_exposed` controls/visuals, `newly_seated_guest_ids` display, full guest/relationship management, and landing view. Not yet verified end-to-end against `02310e4`. |
| **AWS Infrastructure** (`infra/template.yaml`) | **Partially implemented / not tested** | SAM template defines DynamoDB (`pk`/`sk`), S3, `SolverFunction`, `ApiFunction`, and `HttpApi`. Never built or deployed. `SolverFunction` uses `CodeUri: ../` with `BuildMethod: python3.12` (risks pulling `node_modules`/`.venv` and hitting zip limits with OR-Tools). No `Dockerfile`, `.samignore`, or Amplify `amplify.yml`. `aws` and `sam` CLIs are not installed locally (`docker.exe` is installed). |
| **End-to-End Integration** | **Blocked / broken** | `api/src/server.js` seeds `data/fixtures/winter_wedding_400/` which lacks `draught_exposed: bool`, so local `POST /events/demo-winter/optimize` will fail Pydantic validation inside `solver/handler.py` until `server.js` switches to `datasets/`. |
| **Testing** | **Partially implemented** | Solver `pytest` (`23/23`) and mocked API `jest` (`5/5`) pass. No live API↔Solver integration test, no frontend unit/E2E tests, no AWS integration test. |
| **Docs & Submission** | **Partially implemented** | `solver/SOLVER_HANDOFF.md` and `AI_DISCLOSURE.md` are current. Root `README.md` is outdated (still references `data/fixtures/winter_wedding_400/` and pre-refactor `e8eae75` numbers). Demo screenshots/video and live URL do not exist yet. |

---

## 2. Remaining Tasks for Team Member A — Frontend

### What Already Exists
- **`frontend/src/App.jsx`**: Command centre layout, `demo-winter` loader, job polling (`600ms`), heater failure toggle bar, `+ Late RSVP` modal, file upload modal (`guests.csv`, `venue.json`, `relationships.json`), `Optimize` / `Repair` / `Approve Plan` buttons, shortage alert box, `409` stale-approval banner.
- **`frontend/src/components/SeatingMap.jsx`**: Dynamic `viewBox` SVG map with stable `id="table-${t.table_id}"` and `data-table-id={t.table_id}`, zone coloring, occupancy count (`used/capacity`), verified wheelchair badge (`W{n}`), unverified route badge (`?`), and repair moved-guest ring/badge (`+{movedCount}`).
- **`frontend/src/components/TableInspector.jsx`**: Edit `active`, `approved`, `route_verified`, `zone`, `capacity`, `wheelchair_slots`, `heater_id`, and view assigned guests with `moved`, `warm`, `wc`, `no-draught`, `locked`, `arrival_state` tags.
- **`frontend/src/components/MetricsBar.jsx`**: Displays `solver_status`, `Validated` / `Approved` / `Stale` badges, active job spinner banner, confirmed seated, unmet `avoid_draught`, family splits, friend pairs, repair moves/cost, and solver runtime/seed.
- **`frontend/src/api.js`**: Fetch wrapper for `GET /events/:id/input`, `PUT /events/:id/input`, `POST /events/:id/optimize`, `POST /events/:id/repair`, `GET /jobs/:id`, `GET /events/:id/plans/latest`, `POST /events/:id/plans/:v/approve`.

### Incomplete, Broken, or Missing Tasks
1. **Add `draught_exposed` support (P0 — Required Contract)**
   - **`frontend/src/components/TableInspector.jsx`**: Add a `Draught exposed` checkbox bound to `table.draught_exposed` calling `onUpdateTable(table.table_id, { draught_exposed: e.target.checked })`.
   - **`frontend/src/components/SeatingMap.jsx`**: Visually distinguish `draught_exposed: true` tables (even when `zone === "normal"`)—for example a subtle blue/cyan outer dash or draught indicator badge—and add it to the map legend.
2. **Surface `newly_seated_guest_ids` & repair diff details (P1)**
   - **`frontend/src/components/MetricsBar.jsx`** & **`frontend/src/components/TableInspector.jsx`**: Display `plan.metrics.newly_seated_count` and highlight `plan.metrics.newly_seated_guest_ids` (e.g., a `new` badge next to `moved` in `TableInspector.jsx` and a compact summary in `MetricsBar.jsx`).
3. **Fix Late RSVP ID generation & `arrival_state` selector (P1)**
   - **`frontend/src/App.jsx` (`handleAddLateRsvp`, lines 171–190)**: `nextId` currently uses `existing.length + 1`, which can collide if custom CSVs have non-sequential IDs. Compute `max(numeric suffix) + 1` instead, and add an `arrival_state` dropdown (`not_arrived`, `checked_in`, `seated`) in the Late RSVP modal so planners can demo weighted move costs.
4. **Guest management & venue quick-actions (P1/P2)**
   - **New component `frontend/src/components/GuestListPanel.jsx`** (or tab in right sidebar of `App.jsx`): Searchable/filterable table of guests (`guest_id`, `family_id`, `rsvp`, `warmth_required`, `wheelchair_required`, `avoid_draught`, `locked_table`, `arrival_state`, assigned table) with ability to toggle `rsvp` (`confirmed`/`cancelled`/`pending`), `arrival_state`, or `locked_table` and save via `PUT /events/:id/input`.
   - **Venue quick-actions in `App.jsx` / `TableInspector.jsx`**: Add/remove table or quick "Deactivate Table" button in `TableInspector.jsx` (note `active` checkbox already exists) and a compact event-ID switcher/landing header so judges can load `demo-winter` or create/upload a custom event cleanly.
5. **Infeasibility remediation UX (P1)**
   - **`frontend/src/App.jsx` (lines 358–369)**: Group `shortages[]` by `category` and display `required` vs `available` (`short_by`) alongside `message` so planners immediately see exact seat/warm/wheelchair/warm+WC deficits.
6. **Frontend verification & tests (P1)**
   - Add a smoke test or Vitest/Playwright check (or manual script documented in `README.md`) verifying `npm run build` passes and all flows work against the live local API (`Optimize` -> `Approve 200` -> toggle heater -> `Approve 409` -> `Repair` -> force shortage -> `Shortage Report`).

---

## 3. Remaining Tasks for Team Member B — Backend & AWS

### Current Status by File
- **`api/src/app.js`**: All 6 contract routes (`PUT /events/:id/input`, `POST /events/:id/optimize`, `POST /events/:id/repair`, `GET /jobs/:id`, `GET /events/:id/plans/latest`, `POST /events/:id/plans/:v/approve`) plus `GET /health` and `GET /events/:id/input` are implemented.
- **`api/src/solverRunner.js`**: Local subprocess spawns `python -m solver.handler --payload-json -` (compatible with `02310e4`!). AWS mode calls `LambdaClient` `InvokeCommand` with `InvocationType: 'Event'`.
- **`api/src/store/memory.js`**: Complete for local dev and Jest; refuses unvalidated plans and returns `409` on stale/superseded approvals.
- **`api/src/store/aws.js`**: Single-table DynamoDB (`EVENT#<id>/META`, `EVENT#<id>/PLAN#<v>`, `JOB#<id>/META`) + S3 inputs/plans implemented, **untested against AWS**.

### Remaining Backend & AWS Tasks
1. **Fix local demo dataset path (P0 — Unblocks local E2E immediately)**
   - **`api/src/server.js` (line 13)**: Change `path.resolve(__dirname, '..', '..', 'data', 'fixtures', 'winter_wedding_400')` to `path.resolve(__dirname, '..', '..', 'datasets')`. Verify `npm start` logs `400 confirmed guests, 42 tables, venue_id=winter-courtyard-v2`.
2. **Tighten API input validation to match Pydantic contract (P0)**
   - **`api/src/validation.js`**:
     - Require `typeof t.draught_exposed === 'boolean'` on every table.
     - Validate `t.wheelchair_slots <= t.capacity`, boolean types for `route_verified`, `active`, `approved`, and `t.heater_id` existence in `venue.heaters` (when non-null).
     - Reject duplicate `table_id`, `heater_id`, and `guest_id` values with `400 Bad Request` before queuing a solver job.
   - **`api/tests/api.test.js`**: Add `draught_exposed: false` to `SAMPLE_INPUT` and add tests rejecting missing `draught_exposed` and `wheelchair_slots > capacity`.
3. **Add live API↔Solver integration test (P1)**
   - **`api/tests/api.test.js`** (or `api/tests/e2e.local.test.js`): Run one real `MemoryStore` + `createLocalSubprocessRunner` test calling `optimize` -> poll `GET /jobs/:id` -> `approve` (`200`) -> mutate heater -> `approve` (`409`) -> `repair` -> verify `validated: true` and `moved_guests >= 0`.
4. **Fix `SolverFunction` Lambda packaging for OR-Tools (P0 for AWS)**
   - **`infra/template.yaml` (lines 47–62)** + **new `solver/Dockerfile`**:
     - `CodeUri: ../` currently pulls `api/node_modules`, `frontend/node_modules`, `.git`, and `solver/.venv`.
     - **Recommended**: Package `SolverFunction` as a Python 3.12 Lambda **container image** (`public.ecr.aws/lambda/python:3.12`) installing `solver/requirements.txt` (`ortools`, `pydantic`; `boto3` is already in the base image) and copying `solver/` only. Update `infra/template.yaml` (`PackageType: Image`, `Metadata.Dockerfile: solver/Dockerfile`, `DockerContext: ..`).
     - *(Alternative if using zip: add `.samignore` excluding `api/`, `frontend/`, `tests/`, `data/`, `datasets/`, `.venv/`, `.git/` and run `sam build --use-container`.)*
5. **Deploy & verify AWS stack with SAM (P1)**
   - Install `aws` CLI and `sam` CLI locally (currently only `docker.exe` is installed).
   - Run:
     ```bash
     sam build -t infra/template.yaml
     sam deploy --guided
     ```
   - Verify stack outputs (`ApiEndpoint`, `EventsTableName`, `PlansBucketName`, `SolverFunctionName`) and smoke-test `PUT /events/demo-winter/input` using `datasets/*`, `POST /events/demo-winter/optimize`, `GET /jobs/{id}`, `GET /events/demo-winter/plans/latest`, `POST /events/demo-winter/plans/{v}/approve`, and `POST /events/demo-winter/repair` against live API Gateway + DynamoDB + S3 + Lambda.
6. **Deploy Frontend to AWS Amplify & tighten CORS (P1)**
   - Add **`frontend/amplify.yml`** (build command `npm ci && npm run build`, artifact dir `dist`).
   - Set Amplify env var `VITE_API_BASE_URL` to the deployed `ApiEndpoint`.
   - Re-deploy SAM stack with `CorsOrigin=<https://your-amplify-domain>` instead of `*`.

---

## 4. Shared Integration Tasks

| Task | Owner(s) | Exact Contract / Coordinate Point |
| --- | --- | --- |
| **Canonical dataset & `draught_exposed`** | **Backend** (`api/src/server.js`, `api/src/validation.js`) + **Frontend** (`TableInspector.jsx`, `SeatingMap.jsx`) | Every table in `venue.json` requires `draught_exposed: boolean`. Local server must seed from `datasets/`. |
| **Optimize & Repair payload/metrics** | **Backend** (`app.js`, `solverRunner.js`) + **Frontend** (`App.jsx`, `MetricsBar.jsx`, `TableInspector.jsx`) | Backend sends `{mode: 'optimize'|'repair', previous_assignments}` to solver; Frontend reads `metrics.moved_guests`, `metrics.moved_guest_ids`, `metrics.weighted_move_cost`, `metrics.newly_seated_count`, `metrics.newly_seated_guest_ids`. |
| **Infeasibility & error surfacing** | **Backend** (`solverRunner.js`, `app.js`) + **Frontend** (`App.jsx`) | `GET /jobs/:id` returns `status: 'FAILED'`, `solver_status: 'INFEASIBLE'|'MODEL_INVALID'|'UNKNOWN'`, `shortages[]`, `validation_errors[]`, `metrics.solver.infeasibility_source`. Frontend renders `shortages[].message` and error banner cleanly. |
| **Plan approval & `409` stale flow** | **Backend** (`app.js`, `store/*.js`) + **Frontend** (`App.jsx`, `MetricsBar.jsx`) | Mutating input increments `input_version`; approving an older plan returns HTTP `409`; Frontend shows stale badge and prompts re-optimize/repair. |
| **Final E2E test & `README.md` update** | **Both** (with Solver verification if needed) | Update `README.md` to reference `datasets/`, `draught_exposed`, and `02310e4` benchmark numbers from `solver/benchmark.py`; record demo video/screenshots. |

---

## 5. Recommended Development Order

1. **Immediate Parallel Unblock (First 1–2 hours)**
   - **Team Member B (Backend/AWS)**: Update `api/src/server.js` -> `datasets/`, update `api/src/validation.js` + `api/tests/api.test.js`, run `cd api && npm test`.
   - **Team Member A (Frontend)**: Add `draught_exposed` checkbox (`TableInspector.jsx`) and map indicator (`SeatingMap.jsx`), add `newly_seated_guest_ids` badge (`MetricsBar.jsx` / `TableInspector.jsx`), fix Late RSVP ID generation (`App.jsx`).
2. **Local Integration Checkpoint (Hour 2–3)**
   - Start `api` (`npm start` on `:3001`) + `frontend` (`npm run dev` on `:5173`).
   - Run full local E2E walkthrough: `Optimize` (400 guests) -> `Approve` (`200`) -> toggle heater `H01` -> `Approve` (`409`) -> `Repair` -> verify moved guests & `0` violations -> `+ Late RSVP` -> `Repair` -> force warm+WC shortage -> verify shortage report.
3. **Parallel Polish & AWS Packaging (Hours 3–8)**
   - **Team Member B (Backend/AWS)**: Install `aws`/`sam` CLI, create `solver/Dockerfile` + update `infra/template.yaml`, run `sam build` + `sam deploy --guided`, smoke-test cloud endpoints.
   - **Team Member A (Frontend)**: Build `GuestListPanel.jsx` / UI polish + `frontend/amplify.yml`, verify `npm run build`.
4. **Cloud Integration & Freeze (Before `2026-12-20 22:00 IST`)**
   - Connect Amplify to `ApiEndpoint`, tighten `CorsOrigin`, run full cloud E2E test, update `README.md`, capture demo video/screenshots.

---

## 6. GitHub Collaboration Strategy

- **Protected baseline**: Do **not** rewrite or force-push `main` (`02310e4` has the verified solver core).
- **Suggested branches**:
  - `main` — protected integration branch
  - `feat/frontend-ui` — owned by **Team Member A (Frontend)**
  - `feat/backend-aws` — owned by **Team Member B (Backend & AWS)**
  - *(Solver fixes, if any)* `fix/solver-*` — owned by **Solver owner**
- **Workflow**:
  1. Branch off `main`: `git checkout -b feat/<area>`
  2. Before opening a PR / merging into `main`, run:
     - Solver: `solver/.venv/Scripts/python.exe -m pytest -v tests/test_solver.py`
     - Backend: `cd api && npm test`
     - Frontend: `cd frontend && npm run build`
  3. Merge `feat/backend-aws` first (once local E2E passes), rebase `feat/frontend-ui` on `main`, then merge `feat/frontend-ui` with `--no-ff` (no force-push).

---

## 7. Final Submission Checklist

- [ ] **Local E2E works**: `datasets/` loads cleanly, `Optimize` (400 guests) produces validated plan, `Repair` handles heater failure / table removal / late RSVP, infeasible case shows exact shortage message.
- [ ] **Approval versioning works**: Approving current plan returns `200`; modifying input and approving old plan returns `409 Conflict`.
- [ ] **AWS deployed**: `SolverFunction` (Python 3.12 container), `ApiFunction`, `HttpApi`, `EventsTable`, `PlansBucket`, and Amplify frontend live and talking without CORS errors.
- [ ] **All automated tests pass**: `pytest -v tests/test_solver.py` (`23/23`+) and `cd api && npm test` (`5/5`+) and `cd frontend && npm run build`.
- [ ] **Docs updated**: `README.md` matches `datasets/`, `draught_exposed`, `02310e4` benchmark numbers, and live URL; `AI_DISCLOSURE.md` is current.
- [ ] **Clean repo & demo assets**: Zero `.env`, secrets, PII, `.venv`, or `node_modules` committed; demo video/screenshots recorded before `2026-12-20 23:59 IST`.
