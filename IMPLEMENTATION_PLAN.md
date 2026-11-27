# Implementation plan: the document-graph extraction

Written 2026-11-16 against commit `957ea0b` plus the uncommitted move to open-weight models
(branch `dev`), and updated the same day after the first build on DeepInfra
(`build-deepinfra-01`; what it showed is in section 12 and in `EXPERIMENTS.md`) and after
steps 3 to 6 of section 14 were implemented (section 1.5). This is the single work document
for the next sessions. It merges two earlier
ones and checks both against the code:

- `CONTEXTO_EXTRACCION_V2.md` (Spanish, November 2026): the design of the new extraction,
  written without access to the repository. Its rules, examples and checks are translated
  here in full. It stays in the repository because its section 15 maps the design to the
  chapters of the report.
- `REVIEW_PLAN.md` (October 2026): the work list from a review of the triple pipeline. It has
  been deleted. What is still valid is here: the aligner corrections with their evidence
  (section 10) and a backlog (section 16).

Where this document and either of those differ, this one holds. Where this document and the
code differ about what exists, the code holds: field, property and module names proposed
here are suggestions unless section 1 says they exist.

**Since 2026-11-24 the next work is in `REVISION_PLAN.md`:** revise this process with the
gaps the whole-corpus build showed (open decisions 3, 4 and 5 of section 15 among them),
build a fair triple method next to it, and freeze both for the final runs. `ROADMAP.md`
covers what follows: the runs, the evaluation, the application, the report. This document
stays the reference for the design. Both are done: the process was frozen on 2026-11-25 (git
tag `process-final`) and the final graphs were built on 2026-11-27 (git tag `corpus-final`).

## 0. Ground rules

Read `CLAUDE.md` first. The rules that matter most here:

- **No paid model call without the author's go-ahead for that run.** Before asking, estimate
  the cost of the run in tokens and dollars. Every step in section 14 is marked
  **Tokens: none** or **Tokens: yes**. Everything else is verified offline: `python -m pytest`
  from `DEMO/` (305 tests pass, 5 Neo4j tests skipped when the test database is down), the
  saved runs, the snapshots, and Langfuse, which is free to read.
- **Models are open-weight only**, served by DeepInfra or a local server
  (`DEMO/README.md`, "Models"). OpenAI is not used. The saved gpt-5.4 runs remain as the
  historical baseline and are never re-run.
- **Nothing saved is modified or deleted**: the extractions in `data/output/`, the snapshots
  `build-01`, `build-02` and `build-local-01`, the audit sheets. A new alignment or
  extraction is a new named run.
- **The new structure is a new version of the output contract.** Everything that reads the
  current version keeps working, and `tests/test_data.py` keeps loading every saved run.
- **What fails a check is recorded as an anomaly.** It is never dropped or corrected silently.
- **Examples inside prompts never come from the pilot documents** (section 12), because the
  pilot is the evaluation set.
- Only results from a recorded, named run go into the report.
- Work on `dev`; commit only when asked; one small reviewed change per commit. Code,
  comments and commits in English; prompts and the report in Spanish.
- Never point a test or an experiment at the local graph on port 7687.
- The integration tests wipe the test database on port 7688. Do not run `pytest` while a
  build is loading into it, and prefer a container of its own for any build worth keeping
  (`build-deepinfra-01` lives in `memoria-neo4j-deepinfra01`, Bolt on 7690).

### In short

The current extraction asks the model for subject, predicate, object triples. The new one
asks for a **document graph** with two parts:

- an **entity inventory**: every entity of the document declared once, with a local id;
- a list of **statements** with a variable number of arguments. Each argument has a role and
  a value; the value is an inventory entity or a literal copied from the text.

Three roles are reserved (`sujeto`, `objeto`, `atributo`). Any other argument takes as its
role its **marker**: the preposition or particle the text introduces it with. The predicate
is stored as written and also **normalized**: infinitive, active voice.

Extraction takes two steps (inventory, then statements), and Python checks the result
mechanically against the text. In the graph each statement is a node with one edge per
entity that takes part in it. Alignment decides once per entity and document, and
canonicalization works on the normalized predicate.

The compact notation used in this document, in the report, and worth implementing as a
function (for logs, judge prompts, review sheets and tests):

```text
nombrar {sujeto: Arturo Alessandri Palma, objeto: Pedro Aguirre Cerda, atributo: Ministro del Interior}, 1924
titularse {sujeto: Pedro Aguirre Cerda, como: "profesor de castellano y filosofía", en: Universidad de Chile}, 1900
```

Literals are quoted; everything else is an entity.

## 1. What exists (checked against the repository)

### 1.1 Naming: avoid the version trap

| Name in the report and in `CONTEXTO_EXTRACCION_V2.md` | In the code |
|---|---|
| First version of the extraction (triples) | `SCHEMA_VERSION = 2` in `extraction/schema.py`; prompts `v1` and `v2` (`PROMPT_VERSION = "v2"`) |
| Second version of the extraction (document graph) | **Schema version 3** (`extraction/docgraph.py`) and **prompt `v3`** (`extraction/prompts_v3.py`), `--method document-graph`. Extraction only: nothing loads it into a graph yet (section 1.5) |
| `build-01` | gpt-5.4 extractions (prompt v2), first aligner, judge gpt-5.4 |
| `build-02` | The same extractions, aligner after a first round of fixes, judge gpt-5.4-mini |
| `build-local-01` | Nine files extracted, judged and embedded locally: qwen3.5 9b, bge-m3 |

In this document "v2" always means the triple contract and prompt that exist, and "v3" the
document graph.

### 1.2 Implemented

| Component | Where | Notes |
|---|---|---|
| Segmentation | `extraction/segment.py`: `split_sentences`, `split_blocks` return `Sentence(index, start, end, text)` | Sentences for narratives, blank-line blocks for chronologies. Offsets are exact spans of the input |
| Output contract v2 | `extraction/schema.py` | Three layers: model answer (`LLMTriple`, `UnitResult`, `MultiUnitExtraction`), computed provenance (`Provenance`, `ContextRef`), stored (`RawTriple`, `ExtractionRun`, `SourceMeta`, `DocumentExtraction`). `build_raw_triple` is the single entry point that normalizes and records anomalies |
| Text comparison helpers | `schema.py`: `_flat`, `_contains`, `appears_in` | Whitespace, case and typography folded; whole-word match. Reuse for the v3 checks |
| Time | `schema.py`: `TemporalInfo` (value, kind, explicit, raw_mention), `normalize_temporal`, `temporal_interval` | Kept as is in v3 |
| Prompts v2 | `extraction/prompts.py`, composed as GOAL + ENTRADA + RULES + CONTEXTO | Spanish. Examples are not from the test articles |
| Three methods | `extract.py` (unit-context), `sequential.py` (sequential-state), `whole.py` (whole-article, optional gleanings) | All write `DocumentExtraction`. `whole.py` is the base for the v3 method: numbered units, one answer per unit, out-of-range and repeated answers counted |
| One guarded call | `extraction/calls.py`: `structured_call` | A truncated, refused, invalid or failed call becomes a `UnitFailure`, never an exception |
| Model endpoint | `extraction/models.py`, `DEMO/models.json` | DeepInfra by default, a local server with `LLM_BASE_URL`. Per-model request parameters; `max_tokens` defaults to 8192 |
| Tracing | `extraction/tracing.py` | Langfuse, optional. One trace per document, one generation per call |
| CLIs | `run.py` (extract), `load.py` (load, `--align`), `snapshot.py`, `audit_alignment.py` | `run.py` takes one input file and writes `<stem>.json` |
| Naive load | `graph/loader.py`: `load_document` | Exact-string keys; baseline |
| Aligned load | `graph/loader.py`: `load_document_aligned`; `graph/aligner.py`: `EntityAligner`, `PredicateAligner` | LangGraph flow retrieve, judge, commit. Exact lookup on (normalized name, type), top 5 by cosine, floor 0.50 for entities and 0.55 for predicates, a judge above the floor. Predicate judge answers same, inverse or none. `redefine` relabels changed predicates at the end of a load |
| Decision record | Statement properties `subject_route`, `object_route`, `predicate_route` and scores; reasons in Langfuse; `audit_alignment.py` exports a sheet | |
| Graph model | `graph/model.py` | `(Statement)-[:SUBJECT]->(Entity)`, `-[:OBJECT]->`, `-[:HAS_PREDICATE]->(Predicate)`, `-[:FROM]->(Source)`. `Source` is already one node per minisite (`article_id`) |
| Saved data | `data/output/<run>/` indexed in `EXPERIMENTS.md`; `data/snapshots/`; `data/audit/` | |
| Inputs | `data/input/`: 11 files, five minisites with narrative and chronology plus *El boxeo en Chile* (narrative only), and a synthetic sample | The corpus has not been collected |

### 1.3 Where `CONTEXTO_EXTRACCION_V2.md` is wrong about the repository

- **gpt-5.4 as the pilot's extraction model, and gpt-5.4 judges in the build table.** Cannot
  be run. Section 12 replaces that comparison.
- **`text-embedding-3-small`.** Gone. Embeddings are `BAAI/bge-m3` (1024 dimensions). The
  floors 0.50 and 0.55 were chosen with the old model and have to be recalibrated.
- **`MENTIONED_IN`.** The edge does not exist in the code.
- **Entity types** are `PERSON`, `ORG`, `PLACE`, `EVENT`, `WORK`, `ROLE`, `OTHER`, not
  Spanish words.
- **"The API's cache".** OpenAI discounted a repeated prompt prefix. Do not assume DeepInfra
  does for the chosen model; check its price list and measure.
- **Four aligner corrections "described as done in the report".** Only the guard on failed
  judge calls is implemented (10.4); the other three are not (section 10).
- **991 minisites.** Reconciled: the listing by format has 991 (`corpus.py`); the README's 1,423 is gone.

### 1.4 Not implemented

As of 2026-11-18 (sections 1.5): any measurement of correctness by hand, the query interface,
the role descriptions.

### 1.5 The document-graph extraction, as built (2026-11-16)

Steps 3 to 6 of section 14 are done, and the extraction side of step 1. Where the names
below differ from sections 4, 7 and 8, the code holds.

