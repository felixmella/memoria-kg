"""Graph loader for document graphs (schema version 3).

Each statement is a small star: a Statement node with one `ARG` edge per entity that takes
part in it, the role on the edge. Literals, time and the source unit stay on the node.

    (Statement)-[:ARG {role, order}]->(Entity)
    (Statement)-[:HAS_PREDICATE]->(Predicate)
    (Statement)-[:FROM]->(Source)
    (Entity)-[:MENTIONED_IN {entry_id, name, forms, description, route, score, reason}]->(Source)

`MENTIONED_IN` is the record of one alignment decision: the inventory entry as the document
declared it, and how it was resolved. An entity has one per entry that landed on it.

Alignment is per document: each inventory entry a statement cites is resolved once, then each
normalized predicate, then the statements are written. What is not loaded, and counted:
statements without any entity (they connect to nothing) and entries no statement cites.

*A document can be tried again.* The model endpoint fails in the middle of documents (a
corpus load of hours meets several outages), and load.py then runs the document again. Each
decision is therefore written when it is taken: an entry's on its `MENTIONED_IN`, a
predicate's in `Source.pending_predicates` until the statements are in. The second attempt
reads them and asks nothing twice. Decisions kept only in memory until the end of the
document, as they were, made the second attempt judge every entry again, now against the
entities the first attempt had created.

*The Source records its load* (`load_record`): what was extracted from the minisite and how
much of it is in the graph, and the judge, the embeddings, the floors and the prompt version
it was aligned with. A graph then says how it was built without its Langfuse traces.

A v3 graph does not mix with a v2 one (`SUBJECT`/`OBJECT`); `load.py` refuses.
"""

from __future__ import annotations

import json
from typing import Dict, List, NamedTuple, Optional

from extraction.docgraph import DocumentGraph, InventoryEntry, StoredStatement, compact
from extraction.schema import _flat, temporal_interval
from extraction.tracing import call_kwargs

from .aligner import Resolution, _now
from .doc_aligner import ALIGN_PROMPT_VERSION
from .loader import _hid, _norm

LITERAL = "LITERAL"


class GraphLoadResult(NamedTuple):
    statements: int   # written by this load
    existing: int     # already in the graph (a re-load); left untouched
    duplicates: int   # statements identical to an earlier one of the same document, folded
    skipped: int      # statements with no resolvable entity among their arguments; not loaded
    entries: int      # inventory entries aligned
    merged_entries: int  # entries that landed on an entity another entry of the document holds


def loadable_arguments(st: StoredStatement, entries: Dict[str, InventoryEntry]) -> List[dict]:
    """The statement's arguments in order, each with what it is: an inventory entry that
    exists, or a literal. An argument that is neither (an unknown id, an empty value) is left
    out; the extraction already recorded it as an anomaly."""
    args = []
    for order, a in enumerate(st.args):
        entity_id = (a.entity or "").strip()
        if entity_id in entries:
            args.append({"order": order, "role": a.role.strip(), "entry": entries[entity_id]})
        elif a.literal and a.literal.strip() and not entity_id:
            args.append({"order": order, "role": a.role.strip(), "literal": a.literal.strip()})
    return args


def shares_a_form(a: InventoryEntry, b: InventoryEntry) -> bool:
    """Whether two entries of one document name something alike: a name or form of one is a
    name or form of the other."""
    def names(e):
        return {_flat(x) for x in [e.name, *e.forms] if x and x.strip()}
    return bool(names(a) & names(b))


def signature_of(args: List[dict]) -> List[str]:
    """The roles a statement uses and the type of each argument: `sujeto→PERSON`, `en→ORG`,
    `como→LITERAL`."""
    seen: List[str] = []
    for a in args:
        kind = a["entry"].type.value if "entry" in a else LITERAL
        item = f"{a['role']}→{kind}"
        if item not in seen:
            seen.append(item)
    return seen


