"""Test doubles for the model client and the Neo4j connection.

Nothing here touches the network. The fake client answers each structured call through a
function the test supplies, and embeds text deterministically: unrelated texts come out
near-orthogonal, and `place` puts one text at an exact cosine from another, so a test can
reproduce a real case ("medalla de plata" at 0.948 from "medalla de bronce") and watch which
route the aligner takes.
"""

from __future__ import annotations

import hashlib
import re
from types import SimpleNamespace
from typing import Callable, Dict, List, Optional

import numpy as np

DIM = 1024


def _seeded(text: str) -> np.ndarray:
    seed = int.from_bytes(hashlib.sha1(text.encode("utf-8")).digest()[:8], "little")
    v = np.random.default_rng(seed).standard_normal(DIM)
    return v / np.linalg.norm(v)


class Refusal(str):
    """What a test's `answer` returns to make the fake model refuse, with this text."""


class FakeClient:
    """`answer(response_format, messages)` returns the parsed object for a structured call, a
    `Refusal`, or an exception for the call to raise. Every call is kept in `calls`."""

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
        if isinstance(parsed, Refusal):
            message = SimpleNamespace(parsed=None, refusal=str(parsed), content=None)
        else:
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


def merge_into_top(response_format, messages):
    """A judge that merges every mention into the top candidate it is shown."""
    from graph.aligner import JudgeDecision, PredJudgeDecision

    key = re.search(r"key=(\S+)", messages[-1]["content"]).group(1)
    if response_format is PredJudgeDecision:
        return PredJudgeDecision(relation="same", match_key=key, reason="merge")
    return JudgeDecision(match_key=key, reason="merge")


def document(units: List[list], doc_id: str = "Doc (1900-1950)"):
    """A DocumentExtraction whose unit i is one sentence asserting the triples in `units[i]`.

    A triple is `(subject, predicate, object)`; an entity is a `(name, type)` pair and the
    object is None for an intransitive assertion. Provenance spans are exact.
    """
    from extraction.schema import (
        DocumentExtraction, EntityMention, EntityType, ExtractionRun, Provenance, RawTriple,
        SourceMeta, TemporalInfo, TemporalKind, UnitKind,
    )

    def mention(entity):
        name, etype = entity
        return EntityMention(surface=None, canonical_guess=name, type=EntityType(etype))

    sentences = [f"Oración número {i}." for i in range(len(units))]
    text = " ".join(sentences)
    triples, pos = [], 0
    for i, (sentence, spec) in enumerate(zip(sentences, units)):
        provenance = Provenance(unit_index=i, unit_kind=UnitKind.SENTENCE, char_start=pos,
                                char_end=pos + len(sentence), text=sentence)
        for subj, pred, obj in spec:
            triples.append(RawTriple(
                subject=mention(subj), predicate_raw=pred,
                object=mention(obj) if obj else None,
                temporal=TemporalInfo(value=None, kind=TemporalKind.UNKNOWN, explicit=False,
                                      raw_mention=None),
                confidence=0.9, provenance=provenance,
            ))
        pos += len(sentence) + 1
    return DocumentExtraction(
        source=SourceMeta(doc_id=doc_id, article_id=doc_id, n_chars=len(text)),
        run=ExtractionRun(method="test", model="test", started_at="2026-01-01T00:00:00+00:00"),
        triples=triples,
    )


def document_graph(entities: List[tuple], units: List[list], doc_id: str = "Doc (1900-1950)"):
    """A DocumentGraph whose unit i is one sentence with the statements in `units[i]`.

    An entity is `(id, name, type)`, optionally followed by its forms. A statement is
    `(predicate, [(role, value), ...])`, where a value is an entity id or, in double quotes,
    a literal. Built without the checks: provenance spans are exact, anomalies empty.
    """
    from extraction.docgraph import (
        Argument, DocumentGraph, GraphRun, InventoryEntry, MinisiteSource, PartSource,
        StoredStatement, UnitProvenance,
    )
    from extraction.schema import EntityType, TemporalInfo, TemporalKind, UnitKind

    sentences = [f"Oración número {i}." for i in range(len(units))]
    text = " ".join(sentences)
    provenance, statements, pos = [], [], 0
    for i, (sentence, spec) in enumerate(zip(sentences, units)):
        unit = UnitProvenance(unit_index=i, unit_kind=UnitKind.SENTENCE, char_start=pos,
                              char_end=pos + len(sentence), text=sentence, part="presentacion")
        provenance.append(unit)
        for predicate, args in spec:
            statements.append(StoredStatement(
                predicate_text=None, predicate=predicate,
                args=[Argument(role=role, literal=value.strip('"')) if value.startswith('"')
                      else Argument(role=role, entity=value) for role, value in args],
                time=TemporalInfo(value=None, kind=TemporalKind.UNKNOWN, explicit=False,
                                  raw_mention=None),
                confidence=0.9, provenance=unit,
            ))
        pos += len(sentence) + 1
    part = PartSource(part="presentacion", doc_id=doc_id, unit_kind=UnitKind.SENTENCE,
                      first_unit=0, n_units=len(units), n_chars=len(text),
                      text_sha1=hashlib.sha1(text.encode("utf-8")).hexdigest())
    return DocumentGraph(
        source=MinisiteSource(doc_id=doc_id, article_id=doc_id, title=doc_id, parts=[part]),
        run=GraphRun(method="test", model="test", started_at="2026-01-01T00:00:00+00:00"),
        units=provenance,
        inventory=[InventoryEntry(id=e[0], name=e[1], type=EntityType(e[2]),
                                  forms=list(e[3]) if len(e) > 3 else [e[1]]) for e in entities],
        statements=statements,
    )