| Component | Where | Notes |
|---|---|---|
| Contract v3 | `extraction/docgraph.py` | Model answer: `EntityEntry`, `Argument`, `Statement`, `UnitStatements`, `InventoryResponse`, `StatementsResponse`. Stored: `InventoryEntry`, `StoredStatement`, `DocumentGraph` with `MinisiteSource` (one `PartSource` per text), `GraphRun` (`calls`: tokens per call and step), `units` and `Coverage`. `UnitProvenance` is the `Provenance` of version 2 plus `part` |
| Checks | `docgraph.py`: `Inventory` (`add`, `add_new`, `close`), `check_statement`, `build_statement` | Every anomaly of section 8, written `<name>: <detail>`. Time anomalies are those of version 2, prefixed `time:` |
| Compact notation | `docgraph.py`: `compact(statement, names, group=False)` | |
| Reader | `extraction/reader.py`: `read_extraction`, `parse_extraction` | Dispatches on `run.schema_version`. Used by `tests/test_data.py` and `load.py` |
| Prompt v3 | `extraction/prompts_v3.py` | Two system prompts sharing the entity definition and one invented example minisite. The rules of section 5 are there without their illustrations, which come from the pilot; a test checks no pilot name or sentence is in the prompts |
| Method | `extraction/two_step.py`: `extract_document_graph`, `segment_document`, `build_ranges` | Inventory call, then one statements call per range; retry rounds for unanswered units, in ranges half the size each round; gleaning passes |
| CLI | `run.py --method document-graph` | Takes the narrative and reads `<stem>_Chronology.txt` next to it (`--chronology`, `--no-chronology`). `--range-chars`, `--retries`, `--gleanings`. `--force` is now required to overwrite an output, for every method |
| Tests | `tests/test_docgraph.py`, `tests/test_two_step.py` | The reference cases of section 6 written by hand, one violation per anomaly, and the method against `FakeClient` |
| First outputs | `data/output/dev-v3-smoke/`, `data/output/dev-v3-01/` | The untuned prompt on the synthetic sample and Carlos Ibáñez del Campo; then both development minisites with the adjusted prompt. Findings in `EXPERIMENTS.md` |
| Metrics tool, extraction side | `metrics.py`, `tests/test_metrics.py` | One column per run, the same indicators for both contract versions. Reproduces the baseline of section 3 from `build-01` exactly, except "names that contain another name": the tool counts any containment as whole words and gets 135, not the 59 of the throwaway script, whose rule could not be recovered. Given a snapshot (`.json.gz`) it prints the graph indicators for either graph model, with the exact-name joins across minisites of decision 4. Not built: `--compare` and the most similar unmerged pairs |
| Graph loader | `graph/doc_loader.py`, `graph/doc_aligner.py`, `load.py` | Section 9 except 9.4: `ARG` edges, literals on the statement, `MENTIONED_IN` per entry with its decision, one alignment per inventory entry, vetoes, numbered judges, predicates matched through member embeddings with signatures, the mixed-graph guard, the snapshot fix. `ALIGN_PROMPT_VERSION = "v3"` goes into the load trace |
| Aligner corrections for triples | `graph/doc_aligner.py`: `MentionAligner`, `RawPredicateAligner`; `load.py --aligner corrected` (default) | Section 10.2 to 10.5 by reusing the document-graph aligners, one decision per mention. 10.6 is covered only as far as the judge is shown the subject and object types; no signature filter. `--aligner first` reproduces the earlier builds |

Choices made while implementing, beyond what sections 4 to 8 say:

- **`units` comes before `new_entities` in the step-2 answer.** The answer is written in
  order, so the model cites a missing entity with a provisional id (`n1`) while writing a
  statement and declares it afterwards. Python gives it the next `e<n>` and rewrites that
  call's arguments. Later calls are shown the added entities after the shared prefix, so the
  cached prefix does not change.
- **Answers are validated item by item.** The model is constrained by the strict schema, but
  the answer is parsed with a lenient class (`StatementsAnswer`, `InventoryAnswer`) and each
  unit or entry is validated on its own; an invalid one becomes a `UnitFailure` with error
  `invalid_output` and the unit is asked again. `UnitFailure` gained an optional `step`.
- **An answer about a unit the call was not asked about is not kept**, also when the unit
  exists; it counts as `unit_out_of_range`. Its own call answers it.
- **Coverage problems are stored on the document** (`coverage`), not on statements. It also
  lists the units whose `has_statements` disagrees with their list (`flag_mismatch`); the
  statements are kept.
- **Two checks were added to section 8**: `marker_not_normalized` (a role with capitals, or
  written as the contraction `al` or `del`, rule R3), and `duplicate_id` also covers an
  empty id. A duplicated id is stored under the next free id, with the anomaly.
- **`entity_not_in_document` counts the name as a form**: it fires when neither the name nor
  any form is written in the document.
- **A fact the text gives without a verb or a marker**, as in "(Quillota, 1871 - Santiago,
  1934)", is written with a short infinitive, `predicate_text` null and role `atributo` for
  the place: no marker is invented. The prompt says so.
- **Gleaning drops a statement identical to one the unit already has** (same normalized
  predicate, roles and values) and counts it in `run.params.gleaning_repeats_dropped`, the
  backlog item of 16.1.
- **`_flat` now normalizes to NFC**, which section 8 assumed it did.
- **Case 10 of section 6 is not a sentence of the article.** *El boxeo en Chile* writes the
  nickname as an apposition («Antonio Fernández, "Fernandito"»); the test uses the fragment
  as section 6 words it.

- **The inventory is asked for by stretches** (`--inventory-chars`, 8,000 by default), each
  call with the whole document and the inventory so far. One answer cannot hold the
  inventory of a long minisite: Gabriela Mistral's did not fit 16,384 output tokens. An
  entity a later stretch declares again is folded into its entry, which gains the new forms
  (`run.params.inventory_redeclared` counts them).
- **A miscopied answer is treated as a failed one while a retry is left.** The model
  sometimes misspells everything it copies from some point of an answer on, in one or two
  calls of most runs and regardless of the sampling parameters. An inventory call with at
  least 3 names, and 10% of its names, not written in the document, and a unit whose
  statements fail `literal_not_in_unit` or `predicate_text_not_in_unit`, are recorded as
  failures with error `miscopied` and asked again; the last attempt is kept as it comes.
  This answers section 12's question about misspelled inventory entries on the extraction
  side.
- **`models.json` sets `temperature: 0` and `max_tokens: 16384` for the extraction model.**
  `build-deepinfra-01` was extracted with the endpoint's default sampling, so the v2 side of
  the comparison (build C) has to be extracted again with these parameters.
- **A negated fact keeps "no" in its normalized predicate** (`no aceptar`), and the
  infinitive check allows it. Decision 8 defaulted to what prompt v2 does, which is nothing:
  the first Mistral output turned «cargo que ella no acepta» into `aceptar`.
- **A fact in which no entity takes part is not extracted**, by the prompt. Decision 9 still
  holds for those that slip through: recorded as `no_entity_argument` and not loaded.
- **`StoredStatement.literal_entities`** lists the inventory entities named inside a literal
  of the statement: an indicator of row 4 of 5.5 not being applied.
- **`CallRecord.cost`** keeps the cost DeepInfra reports per call. Cached input is billed at
  about 3% of the input price, so the cost of a minisite is almost all output.

**Steps 7 to 9 (2026-11-17).** The pilot was extracted both ways and loaded into two
graphs, each in a container of its own (`pilot-v3-01` is build D, `pilot-v2-01` with the
corrected aligner is build C). Numbers and the acceptance criteria one by one are in
`EXPERIMENTS.md`. In short: the structure holds on the chosen model (no connective-only
predicate, 1 predicate ending in a marker against 182, 78 statements with three or more
participants, names that contain another name from 64 to 5), at the same cost in output.
Not met: covered units drop from 141 to 137, reference cases 3b and 5 are not obtained, and
the model keeps an office or a degree as a literal where the design wants an entity or a
longer predicate (decision 1). Builds A and B were skipped, as section 12 allows. The floors
(0.50 and 0.55) were not recalibrated: in build D every one of the 40 entity judgments (of 44) with
a best candidate under 0.80 answered "new", and the two matches scored 0.84 and 0.97, so a higher entity floor would save most judge
calls; the evidence is in the `MENTIONED_IN` scores of the snapshot.

Not done: role descriptions (9.4, step 10), the hand reviews of section 13 (markers, entity
and literal sample, the 15 multi-participant units), the prompt variant of decision 1, the
threshold recalibration, and the report (step 11).

**Toward the corpus (2026-11-18). Tokens: none.**

| Component | Where | Notes |
|---|---|---|
| Corpus collection | `corpus.py` (`fetch`, `parse`, `stats`), `tests/test_corpus.py` | The site's listing by format (991 minisites) and one page per minisite, 2 s apart as robots.txt asks; raw pages cached in `data/corpus/html/` (gitignored). Texts in the format of `data/input/` under `data/corpus/text/`, with `manifest.json`. Reproduces the hand-collected Pedro Aguirre Cerda, Carlos Ibáñez del Campo and *El boxeo* narratives byte for byte once the opening epigraph is set apart (kept in the manifest). The site edits its texts: Ibáñez's chronology lost an entry since the pilot was collected, so `data/input/` stays as it is and `tests/test_data.py` picks a run's input by its recorded `text_sha1` |
| Editors' links | `data/corpus/links.json`, `eval_links.py`, `tests/test_eval_links.py` | Each link with its span, target page and kind (`ut` minisite, `ui` article, `od` digitized object). `eval_links.py` follows each link to the inventory entry over its span and to its graph entity, and scores alignment: pairs of mentions in different minisites linked to the same page that reached one entity, and entities reached from different pages. A reference for 16.2 that needs no labelling |
| Batch extraction | `batch.py`, `tests/test_batch.py` | Minisites of the manifest into one run folder; resumable; `--budget` required and checked before each minisite starts; concurrent workers; stops after three minisites in a row fail entirely; `batch.jsonl` journal; `--dry-run`, `--status`; `--sample`, `--ids`, and `--around ... --size N` for a set grown along the editors' links |
| Load at corpus scale | `load.py` | A run folder as input. A document graph already loaded is skipped (re-loading it would re-align it and overwrite its `MENTIONED_IN` decisions), so an interrupted load resumes. `--entity-floor`, `--predicate-floor`, recorded in each load trace |

The thresholds, from the pilot snapshots (judge outcome by similarity of the best candidate,
bge-m3): entities under 0.70, 2 matches in 89 judgments in build C and none in 39 in build D;
predicates under 0.60, no match in 30. Proposed for a corpus build: `--entity-floor 0.70
--predicate-floor 0.60`, which in build D would have cut entity judgments from 44 to 5.

Measured on the whole corpus (991 minisites, 5.6 million characters): segmentation holds (31
of 18,423 narrative sentences over 700 characters, 1 missed boundary before a year); BCE
dates in 7 minisites and a three-digit year in 1, so 16.3's temporal gap is marginal; inline
bibliographic citations, «(Apellido, Nombre. *Título*…)», in 137 minisites (14%), about 5% of
their text, which may yield entries for authors and titles of secondary sources. Opening
epigraphs (209) and the site's notes about a minisite (42) are kept out of the texts.

**The first corpus build (2026-11-18), `corpus-v3-01`.** 60 minisites grown along the editors'
links from the pilot and development sets, extracted with `batch.py` (USD 0.29, 15 minutes)
and loaded with floors 0.70 and 0.60 (USD 0.13, 61 minutes sequential); results in
`EXPERIMENTS.md`. What it established and changed:

- Cost of the whole corpus: extraction USD 0.77 per million characters, about USD 4.3; the
  sample's alignment cost USD 0.002 per minisite, likely more as the graph grows.
- Against the editors' links, 89% of pairs of mentions in different minisites linked to one
  page land on one entity (80% of such pages whole). This is the alignment figure for the
  report; the hand-labelled sheets give the statement precision.
- A quarter of the statements name no entity and are not loaded (thematic minisites).
- Decision 4 is now concrete: 247 entities joined minisites by an identical name, among
  them generic ones («Golpe de Estado», «Junta Militar»). Sending exact matches whose
  descriptions disagree to the judge is the default remedy still to evaluate.
- Fixed because of it: an inventory retry that comes back worse no longer replaces the
  first answer (`two_step.py`); a load resumes by a document's statements and keeps the
  first decision on `MENTIONED_IN`; predicates left without a redefinition are picked up
  by the next load; `load.py --judge-workers` sends a document's judge calls ahead with the
  decisions of a sequential load (alignment was a minute per document, about 16 hours for
  the corpus).

**The same build extended to 400 minisites (2026-11-18).** USD 1.57 of extraction and about
0.6 of alignment; 21,404 statements, 8,047 entities (2,018 in more than one minisite), 1,535
canonical predicates. Against the editors' links, 90% of the pairs and 79% of the pages,
as with 60. The inventory fix kept 6 inventories the old code would have lost; the load
survived a network outage by resuming, and gained retries per document, request timeouts
and its usage printed however it stops. Details in `EXPERIMENTS.md`.

