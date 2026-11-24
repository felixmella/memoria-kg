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

## 7. The gap hunt: results (2026-11-24)

Section 2 done on corpus-v3-01, offline: the snapshot `corpus-v3-01-991.json.gz` read in
Python, the 991 saved extractions, and `eval_links.py`. The judges' reasons are on
`MENTIONED_IN`, so Langfuse was not needed. Counts are from the whole corpus unless said
otherwise.

### 7.1 What the route buckets show

- **The judge is not the problem.** In samples of 25 to 30 per bucket, `judge:match` (WORK
  and EVENT under 0.85 included) had one wrong merge in 30 («revista Anthropos», Gusinde's
  journal of 1924, joined a Spanish one of 1992). `judge:new`, the vetoes and
  `new:below-threshold` read right. Given identical names with different types, the judge
  separated correctly: Chañarcillo the mine and the play, Lonquén the place and the book.
- **The failures are structural:** what the judge never sees (identical names, names under
  the floor, forms bound by one judgment), and what the extraction model leaves in a literal.

### 7.2 Gap table

| Gap | Evidence | Count | Fix | Cost | Test |
|---|---|---|---|---|---|
| G1 identical names skip the judge | No two entities share a name and type, so every homonym is one node: «El Mercurio» (72 entries, 67 exact), «Junta Militar» (32; 1924 and 1973), «Golpe de Estado» (28), «Revista de Santiago», «La Democracia» (founded 1888, 1891, 1892 and 1899) | 15,105 exact decisions across minisites | Every identical name goes to the judge as a candidate; the judge prompt says a same name is evidence, not proof, and is shown the candidate's date span and three descriptions | ≈15,000 judge calls on the corpus, ≈USD 2–3 | «Aurora de Chile» 1812 / 1938 |
| G2 names under the floor; short names in a crowded neighbourhood | «Pinochet» (nearest 0.6996); «Bello» in Bello's own minisite at 0.676, then a lieutenant Bello of 1913 joined it by name; «Alone» in 20 minisites, one node apart from Hernán Díaz Arrieta; «Valdivia» = Pedro de Valdivia vetoed against the city | 10,280 below the 0.70 floor (9,956 in 0.50–0.70) | Floor 0.50. Lexical candidates whatever their similarity: holders of the identical name, the entity `known_as` names (new optional inventory field), a fuller form of the name in the description or forms, and for names of one or two words the entities whose names contain them (most mentioned first, 3 at most) | ≈10,000 + ≈1,000 judge calls, ≈USD 2 | «Pinochet», «Alone», «Bello», «CORFO» |
| G3 a judged form binds for good | «reasumir» founded a cluster, «asumir» joined it by one judgment, then 391 «asumir» joined by the member route; «pasar» (1 judgment, 100 exact) in «convertirse en»; «cumplir» (38) in «terminar»; «llevar» (139) labelled «traer consigo»; «dictar» (159) labelled «dictaminar» | 4,948 (document, form) pairs joined a cluster they did not found; 46 labels (554 statements) are no member | Only a cluster's founding form joins it without the judge, and only while it is a member of no other cluster; every other use is judged in its document. Label = the member most statements use. Judge rule: a relation and its start, continuation, repetition or end differ | ≈5,000 predicate judge calls, ≈USD 1 | «asumir» / «reasumir» / «volver» |
| G3b clusters that mix diatheses | Forms that nearly always take a direct object joined forms that never do: «transformar» / «convertirse», «admitir» / «integrarse», «llevar a cabo» / «ocurrir», «presentar» / «salir a la luz», «destacar» / «destacarse» | 29 clusters | Veto: a predicate whose statements in the document all have an `objeto` is not offered a cluster where under 20% do, nor the reverse (clusters of 3 statements or more) | none | «llevar a cabo» / «ocurrir» |
| G4 incidental facts take the entry's date | Braulio Arenas born 1984; «El Mercurio de Santiago, creado por Agustín Edwards» dated 1908; «Tomás Cárdenas, ovejero nacido en Chiloé» born 1940; Portales «dies» in 1863 in an entry about a novel | 63 participle facts in chronologies dated with the entry's year, about a third wrong | Prompt rule (TIEMPO): a fact mentioned in passing takes the entry's date only when the text dates it | none | prompt text |
| G5 predicates that are no verb | JSON fragments («:null», «,args,») from derailed answers; nouns («huelga», «abolición»); connectives («junto con») | ≈110 not infinitive; 401 end in a marker («contar con» 70, «ser hijo de» 15) | A unit with a predicate that is not an infinitive is asked again, like a miscopied one. Markers at the end: a limitation | negligible | debris case |
| G6 thin inventories | The first inventory call returned one entity in ≈60 tokens: «La energía hidráulica en Chile» (98% of its statements without entity), «Migración campo ciudad», «Hombres proletarios» | 3 minisites (0.25 entries per 1,000 characters; median 7.5) | An inventory stretch with nothing declared before it and under one entry per 1,000 characters is asked again; the better attempt is kept | negligible | thin case |
| G7 one name, several types | Mostly legitimate (a WORK «Pablo Neruda» is de Lellis's book of 1957). The slip is systematic for awards: 569 award entries spread over OTHER 365, EVENT 141, WORK 42, ROLE 14, ORG 7 | 39 award names under more than one type, «Premio Nacional de Literatura» among them | Prompt rule: a prize, a grant or a distinction is OTHER; its award is a fact. The judge rule on «dos premios» is reworded (it split «Beca Guggenheim» 1976 / 1978) | none | prompt text |
| G8 years that disagree | Query #23 compares start years | — | Compare intervals for overlap (evaluation code) | none | metrics test |
| G9 one entity twice in an inventory | «Bello» / «Andrés Bello», «Padre Hurtado» / «Alberto Hurtado Larraín» | 43 pairs | Entries of one document that share a name or form are compared by the aligner; the judge decides | negligible | «Bello» / «Andrés Bello» |
| G10 (new) an entity inside the literal of an unloadable statement | «finalizar {sujeto: "las obras de reconstrucción del Fuerte Bulnes"}», «aparecer {sujeto: "el primer número de La Linterna del Diablo"}»: the fact is lost because the model kept the entity in a literal | 3,751 of the 11,143 statements without entity (34%); 3,123 of the 7,111 unused entries are named only inside literals | A unit with such a statement is asked again with the offending statements shown; the attempt with fewer violations is kept | ≈3,000 units asked again, ≈USD 0.5 | Fuerte Bulnes case |
| G11 (new) time left unknown where the text dates it | 38% of narrative statements have no time; samples include «al estallar la Primera Guerra Mundial» and «a los nueve años» (born 1955) | 11,984 narrative statements | Prompt rule (TIEMPO): an age or a dated event dates a fact, with `explicit=false` | none | prompt text |
| G12 (new) the predicate judge sees a useless signature | A cluster's signature is the union of every role and type seen (20+ items), cut at 10 | all clusters | Signature items are counted and shown by frequency; members shown with their counts | none | prompt test |
| G13 (new) the complement veto splits persons | «José de San Martín» vetoed against «San Martín»: the «de» of a person's name read as a link. Candidates by name make the case common («Valdivia» / «Pedro de Valdivia») | 1 in corpus-v3-01 | No complement veto between two persons | none | «Valdivia» |

### 7.3 What `eval_links.py` says, read closely

- **Splits.** The top of the "same page, different entities" list is link spans wider than
  the entity: the editors link «Escuela de Derecho de la Universidad de Chile» to the
  university's page. They barely move the rates: over the links more than half of whose
  content words are in the entry's name (8,705 of 8,997 reached; `eval_links.py` now
  reports them), 79% of the pages linked from several minisites are whole (883 of 1,111) and
  85% of the pairs. The splits that remain are name variants («Armando Rubio» / «Armando
  Rubio Huidobro», «Sub-terra» / «Sub Terra»), pseudonyms («Omer Emeth» / «Emilio Vaisse»)
  and the same name under two types: G2 and the judge's territory.
