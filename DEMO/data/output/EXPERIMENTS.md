# Extraction runs

**Reading this file.** It records every run and build in the order they were made, from the
first triple runs (September 2026) to the final graphs (November 2026).
- **The final results:** start with "The evaluation" (2026-11-25). Its steps 1 to 4 compare
  the extraction models, the judges and the two structures, and build the two final graphs of
  the corpus. Step 4 compares them with the first full run.
- **Before the final runs:** "The corpus" describes that first full run, `corpus-v3-01`, and
  "The revised process" and "The freeze review" what changed after it.
- **How the tables are made:** "How the evaluation's numbers are made" says which tool makes
  each one.
- **The development:** the sections before "The corpus" record the move from triples to the
  document graph and from OpenAI to open-weight models.

The runs up to build-02 used OpenAI models (`gpt-*`), which the project no longer uses; they
stay as the record of that stage. Runs from `local-test-4b` on use open-weight models.

One folder per named run (`python run.py ... --output-dir data/output/<name>`). Every JSON
records its own method, model, parameters and Langfuse trace id; this table is the index.
Costs are the Langfuse totals of each run's trace. Prompt `v1` means the run predates
`prompt_version` being recorded (commit c318a04, 2026-09-22).

"Unanchored" is the share of triples whose time is `unknown` or `atemporal`. It measures
shape, not correctness: it is how the gpt-5.6-luna temporal regression showed up, but a low
value does not by itself mean the dates are right.

`legacy-v1/` holds the first-stage (2026-1) outputs, 434 triples, in the pre-contract
format: they do not load as `DocumentExtraction`.

## Method and model comparison, 2026-09-03/04

| Folder | Article | Method | Model | Params | Triples | Unanchored | Cost USD |
|---|---|---|---|---|---|---|---|
| `luna` | Pedro Aguirre Cerda ¹ | unit-context | gpt-5.6-luna | | 79 | 28% | 0.034 |
| `luna-seq` | Pedro Aguirre Cerda ¹ | sequential-state | gpt-5.6-luna | chunk 2000 | 80 | 39% | 0.016 |
| `luna-whole` | Pedro Aguirre Cerda ¹ | sequential-state ² | gpt-5.6-luna | chunk 999999 | 68 | 28% | 0.012 |
| `ctrl-54` | Pedro Aguirre Cerda | unit-context | gpt-5.4 | | 67 | 6% | 0.173 |
| `ctrl-54-seq` | Pedro Aguirre Cerda | sequential-state | gpt-5.4 | chunk 2000 | 65 | 3% | 0.133 |
| `terra-seq` | Pedro Aguirre Cerda | sequential-state | gpt-5.6-terra | chunk 2000 | 69 | 20% | 0.140 |
| `m1` | Gabriela Mistral | unit-context | gpt-5.6-luna | | 149 | 28% | 0.068 |
| `m3` | Gabriela Mistral | sequential-state | gpt-5.6-luna | chunk 2000 | 127 | 25% | 0.025 |
| `m3-1000` | Gabriela Mistral | sequential-state | gpt-5.6-luna | chunk 1000 | 139 | 26% | 0.034 |
| `m3-500` | Gabriela Mistral | sequential-state | gpt-5.6-luna | chunk 500 | 154 | 19% | 0.044 |
| `m4` | Gabriela Mistral | whole-article | gpt-5.6-luna | | 89 | 19% | 0.013 |
| `m4g` | Gabriela Mistral | whole-article | gpt-5.6-luna | 1 gleaning | 128 | 21% | 0.022 |
| `boxeo-unit-context` | El boxeo en Chile | unit-context | gpt-5.6-luna | | 60 | 13% | 0.021 |
| `boxeo-2000` | El boxeo en Chile | sequential-state | gpt-5.6-luna | chunk 2000 | 42 | 19% | 0.010 |
| `boxeo-500` | El boxeo en Chile | sequential-state | gpt-5.6-luna | chunk 500 | 51 | 29% | 0.016 |
| `boxeo-whole-article` | El boxeo en Chile | whole-article | gpt-5.6-luna | | 40 | 5% | 0.008 |
| `terra-m1` | El boxeo en Chile | unit-context | gpt-5.6-terra | | 54 | 13% | 0.161 |
| `terra-m3` | El boxeo en Chile | sequential-state | gpt-5.6-terra | chunk 2000 | 39 | 18% | 0.096 |
| `terra-m4` | El boxeo en Chile | whole-article | gpt-5.6-terra | | 48 | 19% | 0.097 |

All prompt `v1`. ¹ On the pre-rename input `Pedro_Aguirre_Cerda_Memoria_Chilena.txt`
(5,074 chars; the current file has 4,994), so their provenance can no longer be checked
against an input in the repo. ² A whole-article run emulated as one sequential chunk, before
the `whole-article` method existed.

What these runs established:

- **gpt-5.6-luna loses temporal grounding.** On Pedro Aguirre Cerda, 28% of luna's triples
  have no temporal anchor against 6% for gpt-5.4 (`luna` vs `ctrl-54`). It also drops
  concrete details and shortens canonical names.
- **The new contract, prompt and segmentation are not the cause.** gpt-5.4 through them
  (`ctrl-54`) reproduces the first stage's quality with no contract anomalies.
- **On gpt-5.4, sequential-state costs 23% less than unit-context** (`ctrl-54-seq` vs
  `ctrl-54`) with similar triple count and anchoring. With prompt caching, the O(n²) input
  term is only ~$0.04 of unit-context's $0.17; output tokens are most of the bill.
- **Smaller chunks extract more and cost more.** On Gabriela Mistral with sequential-state,
  chunks of 2,000, 1,000 and 500 characters gave 127, 139 and 154 triples for USD 0.025,
  0.034 and 0.044 (`m3`, `m3-1000`, `m3-500`), approaching unit-context's 149 for 0.068
  (`m1`); on *El boxeo*, 42 triples at 2,000 and 51 at 500.
- **A gleaning pass adds a lot**: whole-article on Mistral went from 89 to 128 triples (+44%)
  with one gleaning, for USD 0.013 against 0.022 (`m4`, `m4g`).
- **gpt-5.6-terra was not worth its price**: on *El boxeo* it cost 6 to 12 times luna's for
  similar counts (54, 39 and 48 triples against 60, 42 and 40) and no better time anchoring,
  and on Pedro Aguirre Cerda it anchored less than gpt-5.4 for about the same cost
  (`terra-seq` 20% unanchored, USD 0.140; `ctrl-54-seq` 3%, 0.133).

## Builds

| Folder | Contents | Extraction | Graph |
|---|---|---|---|
| `build-01` (2026-09-22) | Pedro Aguirre Cerda, González Videla, Juan Antonio Ríos (narrative + chronology), El boxeo en Chile (narrative) | gpt-5.4, prompt v2; narratives sequential-state (chunk 2000), chronologies unit-context with the narrative as context | snapshot `data/snapshots/build-01.json.gz`; judge gpt-5.4 |
| `build-02` (2026-10-08) | the same seven files, re-aligned (no re-extraction; graph only; no folder of its own) | build-01's | snapshot `data/snapshots/build-02.json.gz`; judge **gpt-5.4-mini**; aligner after the review fixes |
| `build-deepinfra-01` (2026-11-16) | build-01's seven files | deepseek-ai/DeepSeek-V4.1-Flash-1017 on DeepInfra, thinking off, prompt v2; same methods as build-01 | two graphs from the same extractions, same judge (the extraction model): snapshot `data/snapshots/build-deepinfra-01.json.gz` with embeddings Qwen/Qwen3-Embedding-8B, and `build-deepinfra-01-bge.json.gz` with BAAI/bge-m3 |
| `build-local-01` (2026-10-20) | build-01's seven files plus Carlos Ibáñez del Campo (narrative + chronology) | qwen3.5-text:9b on a local Ollama, thinking off, prompt v2; same methods as build-01 | snapshot `data/snapshots/build-local-01.json.gz`; judge qwen3.5-text:9b; embeddings bge-m3 |

build-01 cost USD 1.72 in Langfuse session `build-01`: extraction 0.83, alignment 0.84,
predicate redefinition 0.06. Its alignment contradictions (the silver medal merged into the
bronze one, converse predicates merged) were fixed after it, in the aligner; the build itself
predates those fixes.

build-02 re-aligned build-01's extractions with the fixed aligner, in build-01's load order
and grouping, for USD 0.31 (session `build-02`). Two things changed at once, the aligner and
the judge model (gpt-5.4 → gpt-5.4-mini, for budget), so differences are not attributable to
either alone. Observed:

- **The targeted defects are gone.** No statement is lost (363 of 363); "venciendo la
  candidatura interna de" and "iniciada por" are judged `inverse` and kept apart; every source
  carries its URL. The judge answered `inverse` 12 times in all.
- **The cheaper judge merges much more, with clear contradictions.** 89 merged entity names
  against 57, 216 entities against 248; 14 statements with the same entity as subject and
  object against 3 (12 flagged in `alignment_anomalies`). Among the merges: "gobierno de
  Gabriel González Videla" into "gobierno de Pedro Aguirre Cerda"; "gobierno de Juan Antonio
  Ríos" and "política del antecesor de Juan Antonio Ríos" into Juan Antonio Ríos; "Carlos
  Dávila" into the junta he presided; "boxeo chileno" into "logros internacionales del boxeo
  chileno"; the bronze and silver medals both into "medallas obtenidas por Chile en ...
  Melbourne". The pattern is an entity merged with something about it.
- Labelling sheets: `data/audit/build-01-alignment.csv` (gpt-5.4) and
  `data/audit/build-02-alignment.csv` (gpt-5.4-mini) measure judge precision per tier.

## Open-weight models

build-local-01 is the first build without OpenAI: extraction, judge and embeddings all ran on
a local GPU through Ollama, at no cost (Langfuse session `build-local-01-9b`). Its graph has
161 entities, 152 predicates and 279 statements from 280 triples. It was a test that the
pipeline runs end to end on an open-weight model, not a quality build, and it has not been
audited. What the saved files show without reading the triples:

- **Temporal grounding is much weaker than gpt-5.4's.** 52% of the triples are unanchored
  (per file, 23% to 86%).
- **The contract is violated often.** 365 anomalies are recorded over the 280 triples; no call
  failed.
- **The judge sometimes answers with a key it was not shown.** 12 decisions took the
  `judge:invalid-key` route, which creates a new node instead of merging.

`local-test-4b` is the same nine files extracted with qwen3.5:4b (thinking off), extraction
only, as a first check of the local setup: 265 triples, 27% unanchored, 308 anomalies
(Langfuse session `build-local-01`, despite the name).

These graphs embed with bge-m3 (1024 dimensions). The same model is served by DeepInfra as
`BAAI/bge-m3`, the embedding model from here on; build-01 and build-02 hold 1536-dimension
embeddings and cannot be extended.

### build-deepinfra-01: the pipeline end to end on DeepInfra

The first build on a hosted open-weight model, made to check that every stage works through
the new endpoint: extraction, embeddings, both judges, redefinition, snapshot. It is not a
quality build and has not been audited. Everything cost about USD 0.20, failed attempts
included (computed from token counts at USD 0.098 and 0.294 per million input and output
tokens; Langfuse does not price these models).

Langfuse sessions: extraction `build-deepinfra-01`; loads `build-deepinfra-01-load-qwen` and
`build-deepinfra-01-load-bge`. The first attempts at loading aborted (see below) and left
partial load traces in `build-deepinfra-01`, `build-deepinfra-01-bge` and
`build-deepinfra-01-bge-m3`; ignore the `graph-load` traces of those three.

**Extraction against build-01** (same files, methods and prompt; the model is the only
change):

| | build-01 (gpt-5.4) | build-deepinfra-01 (DeepSeek V4.1 Flash) |
|---|---|---|
| Triples | 363 | 292 |
| Units with at least one triple | 143 | 140 |
| Unanchored | 4% | 16% |
| Contract anomalies | 16 | 44 |
| Mentions typed OTHER | 16% | 7% |
| Predicates ending in a preposition | 65% | 53% |
| Failed calls | 0 | 0 |
| Cost USD | 0.83 | about 0.03 |

- Schema-constrained output works: every call returned a valid answer.
- The provider's prompt cache works for this model: 51% of the input of the Pedro Aguirre
  Cerda narrative and 61 to 85% of the chronologies' was served from cache.
- Fewer triples per unit, not fewer units. Two files carry most of the difference: the Pedro
  Aguirre Cerda narrative (41% unanchored against 0%) and *El boxeo en Chile* (24 triples
  against 62).
- **The model misspells names it copies**: "Gabrel Gonzales Videla", "Gabril González
  Videla", "Juen Antonio Ríos", "Persida Aguirre Cerda", and a surname the text does not
  contain ("Juan Antonio Ríos Emparter"). The judge merged them back, but each is a judge
  call and a chance to split an entity.
