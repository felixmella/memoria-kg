"""Extraction method `sequential-state`: linear-cost extraction over arbitrarily long text.

Method 1 resends the whole document as context for every unit, so input cost grows as
O(n^2) in units and the document must fit in the context window. This method never sends
the whole document at any step. It walks the text once, in order, in chunks of consecutive
units, carrying a small bounded state forward:

    chunk 1 -> triples 1  ->  state ->  chunk 2 -> triples 2 -> state -> ...

Cost per chunk is `system prompt + state + chunk`, all bounded except the chunk, and the
chunks partition the document. Total input is therefore O(n) with a constant that depends
on chunk size, rather than O(n^2). Nothing here assumes the document fits anywhere, so the
same code runs over a book.

The architecture is Chain-of-Agents-shaped (Cohen et al., NeurIPS 2024): sequential workers
over chunks, each passing forward what the next one needs. Two deliberate departures:

*The carried state is structured, not a summary.* A generated summary is lossy in exactly
the way that matters here -- it drops the specific entity names that implicit references
point at. Instead the state is the article's topic, an entity registry, and the
immediately preceding text, which is what the context was actually being used for.

*The state is derived deterministically from prior output, not generated.* After each chunk
the registry is updated from the triples that chunk produced. That costs no tokens, cannot
hallucinate, and makes the state reproducible from the output file alone. The trade-off is
that an entity mentioned but never extracted never enters the registry.

Provenance stays exact. Units are segmented in Python as always; the model is shown numbered
units and cites an index, and the offsets are looked up here. A mis-cited index is caught by
the `surface` invariant in `build_raw_triple`, and an out-of-range index is rejected outright.
"""

from __future__ import annotations

from collections import OrderedDict
from datetime import datetime, timezone
from typing import Callable, Dict, List, Optional, Tuple

from .calls import structured_call
from .prompts import PROMPT_VERSION, system_prompt
from .schema import (
    ContextKind,
    ContextRef,
    DocumentExtraction,
    ExtractionRun,
    MultiUnitExtraction,
    Provenance,
    RawTriple,
    SourceMeta,
    UnitKind,
    build_raw_triple,
    digest_of,
)
from .segment import Sentence, split_blocks, split_sentences
from .tracing import call_kwargs, document_trace, flush

METHOD = "sequential-state"

ENTRADA_SEQUENTIAL = """\
ENTRADA
Recorres un documento por partes y en orden, sin verlo nunca completo: recibes un BLOQUE de
oraciones numeradas y un ESTADO con lo ya leído. Respondes por cada oración del bloque,
citando su índice.

"""

CONTEXTO_SEQUENTIAL = """\
CONTEXTO
- Resuelve lo implícito (correferencias, sujetos elididos, siglas) con el ESTADO y el propio
  bloque, e indica en notes qué resolviste. Si no alcanza, no inventes: deja la mención como
  está o baja confidence.
- No extraigas hechos del ESTADO ni de oraciones ya pasadas.
"""

SYSTEM_PROMPT = system_prompt(ENTRADA_SEQUENTIAL, CONTEXTO_SEQUENTIAL)

USER_TEMPLATE = """\
ESTADO ACUMULADO (lo ya leído del documento; úsalo sólo para resolver lo implícito):
\"\"\"{state}\"\"\"

BLOQUE ACTUAL — extrae SOLO lo que afirma cada oración, citando su unit_index:
{block}"""


