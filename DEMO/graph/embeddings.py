"""Embeddings for entity and predicate alignment, from the model endpoint."""

from __future__ import annotations

from typing import List, Optional

DEFAULT_EMBED_MODEL = "BAAI/bge-m3"
# The vector indexes are created with the model's dimension, so a model missing here cannot
# be used until its dimension is added.
EMBED_DIMS = {
    "BAAI/bge-m3": 1024,  # DeepInfra
    "bge-m3": 1024,       # the same model under its Ollama name
    # DeepInfra. 4096 is also the most a Neo4j vector index accepts.
    "Qwen/Qwen3-Embedding-8B": 4096,
}
EMBED_DIM = EMBED_DIMS[DEFAULT_EMBED_MODEL]


# Seconds: an embedding batch comes back in a few, and a request hanging on a dropped
# connection should fail and be retried, not wait the client's default 600 s.
EMBED_TIMEOUT = 30


def embed_texts(client, texts: List[str], model: str = DEFAULT_EMBED_MODEL,
                extra: Optional[dict] = None) -> List[List[float]]:
    """Batch-embed texts; returns vectors in input order.

    `extra` carries the trace name and metadata for a traced client (see
    `extraction.tracing.call_kwargs`); it must stay empty for a plain one.
    """
    if not texts:
        return []
    # Plain floats, asked for explicitly: the client otherwise requests base64, which not
    # every server implements.
    resp = client.embeddings.create(model=model, input=texts, encoding_format="float",
                                    timeout=EMBED_TIMEOUT, **(extra or {}))
    return [d.embedding for d in resp.data]
