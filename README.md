# A Knowledge Graph of Chilean History, built with LLMs

**Memoria de Título** (final research project for the professional degree in Computer Engineering)
Departamento de Ciencias de la Computación, Facultad de Ciencias Físicas y Matemáticas,
Universidad de Chile.

Author: Félix Mella · Supervisor: Prof. Claudio Gutiérrez

> The report is in Spanish and being written; this README summarizes the project in English.
> The approved proposal is `Propuesta_Inicial.pdf`, and the first-stage report
> `Informe_Final(propuesta).pdf`.

## What this is

A pipeline that turns the prose of [Memoria Chilena](https://www.memoriachilena.gob.cl/), the
Biblioteca Nacional de Chile's site on the country's history and culture, into a knowledge
graph in which every statement can be traced to the sentence, and the page, it came from.
The site publishes 991 *minisitios*; each has a narrative presentation and a chronology. The
graph built from all of them is in this repository as a snapshot.

## Design

```
Memoria Chilena (991 minisites)          corpus.py: one page each, cached; texts + editors' links
        │
        ▼
Segmentation in Python                   sentences / chronology entries, exact character offsets
        │
        ▼
Document-graph extraction (LLM)          1. inventory: every entity of the minisite, once
        │                                2. statements: per unit, with any number of participants
        │                                   checked mechanically against the text
        ▼
Alignment onto the graph                 one decision per inventory entry: candidates by
        │                                embedding and by name, deterministic vetoes, LLM judge
        ▼
Neo4j property graph                     (Statement)-[:ARG {role}]->(Entity), predicate, source,
                                         time, and the record of every alignment decision
```

What matters most in it:

- **Provenance is computed, not generated.** The model sees numbered units and cites a number;
  offsets come from the segmenter. Every saved extraction is checked against its source text
  by the test suite.
- **A statement is not a triple.** It has a predicate (as written and normalized: infinitive,
  active voice) and any number of arguments, each with a role: `sujeto`, `objeto`, `atributo`,
  or the preposition the text introduces it with. Values are inventory entities or literals
  copied from the sentence. «Es nombrado ministro del Interior por el Presidente Arturo
  Alessandri» is `nombrar {sujeto: Arturo Alessandri Palma, objeto: Pedro Aguirre Cerda,
  atributo: Ministro del Interior}`.
- **Identity inside a minisite is the extraction's.** The inventory resolves a document's
  references (pronouns, short names) before any statement is written, so alignment only
  decides whether an entry is something the graph already has.
- **Nothing merges without the judge**, not even an identical name. A judge model decides
  among candidates found by embedding and by name, with the entity's statements and the
  candidates' descriptions and dates as context; vetoes rule out what cannot be the same (a
  person and an event, "gobierno de X" and X, two different years). Every decision is stored
  with its route, score and reason.
