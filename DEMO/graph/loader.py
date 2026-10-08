"""Graph loader: an extraction output (DocumentExtraction) -> reified graph in Neo4j.

Two paths share one Statement shape. The NAIVE load deduplicates entities and predicates by
exact normalized string only (no embeddings, no LLM) and is kept as a baseline. The ALIGNED
load resolves them with the semantic aligners. Everything is idempotent (MERGE on
deterministic keys/ids), so re-loading the same extraction never duplicates.
"""

from __future__ import annotations

import hashlib
from typing import List, Optional

from extraction.schema import DocumentExtraction, RawTriple, temporal_interval
from extraction.tracing import call_kwargs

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


def statement_props(doc: DocumentExtraction, t: RawTriple,
                    load_trace_id: Optional[str] = None) -> dict:
    """Every property of one Statement node, for both load paths.

    Grouped by what a query needs: the assertion; its time, both as the model wrote it and
    as a queryable interval; where it sits in the source; and how it was produced -- which
    extraction run and trace, and which load trace aligned its entities. Together the last
    two make a statement auditable end to end: source span -> extraction call ->
    alignment decision -> node.

    `sentence_index` keeps its old name for continuity, but holds the unit index, which is a
    block for chronologies and a sentence otherwise (see `unit_kind`).
    """
    interval = temporal_interval(t.temporal)
    return {
        # the assertion
        "predicate_raw": t.predicate_raw,
        "confidence": t.confidence,
        "notes": t.notes,
        "subject_surface": t.subject.surface,
        "object_surface": t.object.surface if t.object is not None else None,
        # time, as extracted and as an interval (None ends are open; None start+end: no time)
        "time_value": t.temporal.value,
        "time_kind": t.temporal.kind.value,
        "time_explicit": t.temporal.explicit,
        "time_start": interval.start if interval else None,
        "time_end": interval.end if interval else None,
        "time_precision": interval.precision if interval else None,
        # where in the source
        "doc_id": doc.source.doc_id,
        "doc_part": doc.source.part,
        "sentence": t.provenance.text,
        "sentence_index": t.provenance.unit_index,
        "unit_kind": t.provenance.unit_kind.value,
        "char_start": t.provenance.char_start,
        "char_end": t.provenance.char_end,
        # how it was produced
        "extraction_method": doc.run.method,
        "extraction_model": doc.run.model,
        "extracted_at": doc.run.started_at,
        "extraction_trace_id": doc.run.trace_id,
        "pass_index": t.pass_index,
        "context_kind": t.context.kind.value,
        "context_digest": t.context.digest,
        # None rather than []: an empty list property is removed on write, and queries
        # read it back with coalesce(st.anomalies, []) either way.
        "anomalies": t.anomalies or None,
        "load_trace_id": load_trace_id,
    }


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
  ON CREATE SET st += row.st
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
            "st": statement_props(doc, t),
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
  ON CREATE SET st += row.st
MERGE (st)-[:SUBJECT]->(subj)
MERGE (st)-[:HAS_PREDICATE]->(pred)
MERGE (st)-[:FROM]->(src)
FOREACH (_ IN CASE WHEN obj IS NOT NULL THEN [1] ELSE [] END |
  MERGE (st)-[:OBJECT]->(obj)
)
"""


def load_document_aligned(conn, doc: DocumentExtraction, article_id: str,
                          aligner, pred_aligner, client, embed_model: str,
                          load_trace_id: Optional[str] = None, traced: bool = False) -> int:
    """Resolve subjects/objects (entity aligner) AND predicates (predicate aligner)
    inductively, then write statements pointing at the resolved canonical nodes.
    Intransitive assertions (object is None) produce a SUBJECT-only Statement."""
    from .embeddings import embed_texts

    names = sorted({t.subject.canonical_guess for t in doc.triples}
                   | {t.object.canonical_guess for t in doc.triples if t.object is not None})
    preds = sorted({t.predicate_raw for t in doc.triples})
    vmap = dict(zip(names, embed_texts(
        client, names, model=embed_model,
        extra=call_kwargs(traced, "embed-entity-names", n=len(names)))))
    pmap = dict(zip(preds, embed_texts(
        client, preds, model=embed_model,
        extra=call_kwargs(traced, "embed-predicates", n=len(preds)))))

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
        pred_key = pred_aligner.align(
            t.predicate_raw, pmap[t.predicate_raw],
            subject=(t.subject.canonical_guess, t.subject.type.value),
            obj=(t.object.canonical_guess, t.object.type.value) if has_object else None,
            sentence=t.provenance.text,
        )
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
            "pred_key": pred_key,
            "stmt_id": _hid("s_", stmt_basis),
            "st": statement_props(doc, t, load_trace_id),
        })
    if rows:
        conn.write(ALIGNED_STMT_QUERY, rows=rows)
    return len(rows)
