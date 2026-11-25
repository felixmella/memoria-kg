# Roadmap: the final runs, the evaluation, the application, the report

Written 2026-11-24, brought up to date with the freeze on 2026-11-25. This file records what
was decided about everything that follows the process revision (`REVISION_PLAN.md`): which graphs get built, how they are evaluated, the
application for exploring and querying them, and the report. It also records the outcome
of the November supervisor meeting, so the decisions do not live only in a conversation.

## 1. Where things stand

- **`corpus-v3-01`** is the whole corpus as a document graph: 991 minisites extracted, 990
  of them with statements in the graph. 47,199 statements, 18,216 entities (4,369 in more
  than one minisite), 2,406 canonical predicates; about USD 5.9 in all. It is in
  `EXPERIMENTS.md`, tagged `corpus-v3-01`, and on Aura.
- **The process is frozen** (git tag `process-final`, 2026-11-25), after a review that
  changed alignment and the load (`REVISION_PLAN.md`, section 10). Its prompts are recorded
  as `final`; its validation graph is `validation-final-60`.
- **The application and the report** live in `../memoria_app` since 2026-11-24.
- **Showing it:**
  - `DEMO/queries/showcase.cypher`: 27 Cypher queries tested on Aura. They cover a tour
    from one statement to the whole corpus, discrepancies, the judge's decisions, the
    triple projection, and drawable views of the whole graph.
  - `DEMO/data/figures/`: two pictures of the whole graph, made with
    `DEMO/overview_figure.py`.
  - A static explorer of the whole graph (`DEMO/explorer/`), published as the author's
    private artifact.
- **The meeting brief** (`REUNION_PROFESOR.md`, Spanish) stays outside git.

## 2. The supervisor meeting (November 2026)

- The overall message: keep going. The new structure (n-ary statements with roles and
  provenance) made sense to him, and examples were shown.
- **Statements without entities** (19%, not loaded): acceptable, no workaround needed.
- **No correction pass on the built graph.** Its homonyms and discrepancies are discussion
  material. The author's framing, worth developing in the report: a discrepancy is often a
  question rather than an error. «Aurora de Chile» of 1812 and the 1938 publication named
  in its homage confuse a human reader too, and both people and models need outside sources
  to settle such cases.
  - Precision for the report: the graph shows that some of these are pipeline limits
    rather than ambiguity. The 1938 entry's own description gave the date, and only the
    exact-name route kept the judge from seeing it.
  - So the report should classify discrepancies into three kinds (`REVISION_PLAN.md`,
    section 2) rather than call them all questions.
- **The supervisor's ideas:**
  - the application is a good way to try examples for the evaluation;
  - it could be deployed online for people to try.

## 3. The graphs to build and compare

All in the same graph schema, so the same tools apply to each.

| Graph | What it is | Status |
|---|---|---|
| `corpus-v3-01` | first full run, v3 as it was | built; never modified |
| validation graphs | the 60 sample under the revision (`validation-v4-60`, `realign-v4-60`, `validation-triples-60`) and under the final process (`validation-final-60`) | built |
| sample runs | the final process on a new sample: DeepSeek in both structures, other extraction models | first (section 8.1) |
| `corpus-final` | the final process on the whole corpus, with the chosen model | last (8.2) |
| full triple run | the triple method from `corpus-final`'s inventories | optional (8.2) |
| pilot graphs | `pilot-v2-01`, `pilot-v3-01` (4 minisites) | built; the first comparison |

## 4. Evaluation plan

The author's decisions: no LLM-judge evaluation, and no curated manual audit as the main
instrument. The recommendation recorded with them: one small, measured correctness figure
is still needed, and the application is how to get it cheaply.

1. **Structural metrics, automatic, per graph** (`metrics.py`, the same for both
   structures):
   - units covered;
   - statements per unit and their arity (one entity, three or more participants);
   - statements with a time anchor, without entities, and with an entity kept inside a
     literal;
   - predicate vocabulary and convergence (canonical predicates, share matched by exact
     form);
   - entities reused across minisites, and alignment routes;
   - anomalies and failures, cost and time per minisite.
