# Memoria de título — notes for a coding session

This repository is the pipeline of the Memoria de Título "Desarrollo de un Knowledge Graph
sobre la Historia Chilena usando IA" (Félix Mella, FCFM, Universidad de Chile): the code and
the data that built knowledge graphs of the 991 minisites of Memoria Chilena. The work is
finished. The process was frozen on 2026-11-25 (git tag `process-final`), and the final graphs
were built on 2026-11-27 (git tag `corpus-final`).

Read first:
- `README.md`: the overview, the results, and how to open a final graph;
- `DEMO/README.md`: every command;
- `docs/README.md`: the record (the design, the revision, the roadmap);
- `DEMO/data/output/EXPERIMENTS.md`: every run and build, with its numbers.

## Where things stand

- **The final graphs** are `corpus-final` (the document graph) and `corpus-final-triples` (the
  triple method from its inventories), 991 minisites each. Both were extracted by
  `zai-org/GLM-5.3-Flash`, chosen in the evaluation on the sample `eval-100`, and aligned by
  `deepseek-ai/DeepSeek-V4.1-Flash-1017`, kept as the judge. Their snapshots are in
  `DEMO/data/snapshots/`; the ones with vectors are attached to the GitHub release
  `corpus-final`. No further graph-building run is planned.
- **`corpus-v3-01`**, the first full run (git tag `corpus-v3-01`), stays as it was built: no
  correction pass is applied to it.
- **The process's names.** Its prompts are recorded as `final` (extraction `final` and
  `triples-final`, alignment `final`). Runs and graphs made before the freeze keep the
  development's names: v3 and v4, and v5 for the alignment prompts that became final.
  Changing the process now makes a new version: new prompt names, a validation run and a new
  tag.
- **The application** that explores and queries the graphs is the companion repository
  [memoria-kg-app](https://github.com/felixmella/memoria-kg-app). It reads this repository's
  snapshots, copied into its `data/snapshots/` and catalogued in its `data/graphs.json`, and
  never changes them.

## Never spend tokens unasked

No paid model call (extraction, judge, embeddings) without the user's explicit go-ahead for
that run: the project is budget-constrained. Models are open-weight only, served by DeepInfra
(`DEEPINFRA_API_KEY`) or, with `LLM_BASE_URL` set, by a local server such as Ollama;
`extraction/models.py` is the one place that decides where calls go. The `openai` package is
just the HTTP client for that protocol: OpenAI itself is not used, and its models and
`OPENAI_*` variables must not come back. Verify offline instead:

- `python -m pytest` (from `DEMO/`): offline, about a minute (it checks every saved run). The
  fakes in `tests/support.py` stand in for the model client (scripted judge, deterministic
  embeddings, `place()` to set a cosine) and for Neo4j.
- `docker compose --profile test up -d neo4j-test` enables `tests/test_integration_neo4j.py`
  (port 7688, in-memory). Never point a test or experiment at the main local database (7687):
  the tests have their own.
- Saved data: `data/output/<run>/*.json` (index: `data/output/EXPERIMENTS.md`) and graph
  snapshots in `data/snapshots/` (gzipped JSON; `snapshot.py` shows the format) can be
  analysed directly.
- Langfuse (keys in `DEMO/.env`) is free to read: alignment routes, judge reasons and
  per-call costs live there. Use `/api/public/v2/observations?traceId=...&fields=core,basic,io,usage`;
  the legacy `/api/public/observations` endpoint times out. Statements carry
  `load_trace_id` and `extraction_trace_id`; builds are Langfuse sessions (`build-01`).

## Conventions

- The code is in `DEMO/`; run everything from there with `DEMO/.venv` (Python 3.13). Prose
  (the report) is Spanish; code, comments, commits and these documents are English.
- Named runs go to `--output-dir data/output/<name>/` and are committed; files written
  directly into `data/output/` are ad hoc and gitignored. Never overwrite a build's outputs.
- Every input article needs its URL in `data/input/sources.json` (a test enforces it).
- Statement offsets index the texts of `data/corpus/text/` and `data/input/` exactly, so
  `.gitattributes` keeps git from converting their line ends.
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
- Snapshots with vectors (`data/snapshots/*-full.json.gz`) are gitignored, up to 390 MB: they
  are the only files an aligned load can continue from. The two final ones are on the release
  `corpus-final`.
- Similarity alone never merges in alignment; everything above the `low` threshold goes to
  the judge. Known regression cases from build-01 are in `tests/test_aligner.py`.
- The code is MIT (`LICENSE`); the data is CC BY-SA 3.0, as its source (`DEMO/data/LICENSE.md`).
- Commit or push only when asked; one small reviewed change per commit.