def usage_of(using: List[tuple]) -> tuple:
    """A predicate's signature in a document (each item once, in order of appearance) and its
    usage there: how many statements use it, how many of them with an `objeto`, and how many
    statements show each signature item."""
    signature: List[str] = []
    counts: Dict[str, int] = {}
    with_object = 0
    for _, args in using:
        items = signature_of(args)
        signature += [s for s in items if s not in signature]
        for s in items:
            counts[s] = counts.get(s, 0) + 1
        with_object += any(a["role"] == "objeto" for a in args)
    return signature, {"statements": len(using), "objeto": with_object, "signature": counts}


def statement_id(st: StoredStatement, args: List[dict], article_id: str) -> str:
    """A Statement's identity: the statement as extracted and where it was read, never how it
    was aligned. Built from the names of the inventory entries, not their local ids, which
    can change between two extractions of one document."""
    basis = "|".join([
        _norm(st.predicate),
        ";".join(f"{_norm(a['role'])}={_norm(a['entry'].name) if 'entry' in a else _norm(a['literal'])}"
                 for a in args),
        st.time.value or "", st.time.kind.value,
        article_id, st.provenance.part,
        str(st.provenance.unit_index), str(st.provenance.char_start),
    ])
    return _hid("s_", basis)


def statement_props(doc: DocumentGraph, st: StoredStatement, args: List[dict],
                    resolved: Dict[str, str], part_doc_id: str,
                    load_trace_id: Optional[str], pred) -> dict:
    """Every property of one Statement node of a document graph."""
    interval = temporal_interval(st.time)
    literals = [a for a in args if "literal" in a]
    cited = {a["entry"].id for a in args if "entry" in a}
    anomalies = []
    if len({resolved[i] for i in cited}) < len(cited):
        # The general form of v2's subject-equals-object: the text named two things, and
        # alignment made them one.
        anomalies.append("two entries of this statement were aligned to the same entity")
    return {
        # the statement, as extracted
        "schema_version": doc.run.schema_version,
        "predicate": st.predicate,
        "predicate_text": st.predicate_text,
        "compact": compact(st, doc.names),
        "n_args": len(args),
        "literal_roles": [a["role"] for a in literals] or None,
        "literal_values": [a["literal"] for a in literals] or None,
        "args_json": json.dumps([
            {"role": a["role"], "literal": a["literal"]} if "literal" in a else
            {"role": a["role"], "entity": resolved[a["entry"].id], "name": a["entry"].name,
             "type": a["entry"].type.value}
            for a in args], ensure_ascii=False),
        "confidence": st.confidence,
        "notes": st.notes,
        # time, as extracted and as an interval
        "time_value": st.time.value,
        "time_kind": st.time.kind.value,
        "time_explicit": st.time.explicit,
        "time_start": interval.start if interval else None,
        "time_end": interval.end if interval else None,
        "time_precision": interval.precision if interval else None,
        # where in the source
        "doc_id": part_doc_id,
        "doc_part": st.provenance.part,
        "sentence": st.provenance.text,
        "sentence_index": st.provenance.unit_index,
        "unit_kind": st.provenance.unit_kind.value,
        "char_start": st.provenance.char_start,
        "char_end": st.provenance.char_end,
        # how it was produced
        "extraction_method": doc.run.method,
        "extraction_model": doc.run.model,
        "extracted_at": doc.run.started_at,
        "extraction_trace_id": doc.run.trace_id,
        "pass_index": st.pass_index,
        "anomalies": st.anomalies or None,
        "load_trace_id": load_trace_id,
        "predicate_route": pred.route,
        "predicate_score": pred.score,
        "alignment_anomalies": anomalies or None,
    }


SOURCE_QUERY = """
MERGE (src:Source {article_id: $article_id})
  ON CREATE SET src.title = $title, src.author = $author, src.url = $url, src.license = $license
  ON MATCH SET src.title = coalesce($title, src.title), src.author = coalesce($author, src.author),
               src.url = coalesce($url, src.url), src.license = coalesce($license, src.license)
"""

# One edge per inventory entry: two entries of a document that landed on one entity keep
# their own records.
MENTION_QUERY = """
UNWIND $rows AS row
MATCH (e:Entity {key: row.key})
MATCH (src:Source {article_id: $article_id})
MERGE (e)-[m:MENTIONED_IN {doc_id: $doc_id, entry_id: row.entry_id}]->(src)
ON CREATE SET m += row.props
"""
# ON CREATE: the decision recorded for an entry is the first one, and it is written as soon as
# it is taken, so a document loaded again after an interruption does not align the entry again.

