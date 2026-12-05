# DEMO — the pipeline

Memoria Chilena text → provenance-anchored statements (JSON) → knowledge graph (Neo4j), in
two structures: the document graph and, for comparison, triples. The design is described in
the repository README; this file is how to run it.

Most of what follows reads saved data and runs offline. The commands that call a model, and
so cost money, are marked *paid*; they need a model endpoint key in `.env`. To open a final
graph and nothing else, the repository README's "Running it" is enough.

## Setup

```bash
py -3.13 -m venv .venv
.venv\Scripts\activate                 # Linux/macOS: source .venv/bin/activate
pip install -r requirements-dev.txt    # requirements.txt + pytest
copy .env.example .env                 # then fill it in; .env is gitignored
docker compose up -d                   # local Neo4j: http://localhost:7474, bolt :7687
```

`.env` holds the model endpoint's key, the extraction model (`EXTRACT_MODEL`), the alignment
judge (`JUDGE_MODEL`), the embedding model (`EMBED_MODEL`), the local and Aura Neo4j
credentials, and optionally Langfuse keys (without them nothing is traced and everything else
works the same).

## Models

The pipeline runs on open-weight models only. Every model call (extraction, alignment judges,
embeddings) goes to one endpoint (`extraction/models.py`):

- **DeepInfra**, the default: set `DEEPINFRA_API_KEY`. Model names are DeepInfra's. The final
  graphs were extracted by `zai-org/GLM-5.3-Flash`, aligned by
  `deepseek-ai/DeepSeek-V4.1-Flash-1017` as the judge, and embedded with `BAAI/bge-m3`.
- **A local server** such as Ollama: set `LLM_BASE_URL=http://localhost:11434/v1`. Model names
  are its tags (`qwen3.5:9b`, `bge-m3`). build-local-01 was made this way.

The `openai` Python package is only the HTTP client for that endpoint's protocol; the client
is always built with an explicit base URL, so nothing is sent to OpenAI.

