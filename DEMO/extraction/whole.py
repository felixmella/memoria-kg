"""Extraction method `whole-article`: the entire article in a single call.

Memoria Chilena minisites are short and self-contained, so the whole text fits in one
prompt. This method exploits that directly: segment in Python, number the units, hand the
model all of them at once with the article's topic, and take back one answer per unit.

Against method 1 it makes one call instead of n, and the model can resolve implicit
references in *both* directions -- method 1 and method 3 only ever see what came before a
unit, while here a pronoun can be resolved by a name that appears two sentences later.
Against method 3 it carries no state machinery, because there is no previous chunk: the
context is simply the article.

Provenance is unchanged and still computed here, never generated. The model is shown units
we segmented and numbered and cites an index; the offsets are looked up in Python, an
out-of-range index is rejected outright, and `build_raw_triple` checks that each mention
actually occurs in the unit it was attributed to.

Recall is the known weakness of putting a lot of text in one call: a model asked about a
large block extracts fewer assertions per sentence than one asked about a small block
(measured for this corpus, and consistent with the GraphRAG chunk-size result). Two
countermeasures are built in and both are optional so their effect can be measured:

*Full coverage.* The model is required to answer for every numbered unit, including the
ones that assert nothing. Skipped units are then detectable rather than silent, and
`units_answered` is reported alongside `n_units`.

*Gleanings.* With `gleanings > 0` the article is sent again with what was already found,
asking only for what was missed. This is the standard fix for the recall loss above. It
costs one extra pass of input per round, which is cheap here because output dominates the
bill -- but it is off by default so that `whole-article` means the single call it says.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Callable, List, Optional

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

METHOD = "whole-article"

ENTRADA_WHOLE = """\
ENTRADA
Recibes el ARTÍCULO COMPLETO con sus oraciones numeradas y su TEMA. Respondes por CADA
oración, citando su índice, incluso las que no afirman nada (is_assertion=false).

"""

CONTEXTO_WHOLE = """\
CONTEXTO
- Resuelve lo implícito con cualquier parte del artículo, hacia atrás o hacia adelante, y con
  el TEMA; indica en notes qué resolviste.
- Cada tripleta pertenece a la oración cuyo índice citas, aunque la hayas resuelto con otra.
"""

CONTEXTO_GLEANING = """\
CONTEXTO
- Recibes además lo YA EXTRAÍDO en una pasada anterior. Devuelve SOLO lo que falta, sin
  repetir nada ni reformularlo. Es esperable que la mayoría de las oraciones no tengan nada
  nuevo: no inventes para rellenar.
- Resuelve lo implícito con cualquier parte del artículo y con el TEMA.
"""

SYSTEM_PROMPT = system_prompt(ENTRADA_WHOLE, CONTEXTO_WHOLE)
GLEANING_SYSTEM = system_prompt(ENTRADA_WHOLE, CONTEXTO_GLEANING)

USER_TEMPLATE = """\
TEMA DEL ARTÍCULO: {topic}

ARTÍCULO COMPLETO — responde por CADA oración numerada, citando su unit_index:
{block}"""

GLEANING_TEMPLATE = """\
TEMA DEL ARTÍCULO: {topic}

ARTÍCULO COMPLETO:
{block}

YA EXTRAÍDO (no repitas nada de esto):
{already}