2. **Alignment against the editors' links** (`eval_links.py`, automatic, external):
   - pages whole and pairs joined (splits);
   - the "one entity, different pages" candidates (wrong merges), turned into a rate.
3. **Competency questions.** 20–30 questions written before looking at the answers:
   timelines, by role, two entities, from a statement to its source, discrepancies,
   aggregates. Answer them through the application on each graph and score each:
   answerable, correct, complete against the text. This is the supervisor's "try examples
   in the application", with a denominator.
4. **Faithfulness by labelling in the application.**
   - Random statements are shown next to their highlighted excerpt; the evaluator marks
     faithful / roles / complete / time.
   - 100 statements per final graph, or a paired design: the same 50 units across graphs,
     labelling every statement each graph extracted from them.
   - The two pilot sheets in `data/audit/` (unlabelled) are superseded by this.
5. **Discrepancies.**
   - Classify about 30–50 into the three kinds.
   - Compare time *intervals* (whether they overlap), not start years: periods made many
     year differences look like conflicts.
6. **The comparisons:** `corpus-v3-01` against `corpus-final` (what the revision changed,
   at corpus scale); the document graph against triples, and the extraction models against
   each other, on one sample (section 8.1). The pilot gave the structure comparison on 4
   minisites, the validation on 60.

## 5. The application

**Purpose.** To explore and query any of the corpus graphs, with provenance down to the
exact excerpt in a stored copy of the source text. It is also the evaluation instrument
(competency questions, labelling).

**Data: one "graph package" per build:**
- the vector-free snapshot;
- metadata (run, model, prompt and aligner versions, date, the metrics);
- the corpus texts, shared by all packages: `data/corpus/text/`, `manifest.json`, the
  collection date.

The stored texts protect against changes on the site, which already edits its texts:
Ibáñez's chronology lost an entry. Statements carry `doc_id` and character offsets, so the
excerpt is a direct lookup. Check that the offsets index the stored text files;
`eval_links.py` handles a leading blank line (`link_shift`).

**Three views:**
1. **Explorer (the core; build first).**
   - Search by any name or alias.
   - Filters: time range, entity type, canonical predicate and predicate as written, role,
     minisite, document part, alignment route, anomalies.
   - Statements drawn as n-ary facts with explicit roles, as cards and as a graph where a
     statement is a small node with role-labelled edges. Neo4j's interface hides roles,
     and showing them is the point.
   - Each statement opens its excerpt highlighted in the stored text, with the URL.
   - An entity page lists every minisite and mention: the name as written, the alignment
     route, the judge's reason.
   - A timeline, and the versions of a fact.
   - Starting point: `DEMO/explorer/` (`build.py`, `template.html`; a static page with the
     graph embedded and compressed).
2. **Natural-language questions.**
   - Retrieval over the graph: entity linking by names and aliases, neighbourhood, time
     filters.
   - The model answers citing numbered statements only; the application checks the
     citations and shows each cited statement with its excerpt. It says "not in the graph"
     when nothing supports an answer. This is the thesis's own principle: provenance
     computed, not generated.
   - It needs a server that holds the API key (or a key the user supplies), a rate limit,
     and costs a fraction of a cent per question with DeepSeek Flash.
   - Evaluate it on the competency questions.
3. **Cypher console, read-only (lowest priority).**
   - Aura Free has a single admin user (no read-only users, as far as known), so public
     access needs a proxy that runs only read transactions, with a timeout and a row limit.
   - Until then, Aura plus `DEMO/queries/showcase.cypher` serve technical demonstrations.

**Several graphs.** A package selector. Since every graph shares the v3 schema, all views
work on all graphs. A Cypher console per graph needs a database per graph: one container
each locally, and Aura Free holds one.

**Hosting.** The explorer as static files (for example GitHub Pages): free, durable, and
independent of Aura pausing. Questions and the console go through a small serverless
function. Labels gathered online need a store; locally, an exported file is enough.

