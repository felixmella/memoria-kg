# KG Demo — Step 1: Raw extraction

Turns any historical source text into structured, provenance-tagged Subject–Predicate–
Object triples ready to be loaded into a knowledge graph. **No database and no alignment
yet** — this step only produces the faithful raw material (raw predicates, entity
surface + best canonical guess, temporal info, sentence-level provenance) that Step 2
(entity/predicate alignment + Neo4j insertion) will consume.

## How it works

1. The text is segmented into sentences **in Python**, keeping exact character offsets
   (`extraction/segment.py`). Provenance is therefore deterministic and verifiable.
2. For each sentence, one structured LLM call receives the **target sentence + the broader
   document context**. The model decides whether the sentence asserts a placeable fact and,
   if so, returns the triples — resolving implicit subjects/objects/dates from the context
   (`extraction/extract.py`). Predicates are kept **verbatim** (no normalization).
3. We attach the sentence's offsets to each triple and write a `DocumentExtraction` JSON
   (`extraction/schema.py`).

## Setup

```bash
py -3.13 -m venv .venv
.venv\Scripts\activate          # PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env          # then paste your OPENAI_API_KEY into .env
```

## Run

```bash
# Inspect segmentation only — no API key, no calls:
python run.py data/input/sample_synthetic.txt --segment-only

# Full extraction -> data/output/<doc_id>.json
python run.py data/input/sample_synthetic.txt
python run.py data/input/sample_synthetic.txt --model gpt-4.1
```

Drop any `.txt` historical source into `data/input/` and point `run.py` at it.