Devuelve SOLO lo que falte."""


def _render_block(units: List[Sentence]) -> str:
    return "\n".join(f"[{u.index}] {u.text}" for u in units)


def _render_found(triples: List[RawTriple]) -> str:
    """Compact digest of what a previous pass produced, for the gleaning prompt."""
    if not triples:
        return "(nada)"
    lines = []
    for t in triples:
        obj = t.object.canonical_guess if t.object else "—"
        lines.append(
            f"[{t.provenance.unit_index}] {t.subject.canonical_guess} · "
            f"{t.predicate_raw} · {obj}"
        )
    return "\n".join(lines)


def extract_pass(client, model: str, system: str, user: str, units: List[int],
                 pass_index: int = 0, extra: Optional[dict] = None):
    """One structured call covering the whole article.

    Returns `(MultiUnitExtraction | None, usage, UnitFailure | None)`; see `structured_call`.
    """
    messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    return structured_call(client, model, messages, MultiUnitExtraction, units=units,
                           pass_index=pass_index, extra=extra)


def extract_document_whole(
    text: str,
    source: SourceMeta,
    client,
    model: str,
    gleanings: int = 0,
    block_units: bool = False,
    progress: Optional[Callable] = None,
    traced: bool = False,
    session_id: Optional[str] = None,
) -> DocumentExtraction:
    """Extract the whole article in one call, plus `gleanings` follow-up passes.

    `progress(units, result, usage)` is called once per pass; `result` is None when the
    call failed, and the failure is recorded in `run.failures`.
    """
    units = split_blocks(text) if block_units else split_sentences(text)
    unit_kind = UnitKind.BLOCK if block_units else UnitKind.SENTENCE
    by_index = {u.index: u for u in units}
    block = _render_block(units)
    topic = source.title or source.article_id or source.doc_id

    triples: List[RawTriple] = []
    answered: set = set()
    bad_index = 0
    repeated = 0

    params = {
        "unit_kind": unit_kind.value,
        "prompt_version": PROMPT_VERSION,
        "n_units": len(units),
        "gleanings": gleanings,
        "topic": topic,
    }
    run = ExtractionRun(
        method=METHOD, model=model,
        started_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        params=params,
    )

    # The article itself is the context, identically on every pass.
    ctx = ContextRef(
        kind=ContextKind.DOCUMENT, doc_id=source.doc_id,
        char_start=0, char_end=len(text), n_chars=len(text), digest=digest_of(text),
    )

    with document_trace(
        name=f"{METHOD}:{source.doc_id}",
        traced=traced,
        input={"doc_id": source.doc_id, "n_chars": len(text),
               "n_units": len(units), "topic": topic},
        metadata={"method": METHOD, "model": model, **params},
        tags=[METHOD, model, unit_kind.value],
        session_id=session_id,
    ) as trace:
        run.trace_id = trace.id

        for pass_index in range(1 + max(0, gleanings)):
            if pass_index == 0:
                system = SYSTEM_PROMPT
                user = USER_TEMPLATE.format(topic=topic, block=block)
            else:
                system = GLEANING_SYSTEM
                user = GLEANING_TEMPLATE.format(
                    topic=topic, block=block, already=_render_found(triples)
                )
            result, usage, failure = extract_pass(
                client, model, system, user, units=list(by_index), pass_index=pass_index,
                extra=call_kwargs(
                    traced, f"pass-{pass_index}",
                    doc_id=source.doc_id, pass_index=pass_index,
                    n_units=len(units), context_kind=ctx.kind.value,
                    context_digest=ctx.digest,
                ),
            )
            if progress:
                progress(units, result, usage)
            if failure is not None:
                run.failures.append(failure)
                continue

            in_pass: set = set()
            for unit_result in result.units:
                unit = by_index.get(unit_result.unit_index)
                if unit is None:
                    # Cited a unit that does not exist; there is no honest span to attach.
                    bad_index += 1
                    continue
                if unit.index in in_pass:
                    # A second answer for the same unit in one pass would double its triples.
                    repeated += 1
                    continue
                in_pass.add(unit.index)
                answered.add(unit.index)
                if not unit_result.is_assertion:
                    continue
                provenance = Provenance(
                    unit_index=unit.index, unit_kind=unit_kind,
                    char_start=unit.start, char_end=unit.end, text=unit.text,
                )
                for t in unit_result.triples:
                    triples.append(build_raw_triple(t, provenance, ctx, pass_index))

        doc = DocumentExtraction(source=source, run=run, triples=triples)
        trace.update(output={
            "n_triples": len(doc.triples),
            "n_anomalies": doc.anomaly_count,
            "units_answered": len(answered),
            "units_skipped": len(units) - len(answered),
            "out_of_range_unit_indices": bad_index,
            "repeated_unit_answers": repeated,
            "n_failed_calls": len(run.failures),
            "gleaned": sum(1 for t in doc.triples if t.pass_index > 0),
        })

    flush(traced)
    doc.run.params.update({
        "units_answered": len(answered),
        "units_skipped": len(units) - len(answered),
        "out_of_range_unit_indices": bad_index,
        "repeated_unit_answers": repeated,
    })
    return doc
