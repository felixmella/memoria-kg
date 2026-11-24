# Roadmap: the final runs, the evaluation, the application, the report

Written 2026-11-24. This file records what was decided about everything that follows the
process revision (`REVISION_PLAN.md`): which graphs get built, how they are evaluated, the
application for exploring and querying them, and the report. It also records the outcome
of the November supervisor meeting, so the decisions do not live only in a conversation.

## 1. Where things stand

- **`corpus-v3-01`** is the whole corpus as a document graph: 991 minisites extracted, 990
  of them with statements in the graph. 47,199 statements, 18,216 entities (4,369 in more
  than one minisite), 2,406 canonical predicates; about USD 5.9 in all. It is in
  `EXPERIMENTS.md`, tagged `corpus-v3-01`, and on Aura.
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
| `corpus-v3-02` | v3 after the revision | after the freeze |
| triple run | the redesigned triple method, `corpus-v3-02`'s inventories | after the freeze |
| model variants | revised v3 with one or two other extraction models | after the freeze, if the budget allows |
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
6. **The comparisons:** v3-01 against v3-02 (what the revision changed), v3 against
   triples (the thesis's central claim at corpus scale; the pilot gave it on 4 minisites),
   and between models.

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

- Chapters 1–5 are drafted. Chapters 4 and 5 get the final numbers.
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
- Which other models, and the budget for the runs.
