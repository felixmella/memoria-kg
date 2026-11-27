# Memoria de título — notes for working in this repo

The code is in `DEMO/`; run everything from there with `DEMO/.venv` (Python 3.13). Prose
(report, proposal) is Spanish; code, comments and commits are English.

The document-graph extraction (schema version 3) is built and has been run on the whole
corpus: build `corpus-v3-01`, 991 minisites (`data/output/EXPERIMENTS.md`, "The corpus";
git tag `corpus-v3-01`). That build stays as it is: it is the report's first full run, and
no correction pass is applied to it.

The process is frozen: git tag `process-final` (2026-11-25). Its prompts are recorded as
`final` (extraction `final`, `triples-final`; alignment `final`); runs and graphs made
before keep the development's numbers (v3, v4; the final alignment prompts were v5). How it
got there: `REVISION_PLAN.md`, sections 7 to 9 (the revision, validated on the 60 sample
minisites) and 10 (the review before the freeze, which changed alignment and the load), and
`data/output/EXPERIMENTS.md`. `IMPLEMENTATION_PLAN.md` remains the design of record. Read
the revision plan before starting a session.

The runs are done (2026-11-27; `ROADMAP.md`, section 8, and `EXPERIMENTS.md`, "The
evaluation"). The evaluation compared extraction models, judges and the two structures on
the sample `eval-100`, and chose `zai-org/GLM-5.3-Flash` to extract, with DeepSeek V4.1 Flash
kept as the judge. The final graphs are `corpus-final` (the document graph) and
`corpus-final-triples` (the triple method from its inventories), 991 minisites each (git tag
`corpus-final`). No further graph-building run is planned. Changing the process now makes a
new version: new prompt names, a validation run, a new tag. What is left (the labelling, the
competency questions, the application, the report) is in `ROADMAP.md`.

The application and the report now live in a separate project, `../memoria_app` (since
2026-11-24): the web app that explores the graphs (not implemented yet; its brief is
`docs/BRIEF.md` there) and the report (`informe/`, LaTeX). The untracked files at the top of
this repository (`Título_de_la_Memoria_Tesis_v1/`, the author's earlier draft; `informe/`, an
old copy of the report; a draft PDF and the meeting notes) are for reading only and stay
outside git. A new graph from this pipeline reaches the app as a snapshot copied into
`../memoria_app/data/snapshots/` with an entry in its `data/graphs.json`. All the graphs of
the evaluation and the final runs are there since 2026-11-27.

The graphs of the evaluation and the final runs live in containers `memoria-neo4j-eval100-glm`
(Bolt 7700), `-eval100-glm-repeat` (7686) and `-eval100-glm-triples` (7685), the last two
stopped to leave Docker memory for `memoria-neo4j-corpus-final` (7699) and
`memoria-neo4j-corpus-final-triples` (7684). Their passwords are not in the repository;
their full snapshots (`data/snapshots/*-full.json.gz`, local only) restore any of them.

The validation graphs live in containers `memoria-neo4j-validation-a`, `-b` and `-c` (Bolt
7695, 7696, 7697: realign-v4-60, validation-v4-60, validation-triples-60) and `-d` (7698:
validation-final-60, the final aligner on the extractions of validation-v4-60), with their
full snapshots as `data/snapshots/*-60-full.json.gz` (local only).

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

- `python -m pytest` (from `DEMO/`): offline, about 50 s (it checks every saved run). The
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
- Branches: work on `dev`, pushed to the `private` remote; `origin` is the submission
  repository (`main`, fast-forwarded to `dev` when the work is in order). Commit or push only
  when asked; one small reviewed change per commit.