- **Wrong merges.** "One entity, different pages": 412, of which 341 with tight links. Most
  are one entity with two pages (a minisite and an article about the same person). The
  genuine ones are same-titled periodicals of different years («Revista Chilena» 1875 and
  1917, «La Mujer» 1877 and 1897, «Revista de Santiago»): G1.
- **For the report:** `eval_links.py` should report the tight figures next to the raw ones.

### 7.4 Discrepancies (section 2, item 6)

30 one-time events (birth, death, founding, creation) whose dated statements do not overlap,
of 91 such entity-events in the corpus:

| Kind | Cases | Examples |
|---|---|---|
| The sources disagree | ≈13 | Manquilef born 1877 or 1887 and Melfi 1889 or 1892 (each minisite with itself); FECH 1906 / 1907; Editorial Rapa Nui 1945 / 1946; Pedro Lemebel 1952 / 1955 |
| Genuine ambiguity | ≈4 | ENDESA 1943 / 1944 from vague sentences; Calbuco 1598–1602 |
| A pipeline limit | ≈13 | Homonyms joined by name («La Democracia», «El Trabajo», «La Hora», two missions of Loreto): G1. A date borrowed from the entry (Portales, Arenas, Cuccini): G4. Extraction slips (Cori's death dated by an earlier sentence) |

So about half of what reads as disagreement is the graph's value (a question for a
historian), and most of the pipeline share is what G1 and G4 fix.