**Licence.** The texts are Memoria Chilena / Biblioteca Nacional de Chile, CC BY-SA 3.0.
Show attribution and the link to each source, the collection date, and the same licence for
the graph and the stored texts.

## 6. The report

- The report is in `../memoria_app/informe/`. Chapters 1–5 are drafted; chapters 4 and 5
  get the final numbers.
- **Chapter 6** (queries and visualization) is written from the application as built, with
  the figures (`DEMO/data/figures/`, `overview_figure.py`) and the showcase queries.
- **Chapter 7** (evaluation) follows section 4 above, once the final graphs exist.
- **Chapter 8** (conclusion) covers:
  - discrepancies as questions, in the three kinds;
  - the declared limits (statements without entities, homonyms, what the revision did not
    fix);
  - future work.
- Wording: describe corpus-v3-01 as "a single pass, with no correction afterwards", not as
  the best possible graph.

## 7. Open questions

- The submission date and format, and whether the supervisor wants chapters one at a time
  or a full draft.
- Whether to deploy the application publicly, and with natural-language questions.
- Which other extraction models (section 8.1), the size of the sample, and whether the full
  triple run is worth its cost (8.2).

## 8. The runs (2026-11-25)

The process is frozen (git tag `process-final`; its prompts are recorded as `final`). The plan
below is the one the author proposed on 2026-11-25, small runs first and one full run last,
with the freeze review's advice on it. The decisions are the author's.

### 8.1 Small runs first, on one sample

- **One sample for every comparison run**: the same minisites, loaded in the same order, so
  that a difference is the model's or the structure's and not the texts'.
- **Not the 60 of the validation.** They served to revise the instructions with DeepSeek's
  answers in view (`REVISION_PLAN.md`, sections 7 to 10), so a comparison of models on them
  leans toward DeepSeek. A new sample, drawn the way the 60 were (grown along the editors'
  links, so that the links can score alignment) from other seeds and with none of the 60,
  also gives the final process a measure out of sample. `batch.py --around <ids> --size <n>
  --dry-run` shows a selection and its cost without a call; the runs then name it with
  `--ids`. The 60 gave 108 pages linked from several of them; 100 minisites would give about
  twice the links, at 1.7 times the cost.
- **The runs on it**, USD per 60 minisites (from `validation-v4-60`, `validation-triples-60`
  and `validation-final-60`):

  | Run | What it answers | Extraction | Alignment |
  |---|---|---|---|
  | DeepSeek V4.1 Flash, document graph | the final process out of sample; the reference | ≈ 0.31 | ≈ 0.37 |
  | DeepSeek, triples, from those inventories | the two structures compared | ≈ 0.26 | ≈ 0.50 |
  | each other extraction model, document graph | whether another model holds the structure | ≤ 0.3 | ≈ 0.37, finalists only |

- **Each new model** first takes the 4 pilot minisites (a few cents), to show that it follows
  the answer schemas, and gets its entry in `models.json`.
- **The judge and the embeddings stay** `deepseek-ai/DeepSeek-V4.1-Flash-1017` and
  `BAAI/bge-m3`, so that the extraction is the only variable.
- **Align only the finalists.** Most of what tells two extraction models apart needs no
  alignment and no money (`metrics.py` on the run folder): units covered, arity, anomalies
  and failures, time anchoring, entities left inside literals, cost per character. Alignment
  costs more than extraction: align the two or three best.
- **Say what "best" means before the results.** Faithfulness of a labelled sample first
  (`coverage.corrected` separates the units a correction rewrote), then the editors' links,
  then the indicators above. On the full run extraction is less than half the cost (about
  USD 4.7 of 11 with DeepSeek), so a cheaper model saves a few dollars at most: quality
  should decide.
- **Read a difference of a point or two as none**: on 60 minisites that is two pages.

### 8.2 One full run, last

