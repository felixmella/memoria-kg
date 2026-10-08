# Extraction runs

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
- (to fill: the chunk-size sweeps, gleaning, and the terra tier)

## Builds

| Folder | Contents | Extraction | Graph |
|---|---|---|---|
| `build-01` (2026-09-22) | Pedro Aguirre Cerda, González Videla, Juan Antonio Ríos (narrative + chronology), El boxeo en Chile (narrative) | gpt-5.4, prompt v2; narratives sequential-state (chunk 2000), chronologies unit-context with the narrative as context | snapshot `data/snapshots/build-01.json.gz`; judge gpt-5.4 |

| build-02 (2026-10-08) | the same seven files, re-aligned (no re-extraction; graph only) | build-01's | snapshot `data/snapshots/build-02.json.gz`; judge **gpt-5.4-mini**; aligner after the review fixes |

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