What the pipeline needs from a model: chat completions with a JSON-schema `response_format`
(every call asks for a structured answer), and for embeddings an entry in
`graph/embeddings.py:EMBED_DIMS`. `models.json` holds the request parameters sent with each
chat call: `defaults` for every model (`max_tokens`), plus per-model entries
(`reasoning_effort: none` turns off a reasoning model's thinking). Give a new model an entry
there; the parameters used are recorded on each run (`run.params.request_params`). A name may
carry a variant after `@` (`org/name@thinking`): the same model under other parameters, called
by its own name and recorded with the variant, so two runs of one model stay apart. The
alignment judges cap their own short answers at 1,024 output tokens, whatever the model's
entry says.

A graph can only be extended with the embedding model it was built with: `load.py --align`
refuses a graph whose stored embeddings have another dimension. build-01 and build-02 were
embedded with a 1536-dimension model that is no longer used, so their snapshots can be
imported and queried but not aligned onto.

## Extract: `run.py`

```bash
# Segmentation only: no key, no calls.
python run.py data/input/sample_synthetic.txt --segment-only

# Paid: a narrative, into a named run folder (named runs are committed; see below).
python run.py "data/input/Pedro Aguirre Cerda (1879-1941).txt" \
  --method sequential-state --output-dir data/output/my-run --session my-run

# Paid: its chronology, blank-line entries with the narrative as context for each.
python run.py "data/input/Pedro Aguirre Cerda (1879-1941)_Chronology.txt" \
  --chronology-context "data/input/Pedro Aguirre Cerda (1879-1941).txt" \
  --output-dir data/output/my-run --session my-run
```

Three methods write triples, the `DocumentExtraction` contract (`extraction/schema.py`,
schema version 2):

| `--method` | Calls | Context |
|---|---|---|
| `unit-context` (default) | one per sentence or entry | the whole document (or narrative, in chronology mode) |
| `sequential-state` | one per chunk of `--chunk-chars` | a bounded state carried from earlier chunks |
| `whole-article` | one, plus `--gleanings N` | the whole article, numbered |

A chronology (`*_Chronology.txt`) must be run with `--chronology-context`, which only
`unit-context` supports; `--part presentacion` extracts one as plain narrative instead.

`run.py` refuses to start when its output file already exists; pass another `--output-dir`,
or `--force` to overwrite.

### The document graph: `--method document-graph`

```bash
# Paid: a whole minisite, the narrative and "<narrative>_Chronology.txt" when it is next to it.
python run.py "data/input/Carlos Ibáñez del Campo (1877-1960).txt" \
  --method document-graph --output-dir data/output/my-minisite --session my-minisite
```

The fourth method writes another contract, schema version 3 (`extraction/docgraph.py`), one
JSON per minisite: an inventory that declares each entity of the document once, and
statements with any number of arguments. An argument has a role (`sujeto`, `objeto`,
`atributo`, or the preposition the text introduces it with) and a value, which is an
inventory entity or a literal copied from the text. `docs/IMPLEMENTATION_PLAN.md` has the
design.

It takes two steps (`extraction/prompts_v3.py`, recorded as prompt `final` since the freeze;
earlier runs record `v3` and `v4`): the inventory, in one call per
`--inventory-chars` source characters (one call for most minisites), then one call per range
of `--range-chars` for the statements. Every call gets the whole document, so the calls of a
minisite share a cached prefix. Units the model leaves unanswered are asked again
(`--retries`), and `--gleanings N` adds passes asking for what was missed. Python then checks
every entry and statement against the text; what fails is recorded in its `anomalies` as
`<name>: <detail>`.

The model on DeepInfra sometimes misspells what it copies for the rest of an answer. Such an
answer is recorded as a failure with error `miscopied` and asked again while a retry is left;
the last attempt is kept as it comes, with its anomalies.

`extraction/reader.py` opens a saved file of either version, and `load.py --align` loads
either (see below).

A call that fails (truncated output, content filter, refusal, invalid output, API error) is
recorded in `run.failures` with whatever the model returned, and the run goes on; a run where
every call failed writes nothing. Contract violations the model makes are recorded per
triple in `anomalies`, never raised.

## The corpus: `corpus.py`

```bash
python corpus.py fetch      # the listing and every minisite page, one request per 2 s (robots.txt)
python corpus.py parse      # cached pages -> data/corpus/text/, manifest.json, links.json
python corpus.py stats      # sizes, for a cost projection
```

Memoria Chilena publishes each minisite as one page holding both texts the pipeline reads.
`fetch` caches the pages in `data/corpus/html/` (gitignored, ~120 MB; a cached page is not
fetched again) and `parse` writes the presentation and the chronology in the format of
`data/input/`, plus a manifest (id, title as published, URL, sizes). What is not narrative
is left out of the text, as in the pilot files, and kept in the manifest: the epigraph a
presentation may open with (209 minisites) and the site's notes about the minisite itself,
«La actualización de este minisitio se publicó…» (42). Invisible characters (soft hyphens,
zero-width spaces) are dropped. The parser reproduces the hand-collected pilot and
development texts except one the site has edited since (Carlos Ibáñez del Campo's
chronology), which is why `data/input/` stays as it is.

`links.json` keeps the links the site's editors put in the texts, with their exact spans:
a mention linked to the minisite about it (`ut`), to an article inside a minisite (`ui`) or
to a digitized object (`od`). They are a reference for alignment (`eval_links.py`, below).

## Extract many minisites: `batch.py`

```bash
python batch.py --run my-run --sample 50 --seed 1 --dry-run              # selection and cost
python batch.py --run my-run --sample 50 --seed 1 --budget 0.50          # paid
python batch.py --run my-run --status                                    # spent, projection
# How the final runs were made (paid; a minisite already extracted is skipped, so here they
# find nothing left to do): every minisite, the chosen model.
python batch.py --run corpus-final --model zai-org/GLM-5.3-Flash --budget 7.5 --workers 8
python batch.py --run corpus-final-triples --triples-from corpus-final \
    --model zai-org/GLM-5.3-Flash --budget 6.5 --workers 8
```

The document-graph extraction of `run.py` over minisites of the manifest, into
`data/output/<run>/<stem>.json`. It resumes (a minisite with an output is skipped), runs
`--workers` minisites at once, and needs `--budget`: a minisite starts only if what the run
has spent plus a reservation for those in progress stays within it. Without `--sample`,
`--around` or `--ids` it takes every minisite. Three minisites in a row whose every call
failed (a key, quota or balance problem) stop it. `batch.jsonl` in the run folder has one
line per minisite. `--triples-from RUN` writes the triple method instead, from the step-1
inventories of RUN (below).

## Compare runs: `metrics.py`

```bash
python metrics.py data/output/build-deepinfra-01 data/output/dev-v3-01    # one column per run
python metrics.py data/output/dev-v3-01 --statements                      # and every statement
```

Offline. It computes the same indicators for triple runs and document-graph runs (units
covered, predicates ending in a preposition, entity names, output per source character,
anomalies by kind), and for document graphs the inventory and argument counts and the tokens
and cost of the run. Given graph snapshots (`data/snapshots/*.json.gz`) it prints the graph
indicators instead: entities, merges, alignment routes, predicates, for either graph model.
Its docstring defines each indicator.

```bash
python compare_runs.py data/output/eval100-deepseek-v4.1-flash data/output/eval100-glm-5.3-flash --markdown
python compare_runs.py data/output/eval100-hy4-flash data/output/eval100-hy4-flash-thinking \
    --only data/output/eval100-hy4-flash-thinking                # the 15 minisites both wrote
python billing.py --from 2026-11-26T23:00 --to 2026-11-27T08:00    # what DeepInfra billed
python langfuse_report.py reasoning eval100-glm-5.3-flash         # reasoning tokens of a run
```

`compare_runs.py` puts the extraction indicators of several runs side by side, with
`--only` restricting them to the minisites some runs share. `billing.py` reads what the
account was billed, per model, and `langfuse_report.py` reads the traces (a run's reasoning
tokens, the calls of a window); both are read-only and free, and need the account's keys. `EXPERIMENTS.md`, "How the
evaluation's numbers are made", lists which tool makes each table.

## Load: `load.py`

```bash
python load.py --align --session my-run data/output/my-run/*.json   # paid: into local
python load.py                                                      # graph stats only
```

`--align` resolves entities and predicates with embeddings plus an LLM judge (always the
judge above the similarity floor; never similarity alone). Without it, entities and
predicates are deduplicated by exact string only; the two modes refuse to share a database.
`--reset` wipes the graph first; `--target aura` writes to Aura instead of local. An input
can be a run folder, which stands for its `*.json`.

`--entity-floor` and `--predicate-floor` set the similarity below which an entity or
predicate is new without asking the judge. For document graphs the defaults are 0.50 and
0.60: corpus-v3-01, built at 0.70 for entities, showed the judge still matching 11% of the
entries between 0.70 and 0.80, and «Pinochet» missing the floor at 0.6996. A candidate found
by name reaches the judge whatever its similarity. The floors are recorded in each load's
trace metadata.

A judge call that fails (a truncated or invalid answer, an API error) is asked once more.
If it fails again the mention becomes a new node with route `judge:error`: a failed judgment
never merges and never aborts the load. The counts are printed with the aligner statistics.

Each `Statement` carries its source span, its time as a queryable interval, the extraction
run and trace, the mention names and types as extracted, and how each of subject, object and
predicate was aligned (`*_route`, `*_score`). A statement whose subject and object were merged
into one entity is flagged in `alignment_anomalies`. Re-loading the same file adds nothing.

### Loading document graphs

```bash
python load.py --align --session my-minisite data/output/my-minisite/*.json   # paid
```

`load.py` reads the contract version of its inputs. Document graphs (version 3) are written
as another graph model, so they need a database of their own: `load.py` refuses to mix them
with triples.

    (Statement)-[:ARG {role, order}]->(Entity)        one edge per entity that takes part
    (Statement)-[:HAS_PREDICATE]->(Predicate)
    (Statement)-[:FROM]->(Source)
    (Entity)-[:MENTIONED_IN {name, forms, route, score, reason, ...}]->(Source)

Literal arguments, time and the source unit stay on the `Statement` (`literal_roles`,
`literal_values`, `args_json`, `compact`). `MENTIONED_IN` is the record of an alignment
decision: the inventory entry as its document declared it, and how it was resolved.

Each `Source` records its load: the extraction it came from (`extraction_method`,
`extraction_model`, `extraction_prompt`, `extracted_at`), how much of it is in the graph
(`n_statements_extracted`, `n_statements_loaded`, `n_statements_without_entity`, `n_entries`,
`n_entries_cited`, `n_units`) and what it was aligned with (`judge_model`, `embed_model`,
`entity_floor`, `predicate_floor`, `align_prompt_version`, `loaded_at`, `load_trace_id`). A
snapshot then says how its graph was built without the Langfuse traces.

Alignment differs from the triple load (`graph/doc_aligner.py`):

- Each inventory entry is resolved once per document, and never against an entity another
  entry of the same document created, unless the two share a name or a form.
- **Nothing merges without the judge**. An identical name is a candidate, not a decision.
- **An entity is matched through every name it holds.** The working set keeps the vector of
  each name merged into an entity, not only of the one that created it (`alias_embeddings`
  on the node), and a candidate is scored by its nearest name. An entity first met as
  «CORFO» is otherwise out of reach of its own full name (0.41).
- **Candidates by name, whatever their similarity** (`via` on `MENTIONED_IN` says which
  lookup found the one chosen): the holders of the entry's exact name (`name`); the entities
  its `known_as` names or is nearest to (`known_as`); those named exactly as one of its forms
  (`forms`); a fuller form of its name written in its description or forms (`fuller`); those
  named by a phrase inside its name, the longest first (`contained`: «Partido Comunista» for
  «Partido Comunista de Chile»); and for a name of up to three words the entities whose
  names contain them, the most mentioned first (`tokens`).
- Deterministic vetoes run before the judge: two names with different numbers, a person
  against anything that is not one, and a name that contains the other after a preposition
  ("gobierno de X" against X; never between two persons). An entry whose candidates are all
  vetoed becomes a new entity with route `veto:<rule>`.
- The entity judge sees each candidate's names, three descriptions, the years its statements
  cover and three of them. An entity another entry of the same document just created is
  shown with what that document says of it (its statements are written only at the end).
  The rules say that an entity of the same name and type is the same one unless something
  concrete separates them (two founding or birth dates that cannot be one thing's, a fact
  before the other's founding or after its end, another author, country or kind of thing, a
  father and his son, a body or event that recurs under one name), that descriptions are
  hints a model wrote from one document and may misdate, and that a place is one whether a
  document treats it as a town, a port, a province or a region. `judge_bench.py` measures
  the judge on that question (below).
- Predicates are compared in normalized form and matched through the embeddings of a
  canonical predicate's members. **A judgment binds its document, not the form:** only the
  form that founded a canonical predicate joins it without the judge, and only while no other
  one holds it; any other use is judged in its document. **A form has one canonical predicate
  of its own at most:** a use the judge takes for none of the others founds it the first time
  (`judge:new`) and stays in it afterwards (`judge:own`); the form's own predicate is not
  offered to the judge, it is where the use goes otherwise. A predicate whose statements all
  take a direct object is not offered a cluster that almost never does, nor the reverse
  (`veto:diathesis`). A canonical predicate is named after its most used member; the model
  writes only its definition, from the members and statements that use them. The judge sees
  members and signature items with their counts.
- Inside one document every candidate is shown as it stood when the document began, so the
  calls sent ahead (`--judge-workers`) are the ones the decisions make.
- Both judges answer with a candidate number.

Not loaded, and counted: statements without any entity, and inventory entries no statement
cites.

A document graph whose statements are in the graph is skipped, so an interrupted load
resumes by running the same command. Statements are written last, in one transaction. Every
alignment decision is written when it is taken (an entry's on its `MENTIONED_IN`, a
predicate's in `Source.pending_predicates`, removed with the statements in), so a document
stopped in the middle, by an outage or by hand, is finished without asking anything twice
and without counting a predicate's statements twice.

**The triple method** (`batch.py --triples-from RUN`, method `document-triples`) extracts
triples from the same minisites, starting from each one's step-1 inventory in the paired
document-graph run. A triple is stored as a statement with roles `sujeto` and `objeto`, so it
loads, measures and queries like any document graph (`extraction/prompts_triples.py`).

`--judge-workers N` sends each document's judge calls ahead, N at a time, before its entries
(then its predicates) are decided one by one; a decision takes the answer sent ahead when its
prompt is identical, and asks again when an earlier decision of the same document changed
what it is shown. The decisions are those of a sequential load, several times faster; the
answers never taken are counted in the judge tokens (`graph/aligner.py`, `JudgeLookahead`).

Triples get the same corrections by default (`--aligner corrected`: `MentionAligner` and
`RawPredicateAligner`, the same vetoes, judge rules, numbered answers and member-embedding
predicate matching, with one decision per mention). `--aligner first` is the aligner of the
builds up to `build-deepinfra-01`, kept to reproduce them.

To query, the reserved roles work directly; for a marker, ask for the role and the type:

```cypher
MATCH (s:Statement)-[:HAS_PREDICATE]->(:Predicate {label: 'nombrar'})
OPTIONAL MATCH (s)-[:ARG {role: 'sujeto'}]->(quien:Entity)
OPTIONAL MATCH (s)-[:ARG {role: 'objeto'}]->(nombrado:Entity)
OPTIONAL MATCH (s)-[:ARG {role: 'atributo'}]->(cargo:Entity)
RETURN s.time_start, quien.canonical_name, nombrado.canonical_name, cargo.canonical_name;
```

## Copy the graph: `snapshot.py`

```bash
python snapshot.py export                                   # local -> data/snapshots/<time>.json.gz
python snapshot.py import data/snapshots/build-01.json.gz --to aura --reset
```

The graph is built once, on local, and copied from there: rebuilding would not reproduce it,
since alignment asks a model.

**Aura.** `import <file> --to aura --reset` restores a snapshot into the instance named by
`NEO4J_URI`, `NEO4J_USERNAME` and `NEO4J_PASSWORD` in `.env`. A free instance that goes
unused is paused, and a paused one does not even resolve in DNS ("could not connect": resume
it from the Aura console). A free instance holds 200,000 nodes, 400,000 relationships and
1 GB: `corpus-final` (79,602 nodes and 247,902 relationships) fits, and so does its triple
graph (104,972 and 312,926). Restore the snapshot without vectors there unless vector search
is wanted; a whole-corpus graph takes a few minutes to restore.

`export --no-embeddings` leaves out the vectors of entities and predicates, most of a
snapshot's size: `corpus-final-991.json.gz` is 20 MB without them and 311 MB with them,
over GitHub's limit of 100 MB for a file in git. Such a snapshot reads, measures and imports like any other, but no aligned load
can continue on the graph it restores; `load.py` refuses to try. Keep the full snapshot, or
the database, for that.

For reading and querying, the vector-free snapshot is also the better one. Measured on
`corpus-final` (2026-11-27, the same queries on the database the load built and on one
restored without vectors, both with 512 MB of page cache): queries that return the
properties they need took 23 to 51 ms with the vectors and 15 to 28 ms without. Queries
that return whole entities or predicates, as the Neo4j interface does, took 0.8 to 3.3 s
against 32 to 54 ms, and carried 11 to 16 MB of vectors. The database takes 722 MB on disk
with them and 162 MB without, and restoring `corpus-final-991.json.gz` takes about 30 s.

## Audit alignment: `audit_alignment.py`

```bash
python audit_alignment.py build-01 --snapshot data/snapshots/build-01.json.gz
```

Reads a build's Langfuse session and writes `data/audit/<session>-alignment.csv`: one row
per judged decision (merged into / kept apart from / inverse of), with the candidate,
similarity, the judge's reason and the sentence, and empty `correct` and `note` columns to
fill in by hand. Semicolon-separated, for Excel under es-CL.

## Label statements: `audit_statements.py`

```bash
python audit_statements.py sample data/output/pilot-v3-01 --n 100 --seed 1   # -> data/audit/
python audit_statements.py score data/audit/pilot-v3-01-statements.csv
```

A reproducible sample of a run's statements (or triples), stratified by document, as a sheet
in the format of the alignment audit: sentence, statement in compact notation, time, and the
columns `faithful`, `roles`, `complete` (si / no), `time` (si / no / vago) and `note`. `score`
gives the share of "si" per column with a Wilson 95% interval. `data/audit/pilot-v3-01-` and
`pilot-v2-01-statements.csv` hold 100 statements of each pilot extraction, seed 1.

## Score alignment against the editors' links: `eval_links.py`

```bash
python eval_links.py data/output/pilot-v3-01 data/snapshots/pilot-v3-01.json.gz
```

Offline. Each editor link is followed to the inventory entry written over it and to that
entry's graph entity. Mentions in different minisites linked to the same page should be one
entity (the share that is, is a recall of alignment), and one entity reached from different
pages is listed for reading. A minisite in the graph also counts as a mention of its own page.
The scores are also given over the tight links only: those that name the entry they reached
and span most of the form they reached it by, which leaves out a link wider than the entity
and a link on part of a longer name («Universidad de Chile» inside «Escuela de Derecho de la
Universidad de Chile»).

## Measure the entity judge: `judge_bench.py`

```bash
python judge_bench.py build data/output/corpus-v3-01 data/snapshots/corpus-v3-01-991.json.gz
python judge_bench.py run --name final --budget 0.10    # paid: about USD 0.06
python judge_bench.py report data/audit/judge-same-name/revised.jsonl data/audit/judge-same-name/final.jsonl
```

Pairs of entries that share a name and a type, with a known answer: the same entity when the
site's editors linked both to one page, different when they belong to different clusters of a
short table of homonyms (two journals of one title, the juntas of 1810 to 1973). Each pair is
asked as the aligner asks it, through its own prompt builder, when the graph holds the first
entry alone. `data/audit/judge-same-name/` keeps the 506 pairs measured on 2026-11-25 and the
judge's answers under the revision's instructions and under the final ones: of 300 pairs the editors link to one page, the judge
kept apart 13 (4.3%) and then 4 (1.3%); of 126 pairs of homonyms it joined 7 and then 8.
`--system FILE` tries other instructions; `--fold dev|test` takes half of the names.

## Explore a graph: `explorer/build.py` (prototype)

```bash
python explorer/build.py data/snapshots/pilot-v3-01.json.gz --out explorer.html
```

One page with a document-graph snapshot embedded in it, so it needs no database: find an
entity by any name the texts give it, its statements in time with the role it plays in each,
from a statement to its sentence and minisite, a date filter, its neighbourhood, and the
versions of one fact stated by different sentences. A prototype of the application's explorer.

## Show a graph in Neo4j: `queries/showcase.cypher`

27 Cypher queries for the whole-corpus graphs, each preceded by a `// === <title>` line and a
comment on what it shows, checked on a local `corpus-final` (under 1 s each). They go from
one statement to the whole corpus and back to a sentence:

- a statement with several participants;
- a life assembled from many minisites;
- a path between two people;
- questions by role and by preposition;
- the presidents read off the corpus;
- where the sources disagree;
- the alignment judge's decisions and reasons;
- the triple view as a projection;
- views of the whole graph that can be drawn: summarized by type, the map of the
  minisites, the facts stated in several texts.

Queries #15 and #25–#27 use APOC virtual nodes and relationships, which Aura has and the
local container does not. In Neo4j's result legend, caption `Entity` by `canonical_name`,
`Statement` by `predicate` and `ARG` by `role`.

## A picture of a whole graph: `overview_figure.py`

```bash
pip install -r requirements-figures.txt          # igraph and matplotlib; the pipeline does not need them
python overview_figure.py data/snapshots/corpus-v3-01-991.json.gz \
    data/figures/corpus-v3-01-entidades.png --mode entities     # or --mode statements
```

Offline, from a snapshot. `entities` links two entities when some statement has both as
arguments, which is where the clusters by period and subject show. `statements` draws the
graph as stored, each statement linked to its participants. Both draw the main connected
component, about 15 and 40 s for the whole corpus.

## Tests

```bash
python -m pytest                                  # offline, no API calls; it also reads every saved run
docker compose --profile test up -d neo4j-test    # optional: enables the Neo4j tests
```

The integration tests run both aligned loads (triples and document graphs) against a
throwaway database on port 7688 (data in memory), wiping it on every test; they are skipped
when it is down and refuse any other.

## Data

- `data/input/` — one file per Memoria Chilena tab, named for its article
  (`<title>.txt`, `<title>_Chronology.txt`); `sources.json` gives each article's URL. The
  pilot and development sets, collected by hand.
- `data/corpus/` — the whole site as collected by `corpus.py`: `text/` in the same format,
  `manifest.json` (URL and sizes per minisite), `links.json` (the editors' links).
- `data/samples/` — the evaluation sample, `eval-100.json`: how it was drawn (seed, what was
  excluded) and its article ids.
- `data/output/<run>/` — named runs, committed; `EXPERIMENTS.md` indexes them. Files written
  directly into `data/output/` are ad hoc and stay local. `legacy-v1/` is the first stage.
  The final runs are `corpus-final` and `corpus-final-triples`.
- `data/snapshots/` — graph snapshots, one per build (`EXPERIMENTS.md` describes each); the
  final graphs are `corpus-final-991.json.gz` and `corpus-final-triples-991.json.gz`. The
  `*-full.json.gz` ones, with vectors, are gitignored.
- `data/audit/` — labelling sheets per build, the entity judge's bench (`judge-same-name/`,
  506 pairs and the answers of every judge screened) and the informal check of the
  extraction models (`step1-accuracy/`).
- `data/figures/` — pictures of the whole graph, made by `overview_figure.py`.
