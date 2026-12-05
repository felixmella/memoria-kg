# Roadmap: the final runs, the evaluation, the application, the report

Written 2026-11-24, brought up to date with the freeze on 2026-11-25 and with the final runs
on 2026-11-27. This file records what was decided about everything that follows the process
revision (`REVISION_PLAN.md`): which graphs get built, how they are evaluated, the
application for exploring and querying them, and the report. It also records the outcome
of the November supervisor meeting, so the decisions do not live only in a conversation.

## 1. Where things stand

- **The final graphs are built** (2026-11-27, git tag `corpus-final`; section 8.5):
  `corpus-final`, the whole corpus as a document graph, and `corpus-final-triples`, the
  triple method from its inventories. Both were extracted by GLM-5.3-Flash and aligned by
  DeepSeek V4.1 Flash. `corpus-final` has 53,331 statements and 19,531 entities, and
  `corpus-final-triples` has 75,266 triples and 19,729 entities. No further graph-building
  run is planned.
- **The evaluation's runs are done** (sections 8.1 to 8.4): the extraction models, the
  judges and the two structures on the sample `eval-100`. What is left of the evaluation
  needs reading by hand or the application (section 8.8).
- **`corpus-v3-01`** is the first full run, kept as built: 47,199 statements, 18,216
  entities (4,369 in more than one minisite), 2,406 canonical predicates, about USD 5.9 in
  all. It is in `EXPERIMENTS.md`, tagged `corpus-v3-01`, and on Aura.
- **The process is frozen** (git tag `process-final`, 2026-11-25), after a review that
  changed alignment and the load (`REVISION_PLAN.md`, section 10). Its prompts are recorded
  as `final`; its validation graph is `validation-final-60`.
- **The application and the report** live in `../memoria_app` since 2026-11-24. All the
  graphs above are catalogued there.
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
| `eval100-*` | the final process on the sample `eval-100`: extraction models, judges, both structures | built (sections 8.1 to 8.4) |
| `corpus-final` | the final process on the whole corpus, with the chosen models | built (8.5) |
| `corpus-final-triples` | the triple method from `corpus-final`'s inventories | built (8.5) |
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
   each other, on one sample (sections 8.2 to 8.4). The pilot gave the structure comparison on 4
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

- The report is in `../memoria_app/informe/`. Chapters 4 and 5 describe the frozen process,
  with its development in annexes B and C; chapters 7 and 8 have the results of every run,
  the two corpus graphs included (2026-11-27).
- **Chapter 6** (queries and visualization) is written from the application as built, with
  the figures (`DEMO/data/figures/`, `overview_figure.py`) and the showcase queries.
- **Chapter 7** (evaluation) follows section 4 above. The labelling, the competency questions
  and the classification of discrepancies are still to do (section 8.8).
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
- Whether a labelled sample is needed once the free measures are in (section 8.2).

## 8. The runs (2026-11-25)

The process is frozen (git tag `process-final`; its prompts are recorded as `final`). What
follows was agreed with the author on 2026-11-25: one sample for every comparison, extraction
models compared on extraction alone, then judges on the chosen extraction, then the two
structures, then one full run. The runs are made right away, at the prices of that day.

### 8.1 The sample: `eval-100`

`DEMO/data/samples/eval-100.json`: 100 minisites drawn at random (seed 20261125, the
procedure is in the file) from the 931 outside the 60 the process was revised on and the 6
hand-collected texts. 560,059 characters; 134 pages are linked from two or more of them, more
than the link-grown 60 had (103 by the same count). Every compared run reads exactly these,
whole. The 60 are the development set of chapter 5; the 100 are the test set of chapter 7.

### 8.2 Step 1: extraction models, on extraction alone

No judge and no Neo4j: the judge stays out of the comparison of what the models read.