**The whole corpus (2026-11-19).** Done on the same database: all 991 minisites extracted
(USD 4.25) and aligned (about USD 1.6), 47,199 statements, 18,216 entities (4,369 in more
than one minisite), 2,406 canonical predicates, 68,811 nodes and 212,649 relationships;
snapshot `corpus-v3-01-991.json.gz` (the full one, with vectors, stays local). Against the
editors' links, 77% of the pages linked from several minisites are whole (85% of the pairs,
a figure half of whose misses come from one hub). On the way: a busy model (429) now
requeues and cools down; requests time out (300 s, judges 45 s, embeddings 30 s); the
document-graph labels record their coverage. The build is kept as it is (git tag
`corpus-v3-01`): no correction pass is applied to it. Decision 4's remedy (the judge for
identical names) moves into the revised process instead, with the other gaps the build
showed (`REVISION_PLAN.md`). The hand labelling of `data/audit/` gives way to labelling in
the application (`ROADMAP.md`). The graph is on Aura since 2026-11-19 (the instance had been
paused, not deleted, and replaced build-02 there). The commands that built it, for a
rebuild or a new run:

    python batch.py --run corpus-v3-01 --around 3647 3430 3486 100580 3429 3323 --size 991 \
        --budget <run total> --workers 8 --model deepseek-ai/DeepSeek-V4.1-Flash-1017
    python batch.py --run corpus-v3-01 --budget <run total> --workers 8 --model ...   # 8 unlinked
    load.py --align --judge-model deepseek-ai/DeepSeek-V4.1-Flash-1017 --entity-floor 0.70 \
        --predicate-floor 0.60 --judge-workers 8 --session corpus-v3-01-load data/output/corpus-v3-01

Estimated USD 2.4 of extraction and 0.9 to 1.2 of alignment for the remaining 591. Before
it, decision 4 deserves its remedy: identical names join different things («Revista de
Santiago», three journals).

## 2. Vocabulary

| Term | Meaning |
|---|---|
| Fact | Something that happened or holds in the world according to the text |
| Statement | What one sentence says about a fact. It is what is extracted |
| Event | A fact with its own identity, which texts name (el terremoto de Chillán). It is an entity |
| Minisite | Memoria Chilena's unit of content |
| Document | The text handed to extraction as a whole. In v3 it is a minisite: narrative and chronology together. In v2 they were separate, which is why the pilot counts seven documents for four minisites |
| Unit | A sentence of a narrative or an entry of a chronology |
| Predicate | The expression the text uses for the relation, copied as written |
| Normalized predicate | The core of that expression in the infinitive and active voice, without a marker |
| Canonical predicate | A group of predicates the graph treats as equivalent, with a label and a definition |
| Inventory | The list of entities of a document, each declared once |
| Argument | A participant of a statement, with its role and its value |
| Marker | The preposition or particle the text introduces an argument with |
| Literal | A fragment of the text that takes part in the fact without being an entity |

## 3. Why the structure changes

The analysis of `build-01` and `build-02` shows the triple rests on three assumptions the
texts break.

1. **A fact has at most two participants.** With more, the model splits the fact into
   several triples, pushes a participant into the predicate or into an entity name, or drops
   it.
2. **Every participant is an entity.** Descriptions, quantities and quotations end up as
   nodes no other statement reuses, and in alignment they are candidates for wrong merges.
3. **Entity identity can be resolved later, mention by mention.** Alignment ends up
   reconciling each minisite with itself, with less context than the extractor had.

Baseline indicators. They were computed with throwaway scripts; their precise definitions
are in `borrador_memoria/NOTAS_REVISION.md`, section 2. The metrics tool (section 14, step
1) has to reproduce them. The last column is a hypothesis, not a result.

| Indicator of the triple extraction | Value | Expected from v3 |
|---|---|---|
| Documents, units with at least one triple, triples | 7, 143, 363 | Fewer statements than triples, no loss of covered units |
| Triples whose predicate is only a connective | 12 | None |
| Predicates ending in a preposition | 237 of 363 (65%) | None in the normalized predicate |
| Predicates ending in one of six markers (en, de, a, por, con, como) | 230 of 363 | Those markers become roles |
| Mentions typed OTHER in narratives | 106 of 517 (21%) | Sharp drop: they become literals |
| Mentions typed OTHER in chronologies | 6 of 177 (3%) | Similar |
| Distinct entity names | 303 | Fewer |
| Names that contain another entity's name | 59 | Sharp drop |
| Judge decisions comparing two names of one minisite (`build-02`) | at least 119 of 203 (59%) | None, by construction |
| Merges joining two names of one minisite (`build-02`) | 62 of 89 | None, by construction |
| Catalogued wrong merges (`build-02`) | 21, at least 16 with a nominalization, an aspect or a description | Fewer |
| Canonical predicates | 178 in `build-01`, 153 in `build-02` | Fewer |
| Canonical predicates used once (`build-02`) | 82 of 153 | Smaller share |
| Statements with the same entity as subject and object | 3 in `build-01`, 14 in `build-02` (12 by merging) | None by merging |
| Output characters per source character | 7.6 | Less |
| Structure anomalies with gpt-5.4 | 16 in 363 triples | Not directly comparable: the checks change |
| Alignment cost | USD 0.84 in `build-01`, 0.31 in `build-02` | Fewer judge calls |

One discrepancy is unreconciled: 303 distinct names by the analysis, 305 by the build table
(248 + 57 and 216 + 89).

Reference numbers for `build-02`, for the graph side of the metrics tool: 216 entities, 153
predicates, 363 statements, 4 sources, 1,420 relationships; 49 entities typed OTHER; 56
multi-member predicates; 31 distinct type-crossing merges (by manual reading about 22 wrong,
5 debatable, 4 fine). Routes, subject: exact 283, judge:match 29, judge:new 27,
new:below-threshold 23. Object: exact 106, judge:new 87, new:below-threshold 78, judge:match
60, none 32. Predicate: new:below-threshold 121, judge:match 106, exact 104, judge:new 18,
judge:inverse 12, judge:invalid-key 1, new:empty-graph 1.

## 4. Target structure (schema version 3)

The models below are the design. Adapt names to the code, and keep from the v2 contract the
provenance layer, the run metadata, `TemporalInfo` with `normalize_temporal`, the
confidence and the notes.

```python
RESERVED_ROLES = {"sujeto", "objeto", "atributo"}


class EntityEntry(BaseModel):
    id: str                             # local to the document: "e1", "e2", ...
    name: str                           # the fullest form written in the document
    type: EntityType                    # the existing enumeration
    forms: list[str]                    # expressions the document names it with, copied
    description: Optional[str] = None   # a hint for alignment, not asserted knowledge
    time: Optional[TemporalInfo] = None # only for named events and periods


class Argument(BaseModel):
    role: str                           # "sujeto", "objeto", "atributo" or a marker
    entity: Optional[str] = None        # inventory id
    literal: Optional[str] = None       # fragment copied from the unit
    # exactly one of the two has a value (checked in Python, not by the schema)


class Statement(BaseModel):
    predicate_text: Optional[str]       # as written in the unit
    predicate: str                      # normalized predicate
    args: list[Argument]
    time: TemporalInfo                  # as in v2
    confidence: float                   # as in v2
    notes: Optional[str] = None


class UnitResult(BaseModel):
    unit: int
    has_statements: bool
    statements: list[Statement]


class InventoryResponse(BaseModel):     # answer of step 1
    entities: list[EntityEntry]


class StatementsResponse(BaseModel):    # answer of step 2
    new_entities: list[EntityEntry]     # entities the inventory missed
    units: list[UnitResult]
```

Three choices of shape matter for cheaper models, which follow complex structures worse:

- The structure is flat. A statement never contains another.
- An argument has two optional fields (`entity`, `literal`) instead of a discriminated union.
- Several values with one role are several arguments with that role. There are no lists
  inside an argument. Argument order follows the text and carries no meaning.

Roles stay in Spanish (`sujeto`, `objeto`, `atributo`): they share a field with markers,
which are Spanish words copied from the text.

### 4.1 How it fits the code

Suggested, to be confirmed while implementing:

- A new module (for example `extraction/docgraph.py`) for the v3 models, the checks of
  section 8 and the compact-notation function. `schema.py` stays the v2 contract.
- The stored file is a new top-level model with `run.schema_version = 3`. It holds the
  source metadata, the run, the units, the inventory (entries with their anomalies) and the
  statements (each with `Provenance`, `pass_index` and anomalies), plus the calls of both
  steps in the run metadata.
- One reader that dispatches on `run.schema_version`, so `load.py`, the metrics tool and
  `tests/test_data.py` open any saved file. `test_data.py` currently parses every file under
  `data/output/*/` as `DocumentExtraction`; it must go through the reader before a v3 run is
  saved in a named folder.
- **One document is one minisite.** `run.py` takes one file today. For the new method it
  takes the narrative and finds or is given the chronology; the output is one JSON per
  minisite. Units of both parts are numbered consecutively; each keeps its part and its
  offsets inside its own text, so provenance is computed as today. `SourceMeta` describes
  one text (`n_chars`, `text_sha1`); v3 needs those per part.
- A new `--method document-graph` in `run.py`, built on `whole.py`: its numbered rendering,
  its accounting of answered, repeated and out-of-range units, its gleaning pass, its trace
  shape. The unit-context and sequential-state methods stay as part of v2 and are not
  adapted.
- Every call goes through `structured_call`.

### 4.2 Example

Three fragments of the Pedro Aguirre Cerda minisite. Unit numbers are illustrative and the
output is written by hand; it is not a model's answer.

- Unit 4, narrative: «logró titularse como profesor de castellano y filosofía en la
  Universidad de Chile en 1900 y de abogado de la misma casa de estudios, cuatro años más
  tarde»
- Unit 20, narrative: «la revista Topaze lo convirtió en 'Don Tinto'»
- Unit 31, chronology: «1924. Es nombrado ministro del Interior por el Presidente Arturo
  Alessandri Palma»

```json
{
  "entities": [
    {"id": "e1", "name": "Pedro Aguirre Cerda", "type": "PERSON",
     "forms": ["Pedro Aguirre Cerda"]},
    {"id": "e2", "name": "Universidad de Chile", "type": "ORG",
     "forms": ["Universidad de Chile", "la misma casa de estudios"]},
    {"id": "e3", "name": "revista Topaze", "type": "WORK",
     "forms": ["la revista Topaze"]},
    {"id": "e4", "name": "Arturo Alessandri Palma", "type": "PERSON",
     "forms": ["Arturo Alessandri Palma"]},
    {"id": "e5", "name": "Ministro del Interior", "type": "ROLE",
     "forms": ["ministro del Interior"]}
  ],
  "units": [
    {"unit": 4, "has_statements": true, "statements": [
      {"predicate_text": "logró titularse", "predicate": "titularse",
       "args": [
         {"role": "sujeto", "entity": "e1"},
         {"role": "como", "literal": "profesor de castellano y filosofía"},
         {"role": "en", "entity": "e2"}],
       "time": {"value": "1900", "raw_mention": "en 1900"}},
      {"predicate_text": "logró titularse", "predicate": "titularse",
       "args": [
         {"role": "sujeto", "entity": "e1"},
         {"role": "de", "literal": "abogado"},
         {"role": "de", "entity": "e2"}],
       "time": {"value": "1904", "raw_mention": "cuatro años más tarde"}}
    ]},
    {"unit": 20, "has_statements": true, "statements": [
      {"predicate_text": "convirtió", "predicate": "convertir",
       "args": [
         {"role": "sujeto", "entity": "e3"},
         {"role": "objeto", "entity": "e1"},
         {"role": "en", "literal": "Don Tinto"}],
       "time": {"value": "1938/1941", "raw_mention": null}}
    ]},
    {"unit": 31, "has_statements": true, "statements": [
      {"predicate_text": "Es nombrado", "predicate": "nombrar",
       "args": [
         {"role": "sujeto", "entity": "e4"},
         {"role": "objeto", "entity": "e1"},
         {"role": "atributo", "entity": "e5"}],
       "time": {"value": "1924", "raw_mention": "1924"}}
    ]}
  ]
}
```