- **`corpus-final`**: the frozen process on the whole corpus with the chosen model. With
  DeepSeek about USD 11 (extraction ≈ 4.7; alignment ≈ 6, `validation-final-60`'s cost times
  16.5, high rather than low since the judge's share grows with the graph). With
  `corpus-v3-01` it gives the report what the revision changed at corpus scale, and the
  application its main graph.
- **The full triple run is optional, and can only come after**: it starts from
  `corpus-final`'s inventories, with the same model. About USD 12 (≈ 3.9 + ≈ 8: the predicate
  vocabulary doubles, and so do the predicate judgments). What it shows is a property of each
  text, measured on the sample with the same texts and the same inventories; the application
  can show the two structures side by side on the sample's graphs, which compares the same
  sentence directly. Worth it if the budget remains after `corpus-final`.
- **A cheaper judge** would cut the larger share of the full run. `judge_bench.py run --model
  <model>` measures one on the 506 same-name pairs for about USD 0.07, and a judge that
  matches DeepSeek there and on the sample's links could align `corpus-final`. The judge's
  instructions were adjusted on DeepSeek's answers, which favours it.

### 8.3 How to run them

- **From the tag.** Every run is made from `process-final`: the files record the prompts as
  `final`, and the load records the aligner on each `Source`.
- **Soon.** The extraction model is pinned by its dated name
  (`deepseek-ai/DeepSeek-V4.1-Flash-1017`); a provider retires such names.
- **One order for every graph.** A load takes a folder's files by name. Alignment depends on
  the order, so every graph that is compared is loaded that way, whole, into a database of
  its own (one container each).
- **A load of the corpus takes about ten hours** with `--judge-workers 8`, and can be left
  alone: it waits out an outage, a stopped document is finished without asking anything
  twice, and running the same command again continues it. Send its output to a file; each
  document is a line as it ends.

  ```bash
  # DEMO/, with the container of the new graph on Bolt 7699
  export NEO4J_LOCAL_URI=bolt://127.0.0.1:7699 NEO4J_LOCAL_PASSWORD=...
  python batch.py --run corpus-final --budget 5.50 --workers 8 \
      --model deepseek-ai/DeepSeek-V4.1-Flash-1017
  python load.py --align --judge-model deepseek-ai/DeepSeek-V4.1-Flash-1017 --judge-workers 8 \
      --session corpus-final-load data/output/corpus-final > corpus-final-load.log 2>&1
  python snapshot.py export --out data/snapshots/corpus-final-991-full.json.gz
  python snapshot.py export --no-embeddings --out data/snapshots/corpus-final-991.json.gz
  ```

### 8.4 What to add to the evaluation plan (section 4)

- **The judge, measured.** `judge_bench.py` gives the two error rates of the question
  alignment turns on (one entity kept apart, two homonyms joined), with the editors' links
  as the answer. It belongs next to `eval_links.py` in chapter 7.
- **The names held by several entities of one type** (`metrics.py`). At the corpus they will
  be a few hundred: homonyms rightly apart, and entities the judge split. Read a sample of
  30 and report the share of each.
- **Faithfulness of the corrected units apart.** `coverage.corrected` lists the units a
  literal correction rewrote; label a share of the sample from them.
- **Labelling, sized to the plan**: about 150 statements of `corpus-final` (the figure put to
  the supervisor), and about 50 of each finalist on the sample, the same units for each.
- **Write the competency questions before the final graphs exist**, and start the labelling
  as soon as the first one does: it is the only measure that needs a person's hours.

### 8.5 For the application

- **The graphs it shows**: `corpus-final` and `corpus-v3-01` (the corpus before and after the
  revision), and the sample's graphs (the two structures over the same texts, and the
  models). The validation graphs of the 60 are there too, for the record.
- **An entity's display name.** `canonical_name` is the name of the first entry that reached
  the entity, which can be a short form. The most frequent `MENTIONED_IN.name` reads better.
- **Entities of one name** need what tells them apart next to the name: type, the years of
  their statements, a description.
- **The Source's load record** gives each minisite's numbers (extracted, loaded, without an
  entity) and each graph's settings without reading the run folder.
- A triple graph of the whole corpus would have about 300,000 relationships, under Aura
  Free's 400,000.