### 7.5 Limitations declared, with their counts

- Statements without entities stay unloaded (11,143, 19%), except those G10 recovers.
- A normalized predicate ending in a marker (401, 0.7%), such as «contar con».
- Polysemy of a single founding form («llevar», «pasar» keep all their senses in their own
  cluster). G3 stops a form from carrying a sense into another cluster; it does not split
  a form's own senses (open decision 3).
- Misspelled predicates the infinitive check accepts («nombar», «perteneser»): a handful.

## 8. Decisions taken in the revision (2026-11-24)

The author left these to judgement ("treat the plans as suggestions"); each is recorded with
the evidence that settled it, so the report can state it.

### 8.1 The exact route: every identical name goes to the judge

- **Chosen: (a), judge all identical names**, as a candidate with the same standing as any
  other. Not (b), the risky ones only.
- **Why not (b).** The proposed risk signals do not separate the cases. Descriptions whose
  years differ by more than 15 flag 766 of the 15,105 exact joins across minisites, and in a
  sample of 30 most were right (a city described by two different events in its history);
  the wrong ones («El monje», the poem and the film; the juntas of 1924 and 1973) were not
  where the types or the years pointed. Single words and the types WORK, EVENT, ORG and
  OTHER cover more than half of the joins anyway.
- **Why (a) is safe.** Given identical names with different types, the judge separated
  correctly in a sample of 15 (Chañarcillo the mine and the play, La Tirana the feast and
  the book, Arauco the province and the publisher). The prompt now says a same name is
  evidence, not proof, and shows the candidate's date span. Cost: about 15,000 more calls on
  the corpus, USD 2–3.
- **What else changed with it:** candidates by name (G2), a floor of 0.50, entries of one
  document that share a form are compared (G9), and a resumed load keeps its recorded
  decisions instead of re-aligning them. The triple path of the v2 builds keeps its exact
  route: those builds are history.

### 8.2 The predicate-sense policy: a judgment binds its document, not the form

- **Chosen:** only the founding form of a canonical predicate joins it without the judge,
  and only while no other canonical predicate holds it. Every other use of a form is judged
  in its document, with each cluster that holds the form offered. A canonical predicate is
  named after its most used member; the model writes only its definition.
- **Plus a deterministic veto (diathesis):** a predicate whose statements in the document all
  take an `objeto` is not offered a cluster where under a fifth do, nor the reverse. The
  plan's definition of "same" already required roles that correspond; 29 clusters broke it.
- **Not chosen:** keying membership by form plus signature. Signatures are noisy (a union of
  20+ items per cluster in corpus-v3-01), so the key would fragment synonyms, and "covered by
  the signatures seen so far" converges to "always" as a cluster grows.
- **Aspect verbs** («comenzar a», «volver a», «dejar de»): kept as written, as prompt v3 does.
  They are 414 statements (under 1%); stripping them would need a new field and loses what
  the text asserts. The judge rule says a relation and its start, continuation, repetition
  or end are not the same relation («elegir» / «reelegir»).