| Model | Run | What it answers | USD for the 100 |
|---|---|---|---|
| `deepseek-ai/DeepSeek-V4.1-Flash-1017` | `eval100-deepseek-v4.1-flash` | the reference: the prompts were written on it | 0.47 |
| the same, again | `eval100-deepseek-v4.1-flash-repeat` | how much one model varies from run to run | 0.47 |
| `deepseek-ai/DeepSeek-V4-Flash-0731` | `eval100-deepseek-v4-flash` | whether the newer version matters | 0.35 |
| `deepseek-ai/DeepSeek-V4-Pro-0813` | `eval100-deepseek-v4-pro` | a much larger model of the same generation (the official release, not the preview): the ceiling | 4.76 |
| `zai-org/GLM-5.3-Flash` | `eval100-glm-5.3-flash` | another lab's model at the same price (fp4) | 0.61 |
| `google/gemma-4-26B-A4B-it` | `eval100-gemma-4-26b` | how small a model holds the structure (4B active) | 0.81 |
| `Qwen/Qwen3-235B-A22B-Instruct-2507` | `eval100-qwen3-235b` | a larger model within budget | 1.20 |
| `deepseek-ai/DeepSeek-V4.1-Flash-1017@thinking-low-64k` | `eval100-deepseek-v4.1-flash-thinking-low` | the reference with thinking on (low, with a cap of 65,536 output tokens) | 1.8 |

- **Thinking.** The other runs have it off, as the process does. With it on, the reasoning
  alone exceeds a 16,384-token answer: at `medium` on the three models whose switch works on
  DeepInfra (DeepSeek V4.1 Flash, V4 Flash 0731, Gemma 4; runs stopped,
  `*-thinking-medium-stopped`), and at `low` already in the inventory. The comparison is
  therefore the reference at `low` with room (about five times the cost and fourteen times the
  time of the same run without thinking); V4 Flash 0731 and Gemma 4 thought longer still and
  are left out. GLM-5.3-Flash ignores the switch and Qwen3 235B Instruct 2507 cannot think
  (`EXPERIMENTS.md`, "Thinking"). The vendors' benchmarks are run with thinking on; without
  it, DeepSeek's own table puts V4 Pro and V4 Flash level on reasoning and the Pro ahead on
  world knowledge, which extraction from a given text barely needs.

- **How they were chosen**, from DeepInfra's list of 2026-11-25 (96 text models): served by
  DeepInfra itself (the "Partner" models are proprietary APIs); a context of 256k or more (the
  longest minisite has 38,214 characters); an extraction of the corpus at most about 2.5
  times the reference's, so that any could make the final run, except the ceiling, which is
  there to be compared with; families that differ. Prices are on the pipeline's own tokens:
  89% of the extraction's input is cached and 86% of its cost is output, so the output price
  decides. Tokenizers and answer lengths differ, so about 25% either way.
- **Alternates**, for a model that fails its pilot: `meta-llama/Llama-3.3-70B-Instruct-Turbo`
  (0.93) and `mistralai/Mistral-Small-3.2-24B-Instruct-2506` (0.65).
- **Left out:** the large models as candidates for the final run (GLM-5.2, DeepSeek-V4-Pro,
  Kimi-K2.6: USD 33 to 59 to extract the corpus); the Partner models; contexts of 40k or less;
  `openai/gpt-oss-120b`, because `CLAUDE.md` keeps OpenAI's models out.
- **A pilot first**: two of the pilot minisites (El boxeo en Chile, Juan Antonio Ríos), runs
  `pilot-final-<model>`. The model must answer the schemas with its thinking off; what it
  needs goes into `models.json`, never into code.
- **Measured, free:** `metrics.py` on each run folder (units answered, failed calls,
  anomalies per statement, statements per unit, those with an entity, those with three or
  more participants, unanchored times, entities left inside a literal, inventory entries no
  statement cites, cost, time) and `eval_links.py <run>` with no graph (the editors' links
  the inventories declare, and how many tightly). The anomaly checks catch, without reading,
  a literal or a predicate that is not in its sentence and an entity id that is not in the
  inventory; what they cannot catch is a wrong relation between the right words.
- **The choice, fixed before the results.** A model must answer at least 95% of the units
  with at most 2% failed calls. Among those eligible for the final run, the reference stays
  unless another is better on most of the measures with a direction (anomalies, entities left
  inside literals, statements without an entity, unanchored times: fewer; links declared:
  more) by more than the two runs of the reference differ, or as good at half the price or
  less. Statements per unit are reported, not ranked: more is not better by itself.