The time field is abridged (the real one has `kind` and `explicit`); confidence and notes
are omitted.

What the example shows: the elided subject of unit 4 and the pronoun of unit 20 resolve to
`e1`. The passive of unit 31 is written in the active voice and its agent becomes the
subject. The degree appears once with `como` and once with `de`, and `de` also introduces
the university, because the marker is copied and not interpreted. The nickname and the
degrees are literals, not entities.

## 5. Extraction rules

These are the basis of prompt v3 and are written to move into it almost unchanged (in
Spanish). Prompt v2 already settles how time is handled and what is worth extracting; that
is kept.

### 5.1 Inventory

- **I1.** An entry is something another text could name. A practical test: could it be the
  title of an article? People, organizations, places, works, offices with a proper name, and
  named events and periods qualify.
- **I2.** Dates, quantities, evaluations, descriptions and the nominalization of a fact
  without a proper name do not. «El terremoto de Chillán» is a named event. «La fundación
  del partido» is not.
- **I3.** Each entity is declared once. The expressions the document names it with go in
  `forms`, copied as written.
- **I4.** `name` is the fullest form of the name that is written in the document. What the
  model knows about the entity from outside the text goes in `description`, not in the name.
- **I5.** `type` uses the existing enumeration.
- **I6.** An aspect, part or period of another entity is its own entry only if it passes the
  test of I1. «Gobierno de Pedro Aguirre Cerda» can be an entry: it is a named period.
  «Figura de Pedro Aguirre Cerda» cannot.
- **I7.** When in doubt, it stays out. What is left out of the inventory can still appear as
  a literal.

### 5.2 Statements

- **A1.** One statement per fact the unit establishes. A unit can state several facts or
  none.
- **A2.** Coordinated participants that share everything else go in one statement, with the
  role repeated. If the text gives them different dates or different other participants,
  they go in separate statements.
- **A3.** What the text presents only as proposed, promoted, attempted or promised is not
  asserted as done. The verb or noun that says so stays in the predicate.
- **A4.** Evaluations, metaphors and rhetoric are not extracted, as in v2.
- **A5.** Each statement cites one unit: the one that contains the predicate. The rest of
  the document serves to resolve references, and what is resolved that way is noted in
  `notes`.

### 5.3 Predicate

- **P1.** `predicate_text` copies the verbal expression as written in the unit. It is empty
  if the unit has no verb, as in some chronology entries.
- **P2.** `predicate` is the normalized predicate: infinitive, active voice, lowercase,
  without the marker that introduces an argument.
- **P3.** A passive is written as its active. «Es nombrado» and «fue nombrado por» are
  `nombrar`. The same holds for the passive with «se»: «se creó la corporación» is `crear`.
- **P4.** The «se» of a pronominal verb is kept: `titularse`, `casarse`, `trasladarse`.
- **P5.** The form is normalized, not the vocabulary. No word is replaced by a synonym.
  Grouping synonyms is canonicalization's job.
- **P6.** An auxiliary that does not change what is asserted is dropped: «logró titularse» is
  `titularse`. A verb that does change it is kept: `intentar`, `prometer`, `proponer`,
  `promover`.
- **P7.** When row 4 of the table in 5.5 applies, the noun moves into the normalized
  predicate with whatever joins it to the verb: `rivalizar por el liderazgo`, `promover el
  otorgamiento`, `ser profesor`.

### 5.4 Roles

`sujeto` and `objeto` are decided on the active-voice reading of the fact.

| Situation | Role |
|---|---|
| Whoever performs the fact. If nobody does, whoever it is predicated of | `sujeto` |
| What the fact falls on directly | `objeto` |
| An argument the text introduces with a preposition or particle | That marker, copied from the unit |
| An argument without a marker that is neither subject nor object | `atributo` |

- **R1.** The agent of a passive is the `sujeto`, and its «por» is not copied. A passive
  without an agent has no subject.
- **R2.** The «a» that accompanies a personal direct object is not a marker. In «nombró a
  Pedro Aguirre Cerda ministro», the person is the `objeto`. The «a» of a recipient is a
  marker: «otorgó el premio a Gabriela Mistral».
- **R3.** The marker is lowercase, with contractions undone: «al» is `a`, «del» is `de`. A
  compound marker is copied whole: `junto a`, `a través de`, `en contra de`.
- **R4.** A role can repeat inside a statement: with coordinated values, and when one marker
  introduces different things, as in «de abogado de la misma casa de estudios».
- **R5.** The marker is not interpreted. It is not translated into place, cause or
  instrument.
- **R6.** A marker elided by coordination is repeated. In «embajador en Francia y Portugal»
  both countries take `en`.

The reason for the marker: the model copies it instead of choosing from an inventory. It
always has a valid move, and what it writes can be checked against the text. A closed list
of semantic roles would repeat the defect of prompt v1, which left the model with no legal
answer when no option fit.

### 5.5 Values

To decide how each expression that takes part in a fact is written, go through these
questions in order.

| Order | Question | Result |
|---|---|---|
| 1 | Is it a time expression? | It goes to the time field and is not an argument. Exception: named events and periods of the inventory |
| 2 | Is it an inventory entity? | Argument with the entity's id |
| 3 | Is it a subordinate clause with what someone said, proposed or decided? | Literal, without the conjunction |
| 4 | Is it a noun phrase that is not an entity but contains one? | The head noun moves into the normalized predicate and each complement becomes an argument with its own marker |
| 5 | None of the above | Literal, copied from the unit |

- **V1.** A literal is a continuous fragment copied from the cited unit, without quotes.
- **V2.** When in doubt between entity and literal, prefer the literal. A literal that
  should have been an entity loses one link. A description turned into a node is a permanent
  candidate for wrong merges.
- **V3.** A literal never becomes a node and is never aligned.
- **V4.** Row 4 applies the same after a copula. «Fue profesor en el Instituto Nacional» is
  `ser profesor {sujeto: …, en: Instituto Nacional}`. If the expression after the verb
  contains no entity, it is a literal with role `atributo`.
- **V5.** An office is an entity when the text names it by its denomination and the
  expression contains no other inventory entity: «ministro del Interior». When it contains
  one, as in «embajador en Francia», row 4 applies. When it is a generic occupation, as in
  «abogado» or «profesor de castellano», it is a literal. This boundary is the most delicate
  decision of the design (section 15, decision 1).

### 5.6 Time

- **T1.** Time is handled as in prompt v2: each statement has its normalized value, its
  kind, the original expression and whether it is explicit or inferred.
- **T2.** Time is a property of the statement. A date is never an argument or an entity.
- **T3.** A named event or period is an entity and can carry its own interval in the
  inventory.

## 6. Reference cases

They come from the pilot documents. They are tests for the schema, the checks and the
compact-notation function, and a checklist for reading the first real outputs. They must
not appear inside prompts. PAC is Pedro Aguirre Cerda; GGV is Gabriel González Videla.

| # | Fragment | Expected | Rules |
|---|---|---|---|
| 1 | «1924. Es nombrado ministro del Interior por el Presidente Arturo Alessandri Palma» | `nombrar {sujeto: Arturo Alessandri Palma, objeto: PAC, atributo: Ministro del Interior}`, 1924 | P3, R1, V5 |
| 2 | The 1918 entry of the same chronology, same construction | `nombrar {sujeto: Juan Luis Sanfuentes, objeto: PAC, atributo: Ministro de Justicia e Instrucción Pública}`, 1918 | As case 1. Both must agree in predicate and roles |
| 3 | «logró titularse como profesor de castellano y filosofía en la Universidad de Chile en 1900 y de abogado de la misma casa de estudios, cuatro años más tarde» | `titularse {sujeto: PAC, como: "profesor de castellano y filosofía", en: Universidad de Chile}`, 1900, and `titularse {sujeto: PAC, de: "abogado", de: Universidad de Chile}`, 1904 | A2, P6, R4, V5 |
| 4 | «la revista Topaze lo convirtió en 'Don Tinto'» | `convertir {sujeto: revista Topaze, objeto: PAC, en: "Don Tinto"}`, 1938/1941 | V1 |
| 5 | «En 1939 promovió el otorgamiento del Premio Nobel de Literatura a Gabriela Mistral» | `promover el otorgamiento {sujeto: PAC, de: Premio Nobel de Literatura, a: Gabriela Mistral}`, 1939 | A3, P7, row 4 |
| 6 | «haber propuesto en su libro El Problema Agrario (1929) que el Estado debía redistribuir las tierras improductivas» | `proponer {sujeto: PAC, objeto: "el Estado debía redistribuir las tierras improductivas", en: El Problema Agrario}`, 1929 | A3, row 3 |
| 7 | «fue profesor de Educación Cívica, Castellano y Filosofía en la Escuela de Suboficiales del Ejército, en el Liceo Barros Borgoño y en el Instituto Nacional» | `ser profesor` with `sujeto: PAC`, three `de` arguments with literals and three `en` arguments with entities, 1904/1906 | A2, V4 |
| 8 | «rivalizó con Juan Antonio Ríos por el liderazgo del Partido Radical» | `rivalizar por el liderazgo {sujeto: GGV, con: Juan Antonio Ríos, de: Partido Radical}`, 1939/1940 | P7, row 4 |
| 9 | «fue nombrado embajador en Francia (1939) y Portugal (1940)» | `nombrar embajador {objeto: GGV, en: Francia}`, 1939, and `nombrar embajador {objeto: GGV, en: Portugal}`, 1940 | A2, R1, R6, V5. To be validated in the pilot |
| 10 | «Antonio Fernández era apodado Fernandito» | `apodar {objeto: Antonio Fernández, atributo: "Fernandito"}` | R1, V2 |
| 11 | «se remonta a fines del siglo XIX» | One statement with a subject and no other argument. The time expression goes to the time field | Row 1, T2 |

Results that must not appear. They are the defects of the triple extraction, kept as
negative tests over the pilot outputs.

- No inventory entry like «figura de Pedro Aguirre Cerda», «activa función social
  desplegada por Juanita Aguirre Luco» or «nueva Junta de Gobierno presidida por Carlos
  Dávila».
- No entry like «la de mayor cobertura», «viñas» or «espacios orientados a la ocupación del
  tiempo libre de hombres, mujeres y niños».
- «Gobierno de Pedro Aguirre Cerda» and «administración de Pedro Aguirre Cerda» in one
  entry, with both forms.
- No statement whose normalized predicate is only a connective or ends in a marker.
- The narrative dates Pedro Aguirre Cerda's inauguration on 24 December 1938 and the
  chronology on the 25th. There must be two statements, each with its unit and its date.

## 7. Extraction procedure

Two steps over the same numbered units.

