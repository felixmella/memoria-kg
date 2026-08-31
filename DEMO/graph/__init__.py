"""Step 2: knowledge-graph storage and alignment (Neo4j)."""

from .connection import Neo4jConnection
from .model import ensure_constraints, ensure_vector_indexes
from .loader import build_rows, derive_article_id, load_document, load_document_aligned
from .aligner import EntityAligner, PredicateAligner
from .embeddings import DEFAULT_EMBED_MODEL, embed_texts

__all__ = [
    "Neo4jConnection",
    "ensure_constraints",
    "ensure_vector_indexes",
    "build_rows",
    "derive_article_id",
    "load_document",
    "load_document_aligned",
    "EntityAligner",
    "PredicateAligner",
    "DEFAULT_EMBED_MODEL",
    "embed_texts",
]
