# AI Disclosure

This repository was scaffolded and implemented with AI assistance (Google Antigravity).

## What was generated
- Repository structure, `.gitignore`, and documentation (`README.md`, `AI_DISCLOSURE.md`).
- Synthetic dataset generator (`data/generate_synthetic.py`) producing strictly fictional IDs (no real names or personal data).
- Python solver package (`solver/`): data loaders, precheck shortage analyzer, independent plain-Python validator, OR-Tools CP-SAT optimize/repair solver, Lambda handler, and `pytest` suite.
- Node.js + Express API (`api/`): `serverless-http` Lambda entry point, single-table DynamoDB/S3 store adapter, local in-memory store, async solver dispatcher, contract validation, and Jest test suite.
- React + Vite + Tailwind frontend (`frontend/`): interactive SVG seating map with stable table IDs, table inspector, shortage alerts, metrics summary, and optimize/repair/approve workflow.
- AWS SAM infrastructure template (`infra/template.yaml`).
- Solver core update (this pass):
  - `datasets/generate.py` and generated `datasets/` (`guests.csv`, `venue.json`, `relationships.json`) using a discarded hidden reference seating and the approved `draught_exposed: bool` table field.
  - Strict Pydantic v2 models in `solver/models.py` (with `pydantic` added to `solver/requirements.txt`).
  - Plain-Python necessary-shortage diagnostics in `solver/diagnostics.py`.
  - Independent plain-Python validator in `solver/validator.py` (zero OR-Tools imports).
  - Sparse lexicographic CP-SAT solver in `solver/solver.py` (optimize only; no repair in this pass).
  - Reproducible benchmark script in `solver/benchmark.py` and pytest suite in `tests/test_solver.py`.
  - Legacy `solver/precheck.py` and `solver/handler.py` from the earlier commit were left untouched (note: they reference the previous dataclass `solver/models.py` API).

## Guardrails verified
- Synthetic data only; no real names or personal data.
- No ML, computer vision, or Bedrock usage.
- Independent validator contains no OR-Tools imports and does not read solver variables.
- All reported benchmark metrics come from real solver runs recorded with seed and settings.