FLAG_MENTIONS_QUERY = """
UNWIND $rows AS row
MATCH (:Entity)-[m:MENTIONED_IN {doc_id: $doc_id, entry_id: row.entry_id}]->
      (:Source {article_id: $article_id})
SET m.alignment_anomalies = row.anomalies
"""

# The predicate decisions of a document being loaded, as JSON {predicate: [key, route, score]}.
PENDING_QUERY = """
MATCH (src:Source {article_id: $article_id}) SET src.pending_predicates = $pending
"""

RECORD_QUERY = """
MATCH (src:Source {article_id: $article_id}) SET src += $record REMOVE src.pending_predicates
"""

# A Statement is written once, with its edges, and never rewired (see `loader.py`).
STATEMENT_QUERY = """
UNWIND $rows AS row
MATCH (src:Source {article_id: $article_id})
OPTIONAL MATCH (done:Statement {id: row.stmt_id})
WITH row, src, done WHERE done IS NULL
MATCH (pred:Predicate {key: row.pred_key})
CREATE (st:Statement {id: row.stmt_id})
SET st += row.st
CREATE (st)-[:HAS_PREDICATE]->(pred)
CREATE (st)-[:FROM]->(src)
WITH row, st
UNWIND row.args AS arg
MATCH (e:Entity {key: arg.key})
CREATE (st)-[:ARG {role: arg.role, order: arg.order}]->(e)
RETURN count(DISTINCT st) AS written, count(*) AS edges
"""


def load_record(doc: DocumentGraph, aligner, pred_aligner, embed_model: str,
                load_trace_id: Optional[str], loaded: int, skipped: int, cited: int) -> dict:
    """What a Source says about its load: the extraction it came from, how much of it reached
    the graph, and what it was aligned with."""
    paired = (doc.run.params.get("inventory_from") or {}).get("run")
    record = {
        "extraction_method": doc.run.method,
        "extraction_model": doc.run.model,
        "extraction_prompt": doc.run.params.get("prompt_version"),
        "extracted_at": doc.run.started_at,
        "extraction_trace_id": doc.run.trace_id,
        "inventory_from_run": paired,
        "n_units": len(doc.units),
        "n_statements_extracted": len(doc.statements),
        "n_statements_loaded": loaded,
        "n_statements_without_entity": skipped,
        "n_entries": len(doc.inventory),
        "n_entries_cited": cited,
        "judge_model": getattr(aligner, "judge_model", None),
        "embed_model": embed_model,
        "entity_floor": getattr(aligner, "low", None),
        "predicate_floor": getattr(pred_aligner, "low", None),
        "align_prompt_version": ALIGN_PROMPT_VERSION,
        "load_trace_id": load_trace_id,
        "loaded_at": _now(),
    }
    return {k: v for k, v in record.items() if v is not None}


