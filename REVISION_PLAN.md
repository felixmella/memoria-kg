# Revision plan: the two processes in final form

Written 2026-11-24, after the whole-corpus build `corpus-v3-01` and the supervisor meeting.
This is the work document for the next sessions: revise the document-graph process (v3),
build a fair triple method next to it, and freeze both for the final runs. What comes after
the freeze (runs, evaluation, the application, the report) is in `ROADMAP.md`. The design
of record stays in `IMPLEMENTATION_PLAN.md`; where they differ about *what to do next*, this
file holds.

Read `CLAUDE.md` first. The rules that matter most here: no paid call without the author's
go-ahead for that run (with a cost estimate first), never modify a saved run or snapshot,
and verify offline (tests, saved runs, snapshots, Langfuse) before spending anything.

## 0. Decisions already taken

- **`corpus-v3-01` stays as built.** It is the first full run, and the report presents it
  as such, including in the evaluation. No correction pass is applied to it. The supervisor
  agreed, and its homonyms and discrepancies become discussion material. Git tag
  `corpus-v3-01` marks the commit that holds it.
- **Statements without entities stay unloaded.** The supervisor considers the 19% loss
  acceptable, with no workaround needed.
- **The process is revised, then frozen, then run again.** The runs: v3 revised on the
  whole corpus; the same v3 on one or two other extraction models; and a full run of a
  redesigned triple method. Section 4 has the details.
- **Deadlines are not the constraint now; the budget still is.** Every paid run needs its
  own go-ahead with an estimate. Pilot before full runs.
- **The triple method's design (section 3) is approved** (2026-11-24): the v3 schema
  restricted to subject and object, with the paired v3 run's inventories reused.
- **The direction for G2 is agreed:** entity floor 0.50 plus lexical candidates.

## 1. Known gaps, with their evidence

Found while building and showing `corpus-v3-01`. Counts come from its graph (local container
or Aura). Each fix needs a regression test built from the real case, using the fakes in
`tests/support.py`.

### G1. Identical names skip the judge (entities)

- **Evidence.**
  - 15,114 `MENTIONED_IN` decisions have route `exact`.
  - 3,687 of the 4,369 entities found in several minisites were joined at least once by
    the exact route, and 1,518 *only* by it, never judged.
  - «Aurora de Chile»: 16 minisites on one entity. The entry from «Revistas y publicaciones
    de las vanguardias» says *"Publicación de la Alianza de Intelectuales… aparecida en
    agosto de 1938"*, yet it was joined by name to the 1812 newspaper. Where the judge *was*
    asked, it separated correctly: Neruda's «revista Aurora de Chile» of 1938 and a masonic
    lodge with the same name.
  - The same failure: «Revista de Santiago» (three journals, 1848–1899), «El Mercurio»
    (founded 1822, 1827 and 1900 in the graph), «Gaceta de Chile» (1818 and 1955), «Obras
    completas» (different authors), the juntas of 1924 and 1925.
  - Generic single words joined across minisites: works «Himno», «Prospecto», «Nada»,
    «Plan»; OTHER «Escudo», «Peso»; people «Bello», «Iris», «Alone».
- **Origin.** Open decision 4 of the plan (section 15) kept the exact route "unchanged",
  back when alignment cost a minute per document. Its remedy was planned and never built:
  send exact matches whose descriptions or times disagree to the judge. With judge
  look-ahead and calls at roughly USD 0.0001–0.0002 each, nothing argues for skipping it now.
- **Options.**
  - (a) Judge every exact match across documents: about 15,000 more calls, roughly
    USD 1.5–3.
  - (b) Judge only the risky ones: types WORK, EVENT, ORG, OTHER; single-word names;
    descriptions whose years or numbers disagree.

  Measure (a) against (b) on the 60-minisite sample before choosing. The entry judge's
  prompt already says forms, descriptions and statements tell homonyms apart. Consider
  showing it more than two descriptions per candidate (now `[..2]`) and the candidate's
  date span.

### G2. Names below the similarity floor never reach the judge