- **Accepted limitation:** a founding form keeps all its own senses («llevar», «pasar»).
- Cost: about 5,000 more predicate calls on the corpus, USD 1.

### 8.3 The triple method

- **As section 3 designed it**, with one adjustment for fairness: the voice follows each
  triple's own subject, so a passive without an agent takes the affected participant as its
  subject («ser elegido presidenta de»). With an active predicate the triple would have no
  subject, and «es elegida presidenta de la Sociedad» would lose the link between its two
  participants, which no reasonable triple extractor does.
- The answer has its own schema (`sujeto`, `predicate`, `objeto`), so the model cannot write
  a third participant; it is stored as a statement with those two roles.
- Step 1 is the paired run's step 1 (its `origin == "inventory"` entries), checked again
  against the same texts; what the paired run's step 2 added is not given.
- `batch.py --triples-from <run>`; method `document-triples`, prompt `triples-v4`.

## 9. Validation and the freeze checklist (2026-11-24)

The validation of section 4.1 is in `data/output/EXPERIMENTS.md`, "The revised process": the
60 minisites realigned from corpus-v3-01's own extractions (`realign-v4-60`, which isolates
the aligner), extracted and aligned anew (`validation-v4-60`), and as triples
(`validation-triples-60`), plus two focused checks (`validation-v4-g4`,
`validation-v4-correction`) and a judge replay. About USD 2.1 in all.

What it showed, in short:

- **Alignment.** Homonyms are kept apart (0 → 7 names on the same extractions: the juntas
  of 1810 and 1932, of 1924 and 1973; a president and his son); «Pinochet» joins the
  dictator; «asumir» is its own predicate; no label is a non-member; editors' links 89% →
  91% of pairs and 80% → 83% of pages, with no more candidate wrong merges (34).
- **Extraction.** Statements lost to literals 340 → 49, unloadable statements 953 → 666,
  narrative statements without time 437 → 327, at +9% cost; 322 more statements in the
  graph (+11%).
- **Triples**, from the same inventories: 5,363 triples for 4,041 statements, none with
  more than two participants against 29%; twice the normalized predicates (1,820 against
  936) and 60% more canonical ones (1,035 against 645); more facts unanchored in time (13%
  against 9%); entity alignment as good (91% of pairs, 84% of pages).
- **Found and fixed during the validation:** prompts that changed inside a document defeated
  the judge look-ahead (800dd83); the literal correction sometimes replaced a phrase by its
  entity (192bef8); the judge split long-lived parties by era (dfa6c34).

The checklist of section 5:

| Criterion | State |
|---|---|
| Every gap fixed or declared a limitation, with its count | Done: the gap table (7.2) and the limitations (7.5) |
| A regression test from each real case | «Aurora de Chile» 1812 / 1938, «Pinochet», «Alone», «Bello», «CORFO», «asumir» / «reasumir» / «volver», «llevar a cabo» / «ocurrir», «Valdivia», the Fuerte Bulnes literal, the thin inventory: in the tests. Braulio Arenas's birth and the incidental dates are prompt rules: shown by `validation-v4-g4` |
| Prompt and aligner versions bumped and recorded | `prompt_version` v4 (triples-v4), `ALIGN_PROMPT_VERSION` v4 |
| `python -m pytest` passes; `test_data.py` loads every saved run | Yes, corpus-v3-01 and the validation runs included |
| The 60-minisite validation shows the fixes and nothing worse | Yes, with the three corrections above applied after it |
| A git tag marks the frozen code | Proposed `process-final`, for the author to set after reading this |

Projected for the final runs, from the validation's costs scaled to the corpus (the judge's
share grows with the graph, so these lean high):

| Run | Extraction | Alignment |
|---|---|---|
| `corpus-v3-02` (v4, DeepSeek V4.1 Flash) | ≈ USD 4.6 | ≈ USD 5–6 |
| the triple run from its inventories | ≈ USD 3.8 | ≈ USD 6–8 |
| each other extraction model | ≈ USD 4–6 | ≈ USD 5–6 |
