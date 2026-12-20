# AI Disclosure

This repository was scaffolded and implemented with AI assistance (Google Antigravity).

## What was generated
- Repository structure, `.gitignore`, and documentation (`README.md`, `AI_DISCLOSURE.md`).
- Synthetic dataset generator (`data/generate_synthetic.py`) producing strictly fictional IDs (no real names or personal data).
- Python solver package (`solver/`): data loaders, precheck shortage analyzer, independent plain-Python validator, OR-Tools CP-SAT optimize/repair solver, Lambda handler, and `pytest` suite.
- Node.js + Express API (`api/`): `serverless-http` Lambda entry point, single-table DynamoDB/S3 store adapter, local in-memory store, async solver dispatcher, contract validation, and Jest test suite.
- React + Vite + Tailwind frontend (`frontend/`): interactive SVG seating map with stable table IDs, table inspector, shortage alerts, metrics summary, and optimize/repair/approve workflow.
- AWS SAM infrastructure template (`infra/template.yaml`).
- OpenAI Codex assisted with local integration, validation, the animated marigold landing page, planner UI, version handling, tests, benchmarking and handoff documentation. Impeccable and Ponytail informed design and code simplification.
- The current solver supports global weighted repair, pre-solve diagnostics and independent validation. The current synthetic dataset lives in datasets/.
- The README records local measurements and outstanding cloud verification.

## Guardrails verified
- Synthetic data only; no real names or personal data.
- No ML, computer vision, or Bedrock usage.
- Independent validator contains no OR-Tools imports and does not read solver variables.
- All reported benchmark metrics come from real solver runs recorded with seed and settings.
