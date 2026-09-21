"""CLI for Step 2a: load Step-1 JSON output into Neo4j (Aura).

Examples:
    # Load both parts of the Pedro Aguirre Cerda article:
    python load.py data/output/Pedro_Aguirre_Cerda_Memoria_Chilena.json \
                    data/output/Pedro_Aguirre_Cerda_Chronology.json

    # Wipe the graph first, then load:
    python load.py --reset data/output/*.json

    # Just print current graph stats:
    python load.py
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from extraction.schema import DocumentExtraction
from graph.connection import Neo4jConnection
from graph.loader import derive_article_id, load_document, load_document_aligned
from graph.model import ensure_constraints, ensure_vector_indexes

ROOT = Path(__file__).resolve().parent


def load_env() -> None:
    env_path = ROOT / ".env"
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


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


def print_stats(conn: Neo4jConnection) -> None:
    print("\n=== Graph stats ===")
    counts = conn.run(
        "MATCH (n) RETURN labels(n)[0] AS label, count(*) AS n ORDER BY label"
    )
    for r in counts:
        print(f"  {r['label']:<12} {r['n']}")
    unary = conn.run(
        "MATCH (st:Statement) WHERE NOT (st)-[:OBJECT]->() RETURN count(st) AS n"
    )[0]["n"]
    print(f"  (intransitive Statements without object: {unary})")

    print("\nTop entities by statement degree:")
    top = conn.run(
        """
        MATCH (e:Entity)<-[:SUBJECT|OBJECT]-(s:Statement)
        RETURN e.canonical_name AS name, e.type AS type, count(s) AS deg
        ORDER BY deg DESC LIMIT 10
        """
    )
    for r in top:
        print(f"  [{r['deg']:>2}] ({r['type']}) {r['name']}")

    print("\nEntities appearing across multiple files (naive exact-string merges):")
    cross = conn.run(
        """
        MATCH (e:Entity)<-[:SUBJECT|OBJECT]-(s:Statement)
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


def main() -> None:
    parser = argparse.ArgumentParser(description="Step 2a: load Step-1 JSON into Neo4j")
    parser.add_argument("inputs", nargs="*", help="Step-1 JSON files to load")
    parser.add_argument("--article-id", default=None,
                        help="Override the article id (otherwise derived from each filename)")
    parser.add_argument("--reset", action="store_true",
                        help="DELETE all nodes before loading (dev convenience)")
    parser.add_argument("--align", action="store_true",
                        help="Step 2b: resolve entities with the semantic aligner "
                             "(embeddings + LLM judge) instead of exact-string dedup")
    args = parser.parse_args()

    load_env()
    try:
        conn = Neo4jConnection()
        conn.verify()
    except Exception as exc:
        sys.exit(f"Could not connect to Neo4j: {exc}")
    print(f"Connected to Neo4j (database '{conn.database}').")

    ensure_constraints(conn)

    if args.reset:
        conn.run("MATCH (n) DETACH DELETE n")
        print("Graph wiped (--reset).")

    if args.inputs:
        assert_uniform_mode(conn, aligned=args.align)

    aligner = pred_aligner = None
    if args.align:
        from openai import OpenAI
        from graph.aligner import EntityAligner, PredicateAligner
        from graph.embeddings import DEFAULT_EMBED_MODEL
        if not os.environ.get("OPENAI_API_KEY"):
            sys.exit("OPENAI_API_KEY must be set for --align (embeddings + judge).")
        ensure_vector_indexes(conn)
        client = OpenAI()
        embed_model = os.environ.get("EMBED_MODEL") or DEFAULT_EMBED_MODEL
        # Deliberately NOT OPENAI_MODEL: that is the extraction model, and reusing it here
        # silently bills every alignment judge call at flagship extraction rates.
        judge_model = os.environ.get("JUDGE_MODEL") or "gpt-5.4-nano"
        aligner = EntityAligner(conn, client, judge_model)
        pred_aligner = PredicateAligner(conn, client, judge_model, embed_model)
        print(f"Aligned load: judge={judge_model}, embeddings={embed_model}")

    for inp in args.inputs:
        path = Path(inp)
        if not path.exists():
            sys.exit(f"Input not found: {path}")
        doc = DocumentExtraction.model_validate(json.loads(path.read_text(encoding="utf-8")))
        article_id = (args.article_id or doc.source.article_id
                      or derive_article_id(doc.source.doc_id))
        if aligner is not None:
            n = load_document_aligned(conn, doc, article_id, aligner, pred_aligner,
                                      client, embed_model)
        else:
            n = load_document(conn, doc, article_id)
        print(f"Loaded {n} triple(s) from {path.name} -> article '{article_id}'")

    if aligner is not None:
        print("Normalizing predicates (redefinition pass)...")
        pred_aligner.redefine()
        # Denormalized display cache: copy the canonical label onto each Statement so the
        # reified view can caption the middle node with the canonical predicate. Source of
        # truth stays the Predicate node (HAS_PREDICATE). Scoped to the predicates this
        # load touched -- that covers both the new statements and the older ones whose
        # canonical label was just redefined, without rewriting the whole graph each time.
        if pred_aligner.touched:
            conn.run("MATCH (st:Statement)-[:HAS_PREDICATE]->(p:Predicate) "
                     "WHERE p.key IN $keys SET st.predicate_canonical = p.label",
                     keys=list(pred_aligner.touched))
        print(f"\nEntity aligner:    {aligner.stats}")
        print(f"  judge tokens:    {aligner.tokens}")
        print(f"Predicate aligner: {pred_aligner.stats}")
        print(f"  judge tokens:    {pred_aligner.tokens}")

    print_stats(conn)
    conn.close()


if __name__ == "__main__":
    main()