- **Evidence.**
  - The entry «Pinochet» (in «El Partido Comunista de Chile», described as *"General y
    dictador chileno, jefe del régimen militar entre 1973 y 1990"*) became a second PERSON,
    apart from «Augusto José Ramón Pinochet Ugarte». Its nearest candidate was
    «Pinocheques», at 0.6996: it missed the 0.70 floor by a hair.
  - 10,280 decisions have route `new:below-threshold`, by their nearest similarity:

    | Band | Decisions |
    |---|---|
    | 0.60–0.70 | 6,695 |
    | 0.50–0.60 | 3,261 |
    | 0.40–0.50 | 313 |
    | under 0.40 | 11 |

  - The judge still finds matches low in the range. Of the decisions it judged:

    | Band | Matched | Kept apart | Share matched |
    |---|---|---|---|
    | 0.90+ | 675 | 388 | 64% |
    | 0.80–0.90 | 847 | 2,057 | 29% |
    | 0.70–0.80 | 597 | 4,744 | 11% |

    The 0.70 floor came from the 4-minisite pilot, where every best candidate under 0.80
    was judged new; the corpus says otherwise.
- **Origin.** The floor was raised from 0.50 to 0.70 for cost, on the pilot's evidence.
  Open decision 5: only the name is embedded, so a surname alone sits far from a full name
  in `bge-m3`.
- **A lower floor is necessary but not enough.** The judge sees only the 5 nearest
  candidates, and for short names that neighbourhood is crowded. Measured on the final
  graph's vectors:
  - for «Pinochet», the nearest are Tancredo Pinochet, El Caso Pinochet, El accidente
    Pinochet, José Pinochet Lebrun and Pinocheques. Augusto Pinochet Ugarte ranks 10th
    (0.62), so the judge would rightly answer "none";
  - for «Bello», Andrés Bello ranks 9th, behind six other Bellos;
  - for the pseudonym «Alone», Hernán Díaz Arrieta ranks 17,357th (0.24); the nearest are
    works about solitude. No floor reaches it.
- **Direction agreed with the author (2026-11-24):**
  - lower the entity floor to 0.50: about 9,956 more judge calls, roughly USD 1–2. With
    `bge-m3`, unrelated names have a median similarity of 0.31, so 0.50 still filters
    noise;
  - add lexical candidates to the 5 nearest, whatever their similarity: entities whose name
    or aliases share the entry's surname or contain its words (this brings Augusto Pinochet
    in). The vetoes still apply;
  - as an experiment, embed the name with its description, which is what can reach
    pseudonyms and epithets («Alone», «el Educador»).
  - Keep the predicate floor at 0.60 until G3 is fixed: today a predicate judgment binds
    its form for good, so more of them means more loose clusters.

  Measure on the 60-minisite sample: judge calls, matches gained, and `eval_links.py`
  splits (corpus-v3-01 has 77% of the linked pages whole).

### G3. A predicate form joins a cluster forever after one judgment (model or process?)

- **Evidence.** The canonical predicate labelled «reasumir» holds 538 statements:

  | Form as written | Statements |
  |---|---|
  | «asumir» | 393 |
  | «volver» | 84 |
  | «retomar» | 32 |
  | «recuperar» | 18 |
  | «reasumir» | 8 |

  «reasumir», «asumir» and «volver» all entered from the same document, Arturo Alessandri's
  minisite, where «volver a la Presidencia» really means to resume office. From then on
  every «asumir» and every «volver» (to Chile, to Valparaíso, to politics) joins on the
  exact *member* route, never judged again. Redefinition then labelled the union
  «reasumir».
- **Other loose clusters:**
  - «convertirse en» contains «pasar», «volver a ser» and «convertirse en superintendencia»;
  - «terminar» contains «cumplir» and «terminar de escribir»;
  - «dar a conocer» contains «presentar»;
  - «ser miembro de» contains «asumir como miembro» and «ser una de las fundadoras»;
  - «escribir» contains «seguir enviando».

  46 canonical predicates (554 statements) carry a label that is none of the forms their
  statements use.
- **Model or process?** Mostly process. The judge's call fitted the sentence it saw. The
  process turns one sentence-bound judgment into a rule for every later use of the form,
  never checks it again, and lets clusters chain through any member. The model only wrote
  the union label it was asked for. This is open decision 3 (different senses under one
  normalized form), now with evidence.
- **Options.**
  - Key membership by form plus signature, or judge new uses of forms known to be
    polysemous.
  - Show the judge the cluster's definition and founding member, not only its label.
  - Choose a member as the label, the most frequent one unless the generated label is
    itself a member.
  - A judge rule that a relation and its repetition, resumption or continuation differ
    («asumir» / «reasumir»).
  - A policy for aspect verbs («comenzar a», «seguir», «continuar», «volver a»): strip them
    at normalization and keep the aspect as a qualifier, or keep them as written.

  Decide, record the decision, and test the «asumir» / «reasumir» / «volver» case.

### G4. Chronology entries lend their date to incidental facts

- **Evidence.** Braulio Arenas is "born" in 1984. The 1984 entry reads *«Braulio Arenas,
  nacido en La Serena, gana el Premio Nacional de Literatura»*, and the participle clause
  took the entry's year.
- **Fix.** An extraction prompt rule: a fact mentioned incidentally (participle, relative
  clause, apposition) takes the entry's date only when the text dates it; otherwise its time
  is unknown.
- **Measure.** Birth and death statements in chronologies whose year differs from the
  person's other birth or death statements, before and after the rule, on a sample.

### G5. Predicates that swallow a complement, or are not verbs

