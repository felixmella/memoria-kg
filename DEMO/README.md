# DEMO — the pipeline

Memoria Chilena text → provenance-anchored triples (JSON) → reified knowledge graph (Neo4j).
The design is described in the repository README; this file is how to run it.

## Setup

```bash
py -3.13 -m venv .venv
.venv\Scripts\activate                 # Linux/macOS: source .venv/bin/activate
pip install -r requirements-dev.txt    # requirements.txt + pytest
copy .env.example .env                 # then fill it in; .env is gitignored
docker compose up -d                   # local Neo4j: http://localhost:7474, bolt :7687
```

`.env` holds the OpenAI key, the extraction model (`OPENAI_MODEL`), the alignment judge
(`JUDGE_MODEL`), the local and Aura Neo4j credentials, and optionally Langfuse keys (without
them nothing is traced and everything else works the same).

## Extract: `run.py`

```bash
# Segmentation only: no key, no calls.
python run.py data/input/sample_synthetic.txt --segment-only

# A narrative, into a named run folder (named runs are committed; see below).
python run.py "data/input/Pedro Aguirre Cerda (1879-1941).txt" \
  --method sequential-state --output-dir data/output/build-02 --session build-02

# Its chronology: blank-line entries, the narrative as context for each.
python run.py "data/input/Pedro Aguirre Cerda (1879-1941)_Chronology.txt" \
  --chronology-context "data/input/Pedro Aguirre Cerda (1879-1941).txt" \
  --output-dir data/output/build-02 --session build-02
```

Methods, all writing the same `DocumentExtraction` contract (`extraction/schema.py`):

| `--method` | Calls | Context |
|---|---|---|
| `unit-context` (default) | one per sentence or entry | the whole document (or narrative, in chronology mode) |
| `sequential-state` | one per chunk of `--chunk-chars` | a bounded state carried from earlier chunks |
| `whole-article` | one, plus `--gleanings N` | the whole article, numbered |

A chronology (`*_Chronology.txt`) must be run with `--chronology-context`, which only
`unit-context` supports; `--part presentacion` extracts one as plain narrative instead.

A call that fails (truncated output, content filter, refusal, invalid output, API error) is
recorded in `run.failures` with whatever the model returned, and the run goes on; a run where
every call failed writes nothing. Contract violations the model makes are recorded per
triple in `anomalies`, never raised.

## Load: `load.py`

```bash
python load.py --align --session build-02 data/output/build-02/*.json   # into local
python load.py                                                          # graph stats only
```

`--align` resolves entities and predicates with embeddings plus an LLM judge (always the
judge above the similarity floor; never similarity alone). Without it, entities and
predicates are deduplicated by exact string only; the two modes refuse to share a database.
`--reset` wipes the graph first; `--target aura` writes to Aura instead of local.

Each `Statement` carries its source span, its time as a queryable interval, the extraction
run and trace, the mention names and types as extracted, and how each of subject, object and
predicate was aligned (`*_route`, `*_score`). A statement whose subject and object were merged
into one entity is flagged in `alignment_anomalies`. Re-loading the same file adds nothing.

## Copy the graph: `snapshot.py`

```bash
python snapshot.py export                                   # local -> data/snapshots/<time>.json.gz
python snapshot.py import data/snapshots/build-01.json.gz --to aura --reset
```

The graph is built once, on local, and copied from there: rebuilding would not reproduce it,
since alignment asks a model.

## Audit alignment: `audit_alignment.py`

```bash
python audit_alignment.py build-01 --snapshot data/snapshots/build-01.json.gz
```

Reads a build's Langfuse session and writes `data/audit/<session>-alignment.csv`: one row
per judged decision (merged into / kept apart from / inverse of), with the candidate,
similarity, the judge's reason and the sentence, and empty `correct` and `note` columns to
fill in by hand. Semicolon-separated, for Excel under es-CL.

## Tests

```bash
python -m pytest                                  # offline, a few seconds, no API calls
docker compose --profile test up -d neo4j-test    # optional: enables the Neo4j tests
```

The integration tests run the aligned load against a throwaway database on port 7688 (data
in memory), wiping it on every test; they are skipped when it is down and refuse any other.

## Data

- `data/input/` — one file per Memoria Chilena tab, named for its article
  (`<title>.txt`, `<title>_Chronology.txt`); `sources.json` gives each article's URL.
- `data/output/<run>/` — named runs, committed; `EXPERIMENTS.md` indexes them. Files written
  directly into `data/output/` are ad hoc and stay local. `legacy-v1/` is the first stage.
- `data/snapshots/` — graph snapshots; `build-01.json.gz` is the current build.
- `data/audit/` — alignment labelling sheets, one per build.
