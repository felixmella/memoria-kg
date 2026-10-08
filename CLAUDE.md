# Memoria de título — notes for working in this repo

The code is in `DEMO/`; run everything from there with `DEMO/.venv` (Python 3.13). Prose
(report, proposal) is Spanish; code, comments and commits are English.

## Never spend tokens unasked

No OpenAI call (extraction, judge, embeddings) without the user's explicit go-ahead for that
run: the project is budget-constrained. Verify offline instead:

- `python -m pytest` (from `DEMO/`): offline, ~2 s. The fakes in `tests/support.py` stand
  in for OpenAI (scripted judge, deterministic embeddings, `place()` to set a cosine) and for
  Neo4j.
- `docker compose --profile test up -d neo4j-test` enables `tests/test_integration_neo4j.py`
  (port 7688, in-memory). Never point a test or experiment at the local graph (7687): it is
  the source of truth.
- Saved data: `data/output/<run>/*.json` (index: `data/output/EXPERIMENTS.md`) and graph
  snapshots in `data/snapshots/` (gzipped JSON; `snapshot.py` shows the format) can be
  analysed directly.
- Langfuse (keys in `DEMO/.env`) is free to read: alignment routes, judge reasons and
  per-call costs live there. Use `/api/public/v2/observations?traceId=...&fields=core,basic,io,usage`;
  the legacy `/api/public/observations` endpoint times out. Statements carry
  `load_trace_id` and `extraction_trace_id`; builds are Langfuse sessions (`build-01`).

## Conventions

- Named runs go to `--output-dir data/output/<name>/` and are committed; files written
  directly into `data/output/` are ad hoc and gitignored. Never overwrite a build's outputs.
- Every input article needs its URL in `data/input/sources.json` (a test enforces it).
- `extraction/schema.py` is the contract every method writes. Additive optional fields are
  fine; anything that makes existing files unreadable bumps `SCHEMA_VERSION`, and
  `tests/test_data.py` loads every saved run to catch it.
- Model contract violations are recorded (`anomalies`, `run.failures`), never raised.
- Similarity alone never merges in alignment; everything above the `low` threshold goes to
  the judge. Known regression cases from build-01 are in `tests/test_aligner.py`.
- Branches: work on `dev`, pushed to the `private` remote; `origin` is the public repo
  (`main`). Commit or push only when asked; one small reviewed change per commit.
