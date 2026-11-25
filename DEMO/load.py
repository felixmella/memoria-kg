"""CLI: load extraction outputs into Neo4j as a reified graph.

Examples:
    # Aligned load of one article (narrative + chronology), traced in Langfuse under the same
    # session as its extraction, so the whole build reads as one record:
    python load.py --align --session build-01 \
        "data/output/Pedro Aguirre Cerda (1879-1941).json" \
        "data/output/Pedro Aguirre Cerda (1879-1941)_Chronology.json"

    # Wipe the graph first, then load:
    python load.py --reset --align data/output/*.json

    # Just print current graph stats:
    python load.py
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

from env import load_env
from extraction.models import endpoint_problem, request_params
from extraction.docgraph import DocumentGraph
from extraction.reader import read_extraction
from extraction.schema import DocumentExtraction
from extraction.sources import published_source
from extraction.tracing import document_trace, flush
from graph.connection import Neo4jConnection
from graph.doc_aligner import ALIGN_PROMPT_VERSION
from graph.doc_loader import load_document_graph
from graph.loader import LoadResult, derive_article_id, load_document, load_document_aligned
from graph.model import ensure_constraints, ensure_vector_indexes


def assert_uniform_mode(conn: Neo4jConnection, aligned: bool) -> None:
    """Refuse to mix naive and aligned loads in one database.

    The two paths key entities differently, and only the aligned path stores embeddings --
    which is also how the aligner decides what already exists. Mixing them therefore splits
    every shared entity into two unconnected nodes, silently and irreversibly. Nothing in
    the graph records which loader wrote it, so detect it from the embeddings instead.
    """
    row = conn.run(
        "MATCH (e:Entity) RETURN "
        "count(CASE WHEN e.embedding IS NULL THEN 1 END) AS naive, "
        "count(CASE WHEN e.embedding IS NOT NULL THEN 1 END) AS aligned"
    )[0]
    if aligned and row["naive"]:
        sys.exit(
            f"Refusing to run an aligned load: the graph already holds {row['naive']} "
            "entity/entities from a naive load, which the aligner cannot see (no "
            "embeddings) and would duplicate. "
            "Use --reset, or point NEO4J_DATABASE at a fresh database."
        )
    if not aligned and row["aligned"]:
        sys.exit(
            f"Refusing to run a naive load: the graph already holds {row['aligned']} "
            "aligned entity/entities, which use a different key scheme; loading naively "
            "would create a second, disconnected copy of every entity. "
            "Re-run with --align, use --reset, or point NEO4J_DATABASE at a fresh database."
        )


def assert_embedding_dim(conn: Neo4jConnection, embed_model: str, dim: int) -> None:
    """Refuse an aligned load onto embeddings made by a model of another dimension.

    Alignment compares each new mention against the stored embeddings, which only means
    something within one embedding model. Nothing in the graph names the model, but a
    different dimension is proof of a different one (build-01 and build-02 hold 1536-dim
    vectors from the model used before the move to open-weight models).
    """
    stored = [r["dim"] for r in conn.run(
        "MATCH (n) WHERE (n:Entity OR n:Predicate) AND n.embedding IS NOT NULL "
        "RETURN DISTINCT size(n.embedding) AS dim")]
    if any(d != dim for d in stored):
        sys.exit(
            f"Refusing to run an aligned load: the graph holds "
            f"{'/'.join(str(d) for d in stored)}-dimensional embeddings, and "
            f"EMBED_MODEL={embed_model} produces {dim}. They come from different models "
            "and cannot be compared. "
            "Use --reset, or point NEO4J_DATABASE at a fresh database."
        )


def _delta(before: dict, after: dict) -> dict:
    return {k: after[k] - before.get(k, 0) for k in after if after[k] != before.get(k, 0)}


def load_traced(conn, doc, article_id, aligner, pred_aligner, client, embed_model,
                judge_model, traced, session_id) -> LoadResult:
    """Aligned load of one document as one trace.

    The trace holds the embedding calls, every alignment decision -- with the judge's
    generation nested inside it when a judge was needed -- and ends with how many decisions
    went down each route. Its id is written onto every Statement as `load_trace_id`, next to
    the `extraction_trace_id` of the call that extracted it.
    """
    document_graph = isinstance(doc, DocumentGraph)
    before_e, before_p = dict(aligner.stats), dict(pred_aligner.stats)
    with document_trace(
        name=f"graph-load:{doc.source.doc_id}",
        traced=traced,
        input={"doc_id": doc.source.doc_id, "article_id": article_id,
               "n_items": len(doc.statements if document_graph else doc.triples),
               "extraction_method": doc.run.method,
               "extraction_model": doc.run.model,
               "extraction_trace_id": doc.run.trace_id},
        metadata={"judge_model": judge_model, "embed_model": embed_model,
                  "aligner": type(aligner).__name__,
                  "floors": {"entity": aligner.low, "predicate": pred_aligner.low},
                  "judge_workers": aligner.lookahead.workers if getattr(
                      aligner, "lookahead", None) else 1,
                  **({"align_prompt_version": ALIGN_PROMPT_VERSION}
                     if hasattr(aligner, "align_entry") else {}),
                  **({"judge_params": request_params(judge_model)}
                     if request_params(judge_model) else {})},
        tags=["graph-load", judge_model],
        session_id=session_id,
    ) as trace:
        load = load_document_graph if document_graph else load_document_aligned
        result = load(conn, doc, article_id, aligner, pred_aligner, client, embed_model,
                      load_trace_id=trace.id, traced=traced)
        trace.update(output={**result._asdict(),
                             "entities": _delta(before_e, aligner.stats),
                             "predicates": _delta(before_p, pred_aligner.stats)})
    return result


def print_stats(conn: Neo4jConnection) -> None:
    print("\n=== Graph stats ===")
    counts = conn.run(
        "MATCH (n) RETURN labels(n)[0] AS label, count(*) AS n ORDER BY label"
    )
    for r in counts:
        print(f"  {r['label']:<12} {r['n']}")
    arg_edges = conn.run("MATCH (:Statement)-[r:ARG]->() RETURN count(r) AS n")[0]["n"]
    if arg_edges:
        print(f"  (document graph: {arg_edges} ARG edges)")
    else:
        unary = conn.run(
            "MATCH (st:Statement) WHERE NOT (st)-[:OBJECT]->() RETURN count(st) AS n"
        )[0]["n"]
        print(f"  (intransitive Statements without object: {unary})")
    flagged = conn.run(
        "MATCH (st:Statement) WHERE st.alignment_anomalies IS NOT NULL RETURN count(st) AS n"
    )[0]["n"]
    if flagged:
        print(f"  (Statements flagged by alignment: {flagged}; see st.alignment_anomalies)")

    print("\nTop entities by statement degree:")
    top = conn.run(
        """
        MATCH (e:Entity)<-[:SUBJECT|OBJECT|ARG]-(s:Statement)
        RETURN e.canonical_name AS name, e.type AS type, count(DISTINCT s) AS deg
        ORDER BY deg DESC LIMIT 10
        """
    )
    for r in top:
        print(f"  [{r['deg']:>2}] ({r['type']}) {r['name']}")

    print("\nEntities appearing across multiple files:")
    cross = conn.run(
        """
        MATCH (e:Entity)<-[:SUBJECT|OBJECT|ARG]-(s:Statement)
        WITH e, count(DISTINCT s.doc_id) AS docs, collect(DISTINCT s.doc_id) AS ids
        WHERE docs > 1
        RETURN e.canonical_name AS name, docs, ids ORDER BY docs DESC, name LIMIT 15
        """
    )
    if not cross:
        print("  (none yet)")
    for r in cross:
        print(f"  {r['name']}  <- {r['docs']} files")

    preds = conn.run(
        """
        MATCH (p:Predicate) WHERE size(p.members) > 1
        RETURN p.label AS label, p.members AS members ORDER BY size(p.members) DESC LIMIT 12
        """
    )
    if preds:
        print("\nCanonical predicates (normalized from multiple raw forms):")
        for r in preds:
            print(f"  '{r['label']}'  <-  {r['members']}")


# A network outage, or the model busy for a while (429), should not end a load of hours: a
# load waits up to some 18 minutes in all for each document. A document whose calls
# cannot reach the endpoint is tried again after each wait; what an attempt wrote (alignment
# decisions, never half its statements) is resumed as an interrupted document's is.
NETWORK_WAITS = (30, 60, 120, 300, 600)


def with_network_retries(load_one, waits=NETWORK_WAITS, sleep=time.sleep,
                         before_retry=lambda: None):
    """`load_one()`, tried again after each of `waits` (seconds) while the endpoint cannot
    be reached; the last failure is raised."""
    from openai import APIConnectionError, APITimeoutError

    from graph.aligner import EndpointUnreachable

    for wait in (*waits, None):
        try:
            return load_one()
        except (APIConnectionError, APITimeoutError, EndpointUnreachable) as exc:
            if wait is None:
                raise
            print(f"  ! the model endpoint cannot be reached ({type(exc).__name__}: "
                  f"{str(exc)[:120]}); trying this document again in {wait} s")
            before_retry()
            sleep(wait)


def print_alignment_usage(aligner, pred_aligner) -> None:
    print(f"\nEntity aligner:    {aligner.stats}")
    print(f"  judge tokens:    {aligner.tokens}")
    print(f"Predicate aligner: {pred_aligner.stats}")
    print(f"  judge tokens:    {pred_aligner.tokens}")
    for name, a in (("entities", aligner), ("predicates", pred_aligner)):
        ahead = getattr(a, "lookahead", None)
        if ahead is not None:
            print(f"  look-ahead, {name}: {ahead.sent} sent, {ahead.taken} taken, "
                  f"{ahead.unused} unused ({ahead.workers} at a time)")


def expand_inputs(paths: list) -> list:
    """The files to load: a folder stands for its `*.json`, in name order. A corpus run has
    hundreds of files, more than a Windows command line can hold."""
    files = []
    for path in map(Path, paths):
        files += sorted(path.glob("*.json")) if path.is_dir() else [path]
    return files


def already_loaded(conn: Neo4jConnection, doc: DocumentGraph) -> int:
    """How many statements of this document graph the graph already holds. They are written
    last, in one transaction, so a document with statements was loaded whole: aligning it
    again would only repeat the judge calls. One interrupted before its statements is loaded
    again, and keeps the alignment decisions its first attempt recorded (MENTION_QUERY)."""
    doc_ids = [p.doc_id for p in doc.source.parts] or [doc.source.doc_id]
    return conn.run("MATCH (st:Statement) WHERE st.doc_id IN $doc_ids RETURN count(st) AS n",
                    doc_ids=doc_ids)[0]["n"]


def read_inputs(paths: list, align: bool) -> list:
    """The saved extractions to load, or exit saying why they cannot be loaded together.

    Triples (version 2) and document graphs (version 3) are written as different graph models
    and never share a load; a document graph is only loaded aligned.
    """
    docs = []
    for path in expand_inputs(paths):
        if not path.exists():
            sys.exit(f"Input not found: {path}")
        docs.append(read_extraction(path))
    versions = sorted({d.run.schema_version for d in docs})
    if len(versions) > 1:
        sys.exit(f"The inputs mix contract versions {versions}: triples and document graphs "
                 f"are different graph models. Load them into separate databases.")
    if docs and isinstance(docs[0], DocumentGraph) and not align:
        sys.exit("Document-graph extractions (schema version 3) are loaded with --align: "
                 "there is no exact-string load for them.")
    return docs


def assert_graph_model(conn: Neo4jConnection, document_graph: bool) -> None:
    """Refuse to write one graph model onto the other.

    A triple graph links statements with SUBJECT and OBJECT, a document graph with ARG. The
    aligners' sample queries, the statistics and the audit read one or the other, so a mixed
    graph would be half invisible to each.
    """
    found = {r["type"] for r in conn.run(
        "MATCH (:Statement)-[r]->(:Entity) RETURN DISTINCT type(r) AS type")}
    other = found & ({"SUBJECT", "OBJECT"} if document_graph else {"ARG"})
    if other:
        held, incoming = (("triples", "document graphs") if document_graph
                          else ("document graphs", "triples"))
        sys.exit(f"Refusing to load {incoming}: the graph already holds {held} "
                 f"({', '.join(sorted(other))} relationships). "
                 "Use --reset, or point NEO4J_LOCAL_URI at a fresh database.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Step 2a: load Step-1 JSON into Neo4j")
    parser.add_argument("inputs", nargs="*", help="Step-1 JSON files to load")
    parser.add_argument("--article-id", default=None,
                        help="Override the article id (otherwise derived from each filename)")
    parser.add_argument("--target", choices=["local", "aura"], default="local",
                        help="Database to load into: local (source of truth, default) or aura "
                             "(showcase copy; normally restored from a local snapshot instead)")
    parser.add_argument("--reset", action="store_true",
                        help="DELETE all nodes before loading (dev convenience)")
    parser.add_argument("--align", action="store_true",
                        help="Step 2b: resolve entities and predicates with the semantic "
                             "aligners (embeddings + LLM judge) instead of exact-string dedup")
    parser.add_argument("--aligner", choices=["corrected", "first"], default="corrected",
                        help="For triples: 'corrected' (default) runs the vetoes, the numbered "
                             "judges and member-embedding predicate matching of "
                             "graph/doc_aligner.py; 'first' is the aligner of the builds up to "
                             "build-deepinfra-01. Document graphs always use the corrected one.")
    parser.add_argument("--judge-model", default=None,
                        help="Model for the alignment judges; otherwise JUDGE_MODEL from .env")
    parser.add_argument("--entity-floor", type=float, default=None, metavar="COSINE",
                        help="With --align: below this similarity an entity is new without "
                             "asking the judge, unless a candidate was found by name (default "
                             "0.50: in corpus-v3-01, built at 0.70, the judge still matched 11%% "
                             "of the entries between 0.70 and 0.80)")
    parser.add_argument("--predicate-floor", type=float, default=None, metavar="COSINE",
                        help="With --align: the same for predicates (default 0.60 for document "
                             "graphs, 0.55 for triples)")
    parser.add_argument("--judge-workers", type=int, default=1, metavar="N",
                        help="With --align, for document graphs: send each document's judge "
                             "calls ahead, N at a time, and take their answers in order; the "
                             "decisions are those of a sequential load (default 1: one call "
                             "after another)")
    parser.add_argument("--session", default=None, metavar="ID",
                        help="Langfuse session. Reuse the extraction run's session id to see "
                             "a whole build, extraction through graph, in one place.")
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        # A load of hours is run with its output in a file: each line is written as it is
        # printed, not when a buffer fills, so the file shows where the load is.
        sys.stdout.reconfigure(line_buffering=True)

    docs = read_inputs(args.inputs, args.align)   # before touching any database
    document_graph = bool(docs) and isinstance(docs[0], DocumentGraph)

    load_env()
    judge_model = embed_model = embed_dim = None
    if args.align:
        from graph.embeddings import DEFAULT_EMBED_MODEL, EMBED_DIMS
        if endpoint_problem():
            sys.exit(f"--align needs the model endpoint (embeddings + judge). "
                     f"{endpoint_problem()}")
        # Its own setting, not EXTRACT_MODEL (that one is the extraction model), and with no
        # hardcoded fallback: a silently substituted judge changes every merge in the graph.
        judge_model = args.judge_model or os.environ.get("JUDGE_MODEL")
        if not judge_model:
            sys.exit("No judge model set. Pass --judge-model, or set JUDGE_MODEL in .env.")
        # This one keeps a default on purpose: it must match the dimension of the vector
        # indexes and of every embedding already stored, so it is not a free choice per run.
        embed_model = os.environ.get("EMBED_MODEL") or DEFAULT_EMBED_MODEL
        embed_dim = EMBED_DIMS.get(embed_model)
        if embed_dim is None:
            sys.exit(f"Unknown dimension for EMBED_MODEL={embed_model}; add it to "
                     "graph/embeddings.py:EMBED_DIMS.")

    try:
        conn = Neo4jConnection(target=args.target)
        conn.verify()
    except Exception as exc:
        sys.exit(f"Could not connect to Neo4j ({args.target}): {exc}")
    print(f"Connected to Neo4j {args.target} (database '{conn.database}').")

    ensure_constraints(conn)

    if args.reset:
        conn.run("MATCH (n) DETACH DELETE n")
        print("Graph wiped (--reset).")

    if args.inputs:
        assert_graph_model(conn, document_graph)
        assert_uniform_mode(conn, aligned=args.align)
        if args.align:
            assert_embedding_dim(conn, embed_model, embed_dim)

    aligner = pred_aligner = client = None
    traced = False
    if args.align:
        from extraction.tracing import build_client, tracing_available
        from graph.aligner import EntityAligner, PredicateAligner
        ensure_vector_indexes(conn, dim=embed_dim)
        entity_floor = {"low": args.entity_floor} if args.entity_floor is not None else {}
        predicate_floor = ({"low": args.predicate_floor}
                           if args.predicate_floor is not None else {})
        client, traced = build_client()
        if traced:
            print(f"Langfuse tracing: ON (session {args.session or '-'})")
        else:
            print(f"Langfuse tracing: OFF ({tracing_available()[1]})")
        if document_graph:
            from graph.doc_aligner import EntryAligner, NormalizedPredicateAligner
            aligner = EntryAligner(conn, client, judge_model, traced=traced, **entity_floor)
            pred_aligner = NormalizedPredicateAligner(conn, client, judge_model, embed_model,
                                                      traced=traced, **predicate_floor)
        elif args.aligner == "corrected":
            from graph.doc_aligner import MentionAligner, RawPredicateAligner
            aligner = MentionAligner(conn, client, judge_model, traced=traced, **entity_floor)
            pred_aligner = RawPredicateAligner(conn, client, judge_model, embed_model,
                                               traced=traced, **predicate_floor)
        else:
            aligner = EntityAligner(conn, client, judge_model, traced=traced, **entity_floor)
            pred_aligner = PredicateAligner(conn, client, judge_model, embed_model,
                                            traced=traced, **predicate_floor)
        pending = pred_aligner.pending_redefinitions()
        if pending:
            # Merged by a load that stopped before its redefinition pass.
            pred_aligner.dirty |= pending
            print(f"{len(pending)} predicate(s) left without a redefinition by an earlier "
                  f"load will be redefined at the end of this one.")
        if document_graph and args.judge_workers > 1:
            from graph.aligner import JudgeLookahead
            aligner.lookahead = JudgeLookahead(args.judge_workers)
            pred_aligner.lookahead = JudgeLookahead(args.judge_workers)
        print(f"Aligned load: judge={judge_model}, embeddings={embed_model}, floors "
              f"{aligner.low:g} (entities) and {pred_aligner.low:g} (predicates)"
              + ("" if document_graph else f", aligner={args.aligner}"))

    skipped_loaded = 0
    for path, doc in zip(expand_inputs(args.inputs), docs):
        if document_graph and already_loaded(conn, doc):
            # An interrupted load resumes by running the same command again.
            skipped_loaded += 1
            print(f"Skipped {path.name}: already loaded (its alignment decisions are in the "
                  f"graph and are kept as they are).")
            continue
        article_id = (args.article_id or doc.source.article_id
                      or derive_article_id(doc.source.doc_id))
        # Documents extracted before data/input/sources.json existed carry no URL.
        missing = {k: v for k, v in published_source(doc.source.title or article_id).items()
                   if getattr(doc.source, k) is None}
        if missing:
            doc = doc.model_copy(update={"source": doc.source.model_copy(update=missing)})
        if aligner is not None:
            def settle_lookahead():
                for a in (aligner, pred_aligner):
                    if getattr(a, "lookahead", None) is not None:
                        a.lookahead.settle(a.tokens)

            started = time.monotonic()
            try:
                r = with_network_retries(
                    lambda: load_traced(conn, doc, article_id, aligner, pred_aligner, client,
                                        embed_model, judge_model, traced, args.session),
                    before_retry=settle_lookahead)
            except BaseException:
                # What the judges spent is printed at the end of a load; a load that stops
                # here prints it now, or the cost of what it did is lost.
                print(f"\nThe load stopped at {path.name}. Alignment so far:")
                print_alignment_usage(aligner, pred_aligner)
                raise
            seconds = time.monotonic() - started
            notes = [f"{r.existing} already in the graph"] if r.existing else []
            notes += [f"{r.duplicates} duplicate(s) folded"] if r.duplicates else []
            if document_graph:
                notes += [f"{r.skipped} without an entity, not loaded"] if r.skipped else []
                notes += [f"{r.entries} entries aligned"]
                notes += ([f"{r.merged_entries} entries share an entity with another"]
                          if r.merged_entries else [])
            notes += [f"{seconds:.0f} s"]
            print(f"Loaded {r.statements} statement(s) from {path.name} -> article "
                  f"'{article_id}'" + (f" ({'; '.join(notes)})" if notes else ""))
        else:
            n = load_document(conn, doc, article_id)
            print(f"Loaded {n} triple(s) from {path.name} -> article '{article_id}'")

    if skipped_loaded:
        print(f"{skipped_loaded} document(s) already in the graph were skipped.")

    if aligner is not None:
        print("Normalizing predicates (redefinition pass)...")
        with document_trace(
            name="graph-redefine",
            traced=traced and bool(pred_aligner.dirty),
            input={"predicates_changed": len(pred_aligner.dirty)},
            tags=["graph-redefine", judge_model],
            session_id=args.session,
        ) as trace:
            redefined = pred_aligner.redefine()
            trace.update(output={"redefined": len(redefined)})
        # Denormalized display cache: copy the canonical label onto each Statement so the
        # reified view can caption the middle node with the canonical predicate. Source of
        # truth stays the Predicate node (HAS_PREDICATE). Scoped to the predicates this
        # load touched -- that covers both the new statements and the older ones whose
        # canonical label was just redefined, without rewriting the whole graph each time.
        if pred_aligner.touched:
            conn.run("MATCH (st:Statement)-[:HAS_PREDICATE]->(p:Predicate) "
                     "WHERE p.key IN $keys SET st.predicate_canonical = p.label",
                     keys=list(pred_aligner.touched))
        print_alignment_usage(aligner, pred_aligner)
        for a in (aligner, pred_aligner):
            if getattr(a, "lookahead", None) is not None:
                a.lookahead.close()
        flush(traced)

    print_stats(conn)
    conn.close()


if __name__ == "__main__":
    main()