**Step 1, inventory.** One call receives the whole document, narrative and chronology
numbered consecutively, and returns the entities. Python applies the inventory checks (8.1).

**Step 2, statements.** One or more calls receive the numbered document and the inventory
and return one result per unit, including those that state nothing. The model can declare in
`new_entities` an entity the inventory missed. Python gives it the next id and applies the
same checks.

Implementation details:

- **Ranges are required, not optional.** Each step-2 call receives the whole document and
  the inventory as context and answers only for a range of units. At the v2 rate of 7.6
  output characters per source character, the Gabriela Mistral chronology (13,123
  characters) would need some 25,000 output tokens in one call; DeepInfra caps most models
  at 16,384 and `models.json` defaults to 8,192. Start with ranges of about 2,000 source
  characters, never crossing from the narrative into the chronology. The range size is a
  parameter, recorded in `run.params` and tuned in the pilot: a model extracts less per unit
  of text when the block is larger.
- **Prefix order.** Fixed instructions, document and inventory first, the unit range last,
  so the calls of one document share a prefix. That costs nothing and pays off wherever the
  provider discounts a cached prefix.
- **Validate per unit.** In v2 one invalid field invalidates the whole multi-unit answer.
  In v3, parse the answer leniently: validate each unit's result on its own and record a
  failing unit as a `UnitFailure` with error `invalid_output`, keeping the rest. Weaker
  models and a harder schema make this necessary from the start.
- **Missing units.** If a unit has no result, ask again for it.
- **Gleaning.** The optional pass asking for what was missed is kept as it is in `whole.py`.
- **Failures.** A failed call is recorded with whatever the model returned, as in v2.
- **Prompts.** Two texts, one per step, sharing the definition of an entity. Keep the
  composition by parts that `prompts.py` uses. Their examples use texts outside the pilot
  and cover at least: a passive with an agent, a passive without one, a pronominal verb, an
  attribute, a literal with a marker, a noun that governs an entity, a subordinate clause as
  content, coordinated participants, and a unit with no statements.
- **Output already saved.** `run.py` overwrites its output file silently. Before any call is
  paid for, refuse if the file exists unless `--force`.

## 8. Mechanical checks

All run in Python after each step. What fails is recorded as an anomaly of the entry or the
statement. Anomaly names are suggestions.

Use one text normalization for every comparison: Unicode NFC, case-insensitive, whitespace
collapsed, quotes unified. `schema.py` already has `_flat`, `_contains` and `appears_in`
with this behaviour and whole-word matching.

### 8.1 Inventory

| Anomaly | Condition |
|---|---|
| `duplicate_id` | Two entries with the same id |
| `form_not_in_document` | A form is not written in the document |
| `entity_not_in_document` | No form of the entry is in the document |
| `duplicate_entity` | Two entries with the same normalized name and type |
| `name_not_in_document` | The name is not written in the document (rule I4) |
| `entity_unused` | No statement cites the entry (checked after step 2). Such an entry is not loaded into the graph |

Also record, as an indicator and not an anomaly, the entries whose name contains another
entry's name. In v2 they were 59 of 303.

### 8.2 Statements

| Anomaly | Condition |
|---|---|
| `unknown_entity_id` | An argument cites an id that is not in the inventory |
| `literal_not_in_unit` | A literal is not in the cited unit |
| `marker_not_in_unit` | A marker is not in the cited unit as a whole word. «al» and «del» count as `a` and `de` |
| `no_anchor_in_unit` | The unit contains no form of the cited entities, nor the predicate, nor a literal. It points at a statement attributed to the wrong unit |
| `argument_shape` | An argument has both entity and literal, or neither |
| `no_entity_argument` | The statement has no entity among its arguments, so it connects to nothing in the graph |
| `predicate_text_not_in_unit` | The copied predicate is not in the unit |
| `predicate_ends_with_marker` | The normalized predicate ends in a marker |
| `predicate_not_infinitive` | The normalized predicate does not start with an infinitive |
| `same_entity_twice` | One entity is both subject and object |
| `unit_missing`, `unit_duplicated`, `unit_out_of_range` | Coverage problems |

The temporal checks of v2 are kept. The marker check is per unit, not per position, because
a marker can be elided by coordination (rule R6).

A caution on `marker_not_in_unit`: «de», «a» and «en» occur in nearly every unit, so this
check will almost never fire, even for a wrong marker. It catches invented markers, not
misassigned ones. Marker quality has to be judged on the hand-reviewed sample of section 13.

## 9. Changes to graph construction

### 9.1 Model

| Element | What changes in v3 |
|---|---|
| `(:Entity)` | No substantive change. Name, type, embedding |
| `(:Source)` | Unchanged: already one node per minisite |
| `(:Statement)` | Stores the copied predicate, the normalized predicate, the literal arguments, the time, the unit with its offsets and the run data |
| `(:Statement)-[:ARG {role, order}]->(:Entity)` | Replaces `SUBJECT` and `OBJECT`. One edge per argument that is an entity |
| `(:Statement)-[:HAS_PREDICATE]->(:Predicate)` | Unchanged |
| `(:Statement)-[:FROM]->(:Source)` | Unchanged |
| `(:Entity)-[:MENTIONED_IN]->(:Source)` | New. Stores the name, forms and description of the inventory entry, and the alignment decision with its route, similarity and reason |
| `(:Predicate)` | Later: a description of its roles (9.4) |

Implementation notes:

- The role is a property of an edge of a single type (`ARG`). One edge type per role would
  create an open set of types and complicate queries.
- Neo4j does not accept maps as property values. Store literal arguments as two parallel
  lists (`literal_roles`, `literal_values`), plus a full copy of the arguments as a JSON
  string (`args_json`) that keeps the original order.
- A statement's id is still computed from the statement as extracted and its position in the
  source, never from how it was aligned (`loader.statement_id` explains why). For v3 compute
  it from the names of the inventory entries, not their local ids, which can change between
  runs.
- **`snapshot.py` import merges relationships without their properties**
  (`MERGE (a)-[x:TYPE]->(b) SET x = r.p`). Two `ARG` edges between the same statement and
  entity would collapse into one on import. Merge `ARG` on `order` (or create instead of
  merging) and cover it with a test.
- **A v3 graph does not mix with a v2 graph.** The aligner's sample queries, `load.py`'s
  statistics and `audit_alignment.py` assume `SUBJECT` and `OBJECT`. A v3 build starts from
  an empty database, and `load.py` should refuse to mix the two, as it already refuses to
  mix naive and aligned loads (`assert_uniform_mode`) and embeddings of different dimension
  (`assert_embedding_dim`).
- The v2 builds are not migrated. They stay as snapshots.

### 9.2 Entity alignment

Alignment stops resolving each mention and resolves each inventory entry, once per document.

1. **Exact match.** If the normalized name, with its type, was already resolved, reuse that
   decision. The key is the name only. Forms are never used as keys: they include short or
   ambiguous variants.
2. **Candidates.** Otherwise retrieve the five most similar entities by embedding. An
   entry's candidates never include entities created by another entry of the same document:
   identity inside the document was decided by the extraction.
3. **Floor.** If the most similar one is below the floor, create a new entity.
4. **Vetoes.** The deterministic rules of section 10 discard candidates before the judge.
5. **Judge.** It receives the entry's name, type, forms, description and the statements of
   the document it takes part in, in compact notation, and the equivalent for each
   candidate.
6. **Record.** The decision is stored on `MENTIONED_IN`.

Decisions can be grouped: since a document's entities are known in advance, several entries
can be resolved in one judge call. Validate that the answer has exactly one decision per
entry and that each chosen candidate was among those offered. The group size is a parameter;
implement it with a default of one entry per call and raise it only with evidence
(section 15, decision 6).

If two different entries of one document end up resolved to the same graph entity, record an
anomaly: either the inventory duplicated an entity or alignment over-merged. This is the
general form of v2's subject-equals-object anomaly.

Literals are not aligned.

Known limits that remain: the result depends on load order, a merge is never revisited,
transitivity is not checked, and exact homonyms merge without the judge. The last one gets
worse with rule I4, which keeps names as short as the text writes them: «Junta de Gobierno»
in two minisites becomes one node (section 15, decision 4).

The floors were chosen with v2 data and another embedding model. Look at the similarity
distribution with `BAAI/bge-m3` before trusting them.

### 9.3 Predicate canonicalization

It works on the normalized predicate.

1. **Exact match.** If the normalized predicate is already a member of a canonical
   predicate, reuse it without the judge. With normalization, predicates that used to differ
   only in voice, tense or final preposition now coincide this way.
2. **Candidates and judge.** Otherwise retrieve candidates by the embedding of the
   normalized predicate, with its floor, and let the judge decide. Next to each predicate it
   receives its **signature** (the roles it appears with and the types of their arguments)
   and example statements. The signature replaces the loose arguments it saw in v2.
3. **Answers.** The three stay (same, none, inverse). Inverse is left for converses that
   differ in vocabulary, like «suceder a» and «preceder a»; those that differed in voice
   were already resolved by the extraction.

A signature looks like this (`LITERAL` for literal arguments):

```text
titularse   sujeto→PERSON   como→LITERAL   de→LITERAL   en→ORG   de→ORG
```

### 9.4 Role descriptions (after the pilot)

When a canonical predicate is redefined, the model proposes its label and definition, as
today, and also describes its roles from the statements that use it. This is the part of the
schema induced from the data, and what a query or an interface uses to name the arguments.
It is stored on the `Predicate` node, for example as a JSON string.

```json
{
  "label": "titularse",
  "definition": "Obtener un título o grado en una institución.",
  "roles": [
    {"name": "titulado", "description": "quien obtiene el título",
     "expressed_by": [{"role": "sujeto", "type": "PERSON"}]},
    {"name": "título", "description": "título o grado obtenido",
     "expressed_by": [{"role": "como", "type": "LITERAL"}, {"role": "de", "type": "LITERAL"}]},
    {"name": "institución", "description": "institución que lo otorga",
     "expressed_by": [{"role": "en", "type": "ORG"}, {"role": "de", "type": "ORG"}]}
  ]
}
```

Each described role groups the marker and argument-type pairs that express it. Check that
every pair observed in the predicate's statements is covered by some role, and record those
that are not.

This is not needed to extract, load or measure the pilot, and in `build-02` 82 of 153
canonical predicates had a single statement to induce roles from. Build it after the first
v3 graph exists, and consider limiting it to predicates with several statements.

## 10. Aligner corrections

They do not depend on the extraction structure. They can be implemented and tested first,
offline, on the saved v2 extractions and audit sheets. None is implemented today.

### 10.1 Evidence: what `build-02` gets wrong

Wrong entity merges (incoming mention, entity it was merged into). These are the regression
cases for 10.2 and 10.3.