- **The outcome** (`EXPERIMENTS.md`, "Step 1"): GLM-5.3-Flash replaces the reference as the
  extractor. It is better than both runs of the reference, by more than they differ, on
  entities inside literals (2.8% against 9.9 and 10.7), statements without an entity (4.7%
  against 15.5 and 15.8) and unanchored statements (15.2% against 20.1), and level on errors
  and links; it extracts the corpus for about USD 7.1 instead of 4.5. Of the others within
  reach, V4 Flash 0731 and Gemma 4 are better on two measures and worse on two or three;
  Qwen3 235B came to 3.5 times the reference's cost; the Pro is not better. The reference
  with thinking lost 16 minisites, whose inventory's reasoning did not end within 65,536
  tokens. Confirmed on 2026-11-26, after an informal accuracy check (`EXPERIMENTS.md`):
  GLM-5.3-Flash is as faithful as the reference, its statements better formed, at the cost
  of more silent sentences in the narratives. Two models were added afterwards. Ling-3.0-flash
  failed its pilot, with thinking and without: its answers ran to the cap and its statements
  did not copy the text. Hy4-flash is better than the reference on two measures and worse on
  two, so it does not replace it; it covers more of the narratives, with more errors of role
  and date.
- **Labelling is deferred.** The run files keep every statement with its sentence, so a
  labelled sample (the same units for every model) can be drawn later, if the report needs a
  correctness figure. The informal check's sheet (`data/audit/step1-accuracy/`) can be
  labelled again, blind, and compared with its labels.

### 8.3 Step 2: judges, on the chosen extraction

- `judge_bench.py run --model` for `deepseek-ai/DeepSeek-V4-Flash-0731`,
  `inclusionAI/Ling-3.0-flash`, `tencent/Hy4-flash`, and the chosen extractor if it is not
  DeepSeek: about USD 0.05 to 0.08 each. A cheaper judge saves at most about USD 2 on the
  final run, so this step is a result (how much identity depends on the judge) more than a
  saving.
- The chosen extraction aligned by DeepSeek V4.1 Flash (`eval100-<extractor>`) and by each
  judge that passes the benchmark (`eval100-<extractor>-judge-<judge>`), each into a
  database of its own: about USD 0.4 to 0.6 each.
- Measured: `eval_links.py` (pairs, pages whole, tight links, entities reached from
  different pages), names held by several entities, canonical predicates, judge errors, cost,
  time.
- The choice: DeepSeek V4.1 Flash stays unless a judge is at least 25% cheaper and within 2
  points of it on both error rates of the benchmark and 3 points on whole pages, or better on
  all three.
- **The outcome** (`EXPERIMENTS.md`, "Step 2"): no judge passes the screening, so DeepSeek
  V4.1 Flash stays and no other judge gets a load.
  - Gemma 4 and the current judge with thinking were screened too, and DeepSeek's thinking
    judge is better by one to three pairs per set, at twice the cost.
  - Hy4-flash with thinking would outrun the aligner's 1,024-token cap in 46% of its calls.
  - The cap stays: it is what stops the runaway answers.
- **The loads.** GLM-5.3-Flash's extraction is loaded twice with the current judge, the
  second time for the noise, into `memoria-neo4j-eval100-glm` (7700) and `-repeat` (7686).
  DeepSeek's overload at DeepInfra on 2026-11-26 slowed them about twentyfold, at no cost:
  timed-out attempts are not billed.

### 8.4 Step 3: the two structures

The triple method from the chosen run's inventories (`batch.py --triples-from`), aligned by
the chosen judge (`eval100-<extractor>-triples`): about USD 1.2. Measured: the structure
table on texts the prompts were not written on, with the final aligner; canonical predicates
against documents loaded, for both methods; the projection of the n-ary statements to
triples, free.

**The outcome** (`EXPERIMENTS.md`, "Step 3"): the triples split the 32% of statements with
three or more participants, and their predicate vocabulary is 60% larger. Their alignment
costs 1.29 times the document graph's. Entity alignment is as good (76% of the editors' pairs,
84–85% of pages whole), and time anchoring is level. The document graph's statements project
to 8,112 triples; the triples cannot be put back together.

### 8.5 Step 4: the whole corpus, in both structures

Decided on 2026-11-26: two graphs of the whole corpus, both extracted by GLM-5.3-Flash and
aligned by DeepSeek V4.1 Flash, so the application can compare the two structures at full
scale.
- **`corpus-final`, the document graph.** The 100 of `eval100-glm-5.3-flash` are reused:
  same frozen process, model and settings, and each document is extracted on its own. The
  other 891 are extracted, for about USD 6.4. The graph starts from step 2's 100-document
  graph, restored from its snapshot, and the 891 are loaded on top, for about 5.9 (the 100
  cost 0.665). Port 7699.