def load_document_graph(conn, doc: DocumentGraph, article_id: str, aligner, pred_aligner,
                        client, embed_model: str, load_trace_id: Optional[str] = None,
                        traced: bool = False) -> GraphLoadResult:
    """Align one document graph and write it: entries, then predicates, then statements.

    `aligner` is an `EntryAligner` and `pred_aligner` a `NormalizedPredicateAligner`.
    """
    from .embeddings import embed_texts

    entries = {e.id: e for e in doc.inventory}
    part_doc_ids = {p.part: p.doc_id for p in doc.source.parts}
    names = doc.names

    loadable = []   # (statement, its arguments)
    for st in doc.statements:
        args = loadable_arguments(st, entries)
        if any("entry" in a for a in args):
            loadable.append((st, args))
    skipped = len(doc.statements) - len(loadable)
    if not loadable:
        return GraphLoadResult(0, 0, 0, skipped, 0, 0)

    cited = [e for e in doc.inventory
             if any(a.get("entry") is e for _, args in loadable for a in args)]
    predicates = list(dict.fromkeys(st.predicate for st, _ in loadable))
    # An entry's name, and its known_as when it has one, are embedded in one call.
    known = [e for e in cited if getattr(e, "known_as", None)]
    vectors = embed_texts(client, [e.name for e in cited] + [e.known_as for e in known],
                          model=embed_model,
                          extra=call_kwargs(traced, "embed-entity-names", n=len(cited)))
    entry_vectors = dict(zip((e.id for e in cited), vectors[:len(cited)]))
    known_vectors = dict(zip((e.id for e in known), vectors[len(cited):]))
    predicate_vectors = dict(zip(predicates, embed_texts(
        client, predicates, model=embed_model,
        extra=call_kwargs(traced, "embed-predicates", n=len(predicates)))))

    src = doc.source
    conn.write(SOURCE_QUERY, article_id=article_id, title=src.title, author=src.author,
               url=src.url, license=src.license)

    # Entities: one decision per entry. An entry is not compared with what another entry of
    # this document created, unless the two share a name or a form: the inventory may have
    # declared one entity twice ("Bello" and "Andrés Bello" in Bello's own minisite), and
    # only the judge can then join them.
    resolved: Dict[str, str] = {}
    created_by: Dict[str, InventoryEntry] = {}   # entity key -> the entry of this document
    own_statements = {e.id: [compact(st, names) for st, args in loadable
                             if any(a.get("entry") is e for a in args)] for e in cited}
    # A document loaded again after an interruption keeps the decisions its first attempt
    # recorded: aligning an entry again could land it elsewhere than its MENTIONED_IN says,
    # and it would be judged against the entity it created itself.
    recorded = {r["entry_id"]: r for r in conn.run(
        "MATCH (e:Entity)-[m:MENTIONED_IN {doc_id: $doc_id}]->(:Source) "
        "RETURN m.entry_id AS entry_id, e.key AS key, m.route AS route",
        doc_id=src.doc_id)}
    for e in cited:
        if e.id in recorded:
            resolved[e.id] = recorded[e.id]["key"]
            if recorded[e.id]["route"] not in ("exact", "judge:match"):
                created_by[recorded[e.id]["key"]] = e
    pending = [e for e in cited if e.id not in recorded]

    def exclude_for(e: InventoryEntry) -> set:
        return {key for key, other in created_by.items() if not shares_a_form(e, other)}

    def time_of(e: InventoryEntry) -> Optional[str]:
        return e.time.value if e.time else None

    # With a `JudgeLookahead`, the judge calls the entries will need are sent at once; the
    # loop below takes their answers in order (graph/aligner.py explains why that keeps the
    # decisions of a sequential load).
    aligner.look_ahead([aligner.entry_state(
        e.name, e.type.value, entry_vectors[e.id], e.forms, e.description, own_statements[e.id],
        src.title or src.doc_id, exclude_for(e), getattr(e, "known_as", None), time_of(e),
        known_vectors.get(e.id)) for e in pending])
    for e in pending:
        r = aligner.align_entry(e.name, e.type.value, entry_vectors[e.id], forms=e.forms,
                                description=e.description, statements=own_statements[e.id],
                                document=src.title or src.doc_id, exclude=exclude_for(e),
                                known_as=getattr(e, "known_as", None), time=time_of(e),
                                known_as_vec=known_vectors.get(e.id))
        if r.route not in ("exact", "judge:match"):   # every other route creates the entity
            created_by[r.key] = e
        resolved[e.id] = r.key
        # Written now, not with the rest of the document: see the module docstring.
        conn.write(MENTION_QUERY, article_id=article_id, doc_id=src.doc_id, rows=[{
            "key": r.key, "entry_id": e.id, "props": {
                "name": e.name, "type": e.type.value, "forms": e.forms or None,
                "known_as": getattr(e, "known_as", None), "description": e.description,
                "time_value": time_of(e),
                "route": r.route, "score": r.score, "candidate": r.candidate,
                "reason": r.reason, "via": r.via, "anomalies": e.anomalies or None,
                "load_trace_id": load_trace_id,
            }}])
    if aligner.lookahead is not None:
        aligner.lookahead.settle(aligner.tokens)
    by_key: Dict[str, List[InventoryEntry]] = {}
    for e in cited:
        by_key.setdefault(resolved[e.id], []).append(e)
    merged_entries = 0
    flagged = []
    for key, group in by_key.items():
        if len(group) > 1:
            # Either the inventory declared one entity twice or alignment merged two.
            merged_entries += len(group)
            others = ", ".join(e.name for e in group)
            flagged += [{"entry_id": e.id, "anomalies": [
                f"entries of one document aligned to the same entity: {others}"]} for e in group]
    if flagged:
        conn.write(FLAG_MENTIONS_QUERY, rows=flagged, article_id=article_id, doc_id=src.doc_id)

    # Predicates: one decision per normalized predicate, with its signature and its usage in
    # this document (how many statements use it, how many with an objeto). Those an earlier
    # attempt at this document took are kept: aligning a predicate again would count its
    # statements twice in its canonical predicate.
    pending_rows = conn.run("MATCH (src:Source {article_id: $article_id}) "
                            "RETURN src.pending_predicates AS pending", article_id=article_id)
    decided = json.loads((pending_rows[0].get("pending") if pending_rows else None) or "{}")
    pred_items = {}
    for predicate in predicates:
        if predicate in decided:
            continue
        using = [(st, args) for st, args in loadable if st.predicate == predicate]
        signature, usage = usage_of(using)
        pred_items[predicate] = pred_aligner.predicate_state(
            predicate, predicate_vectors[predicate], signature,
            [compact(st, names) for st, _ in using[:3]], usage)
    pred_aligner.look_ahead(list(pred_items.values()))
    pred_resolved = {}
    for predicate in predicates:
        if predicate in decided:
            pred_resolved[predicate] = Resolution(*decided[predicate])
            pred_aligner.touched.add(decided[predicate][0])
            continue
        item = pred_items[predicate]
        r = pred_aligner.align(predicate, item["vec"], signature=item["signature"],
                               examples=item["examples"], usage=item["usage"])
        pred_resolved[predicate] = r
        decided[predicate] = [r.key, r.route, r.score]
        conn.write(PENDING_QUERY, article_id=article_id,
                   pending=json.dumps(decided, ensure_ascii=False))
    if pred_aligner.lookahead is not None:
        pred_aligner.lookahead.settle(pred_aligner.tokens)

    rows, seen = [], set()
    for st, args in loadable:
        stmt_id = statement_id(st, args, article_id)
        if stmt_id in seen:   # a statement the model wrote twice: keep the first
            continue
        seen.add(stmt_id)
        pred = pred_resolved[st.predicate]
        rows.append({
            "stmt_id": stmt_id, "pred_key": pred.key,
            "st": statement_props(doc, st, args, resolved,
                                  part_doc_ids.get(st.provenance.part, src.doc_id),
                                  load_trace_id, pred),
            "args": [{"key": resolved[a["entry"].id], "role": a["role"], "order": a["order"]}
                     for a in args if "entry" in a],
        })
    ids = [r["stmt_id"] for r in rows]
    present = {r["id"] for r in conn.run(
        "MATCH (st:Statement) WHERE st.id IN $ids RETURN st.id AS id", ids=ids)}
    result = conn.write(STATEMENT_QUERY, rows=rows, article_id=article_id)
    written = result[0]["written"] if result else 0
    edges = result[0]["edges"] if result else 0
    expected = sum(len(r["args"]) for r in rows if r["stmt_id"] not in present)
    if written + len(present) != len(rows) or (written and edges != expected):
        # Every row is either written or already present, with one edge per entity argument;
        # anything else means a node failed to match and would otherwise vanish silently.
        raise RuntimeError(
            f"{src.doc_id}: {len(rows)} statements to load, {written} written, "
            f"{len(present)} already present; {edges} ARG edges created, {expected} expected")
    conn.write(RECORD_QUERY, article_id=article_id, record=load_record(
        doc, aligner, pred_aligner, embed_model, load_trace_id, len(rows), skipped, len(cited)))
    return GraphLoadResult(written, len(present), len(loadable) - len(rows), skipped,
                           len(cited), merged_entries)
