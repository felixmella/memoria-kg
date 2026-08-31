"""Step 1: raw text -> structured triples.

For every sentence we make one structured LLM call. The call receives the *target
sentence* plus the *broader document context*, and returns whether the sentence asserts
something and, if so, the Subject-Predicate-Object triples it asserts. The model resolves
implicit subjects/objects/dates against the context but only reports facts asserted by the
target sentence. Provenance offsets are attached by us afterward.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import List, Optional

from openai import OpenAI

from .schema import (
    DocumentExtraction,
    RawTriple,
    SentenceExtraction,
    SourceMeta,
)
from .segment import build_context, split_blocks, split_sentences

SYSTEM_PROMPT = """\
Eres un extractor de información histórica desde textos para construir un grafo de conocimiento. 
A partir de UNA oración objetivo —usando el resto del documento solo como contexto para resolver lo
implícito— extraes los hechos que ESA oración afirma como tripletas Sujeto–Predicado–Objeto.

QUÉ EXTRAER
- is_assertion=true solo si la oración afirma al menos un hecho CONCRETO y relacional. Las
  oraciones narrativas, retóricas, figurativas o valorativas, sin un hecho concreto =>
  is_assertion=false y triples=[].
- Una afirmación = una tripleta. No dupliques una relación invirtiendo sujeto y objeto;
  elige la dirección natural.
- Sé fiel: no inventes nada que el texto no respalde; ante la duda, baja confidence o
  descarta. IGNORA las referencias bibliográficas (autor–título–editorial–año–página) y no
  uses sus años como fechas.

ENTIDADES (sujeto y objeto)
- surface: la mención MÍNIMA tal como aparece (un nombre, o un pronombre/frase corta: "él",
  "Se", "su gestión"). Nunca la cláusula completa, el verbo ni otras entidades.
- canonical_guess: la forma más completa y precisa inferible del contexto (nombre completo,
  lugar completo, sigla expandida).
- Las FECHAS y las CANTIDADES nunca son entidades: una fecha va en temporal; una cifra sola
  ("629.082 matriculados") es un valor, no un nodo.
- object es OPCIONAL: si el verbo es intransitivo y no hay objeto real ("X falleció",
  "X nació"), object=null. No inventes un objeto, ni repitas el sujeto, ni uses la fecha o
  un título/aposición del sujeto ("el Ministro X") como objeto. Si hay complementos reales
  (causa, lugar), añádelos como tripletas binarias ("X" — "morir de/en" — "Y").

PREDICADO
- predicate_raw: SOLO la relación (verbo o frase relacional), tal como aparece, sin tokens
  del sujeto ni del objeto, concisa y SIN normalizar. Si la relación se expresa por
  convención y no por un verbo ("(Lugar, año - Lugar, año)", aposiciones, "Hijo de X"), usa
  un infinitivo breve ("nacer en", "morir en", "ser hijo de"); no copies puntuación.

CONTEXTO
- Resuelve correferencias y sujetos/objetos implícitos con el contexto ("él", "lo", "Se",
  "ese cargo" => la entidad concreta) e indica en notes qué resolviste.

TEMPORALIDAD
- Ancla el hecho en el tiempo siempre que puedas, incluso parentesco o matrimonio si admiten
  una fecha o un inicio.
- explicit=true si la fecha está en la oración objetivo; explicit=false si la infieres del
  contexto (fecha heredada, o rango acotado por el lapso vital o eventos cercanos). No
  inventes una fecha precisa: si solo puedes acotar, usa un rango (kind="period",
  value="1900/1904").
- kind="unknown" si el hecho ocurre en el tiempo pero no puedes acotarlo; kind="atemporal"
  solo si la relación no tiene ubicación temporal alguna. En ambos, value=null.
"""

# The document context is placed FIRST and identically on every call so it forms a stable
# prefix that OpenAI prompt caching can reuse across all sentences of a document; only the
# target sentence (the suffix) varies. Do not move {context} below {sentence}.
USER_TEMPLATE = """\
CONTEXTO DEL DOCUMENTO (úsalo solo para resolver información implícita de la oración
objetivo; NO extraigas hechos que pertenezcan a otras oraciones):
\"\"\"{context}\"\"\"

ORACIÓN OBJETIVO (extrae SOLO las tripletas que esta oración afirma):
\"\"\"{sentence}\"\"\""""


def _parse(client: OpenAI, model: str, messages: list, with_temperature: bool):
    kwargs = dict(model=model, messages=messages, response_format=SentenceExtraction)
    if with_temperature:
        kwargs["temperature"] = 0
    return client.chat.completions.parse(**kwargs)


def extract_sentence(
    client: OpenAI,
    model: str,
    sentence: str,
    context: str,
):
    """Returns (SentenceExtraction, usage). `usage` may be None."""
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {
            "role": "user",
            "content": USER_TEMPLATE.format(sentence=sentence, context=context),
        },
    ]
    try:
        completion = _parse(client, model, messages, with_temperature=True)
    except Exception as exc:  # some models only support their default temperature
        if "temperature" in str(exc).lower():
            completion = _parse(client, model, messages, with_temperature=False)
        else:
            raise

    usage = completion.usage
    parsed = completion.choices[0].message.parsed
    if parsed is None:  # refusal or unparsable
        return SentenceExtraction(is_assertion=False, triples=[]), usage
    return parsed, usage


def extract_document(
    text: str,
    source: SourceMeta,
    client: OpenAI,
    model: str,
    max_context_chars: int = 12000,
    context_text: Optional[str] = None,
    block_units: bool = False,
    progress: Optional[callable] = None,
) -> DocumentExtraction:
    """Extract triples from `text`, one unit at a time.

    Normal mode: units are sentences, and the context is a window of `text` around each one.
    Chronology mode (`block_units=True` + `context_text` set): units are blank-line-separated
    blocks (each keeps its date glued to its event), and `context_text` (e.g. the narrative
    biography) is sent verbatim as context for every block.
    """
    units = split_blocks(text) if block_units else split_sentences(text)
    triples: List[RawTriple] = []
    extracted_at = datetime.now(timezone.utc).isoformat(timespec="seconds")

    for unit in units:
        if context_text is not None:
            context = context_text
        else:
            context = build_context(text, unit.start, unit.end, max_context_chars)
        result, usage = extract_sentence(client, model, unit.text, context)
        if progress:
            progress(unit, result, usage)
        if not result.is_assertion:
            continue
        for t in result.triples:
            triples.append(
                RawTriple(
                    subject=t.subject,
                    predicate_raw=t.predicate_raw,
                    object=t.object,
                    temporal=t.temporal,
                    confidence=t.confidence,
                    notes=t.notes,
                    sentence_index=unit.index,
                    char_start=unit.start,
                    char_end=unit.end,
                    sentence=unit.text,
                )
            )

    return DocumentExtraction(
        source=source,
        extraction_model=model,
        extracted_at=extracted_at,
        triples=triples,
    )