class CarriedState:
    """What the next chunk needs in order to resolve what the previous one established.

    Bounded by construction: at most `max_entities` entities and a fixed-length text tail,
    so the prompt does not grow with the document. That bound is what makes the method
    linear; without it this degenerates back into resending everything.

    A carried "last date" was tried and removed: a bare year detached from the event it
    belongs to is ambiguous, and it measurably changed nothing -- the share of triples with
    an inferred date was 41-48% across every method, including method 1, which carries no
    state at all. The text tail already supplies a date when one is genuinely inherited.
    """

    def __init__(self, max_entities: int = 40, tail_chars: int = 320,
                 topic: Optional[str] = None) -> None:
        self.max_entities = max_entities
        self.tail_chars = tail_chars
        self.topic = topic
        self.entities: "OrderedDict[str, Dict]" = OrderedDict()
        self.tail: str = ""

    def update(self, triples: List[RawTriple], last_unit_text: str) -> None:
        """Fold a chunk's output into the state. Deterministic; no model call."""
        for t in triples:
            for mention in (t.subject, t.object):
                if mention is None:
                    continue
                key = " ".join(mention.canonical_guess.split()).casefold()
                row = self.entities.get(key)
                if row is None:
                    self.entities[key] = {
                        "name": mention.canonical_guess,
                        "type": mention.type.value,
                        "seen": 1,
                    }
                else:
                    row["seen"] += 1
                    self.entities.move_to_end(key)
        self._evict()
        self.tail = last_unit_text[-self.tail_chars:]

    def _evict(self) -> None:
        """Keep the most-referenced entities, breaking ties toward the most recent.

        Recency matters as much as frequency in a biography: the person the article is
        about stays frequent, while whoever the current paragraph is discussing is the one
        a pronoun is most likely to point at.
        """
        if len(self.entities) <= self.max_entities:
            return
        order = list(self.entities.items())
        ranked = sorted(
            range(len(order)), key=lambda i: (order[i][1]["seen"], i), reverse=True
        )[: self.max_entities]
        self.entities = OrderedDict(order[i] for i in sorted(ranked))

    def render(self) -> str:
        parts: List[str] = []
        if self.topic:
            parts.append(f"TEMA DEL DOCUMENTO: {self.topic}")
        if self.entities:
            lines = "\n".join(
                f"- {r['name']} ({r['type']})" for r in self.entities.values()
            )
            parts.append("ENTIDADES YA MENCIONADAS:\n" + lines)
        if self.tail:
            parts.append(f"TEXTO INMEDIATAMENTE ANTERIOR: «{self.tail}»")
        return "\n\n".join(parts) if parts else "(inicio del documento; nada leído aún)"


def build_chunks(units: List[Sentence], chunk_chars: int) -> List[List[Sentence]]:
    """Group consecutive units into chunks of at most `chunk_chars`.

    A unit is never split, so every chunk boundary is also a unit boundary and provenance
    offsets remain those of the original segmentation.
    """
    chunks: List[List[Sentence]] = []
    current: List[Sentence] = []
    size = 0
    for u in units:
        if current and size + len(u.text) > chunk_chars:
            chunks.append(current)
            current, size = [], 0
        current.append(u)
        size += len(u.text)
    if current:
        chunks.append(current)
    return chunks


def _render_block(chunk: List[Sentence]) -> str:
    return "\n".join(f"[{u.index}] {u.text}" for u in chunk)


def extract_chunk(client, model: str, state: str, chunk: List[Sentence],
                  extra: Optional[dict] = None):
    """One structured call covering a whole chunk.

    Returns `(MultiUnitExtraction | None, usage, UnitFailure | None)`; see `structured_call`.
    """
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user",
         "content": USER_TEMPLATE.format(state=state, block=_render_block(chunk))},
    ]
    return structured_call(client, model, messages, MultiUnitExtraction,
                           units=[u.index for u in chunk], extra=extra)