| Incoming (type) | Merged into (type) | Effect in the graph |
|---|---|---|
| elecciones presidenciales de Chile de 1946 (EVENT) | elección presidencial de Chile de 1938 (EVENT) | González Videla wins the 1938 election |
| gobierno de Gabriel González Videla (ORG) | gobierno de Pedro Aguirre Cerda (EVENT) | Aguirre Cerda's government breaks the 1948 plot and wins the 1949 elections (he died in 1941) |
| Partido Radical (ORG) | tres administraciones sucesivas encabezadas por el Partido Radical (OTHER) | The party is split across two nodes |
| Premio Nacional de Literatura (WORK) | Premio Nobel de Literatura (WORK) | «Ley Nº 7.368 crea el Premio Nobel de Literatura» |
| Premio Nacional de Literatura de Chile | proyecto de ley para crear el Premio Nacional de Literatura | A prize merged into the bill that created it |
| Ariosto Herrera (PERSON) | Intento de golpe de Estado del 25 de agosto de 1939 ... (EVENT) | A person merged into an event |
| Carlos Dávila (PERSON) | nueva Junta de Gobierno presidida por Carlos Dávila (ORG) | A person merged into an organization |
| gobierno de Juan Antonio Ríos (EVENT) | Juan Antonio Ríos (PERSON) | Aspect of X merged into X |
| política del antecesor de Juan Antonio Ríos (OTHER) | Juan Antonio Ríos (PERSON) | Refers to Aguirre Cerda's policy, merged into Ríos |
| gobierno de Carlos Ibáñez del Campo (EVENT) | Carlos Ibáñez del Campo (PERSON) | Aspect of X merged into X |
| carrera política / figura de Pedro Aguirre Cerda (OTHER) | Pedro Aguirre Cerda (PERSON) | Aspect of X merged into X |
| popularidad de Estanislao Loayza (OTHER) | Estanislao Loayza (PERSON) | Aspect of X merged into X |
| victoria de Antonio Fernández (EVENT) | Antonio Fernández (PERSON) | Aspect of X merged into X |
| medalla de bronce / medalla de plata en boxeo ... Melbourne (OTHER) | medallas obtenidas por Chile en las Olimpiadas de Melbourne de 1956 (EVENT) | Two medals collapsed into one node |
| boxeo chileno | logros internacionales del boxeo chileno | The sport merged into its achievements |
| actividades culturales (OTHER) | Dirección General de Informaciones y Cultura (ORG) | An activity merged into the institution |
| "gobernar es viajar" (WORK) | lema "gobernar es educar" de Pedro Aguirre Cerda (WORK) | The parody merged into the slogan |
| extensión del derecho al voto femenino en Chile | elecciones parlamentarias de Chile de marzo de 1949 | A reform merged into an election |
| ideas radicales (OTHER) | Partido Radical de Chile (ORG) | Ideas merged into the party |
| Congreso Nacional de Chile | Congreso Pleno de Chile | Different bodies |
| período de gobierno de Juan Antonio Ríos (OTHER) | conflictos al interior del gobierno de Juan Antonio Ríos (EVENT) | A period merged into its conflicts |

Correct merges the fixes must not block:

| Incoming | Merged into |
|---|---|
| Corporación de Fomento a la Producción | Corporación de Fomento de la Producción |
| Valparaíso / La Serena / Cañete / Arauco / Lebu / Ovalle / Illapel / Elqui / Combarbalá | "<same>, Chile" |
| Pocuro, cerca de Los Andes, Chile | Pocuro |
| Ministro del Interior | Ministro del Interior de Chile |
| Ley N.º 7368 | ley Nº 7.368 |
| nueva Constitución de Chile de 1925 | Constitución Política de Chile de 1925 |
| elecciones parlamentarias de Chile de 1949 | elecciones parlamentarias de Chile de marzo de 1949 |
| Ciudad del Niño "Presidente Ríos" (PLACE) | Ciudad del Niño (ORG) |
| Fernandito (OTHER) | Antonio Fernández (PERSON) (nickname) |
| Winnipeg (WORK) | Winnipeg (OTHER) |
| Congreso Termal (EVENT) | Congreso Termal (ORG) |

Wrong predicate merges (raw predicate, canonical label it joined), several of which invert
or negate the statement. They are evidence for 10.4 and 10.6, and v3's normalization and
signatures are meant to remove most of them:

| Raw | Canonical it joined | Statement as it now reads |
|---|---|---|
| fue expulsado de | ingresar o reincorporarse a una institución | Ríos joins the party he was expelled from |
| apoyó | recibir apoyo de | Ríos receives support from Ibáñez (he gave it) |
| estuvo entre | estar en oposición a | Neruda opposes the communists (he was one of them) |
| lo designó para desempeñar el cargo diplomático de | desempeñar un cargo | Alessandri holds the consulate he appointed someone to |
| nombra encargado de negocios y cónsul general en | desempeñar un cargo | Appointer read as holder |
| incluyó a | estar encabezado por | González Videla "is headed by" the military |
| debieron abandonar | ocupar un cargo y dejarlo | Leaving merged with occupying |
| fue modificado en | convertirse en | |
| permitió votar a | tener derecho a votar | Direction lost |
| fue presidente de | ser elegido presidente | Holding is not being elected |
| estuvo integrado por / incluyó a | estar encabezado por | Membership is not leadership |

### 10.2 Deterministic vetoes before the entity judge

In `EntityAligner`, filter candidates after retrieval and before the judge (`_retrieve` in
`graph/aligner.py`). A vetoed candidate is removed from the list the judge sees. If none
survives, create a new entity with route `veto:<rule>`, and keep in the decision which rule
fired against which candidate, so `_summary` puts it in the trace and the audit tool can
list it. Write the rules as a pure function, for example
`veto(incoming, candidate) -> Optional[str]`.

1. **Number mismatch.** Extract number tokens from both names after normalizing digit
   grouping ("7.368" = "7368", "N.º" = "Nº"). If both names contain numbers and the sets
   differ, veto. Only when both have numbers: "Comisión Consultiva" against "... de 1925"
   must still reach the judge. Blocks 1938 against 1946.
2. **Incompatible types.** PERSON against EVENT, ORG, PLACE, ROLE or WORK is vetoed in
   either direction. OTHER reaches the judge (the nickname "Fernandito" was typed OTHER and
   is a correct merge). Other type pairs go to the judge: ORG, EVENT and PLACE confusions
   are often legitimate ("Congreso Termal", "Ciudad del Niño"). Keep the table
   conservative.
3. **Head against complement.** If one name contains the other as whole words, and the
   shorter name sits after a connective in the longer one ("de", "del", "por", "a",
   "encabezado por", "presidida por", ...), the longer name is about the shorter one and is
   a different entity: veto. If the shorter name is the head of the longer one ("Partido
   Radical" in "Partido Radical de Chile", "Pocuro" in "Pocuro, cerca de Los Andes, Chile",
   "Ministro del Interior" in "Ministro del Interior de Chile"), do not veto. Blocks
   "gobierno de X", "figura de X", "popularidad de X", "tres administraciones ...
   encabezadas por el Partido Radical", "Junta ... presidida por Carlos Dávila", and
   "Universidad de Chile" against "Chile".

Validate offline before trusting the rules: `data/audit/build-01-alignment.csv` and
`build-02-alignment.csv` hold every judged decision with incoming name, type, candidate and
candidate type. Run the vetoes over every `merged into` row, list what they would block, and
check the list against the two tables of 10.1 with the author. Keep that check as a test
(pairs from the tables, both directions), plus a test that a vetoed candidate is not shown
to the judge and one that the true positives still reach it. `audit_alignment.py` (`JUDGED`,
`DECISION`) has to know the `veto:*` routes.

### 10.3 Entity judge prompt

`JUDGE_SYSTEM` says only when to merge (name variants, acronyms, fuller forms). It says
nothing about the failure that dominates `build-02`: things that are related but not the
same. Keep it in Spanish and add:

- What is not the same entity: an aspect, attribute, period or activity of X («gobierno de
  X», «carrera de X», «figura de X»); a member, part or subgroup of X; an event X took part
  in or led; a document or law that created X; the same kind of thing in another year or
  place (two elections, two medals); a group and its institution, unless the name says so.
- A type disagreement is evidence against a match and needs a clear reason to override.
- When in doubt, `match_key=null`. A missed merge costs a duplicate node; a wrong merge
  changes facts.
- The reason must name the specific evidence (same full name, acronym, same dates).

Prompts are part of what an experiment measures. Record a version for the alignment prompts
(for example `ALIGN_PROMPT_VERSION`) in the load trace metadata and on each statement.

### 10.4 Guard the judge and redefinition calls (done), and stop asking for hex keys (open)

**Done on 2026-11-16**, because the first DeepInfra loads aborted without it. The three
alignment calls go through `_ask` in `graph/aligner.py`, which uses `structured_call`, caps
the answer at `JUDGE_MAX_TOKENS` (1,024) and asks a second time on failure. A judgment that
still fails creates a new node with route `judge:error` and the failure as its reason; a
failed redefinition keeps the label and leaves the key in `dirty`. Counted in the aligner
statistics and known to `audit_alignment.py`. Still missing: a way to retry the
`judge:error` decisions of a finished build, and `dirty` is not kept between invocations of
`load.py`.

**Open: the judge should answer with a candidate number, not a key.** With
`deepseek-ai/DeepSeek-V4.1-Flash-1017` under schema-constrained output, about one
predicate-judge call in seven never finished: right after copying a candidate's key
(`p_3c4d5e6f7a8b`) the model emitted whitespace without end, or kept extending the
hexadecimal string. A key extended and then closed is read as `judge:invalid-key`, which
quietly keeps apart two things the judge meant to merge. The retry hides most of it (6 to 8
`judge:error` and 2 `judge:invalid-key` per build of 292 statements), but runaways were
about half of the judge's output tokens. Number the candidates in the prompt (1 to 5) and
make the answer an integer or null, for both judges; map it back to the key in Python and
keep `judge:invalid-key` for a number out of range. The entity judge did not run away in
these builds but copies the same kind of key. This changes the judge prompts, so do it
together with 10.3 and the prompt version it asks for. The v3 design already avoids the
pattern on the extraction side: inventory ids are `e1`, `e2`.

### 10.5 Stop redefinition from drifting the predicate clusters

`redefine` asks for a label covering the whole member set and then replaces the cluster's
embedding with the new label's. Broad labels («ingresar o reincorporarse a una institución»,
«fundar o inaugurar», «ocupar un cargo y dejarlo») then attract broader members, and the
cluster snowballs.

- Keep the label and definition for display only; do not re-embed the label.
- Match incoming predicates against the **member** embeddings: one vector per member, and a
  predicate's score is its best-scoring member. Store the member embeddings (a parallel list
  on the `Predicate` node), so loads stay reproducible offline.
- The report says the embedding is "computed from its members and does not change on
  redefinition". The mean of the members would also satisfy that sentence, but the mean of
  an already broad cluster still drifts, so nearest member is the choice here. Adjust the
  report's wording if needed.
- Consider a rule in `REDEFINE_SYSTEM` that a label must not join two relations with «o»; if
  the members cannot share a label, record it as an anomaly of the predicate.

Tests: update `test_redefinition_relabels_a_merged_predicate_and_its_vector` (the label
changes, the vectors used for matching do not), and add one where a predicate similar only
to a broad label, and to no member, is not offered as a candidate.

### 10.6 Predicate signatures on triples (only if the v2 comparison build is made)

For v2 extractions the equivalent of 9.3's signature is the pair (subject type, object type
or none) per canonical predicate: keep the set each predicate has been used with, drop
candidates whose signatures are incompatible with the incoming one, allow the mirrored
signature only for `inverse`, and use route `new:type-signature` when none survives. Also
sharpen `PRED_JUDGE_SYSTEM`: a predicate whose subject performs an act on someone (nombra,
designa, apoya, incluye) differs from one whose subject undergoes it or holds the result;
joining and leaving, being elected and holding office, membership and leadership are
different relations; when in doubt, none. Skip this item if v2 extractions are only ever
aligned as a baseline, since v3 replaces it.

## 11. From text to graph

How the example of 4.2 lands in the graph. Each statement is a small star: the statement
node in the centre and one edge to each entity that takes part, labelled with its role.
Literals, time and the source sentence stay inside the centre node. Stars join because they
share entities.

