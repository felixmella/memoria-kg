# Memoria de título — notes for working in this repo

The code is in `DEMO/`; run everything from there with `DEMO/.venv` (Python 3.13). Prose
(report, proposal) is Spanish; code, comments and commits are English.

The document-graph extraction (schema version 3) is built and has been run on the whole
corpus: build `corpus-v3-01`, 991 minisites (`data/output/EXPERIMENTS.md`, "The corpus";
git tag `corpus-v3-01`). That build stays as it is: it is the report's first full run, and
no correction pass is applied to it.

The process has been revised (extraction prompt v4, alignment prompts v4, the triple method
`document-triples`) and validated on the 60 sample minisites: `REVISION_PLAN.md` sections 7
to 9 (the gap table, the decisions, the freeze checklist) and `data/output/EXPERIMENTS.md`,
"The revised process". The next step is the author's: tag the frozen code (`process-final`)
and approve the final runs. What follows the freeze (the runs, the evaluation, the
application, the report) is in `ROADMAP.md`. `IMPLEMENTATION_PLAN.md` remains the design of
record. Read the revision plan before starting a session.

The validation graphs live in containers `memoria-neo4j-validation-a`, `-b` and `-c` (Bolt
7695, 7696, 7697: realign-v4-60, validation-v4-60, validation-triples-60), with their full
snapshots as `data/snapshots/*-60-full.json.gz` (local only).

Where the corpus build lives: the Docker container `memoria-neo4j-corpus-v3-01` (Bolt on
7694, Docker Desktop must be running; point a CLI at it with `NEO4J_LOCAL_URI` and the
password in the environment, which wins over `.env`), the full snapshot `data/snapshots/corpus-v3-01-991-full.json.gz`
(gitignored, 214 MB, the only file an aligned load can continue from), the vector-free one
`corpus-v3-01-991.json.gz` (committed), and the Aura instance (a showcase copy; it pauses
when unused and then does not resolve in DNS until resumed).

## Never spend tokens unasked

No paid model call (extraction, judge, embeddings) without the user's explicit go-ahead for
that run: the project is budget-constrained. Models are open-weight only, served by DeepInfra
(`DEEPINFRA_API_KEY`) or, with `LLM_BASE_URL` set, by a local server such as Ollama;
`extraction/models.py` is the one place that decides where calls go. The `openai` package is
just the HTTP client for that protocol: OpenAI itself is not used, and its models and
`OPENAI_*` variables must not come back. Verify offline instead:

- `python -m pytest` (from `DEMO/`): offline, about 30 s (it checks every saved run). The
  fakes in `tests/support.py` stand in for the model client (scripted judge, deterministic
  embeddings, `place()` to set a cosine) and for Neo4j.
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
- `extraction/schema.py` is the contract the triple methods write (version 2) and
  `extraction/docgraph.py` the one `--method document-graph` writes (version 3);
  `extraction/reader.py` opens either. Additive optional fields are fine; anything that makes
  existing files unreadable bumps `SCHEMA_VERSION`, and `tests/test_data.py` loads every saved
  run to catch it.
- Model contract violations are recorded (`anomalies`, `run.failures`), never raised.
- `models.json` holds the request parameters per model (`defaults` plus per-model entries);
  a model tried for the first time gets an entry there, not a special case in code.
- A graph is tied to its embedding model. build-01 and build-02 hold 1536-dim embeddings from
  the OpenAI period and cannot be aligned onto; `BAAI/bge-m3` (1024) is the model now.
- Similarity alone never merges in alignment; everything above the `low` threshold goes to
  the judge. Known regression cases from build-01 are in `tests/test_aligner.py`.
- Branches: work on `dev`, pushed to the `private` remote; `origin` is the public repo
  (`main`). Commit or push only when asked; one small reviewed change per commit.