- It also joins coordinated entities into one name ("Juan Ríos Ide; Carlos Ríos Ide;
  Fernando Ríos Ide", "Arauco; Malleco; Cautín"), which prompt v2 forbids.

**Alignment.** The first loads aborted: about one predicate-judge call in seven never finished
its answer and ran to the output limit, and judge calls were not guarded. Under
schema-constrained output the model, right after copying a candidate's hexadecimal key,
sometimes emits whitespace without end or keeps extending the key. Judge and redefinition
calls are now capped at 1,024 output tokens, asked a second time when they fail, and a
judgment that still fails creates a new node with route `judge:error` instead of aborting.
With that, both loads completed. The underlying defect remains: runaways were about half of
the judge's output tokens, and an over-long key that does terminate is read as
`judge:invalid-key`.

| | build-02 (gpt-5.4-mini judge) | Qwen3-Embedding-8B | bge-m3 |
|---|---|---|---|
| Statements | 363 | 292 | 292 |
| Entities | 216 | 199 | 192 |
| Predicates (used once) | 153 (82) | 163 (114) | 175 (116) |
| Decisions that reached the judge | 340 | 443 | 392 |
| Created below the similarity floor | 222 | 36 | 87 |
| Names merged into another entity | 87 | 36 | 43 |
| Entities in more than one minisite | 26 | 16 | 19 |
| Self-loops (by merging) | 14 (12) | 7 (1) | 7 (1) |
| Type-crossing merges | 31 | 21 | 22 |
| `judge:error` / `judge:invalid-key` | 0 / 1 | 6 / 2 | 8 / 2 |
| Snapshot size | 2.5 MB | 6.6 MB | 3.2 MB |

build-02 is not a like-for-like column: its extractions and judge are different.

- **The two embedding models give graphs of similar quality.** Each has a few questionable
  merges the other avoids (Qwen: "Premio Nobel de Literatura" into "otorgamiento del Premio
  Nobel de Literatura a Gabriela Mistral"; bge-m3: "Congreso Nacional de Chile" into
  "Congreso Pleno de Chile", "radicalismo" into "Partido Radical").
- **Qwen3-Embedding-8B scores unrelated names high** (median similarity between any two of
  build-01's 303 names is 0.52, against 0.31 for bge-m3; "Pedro Aguirre Cerda" against
  "Gabriel González Videla" is 0.98 against 0.49). The 0.50 floor therefore filters almost
  nothing, and 13% more decisions go to the judge. Its vectors are 4096-dimensional, the
  most a Neo4j vector index accepts, and double the snapshot.
- **This judge merges much less than gpt-5.4-mini did**, and both graphs avoid most of
  build-02's catalogued wrong merges. Whether it under-merges has not been measured.
- The floors (0.50, 0.55) were not recalibrated for either model.

## Document-graph extraction (schema version 3)

Runs of `--method document-graph` (prompt `v3`): one JSON per minisite, narrative and
chronology together, holding an entity inventory and statements with roles
(`extraction/docgraph.py`). They are read through `extraction/reader.py`; `load.py` does not
load them yet.

| Folder | Minisite | Model | Params | Entities | Statements | Units with statements | Cost USD |
|---|---|---|---|---|---|---|---|
| `dev-v3-smoke` (2026-11-16) | synthetic sample (narrative only) | DeepSeek V4.1 Flash, thinking off | range 2000 | 16 | 22 | 16 of 17 | 0.002 |
| `dev-v3-smoke` | Carlos Ibáñez del Campo (narrative + chronology) | same | range 2000, 1 retry round | 42 | 99 | 46 of 46 | 0.009 |
| `dev-v3-01` (2026-11-16) | Carlos Ibáñez del Campo | same, temperature 0 | range 2000, inventory 8000, 1 retry round | 44 | 86 | 44 of 46 | 0.005 |
| `dev-v3-01` | Gabriela Mistral (narrative + chronology) | same | same | 225 | 214 | 117 of 119 | 0.016 |

Costs are computed from the token counts in `run.calls` at USD 0.098 and 0.294 per million
input and output tokens (Langfuse session `dev-v3-smoke`).

`dev-v3-smoke` is the first run of the method, made to check that DeepInfra accepts the v3
answer schemas. It is not a quality run: the prompt has not been adjusted, and Carlos Ibáñez
del Campo is a development document, not a pilot one. What it shows:

- **The schemas are accepted and followed.** Nine calls, none failed, no item failed
  validation. Two units the model skipped (44 and 45 of Ibáñez) were answered on the retry.
- **The prompt cache works across the statements calls**: 87% of the Ibáñez input was served
  from cache (38,528 of 44,127 tokens).
- **Output is 17,057 tokens for 7,184 source characters** in Ibáñez. A range of 2,000 source
  characters needed up to 4,502 output tokens, so the default cap of 8,192 holds with this
  range size but leaves little room to enlarge it.
- **25 of the 99 Ibáñez statements have no entity** (`no_entity_argument`), all in the
  narrative: their participants are unnamed groups and abstractions ("los militares", "la
  inflación", "las reformas electorales"). They would not be loaded.
- **13 of its 42 inventory entries are cited by no statement** (`entity_unused`). Most were
  swallowed by a literal instead of becoming an argument: "la expropiación del periódico La
  Nación", "la misión militar en El Salvador", "oficial del Estado Mayor". The rule that
  splits such a phrase (plan 5.5, row 4) is the one the model follows least.
- **Passives without an agent are written two ways.** The chronology mostly gets them right
  (`ascender {objeto: Ibáñez, a: "capitán de Ejército"}`, `derrotar {sujeto: Juan Antonio
  Ríos, objeto: Ibáñez}`), but across the two documents "fue elegido" and "es electo" put
  the person elected as `sujeto` three times out of four, and "es electo" is normalized once
  to `elegir` and once to an invented `electar`.
- **The inventory splits one office in two**, because the text spells it two ways:
  "Ministro de Interior" and "Ministro del Interior".
- Other mechanical anomalies are rare: one literal not in its unit, one copied predicate not
  in its unit, one normalized predicate ending in a marker (`llevar a`).

### dev-v3-01: the development set with the adjusted prompt

The two development minisites after adjusting prompt v3 on Carlos Ibáñez del Campo (four
runs, Langfuse session `dev-v3-tuning`, outputs not kept) and checking it on Gabriela
Mistral. `python metrics.py data/output/dev-v3-smoke data/output/dev-v3-01` compares them.
The prompt is frozen here for the pilot; a change after reading pilot outputs is a new
prompt version.

What changed in the prompt, each for a defect read in `dev-v3-smoke`:

- A passive without an agent has no `sujeto` and its patient is the `objeto`, with an
  example. "Fue elegido" and "es electo" are now `elegir {objeto: ...}` every time.
- A fact in which no entity takes part is not extracted. Statements without any entity went
  from 25% to 14% in Ibáñez (9% over both documents).
- A literal does not contain an inventory entity, drops the preposition that introduces it,
  and is never a pronoun or a relative.
- Auxiliaries that do not change the fact are dropped ("debió renunciar" is `renunciar`); a
  negated fact keeps its "no" in the predicate.
- An entity the text spells two ways is one entry with both forms.

What the runs showed about the method:

- **A long minisite's inventory does not fit one answer.** Gabriela Mistral's reached
  DeepInfra's limit of 16,384 output tokens unfinished. The inventory is now asked for by
  stretches of 8,000 source characters, each call seeing what the earlier ones declared;
  shorter minisites still take one call.
- **The model sometimes misspells what it copies, from some point of an answer to its end**:
  "Unibersidad de Florencia", "Pabro Neruda", "Santiado", `fayeser` for "Fallece". It happened
  in one or two calls of most runs, in different calls of otherwise identical runs, with and without
  temperature 0 and with the repetition penalties set to neutral, so it is not something the
  request controls. The checks catch it (`name_not_in_document`, `literal_not_in_unit`,
  `predicate_text_not_in_unit`), and the method now treats such an answer as failed and asks
  again. In this run it happened once (unit 36 of Ibáñez) and the retry was clean. This is the
  same defect `build-deepinfra-01` showed in triples, where nothing detected it.
- **Cost is output.** DeepInfra bills cached input at about 3% of the input price, and 96% of
  the input of these runs was cached, so the two minisites cost USD 0.021 together, of which
  0.019 is output tokens.

What is still wrong after the adjustment, measured over both documents:

- 40 of 300 statements (13%) keep an inventory entity inside a literal ("la expropiación
  del periódico La Nación"), and 62 of 269 entries (23%) are cited by no statement. The model
  often writes the noun as a literal and raises its complement (`ascender {a: "capitán", de:
  Ejército}`) where the rule moves the noun into the predicate: it follows the alternative
  of the plan's open decision 1 more readily than the rule.
- Markers are sometimes invented where the text has none: `en` for an apposition ("Nueva
  York, Estados Unidos"), `a` for an indirect object the text gives as a pronoun ("se le
  otorga"). `marker_not_in_unit` catches these (5 in Mistral).
- A fact is sometimes split in two statements that share the verb, each with one complement.

### pilot-v3-01 and pilot-v2-01: the pilot, extraction side

The four pilot minisites (Pedro Aguirre Cerda, Gabriel González Videla, Juan Antonio Ríos,
*El boxeo en Chile*; 21,712 source characters, 146 units) extracted twice with
`deepseek-ai/DeepSeek-V4.1-Flash-1017` at temperature 0:

- `pilot-v3-01`: `--method document-graph`, prompt v3 as frozen in `dev-v3-01`. USD 0.021 as
  reported per call (135,628 input tokens, 79,232 of them cached; 51,155 output).
- `pilot-v2-01`: the triple baseline with the same sampling (`build-deepinfra-01` used the
  endpoint's defaults): narratives by `sequential-state`, chronologies by `unit-context`.

`python metrics.py data/output/pilot-v2-01 data/output/pilot-v3-01`:

| Indicator | Triples (v2) | Document graph (v3) |
|---|---|---|
| Items | 296 triples | 240 statements |
| Units with at least one item | 141 | 137 of 146 |
| Items with three or more participants | 0 (a triple has two) | 78 (32%) |
| Distinct predicates | 217 | 126 |
| Predicates that are only a connective | 4 | 0 |
| Predicates ending in a preposition | 182 (61%) | 1 |
| Mentions typed OTHER, narratives / chronologies | 6% / 3% | 2% / 3% |
| Distinct entity names | 222 | 108 in statements, 142 in inventories |
| Names that contain another name | 64 | 5 |
| Items without a time anchor | 41 (14%) | 7 (3%) |
| Output characters per source character | 6.2 | 6.1 |
| Items with an anomaly | 58 (20%) | 30 statements (12%), 41 entries (26%) |

Against the acceptance criteria of the plan (section 13):

- **Reference cases** (section 6). Obtained: 3 (first degree), 6, 8 (`rivalizar {sujeto, con,
  por: "el liderazgo", de: Partido Radical}`), 9 (two `nombrar` statements, Francia 1939 and
  Portugal 1940), 10 ("Fernandito" resolved to Antonio Fernández), 11 (recorded with
  `no_entity_argument`, not loaded). Cases 1 and 2 agree in predicate and roles, but the
  office is a literal (`atributo: "embajador"`), not an entity. Partly: 4 ("Don Tinto" is an
  entity typed OTHER), 7 (the degrees are one literal). Not obtained: 3b (`titularse de
  abogado`, the noun went into the predicate) and 5 (the Nobel prize and Gabriela Mistral
  stay inside one literal).
- **Negative tests**: none appears. No "figura de…" or "viñas" entry, the two December dates
  are two statements, no predicate is only a connective. One normalized predicate ends in a
  marker.
- **Covered units drop by four** (137 against 141), so that criterion is not met. 27
  statements (11%) have no entity and are not loaded; the prompt now tells the model not to
  write such facts, which also removes units the triples covered with a generic subject.
- **Copy anomalies** after retries: none (`literal_not_in_unit`, `marker_not_in_unit`,
  `predicate_text_not_in_unit` all 0). Seven answers were detected as miscopied and all
  seven retries were clean.
- **Still wrong**: 38 inventory entries (24%) cited by no statement, and 27 statements (11%)
  keep an inventory entity inside a literal: the same two defects as the development set.
- **Stability** (`pilot-v3-01-repeat`, *El boxeo en Chile* extracted again, USD 0.003): the
  two inventories are identical (28 names). 16 of the 17 and 18 units with statements are
  shared, 18 of 22 and 25 unit-and-predicate pairs, and 13 statements are written identically.
  Temperature 0 does not make the runs equal.
- **Not reviewed by hand**: the marker sample, the entity and literal sample, and the 15
  multi-participant units of Pedro Aguirre Cerda one by one.

Cost projected to the corpus: USD 0.005 per pilot minisite and 0.016 for a long one
(Gabriela Mistral), so the extraction of 991 minisites is on the order of USD 5 to 10.

### The pilot graphs: build C (`pilot-v2-01`) and build D (`pilot-v3-01`)

Both extractions aligned with the same judge (`deepseek-ai/DeepSeek-V4.1-Flash-1017`) and
embeddings (`BAAI/bge-m3`), floors 0.50 (entities) and 0.55 (predicates), each into an empty
database of its own; snapshots in `data/snapshots/pilot-v2-01.json.gz` and
`pilot-v3-01.json.gz`, Langfuse sessions `pilot-v2-01-load` and `pilot-v3-01-load`.

- **Build C**: the triples of `pilot-v2-01` with `load.py --align --aligner corrected` (the
  vetoes, numbered judges and member-embedding predicate matching, one decision per mention).
- **Build D**: the document graphs of `pilot-v3-01` (one decision per inventory entry).

`python metrics.py data/snapshots/build-deepinfra-01-bge.json.gz
data/snapshots/pilot-v2-01.json.gz data/snapshots/pilot-v3-01.json.gz`; the first column is
the earlier triple build with the first aligner, for the effect of the corrections alone
(its extraction used the endpoint's default sampling, so it is not the same triples).

| Indicator | build-deepinfra-01 (first aligner) | C: triples, corrected | D: document graph |
|---|---|---|---|
| Statements | 292 | 296 | 213 |
| Entities | 192 | 209 | 106 |
| typed OTHER | 23 (12%) | 21 (10%) | 5 (5%) |
| in more than one minisite | 19 | 14 | 13 |
| Names merged into another entity | 43 | 21 | 2 |
| Type-crossing merges | 22 | 10 | 0 |
| Entity decisions that reached the judge | 181 | 151 | 44 |
| stopped by a veto | - | 20 | 4 |
| judge matches | 55 | 25 | 2 |
| Predicates | 175 | 168 | 96 |
| with several members | 41 | 33 | 10 |
| used by one statement | 116 | 114 | 57 |
| Predicate judge errors and invalid keys | 10 | 0 | 0 |
| Statements that name one entity twice | 7 | 1 | 0 |
| Judge tokens, input (cached) / output | - | 283,773 (133,888) / 48,025 | 134,161 (46,208) / 20,567 |
| Alignment cost, from the tokens | - | about USD 0.03 | about USD 0.015 |

What they show:

- **The document graph needs far less alignment.** The inventory already resolves a
  document's own references, so D asks the entity judge 44 times against 151, and merges
  almost nothing afterwards (2 names) where C still merges 21. Entities shared between
  minisites are found about as often (13 against 14), 11 of them by an identical name
  without the judge; all 11 are right (people, parties, cities).
- **The corrections work on triples too.** Against the first aligner: no judge error or
  invalid key (the numbered answer), 20 mentions stopped by a veto, type-crossing merges from
  22 to 10 and self-referring statements from 7 to 1.
- **D's two judge matches are both right** ("Corporación de Fomento a la Producción" into
  "… de la Producción", "Presidente de la República" into "Presidencia de la República"),
  and its vetoes stopped "gobierno de Pedro Aguirre Cerda" and "gobierno de Arturo
  Alessandri Palma" from joining the person. Not audited: whether it under-merges.
- **The entity floor is too low for bge-m3.** In D the 40 judgments whose best candidate
  scored under 0.80 all answered "new"; the two matches scored 0.84 and 0.97. The floors were
  not recalibrated.
- **Predicates stay fragmented in both**: 57 of D's 96 canonical predicates serve one
  statement. Normalization halves the vocabulary (126 distinct predicates extracted against
  217) but the judge merges few of them (13 statements).
- 27 statements of `pilot-v3-01` are not in D because no entity takes part in them.

### pilot-v2-01-first: the same triples with the first aligner

Build C's 296 triples aligned again with `load.py --align --aligner first` into an empty
database (same judge, bge-m3, same floors; Langfuse session `pilot-v2-01-load-first`; snapshot
`data/snapshots/pilot-v2-01-first.json.gz`), so that the first and corrected aligners can be
compared on identical input. It replaces `build-deepinfra-01-bge`, which came from another
extraction, as the first column of that comparison.

| | First aligner | Corrected (build C) |
|---|---|---|
| Entities | 193 | 209 |
| Names merged into another entity | 33 | 21 |
| Type-crossing merges | 21 | 10 |
| Entity decisions sent to the judge | 171 | 151 |
| Canonical predicates (used once) | 194 (146) | 168 (114) |
| Statements whose predicate judge failed | 43 | 0 |
| Statements that name one entity twice | 0 | 1 |
| Alignment cost, from the tokens | about USD 0.06 | about USD 0.03 |

- The predicate judge ran away after copying a hex key 96 times (1,024-token answers); 42
  decisions still failed after the retry and one returned an invalid key. Those answers are
  about half of the build's cost.
- The one self-referring statement of build C is a quantity extracted as an entity ("663.777
  a 722.170 matriculados") that the judge merged into "matrícula total en todos los niveles
  educativos"; the number veto needs numbers on both sides.
- With bge-m3 the judge rarely merges below a similarity of 0.70 with either aligner: 5 of 91
  entity judgments between 0.50 and 0.70 here, 2 of 128 in builds C and D together, against
  27 of 109 in build-02 (OpenAI embeddings).

## The corpus

`corpus.py` (2026-11-18) collected the 991 minisites of the site's listing by format into
`data/corpus/`: 5,617,803 characters (3.60 million of presentations, 2.02 million of
chronologies), 17,533 chronology entries and 16,081 links written by the site's editors.
A minisite has a median of 5,174 characters (p90 8,011, longest 38,214).

### corpus-v3-01: a connected sample of 60 minisites

The first build from the corpus texts: the 60 minisites of `batch.py --around 3647 3430
3486 100580 3429 3323 --size 60`, the four pilot and two development minisites grown along
the editors' links. That makes one region of the site, Chilean political history from the
1830s to the 2000s (presidents, parties, Congress, labour and social movements, the Central
Bank, CORFO, the agrarian reform); the list is in `batch.jsonl`.

**Extraction.** `batch.py --run corpus-v3-01 --around ... --size 60 --budget 0.60 --workers 6
--model deepseek-ai/DeepSeek-V4.1-Flash-1017`: the method, prompt (v3), model and parameters
of `pilot-v3-01`. 60 of 60 written, none failed, USD 0.288 as reported per call (2,614,561
input tokens, 2,289,920 of them cached; 849,713 output), that is USD 0.77 per million source
characters. A minisite took a median of 77 s (p90 148 s, longest 328 s); the 60 took 15.5
minutes, 6 at a time. DeepInfra's prices fitted exactly to the per-call costs: USD 0.098 per
million uncached input tokens, 0.0029 cached, 0.294 output.

`python metrics.py data/output/pilot-v3-01 data/output/corpus-v3-01`:

| Indicator | pilot-v3-01 | corpus-v3-01 |
|---|---|---|
| Minisites, source characters | 4, 21,712 | 60, 372,814 |
| Units with at least one statement | 137 of 146 (94%) | 2,247 of 2,334 (96%) |
| Statements | 240 | 4,007 |
| with three or more participants | 78 (32%) | 1,052 (26%) |
| Distinct normalized predicates | 126 | 953 |
| only a connective / ending in a marker | 0 / 1 | 0 / 20 |
| Without a time anchor | 7 (3%) | 464 (12%) |
| Without any entity (not loaded) | 27 (11%) | 953 (24%) |
| With an inventory entity inside a literal | 27 (11%) | 691 (17%) |
| Inventory entries cited by no statement | 38 (24%) | 455 (18%) |
| Output characters per source character | 6.1 | 5.9 |
| Failed calls or items (miscopied, cut at the token limit) | 7 (7, 0) | 92 (90, 2) |

- **A quarter of the statements name no entity**, against a tenth in the pilot. They gather
  in thematic minisites (Inflación en Chile 24 of 41, La Reforma Agraria 30 of 54, Banco
  Central de Chile 43 of 78); biographies have almost none (Luis Emilio Recabarren 0 of 63,
  Juan Antonio Ríos 1 of 81). A fact about a process or an institution without a proper name
  has no entity to attach to, and is not loaded.
- **One minisite lost its inventory to a retry.** For «Elecciones, sufragio y democracia en
  Chile» the first inventory answer had 35 names written in the text and 4 the text writes
  another way (completed names such as «Partido Comunista», from «partidos Comunista y
  Socialista»), so it counted as miscopied and was asked again; the retry returned one entity
  and was kept. 91 of the minisite's 103 statements have no entity. 9 of the 60 inventories
  had a retry and this was the only one that came back worse. Fixed after this run (commit
  a40133c keeps the attempt with the most names written in the document); this run keeps
  its output as extracted.
- **Two answers were cut at 16,384 tokens** (a statements call of the MIR and of the
  Partido Comunista); their units were asked again in smaller ranges and none was left
  unanswered.
- **Stability.** Four minisites have the same text here and in `pilot-v3-01` or `dev-v3-01`
  (Aguirre Cerda, González Videla, Ríos, Mistral), so they were extracted twice with the same
  model, prompt and parameters. The same units have statements (35 of 36, 42 of 42, 41 of 42,
  117 of 117), about 90% of the pairs of unit and normalized predicate recur, 58% to 76% of
  the statements are written identically, and the inventories share 85% to 98% of their
  names.

**Graph.** `load.py --align --judge-model deepseek-ai/DeepSeek-V4.1-Flash-1017 --entity-floor
0.70 --predicate-floor 0.60 --session corpus-v3-01-load data/output/corpus-v3-01`, bge-m3,
into an empty database of its own (container `memoria-neo4j-corpus-v3-01`, Bolt on 7694),
sequentially (the judge look-ahead came after it); snapshot
`data/snapshots/corpus-v3-01.json.gz` (18.9 MB). 61 minutes for the 60 documents, about one
minute each, almost all of it waiting on the judge. Judge tokens: entities 450,858 input
(157,824 cached) and 61,942 output; predicates, with the redefinition of 80, 689,301
(183,168) and 106,102: about USD 0.13 at the fitted prices, so the sample cost USD 0.42 in
all, extraction included.

`python metrics.py data/snapshots/pilot-v3-01.json.gz data/snapshots/corpus-v3-01.json.gz`:

| Indicator | D: pilot-v3-01 | corpus-v3-01 |
|---|---|---|
| Sources, statements | 4, 213 | 60, 3,051 |
| Entities | 106 | 1,264 |
| in more than one minisite | 13 | 287 (23%) |
| typed OTHER | 5 (5%) | 27 (2%) |
| Names merged into another entity | 2 | 117 |
| Type-crossing merges | 0 | 6 |
| Entity decisions: exact / judged (matched) / below the floor / vetoed | 13 / 44 (2) / 42 / 4 | 725 / 412 (121) / 891 / 50 |
| Predicates (several members, used once) | 96 (10, 57) | 591 (80, 298) |
| Statements by predicate route: exact / judge:match / judge:new | 65 / 13 / 131 | 2,180 / 167 / 676 |
| Statements that name one entity twice | 0 | 3 |
| Entities joined by an identical name across minisites | 11 | 247 |

`python eval_links.py data/output/corpus-v3-01 data/snapshots/corpus-v3-01.json.gz`, the
editors' links as reference (`pilot-v3-01`: 13 of 13 pairs):

| | |
|---|---|
| Links followed (minisite, article, object) / reaching an inventory entry / a graph entity | 677 / 492 / 370; 555 / 284 / 248; 14 / 7 / 7 |
| Pairs of mentions in different minisites linked to the same page, on one entity | 1,196 of 1,340 (89%) |
| Pages linked from several minisites whose mentions all reached one entity | 82 of 102 (80%) |
| Entities reached from different pages in different minisites (to read) | 34 |

- **Alignment across minisites works mostly by identical names**: 725 entity decisions took
  the exact route against 121 judge matches, and 247 entities joined minisites that way.
  Most are right (people, places, parties, laws), but the list holds the case of decision
  4: generic short names merge without the judge, «Golpe de Estado», «Junta Militar»,
  «reforma educacional», «Ministro del Interior», so different coups or juntas can be one
  node. Not yet measured how many.
- **The misses against the editors' links are few and specific**: «Presidente de la
  República» is split between «Presidencia de la República» and «Presidente de la República
  de Chile», «Congreso» between «Congreso Nacional» and «Congreso Pleno», and some minisites
  inventoried «Escuela de Derecho de la Universidad de Chile» where the editor linked the
  university. The 34 entities reached from two pages are mostly a minisite and an article
  inside another about the same subject (Arturo Alessandri Palma, 3307 and 91957).
- **The floors.** Entity judgments match more often the higher the similarity: 18% between
  0.70 and 0.75, 31% between 0.80 and 0.85, 77% from 0.95. The 0.70 floor spared 729 judge
  calls between 0.50 and 0.70 (412 were made); at the pilot's rate there (about 2%) that is
  some 15 merges missed. Predicate matches stay between 12% and 25% in every band from 0.60
  up, so the similarity does not separate them and the 0.60 floor stays.
- **Speed is the judge's.** At a minute per document the full corpus would take some 16
  hours to align; `load.py --judge-workers` (commit 04e3d9a) sends a document's judge calls
  ahead and keeps the sequential decisions.

### corpus-v3-01 extended to 400 minisites

The same run continued: `batch.py --run corpus-v3-01 --around 3647 3430 3486 100580 3429
3323 --size 400 --budget 2.15 --workers 8 --model deepseek-ai/DeepSeek-V4.1-Flash-1017`. The
greedy selection is the same at any size, so its first 60 are the sample above and the batch
skipped them; 983 of the 991 minisites are reachable this way, so a full run continues the
same command with `--size 991` (and the 8 unreachable with no `--around`). Beyond political
history the 400 reach literature, the arts, education, the colonial period and regions.

**Extraction of the 340 new minisites**: 340 of 340 written, none failed, USD 1.572 (2,056,701
characters, USD 0.76 per million), median 73 s each (p90 132 s), 62 minutes 8 at a time. They
ran with the fixed inventory retry (commit a40133c): 29 of their inventory answers counted as
miscopied, and in 6 minisites the retry came back worse and the earlier answer was kept
(`run.params.inventory_kept_earlier`), each of which would otherwise have lost most of its
entities. The first 60 keep the outputs of the earlier code, «Elecciones, sufragio y
democracia en Chile» among them.

`python metrics.py data/output/pilot-v3-01 data/output/corpus-v3-01`, all 400:

| Indicator | pilot-v3-01 | corpus-v3-01 (400) |
|---|---|---|
| Source characters | 21,712 | 2,430,195 |
| Units with at least one statement | 137 of 146 (94%) | 14,411 of 15,140 (95%) |
| Statements | 240 | 25,689 |
| with three or more participants | 78 (32%) | 7,816 (30%) |
| Distinct normalized predicates | 126 | 2,578 |
| only a connective / ending in a preposition | 0 / 1 | 4 / 167 (1%) |
| Without a time anchor | 7 (3%) | 4,720 (18%) |
| Without any entity (not loaded) | 27 (11%) | 4,275 (17%) |
| With an inventory entity inside a literal | 27 (11%) | 3,836 (15%) |
| Inventory entries (cited by no statement) | 159 (38) | 18,892 (3,155) |
| Units left unanswered after retries | 0 | 22 |
| Failed calls or items (miscopied, cut at the token limit) | 7 (7, 0) | 495 (487, 8) |
| Cost USD | 0.021 | 1.860 |

The structure holds over the wider sample; what changes with the kind of minisite is the
time anchor (18% unanchored, against 12% in the 60 political ones: essays on literature and
the arts date fewer of their facts) and the share of statements without an entity (17%,
against 24%: the 340 include more biographies).

**Graph of the 400.** The load continued in the same database (`load.py --align ...
--entity-floor 0.70 --predicate-floor 0.60 --judge-workers 8 --session corpus-v3-01-load
data/output/corpus-v3-01`), skipping the 60 documents already loaded. It took three
processes: the network dropped after 278 documents (an embedding call failed past the
client's retries, and the process's judge tokens were lost with it), and the second was
stopped after 17 to add request timeouts (commits a527797, ce659ba). Each resumed where the
last stopped; a document caught between its decisions and its statements finished keeping
its first decisions. The 340 took a median of 17 s each (p90 83 s, network trouble
included), against about 60 s for the 60 loaded sequentially: 206 minutes in all. The judge
look-ahead used 591 of the 611 calls it sent ahead. The last process (45 documents and the
redefinition of 265 predicates) spent USD 0.077 on the judges (entities 550,449 input tokens,
216,192 cached, 76,753 output; predicates 167,173, 37,888 and 29,003). The two earlier ones
did not print their tokens (load.py now does however a load ends); at the per-document cost
of the last process and of the 60-minisite load (USD 0.0015 to 0.0021), aligning the 340
cost about USD 0.5 to 0.7, and the 400-minisite build about USD 2.5 in all.

Snapshot without vectors: `data/snapshots/corpus-v3-01-400.json.gz` (6.1 MB). The full one,
`corpus-v3-01-400-full.json.gz` (96.1 MB, near GitHub's limit of 100 MB for one file), stays
outside git with the database; continuing to align onto this graph needs one of the two.

`python metrics.py data/snapshots/pilot-v3-01.json.gz data/snapshots/corpus-v3-01.json.gz
data/snapshots/corpus-v3-01-400.json.gz`:

| Indicator | D: pilot | 60 | 400 |
|---|---|---|---|
| Sources, statements | 4, 213 | 60, 3,051 | 400, 21,404 |
| Entities | 106 | 1,264 | 8,047 |
| in more than one minisite | 13 | 287 (23%) | 2,018 (25%) |
| typed OTHER | 5% | 2% | 2% |
| Names merged into another entity | 2 | 117 | 856 |
| Type-crossing merges | 0 | 6 | 91 |
| Entity decisions: exact / judged (matched) / below the floor / vetoed | 13 / 44 (2) / 42 / 4 | 725 / 412 (121) / 891 / 50 | 6,745 / 3,655 (910) / 4,981 / 288 |
| Canonical predicates (several members, used once) | 96 (10, 57) | 591 (80, 298) | 1,535 (265, 676) |
| Statements whose predicate matched exactly | 65 (31%) | 2,180 (71%) | 19,049 (89%) |
| Statements that name one entity twice | 0 | 3 | 25 |

`python eval_links.py data/output/corpus-v3-01 data/snapshots/corpus-v3-01-400.json.gz`:

| | 60 | 400 |
|---|---|---|
| Pairs of mentions in different minisites linked to the same page, on one entity | 1,196 of 1,340 (89%) | 18,986 of 21,073 (90%) |
| Pages linked from several minisites whose mentions all reached one entity | 82 of 102 (80%) | 502 of 632 (79%) |
| Entities reached from different pages in different minisites (to read) | 34 | 218 |

- **The agreement with the editors holds at seven times the size**, and the predicate
  vocabulary converges: nine statements in ten find their canonical predicate by the exact
  normalized form, and the judge is asked about fewer and fewer.
- **Identical names keep joining different things**: «Revista de Santiago» of 1848-1855,
  of 1872-1873 and of 1899 are one entity, three journals of one name. 91 type-crossing
  merges are to be read. Decision 4's remedy (exact matches whose descriptions or dates
  disagree go to the judge) is what this calls for.
- **The floors.** Entity judgments match more often the higher the similarity: 8% between
  0.70 and 0.75, 27% between 0.80 and 0.85, 75% from 0.95. The 0.70 floor spared 4,701 judge
  calls between 0.50 and 0.70; at the pilot's rate below 0.70 (about 2%) that is on the order
  of a hundred merges missed.
- **The rest of the corpus** (591 minisites, 3.19 million characters) would cost about USD
  2.4 to extract (some 90 minutes, 8 at a time) and USD 0.9 to 1.2 to align (3 to 4 hours
  with the look-ahead): the same two commands with `--size 991`, then once without
  `--around` for the 8 minisites no link reaches.

### corpus-v3-01: the whole corpus

**Extraction of the last 591 minisites**: `batch.py --run corpus-v3-01 --budget 4.60 --workers
6 --model deepseek-ai/DeepSeek-V4.1-Flash-1017` (no `--around`: every minisite of the
manifest, the 400 done skipped). USD 2.39 (3.2 million characters), median 63 s a minisite.
It ran in four processes. The network hung requests for the client's default 600 s (a
minisite in eight took over ten minutes), so the client now gives up after 300 s and retries
8 times (commits 0295b13, 53be9bc); and DeepInfra answered «Model busy, retry later» (429)
past those retries, at 12 workers and again at 6, so a rate-limited minisite now goes back
in the queue and the batch pauses a minute instead of stopping. 20 attempts failed, 18 of
them for a busy model, and none was written: each was extracted whole later.

All 991, `python metrics.py data/output/corpus-v3-01`: 5,619,779 characters; 34,023 of
35,929 units (95%) with statements, 58 left unanswered after retries; 58,354 statements,
17,273 (30%) with three or more participants; 4,231 distinct normalized predicates, 13 only
a connective and 401 (1%) ending in a preposition; 12,811 (22%) without a time anchor; 11,133
(19%) without any entity and 8,854 (15%) with an inventory entity inside a literal; 42,557
inventory entries, 7,063 cited by no statement. 90 inventory answers counted as miscopied,
and in 15 minisites the earlier answer was kept (the fix of a40133c). USD 4.245 for the
whole extraction (38.8 million input tokens, 86% cached; 12.3 million output), USD 0.76 per
million source characters.

**The graph of the whole corpus.** The same database, loaded in three more passes (the first
alongside the extraction, the last two after it; `--judge-workers` 12 and then 10). Requests
kept hanging on the connection: a judge call waited its 120 s timeout in about one document
of three, so the timeouts came down to 45 s for judges and 30 s for embeddings (commit
3ea8c99) and the pass was resumed. Each pass resumed where the last stopped. The last pass
also relabelled every merged predicate (451), and the document-graph aligner now records how
many members a label covers (commit 6f0451f; before it, every load relabelled them all
again). Judge tokens of the last pass, 276 documents and 451 labels: entities 3,031,841 input
(1,102,976 cached), 416,767 output; predicates 583,191 (147,840), 92,531: USD 0.385. The
first of these passes, 121 documents and 309 labels, USD 0.179. Three of the seven load
processes of this build stopped before printing their tokens; at the others' per-document
cost (USD 0.0012 to 0.0021) aligning the 991 cost about USD 1.6, and the whole build about
USD 5.9 with the extraction.

68,811 nodes and 212,649 relationships; the store takes 481 MB with the vectors and their
indexes. Snapshots: `data/snapshots/corpus-v3-01-991.json.gz` without vectors (13.6 MB,
committed) and `corpus-v3-01-991-full.json.gz` (204 MB, outside git).

| Indicator | 400 | 991 |
|---|---|---|
| Sources, statements | 400, 21,404 | 990, 47,199 |
| Entities | 8,047 | 18,216 |
| in more than one minisite | 2,018 (25%) | 4,369 (24%) |
| typed OTHER | 2% | 4% |
| Names merged into another entity | 856 | 1,983 |
| Type-crossing merges | 91 | 253 |
| Entity decisions: exact / judged (matched) / below the floor / vetoed | 6,745 / 3,655 (910) / 4,981 / 288 | 15,114 / 9,308 (2,119) / 10,280 / 712 |
| Canonical predicates (several members, used once) | 1,535 (265, 676) | 2,406 (451, 1,132) |
| Statements whose predicate matched exactly | 19,049 (89%) | 43,442 (92%) |
| Statements that name one entity twice | 25 | 50 |

One minisite has no Source: none of its statements names an entity.

`python eval_links.py data/output/corpus-v3-01 data/snapshots/corpus-v3-01-991.json.gz`:

| | 60 | 400 | 991 |
|---|---|---|---|
| Pairs of mentions in different minisites linked to one page, on one entity | 89% of 1,340 | 90% of 21,073 | 85% of 52,069 |
| Pages linked from several minisites whose mentions all reached one entity | 80% of 102 | 79% of 632 | 77% of 1,148 |

- **The pair figure is dominated by hubs**: 48% of the 7,995 missed pairs come from one
  page, Universidad de Chile, where 150 mentions reached the university and 9 an entry
  written around its name («Escuela de Derecho de la Universidad de Chile»). The per-page
  figure is the one to report.
- **The splits that are alignment's own**: «Universidad Católica», «Pontificia Universidad
  Católica de Chile» and «Universidad Católica de Chile» are three entities; «Alone» and
  «Hernán Díaz Arrieta», a pseudonym and its author, two; «golpe de Estado de 1973» and the
  generic «Golpe de Estado», two.
- **Homonyms by identical name**: 3,687 of the 4,369 entities in several minisites were
  joined at least once by the exact route. 660 have mentions dated more than 20 years
  apart, most of them long-lived things (cities, institutions, people); among the 97 works
  and 17 events flagged are true homonyms («Obras completas» of different authors, «Gaceta
  de Chile» of 1818 and of 1955, the juntas of 1924 and 1925).

**On Aura (2026-11-19).** `snapshot.py import data/snapshots/corpus-v3-01-991.json.gz --to
aura --reset`: 406 s, every count matching, replacing build-02 there. The instance had been
paused, not deleted: a paused instance does not resolve in DNS. The role query of the plan
(section 11) answers, e.g. Salvador Allende names Augusto Pinochet Comandante en Jefe del
Ejército de Chile (1973-08-23); the canonical predicate is «designar», whose members also
show the residue of the extraction («nombar», «>designar»).

**Status (2026-11-24).** Kept as built: this is the first full run, and no
correction pass is applied to it (git tag `corpus-v3-01`). The graph has 990 sources for
991 minisites: «Hombres proletarios» names one entity in its inventory, and none of its 16
statements cites it, so nothing of it is loaded. Queries for showing it are in
`DEMO/queries/showcase.cypher`. Two pictures of it are in `data/figures/`
(`overview_figure.py`): `corpus-v3-01-entidades.png` (the main component, 13,905 of the
18,216 entities, linked when they share a statement) and `corpus-v3-01-afirmaciones.png`
(42,086 statements and the same entities, as stored).

What it showed about the process is what the revision fixes before the final runs
(`REVISION_PLAN.md`, section 1):
- identical names join without the judge: 1,518 entities in several minisites were joined
  only that way, «Aurora de Chile» of 1812 and of 1938 among them;
- names below the similarity floor never reach the judge («Pinochet»);
- a predicate form joins a cluster for good after one judgment: 393 «asumir» and 84
  «volver» sit under the label «reasumir»;
- chronology entries lend their date to incidental facts.

## The revised process (2026-11-24)

The process after the revision of `REVISION_PLAN.md` (sections 7 and 8): extraction prompt
v4 with three new checks, alignment prompts v4 with candidates by name and no exact route,
predicates bound per document, and the triple method. Validated on the 60 minisites of the
first corpus-v3-01 stage (`batch.py --around 3647 3430 3486 100580 3429 3323 --size 60`),
each graph in a container of its own, against snapshot `corpus-v3-01.json.gz` of the same 60.
Everything below cost about USD 2.1: extraction 0.70 (four runs), alignment about 1.23 (three
loads), a judge replay 0.12, and about 0.08 for a first realignment attempt stopped early.

### realign-v4-60: the saved corpus-v3-01 extractions, realigned

The 60 extraction files of corpus-v3-01 as they are, loaded with the revised aligner (floors
0.50 and 0.60, `--judge-workers 8`) in the order of the first load: it isolates the
alignment changes. Snapshot `data/snapshots/realign-v4-60.json.gz`. Judge tokens: entities
2,486,943 input (1,019,648 cached) and 274,845 output; predicates 1,276,266 (681,344) and
194,250: about USD 0.35, against 0.13 for the first load. 60 documents in 36 minutes (B: 39).

- **Every entity decision reached the judge or a veto** (1,855 judged against 412); 647 had
  an identical-name candidate, 61 a candidate found by name. The look-ahead took 1,843 of
  the 1,855 answers sent ahead. (Its first attempt took them almost never: the prompts
  showed counts that changed inside a document; fixed before this load, commit 800dd83.)
- **Homonyms are now kept apart** (names held by several entities of one type: 0 → 7): the
  Junta de Gobierno of 1810 and of 1932; the Junta Militar of 1924–1925 and the junta of
  1973 (which held 11 entries as one node before); Germán Riesco Errázuriz the president and
  his son; the Código del Trabajo of 1931 and the laws of 1924; the laws of descanso
  dominical of 1907 and 1917; the Partido Nacional Fascista of Italy and of Chile. Two were
  false splits of long-lived parties (Partido Liberal, Partido Demócrata), described from
  different decades; the judge rule was narrowed for it (commit dfa6c34, below).
- **«Pinochet»**: the 12 entries that name the dictator now land on Augusto José Ramón
  Pinochet Ugarte; corpus-v3-01 had a separate «Pinochet».
- **Predicates.** «asumir» is its own canonical predicate (87 statements; in corpus-v3-01
  they were labelled «reasumir»), «volver» joined «regresar», no label is a non-member (8
  before), and clusters mixing predicates with and without a direct object went from 5 to 3.
- **Against the editors' links** (`eval_links.py data/output/corpus-v3-01 ...`): pairs on
  one entity 89% → 91%, pages whole 80% → 83% (tight links 85% → 87%), and the candidates
  for wrong merges stay at 34.

### validation-v4-60: the revised process end to end

`batch.py --run validation-v4-60 --around ... --size 60 --budget 0.60 --workers 8`, prompt
v4: 60 of 60 written, USD 0.314 (corpus-v3-01: 0.288; inventory 0.085, statements 0.183,
retries 0.046), median 114 s per minisite. Then loaded as above, snapshot
`data/snapshots/validation-v4-60.json.gz`, judge tokens about USD 0.38.

Extraction, against corpus-v3-01 on the same 60:

| Indicator | corpus-v3-01 | validation-v4-60 |
|---|---|---|
| Statements | 4,007 | 4,041 |
| without any entity (not loaded) | 953 | 666 |
| of those, with an entity inside a literal | 340 | 49 |
| with an entity inside a literal | 691 | 407 |
| Narrative statements without time | 437 of 2,162 | 327 of 2,153 |
| Inventory entries cited by no statement | 470 of 2,580 | 355 of 2,579 |
| Entries with known_as | — | 66 |
| Units with statements | 2,247 | 2,226 |
| Not an infinitive / ending in a marker | 7 / 20 | 1 / 13 |
| Failures (kind) | miscopied 90, length 2 | entity_in_literal 252, miscopied 55 |
| USD | 0.288 | 0.314 |

- **The literal correction recovers most of what was lost**: of 227 units asked again for
  an entity left in a literal, 197 came back with nothing lost. 21 units now state nothing:
  20 of them had nothing loadable before either, and the rest are evaluations («la CORFO
  constituyó una experiencia exitosa»), which rule A4 leaves out.
- **But some retries put the entity in place of the phrase that named it** («establecer la
  autonomía del Banco Central» → establecer {objeto: Banco Central}). The correction text
  was sharpened after this run (commit 192bef8) and checked on the 10 minisites with the
  most retries (`validation-v4-correction`, USD 0.055): units recovered 76 of 87 → 49 of 76,
  the drift pattern among them 51% → 33%, and loadable statements 547 → 527 (corpus-v3-01:
  462). Fewer facts, more faithful ones: the sharper text is the one kept.
- **known_as** is used sparingly and sensibly: «Pinochet» → «Augusto Pinochet», «CORFO» ↔
  «Corporación de Fomento de la Producción», «Convención» → «Convención del Partido Radical
  de 1936».
- **The incidental dates of G4** hardly occur in this political sample (5 participle facts).
  `validation-v4-g4` reran the 12 minisites of corpus-v3-01 with the most of them (USD 0.069):
  «Braulio Arenas, nacido en La Serena» no longer takes 1984; of the other 7 facts whose date
  changed, all went from the entry's day to its year («La chica del Crillón, dirigida por
  Jorge Délano»: 1941-07-22 → 1941), none to a wrong date.

Graph, `python metrics.py data/snapshots/corpus-v3-01.json.gz data/snapshots/realign-v4-60.json.gz data/snapshots/validation-v4-60.json.gz`:

| Indicator | corpus-v3-01 | realign-v4-60 | validation-v4-60 |
|---|---|---|---|
| Statements, entities, predicates | 3,051, 1,264, 591 | 3,051, 1,249, 585 | 3,373, 1,315, 645 |
| Entities in more than one minisite | 287 | 298 | 301 |
| Entity decisions that reached the judge | 412 | 1,855 | 1,972 |
| Names held by several entities of one type | 0 | 7 | 12 |
| Type-crossing merges | 6 | 7 | 3 |
| Predicate labels that are no member | 8 | 0 | 0 |
| Facts in two or more texts, times not overlapping | 40 of 199 | 43 of 214 | 49 of 231 |
| Editors' links: pairs, pages whole | 89%, 80% | 91%, 83% | 90%, 81% |

- 322 more statements reach the graph from the same texts (+11%), almost all of them facts
  the literals had swallowed.
- Of the 12 names kept apart, the new ones are right or defensible (the Alianza Liberal of
  the 1870s and of the 1920s; Antofagasta as region, province and city; Pisagua as port and
  as prison camp) except the Partido Demócrata and the Partido Conservador Social Cristiano;
  this load ran before the judge rule was narrowed.
- 8 statements name one entity twice (3 before), 6 of them in the MIR's chronology, where
  the model cited one entry in two roles («pasar {sujeto: MIR, a: MIR}» for «pasa a la
  clandestinidad»): an extraction slip, not a merge.

### The judge rule on long-lived entities, replayed

After the two false splits, the rule that a different era tells homonyms apart was narrowed
to founding, birth and publication dates, authors, places and kinds of thing (commit
dfa6c34). Replayed on the 652 judgments of realign-v4-60 whose candidates included the
entry's identical name (from Langfuse, USD 0.12): asked again with its own prompt, the judge
repeats 650; it had kept only 9 of the 652 apart. Under the new rule two answers change: the
Partido Demócrata is joined, and one Partido Conservador Social Cristiano stays apart from a
same-named entity its description misdates.

### validation-triples-60: the triple method on the same 60

`batch.py --run validation-triples-60 --triples-from validation-v4-60 --around ... --size 60
--budget 0.40 --workers 6`: step 2 as triples (prompt triples-v4), step 1 taken from
validation-v4-60's inventories. 60 of 60 written, USD 0.258 (plus the paired run's 0.085 of
inventory). Loaded as the others (55 minutes; judge tokens about USD 0.50); snapshot
`data/snapshots/validation-triples-60.json.gz`. The two graphs differ only in what step 2
may write.

`python metrics.py data/output/validation-v4-60 data/output/validation-triples-60` and the
snapshots:

| Indicator | document graph (validation-v4-60) | triples (validation-triples-60) |
|---|---|---|
| Items extracted | 4,041 statements | 5,363 triples |
| with three or more participants | 1,154 (29%) | 0 |
| Units with at least one | 2,226 (95%) | 2,258 (97%) |
| Distinct normalized predicates | 936 | 1,820 |
| ending in a preposition | 13 | 2,142 (40%) |
| Unanchored in time | 362 (9%) | 694 (13%) |
| Without any entity (not loaded) | 666 (16%) | 760 (14%) |
| Inventory entries cited by none | 352 (14%) | 289 (11%) |
| Output characters per source character | 6.1 | 7.0 |
| In the graph: statements, entities | 3,373, 1,315 | 4,593, 1,330 |
| Canonical predicates (used once) | 645 (333) | 1,035 (544) |
| Facts in two or more texts, times not overlapping | 49 of 231 (21%) | 75 of 287 (26%) |
| Editors' links: pairs, pages whole | 90%, 81% | 91%, 84% |
| USD: extraction, alignment | 0.314, ≈0.38 | 0.258 (+0.085), ≈0.50 |

- **What the triple cannot hold, it splits or loses.** «senador por Tarapacá» becomes
  `ser elegido {objeto: "senador"}` and `ser elegido {objeto: Tarapacá}`; the 29% of
  statements with three or more participants become two or more triples each, and the link
  between the non-subject participants is gone.
- **The predicate vocabulary doubles** (the preposition joins the predicate, and the voice
  follows each triple's subject), so canonicalization works twice as hard: 2,005 predicate
  judgments against 1,032, and 60% more canonical predicates, more of them used once.
- **Time anchoring is worse** (13% unanchored against 9%), and more repeated facts disagree.
- **Entity alignment is as good or slightly better**: the triples cite more inventory entries,
  so more of the editors' links reach the graph, and pairs and pages score a point or three
  higher. The comparison of identity is fair: same inventories, same aligner.

## The freeze review (2026-11-25)

A second reading of the revised process before the freeze (`REVISION_PLAN.md`, section 10).
It changed alignment and the load, left the extraction as it was, and froze the process: its
prompts are recorded as `final` from then on. Nothing was extracted: the measurements below use the saved extractions, the judge and the
embeddings. They cost USD 0.92 in all.

### The entity judge on pairs of one name: `data/audit/judge-same-name/`

`judge_bench.py build data/output/corpus-v3-01 data/snapshots/corpus-v3-01-991.json.gz` made
506 pairs of entries that share a name and a type, each asked as the aligner asks it when the
graph holds the first entry alone (`pairs.json`; the answers under the revision's instructions in
`revised.jsonl`, under the final ones in `final.jsonl`). The judge is `deepseek-ai/DeepSeek-V4.1-Flash-1017`.

| Pairs | Answer | Wrong, revision's instructions | Wrong, final instructions |
|---|---|---|---|
| `linked-hard`: linked by the editors to one page, the least alike descriptions of each name | same | 8 of 160 (5.0%) | 2 of 160 (1.2%) |
| `linked-random`: linked to one page, one pair per name at random | same | 5 of 140 (3.6%) | 2 of 140 (1.4%) |
| `homonym`: different clusters of the 19 names of `HOMONYMS` | different | 7 of 126 (5.6%) | 8 of 126 (6.3%) |
| `homonym-same`: one cluster of those names | same | 1 of 36 | 0 of 36 |
| `toponym-level`: a place as a town and as a province or region | same, by policy | 18 of 44 (41%) | 7 of 44 (16%) |

- **The revision's instructions kept apart one pair in 23 of those the editors link to one page** (13 of 300, 4.3%).
  4,054 names of corpus-v3-01 are in two or more minisites, and each passes once through the
  state the benchmark asks about, so that is on the order of 170 entities split at their
  second mention, before the later mentions scatter between the two nodes. The splits follow
  what the descriptions say and the text does not: a party described from two decades
  («Los Diez», «Alianza Liberal»), a school by its founding (1849) and by its building
  (1886), a city and its province.
- **The final ones keep apart 4 of 300 (1.3%)**: two against a link that is itself loose (a journal of
  1900–1904 and its namesake of 1912; the university reform of Córdoba and the Chilean one),
  two after a wrong date in a description.
- **Homonyms stay apart as before** (119 and then 118 of 126). Those joined are the ones the
  entries do not tell apart: six pairs of «Pluma y Lápiz», where one entry says only
  «revista chilena de comienzos del siglo XX».
- **The places.** Of the 7 still apart under the final instructions, 4 are different places that the rule of the
  set took for one («El Teniente» the mine and a site of the semi-arid north; «San Carlos»
  in Chile and in Argentina), and 3 are a town and its province or department
  («Constitución», «Coquimbo», «Osorno»).
- The instructions were adjusted on half of the names (`--fold dev`) and confirmed on the
  other half: linked pairs kept apart 6 → 3 of 143 on the first half, 7 → 1 of 157 on the
  second. Seven wordings were tried; they differ from each other by one or two pairs per set,
  which is the judge's own variation. The benchmark, the replays below and the
  embeddings cost USD 0.54.

**Replayed on the load of validation-v4-60** (its 3,209 judge calls are in Langfuse; the
entity judge was asked 1,992 times, 715 of them with a candidate of the entry's name and
type). Under the final instructions, with the two empty candidates shown as the aligner now
shows them:

| Judgments replayed | Changed | What changed |
|---|---|---|
| 29 in which the candidate of the same name and type was not chosen | 8 | 6 of the 8 entities the revision's judge had split join («Partido Demócrata» twice, «Antofagasta» twice, «Pisagua», «Alianza Liberal»); 2 are neutral. The homonyms stay apart: Riesco's son, the juntas of 1932 and of 1981, the law of 1907, the fascist party of 1938, a union congress of 1953 |
| 170 of the 686 that had joined it | 0 | |
| 80 of the 1,277 others | 3 | «Asociación Chilena Anticomunista» joins «Acción Chilena Anticomunista» (right); «Congreso Pleno» joins «Congreso Nacional» (the editors link both to one page); «Ley de Registro Civil» joins «leyes de registro civil y matrimonio» (a part into its whole: wrong) |

### Candidate retrieval at the size of the corpus

The 35,446 entries of corpus-v3-01 that reached its graph, replayed in the order of a folder
load onto a graph that grows as corpus-v3-01 clustered it (990 documents, 18,216 entities,
1,919 merged names), without the judge. For each of the 4,692 entries the editors linked to a
page that an earlier minisite had linked too: is an entity of those earlier mentions among the
candidates the judge would be shown? Vectors: `BAAI/bge-m3` of the 20,588 distinct names.

| The entry names the entity | the revision's rules | + one vector per name | the final rules |
|---|---|---|---|
| as an earlier mention did | 4,094 of 4,096 | 4,094 | 4,094 |
| otherwise | 459 of 596 (77.0%) | 466 (78.2%) | 475 (79.7%) |
| Candidates shown per judged entry | 4.32 | 4.32 | 4.41 |

- The 16 that the final rules gain are names of entities many minisites mention: «CORFO», «Pinochet»,
  «Partido Comunista de Chile», «Santiago de Chile», «Hernán Díaz Arrieta» where the graph
  had met «Alone», «Armada Nacional», «Fernando Campos».
- Most of the 121 still missed are not the entity the link suggests («teatro de la
  Universidad Católica», «gobierno de Manuel Bulnes», «Cabildo de Santiago»). The others
  share no word with it («Ley Maldita», «Omer Emeth», «crisis económica de 1929» for «Gran
  Depresión»): `known_as` is what reaches those, and the inventories of corpus-v3-01 had
  none.

### validation-final-60: the extractions of validation-v4-60 under the final aligner

The 60 extractions of `validation-v4-60`, loaded again under the frozen aligner into a
database of its own (container `memoria-neo4j-validation-d`, Bolt 7698; snapshots
`data/snapshots/validation-final-60.json.gz` and, local only,
`validation-final-60-full.json.gz`; Langfuse session `realign-v5-60-load`, its working
name). Same files, same order, same judge and embeddings: what differs is the aligner. Its
Sources recorded the aligner's development number at load, and were renamed `final` with
the code.

| Indicator | validation-v4-60 | validation-final-60 |
|---|---|---|
| Statements, entities | 3,373, 1,315 | 3,373, 1,286 |
| Canonical predicates (used once) | 645 (333) | 638 (326) |
| Entity judgments (matched) | 1,972 (909) | 1,978 (938) |
| Names merged into an entity of another name | 175 | 193 |
| Names held by several entities of one type | 12 | 8 |
| Entities joined across types | 3 | 3 |
| Predicate labels held by several predicates | 8 | 3 |
| Editors' links: pairs, pages whole | 90%, 87 of 108 (81%) | 94% (1,522 of 1,626), 89 of 108 (82%) |
| over tight links (F9's criterion) | 92%, 89 of 106 (84%) | 96%, 93 of 106 (88%) |
| Entities that gather mentions of different pages | 33 | 34 |
| Facts in two or more texts, times not overlapping | 49 of 231 (21%) | 54 of 233 (23%) |
| Statements that name one entity twice | 8 | 9 |
| USD, alignment | ≈ 0.38 | ≈ 0.37 |

- **The split entities join.** Of the 8 names still held by several entities, 5 are the
  homonyms (Riesco and his son, the juntas, the laws of 1907 and 1917, the fascist parties,
  a congress), 1 is arguable («Gobierno») and 2 are one entity in two nodes («Código del
  Trabajo», «Partido Conservador Social Cristiano»): 6 false splits became 2.
- **The 30 entities of validation-v4-60 that the final aligner joins to another were
  read.** About 22 joins are right («CORFO» and its full name, «Partido Comunista de Chile», «Antofagasta»,
  «Partido Demócrata», «Pisagua», «Alianza Liberal», «Acción Chilena Anticomunista», the
  «BID», the «MAPU»), about 5 are arguable (a body and the body it became), and **3 are
  wrong**: «Ley de Registro Civil» and «Ley de Matrimonio Civil» into «leyes de registro
  civil y matrimonio», «motín del 20 de abril de 1851» into «Revolución de 1851», and entries
  for the constitution of 1823 into a catch-all «Constitución». All three are a part taken
  for its whole, through the new candidates by name. A clause that named that case in the
  instructions was replayed on the 272 judgments involved: it undid 2 of the wrong
  joins and 3 right ones, and was not kept. It stays a limitation: about 1 join in 10 of
  those the review added, 3 entities in 1,286.
- **8 entities are new in validation-final-60**: mentions that rearranged between neighbours as
  the candidates changed (the judge's variation between two loads, as section 9 measured).
- **The links agree.** Pairs of linked mentions that share an entity rise four points, and
  pages held whole by 2 (4 over tight links). The entities that gather mentions the editors
  link to different pages go from 33 to 34: the joins did not come at the cost of mixing.
- **Predicates.** «pasar», «definir», «reconocer» and «resolver» have one canonical predicate
  of their own each. Three labels are still held by two predicates («asumir»,
  «manifestarse», «aplicar»): the form is the most used member of one and founded another
  for another sense. Naming the first after its next member was tried and undone, since it
  called «reasumir» a predicate with 88 «asumir» in it. The 106 predicates of several
  members were defined again from their statements: «nombrar» is "asignar a alguien un
  cargo" now.
- **The load** took 37 minutes with 8 judge workers. The look-ahead served 1,919 of 1,976
  entity judgments and 853 of 1,028 predicate ones; 13 predicate calls ran away and were
  asked again, as before, and 2 predicate judgments failed (none of the entities').
- **Not repeated:** the triple graph of the 60 was not aligned again under the final aligner
  (the budget went to the benchmark): `validation-v4-60` and `validation-triples-60` compare
  the two structures under the revision's aligner. The runs after the freeze compare them
  under the final one (`ROADMAP.md`, section 8).

## The evaluation (2026-11-25)

The runs of `ROADMAP.md` section 8, on the sample `eval-100` (`data/samples/eval-100.json`:
100 minisites at random, none of the 60, 560,059 characters).

### The pilots of the candidate models

Two of the pilot minisites (El boxeo en Chile, Juan Antonio Ríos; 11,404 characters) with
each candidate, extraction only, before its run on the 100: `pilot-final-<model>`. Request
parameters in `models.json`: temperature 0, up to 16,384 output tokens, and thinking off
where a model has it (`reasoning_effort: none`). For GLM-5.3-Flash that switch leaves about
24 reasoning tokens on a short question, as do the other two tried
(`chat_template_kwargs.enable_thinking=false`, `thinking.type=disabled`), so it stands.

| | DeepSeek V4 Flash 0731 | DeepSeek V4 Pro 0813 | GLM-5.3-Flash | Gemma 4 26B A4B | Qwen3 235B A22B 2507 |
|---|---|---|---|---|---|
| Units unanswered | 1 of 86 | 0 | 5 of 86 | 0 | 0 |
| Failed calls | 1 of 11 (length) | 0 of 11 | 2 of 14 (length) | 0 of 14 | 0 of 15 |
| Statements | 131 | 148 | 118 | 112 | 144 |
| without an entity | 9.9% | 8.8% | 2.5% | 0.9% | 6.9% |
| unanchored in time | 10.7% | 11.5% | 6.8% | 8.9% | 0.0% |
| with an error the checks catch | 3.8% | 0.0% | 1.7% | 55.4% | 8.3% |
| Inventory entries with an error the checks catch | 4.7% | 3.4% | 2.3% | 0.0% | 13.9% |
| USD | 0.010 | 0.130 | 0.026 | 0.016 | 0.035 |
| Seconds per minisite | 163, 306 | 178, 213 | 124, 271 | 163, 231 | 725, 932 |

"An error the checks catch" is an anomaly other than `no_entity_argument` and
`entity_unused`, which are measured on their own; the failed calls leave out the detections
that lead to a retry (`miscopied`, `entity_in_literal`).

- **All five answer the schemas, and all go on to the 100.** Two minisites decide nothing;
  they show what to watch there.
- **Gemma 4 26B writes the shape of the answer but not its contract**: 38 malformed
  arguments, 30 entity ids that are not in the inventory, 24 predicates and 12 literals that
  are not in their sentence.
- **Answers that run to the cap.** GLM-5.3-Flash twice (with 1,349 and 2,183 reasoning
  tokens) and DeepSeek V4 Flash 0731 once wrote 16,384 tokens and lost the units of that
  call.
- **Qwen3 235B dates every statement**, and is four times slower per minisite than the
  others; its inventories have more entries, and more names that are not in the document.
- These two minisites cost more per character than the 100 do: the reference's first 65
  minisites of `eval-100` project to USD 0.45 for the 100.

### Thinking

Every other run of the evaluation has thinking off, as the process does. With it on:

- **At `reasoning_effort: medium` the answer does not fit.** Three runs on `eval-100` were
  stopped after about twenty minutes (`*-thinking-medium-stopped`). DeepSeek V4 Flash 0731
  wrote about 13,000 output tokens per call, against 2,100 without thinking, and lost the
  units of the calls that reached the cap of 16,384 (6 of the 41 units of «Atenea»). The
  reference and Gemma 4 26B had finished no minisite, after 25 and 15 calls at the cap. They
  cost about USD 0.4.
- **At `low` the inventory alone passes the cap**: both pilot minisites failed at their
  first call (`pilot-final-deepseek-v4.1-flash-thinking-low`, USD 0.02).
- **At `low` with room** (`max_tokens` 65,536, which the endpoint accepts), El boxeo en Chile
  is complete: 48 statements, its inventory in 19,920 tokens and its statements in about
  11,000 per call, against 2,000 to 3,000 without thinking; USD 0.017, about four times its
  cost without thinking, and 18 minutes (`pilot-final-deepseek-v4.1-flash-thinking-low-64k`;
  Langfuse shows four calls, none retried, the inventory 759 s). The run on the 100 has that
  setting: `eval100-deepseek-v4.1-flash-thinking-low`.
- **The switch, model by model, on DeepInfra**: DeepSeek V4.1 Flash does not think unless
  given a level; V4 Flash 0731 thinks briefly on a short question (100 to 300 reasoning
  tokens) and at length on an extraction call; GLM-5.3-Flash writes about 24 reasoning
  tokens at every level, `none` included; Qwen3 235B Instruct 2507 does not think; Gemma 4
  thinks when given a level, and DeepInfra returns its reasoning in `reasoning_content`
  without counting it apart in the usage.

### Step 1: the extraction models on the 100

The seven runs with thinking off (GLM-5.3-Flash reasons all the same, below), each on the
whole of `eval-100`, extraction only; the reference twice, for the noise. The measures are
those of the pilots' table; "USD for the corpus" scales a run's cost by characters (5,617,803
in the 991 minisites, 560,059 in the 100).

| | DeepSeek V4.1 Flash (reference) | the same, again | GLM-5.3-Flash | DeepSeek V4 Flash 0731 | Gemma 4 26B A4B | Qwen3 235B A22B 2507 | DeepSeek V4 Pro 0813 |
|---|---|---|---|---|---|---|---|
| Units unanswered | 1 (0.0%) | 2 (0.1%) | 0 (0.0%) | 19 (0.5%) | 22 (0.6%) | 19 (0.5%) | 0 (0.0%) |
| Failed calls | 0 of 656 (0.0%) | 1 of 656 (0.2%) | 1 of 577 (0.2%) | 4 of 610 (0.7%) | 2 of 700 (0.3%) | 0 of 693 (0.0%) | 0 of 662 (0.0%) |
| Retries for a detection | 387 | 412 | 147 | 254 | 641 | 467 | 459 |
| Statements | 5663 | 5794 | 5445 | 5552 | 4725 | 6219 | 6004 |
| per unit | 1.57 | 1.61 | 1.51 | 1.54 | 1.31 | 1.73 | 1.67 |
| with three or more participants | 32.8% | 32.0% | 32.5% | 20.9% | 29.3% | 19.2% | 29.4% |
| without an entity | 15.5% | 15.8% | 4.7% | 10.1% | 4.5% | 8.1% | 20.6% |
| unanchored in time | 20.1% | 20.1% | 15.2% | 24.5% | 23.9% | 7.1% | 26.5% |
| with an error the checks catch | 4.6% | 5.4% | 4.6% | 7.6% | 41.1% | 14.6% | 2.9% |
| with an entity inside a literal | 10.7% | 9.9% | 2.8% | 5.0% | 12.5% | 6.2% | 13.6% |
| Inventory entries | 4268 | 4332 | 4499 | 4622 | 4525 | 4586 | 4466 |
| cited by no statement | 13.4% | 13.6% | 8.7% | 17.8% | 15.8% | 14.9% | 16.9% |
| with an error the checks catch | 1.9% | 2.1% | 4.5% | 1.4% | 3.6% | 22.2% | 2.4% |
| Editors' links to minisites declared | 477 of 647 (73.7%) | 487 of 647 (75.3%) | 484 of 647 (74.8%) | 489 of 647 (75.6%) | 498 of 647 (77.0%) | 500 of 647 (77.3%) | 480 of 647 (74.2%) |
| tightly | 70.5% | 71.4% | 71.4% | 72.6% | 73.9% | 72.8% | 71.3% |
| Output tokens | 1,297,583 | 1,346,633 | 1,781,941 | 1,302,714 | 1,265,906 | 2,007,101 | 1,672,651 |
| USD | 0.447 | 0.429 | 0.707 | 0.337 | 0.758 | 1.553 | 5.642 |
| USD for the corpus, projected | 4.5 | 4.3 | 7.1 | 3.4 | 7.6 | 15.6 | 56.6 |
| Seconds per minisite | 97 | 96 | 107 | 93 | 213 | 873 | 181 |

- **The noise.** The reference and its repeat differ by 1.6 points on the links declared,
  0.8 on errors and on entities inside literals, 0.3 on statements without an entity, and
  not at all on unanchored statements.
- **The rule** (`ROADMAP.md` 8.2). All seven answer 99.4% of the units or more, with at most
  0.7% failed calls. Within reach of the final run (an extraction of the corpus at most about
  2.5 times the reference's): V4 Flash 0731, GLM-5.3-Flash and Gemma 4; Qwen3 235B came to
  3.5 times, and the Pro is the ceiling. **GLM-5.3-Flash replaces the reference**: it is
  better than both of the reference's runs, by more than they differ, on three of the five
  measures with a direction (entities inside literals 2.8%, statements without an entity
  4.7%, unanchored statements 15.2%), and level on the other two (errors 4.6%, links 74.8%).
  V4 Flash 0731 is better on two and worse on two (errors 7.6%, unanchored 24.5%); Gemma 4
  better on two and worse on three, with 41.1% of its statements carrying an error.
- **What GLM-5.3-Flash does differently.** It dates more statements (84.8% against 79.9%)
  with the same share of the dates written in the text (72.9% against 73.9%), and leaves
  fewer entries that no statement cites (8.7% against 13.4%). Its inventories have more names
  that are not in the document (172 entries against 74): names put in order («Ovando,
  Patricio» as Patricio Ovando), a misspelling mended (Univeridad de Chile), events named by
  their year («el décimo censo de población» as censo de 1930), which takes knowledge from
  outside the text. It reasons on every call although asked not to: 574,788 of its 1,765,557
  output tokens (33%; Langfuse counts none for the reference, V4 Flash 0731, the Pro, Gemma 4
  or Qwen3). Most of what it costs over the reference, 1.6 times, is that.
- **The ceiling is not higher.** DeepSeek V4 Pro 0813 has the fewest errors (2.9%), but more
  statements without an entity (20.6%), more entities inside literals (13.6%) and more
  unanchored statements (26.5%) than the reference, at 12.6 times its cost.
- **Qwen3 235B dates nearly everything** (92.9% of its statements, 53.7% of those dates
  written in the text) and declares the most links, with three times the reference's errors
  (14.6%; 251 predicates that are not in their sentence) and a time anomaly on 17.7% of its
  inventory entries; nine times slower.
- **V4 Flash 0731 splits facts**: 20.9% of its statements have three or more participants,
  against 32.8%.

#### The reference with thinking: `eval100-deepseek-v4.1-flash-thinking-low`

`reasoning_effort: low`, temperature 0, room for 65,536 output tokens. 84 of the 100
minisites were written.

- **On 21 of the 100 minisites an inventory's reasoning did not end, and 16 were lost.** In
  the first pass 23 minisites lost their inventory to the client's timeout (300 s, nine
  attempts each). Given 1,800 s for this variant (`models.json`), the run went back to them
  twice: the first time it stopped itself after 15 (three in a row failed), so the last 8
  were started together. On 21 of the 23 an inventory call wrote 65,536 reasoning tokens and
  no answer. Sixteen wrote nothing, their inventory at the cap at both attempts; three were
  written without the narrative's inventory, their statements naming entities that are not
  in it (82 of the run's 194 statements with an error); two finished at the second attempt.
  The inventories that finished wrote 22,313 output tokens on median and 36,902 at most.
  Langfuse keeps no text of the calls at the cap, so whether the reasoning goes in circles is
  not seen. Temperature 0 is the process's and was not varied; the model's card recommends
  temperature 1.0 and top_p 0.95 or 1.0 (huggingface.co/deepseek-ai/DeepSeek-V4.1-Flash), and
  DeepSeek-R1's asks for 0.5 to 0.7 "to prevent endless repetitions or incoherent outputs".
- **USD 3.03 in all**, the sum DeepInfra's billing shows for the model during the run: the
  attempts that timed out were not charged. USD 1.00 of it went to minisites not written.

On the 84, against the reference on the same 84:

| | DeepSeek V4.1 Flash (reference) | the same, again | the same, thinking at `low` | GLM-5.3-Flash |
|---|---|---|---|---|
| Units unanswered | 1 (0.0%) | 2 (0.1%) | 0 (0.0%) | 0 (0.0%) |
| Failed calls | 0 of 550 (0.0%) | 1 of 552 (0.2%) | 10 of 432 (2.3%) | 1 of 484 (0.2%) |
| Retries for a detection | 328 | 355 | 20 | 125 |
| Statements | 4809 | 4896 | 4673 | 4612 |
| per unit | 1.59 | 1.62 | 1.55 | 1.53 |
| with three or more participants | 33.3% | 33.1% | 36.0% | 32.8% |
| without an entity | 14.4% | 15.2% | 0.8% | 4.6% |
| unanchored in time | 20.9% | 21.3% | 21.7% | 15.6% |
| with an error the checks catch | 4.3% | 5.0% | 4.2% | 4.4% |
| with an entity inside a literal | 11.1% | 10.3% | 1.5% | 2.8% |
| Inventory entries | 3630 | 3691 | 3886 | 3776 |
| cited by no statement | 13.5% | 13.9% | 12.4% | 8.5% |
| with an error the checks catch | 1.9% | 2.0% | 1.3% | 4.2% |
| Editors' links to minisites declared | 404 of 535 (75.5%) | 414 of 535 (77.4%) | 410 of 535 (76.6%) | 408 of 535 (76.3%) |
| tightly | 71.6% | 72.7% | 74.2% | 72.3% |
| Output tokens | 1,090,980 | 1,146,994 | 6,748,791 | 1,499,828 |
| USD | 0.376 | 0.365 | 2.026 | 0.596 |
| USD for the corpus, projected | 4.5 | 4.4 | 24.3 | 7.1 |
| Seconds per minisite | 98 | 96 | 1347 | 107 |

- **Thinking removes what the retries are for**: 0.8% of statements without an entity and
  1.5% with an entity inside a literal, against about 15% and 11%, and 20 retries for a
  detection against 328. Errors, unanchored statements and links stay about where they are.
- **At five times the cost and fourteen times the time.** 83% of its output is reasoning
  (5,028,576 tokens, besides the 655,360 of the ten calls at the cap); its answers are as
  long as the reference's.
- **It fails the rule's first condition.** Counted on the 100, the lost minisites' units
  unanswered and their calls failed, it leaves 16.1% of the units unanswered and 9.1% of its
  calls failed (2.3% on the 84). An extraction of the corpus (about USD 24 at the rate of the
  84; 26.5 counting what the lost minisites cost) is beyond the final run. GLM-5.3-Flash,
  whose reasoning is a third of its output against 83%, gets most of the gain on entities at
  less than a third of the cost.

#### An informal accuracy check: `data/audit/step1-accuracy/`

The statements of three runs, read against their source by one labeller (Claude, in the
session that chose the extractor), blind, on the design of `ROADMAP.md` 8.8. Each run got the
same 50 units: 25 sentences of the narratives and 25 entries of the chronologies, from 38
minisites (seed 20261126). Every unit's statements were shown as A, B and C, in an order drawn
per unit. No agreement was measured, so this is a check behind the choice, not a full
labelling; the sheet can be labelled again, blind (`README.md` there).

| | DeepSeek V4.1 Flash (reference) | GLM-5.3-Flash | DeepSeek V4 Flash 0731 |
|---|---|---|---|
| Statements | 86 | 75 | 71 |
| false or garbled | 3 (3%) | 3 (4%) | 6 (8%) |
| a role or the date wrong | 5 (6%) | 2 (3%) | 6 (8%) |
| faithful, less than the unit gives | 17 (20%) | 3 (4%) | 7 (10%) |
| correct | 61 (71%) | 67 (89%) | 52 (73%) |
| Units complete, under the prompt's rule on entities | 29 of 50 | 33 of 50 | 21 of 50 |

"Less than the unit gives" covers three cases: an entity left inside a literal, a statement
without an entity where one takes part, and a duplicate. A unit is complete when every fact it
states is there with all its participants. Under the prompt's rule, a fact in which no entity
takes part is not extracted, so four units owe nothing.

- **GLM-5.3-Flash is as faithful as the reference, and neither invents**: their wrong
  statements misread the unit. Both take «los hermanos coadjutores de la Compañía de Jesús»
  for the order, which then arrives in Chile in 1748. V4 Flash 0731 has twice as many, with
  the sample's one invention: for the women's first presidential vote (1952) it writes that
  Clotilde Garretón de Soffia took part in the electoral law.
- **The free measures count what separates them.** The reference's weak statements are
  entities inside literals and statements without an entity: Matta collaborates «con la
  biografía de Manuel Rodríguez», where GLM-5.3-Flash names Manuel Rodríguez as an entity.
- **No date of GLM-5.3-Flash is wrong**, those it took from the chronology included. The
  reference has two wrong and V4 Flash 0731 three, among them fiestas dated by the battles
  they remember.
- **What the free measures missed: GLM-5.3-Flash leaves more sentences silent.** On the 100
  it writes nothing for 20.0% of the narrative's sentences, against 11.9% for the reference
  (11.1% on its repeat; 9.1% for V4 Flash 0731).
  - 198 sentences are silent in GLM-5.3-Flash alone, and 45 in the reference alone.
  - Of a sample of 30 of the first, 12 state a fact with an entity that it missed («no todos
    los militares compartían la adhesión al neoliberalismo»). The other 18 have nothing to
    extract: no entity, an appraisal, or a sentence cut before its verb.
  - Of 12 of the second, 9 were misses of the reference.
  - Net, about 45 more facts with an entity are lost in 1,895 sentences, most of them
    background.

#### Added afterwards: Ling-3.0-flash and Hy4-flash

These are the two cheapest models of the tier: USD 3.3 and 4.4 for the corpus, by the
pipeline's measured tokens. The first selection left them out by its rules, not by a measure.
Ling-3.0-flash has a context of 128k against the 256k the selection asked, which no minisite
needs. Hy4-flash lost the one place for its tier to GLM-5.3-Flash. Both think unless given
`reasoning_effort: none`, which stops them. Each was piloted with thinking off and on; "on"
is the model's default, with the room and the timeout of DeepSeek's `@thinking-low-64k`
(`models.json`).

| | Ling-3.0-flash | the same, thinking | Hy4-flash | the same, thinking |
|---|---|---|---|---|
| Units unanswered | 19 of 86 | 42 of 86 (a minisite lost) | 0 | 0 |
| Failed calls | 6 of 21 (length) | 4 of 11 (length) | 0 of 13 | 0 of 9 |
| Statements | 90 | 49 | 155 | 136 |
| without an entity | 1.1% | 2.0% | 12.9% | 0.7% |
| unanchored in time | 1.1% | 6.1% | 11.6% | 9.6% |
| with an error the checks catch | 64.4% | 24.5% | 6.5% | 1.5% |
| Inventory entries with an error the checks catch | 15.7% | 4.3% | 1.9% | 0.0% |
| USD | 0.030 | 0.051 | 0.012 | 0.068 |
| Seconds per minisite | 471 | 1549 | 138 | 1134 |

- **Ling-3.0-flash fails the pilot, with thinking and without.** Its answers, not its
  reasoning, run to the cap: 16,384 tokens without thinking, 65,536 with it, where one
  minisite was lost. What it writes does not copy its sentence: the predicate of 57% of its
  statements is not in it. It was not run on the 100.
- **Hy4-flash on the 100** (`eval100-hy4-flash`), against the reference and GLM-5.3-Flash:

| | DeepSeek V4.1 Flash (reference) | the same, again | GLM-5.3-Flash | Hy4-flash |
|---|---|---|---|---|
| Units unanswered | 1 (0.0%) | 2 (0.1%) | 0 (0.0%) | 0 (0.0%) |
| Failed calls | 0 of 656 (0.0%) | 1 of 656 (0.2%) | 1 of 577 (0.2%) | 0 of 679 (0.0%) |
| Retries for a detection | 387 | 412 | 147 | 510 |
| Statements | 5663 | 5794 | 5445 | 6852 |
| per unit | 1.57 | 1.61 | 1.51 | 1.90 |
| with three or more participants | 32.8% | 32.0% | 32.5% | 32.3% |
| without an entity | 15.5% | 15.8% | 4.7% | 15.1% |
| unanchored in time | 20.1% | 20.1% | 15.2% | 23.8% |
| with an error the checks catch | 4.6% | 5.4% | 4.6% | 8.0% |
| with an entity inside a literal | 10.7% | 9.9% | 2.8% | 10.3% |
| Inventory entries | 4268 | 4332 | 4499 | 5187 |
| cited by no statement | 13.4% | 13.6% | 8.7% | 15.2% |
| with an error the checks catch | 1.9% | 2.1% | 4.5% | 2.0% |
| Editors' links to minisites declared | 477 of 647 (73.7%) | 487 of 647 (75.3%) | 484 of 647 (74.8%) | 524 of 647 (81.0%) |
| tightly | 70.5% | 71.4% | 71.4% | 77.0% |
| Output tokens | 1,297,583 | 1,346,633 | 1,781,941 | 1,762,899 |
| USD | 0.447 | 0.429 | 0.707 | 0.559 |
| USD for the corpus, projected | 4.5 | 4.3 | 7.1 | 5.6 |
| Seconds per minisite | 97 | 96 | 107 | 148 |

- **The rule.** Against the reference, Hy4-flash is better on two measures: links declared
  (81.0%), and statements without an entity (15.1%), by 0.4 points, just above the
  reference's own difference. It is worse on two (errors 8.0%, unanchored 23.8%) and level on
  entities inside literals. That is no majority, so GLM-5.3-Flash stays.
- **It covers more.** It leaves 3.3% of the narrative's sentences without a statement (11.9%
  for the reference, 20.0% for GLM-5.3-Flash). It writes 1.90 statements per unit and
  declares the most editors' links of any run (81.0%, 77.0% tightly).
- **Read against the source** on the same 50 units (`labels2.txt`). This part is not blind:
  GLM-5.3-Flash's side of the second sheet was recognised from the first.

| | Reference | GLM-5.3-Flash | V4 Flash 0731 | Hy4-flash |
|---|---|---|---|---|
| Statements | 86 | 75 | 71 | 107 |
| false or garbled | 3 (3%) | 3 (4%) | 6 (8%) | 4 (4%) |
| a role or the date wrong | 5 (6%) | 2 (3%) | 6 (8%) | 11 (10%) |
| faithful, less than the unit gives | 17 (20%) | 3 (4%) | 7 (10%) | 13 (12%) |
| correct | 61 (71%) | 67 (89%) | 52 (73%) | 79 (74%) |
| Units complete, under the prompt's rule on entities | 29 of 50 | 33 of 50 | 21 of 50 | 34 of 50 |
| Units silent | 1 | 3 | 4 | 0 |

  Hy4-flash is as faithful as the reference and GLM-5.3-Flash, and the most complete: no
  unit is silent. It has the most wrong roles and dates. Most of the dates are taken from
  context the text does not give, such as 1837 for a reason the narrative gives about the
  celebrations before that year.
- **In the pilot, thinking makes Hy4-flash's output clean** (1.5% of statements with an
  error, nothing retried) at 5.7 times the cost and 8 times the time. Its run on the 100 was
  stopped after 15 minisites; see the next section.
- The two models cost USD 0.71 (Ling-3.0-flash 0.08, Hy4-flash 0.63), DeepInfra's billing.

#### Thinking on and off, on the same texts

`eval100-hy4-flash-thinking` is Hy4-flash with its default thinking, given the room and the
timeout of DeepSeek's `@thinking-low-64k`. It was stopped by choice after 15 minisites.
- **On the 100 it would have cost about USD 4.7 and ten hours.** Its 15 minisites cost USD
  0.79 at 1,526 s each, against Hy4-flash's 0.08 and 161 s without thinking. That is about
  10 times the cost; an extraction of the corpus would cost about USD 52.
- **12% of its calls ran to the 65,536-token cap.** In three, the reasoning never ended. In
  the rest, the answer itself ran on after 23,000 to 30,000 tokens of reasoning. Counting the
  attempts lost on the minisites it did not finish, the run cost about USD 0.90.
- **Twelve minisites were written by both thinking runs**, the reference's and Hy4-flash's,
  so all four runs, and GLM-5.3-Flash, can be measured on the same texts:

| | DeepSeek V4.1 Flash (reference) | the same, thinking at `low` | Hy4-flash | Hy4-flash, thinking | GLM-5.3-Flash |
|---|---|---|---|---|---|
| Failed calls | 0 of 85 (0.0%) | 1 of 61 (1.6%) | 0 of 80 (0.0%) | 7 of 78 (9.0%) | 0 of 71 (0.0%) |
| Statements | 719 | 701 | 851 | 790 | 704 |
| with three or more participants | 36.6% | 38.2% | 33.8% | 43.7% | 35.4% |
| without an entity | 12.0% | 0.7% | 10.8% | 3.8% | 5.5% |
| unanchored in time | 18.1% | 20.1% | 17.3% | 10.4% | 16.5% |
| with an error the checks catch | 5.3% | 2.6% | 10.1% | 3.0% | 4.8% |
| with an entity inside a literal | 10.8% | 1.0% | 10.3% | 0.9% | 1.6% |
| Editors' links to minisites declared | 39 of 54 (72.2%) | 40 of 54 (74.1%) | 42 of 54 (77.8%) | 40 of 54 (74.1%) | 40 of 54 (74.1%) |
| Output tokens | 164,585 | 959,890 | 213,889 | 2,043,710 | 222,611 |
| USD | 0.058 | 0.289 | 0.068 | 0.584 | 0.090 |
| USD for the corpus, projected | 4.8 | 23.7 | 5.6 | 47.8 | 7.4 |
| Seconds per minisite | 98 | 1039 | 164 | 1430 | 112 |

- **Thinking does the same for both models.** Entities inside literals fall from about 10% to
  1%, statements without an entity and the errors the checks catch by half or more. The cost
  is 5 to 9 times the money and 9 to 11 times the time. GLM-5.3-Flash without thinking gets
  most of the gain at a fraction of the cost.
- **The limits.**
  - Neither thinking run finished the 100. The reference lost 16 minisites even with 65,536
    tokens of room, and 9 to 12% of Hy4-flash's calls failed.
  - The generations run away at temperature 0, the process's setting for repeatable answers,
    while the models' cards recommend 1.0 (DeepSeek V4.1 Flash) or 0.5 to 0.7 (DeepSeek-R1)
    for thinking. That confound was not tested.
  - Twelve minisites are enough for differences like 10% against 1%, not for small ones. They
    are the texts both thinking runs finished, which favours thinking.
- `python compare_runs.py <the five runs> --markdown --only
  data/output/eval100-hy4-flash-thinking data/output/eval100-deepseek-v4.1-flash-thinking-low`.

### Step 2: the judges

#### The screening test: `data/audit/judge-same-name/final-*.jsonl`

These are the 506 pairs of the same-name benchmark (above, "The entity judge on pairs of one
name"), asked of each candidate once, as the aligner asks them in a load. The test does not
involve the 100: its questions come from corpus-v3-01, and every judge gets the same ones.
`final.jsonl` is the current judge under the final instructions (2026-11-25); the rest were
run on 2026-11-26.

| Judge | Linked pairs split | Homonyms merged | Places, a town and its province kept apart | USD for the 506 |
|---|---|---|---|---|
| DeepSeek V4.1 Flash (current) | 4 of 300 (1.3%) | 8 of 126 (6.3%) | 7 of 44 | not measured |
| the same, again | 4 of 296 (1.4%) | 9 of 125 (7.2%) | 7 of 44 | 0.055 |
| the same, thinking at `low` | 3 of 298 (1.0%) | 6 of 126 (4.8%) | 5 of 44 | 0.107 |
| DeepSeek V4 Flash 0731 | 3 of 300 (1.0%) | 12 of 126 (9.5%) | 11 of 44 | 0.039 |
| Hy4-flash | 10 of 300 (3.3%) | 9 of 126 (7.1%) | 3 of 44 | 0.048 |
| Hy4-flash, thinking | 5 of 300 (1.7%) | 10 of 126 (7.9%) | 4 of 44 | 0.240 |
| GLM-5.3-Flash | 6 of 300 (2.0%) | 7 of 126 (5.6%) | 5 of 44 | 0.094 |
| Ling-3.0-flash | 12 of 300 (4.0%) | 23 of 126 (18.3%) | 8 of 44 | 0.047 |
| Gemma 4 26B A4B | 24 of 300 (8.0%) | 6 of 126 (4.8%) | 10 of 44 | 0.075 |

- **The rule** (`ROADMAP.md` 8.3): DeepSeek V4.1 Flash stays unless a judge is at least 25%
  cheaper and within 2 points of it on both error rates, or better on all three. The third,
  whole pages, is measured in a load. No judge passes, so the current judge stays and no other
  judge gets a load.
  - V4 Flash 0731 is 29% cheaper and splits fewer pairs, but merges 9.5% of homonyms: 2.75
    points over the current judge's 6.75.
  - Hy4-flash is within the margins (3.3% and 7.1%) but only 13% cheaper.
  - GLM-5.3-Flash and Gemma 4 cost more and are not better on both errors; Ling-3.0-flash is
    worse on both.
- **The current judge's noise.** Its two runs differ by 0.1 points on splits and 0.9 on
  merges. Five calls of the repeat and two of the thinking run failed at the endpoint: they
  shared DeepSeek with the two loads below. The counts leave them out.
- **Thinking, as a judge.**
  - DeepSeek's thinking judge is better on all three sets, but by one to three pairs each,
    which 506 pairs cannot reliably tell from noise, at twice the cost.
  - Hy4-flash's writes 978 tokens per call on median (p90 2,961, max 14,840), most of it
    reasoning. 46% of its calls are longer than the aligner's cap of 1,024 tokens, and with
    room it is no better than the current judge.
  - A thinking judge in a load would need that cap raised, which is a change to the process;
    neither gain justifies it.
- **The cap stays.** In the loads below, the current judge wrote runaway answers that the cap
  stopped at 1,024 tokens (4 of 507 predicate-judge calls); that is what it is for.
- The screening cost USD 0.71. `judge_bench.py run --max-tokens --timeout` gave the thinking
  judges room (16,384 tokens, 300 s). Since 2026-11-26 the results keep each call's tokens.

#### The loads of GLM-5.3-Flash's extraction

`eval100-glm-5.3-flash` is aligned by DeepSeek V4.1 Flash twice, each time into a database of
its own: `memoria-neo4j-eval100-glm` (Bolt 7700) and `memoria-neo4j-eval100-glm-repeat` (7686,
the repeat). The password is not in the repository. Ports 7687 to 7698 belong to earlier
containers and 7699 is kept for corpus-final, so the next loads of the evaluation take 7681 to
7685.
- **DeepSeek V4.1 Flash was overloaded at DeepInfra on 2026-11-26.**
  - Its judge calls took a median of 17 to 20 s, against the few seconds the aligner's timeout
    assumes, and 16 to 18% ran past the 45 s timeout and were asked again.
  - From 16:00 to 17:27 UTC, 7 of the 792 calls failed, and no decision was lost; neither load
    has a `judge:error` decision (537 and 580 judged decisions in their first 9 documents,
    `audit_alignment.py`). After the 2 "Model busy" and the 1 timeout, the aligner stopped
    the document and `load.py` tried it again: an unserved call is not a judgment. The 4
    runaways cut at the cap were asked again and answered.
  - A document took 10 to 25 minutes to load, where a document of corpus-v3-01 took about
    36 s.
  - Neither DeepInfra's status page (the model "Operational", no downtime) nor OpenRouter's
    endpoint data (100% uptime, no latency figures) showed it.
- **Nothing was charged for the waiting.** From 16:00 to 17:27 UTC DeepInfra billed USD 0.228
  for the model. The loads' 792 judge calls in Langfuse account for 0.065, and the two
  screening runs for 0.162. Attempts that timed out and refusals for "Model busy" were not
  billed.
- The loads were stopped at 4 and 5 documents and resumed with the same commands; a document
  already loaded is kept as it is. DeepSeek had recovered by the evening: the last documents
  took 20 to 40 s each.
- **The two graphs**, saved as `data/snapshots/eval100-glm-5.3-flash-100.json.gz` and
  `eval100-glm-5.3-flash-repeat-100.json.gz` (the `-full` ones, with embeddings, are local):

| | the 100, aligned by DeepSeek V4.1 Flash | the same, again |
|---|---|---|
| Statements loaded, of 5,445 extracted | 5,188 (257 without an entity) | 5,188 |
| Entities | 3,165 | 3,160 |
| in more than one minisite | 390 | 394 |
| Names merged into another entity | 196 | 200 |
| Names held by several entities of one type | 13 | 12 |
| Predicates | 1,177 | 1,200 |
| with several members | 219 | 219 |
| Decisions with `judge:error` | 1, a predicate | 1, a predicate |
| Facts stated in two or more texts | 258 | 252 |
| whose times do not overlap | 38 (15%) | 34 (13%) |
| Editors' pairs on one entity | 419 of 548 (76%) | 419 of 548 (76%) |
| Pages whole | 98 of 116 (84%) | 98 of 116 (84%) |
| tight links: pairs, pages whole | 87%, 99 of 112 (88%) | 87%, 99 of 112 (88%) |
| Entities reached from different pages | 30 | 32 |
| Judge calls | 6,384 | 6,384 |
| USD, the load's calls in Langfuse | 0.665 | 0.461 |

- **The judge's own noise is small.** The two loads agree on the editors' identities exactly
  (419 pairs, 98 pages). They differ by 5 entities, 4 merged names and 23 predicates: one
  run's predicate merges are another's separate predicates, since a merge depends on which
  member came first.
- **Only one decision in each graph was a `judge:error`:** a predicate left new after two
  unusable answers. In the first nine documents of each load there were none (above), and
  `validation-final-60` had two.
- **The repeat cost less only through the prompt cache.** Run beside the baseline, it found
  7.8 million of its input tokens cached, against 5.6. A load of the 100 costs about USD
  0.67, so the 891 documents `corpus-final` adds would cost about 5.9.
- `python metrics.py <the two snapshots>`; `python eval_links.py data/output/eval100-glm-5.3-flash
  <snapshot>`.

### Step 3: the two structures

`eval100-glm-5.3-flash-triples` is the triple method on the 100, by GLM-5.3-Flash, from its
own inventories of `eval100-glm-5.3-flash` (`batch.py --triples-from`). All 100 minisites were
written: 509 calls, none failed, every unit answered. It was loaded as the document graph
was, by DeepSeek V4.1 Flash into a database of its own (`memoria-neo4j-eval100-glm-triples`,
Bolt 7685), and saved as `data/snapshots/eval100-glm-5.3-flash-triples-100.json.gz`. Its
document graph is step 2's first load. Both have the same texts, the same inventories, the
same judge and aligner, and so they differ only in what step 2 of the extraction may write.
These texts were not the ones the prompts were written on.

| Indicator | document graph | triples |
|---|---|---|
| Items extracted | 5,445 statements | 7,452 triples |
| with three or more participants | 1,768 (32%) | 0 |
| Units with at least one | 3,195 of 3,598 (89%) | 3,178 (88%) |
| Distinct predicates | 1,681 | 2,690 |
| ending in a preposition | 22 (0%) | 4,262 (57%) |
| Unanchored in time | 825 (15%) | 1,073 (14%) |
| Without any entity (not loaded) | 257 (5%) | 130 (2%) |
| Inventory entries cited by none | 385 (9%) | 329 (7%) |
| Output characters per source character | 5.6 | 6.6 |
| In the graph: statements, entities | 5,188, 3,165 | 7,320, 3,195 |
| Canonical predicates (used once; with several members) | 1,177 (723; 219) | 1,680 (942; 368) |
| Facts in two or more texts, times not overlapping | 38 of 258 (15%) | 62 of 446 (14%) |
| Editors' links: pairs on one entity, pages whole | 419 of 548 (76%), 98 of 116 (84%) | 474 of 620 (76%), 102 of 120 (85%) |
| tight links: pairs, pages whole | 87%, 88% | 87%, 89% |
| Judge calls: entities, predicates (relabelling) | 3,794, 2,371 (219) | 3,816, 3,968 (368) |
| Decisions with `judge:error` | 1 predicate | 2 predicates |
| Extraction by step: the inventory (step 1), step 2 | 119 calls, USD 0.153; 458 calls, 1,388,752 output tokens, USD 0.554 | the same inventory, not asked again; 509 calls, 1,474,138 output tokens, USD 0.585 |
| USD: extraction, alignment | 0.707, 0.665 | 0.738 (0.585 + the inventory's 0.153), 0.857 |

- **The shared inventory, accounted for.** The triple method reads each unit and its document
  as the document graph's step 2 does, and writes triples from them. Only step 1, the entity
  inventory, is reused, so both graphs start from the same entities. Costs compare step 2
  with step 2 (USD 0.554 and 0.585, 6% more for the triples), or each extraction whole, with
  the inventory added to both (0.707 and 0.738). A triple pipeline of its own would make its
  own inventory; sharing one is the design that isolates the structure.
- **What the triple cannot hold, it splits.** 32% of the statements have three or more
  participants. As triples each becomes several, and the link between the participants
  besides the subject is gone, as with «senador por Tarapacá» in the validation.
  - The document graph's statements project to 8,112 subject-predicate-object triples, one
    per participant beside the first, against the 7,452 the triple method wrote.
  - So the projection is free in one direction only: triples cannot be put back together.
- **The predicate vocabulary grows by 60%.** The preposition joins the predicate in 57% of the
  triples. Canonicalization works harder: 3,968 predicate judgments against 2,371, 43% more
  canonical predicates, more of them used once. That is the larger share of the alignment's
  extra cost, 1.29 times the document graph's.
- **Time anchoring is level** (14% unanchored against 15%). In the validation the triples were
  worse.
- **Entity alignment is as good.** The editors' pairs land on one entity at 76% in both, and
  pages are whole at 84% and 85%. The triples cite more inventory entries (2% without an
  entity, against 5%), so more of the links reach the graph: 620 pairs against 548.
- **For step 4:** a triple load of the 891 would cost about USD 7.6 (0.857 per 100), and the
  document graph's about 5.9.
- `python metrics.py data/output/eval100-glm-5.3-flash data/output/eval100-glm-5.3-flash-triples`,
  then again on the two snapshots; `python eval_links.py data/output/eval100-glm-5.3-flash-triples
  <snapshot>`.

### Step 4: the whole corpus, in both structures

Two graphs of the 991 minisites, both extracted by GLM-5.3-Flash with the final prompts and
aligned by DeepSeek V4.1 Flash with the final aligner (ROADMAP.md, section 8.5). Each reuses the
100 of the evaluation sample byte for byte: `corpus-final` holds the files of
`eval100-glm-5.3-flash` and `corpus-final-triples` those of `eval100-glm-5.3-flash-triples`.
Each graph starts from its 100-document graph, restored from its snapshot, and the other 891
are loaded on top in file-name order.

- **The extractions** (2026-11-26, 8 calls at a time; no minisite failed):
  - `corpus-final`: the 891 for USD 6.60 (7.31 with the 100's 0.707).
  - `corpus-final-triples`: the triple method from `corpus-final`'s inventories, in passes as
    the document graphs were written, done 40 minutes after them. The 891 cost USD 5.33 (5.92
    with the 100's 0.585).
  - DeepInfra billed USD 11.93 for GLM-5.3-Flash from 19:00 UTC to the end of both, the sum
    the two runs recorded.
- **The triples load as the document graph does.** `--triples-from` writes contract version 3
  with one or two participants per statement, so `load.py` skips a document already in the
  graph and runs the judge 8 at a time for both.
- **The containers:** `memoria-neo4j-corpus-final` (Bolt 7699) and
  `memoria-neo4j-corpus-final-triples` (7684); the password is not in the repository. Docker's
  VM has 11.7 GB, so `memoria-neo4j-eval100-glm-repeat` and `memoria-neo4j-eval100-glm-triples`
  were stopped to leave room for both. Their data stays in their volumes and snapshots.
- **`corpus-final` loaded in 6 hours** (23:05 to 05:04 UTC, against the ten planned), with no
  network wait: 891 documents loaded and the 100 skipped.
  - Entity decisions: 35,790 judged, 19,773 matched, 260 vetoed, no judge error.
  - Predicate decisions: 15,026 judged, 9,933 matched, 43 inverse, 1,162 predicates
    redefined. 3 failed twice and stayed new (`judge:error`, on 6 statements; the graph has 7
    with the 100's one).
  - 33 judge answers ran to the 1,024-token cap and were asked again.
  - Judge tokens: 70.1 M prompt (37.7 M cached) and 5.5 M completion for the entities,
    19.2 M (8.3 M) and 2.8 M for the predicates. That is about USD 6.8 at the model's prices,
    against the 5.9 planned: a document costs more to align as the graph grows (more
    candidates per entry), and the plan scaled the 100 linearly.
  - Saved as `data/snapshots/corpus-final-991.json.gz` (20 MB; the `-full` one, 311 MB, is
    attached to the GitHub release `corpus-final`).
- **`corpus-final-triples` loaded in 7.6 hours** (23:38 to 07:16 UTC, beside the other), with
  no network wait: 891 documents loaded and the 100 skipped.
  - Entity decisions: 35,941 judged, 19,793 matched, 293 vetoed, no judge error.
  - Predicate decisions: 25,736 judged, 18,090 matched, 240 inverse, 2,124 predicates
    redefined. 7 failed twice and stayed new (`judge:error`, on 15 statements; the graph has
    17 with the 100's 2).
  - 64 judge answers ran to the cap and were asked again.
  - Judge tokens: 67.4 M prompt (39.3 M cached) and 5.5 M completion for the entities,
    35.1 M (14.9 M) and 4.9 M for the predicates. That is about USD 7.9, against the 7.6
    planned.
  - 31 triples repeated within their document were folded into one (2 in the 100), so the
    graph has 33 fewer than the 75,299 with an entity.
  - Saved as `data/snapshots/corpus-final-triples-991.json.gz` (21 MB; the `-full` one,
    390 MB, is attached to the same release).
- **What DeepInfra billed:** USD 14.77 for DeepSeek V4.1 Flash from 23:00 UTC to the end of
  both loads, the sum of their judge tokens at the model's prices (6.83 and 7.93). The 0.38 it
  billed from 19:00 to 23:00, before either began, is the end of the loads of steps 2 and 3
  (the last ended at 19:31). Step 4 cost USD 26.7 in all (11.93 the extractions, 14.77 the
  loads, 0.01 the embeddings), against the 25.2 planned, and left a balance of USD 0.49.

| | corpus-v3-01 | corpus-final | corpus-final-triples |
|---|---|---|---|
| Extracted by; aligner | DeepSeek V4.1 Flash, prompts v3; the aligner before the revision | GLM-5.3-Flash, prompts `final`; the final aligner | the same, from `corpus-final`'s inventories |
| Items extracted | 58,354 statements | 55,571 statements | 76,318 triples |
| with three or more participants | 17,273 (30%) | 17,870 (32%) | 0 |
| without any entity (not loaded) | 11,133 (19%) | 2,239 (4%) | 1,019 (1%) |
| with an entity inside a literal | 8,854 (15%) | 1,264 (2%) | 1,532 (2%) |
| unanchored in time | 12,811 (22%) | 6,892 (12%) | 9,811 (13%) |
| Units with at least one item, of 35,929 | 34,023 (95%) | 32,430 (90%) | 32,213 (90%) |
| Inventory entries cited by none | 7,063 of 42,557 (17%) | 3,751 of 44,019 (9%) | 3,544 of 44,008 (8%) |
| Distinct predicates | 4,231 | 9,868 | 17,165 |
| ending in a preposition | 401 (1%) | 161 (0%) | 43,432 (57%) |
| In the graph: sources, statements, entities | 990, 47,199, 18,216 | 991, 53,331, 19,531 | 991, 75,266, 19,729 |
| entities in more than one minisite | 4,369 (24%) | 4,822 (25%) | 4,870 (25%) |
| names merged into another entity | 1,983 | 3,705 | 3,731 |
| type-crossing merges | 253 | 390 | 412 |
| names held by several entities of one type | 0 | 255 | 245 |
| statements that name one entity twice | 50 | 247 | 122 |
| statements on a `judge:error` predicate | 4 | 7 | 17 |
| Canonical predicates (used once; with several members) | 2,406 (1,132; 451) | 5,749 (3,587; 1,203) | 8,986 (5,003; 2,188) |
| Facts in two or more texts, times not overlapping | 628 of 3,756 (17%) | 568 of 4,196 (14%) | 989 of 6,459 (15%) |
| Editors' links: pairs on one entity | 44,074 of 52,069 (85%) | 58,371 of 64,498 (91%) | 59,311 of 65,011 (91%) |
| pages whole | 886 of 1,148 (77%) | 982 of 1,261 (78%) | 983 of 1,267 (78%) |
| tight links: pairs, pages whole | 94%, 888 of 1,096 (81%) | 94%, 987 of 1,197 (82%) | 95%, 987 of 1,204 (82%) |
| Extraction by step: the inventory (step 1), step 2 | 1,188 calls, USD 1.278; 4,584 calls, 8,576,366 output tokens, USD 2.966 | 1,189 calls, USD 1.548; 4,597 calls, 14,513,916 output tokens, USD 5.759 | the same inventory, not asked again; 5,180 calls, 15,061,645 output tokens, USD 5.919 |
| Judged in the 891's load: entities, predicates (redefined) | – | 35,790, 15,026 (1,162) | 35,941, 25,736 (2,124) |
| USD: extraction, alignment | 4.25, 1.6 | 7.31, about 7.5 (0.665 for the 100, 6.8 for the 891) | 7.47 (5.92 + the inventory's 1.55), about 8.8 (0.857, 7.9) |

- **The extraction's anomalies fall at full scale as they did on the 100.** Statements without
  an entity go from 19% to 4%, entities inside literals from 15% to 2%, and the unanchored
  from 22% to 12%. Fewer statements are extracted, but more reach the graph: 53,331 against
  47,199.
- **The editors' identities hold better:** 91% of the linked pairs on one entity against 85%,
  over more pairs, since more mentions are loaded. Whole pages and tight links are level.
- **255 names are held by several entities of one type, where corpus-v3-01 had none.** The
  final aligner judges every pair of one name, where corpus-v3-01 joined 3,672 entities by an
  exact name. By canonical name they are 217 names on 487 entities. The most frequent are
  works and organizations of one name in different texts and times: 8 entities named
  «Junta de Gobierno», 6 «Obras completas», 5 «Poesías», 4 «El Día» and 4 «El Heraldo», and
  3 «Partido Nacional». Some may be merges the judge missed: «diputado» (a role) on 4 entities,
  and «Ricardo García» on 4. To read.
  - The triples' graph has 245: 209 canonical names on 467 entities, 169 of the names shared
    with the document graph. The same kinds lead (7 «Doctor Honoris Causa», 6 «Junta de
    Gobierno», 6 «Obras completas», 5 «Prospecto»), and «Teatro Victoria», a place on 4
    entities, is one more to read.
- **A fact stated twice is mostly a minisite repeating itself; a date disagreement is mostly
  between minisites.** Of `corpus-final`'s 4,196 facts (one canonical predicate with one set of
  entities) stated in two or more texts, 2,269 are only a minisite's presentation and
  chronology, and 1,927 span two or more minisites. Of the 568 whose times do not overlap, 339
  disagree between minisites and 229 only between a minisite's two texts. The 4,196 and the 568
  are `metrics.py`'s, by text; the splits group the same statements by their `Source`, the
  minisite.
- **The two structures at the corpus behave as on the 100.**
  - What the triple cannot hold, it splits. `corpus-final`'s 55,571 statements project to
    82,731 triples, one per participant beside the first, and the triple method wrote 76,318.
  - The preposition joins the predicate in 57% of the triples, and the vocabulary grows by
    74% (17,165 distinct predicates against 9,868). The canonical predicates are 56% more
    (8,986 against 5,749), 5,003 of them used once.
  - The entities come out alike: 19,729 against 19,531, a quarter of them in more than one
    minisite. The editors' links hold equally: 91% of the pairs and 78% of the pages whole.
    The triples leave fewer items without an entity (1% against 4%), so a few more links reach
    the graph: 65,011 pairs against 64,498.
  - Time anchoring is level: 13% unanchored against 12%.
- **The triples cost a little more to extract and more to align.** Step 2 of the extraction
  costs them 3% more (USD 5.92 against 5.76, where the 100 gave 6%). Their alignment costs 1.17
  times the document graph's (USD 8.79 against 7.50, where the 100 gave 1.29).
  - In the load of the 891, the predicates cost 1.8 times as much to align: USD 3.46 against
    1.92.
  - The entities are judged alike in both and are the larger part at this size: USD 4.48 and
    4.91. Their judge calls grew about 9.4 times for 8.9 times the documents, while the
    predicates' grew about 6.4 times.
- `python metrics.py data/output/corpus-v3-01 data/output/corpus-final
  data/output/corpus-final-triples`, then again on the three snapshots
  (`data/snapshots/corpus-v3-01-991.json.gz`, `corpus-final-991.json.gz`,
  `corpus-final-triples-991.json.gz`); `python eval_links.py <run> <its snapshot>` for each.
  - The extraction by step sums each file's `calls` by `step`; the retries are step 2's.
  - The projection counts, for each statement, its participants beside the first, at least one.
  - The costs of the loads are their logged judge tokens at the model's prices, checked against
    `python billing.py --from 2026-11-26T23:00 --to <the end>`.

### How the evaluation's numbers are made

From `DEMO/`, offline unless noted:
- **The extraction tables:** `python compare_runs.py <run folders> --markdown`, with
  `--only <folders>` for the same texts (`tests/test_compare_runs.py`).
- **The anomalies and the editors' links:** `python metrics.py <run folders>` for the
  anomalies; `python eval_links.py <run>` for the links.
- **The accuracy check:** `data/audit/step1-accuracy/` (`tally.py`, `tally2.py`).
- **The judge screening:** `python judge_bench.py report data/audit/judge-same-name/final*.jsonl`.
- **What a run cost, as DeepInfra billed it** (free, online): `python billing.py` for the
  month, `--from --to` for a window.
- **Langfuse readings** (free, online): `python langfuse_report.py reasoning <run>` for a run's
  reasoning tokens; `python langfuse_report.py calls --from <UTC> --to <UTC> --names
  entity-judge predicate-judge --every 10` for the calls of a window.
- **The judged decisions of a load, as a sheet to label:** `python audit_alignment.py
  <session>`. It reads the session's observations, because Langfuse retired the trace
  listing it used.