| `Statement` | Canonical predicate | Literals | Time | `ARG` edges |
|---|---|---|---|---|
| S1 | titularse | como «profesor de castellano y filosofía» | 1900 | sujeto to Pedro Aguirre Cerda, en to Universidad de Chile |
| S2 | titularse | de «abogado» | 1904 | sujeto to Pedro Aguirre Cerda, de to Universidad de Chile |
| S3 | convertir | en «Don Tinto» | 1938/1941 | sujeto to revista Topaze, objeto to Pedro Aguirre Cerda |
| S4 | nombrar | none | 1924 | sujeto to Arturo Alessandri Palma, objeto to Pedro Aguirre Cerda, atributo to Ministro del Interior |

Each statement also has an edge to its canonical predicate (S1 and S2 share one `Predicate`
node) and one to its source, and each entity a `MENTIONED_IN` edge to the document.

Queries the loaded graph must answer. Property names follow the existing ones where they
exist (`canonical_name`, `time_start`, `sentence`); the rest are illustrative.

```cypher
// Timeline of an entity, with its role in each statement
MATCH (e:Entity {canonical_name: 'Pedro Aguirre Cerda'})<-[a:ARG]-(s:Statement)-[:HAS_PREDICATE]->(p:Predicate)
RETURN s.time_start AS desde, p.label AS predicado, a.role AS rol, s.sentence AS oracion
ORDER BY desde;
```

```cypher
// Query by role: who appointed whom to which office
MATCH (s:Statement)-[:HAS_PREDICATE]->(:Predicate {label: 'nombrar'})
OPTIONAL MATCH (s)-[:ARG {role: 'sujeto'}]->(quien:Entity)
OPTIONAL MATCH (s)-[:ARG {role: 'objeto'}]->(nombrado:Entity)
OPTIONAL MATCH (s)-[:ARG {role: 'atributo'}]->(cargo:Entity)
RETURN s.time_start AS fecha, quien.canonical_name, nombrado.canonical_name, cargo.canonical_name
ORDER BY fecha;
```

```cypher
// Everything the graph states about two entities at once
MATCH (a:Entity {canonical_name: 'Pedro Aguirre Cerda'})<-[:ARG]-(s:Statement)-[:ARG]->(b:Entity {canonical_name: 'Universidad de Chile'})
MATCH (s)-[:HAS_PREDICATE]->(p:Predicate)
RETURN p.label, s.literal_roles, s.literal_values, s.time_value, s.sentence;
```

```cypher
// From a statement to its sentence and its minisite
MATCH (s:Statement {id: $id})-[:FROM]->(src:Source)
RETURN s.sentence, s.char_start, s.char_end, src.url;
```

```cypher
// Versions of one fact: same canonical predicate and at least two participants in the same role
MATCH (s1:Statement)-[:HAS_PREDICATE]->(p:Predicate)<-[:HAS_PREDICATE]-(s2:Statement)
WHERE s1.id < s2.id
MATCH (s1)-[a1:ARG]->(e:Entity)<-[a2:ARG]-(s2)
WHERE a1.role = a2.role
WITH p, s1, s2, count(DISTINCT e) AS compartidos
WHERE compartidos >= 2
RETURN p.label, s1.time_value, s2.time_value, s1.sentence, s2.sentence;
```

```cypher
// Simplified view for drawing: one row per pair of entities of one statement
MATCH (a:Entity)<-[ra:ARG]-(s:Statement)-[rb:ARG]->(b:Entity)
WHERE ra.role = 'sujeto' AND rb.role <> 'sujeto'
MATCH (s)-[:HAS_PREDICATE]->(p:Predicate)
RETURN a.canonical_name, p.label, rb.role, b.canonical_name, s.time_value;
```

A query by role works directly with the three reserved roles. For markers it has to go
through the role description of the canonical predicate (9.4): asking where someone
graduated means asking for the `en` or `de` arguments of type ORG of `titularse`.

When drawing, a statement with two entities can be shown as a direct edge labelled with the
predicate; those with three or more as a small node with its edges.

## 12. Models, documents and the comparison

`CONTEXTO_EXTRACCION_V2.md` compared v3 against `build-01` with gpt-5.4 on both sides.
That model is no longer available to the project, so the comparison is rebuilt around one
open-weight model.

**Model.** One extraction model and one judge model are held fixed across the builds
below. The author's current choice is `deepseek-ai/DeepSeek-V4.1-Flash-1017` for both
(USD 0.098 and 0.294 per million input and output tokens), with thinking off in
`models.json`. `build-deepinfra-01` ran the whole v2 pipeline on it over the seven pilot
files for about USD 0.20 (details in `EXPERIMENTS.md`). What that build established:

- Schema-constrained output works on DeepInfra for this model with the v2 schemas, which use
  nested references, optional fields, enumerations and numeric bounds. The v3 schemas are
  still to be tried. The provider's prompt cache also works (61 to 85% of the chronologies'
  input was cached), so the prefix order of section 7 pays off.
- Against gpt-5.4 on the same files it extracts fewer triples (292 against 363) from the
  same number of units, anchors time less often (16% unanchored against 4%) and breaks the
  contract more (44 anomalies against 16).
- **It misspells names it copies** ("Gabrel Gonzales Videla", "Juen Antonio Ríos") and joins
  coordinated entities into one name. For v3 this matters directly: the checks
  `name_not_in_document` and `form_not_in_document` of 8.1 will catch a misspelled
  inventory entry, so expect them to fire and decide what happens to such an entry.
- As a judge it merges far less than gpt-5.4-mini did. Not yet measured: whether it
  under-merges.

The extraction files in `data/output/build-deepinfra-01/` are build C's extraction, if this
model stays. Small local models are not candidates: on the same contract qwen3.5 9b
produced 365 anomalies over 280 triples and left 52% of them without a time anchor. The
first paid call for any other model is a smoke test on `data/input/sample_synthetic.txt`.

**Embeddings.** `BAAI/bge-m3` (1024 dimensions), decided on 2026-11-16 over
`Qwen/Qwen3-Embedding-8B` (4096), the author's first choice. `build-deepinfra-01` was
aligned with both. The graphs are of similar quality; Qwen scores unrelated names high
(median similarity between two names 0.52 against 0.31), so the floor filters almost
nothing and 13% more decisions reach the judge, and its vectors are at Neo4j's index limit
and double the snapshot.

**Documents.**

| Set | Minisites | Use |
|---|---|---|
| Development | Carlos Ibáñez del Campo (narrative + chronology, 7,184 characters); Gabriela Mistral (narrative + chronology, 21,779 characters, the long case for ranges) | Writing and adjusting prompt v3. Free to read and tune against |
| Pilot | Pedro Aguirre Cerda, Gabriel González Videla, Juan Antonio Ríos (narrative + chronology), *El boxeo en Chile* (narrative): the texts of `build-01` | Measured once the prompt is frozen. Never used for prompt examples; prompt changes after reading pilot outputs are recorded as a new prompt version |

This departs from `CONTEXTO_EXTRACCION_V2.md`, which adjusted the prompt on the Pedro
Aguirre Cerda output. Adjusting on a pilot document would tune on the evaluation set.

**Builds.** Each isolates one change. The saved gpt-5.4 extractions of `build-01` are files
and can still be re-aligned.

| Build | Extraction | Aligner | Judge | Measures |
|---|---|---|---|---|
| `build-01`, `build-02` (exist) | v2, gpt-5.4 | first / first fixes | gpt-5.4 / gpt-5.4-mini | Historical baseline. Not reproducible |
| A | v2, gpt-5.4 (saved files of `build-01`) | current | chosen model | The current aligner with the new judge and embeddings; ties the new series to the old |
| B | same as A | with the corrections of section 10 | same | The effect of the corrections |
| C | v2, chosen model (new extraction run of the pilot) | as B | same | The effect of the extraction model on triples; the v2 baseline for v3 |
| D | v3, chosen model | as B plus section 9 | same | The effect of the extraction structure, against C |

Every build embeds with `BAAI/bge-m3` into an empty database, is snapshotted, and gets an
entry in `EXPERIMENTS.md`. A and B can be skipped if budget or time is short; C and D are
the comparison the report needs.

**Thresholds.** Before build A, compute the similarity distribution of the saved names and
predicates under `BAAI/bge-m3` (embedding calls cost tokens, a few cents) and choose the
floors from it. Record how they were chosen: the report asks.

**Cost.** `build-01` cost USD 1.72 for four minisites with gpt-5.4, half of it alignment.
The budget discussed for the whole corpus is about USD 50, roughly USD 0.035 per minisite
(`NOTAS_REVISION.md`, section 9, which also has a per-minisite token estimate for v3: about
21,500 input and 7,000 output tokens, unmeasured). Each paid step still needs its own
estimate and go-ahead. Langfuse may show no cost for these models unless their prices are
added in its settings; compute cost from the token counts and the price list if so.

## 13. What the pilot measures, and acceptance

Measured on build D against build C, with the versioned metrics tool computing both sides
with the same code:

- The indicators of section 3.
- The rate of each anomaly of section 8.
- **Voice consistency.** Cases 1 and 2 of section 6 must agree in predicate and roles; check
  the same on a sample of passives.
- **Entity and literal separation**, by reading a sample of inventory entries and literals.
- **Marker assignment**, by a hand-reviewed sample (the mechanical check is weak, see 8.2).
- **Completeness** of facts with more than two participants. The report's hand count found
  15 such units in the Pedro Aguirre Cerda minisite; check one by one whether the fact is
  whole in a single statement. Those with another fact as content keep it as a literal.
- **Cost** per document and per step, in input and output tokens, projected to the corpus.
- **Stability**: extract one document twice and compare.
- Later, with 9.4: how many canonical predicates need their role description corrected by
  hand.

The number of statements is not comparable with the number of triples, since one statement
can correspond to several triples. Compare coverage by units with at least one statement and
by entities that take part.

Proposed acceptance criteria, to confirm with the author:

- The reference cases of section 6 are obtained stably, except case 9, which is used to
  decide the rule.
- None of the negative tests of section 6 appears in the outputs.
- No normalized predicate ends in a marker, and no statement's predicate is only a
  connective.
- Covered units do not drop against build C.
- The rates of the literal, marker and anchor anomalies are low, and their cases are
  explained when reviewed.

These criteria are structural. They show the new shape is produced; they do not show the
statements are true to the text. That needs the labelled sets of the backlog (16.2), which
are the most important evaluation work for the report.

## 14. Order of work

One step per session where possible, each ending in small commits the author reviews.

1. **Metrics tool.** One offline CLI that computes the indicators of section 3 from
   extraction files and the graph numbers from a snapshot (`snapshot.py` shows the format),
   with `--compare`. Extraction side: the definitions in `NOTAS_REVISION.md` section 2.
   Graph side: node and relationship counts, type distribution, routes, type-crossing
   merges, self-loops, merged entities, multi-member and single-use predicates, most similar
   unmerged pairs, entities spanning several minisites. It must reproduce the baseline
   numbers of section 3 and read both contract versions as they appear. Test with a
   hand-built snapshot. **Tokens: none.**
2. **Done (2026-11-17) by reuse, see section 1.5.** **Aligner corrections** (10.2, 10.3 with the numbered candidates of 10.4, and 10.5; each
   its own commit), validated against the audit sheets. The guard of 10.4 is done.
   Independent of steps 3 to 6 and can run in parallel with them. **Tokens: none.**
3. **Done (2026-11-16).** Schema v3, checks and compact notation (sections 4 and 8), with
   unit tests written from the reference cases of section 6, the versioned reader, and
   `test_data.py` going through it. See section 1.5.