- **Evidence.** «ingresar a Radio Cooperativa», «nombrar comandante», «convertirse en
  superintendencia», «participación» (a noun), typos «nombar», «perteneser», «>designar».
- **Fix.** Mechanical checks on the normalized predicate: it contains an inventory name,
  carries punctuation, or is not an infinitive. Record the failure as an anomaly, or
  re-ask within the existing retry.

### G6. Thin inventories on thematic texts

- **Evidence.** «Hombres proletarios» has an inventory of one entry, which no statement
  cites, so the graph has 990 sources for 991 minisites. The 19% of statements without
  entities is accepted, but the extreme cases may be inventory misses.
- **Check.** Inventory size against text length per minisite. As a recall proxy, count
  capitalized names in the text that are in no inventory.

### G7. One name, several types

- **Evidence.** 129 names exist under more than one type. Some are right: «Lautaro» as
  PERSON, PLACE and WORK. Some look like slips: a WORK «Pablo Neruda» with one statement.
- **To do.** Read a sample and decide whether anything needs fixing.

### G8. A measure that reads wrong (evaluation, not pipeline)

- The "facts whose years disagree" count (`DEMO/queries/showcase.cypher` #23) compares
  start years, so periods ("worked there 1920–1925") look like disagreements. Compare
  intervals for overlap instead, in `metrics.py` and the queries. One-time events (birth,
  death, founding; query #11) are the clean case.

### G9. The same entity twice in one inventory

- **Evidence.** 43 pairs in 41 minisites: two entries of the same type where one entry's
  name is among the other's forms.
  - In Andrés Bello's own minisite, «Bello» (forms «Bello», «el Educador») and «Andrés
    Bello» (forms including «Bello») are both PERSON, both him.
  - Also «Padre Hurtado» / «Alberto Hurtado Larraín», and «Samuel Glusberg» / «Enrique
    Espinoza», his pseudonym.
  - Some pairs are legitimately different: «Angol» and «Los Confines de Angol», successive
    foundations.
- **Why it stays.** By design, alignment never compares an entry with entities created by
  its own document, so a duplicate written by the inventory is permanent.
- **Fix.** An inventory check: same type, and a name of one among the other's names or
  forms. Record an anomaly and ask for a merge in the existing retry. Alternatively, let the
  aligner compare entries of one document that share a form. Small count, low priority.

## 2. Hunt for more gaps before fixing

The supervisor and the author found the graph's content solid. The gaps above are
systematic, not random, so look for others of the same kind before freezing. All of this
is offline and free:

1. **Route buckets.** For each route (`exact`, `judge:match`, `judge:new`,
   `new:below-threshold`, `veto:*`) read about 20 decisions from `MENTIONED_IN`, with their
   descriptions and reasons.
2. **`eval_links.py`.** Its splits, and its "one entity, different pages" list (candidate
   wrong merges). Turn the second into a rate.
3. **Predicate clusters.** For every cluster with three or more members, compare the members'
   signatures and examples. Flag members far from the founding member, and labels that are
   not members.
4. **Extraction.**
   - `run.failures` by error type, and anomalies by type, across the 991 runs.
   - Statements that keep an inventory entity inside a literal (15%).
   - Statements with no time (22%), by document part.
   - Units without statements (5%).
5. **Langfuse.** The judge's reasons on `judge:match` for WORK and EVENT. Read with
   `/api/public/v2/observations` (CLAUDE.md).
6. **Discrepancies.** Classify about 30 cases from queries #11 and #23 (with intervals)
   into three kinds:
   - the sources disagree (the graph's value: a question for a historian);
   - genuine ambiguity (needs outside sources, as a human reader would);
   - a pipeline limit, where the text had the information.

Output: a gap table (gap, evidence, count, fix, cost, test) appended to this file. Then
fix, or declare each gap a limitation with its count.

## 3. The triple method, redesigned for a fair comparison

The author's requirements: a full-corpus triple run comparable to v3, with the same
per-document inventory and alignment and prompts in the same spirit, but with the output
constrained to subject, predicate, and object or null. Keep its token cost reasonable.

Recommended design: **the triple method is the document-graph contract restricted to two
arguments.**

- **Shared with v3, unchanged:** the corpus texts, segmentation, numbered units, computed
  provenance, mechanical checks, alignment (`EntryAligner` per inventory entry,
  `NormalizedPredicateAligner`, with the fixes from section 1), and the loader.
- **Step 1 (inventory): reuse the paired v3 run's inventories as they are.** The two graphs
  then differ *only* in step 2, which is the controlled comparison, and the inventory is not
  paid twice. In corpus-v3-01, inventories cost USD 1.28 of the 4.24, statements 2.73 and
  retries 0.24.
- **Step 2 (triples), per unit:**
  - `sujeto`: an inventory id or a literal copied from the unit;
  - the predicate: normalized (infinitive, active voice), carrying the preposition that
    introduces the object when there is one («nacer en»), since a triple has nowhere else
    to put it;
  - `objeto`: an id, a literal, or null.

  Keep time and confidence as in v3: they are not structure, and dropping them would make
  the temporal metrics unfair. A sentence with more participants becomes several triples,
  following the usual practice. The prompt states that practice plainly; it must not be a
  deliberately bad baseline. Write the rule down for the report.
- **Written in the v3 graph schema** (`Statement` with `ARG` roles `sujeto` and `objeto`
  only), with the run marked as triples in its metadata (`run.method` or a contract flag).
  `metrics.py`, `eval_links.py`, the queries, snapshots and the application then work on
  both graphs unchanged. The old v2 triple code (schema 2, `SUBJECT`/`OBJECT`, `pilot-v2-01`,
  build C) stays as history and is not extended.
- **Contract checks:** at most two arguments, no roles other than `sujeto`/`objeto`, the
  same literal and id checks. A test loads a triple run next to a v3 run.
- **A zero-cost secondary baseline:** the projection of v3 statements to triples (subject
  against each other participant, the predicate plus the role; query #15). It shows how a
  triple store of the *same* facts would look. Useful in the report, but not a replacement
  for the extracted run.
- **Estimate before asking:** step 2 plus retries was about USD 3 for v3. Triples may write
  more statements per unit, and more distinct predicates mean more predicate judgments in
  alignment.

## 4. Runs after the freeze

Each run needs its own go-ahead and estimate. The `data/output/<run>/` folders, snapshots
and Langfuse sessions are named per run and never overwritten.

1. **Validation on the 60-minisite sample.**
   - Run the revised v3 on the same 60 minisites as the first `corpus-v3-01` stage, with
     the same `--around` seeds and `--size 60`.
   - Compare against snapshot `corpus-v3-01.json.gz` (60, full): routes, `eval_links`
     splits and merges, predicate clusters, cost.
   - About USD 0.4. Also try the triple method on the same 60.
2. **`corpus-v3-02`.** The whole corpus, revised v3, `deepseek-ai/DeepSeek-V4.1-Flash-1017`.
   Roughly USD 6–8 (more judge calls).
3. **The triple run on the whole corpus**, reusing `corpus-v3-02`'s inventories.
4. **One or two other extraction models** with the revised v3.
   - Keep the judge and the embeddings fixed, so the extraction model is the only variable.
   - Choose from DeepInfra's catalogue at that time: open weights, JSON-schema output, price.
   - Each new model gets an entry in `models.json`, and a pilot on the 4-minisite pilot
     (compared with `pilot-v3-01`) before any full run.

The local Neo4j Community holds one database per instance, so give each build its own
container, as `memoria-neo4j-corpus-v3-01` (Bolt 7694) has.

## 5. When to freeze

- Every gap in the table is fixed, or declared a limitation with its count.
- Each fix has a regression test from the real case: «Aurora de Chile» 1812 / 1938,
  «Pinochet», «asumir» / «reasumir» / «volver», Braulio Arenas's birth, «Revista de
  Santiago».
- Prompt and aligner versions are bumped (`params.prompt_version`, `ALIGN_PROMPT_VERSION`)
  and recorded in every run.
- `python -m pytest` passes, and `tests/test_data.py` still loads every saved run,
  corpus-v3-01 included.
- The 60-minisite validation shows the fixes working and nothing worse than corpus-v3-01
  on the same documents.
- A git tag (for example `process-final`) marks the frozen code; the runs cite it.

## 6. Practical notes

- **The corpus build's local copy.**
  - Container `memoria-neo4j-corpus-v3-01`, Bolt 127.0.0.1:7694, HTTP 7480. It needs
    Docker Desktop running.
  - Point a CLI at it with `NEO4J_LOCAL_URI` and `NEO4J_LOCAL_PASSWORD` in the environment
    (they win over `.env`).
  - Its password is kept outside the repository. If it is lost, `docker inspect` on the
    container shows `NEO4J_AUTH`, if it was set that way.
  - Never use 7687 for experiments. The test database is 7688.
- **Aura** holds the vector-free corpus-v3-01 for showing and reading, with APOC. It pauses
  when unused.
- **To continue an aligned load** you need the full snapshot with vectors,
  `data/snapshots/corpus-v3-01-991-full.json.gz` (gitignored, local only).
- **Costs measured in corpus-v3-01:**
  - extraction USD 0.77 per million characters (4.25 in all);
  - alignment about USD 1.6;
  - DeepInfra prices for DeepSeek V4.1 Flash: USD 0.098 per million uncached input
    tokens, 0.0029 cached, 0.294 output.
- `DEMO/queries/showcase.cypher` has 27 tested queries. Several of them (#11, #23, #27) are
  the starting points for the gap hunt.
