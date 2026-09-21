"""Step 2a loader: a Step-1 DocumentExtraction JSON -> reified graph in Neo4j.

This is the NAIVE load: entities and predicates are deduplicated by *exact normalized
string* only (no embeddings, no LLM). Semantic entity alignment is Step 2b; predicate
normalization is Step 2c. Everything here is idempotent (MERGE on deterministic keys/ids),
so re-running never duplicates.
"""

from __future__ import annotations

import hashlib
from typing import List

from extraction.schema import DocumentExtraction

# Suffixes that mark a file as one part of a larger article (narrative vs chronology), so
# both resolve to the same logical Source.
_PART_SUFFIXES = ("_Memoria_Chilena", "_Chronology")


def derive_article_id(doc_id: str) -> str:
    """Fallback only: `SourceMeta.article_id` is authoritative when the extractor set it."""
    for suf in _PART_SUFFIXES:
        if doc_id.lower().endswith(suf.lower()):
            return doc_id[: -len(suf)]
    return doc_id


def _norm(s: str) -> str:
    return " ".join(s.split()).casefold()


def _hid(prefix: str, key: str) -> str:
    return prefix + hashlib.sha1(key.encode("utf-8")).hexdigest()[:12]


def _ekey(name: str) -> str:
    """Entity key for the NAIVE path: a hash of the exact normalized name.

    Exact-string dedup is what this baseline *is*, so the name alone seeds the key. Opaque
    and equal to `Entity.id`, matching the aligned path's shape -- but the aligned path
    seeds its keys from name+type, so the two schemes are not interchangeable and
    `load.py` refuses to mix them in one database.
    """
    return _hid("e_", _norm(name))


LOAD_QUERY = """
UNWIND $rows AS row
MERGE (src:Source {article_id: row.article_id})
  ON CREATE SET src.title = row.src_title, src.author = row.src_author,
                src.url = row.src_url, src.license = row.src_license
  ON MATCH SET src.title = coalesce(row.src_title, src.title),
               src.author = coalesce(row.src_author, src.author),
               src.url = coalesce(row.src_url, src.url),
               src.license = coalesce(row.src_license, src.license)
MERGE (subj:Entity {key: row.subj_key})
  ON CREATE SET subj.id = row.subj_key, subj.canonical_name = row.subj_name,
                subj.type = row.subj_type,
                subj.aliases = CASE WHEN row.subj_surface IS NULL THEN []
                                    ELSE [row.subj_surface] END
  ON MATCH SET subj.aliases =
    CASE WHEN row.subj_surface IS NULL OR row.subj_surface IN subj.aliases THEN subj.aliases
         ELSE subj.aliases + row.subj_surface END
MERGE (pred:Predicate {key: row.pred_key})
  ON CREATE SET pred.id = row.pred_key, pred.label = row.pred_label,
                pred.members = [row.predicate_raw]
  ON MATCH SET pred.members =
    CASE WHEN row.predicate_raw IN pred.members THEN pred.members
         ELSE pred.members + row.predicate_raw END
MERGE (st:Statement {id: row.stmt_id})
  ON CREATE SET st.predicate_raw = row.predicate_raw,
                st.time_value = row.time_value, st.time_kind = row.time_kind,
                st.time_explicit = row.time_explicit, st.confidence = row.confidence,
                st.notes = row.notes, st.sentence = row.sentence,
                st.sentence_index = row.sentence_index, st.char_start = row.char_start,
                st.char_end = row.char_end, st.doc_id = row.doc_id,
                st.subject_surface = row.subj_surface, st.object_surface = row.obj_surface,
                st.extraction_model = row.extraction_model, st.extracted_at = row.extracted_at
MERGE (st)-[:SUBJECT]->(subj)
MERGE (st)-[:HAS_PREDICATE]->(pred)
MERGE (st)-[:FROM]->(src)
FOREACH (_ IN CASE WHEN row.has_object THEN [1] ELSE [] END |
  MERGE (obj:Entity {key: row.obj_key})
    ON CREATE SET obj.id = row.obj_key, obj.canonical_name = row.obj_name,
                  obj.type = row.obj_type,
                  obj.aliases = CASE WHEN row.obj_surface IS NULL THEN []
                                     ELSE [row.obj_surface] END
    ON MATCH SET obj.aliases =
      CASE WHEN row.obj_surface IS NULL OR row.obj_surface IN obj.aliases THEN obj.aliases
           ELSE obj.aliases + row.obj_surface END
  MERGE (st)-[:OBJECT]->(obj)
)
"""


def build_rows(doc: DocumentExtraction, article_id: str) -> List[dict]:
    src = doc.source
    rows: List[dict] = []
    for t in doc.triples:
        subj_key = _ekey(t.subject.canonical_guess)
        has_object = t.object is not None
        obj_key = _ekey(t.object.canonical_guess) if has_object else ""
        pred_key = _hid("p_", _norm(t.predicate_raw))
        stmt_basis = "|".join([
            _norm(t.subject.canonical_guess),
            _norm(t.predicate_raw),
            _norm(t.object.canonical_guess) if has_object else "",
            t.temporal.value or "", t.temporal.kind.value,
            article_id, src.doc_id,
            str(t.provenance.unit_index), str(t.provenance.char_start),
        ])
        rows.append({
            "article_id": article_id,
            "src_title": src.title, "src_author": src.author,
            "src_url": src.url, "src_license": src.license,
            "doc_id": src.doc_id,
            "subj_key": subj_key,
            "subj_name": t.subject.canonical_guess, "subj_type": t.subject.type.value,
            "subj_surface": t.subject.surface,
            "has_object": has_object,
            "obj_key": obj_key,
            "obj_name": t.object.canonical_guess if has_object else None,
            "obj_type": t.object.type.value if has_object else None,
            "obj_surface": t.object.surface if has_object else None,
            "pred_key": pred_key,
            "pred_label": t.predicate_raw, "predicate_raw": t.predicate_raw,
            "stmt_id": _hid("s_", stmt_basis),
            "time_value": t.temporal.value, "time_kind": t.temporal.kind.value,
            "time_explicit": t.temporal.explicit,
            "confidence": t.confidence, "notes": t.notes,
            "sentence": t.provenance.text,
            "sentence_index": t.provenance.unit_index,
            "char_start": t.provenance.char_start,
            "char_end": t.provenance.char_end,
            "extraction_model": doc.run.model, "extracted_at": doc.run.started_at,
        })
    return rows