def extract_document_sequential(
    text: str,
    source: SourceMeta,
    client,
    model: str,
    chunk_chars: int = 2000,
    max_state_entities: int = 40,
    tail_chars: int = 320,
    block_units: bool = False,
    progress: Optional[Callable] = None,
    traced: bool = False,
    session_id: Optional[str] = None,
) -> DocumentExtraction:
    """Walk `text` once in chunks, carrying bounded state forward.

    `progress(chunk, result, usage)` is called once per chunk rather than once per unit;
    `result` is None when the call failed, and the failure is recorded in `run.failures`.
    """
    units = split_blocks(text) if block_units else split_sentences(text)
    unit_kind = UnitKind.BLOCK if block_units else UnitKind.SENTENCE
    chunks = build_chunks(units, chunk_chars)

    state = CarriedState(max_entities=max_state_entities, tail_chars=tail_chars,
                         topic=source.title)
    triples: List[RawTriple] = []
    bad_index = 0
    repeated = 0
    peak_state = 0

    params = {
        "unit_kind": unit_kind.value,
        "prompt_version": PROMPT_VERSION,
        "chunk_chars": chunk_chars,
        "max_state_entities": max_state_entities,
        "tail_chars": tail_chars,
        "n_units": len(units),
        "n_chunks": len(chunks),
    }
    run = ExtractionRun(
        method=METHOD, model=model,
        started_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        params=params,
    )

    with document_trace(
        name=f"{METHOD}:{source.doc_id}",
        traced=traced,
        input={"doc_id": source.doc_id, "n_chars": len(text),
               "n_units": len(units), "n_chunks": len(chunks)},
        metadata={"method": METHOD, "model": model, **params},
        tags=[METHOD, model, unit_kind.value],
        session_id=session_id,
    ) as trace:
        run.trace_id = trace.id

        for c_i, chunk in enumerate(chunks):
            rendered = state.render()
            peak_state = max(peak_state, len(rendered))
            ctx = ContextRef(
                kind=ContextKind.CARRIED_STATE, doc_id=source.doc_id,
                n_chars=len(rendered), digest=digest_of(rendered),
            )
            result, usage, failure = extract_chunk(
                client, model, rendered, chunk,
                extra=call_kwargs(
                    traced, f"chunk-{c_i}",
                    doc_id=source.doc_id, chunk_index=c_i,
                    unit_first=chunk[0].index, unit_last=chunk[-1].index,
                    n_units=len(chunk), state_chars=len(rendered),
                    context_kind=ctx.kind.value, context_digest=ctx.digest,
                ),
            )
            if progress:
                progress(chunk, result, usage)
            if failure is not None:
                run.failures.append(failure)
                # The text still moves the state forward, so the next chunk can resolve
                # what this one introduced even though nothing was extracted from it.
                state.update([], chunk[-1].text)
                continue

            by_index = {u.index: u for u in chunk}
            answered: set = set()
            produced: List[RawTriple] = []
            for unit_result in result.units:
                unit = by_index.get(unit_result.unit_index)
                if unit is None:
                    # The model cited a unit outside this chunk; there is no honest span to
                    # attach, so the answer is dropped rather than anchored to a guess.
                    bad_index += 1
                    continue
                if unit.index in answered:
                    # A second answer for the same unit in one call would double its triples.
                    repeated += 1
                    continue
                answered.add(unit.index)
                if not unit_result.is_assertion:
                    continue
                provenance = Provenance(
                    unit_index=unit.index, unit_kind=unit_kind,
                    char_start=unit.start, char_end=unit.end, text=unit.text,
                )
                for t in unit_result.triples:
                    produced.append(build_raw_triple(t, provenance, ctx))

            triples.extend(produced)
            state.update(produced, chunk[-1].text)

        doc = DocumentExtraction(source=source, run=run, triples=triples)
        trace.update(output={
            "n_triples": len(doc.triples),
            "n_anomalies": doc.anomaly_count,
            "n_chunks": len(chunks),
            "out_of_range_unit_indices": bad_index,
            "repeated_unit_answers": repeated,
            "n_failed_calls": len(run.failures),
            "peak_state_chars": peak_state,
        })

    flush(traced)
    doc.run.params["out_of_range_unit_indices"] = bad_index
    doc.run.params["repeated_unit_answers"] = repeated
    doc.run.params["peak_state_chars"] = peak_state
    return doc