- **`corpus-final-triples`.** The triple method, from `corpus-final`'s inventories. The 100 of
  `eval100-glm-5.3-flash-triples` are reused and the other 891 extracted, for about 5.3. The
  graph starts from step 3's 100-document triple graph and loads the 891, for about 7.6:
  1.29 times the document graph's, as measured on the 100. Port 7684.
- **The order.** Each graph loads its 100 first, then the 891 in file-name order. The two are
  built alike. The order is arbitrary as to content, and `corpus-v3-01` was built in stages
  too.
- **Measured** against `corpus-v3-01` and against each other: the indicators, the editors'
  links over the corpus, names held by several entities, discrepancies in the three kinds,
  the competency questions in the application, and a labelled sample if one is decided.
- **Before it starts:** the 100-document graphs are saved as snapshots with embeddings. They
  stay as they are, for steps 2 and 3 and for the application.

**The outcome** (`EXPERIMENTS.md`, "Step 4"), 2026-11-27: both graphs are built, 991
minisites each, for USD 26.7 against the 25.2 planned.
- `corpus-final` has 53,331 statements and 19,531 entities. Against `corpus-v3-01`,
  statements without an entity fall from 19% to 4% and entities inside literals from 15% to
  2%. 91% of the editors' linked pairs land on one entity, against 85%.
- `corpus-final-triples` has 75,266 triples and 19,729 entities. As on the 100, its entities
  and links are as good, and its predicate vocabulary is 74% larger. Its alignment cost 1.16
  times the document graph's.
- 255 and 245 names are held by several entities of one type, to read (8.8).

### 8.6 Cost

| Step | USD, about |
|---|---|
| 1, extraction models, spent (5.8 of it the ceiling, 3.4 the thinking comparison with its stopped attempts, 0.7 the two models added afterwards, 0.9 Hy4-flash with thinking) | 15.2 |
| 2, judges, spent (0.7 the screening, 1.1 the two loads) | 1.8 |
| 3, structures, spent (0.6 the triples, 0.9 their load) | 1.5 |
| 4, the two corpus graphs, the 891 each, spent: `corpus-final` (6.6 extraction, 6.8 alignment) and `corpus-final-triples` (5.3, 7.9); planned 25.2 | 26.7 |
| In all | 45.2 |

### 8.7 How to run them

- **From the tag.** The extraction files record the prompts as `final`; each `Source`
  records its load.