4. **Done (2026-11-16).** Prompt v3 and the two-step method (sections 5 and 7) as
   `--method document-graph`, tested with `FakeClient`: coverage, ranges, per-unit
   validation, missing-unit retry, failures, the overwrite guard.
5. **Done (2026-11-16).** Smoke test of the v3 schemas: the synthetic sample and Carlos
   Ibáñez del Campo, USD 0.011 together (`data/output/dev-v3-smoke/`, `EXPERIMENTS.md`). The
   schemas are accepted, no call or item failed, and the prompt cache served 87% of the
   Ibáñez input.
6. **Done (2026-11-16).** Prompt adjustment on the development set: four runs of Ibáñez and
   three of Gabriela Mistral, about USD 0.10 in all. The prompt is frozen as `v3`
   (`data/output/dev-v3-01/`; what changed and what is still wrong are in `EXPERIMENTS.md`).
   **Not done: the alternative of decision 1.** The outputs give evidence for it without
   running it: where the rule moves a noun into the predicate, the model often keeps the noun
   as a literal and raises its complement, which is the alternative.
7. **Done (2026-11-17), see section 1.5.** **Pilot extraction.** v3 and v2 (build C's extraction) of the four pilot minisites with
   the chosen model; indicators and comparison; the acceptance criteria. This is the
   decision point: if v3 does not hold on the chosen model, stop before the graph work.
   **Tokens: yes.**
8. **Done (2026-11-17).** **Loader and integration for v3** (section 9, except 9.4): `ARG`, literal properties,
   statement id, `MENTIONED_IN`, per-entry alignment, signatures, the mixed-graph guard,
   the snapshot fix, `audit_alignment.py` reading the new decisions. Unit and integration
   tests (`docker compose --profile test up -d neo4j-test`). **Tokens: none.**
9. **Thresholds and builds** A to D as decided, each snapshotted, audited with the same
   criteria as `build-02`, and indexed. **Tokens: yes.**
10. **Role descriptions** (9.4), on the v3 graph. **Tokens: yes.**
11. **Report.** `CONTEXTO_EXTRACCION_V2.md` section 15 lists every passage of the report
    that describes this work as done and what to do with each once it exists, plus the data
    the report asks to confirm from the repository. If a rule changes during implementation,
    change it here, there, and in sections 3.4 and 4.6 of the report.

Update `EXPERIMENTS.md` and the READMEs in the same commit as the change they describe.

## 15. Open decisions

Each has a default so implementation is not blocked; the runs of steps 5 to 9 settle them.

1. **The boundary between predicate, entity and literal** (rule V5 and row 4 of 5.5). As
   written, «nombrado ministro del Interior» and «nombrado embajador en Francia» give two
   predicates (`nombrar`, `nombrar embajador`) that canonicalization cannot merge without
   losing the office. The alternative leaves the noun as a literal with role `atributo` and
   raises its complements to arguments of the statement; its cost is that a complement of
   the noun reads as if it depended on the verb (in «promovió el otorgamiento del premio a
   Gabriela Mistral», she could be read as the one promoted). *Default: implement the rule
   as written, since the report describes it. The schema supports both, so the alternative
   is a prompt variant; run it on the development set in step 6 and compare predicate counts
   and the 15 multi-participant units.*
2. **The marker does not identify the part played.** A query by role depends on the role
   description of each canonical predicate. *Default: defer 9.4 until a v3 graph exists,
   then measure how much manual correction it needs.*
3. **Different senses under one normalized predicate.** «Contar» and «contar con» both
   become `contar` and differ only in their roles. *Default: exact match on the normalized
   predicate alone; if the pilot shows it often, add the signature to the key.*
   **Resolved 2026-11-24** (`REVISION_PLAN.md`, 8.2): not by the key. A judgment binds its
   document, not the form: only a canonical predicate's founding form joins it unjudged, and
   a diathesis veto keeps predicates with and without a direct object apart.
4. **Completed names, descriptive forms and homonyms.** Rule I4 wants the name as written.
   Prompt v2 asked for "the fullest inferable form" and produced names the text does not
   contain («Partido Radical de Chile»), which also kept homonyms apart. With I4, equal
   short names from different minisites merge on the exact route without the judge. Also,
   `forms` admits descriptive references («la misma casa de estudios») that help the checks
   but are useless as search aliases. *Default: I4 as written; one `forms` list; the exact
   route unchanged. The metrics tool lists every exact match that joins entries of
   different minisites, for review after build D. If they are a problem, send exact matches
   whose descriptions or times disagree to the judge.*
   **Resolved 2026-11-24** (`REVISION_PLAN.md`, 8.1): every identical name goes to the judge;
   corpus-v3-01 had joined 15,105 entries by name and made one node of every homonym.
5. **What text is embedded for entities.** *Default: the name only, which keeps the floors
   comparable. Adding the description is an experiment for later.*
   **Resolved 2026-11-24** (`REVISION_PLAN.md`, G2): the name only, plus candidates found by
   name (the identical name, the entry's new `known_as`, a fuller form in its description,
   the names that contain a short one), whatever their similarity, and a floor of 0.50.
6. **Group size of grouped judge decisions.** *Default: one entry per call. Grouping is the
   main lever on alignment cost, so measure it once build D exists.*
7. **Semantics of time intervals**: the value format, open periods, expressions like «fines
   del siglo XIX», and whether an interval means the fact lasts the whole period or happens
   at some moment inside it. *Default: unchanged from v2 (`temporal_interval`). The report
   still owes the definition.*
8. **Negation and modality** in the normalized predicate. *Default: whatever prompt v2
   does.*
9. **Statements without any entity.** *Default: record `no_entity_argument` and do not load
   them.*
10. **The model for the whole corpus.** Decided by steps 5 to 7; nothing is scaled before
    the pilot shows the chosen model complies with the structure.

Two cases stay outside the structure by design, declared as future work in the report.
Cause or purpose between two facts is only represented if one of them is a named event. Two
statements of the same fact made by different sentences are not merged; they are recognized
at query time.

Decisions carried over from the review that are still the author's to make: how strict the
type veto is (default: PERSON only, as in 10.2); whether LangGraph stays in the aligner (a
three-node linear flow that a plain function would replace; depends on whether the report
leans on it); and the items of the backlog below.

## 16. Backlog: valid, outside the new extraction

From the October review. None is implemented. Not needed to implement v3 unless noted.

### 16.1 Robustness of the existing code

- **Missing objects in the load check.** `ALIGNED_STMT_QUERY` uses `OPTIONAL MATCH` for the
  object; if a transitive row's object node is not found the statement is written without
  it, and the `written + existing` check only catches a missing subject or predicate. The
  v3 loader must count the `ARG` edges it creates against those it expects, which covers
  this for new builds.
- **`--reset` is one flag away from wiping the source-of-truth graph**, and a graph cannot
  be rebuilt identically. Export a snapshot automatically before wiping
  (`data/snapshots/pre-reset-<timestamp>.json.gz`) or require an explicit `--yes`; the same
  for `snapshot.py import --reset` on local. Worth doing before step 9, which resets the
  database several times.
- **`Entity.aliases` means two things**: surface forms in the naive load, canonical names of
  merged mentions in the aligned load. Document it or rename one. In v3 the forms live on
  `MENTIONED_IN`, which is a chance to settle it.
- **Gleaning keeps reworded repeats.** Before adding a gleaned item, drop it when the same
  unit already has one with the same normalized participants and predicate; record how many
  were dropped. Applies to the v3 gleaning pass too.
- **Sequential tail** (`sequential.py`): `self.tail` keeps only the last sentence, not the
  end of the chunk the docstring promises. Only matters if that v2 method is run again.
- Small cleanups: the part-suffix logic exists in both `run.py` and `graph/loader.py`;
  `snapshot.py` uses `conn._driver`; `MATCH (n) DETACH DELETE n` in one transaction will not
  scale to the corpus (`CALL { ... } IN TRANSACTIONS`).

### 16.2 Evaluation

Nothing in the repository measures correctness. Both audit sheets (350 and 340 rows) are
unlabelled.

- **Label alignment decisions.** Start with the merges of a build's sheet, then `kept apart
  from` and `inverse of`. Tooling: precision per kind and per route from a labelled sheet
  (`correct` = si/no), with counts and a Wilson interval; rows keyed by (document, kind,
  incoming, candidate, route) so labels survive a re-export.
- **Extraction reference set.** Precision: a deterministic sampler (fixed seed) drawing
  about 150 statements stratified by document, written to a sheet with the sentence, the
  statement in compact notation, the time, and columns to label: faithful, participants and
  roles right, complete, time (right, wrong, too vague), note. Recall: two short documents
  annotated in full by hand (suggested: the Pedro Aguirre Cerda chronology and the *El
  boxeo* narrative) and a script that scores a run against them.
- **Judge replay set.** Export the judge prompts recorded in Langfuse for `build-01` and
  `build-02` (about 690, free to read) with the decision taken. Replaying them against a
  candidate judge model or prompt gives a direct comparison without confounding the aligner
  and the load order, and is the cheapest way to choose the open-weight judge. Replaying
  costs tokens.
- **LLM as judge of extractions** (optional): only after measuring its agreement with the
  human labels, and report that agreement.

### 16.3 Before running on the corpus

- **Corpus collection**: done (2026-11-18, `corpus.py`, section 1.5). The listing by format
  has 991 minisites, the number the report uses; the root `README.md`'s 1,423 is outdated.
  URLs live in `data/corpus/manifest.json`, not `sources.json`, which stays the pilot's.
- **Temporal coverage.** `schema.py`'s date pattern is four digits: BCE dates, three-digit
  years and "circa" all fail ("3000 a.C.", "-3000", "800", "c. 1850"), and the corpus has
  pre-Hispanic and colonial minisites. `datetime.date` cannot hold BCE years, so this needs
  a design before code.
- **Segmenter gaps** (`segment.py`): a sentence starting with a digit does not split ("...
  en 1891. 1892 fue ..."); "Pdte." and others ("Excmo.", "Mons.", "Hnos.", "Sres.", "art.",
  "pág.") are missing from the abbreviations; an unclosed "(" suppresses splitting until
  the next blank line. Changing segmentation changes unit indices: saved runs keep their
  stored provenance, new runs differ.
- **Batch alignment.** Alignment is greedy and online: order-dependent, never revisited, no
  transitivity check. A batch alternative per build (collect entries, block by embedding and
  type, judge candidate pairs, cluster with cannot-link from vetoes and "new" answers) is a
  large change; v3's per-document entries and grouped decisions go part of the way.
- **Wikidata linking** (optional): the search API is free; a QID per entity gives an
  identity anchor, a reference for evaluation and interoperability.

### 16.4 Query view and other decisions

- **Query and visualization view** (an objective of the approved proposal, not started): a
  small read-only app over local Neo4j or Aura with entity search, a timeline of statements
  with their roles, a date filter, and for every statement its sentence, document and
  Memoria Chilena URL. Its scope is being redefined by the author.
- **A closed set of relation types** over the free predicates, for querying. Competes with
  the role descriptions of 9.4 as the answer to "how is this queried"; not planned unless
  the author asks.
- **Canonical names that improve**: the first mention's name is an entity's
  `canonical_name` forever. Low priority.
- Docs: done 2026-11-19. The root `README.md` describes the document graph and the corpus
  build, and the `EXPERIMENTS.md` placeholder is filled. `DEMO/DEMO_commands.txt`
  (gitignored, personal) still describes the OpenAI setup.
