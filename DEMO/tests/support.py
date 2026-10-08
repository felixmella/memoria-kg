"""Test doubles for the OpenAI client and the Neo4j connection.

Nothing here touches the network. The fake client answers each structured call through a
function the test supplies, and embeds text deterministically: unrelated texts come out
near-orthogonal, and `place` puts one text at an exact cosine from another, so a test can
reproduce a real case ("medalla de plata" at 0.948 from "medalla de bronce") and watch which
route the aligner takes.
"""

from __future__ import annotations

import hashlib
from types import SimpleNamespace
from typing import Callable, Dict, List, Optional

import numpy as np

DIM = 1536


def _seeded(text: str) -> np.ndarray:
    seed = int.from_bytes(hashlib.sha1(text.encode("utf-8")).digest()[:8], "little")
    v = np.random.default_rng(seed).standard_normal(DIM)
    return v / np.linalg.norm(v)


class FakeClient:
    """`answer(response_format, messages)` returns the parsed object for a structured call, or
    an exception for the call to raise. Every call is kept in `calls`."""

    def __init__(self, answer: Optional[Callable] = None):
        self.answer = answer or (lambda response_format, messages: None)
        self.calls: List[dict] = []
        self._vectors: Dict[str, np.ndarray] = {}
        self.chat = SimpleNamespace(completions=SimpleNamespace(parse=self._parse))
        self.embeddings = SimpleNamespace(create=self._embed)

    def vector(self, text: str) -> np.ndarray:
        return self._vectors.get(text, _seeded(text))

    def place(self, text: str, near: str, cosine: float) -> None:
        """Make `text` embed at exactly `cosine` from `near`."""
        base = self.vector(near)
        noise = _seeded("noise:" + text)
        noise -= noise.dot(base) * base
        noise /= np.linalg.norm(noise)
        self._vectors[text] = cosine * base + np.sqrt(1 - cosine ** 2) * noise

    def prompts(self) -> List[str]:
        """The user message of every structured call so far."""
        return [c["messages"][-1]["content"] for c in self.calls]

    def _parse(self, model, messages, response_format, **extra):
        self.calls.append({"model": model, "messages": messages,
                           "response_format": response_format, "extra": extra})
        parsed = self.answer(response_format, messages)
        if isinstance(parsed, BaseException):
            raise parsed
        message = SimpleNamespace(
            parsed=parsed, refusal=None,
            content=None if parsed is None else parsed.model_dump_json(),
        )
        usage = SimpleNamespace(prompt_tokens=100, completion_tokens=20, total_tokens=120,
                                prompt_tokens_details=None)
        return SimpleNamespace(choices=[SimpleNamespace(message=message, finish_reason="stop")],
                               usage=usage)

    def _embed(self, model, input, **extra):
        return SimpleNamespace(data=[SimpleNamespace(embedding=self.vector(t).tolist())
                                     for t in input])


class FakeConn:
    """An empty graph unless told otherwise.

    `rows` maps a query fragment to the rows a matching query returns (or to a function of
    the query parameters returning them). Every query is kept in `queries`, so a test can
    check what was written.
    """

    def __init__(self, rows: Optional[dict] = None):
        self.rows = rows or {}
        self.queries: List[tuple] = []

    def run(self, query: str, **params) -> List[dict]:
        self.queries.append((query, params))
        for fragment, rows in self.rows.items():
            if fragment in query:
                return rows(params) if callable(rows) else rows
        return []

    write = run

    def params_of(self, fragment: str) -> List[dict]:
        """Parameters of every query so far that contains `fragment`."""
        return [p for q, p in self.queries if fragment in q]
