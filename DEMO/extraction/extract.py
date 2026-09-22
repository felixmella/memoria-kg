"""Extraction method `unit-context`: raw text -> structured triples.

One structured LLM call per unit. The call receives the *target unit* plus the *broader
document context*, and returns whether the unit asserts something and, if so, the
Subject-Predicate-Object triples it asserts. The model resolves implicit
subjects/objects/dates against the context but only reports facts asserted by the target
unit. Provenance offsets are attached by us afterward, never by the model.

This is the method carried over from the first-stage work, ported to the shared output
contract in `schema.py` so its results are directly comparable with other methods. The
prompt and the call structure are unchanged.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import List, Optional

from openai import OpenAI

from .schema import (
    ContextKind,
    ContextRef,
    DocumentExtraction,
    ExtractionRun,
    Provenance,
    SourceMeta,
    UnitExtraction,
    RawTriple,
    UnitKind,
    build_raw_triple,
    digest_of,
)
from .prompts import PROMPT_VERSION, system_prompt
from .segment import build_context, split_blocks, split_sentences
from .tracing import call_kwargs, document_trace, flush

ENTRADA_UNIT = """\
ENTRADA
Recibes una ORACIÓN OBJETIVO y, como contexto, su documento (en una cronología, el artículo
narrativo del mismo tema). Extraes solo lo que afirma la oración objetivo.

"""

CONTEXTO_UNIT = """\
CONTEXTO
- Úsalo solo para resolver lo implícito de la oración objetivo: correferencias ("él", "Se",
  "ese cargo"), sujetos elididos, siglas, fechas heredadas. Indica en notes qué resolviste.
- No extraigas hechos que pertenezcan a otras oraciones del contexto.
"""

SYSTEM_PROMPT = system_prompt(ENTRADA_UNIT, CONTEXTO_UNIT)

# The document context is placed FIRST and identically on every call so it forms a stable
# prefix that OpenAI prompt caching can reuse across all sentences of a document; only the
# target sentence (the suffix) varies. Do not move {context} below {sentence}.
USER_TEMPLATE = """\
CONTEXTO DEL DOCUMENTO (úsalo solo para resolver información implícita de la oración
objetivo; NO extraigas hechos que pertenezcan a otras oraciones):
\"\"\"{context}\"\"\"

ORACIÓN OBJETIVO (extrae SOLO las tripletas que esta oración afirma):
\"\"\"{sentence}\"\"\""""


METHOD = "unit-context"


def _parse(client, model: str, messages: list, extra: dict):
    """One structured call.

    `temperature` is deliberately not sent. The 5.x tiers reject any value but their
    default, and every model applies its own default when the parameter is absent -- so
    passing it bought nothing and cost a rejected request per unit, each of which also
    showed up in the trace as a failed generation.
    """
    return client.chat.completions.parse(
        model=model, messages=messages, response_format=UnitExtraction, **extra
    )


def extract_unit(
    client,
    model: str,
    sentence: str,
    context: str,
    extra: Optional[dict] = None,
):
    """Returns (UnitExtraction, usage). `usage` may be None."""
    extra = extra or {}
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {
            "role": "user",
            "content": USER_TEMPLATE.format(sentence=sentence, context=context),
        },
    ]
    completion = _parse(client, model, messages, extra)

    usage = completion.usage
    parsed = completion.choices[0].message.parsed
    if parsed is None:  # refusal or unparsable
        return UnitExtraction(is_assertion=False, triples=[]), usage
    return parsed, usage


def extract_document(
    text: str,
    source: SourceMeta,
    client,
    model: str,
    max_context_chars: int = 12000,
    context_text: Optional[str] = None,
    context_doc_id: Optional[str] = None,
    block_units: bool = False,
    progress: Optional[callable] = None,
    traced: bool = False,
    session_id: Optional[str] = None,
) -> DocumentExtraction:
    """Extract triples from `text`, one unit at a time.

    Normal mode: units are sentences, and the context is the document (or, for a document
    longer than `max_context_chars`, its fixed-grid segment; see `build_context`).
    Chronology mode (`block_units=True` + `context_text`): units are blank-line-separated
    blocks, each keeping its date glued to its event, and `context_text` -- the narrative
    article -- is sent verbatim as context for every block.

    With `traced`, the whole document is one Langfuse trace and every call a nested
    generation, tagged so runs of different methods over the same article are comparable.
    """
    units = split_blocks(text) if block_units else split_sentences(text)
    unit_kind = UnitKind.BLOCK if block_units else UnitKind.SENTENCE
    triples: List[RawTriple] = []
    params = {
        "unit_kind": unit_kind.value,
        "prompt_version": PROMPT_VERSION,
        "max_context_chars": max_context_chars,
        "context_doc": context_doc_id,
        "n_units": len(units),
    }
    run = ExtractionRun(
        method=METHOD,
        model=model,
        started_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        params=params,
    )

    with document_trace(
        name=f"{METHOD}:{source.doc_id}",
        traced=traced,
        input={"doc_id": source.doc_id, "n_chars": len(text), "n_units": len(units)},
        metadata={"method": METHOD, "model": model, **params},
        tags=[METHOD, model, unit_kind.value],
        session_id=session_id,
    ) as trace:
        run.trace_id = trace.id

        for unit in units:
            if context_text is not None:
                context = context_text
                ctx = ContextRef(
                    kind=ContextKind.SIBLING_DOC, doc_id=context_doc_id,
                    n_chars=len(context), digest=digest_of(context),
                )
            else:
                context, c_start, c_end = build_context(
                    text, unit.start, unit.end, max_context_chars
                )
                whole = c_start == 0 and c_end == len(text)
                ctx = ContextRef(
                    kind=ContextKind.DOCUMENT if whole else ContextKind.WINDOW,
                    doc_id=source.doc_id, char_start=c_start, char_end=c_end,
                    n_chars=len(context), digest=digest_of(context),
                )

            result, usage = extract_unit(
                client, model, unit.text, context,
                extra=call_kwargs(
                    traced, f"unit-{unit.index}",
                    doc_id=source.doc_id, unit_index=unit.index,
                    unit_kind=unit_kind.value, char_start=unit.start, char_end=unit.end,
                    context_kind=ctx.kind.value, context_digest=ctx.digest,
                ),
            )
            if progress:
                progress(unit, result, usage)
            if not result.is_assertion:
                continue

            provenance = Provenance(
                unit_index=unit.index, unit_kind=unit_kind,
                char_start=unit.start, char_end=unit.end, text=unit.text,
            )
            for t in result.triples:
                triples.append(build_raw_triple(t, provenance, ctx))

        doc = DocumentExtraction(source=source, run=run, triples=triples)
        trace.update(output={
            "n_triples": len(doc.triples),
            "n_anomalies": doc.anomaly_count,
            "distinct_contexts": len({t.context.digest for t in doc.triples}),
        })

    flush(traced)
    return doc
