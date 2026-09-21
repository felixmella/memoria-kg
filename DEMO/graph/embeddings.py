"""OpenAI embeddings for entity and predicate alignment."""

from __future__ import annotations

from typing import List, Optional

from openai import OpenAI

DEFAULT_EMBED_MODEL = "text-embedding-3-small"  # 1536 dims
EMBED_DIM = 1536


def embed_texts(client: OpenAI, texts: List[str], model: str = DEFAULT_EMBED_MODEL,
                extra: Optional[dict] = None) -> List[List[float]]:
    """Batch-embed texts; returns vectors in input order.

    `extra` carries the trace name and metadata for a traced client (see
    `extraction.tracing.call_kwargs`); it must stay empty for a plain one.
    """
    if not texts:
        return []
    resp = client.embeddings.create(model=model, input=texts, **(extra or {}))
    return [d.embedding for d in resp.data]