- **Open-weight models only**, served by [DeepInfra](https://deepinfra.com) or a local server:
  `deepseek-ai/DeepSeek-V4.1-Flash-1017` extracts and judges, `BAAI/bge-m3` embeds.

## Results

**Why the structure changed.** A first version extracted subject–predicate–object triples. On
a pilot of four minisites, extracted both ways with the same model and loaded the same way:

| | Triples | Document graph |
|---|---|---|
| Predicates ending in a preposition | 61% | 0.4% |
| Statements with three or more participants | none possible | 32% |
| Entity names containing another entity's name | 64 | 5 |
| Entity decisions sent to the judge | 151 | 44 |
| Merges across entity types | 10 | 0 |

**The whole corpus** (build `corpus-v3-01`, November 2026):

| | |
|---|---|
| Source text | 991 minisites, 5.6 million characters |
| Statements extracted / loaded | 58,354 / 47,199 (units covered: 95%) |
| with three or more participants | 30% |
| Entities | 18,216, of them 4,369 in more than one minisite |
| Canonical predicates | 2,406; 92% of statements matched one by exact normalized form |
| Graph | 68,811 nodes, 212,649 relationships |
| Cost | about USD 5.9 (extraction 4.25, alignment about 1.6) |

**Against an outside reference.** The site's editors link a mention in one minisite to the
page about what it names (16,081 links). Of the pages linked from several minisites, 77% have
all their mentions on one entity of the graph (`eval_links.py`).

**What is still weak**, and measured: 19% of the extracted statements name no entity (facts
about processes or unnamed institutions) and are not loaded; 15% keep an entity inside a
literal; 22% have no time anchor. Entities joined across minisites by an identical name
skipped the judge, and some are homonyms («Revista de Santiago» of 1848 and of 1899). This
build is kept as the first full run. The gaps it showed are fixed in the final process,
frozen at git tag `process-final`, with a triple method built for a fair comparison: same
texts, same inventories, same aligner. The gap table, the decisions, the validation and the
review before the freeze are in [`REVISION_PLAN.md`](REVISION_PLAN.md).
Faithfulness to the text is still to be measured ([`ROADMAP.md`](ROADMAP.md)).

Every run, build and figure is recorded in
[`DEMO/data/output/EXPERIMENTS.md`](DEMO/data/output/EXPERIMENTS.md).

## Where the graph is

- `DEMO/data/snapshots/corpus-v3-01-991.json.gz`: the whole graph without its vectors (14 MB).
  `python snapshot.py import <file> --to local` restores it into a Neo4j database.
- A copy on Neo4j Aura, for queries. `DEMO/queries/showcase.cypher` holds 27 tested ones:
  one statement and its participants, a life assembled from 43 minisites, who appointed whom
  to what, where the sources disagree, the alignment judge's reasons, and drawable views of
  the whole graph.
- `DEMO/explorer/build.py` makes a self-contained page from a snapshot: entity search, a
  timeline with the role of the entity in each statement, each statement's sentence and
  minisite, a date filter, the neighbourhood, and versions of one fact across sentences.
- `DEMO/data/figures/`: the whole graph in two pictures (`DEMO/overview_figure.py`).

## Repository layout

```
DEMO/
  corpus.py         collect the corpus: listing, pages, texts, the editors' links
  run.py            extract one minisite (document graph) or one text (triples)
  batch.py          extract many minisites under a budget, resumably
  load.py           load extractions into Neo4j, aligned, resumably
  snapshot.py       copy a graph between databases through a file
  metrics.py        indicators of runs and of graphs, the same for both structures
  eval_links.py     score alignment against the editors' links
  judge_bench.py    measure the entity judge on pairs of one name, with a known answer
  audit_statements.py, audit_alignment.py   sheets to label by hand, and their scores
  explorer/         the static explorer: build.py and its page template
  queries/          Cypher queries for showing a graph (showcase.cypher)
  overview_figure.py   a picture of a whole graph from its snapshot
  extraction/
    segment.py      sentences and chronology entries with offsets
    docgraph.py     the document-graph contract (schema version 3) and its checks
    prompts_v3.py   the extraction instructions (Spanish)
    two_step.py     inventory, then statements, with retries and miscopy detection
    schema.py, prompts.py, extract.py, sequential.py, whole.py   the triple version (2)
    reader.py       opens a saved extraction of either version
    calls.py        one structured call; a failure is recorded, not raised
    models.py, tracing.py, sources.py   endpoint, client and Langfuse, attribution
  graph/
    doc_loader.py, doc_aligner.py   loading and aligning document graphs
    loader.py, aligner.py           the same for triples, and the shared judge machinery
    connection.py, model.py, embeddings.py
  tests/            offline test suite (pytest); Neo4j integration tests on a throwaway database
  data/corpus/      the 991 minisites as collected, manifest.json, links.json
  data/input/       the pilot and development texts, collected by hand
  data/output/      named runs, indexed in EXPERIMENTS.md
  data/snapshots/   graph snapshots
  data/audit/       labelling sheets
  data/figures/     pictures of graphs, for the report
IMPLEMENTATION_PLAN.md   the design of record: what exists, decisions
REVISION_PLAN.md         the revision and the review before the freeze: gaps, fixes, validation
ROADMAP.md               after the freeze: the runs, the evaluation, the application, the report
```

## Running it

Setup and every command are in [`DEMO/README.md`](DEMO/README.md). In short:

```bash
cd DEMO
python -m pytest                                   # offline, no API calls
python corpus.py fetch && python corpus.py parse   # the corpus (polite: one page every 2 s)
python run.py "data/corpus/text/Pedro Aguirre Cerda (1879-1941).txt" --method document-graph
python batch.py --run my-run --sample 20 --seed 1 --budget 0.20
docker compose up -d                               # a local Neo4j
python load.py --align --judge-workers 8 data/output/my-run                    # floors 0.50, 0.60
python batch.py --run my-triples --triples-from my-run --budget 0.20            # the triple method
```

## History

The first stage (2026-1) extracted triples with OpenAI models on five minisites and was
presented to the department. Its analysis showed that the triple splits, distorts or drops
facts with more than two participants, turns descriptions into nodes, and leaves identity
decisions to alignment that the reading of the text should make; those defects reached the
graph as wrong merges and a predicate vocabulary that did not converge. That motivated the
document graph. The project then moved to open-weight models, and the corpus was collected
and built in November 2026.

## Sources and licensing

Source texts belong to Memoria Chilena / Biblioteca Nacional de Chile and are used under
Creative Commons Attribution-ShareAlike 3.0 Unported; every statement in the graph keeps the
URL of its minisite for attribution, and the graph, which reproduces sentences of the source,
is shared under the same license.
