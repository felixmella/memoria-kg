"""Reified graph schema (constraints) for the knowledge graph.

Reified model: a Statement is a node (so it can carry provenance + temporal data and link to
a Source), Predicate is a first-class node (so canonical predicates can be redefined/merged
cheaply in later steps), Entity and Source are nodes.

    (Statement)-[:SUBJECT]->(Entity)
    (Statement)-[:OBJECT]->(Entity)
    (Statement)-[:HAS_PREDICATE]->(Predicate)
    (Statement)-[:FROM]->(Source)

Vector indexes (for semantic entity/predicate alignment) are added in Step 2b, not here.
"""

from __future__ import annotations

CONSTRAINTS = [
    "CREATE CONSTRAINT entity_key IF NOT EXISTS FOR (e:Entity) REQUIRE e.key IS UNIQUE",
    "CREATE CONSTRAINT predicate_key IF NOT EXISTS FOR (p:Predicate) REQUIRE p.key IS UNIQUE",
    "CREATE CONSTRAINT statement_id IF NOT EXISTS FOR (s:Statement) REQUIRE s.id IS UNIQUE",
    "CREATE CONSTRAINT source_article IF NOT EXISTS FOR (s:Source) REQUIRE s.article_id IS UNIQUE",
]


# Range indexes for the filters queries apply to Statements: the time interval and the
# document. Without them every date or source filter scans all statements.
INDEXES = [
    "CREATE INDEX statement_time_start IF NOT EXISTS FOR (s:Statement) ON (s.time_start)",
    "CREATE INDEX statement_time_end IF NOT EXISTS FOR (s:Statement) ON (s.time_end)",
    "CREATE INDEX statement_doc IF NOT EXISTS FOR (s:Statement) ON (s.doc_id)",
]


def ensure_constraints(conn) -> None:
    for c in CONSTRAINTS + INDEXES:
        conn.run(c)


def ensure_vector_indexes(conn, dim: int) -> None:
    """Native Neo4j vector index on entity embeddings (Step 2b).

    `dim` is the embedding model's dimension (`graph.embeddings.EMBED_DIMS`). An index that
    already exists keeps the dimension it was created with.

    Persisted for ad-hoc similarity queries and scale; the batch aligner additionally keeps
    an in-memory working set during a load to avoid vector-index eventual-consistency lag.
    """
    conn.run(
        f"""
        CREATE VECTOR INDEX entity_embeddings IF NOT EXISTS
        FOR (e:Entity) ON (e.embedding)
        OPTIONS {{indexConfig: {{
            `vector.dimensions`: {dim},
            `vector.similarity_function`: 'cosine'
        }}}}
        """
    )
    conn.run(
        f"""
        CREATE VECTOR INDEX predicate_embeddings IF NOT EXISTS
        FOR (p:Predicate) ON (p.embedding)
        OPTIONS {{indexConfig: {{
            `vector.dimensions`: {dim},
            `vector.similarity_function`: 'cosine'
        }}}}
        """
    )
