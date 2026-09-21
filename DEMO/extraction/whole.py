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
from typing import List, Optional

from .prompts import RULES_CORE, RULES_TEMPORAL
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

INTRO_WHOLE = """\
Eres un extractor de información histórica desde textos para construir un grafo de conocimiento.
Recibes el ARTÍCULO COMPLETO con sus oraciones numeradas, y el TEMA del artículo. Para CADA
oración numerada decides si afirma algo y devuelves las tripletas Sujeto–Predicado–Objeto que
ESA oración afirma, citando su índice.

"""

CONTEXT_WHOLE = """\
CONTEXTO
- Tienes el artículo ENTERO. Resuelve correferencias, sujetos elididos y siglas usando cualquier
  parte del texto —hacia atrás o hacia adelante— y el TEMA del artículo ("él", "lo", "Se", "ese
  cargo" => la entidad concreta) e indica en notes qué resolviste.
- Recorre TODAS las oraciones numeradas, sin saltarte ninguna, y responde por cada una con su
  índice. Si una oración no afirma nada, devuélvela igualmente con is_assertion=false y
  triples=[].
- Cada tripleta pertenece a la oración cuyo índice citas: no le atribuyas a una oración hechos
  que afirma otra, aunque los hayas resuelto con ella.

"""

SYSTEM_PROMPT = INTRO_WHOLE + RULES_CORE + CONTEXT_WHOLE + RULES_TEMPORAL

GLEANING_SYSTEM = INTRO_WHOLE + RULES_CORE + """\
CONTEXTO
- Tienes el artículo ENTERO y una lista de lo YA EXTRAÍDO en una pasada anterior.
- Devuelve SOLO las afirmaciones que FALTAN. No repitas ninguna de las ya extraídas, ni sus
  equivalentes con otra redacción.
- Si no falta nada en una oración, devuélvela con is_assertion=false y triples=[]. Es correcto
  y esperable que la mayoría no tenga nada nuevo: no inventes para rellenar.
- Resuelve lo implícito con cualquier parte del texto y con el TEMA del artículo.

""" + RULES_TEMPORAL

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


def extract_pass(client, model: str, system: str, user: str, extra: Optional[dict] = None):
    """One structured call covering the whole article. Returns (MultiUnitExtraction, usage)."""
    completion = client.chat.completions.parse(
        model=model,
        messages=[{"role": "system", "content": system},
                  {"role": "user", "content": user}],
        response_format=MultiUnitExtraction,
        **(extra or {}),
    )
    parsed = completion.choices[0].message.parsed
    if parsed is None:  # refusal or unparsable
        return MultiUnitExtraction(units=[]), completion.usage
    return parsed, completion.usage


def extract_document_whole(
    text: str,
    source: SourceMeta,
    client,
    model: str,
    gleanings: int = 0,
    block_units: bool = False,
    progress: Optional[callable] = None,
    traced: bool = False,
    session_id: Optional[str] = None,
) -> DocumentExtraction:
    """Extract the whole article in one call, plus `gleanings` follow-up passes.

    `progress(units, result, usage)` is called once per pass.
    """
    units = split_blocks(text) if block_units else split_sentences(text)
    unit_kind = UnitKind.BLOCK if block_units else UnitKind.SENTENCE
    by_index = {u.index: u for u in units}
    block = _render_block(units)
    topic = source.title or source.article_id or source.doc_id

    triples: List[RawTriple] = []
    answered: set = set()
    bad_index = 0

    params = {
        "unit_kind": unit_kind.value,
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
            result, usage = extract_pass(
                client, model, system, user,
                extra=call_kwargs(
                    traced, f"pass-{pass_index}",
                    doc_id=source.doc_id, pass_index=pass_index,
                    n_units=len(units), context_kind=ctx.kind.value,
                    context_digest=ctx.digest,
                ),
            )
            if progress:
                progress(units, result, usage)

            for unit_result in result.units:
                unit = by_index.get(unit_result.unit_index)
                if unit is None:
                    # Cited a unit that does not exist; there is no honest span to attach.
                    bad_index += 1
                    continue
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
            "gleaned": sum(1 for t in doc.triples if t.pass_index > 0),
        })

    flush(traced)
    doc.run.params.update({
        "units_answered": len(answered),
        "units_skipped": len(units) - len(answered),
        "out_of_range_unit_indices": bad_index,
    })
    return doc