def load_document(conn, doc: DocumentExtraction, article_id: str) -> int:
    rows = build_rows(doc, article_id)
    if rows:
        conn.write(LOAD_QUERY, rows=rows)
    return len(rows)


# --------------------------------------------------------------------------------------
# Step 2b: aligned load (entities resolved by the semantic aligner; predicates still naive)
# --------------------------------------------------------------------------------------

ALIGNED_STMT_QUERY = """
UNWIND $rows AS row
MATCH (subj:Entity {key: row.subj_key})
MATCH (pred:Predicate {key: row.pred_key})
OPTIONAL MATCH (obj:Entity {key: row.obj_key})
MERGE (src:Source {article_id: row.article_id})
  ON CREATE SET src.title = row.src_title, src.author = row.src_author,
                src.url = row.src_url, src.license = row.src_license
  ON MATCH SET src.title = coalesce(row.src_title, src.title),
               src.author = coalesce(row.src_author, src.author),
               src.url = coalesce(row.src_url, src.url),
               src.license = coalesce(row.src_license, src.license)
MERGE (st:Statement {id: row.stmt_id})
  ON CREATE SET st.predicate_raw = row.predicate_raw,
                st.time_value = row.time_value, st.time_kind = row.time_kind,
                st.time_explicit = row.time_explicit, st.confidence = row.confidence,
                st.notes = row.notes, st.sentence = row.sentence,
                st.sentence_index = row.sentence_index, st.char_start = row.char_start,
                st.char_end = row.char_end, st.doc_id = row.doc_id,
                st.subject_surface = row.subj_surface, st.object_surface = row.obj_surface,
                st.extraction_model = row.extraction_model, st.extracted_at = row.extracted_at
MERGE (st)-[:SUBJECT]->(subj)
MERGE (st)-[:HAS_PREDICATE]->(pred)
MERGE (st)-[:FROM]->(src)
FOREACH (_ IN CASE WHEN obj IS NOT NULL THEN [1] ELSE [] END |
  MERGE (st)-[:OBJECT]->(obj)
)
"""


def load_document_aligned(conn, doc: DocumentExtraction, article_id: str,
                          aligner, pred_aligner, client, embed_model: str) -> int:
    """Resolve subjects/objects (entity aligner) AND predicates (predicate aligner)
    inductively, then write statements pointing at the resolved canonical nodes.
    Intransitive assertions (object is None) produce a SUBJECT-only Statement."""
    from .embeddings import embed_texts

    names = sorted({t.subject.canonical_guess for t in doc.triples}
                   | {t.object.canonical_guess for t in doc.triples if t.object is not None})
    preds = sorted({t.predicate_raw for t in doc.triples})
    vmap = dict(zip(names, embed_texts(client, names, model=embed_model)))
    pmap = dict(zip(preds, embed_texts(client, preds, model=embed_model)))

    src = doc.source
    rows: List[dict] = []
    for t in doc.triples:
        subj_key = aligner.align(t.subject.canonical_guess, t.subject.type.value,
                                 t.subject.surface or "", vmap[t.subject.canonical_guess],
                                 sentence=t.provenance.text, notes=t.notes)
        has_object = t.object is not None
        obj_key = aligner.align(t.object.canonical_guess, t.object.type.value,
                                t.object.surface or "", vmap[t.object.canonical_guess],
                                sentence=t.provenance.text, notes=t.notes) \
            if has_object else ""
        pred_key = pred_aligner.align(t.predicate_raw, pmap[t.predicate_raw])
        # Statement identity uses the raw predicate (stable, independent of alignment).
        stmt_basis = "|".join([
            subj_key, _norm(t.predicate_raw), obj_key,
            t.temporal.value or "", t.temporal.kind.value,
            article_id, src.doc_id,
            str(t.provenance.unit_index), str(t.provenance.char_start),
        ])
        rows.append({
            "article_id": article_id,
            "src_title": src.title, "src_author": src.author,
            "src_url": src.url, "src_license": src.license,
            "doc_id": src.doc_id,
            "subj_key": subj_key, "obj_key": obj_key,
            "subj_surface": t.subject.surface,
            "obj_surface": t.object.surface if has_object else None,
            "pred_key": pred_key, "predicate_raw": t.predicate_raw,
            "stmt_id": _hid("s_", stmt_basis),
            "time_value": t.temporal.value, "time_kind": t.temporal.kind.value,
            "time_explicit": t.temporal.explicit,
            "confidence": t.confidence, "notes": t.notes,
            "sentence": t.provenance.text,
            "sentence_index": t.provenance.unit_index,
            "char_start": t.provenance.char_start,
            "char_end": t.provenance.char_end,
            "extraction_model": doc.run.model, "extracted_at": doc.run.started_at,
        })
    if rows:
        conn.write(ALIGNED_STMT_QUERY, rows=rows)
    return len(rows)