- **One order for every graph.** A load takes a folder's files by name. Every graph that is
  compared is loaded that way, whole, into a database of its own, on a port below 7701 (the
  application's databases start there). Ports 7687 to 7698 are taken by earlier containers.
  `corpus-final` is on 7699 (`memoria-neo4j-corpus-final`) and `corpus-final-triples` on 7684
  (`memoria-neo4j-corpus-final-triples`). Step 2's loads hold 7700 and 7686, and step 3's
  7685; the last two were stopped to leave Docker room for the corpus graphs, with their data
  kept (`docker start` brings them back).
- **The results, and how to make them again:** `EXPERIMENTS.md`, "How the evaluation's
  numbers are made". The tools are `compare_runs.py`, `judge_bench.py report`, `billing.py`,
  `langfuse_report.py` and `audit_alignment.py`, plus the audit folders' scripts.
- **A load of the corpus takes six to eight hours** with `--judge-workers 8` (the 891 took
  6.0 hours for `corpus-final` and 7.6 for the triples), and can be left alone: it waits out
  an outage, a stopped document is finished without asking anything twice, and running the
  same command again continues it. Send its output to a file.

  ```bash
  # DEMO/: step 1, one model (the ids of the sample)
  python batch.py --run eval100-glm-5.3-flash --model zai-org/GLM-5.3-Flash --workers 8 \
      --budget 1.0 --ids $(python -c "import json; print(*json.load(open('data/samples/eval-100.json'))['article_ids'])")
  python metrics.py data/output/eval100-deepseek-v4.1-flash data/output/eval100-glm-5.3-flash
  python eval_links.py data/output/eval100-glm-5.3-flash
  # step 4, once the 100-document loads end and their snapshots are saved.
  # The 100 extractions of each structure are reused; the batch skips files that exist.
  mkdir -p data/output/corpus-final data/output/corpus-final-triples
  cp data/output/eval100-glm-5.3-flash/*.json data/output/corpus-final/
  cp data/output/eval100-glm-5.3-flash-triples/*.json data/output/corpus-final-triples/
  python batch.py --run corpus-final --model zai-org/GLM-5.3-Flash --budget 7.5 --workers 8
  python batch.py --run corpus-final-triples --triples-from corpus-final \
      --model zai-org/GLM-5.3-Flash --budget 6.5 --workers 8
  # Each graph from its 100-document snapshot, then the rest of its folder (the 100 are skipped):
  export NEO4J_LOCAL_URI=bolt://127.0.0.1:7699 NEO4J_LOCAL_PASSWORD=...
  python snapshot.py import data/snapshots/eval100-glm-5.3-flash-100-full.json.gz --to local --reset
  python load.py --align --judge-model deepseek-ai/DeepSeek-V4.1-Flash-1017 --judge-workers 8 \
      --session corpus-final-load data/output/corpus-final > corpus-final-load.log 2>&1
  python snapshot.py export --out data/snapshots/corpus-final-991-full.json.gz
  python snapshot.py export --no-embeddings --out data/snapshots/corpus-final-991.json.gz
  # The same for corpus-final-triples on 7684, from eval100-glm-5.3-flash-triples-100-full.json.gz.
  ```

### 8.8 What the evaluation adds (section 4)

**Done on 2026-12-05:** the review was extended to 200 units, the 50 below and 150 more drawn
from the evaluation sample. Its sheet, with every judgment, is in
`data/audit/correctness/` (in Spanish): 89 to 94% of the statements correct in each of the four
versions, and the triples losing the relation between a fact's participants in 24 of the 184
units that state facts.

**Decided on 2026-12-04:** the reading by hand is one task, a review of faithfulness to the
text on the 50 units of the informal check (`data/audit/step1-accuracy/`), in four versions:
`corpus-v3-01`, the reference with the final process, `corpus-final` and
`corpus-final-triples`, each differing from the next in one thing (the instructions, the
model, the structure). The competency questions, the classification of discrepancies in
`corpus-final` and the reading of the names held by several entities were dropped, and the
evaluation of the application's questions is left for future work. What follows is the plan
as it stood before.

**Decided on 2026-11-27:** what follows is done in this repository, with sheets
(`audit_statements.py` for the labelling, as for the pilot), not in the application. The
application only explores and queries the graphs (its repository is
`felixmella/memoria-kg-app`), so sections 4 and 5 no longer hold where they make it
the evaluation's instrument.

- **The judge, measured.** `judge_bench.py` gives the two error rates of the question
  alignment turns on (one entity kept apart, two homonyms joined), with the editors' links
  as the answer. It belongs next to `eval_links.py` in chapter 7.
- **The names held by several entities of one type** (`metrics.py`). At the corpus they are
  a few hundred, 255 in `corpus-final` and 245 in the triples: homonyms rightly apart, and
  entities the judge split. Read a sample of 30 and report the share of each.
- **Write the competency questions before looking at the final graphs' answers.**
- **If labelling is done**: faithful, roles and time per statement, and per unit whether
  every fact it states is there with all its participants and how they relate (the direct
  test of the thesis's claim: «senador por Tarapacá» split into two triples fails it). The
  same units for every model and for the triples, blind and shuffled; 150 statements of
  `corpus-final`. `coverage.corrected` separates the units a correction rewrote.

### 8.9 For the application

- **The graphs it shows**: `corpus-final` and `corpus-final-triples` (the two structures over
  the whole corpus), `corpus-v3-01` (the corpus before the revision), and the sample's graphs.
  The validation graphs of the 60 are there too, for the record. All of them are in
  `../memoria_app/data/graphs.json` since 2026-11-27.
- **An entity's display name.** `canonical_name` is the name of the first entry that reached
  the entity, which can be a short form. The most frequent `MENTIONED_IN.name` reads better.
- **Entities of one name** need what tells them apart next to the name: type, the years of
  their statements, a description.
- **The Source's load record** gives each minisite's numbers (extracted, loaded, without an
  entity) and each graph's settings without reading the run folder.
