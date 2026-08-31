"""OpenAI embeddings for entity alignment."""

from __future__ import annotations

from typing import List

from openai import OpenAI

DEFAULT_EMBED_MODEL = "text-embedding-3-small"  # 1536 dims
EMBED_DIM = 1536


def embed_texts(client: OpenAI, texts: List[str],
                model: str = DEFAULT_EMBED_MODEL) -> List[List[float]]:
    """Batch-embed texts; returns vectors in input order."""
    if not texts:
        return []
    resp = client.embeddings.create(model=model, input=texts)
    return [d.embedding for d in resp.data]
