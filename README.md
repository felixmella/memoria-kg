# A Knowledge Graph of Chilean History, built with LLMs

**Memoria de Título** (final research project for the professional degree in Computer Engineering)
Departamento de Ciencias de la Computación, Facultad de Ciencias Físicas y Matemáticas,
Universidad de Chile.

Author: Félix Mella · Supervisor: Prof. Claudio Gutiérrez

> This README summarizes the work in English; the thesis report, in Spanish, describes and
> evaluates it in full. To open the final graph on your machine, see "Running it": it needs
> Docker and Python, and no model key.

## What this is

A pipeline that turns the prose of [Memoria Chilena](https://www.memoriachilena.gob.cl/), the
Biblioteca Nacional de Chile's site on the country's history and culture, into a knowledge
graph in which every statement can be traced to the sentence, and the page, it came from.
The site publishes 991 *minisitios*; each has a narrative presentation and a chronology. The
graphs built from all of them are in this repository as snapshots.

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
  `zai-org/GLM-5.3-Flash` extracts the final graphs (chosen in the evaluation among seven
  models), `deepseek-ai/DeepSeek-V4.1-Flash-1017` judges the alignment (and extracted the
  earlier runs), `BAAI/bge-m3` embeds.
- **A fair triple baseline.** The triple method writes subject–predicate–object triples from
  the same inventories, into the same graph schema, aligned by the same aligner, so the two
  structures differ only in what the extraction may write.

## Results

**The final graphs** (2026-11-27): the whole corpus with the frozen process (git tag
`process-final`), in both structures, against the first full run:

| | `corpus-final` (document graph) | `corpus-final-triples` | `corpus-v3-01` (first full run) |
|---|---|---|---|
| Items extracted | 55,571 statements | 76,318 triples | 58,354 statements |
| with three or more participants | 32% | none possible | 30% |
| without any entity (not loaded) | 4% | 1% | 19% |
| with an entity left inside a literal | 2% | 2% | 15% |
| without a time anchor | 12% | 13% | 22% |
| Predicates ending in a preposition | 0.3% | 57% | 0.7% |
| In the graph: statements; entities | 53,331; 19,531 | 75,266; 19,729 | 47,199; 18,216 |
| entities in more than one minisite | 4,822 | 4,870 | 4,369 |
| canonical predicates | 5,749 | 8,986 | 2,406 |
| Editors' links: pairs of mentions on one entity | 91% | 91% | 85% |
| pages with all their mentions on one entity | 78% | 78% | 77% |
| Cost in USD: extraction + alignment | 7.31 + 7.50 | 7.47 + 8.79 | 4.25 + about 1.6 |

The triples' extraction cost includes the inventory they share with `corpus-final` (USD 1.55).
The editors' links are an outside reference: the site's editors link a mention in one
minisite to the page about what it names (16,081 links), so mentions linked to one page should
be one entity (`eval_links.py`).

- **The triple cannot hold what a third of the facts are.** 32% of the statements have three
  or more participants. As triples each is split, and the link between the participants
  besides the subject is lost: `corpus-final`'s statements project to 82,731 triples, but
  triples cannot be put back together into their facts.
- **The triples' predicate vocabulary is 74% larger** (17,165 distinct predicates against
  9,868), since the preposition joins the predicate in 57% of them, and aligning them costs
  1.16 times as much. Entity identity is as good in both.
- **The revision fixed what the first full run showed.** Against `corpus-v3-01`, statements
  without an entity fall from 19% to 4%, entities left inside literals from 15% to 2%, and
  unanchored ones from 22% to 12%; 91% of the editors' linked pairs land on one entity,
  against 85%.

**The evaluation** (2026-11-25 to 27) used a sample of 100 minisites that no instruction or
rule of the process had seen (`eval-100`):

- seven open-weight extraction models under the same process, the reference run twice:
  `GLM-5.3-Flash` left fewer statements without an entity and fewer entities inside literals
  than DeepSeek V4.1 Flash, the reference, at 1.6 times its cost; a much larger model of the
  reference's generation, at 12.6 times its cost, was not better;
- extended reasoning on two models: it fixes the same defects, at 5 to 9 times the cost;
- eight judge configurations on 506 pairs of one name with a known answer: none beat
  DeepSeek V4.1 Flash, the current judge, by the rule fixed beforehand;
- the two structures on the same texts and inventories, then both on the whole corpus.

All of it, the two corpus graphs included, cost USD 45.2. Every run, build and figure is
recorded in [`DEMO/data/output/EXPERIMENTS.md`](DEMO/data/output/EXPERIMENTS.md), the plan
and its outcome in [`docs/ROADMAP.md`](docs/ROADMAP.md), section 8.

**The first comparison**, on a pilot of four minisites extracted both ways with the same model,
is what motivated the document graph:

| | Triples | Document graph |
|---|---|---|
| Predicates ending in a preposition | 61% | 0.4% |
| Statements with three or more participants | none possible | 32% |
| Entity names containing another entity's name | 64 | 5 |
| Entity decisions sent to the judge | 151 | 44 |
| Merges across entity types | 10 | 0 |

**Faithfulness to the text.** The automatic measures count the form of what was extracted, not
its truth, so the report reads 200 units of the evaluation sample against their source, in four
versions of the process, by the author and an LLM: 89 to 94% of the statements are correct in
every version, and the triples lose the relation between a fact's participants in one unit in
eight ([`DEMO/data/audit/correctness/`](DEMO/data/audit/correctness/), in Spanish).

**Known limits**, measured where they can be: 255 names of `corpus-final` are held by several
entities of one type, mostly real namesakes («Junta de Gobierno», «Poesías») and some merges the
judge did not make;
statements that name no entity (4%) are not loaded. The gaps the first full run showed, and
how the revision closed them, are in [`docs/REVISION_PLAN.md`](docs/REVISION_PLAN.md).

## Where the graphs are

- `DEMO/data/snapshots/`, as gzipped JSON without their vectors:
  - `corpus-final-991.json.gz` and `corpus-final-triples-991.json.gz`, the final graphs (20
    and 21 MB);
  - `corpus-v3-01-991.json.gz`, the first full run, kept as built (14 MB);
  - the evaluation's graphs of the sample (`eval100-*`) and the validation graphs of 60
    minisites.

  `python snapshot.py import <file> --to local` restores one into a Neo4j database (see
  "Running it"). These vector-free files are the ones to read and query. The vectors only
  serve to align more documents onto a graph, and they make results that return whole nodes,
  as the Neo4j interface does, 14 to 100 times slower (measured on `corpus-final`). The
  snapshots with vectors of every graph, the final ones and those of the first full run, the
  evaluation and the validation (19 to 390 MB each), are too large for git, so they are
  attached to the release
  [`corpus-final`](https://github.com/felixmella/memoria-kg/releases/tag/corpus-final)
  instead.
- `DEMO/queries/showcase.cypher`: 27 queries that tour a graph: one statement and its
  participants, a life assembled from 43 minisites, who appointed whom to what, where the
  sources disagree, the alignment judge's reasons, and drawable views of the whole graph.
  All but four (which need Neo4j's APOC plugin) run on `corpus-final` in a local Neo4j.
- `DEMO/explorer/build.py` makes a self-contained page from a snapshot (8 MB for
  `corpus-final`): entity search, a timeline with the role of the entity in each statement,
  each statement's sentence and minisite, a date filter, the neighbourhood, and versions of
  one fact across sentences.
- `DEMO/data/figures/`: the first full run in two pictures (`DEMO/overview_figure.py`).
- An application to explore and query the graphs, with every statement shown on its source
  sentence, is developed in its own repository,
  [memoria-kg-app](https://github.com/felixmella/memoria-kg-app). It reads
  the snapshots above and does not change them.

## Running it

Everything runs from `DEMO/`, with Python 3.13:

```bash
cd DEMO
python -m venv .venv     # then activate it: .venv\Scripts\activate (Windows) or source .venv/bin/activate
pip install -r requirements-dev.txt
```

**Open a final graph.** It needs Docker, and no model key:

```bash
cp .env.example .env     # Windows: copy. Then set NEO4J_LOCAL_PASSWORD to a password of your choice
docker compose up -d     # Neo4j at http://localhost:7474 (user neo4j, that password)
python snapshot.py import data/snapshots/corpus-final-991.json.gz --to local    # about 30 s
```

The password is your own database's: Docker and the scripts both read it from `.env`, which
git ignores. Then open http://localhost:7474 and try the queries in
`DEMO/queries/showcase.cypher`. To open the triple graph instead, import
`corpus-final-triples-991.json.gz` with `--reset`, which replaces the graph loaded.

**Read the saved results.** No Docker and no key:

```bash
python -m pytest                                  # the tests, about a minute; they check every saved run
python metrics.py data/output/corpus-final        # a run's indicators (or a snapshot's)
python eval_links.py data/output/corpus-final data/snapshots/corpus-final-991.json.gz   # the editors' links
python explorer/build.py data/snapshots/corpus-final-991.json.gz --out explorer.html  # a page to browse it
python run.py "data/corpus/text/Pedro Aguirre Cerda (1879-1941).txt" --segment-only   # a text's units
```

**Extract and build new graphs.** These calls are paid: they need a DeepInfra key in `.env`
(`DEEPINFRA_API_KEY`), and extraction and alignment cost about USD 0.015 per minisite:

```bash
python run.py "data/corpus/text/Pedro Aguirre Cerda (1879-1941).txt" --method document-graph
python batch.py --run my-run --sample 20 --seed 1 --budget 0.20
python load.py --align --judge-workers 8 data/output/my-run           # into an empty local database (--reset wipes it)
python batch.py --run my-triples --triples-from my-run --budget 0.20   # the triple method, from my-run's inventories
```

The corpus is already in `DEMO/data/corpus/`; `python corpus.py fetch && python corpus.py
parse` collects it again (one page every 2 s, as the site asks). Every command is in
[`DEMO/README.md`](DEMO/README.md), and the commands of the final runs are in
[`docs/ROADMAP.md`](docs/ROADMAP.md), section 8.7.

## Repository layout

`DEMO/` holds the whole pipeline: its code and its data.

```
DEMO/
  corpus.py         collect the corpus: listing, pages, texts, the editors' links
  run.py            extract one minisite (document graph) or one text (triples)
  batch.py          extract many minisites under a budget, resumably; --triples-from for the triple method
  load.py           load extractions into Neo4j, aligned, resumably
  snapshot.py       copy a graph between databases through a file
  metrics.py        indicators of runs and of graphs, the same for both structures
  compare_runs.py   the extraction tables of several runs, side by side
  eval_links.py     score alignment against the editors' links
  judge_bench.py    measure the entity judge on pairs of one name, with a known answer
  billing.py        what DeepInfra billed, per model (read-only)
  langfuse_report.py   reasoning tokens and calls from the traces (read-only)
  audit_statements.py, audit_alignment.py   sheets to label by hand, and their scores
  explorer/         the static explorer: build.py and its page template
  queries/          Cypher queries for showing a graph (showcase.cypher)
  overview_figure.py   a picture of a whole graph from its snapshot
  models.json       the request parameters per model
  extraction/
    segment.py      sentences and chronology entries with offsets
    docgraph.py     the document-graph contract (schema version 3) and its checks
    prompts_v3.py   the extraction instructions (Spanish; recorded as `final`)
    prompts_triples.py   the triple method's step 2 (recorded as `triples-final`)
    two_step.py     inventory, then statements, with retries and miscopy detection
    schema.py, prompts.py, extract.py, sequential.py, whole.py   the first triple version (2)
    reader.py       opens a saved extraction of either version
    calls.py        one structured call; a failure is recorded, not raised
    models.py, tracing.py, sources.py   endpoint, client and Langfuse, attribution
  graph/
    doc_loader.py, doc_aligner.py   loading and aligning document graphs (and the triple method)
    loader.py, aligner.py           the first triple version, and the shared judge machinery
    connection.py, model.py, embeddings.py
  tests/            offline test suite (pytest); Neo4j integration tests on a throwaway database
  data/corpus/      the 991 minisites as collected, manifest.json, links.json
  data/input/       the pilot and development texts, collected by hand
  data/samples/     the evaluation sample (eval-100.json: how it was drawn, its ids)
  data/output/      named runs, indexed in EXPERIMENTS.md
  data/snapshots/   graph snapshots
  data/audit/       labelling sheets, the judge's bench of 506 pairs, the informal check, the correctness review
  data/figures/     pictures of graphs, for the report
  data/LICENSE.md   the data's licence (CC BY-SA 3.0)
docs/               the project's record: the design, the revision, the roadmap and the runs' outcome
CLAUDE.md           notes for an AI coding assistant (Claude Code) working in this repository
LICENSE             MIT, for the code
```

## History

The first stage (2026-1) extracted triples with OpenAI models on five minisites and was
presented in the preliminary work. Its analysis showed that the triple splits, distorts or drops
facts with more than two participants, turns descriptions into nodes, and leaves identity
decisions to alignment that the reading of the text should make; those defects reached the
graph as wrong merges and a predicate vocabulary that did not converge. That motivated the
document graph. The project then moved to open-weight models, and the corpus was collected
and built in November 2026 (`corpus-v3-01`, git tag of the same name). The gaps that build
showed were closed in a revision, validated on 60 minisites and reviewed before the process
was frozen (git tag `process-final`, 2026-11-25). The evaluation then chose the models on a
sample of 100 other minisites, and the final runs built the whole corpus in both structures
(git tag `corpus-final`, 2026-11-27). The documents that record each step are in
[`docs/`](docs/README.md).

## Licence

- **The code** is under the MIT licence ([`LICENSE`](LICENSE)): anyone may use, change and
  share it, keeping the copyright and licence notice.
- **The data** in `DEMO/data/` (the texts, the extractions, the graph snapshots) is derived
  from Memoria Chilena / Biblioteca Nacional de Chile, whose texts are published under
  Creative Commons Attribution-ShareAlike 3.0 Unported. It is shared under the same licence
  ([`DEMO/data/LICENSE.md`](DEMO/data/LICENSE.md)): reuse needs attribution, and what is made
  from it must be shared under the same terms. Every statement in the graph keeps the URL of
  its minisite for attribution.
