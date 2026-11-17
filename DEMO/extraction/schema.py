"""The extraction output contract.

Every extraction method writes this format, so their outputs can be compared directly.
The methods differ in how they arrive at the units and what context they show the model;
they do not differ in what they emit.

Three layers:

1. *LLM output* (`LLMTriple`, `UnitExtraction`, `MultiUnitExtraction`): exactly what a model
   returns. It never reports character offsets — LLMs are unreliable at counting characters
   — and never reports which document it read. Methods that answer about several units in
   one call return `MultiUnitExtraction`, where the unit index is structural: the model
   cites an index we gave it, and we look the offsets up ourselves.

2. *Deterministic provenance* (`Provenance`, `ContextRef`), attached by us in Python.
   `Provenance` says where the assertion lives in the source and is the faithfulness
   guarantee: `source_text[char_start:char_end] == text`, always, for every method.
   `ContextRef` says what the model was looking at when it produced the triple — a window,
   a sibling document, carried agent state. That one is diagnostic, not a guarantee, and
   it is the field that differs most between methods.

3. *Stored* (`RawTriple`, `DocumentExtraction`): the layer the graph loader consumes. No
   canonical predicates, no entity ids, no database — faithful raw triples with reliable
   provenance, plus the run metadata needed to attribute a difference between two methods.

Schema violations are recorded, not raised. A malformed temporal value is evidence about a
model's constraint compliance — one of the things these experiments measure — so
`build_raw_triple` normalizes what it can, notes what it could not, and keeps the triple.
Losing a paid-for extraction to a failed assertion would destroy the measurement.
"""

from __future__ import annotations

import calendar
import hashlib
import re
import unicodedata
from datetime import date
from enum import Enum
from typing import Any, Dict, List, NamedTuple, Optional, Tuple

from pydantic import BaseModel, Field

# Bump when a change makes previously written files unreadable. Stored on every document so
# a stale file announces itself instead of failing deep inside a load.
SCHEMA_VERSION = 2


# --------------------------------------------------------------------------------------
# Vocabularies
# --------------------------------------------------------------------------------------


class TemporalKind(str, Enum):
    DATE = "date"          # full or partial calendar date, e.g. 1833-09-11
    YEAR = "year"          # a single year, e.g. 1833
    CENTURY = "century"    # e.g. XIX
    PERIOD = "period"      # a range, e.g. 1830/1850; open-ended as 1941/..
    ATEMPORAL = "atemporal"  # relation with genuinely no temporal placement at all
    UNKNOWN = "unknown"    # situated in time but not anchorable from the text


class EntityType(str, Enum):
    PERSON = "PERSON"
    ORG = "ORG"
    PLACE = "PLACE"
    EVENT = "EVENT"
    WORK = "WORK"
    ROLE = "ROLE"
    OTHER = "OTHER"


class UnitKind(str, Enum):
    """What one extraction unit is. Chosen by the method, not by the model."""

    SENTENCE = "sentence"    # sentence-level segmentation (method 1)
    BLOCK = "block"          # blank-line-separated entry, keeps a date glued to its event
    CHUNK = "chunk"          # a span of several sentences (windowed / agentic methods)
    DOCUMENT = "document"    # the whole text as one unit


class ContextKind(str, Enum):
    """What the model saw *besides* the unit itself."""

    NONE = "none"                    # the unit alone
    DOCUMENT = "document"            # the unit's own document, in full
    WINDOW = "window"                # a character window of the unit's own document
    SIBLING_DOC = "sibling_doc"      # a different document (chronology <- narrative)
    CARRIED_STATE = "carried_state"  # state accumulated by a sequential/agentic pass
    DERIVED = "derived"              # model-generated intermediate (summary, pass-1 notes)


# --------------------------------------------------------------------------------------
# Layer 1: LLM output
# --------------------------------------------------------------------------------------


class EntityMention(BaseModel):
    surface: Optional[str] = Field(
        description=(
            "The MINIMAL mention of the entity exactly as it appears in the target unit: a "
            "name, or a short pronoun/phrase like 'él', 'Se', 'su gestión'. Never the whole "
            "clause, the verb, or other entities. NULL when the entity is not mentioned in "
            "the unit at all and was recovered from context (an elided subject, as in a "
            "chronology entry 'Ingresa a la Escuela Militar'). Never invent a placeholder."
        )
    )
    canonical_guess: str = Field(
        min_length=1,
        description=(
            "The fullest, most precise form inferable from context: full personal name, "
            "complete place name, institution name with acronyms expanded. This is the "
            "extraction-time hint for later entity alignment."
        ),
    )
    type: EntityType = Field(
        description="Entity category; use OTHER when none clearly fits."
    )


class TemporalInfo(BaseModel):
    value: Optional[str] = Field(
        description=(
            "Normalized temporal value: '1833', '1833-09-11', 'XIX', or a range "
            "'1900/1904' ('1941/..' for open-ended). Null when kind is 'atemporal' or "
            "'unknown'."
        )
    )
    kind: TemporalKind
    explicit: bool = Field(
        description=(
            "True if the time is stated in the TARGET unit; false if it was inherited or "
            "inferred from the surrounding context."
        )
    )
    raw_mention: Optional[str] = Field(
        description="The textual time expression this came from, if any; otherwise null."
    )


class LLMTriple(BaseModel):
    """A single Subject-Predicate-Object assertion as returned by the model."""

    subject: EntityMention
    predicate_raw: str = Field(
        min_length=1,
        description=(
            "ONLY the relation (verb or relational phrase), as expressed in the text, "
            "WITHOUT subject or object tokens and WITHOUT normalizing to any canonical "
            "vocabulary. Keep it concise. When the relation is conveyed by a convention "
            "(birth/death in '(Place, year - Place, year)', appositions, 'Hijo de X') rather "
            "than an explicit verb, use a short infinitive predicate ('nacer en', 'morir en', "
            "'ser hijo de'); never copy punctuation/parentheses."
        ),
    )
    object: Optional[EntityMention] = Field(
        description="The object entity, or null for INTRANSITIVE assertions that have no "
                    "object (e.g. 'X falleció', 'X nació', 'X renunció'). Never fabricate "
                    "one, repeat the subject, or use a date or an appositive title as the "
                    "object."
    )
    temporal: TemporalInfo
    confidence: float = Field(
        ge=0.0,
        le=1.0,
        description="0..1 confidence the assertion is correct and faithful to the text.",
    )
    notes: Optional[str] = Field(
        description=(
            "What was resolved from context (coreference, inherited/inferred date, expanded "
            "acronym), or null."
        )
    )


class UnitExtraction(BaseModel):
    """The model's answer about ONE unit. Used when a call covers a single unit."""

    is_assertion: bool = Field(
        description=(
            "True if the target unit asserts at least one concrete, relational fact. "
            "Purely narrative, rhetorical, figurative or evaluative sentences are not."
        )
    )
    triples: List[LLMTriple]


class UnitResult(UnitExtraction):
    """One unit's answer, self-identifying by the index we showed the model.

    The model cites an index from a numbered list it was given; it never reports offsets.
    Provenance is still looked up in Python, so a wrong index is a detectable error rather
    than a silent corruption of the source span.
    """

    unit_index: int = Field(
        ge=0, description="Index of the unit this answer is about, as numbered in the prompt."
    )


class MultiUnitExtraction(BaseModel):
    """The model's answer about SEVERAL units in one call (batched / whole-document methods)."""

    units: List[UnitResult]


# --------------------------------------------------------------------------------------
# Layer 2: deterministic provenance, attached in Python
# --------------------------------------------------------------------------------------


class Provenance(BaseModel):
    """Where the assertion lives in the source text.

    The invariant every method must satisfy:
        source_text[char_start:char_end] == text
    """

    unit_index: int = Field(ge=0)
    unit_kind: UnitKind
    char_start: int = Field(ge=0)
    char_end: int = Field(ge=0)
    text: str = Field(min_length=1, description="The exact unit text these offsets span.")


class ContextRef(BaseModel):
    """What the model was looking at, besides the unit itself.

    Diagnostic rather than a guarantee: it explains why a method resolved (or failed to
    resolve) an implicit reference. Only a reference is stored — the payload of a carried
    state or a derived summary belongs in the call trace, not duplicated into every triple.
    """

    kind: ContextKind = ContextKind.NONE
    doc_id: Optional[str] = Field(
        default=None,
        description="Document the context came from, when it is not the unit's own.",
    )
    char_start: Optional[int] = Field(default=None, ge=0)
    char_end: Optional[int] = Field(default=None, ge=0)
    n_chars: Optional[int] = Field(default=None, ge=0)
    digest: Optional[str] = Field(
        default=None,
        description=(
            "Short hash of the exact context string. Equal digests across calls mean an "
            "identical prompt prefix, which is what makes provider-side prompt caching "
            "possible; it also joins a stored triple to its call in the trace."
        ),
    )


def digest_of(text: str) -> str:
    """The `ContextRef.digest` of a context string."""
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]


# Typographic variants a model reproduces faithfully but not byte-identically. Without
# folding these, a correctly copied mention like «Don Tinto» fails to match a source that
# writes "Don Tinto", and the attribution guard reports a violation that did not happen.
_TYPOGRAPHY = str.maketrans({
    "«": '"', "»": '"', "“": '"', "”": '"', "„": '"',
    "‘": "'", "’": "'", "‚": "'", "′": "'", "″": '"',
    "–": "-", "—": "-", "−": "-", " ": " ",
})


def _flat(text: str) -> str:
    """Unicode-, whitespace-, case- and typography-normalized, for substring comparison."""
    text = unicodedata.normalize("NFC", text)
    return " ".join(text.translate(_TYPOGRAPHY).split()).casefold()


_QUOTE_CHARS = frozenset('"' + "'" + "«»“”‘’")
_LEADING_ARTICLES = ("el ", "la ", "los ", "las ", "lo ", "un ", "una ", "unos ",
                     "unas ", "al ", "del ")


def _strip_quotes(text: str) -> str:
    return "".join(c for c in text if c not in _QUOTE_CHARS)


def _drop_article(flat_text: str) -> str:
    for article in _LEADING_ARTICLES:
        if flat_text.startswith(article):
            return flat_text[len(article):]
    return flat_text


def _contains(needle: str, haystack: str) -> bool:
    """`needle` occurs in `haystack` as whole words: "Chile" is not in "chilena"."""
    return bool(needle) and re.search(rf"(?<!\w){re.escape(needle)}(?!\w)", haystack) is not None


def appears_in(surface: Optional[str], unit_text: str) -> bool:
    """Whether an explicit mention really occurs in the unit it is attributed to.

    `EntityMention.surface` is contractually the mention *as it appears*, so this must hold
    for every non-null surface. It is the deterministic guard on unit attribution: methods
    that answer about several units in one call have the model cite a unit index, and a
    mis-cited index almost always lands the mention in a unit that does not contain it.
    Tolerant of whitespace, case and typography only, and matched as whole words: a
    fragment of a longer word ("Chile" in "chilena") is not the mention.
    """
    if surface is None:
        return True
    if _contains(_flat(surface), _flat(unit_text)):
        return True
    # The mention is quoted in the source but returned bare, or carries an article the
    # source contracts away ("el giro" where the source writes "al giro"). Neither
    # difference can make a mention from a *different* sentence match, so folding them
    # removes false alarms without weakening the guard.
    bare_unit = _flat(_strip_quotes(unit_text))
    if _contains(_flat(_strip_quotes(surface)), bare_unit):
        return True
    return _contains(_drop_article(_flat(_strip_quotes(surface))), bare_unit)


# --------------------------------------------------------------------------------------
# Temporal normalization
#
# The model does violate the temporal contract in practice (observed: the literal strings
# "period" and "unknown" as values, and open-ended "1941/"). Normalize what is recoverable,
# record the rest.
# --------------------------------------------------------------------------------------

_DATE = r"\d{4}(?:-\d{2}(?:-\d{2})?)?"
_OPEN = r"\.\."
_CENTURY = r"[IVXLCDM]+"
# A range end is a date, a century ("siglos XIX y XX" is XIX/XX) or open.
_END = rf"(?:{_DATE}|{_CENTURY}|{_OPEN})"

TEMPORAL_PATTERNS = {
    TemporalKind.YEAR: re.compile(r"^\d{4}$"),
    TemporalKind.DATE: re.compile(rf"^{_DATE}$"),
    TemporalKind.CENTURY: re.compile(rf"^{_CENTURY}$", re.IGNORECASE),
    TemporalKind.PERIOD: re.compile(rf"^{_END}/{_END}$", re.IGNORECASE),
}

_KIND_NAMES = {k.value for k in TemporalKind}


def normalize_temporal(t: TemporalInfo) -> Tuple[TemporalInfo, List[str]]:
    """Return `(normalized, anomalies)`. Never raises; never silently discards a real value."""
    anomalies: List[str] = []
    kind = t.kind
    value = (t.value or "").strip()

    if kind in (TemporalKind.ATEMPORAL, TemporalKind.UNKNOWN):
        if value:
            anomalies.append(f"kind={kind.value} requires a null value; dropped {value!r}")
        return t.model_copy(update={"value": None}), anomalies

    if not value:
        anomalies.append(f"kind={kind.value} requires a value but it is null")
        return t.model_copy(update={"value": None}), anomalies

    if value.casefold() in _KIND_NAMES:
        anomalies.append(f"value {value!r} is a kind name, not a date; dropped")
        return t.model_copy(update={"value": None}), anomalies

    if kind is TemporalKind.PERIOD:
        # Open-ended ranges arrive as "1941/" or "/1941"; ISO 8601 spells the open end "..".
        if value.endswith("/"):
            value += ".."
        elif value.startswith("/"):
            value = ".." + value
        halves = value.split("/")
        if len(halves) == 2 and halves[0] == halves[1] and halves[0] != "..":
            anomalies.append(f"degenerate range {value!r}: both ends equal, not a period")

    normalized = t.model_copy(update={"value": value})
    pattern = TEMPORAL_PATTERNS.get(kind)
    if pattern is not None and not pattern.match(value):
        anomalies.append(f"value {value!r} does not match the {kind.value} format")
    elif temporal_interval(normalized) is None:
        # Well-formed but no real span: 1833-02-30, a range that ends before it starts, or
        # one open at both ends. Without this it would silently get no queryable interval.
        anomalies.append(f"value {value!r} does not denote a calendar interval")

    return normalized, anomalies


# How a century maps to years. "popular": siglo XIX = 1800-1899, which is how the corpus
# uses it ("a fines del siglo XIX" means the 1880s-90s). "strict": XIX = 1801-1900, the
# formal count. One constant, so the choice is made once and stated rather than implied.
CENTURY_CONVENTION = "popular"

_ROMAN_VALUES = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}
_ENDPOINT = re.compile(r"(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?")
_ROMAN = re.compile(r"[IVXLCDM]+", re.IGNORECASE)


class TemporalInterval(NamedTuple):
    """The calendar span a temporal value covers. A None end is open-ended."""

    start: Optional[date]
    end: Optional[date]
    precision: str  # day | month | year | century | range


def _roman(numeral: str) -> int:
    values = [_ROMAN_VALUES[c] for c in numeral.upper()]
    return sum(-v if i + 1 < len(values) and values[i + 1] > v else v
               for i, v in enumerate(values))


def _endpoint(token: str, side: str) -> Optional[date]:
    """One end of an interval: '1833', '1833-09', '1833-09-11', a century 'XIX', or '..'."""
    if token == "..":
        return None
    if _ROMAN.fullmatch(token):
        n = _roman(token)
        first = (n - 1) * 100 + (1 if CENTURY_CONVENTION == "strict" else 0)
        year = max(1, first if side == "start" else first + 99)
        return date(year, 1, 1) if side == "start" else date(year, 12, 31)
    m = _ENDPOINT.fullmatch(token)
    if not m:
        raise ValueError(token)
    year, month, day = int(m[1]), m[2] and int(m[2]), m[3] and int(m[3])
    if side == "start":
        return date(year, month or 1, day or 1)
    month = month or 12
    return date(year, month, day or calendar.monthrange(year, month)[1])


def _precision(value: str) -> str:
    if _ROMAN.fullmatch(value):
        return "century"
    return {10: "day", 7: "month"}.get(len(value), "year")


def temporal_interval(t: TemporalInfo) -> Optional[TemporalInterval]:
    """The interval a temporal value covers, or None when the fact has no placement.

    Deterministic. The model did the interpretation during extraction -- resolving "a los
    ocho años" into '1887/1888' -- and this only converts its normalized value into dates,
    so date queries compare intervals instead of parsing strings. The value's shape decides
    the parse, not `kind`, since the value is the more specific of the two when they
    disagree. Unknown and atemporal facts, and values that break the format (already
    recorded as anomalies at extraction time), have no interval.
    """
    if t.kind in (TemporalKind.ATEMPORAL, TemporalKind.UNKNOWN):
        return None
    value = (t.value or "").strip()
    if not value:
        return None
    try:
        if "/" in value:
            a, b = (part.strip() or ".." for part in value.split("/", 1))
            start, end, precision = _endpoint(a, "start"), _endpoint(b, "end"), "range"
        else:
            start, end = _endpoint(value, "start"), _endpoint(value, "end")
            precision = _precision(value)
    except ValueError:
        return None
    if start is None and end is None:
        return None
    if start is not None and end is not None and start > end:
        return None
    return TemporalInterval(start, end, precision)


# --------------------------------------------------------------------------------------
# Layer 3: stored
# --------------------------------------------------------------------------------------


class RawTriple(BaseModel):
    subject: EntityMention
    predicate_raw: str
    object: Optional[EntityMention] = None
    temporal: TemporalInfo
    confidence: float = Field(ge=0.0, le=1.0)
    notes: Optional[str] = None

    provenance: Provenance
    context: ContextRef = Field(default_factory=ContextRef)
    pass_index: int = Field(
        default=0,
        ge=0,
        description=(
            "Which pass produced this triple, for multi-pass methods and for gleaning "
            "rounds (re-asking the model what it missed). 0 is the first pass."
        ),
    )
    anomalies: List[str] = Field(
        default_factory=list,
        description=(
            "Contract violations detected when storing this triple. Data about the "
            "method's compliance, not an error: compare methods by these, do not drop them."
        ),
    )


def _literal_surface(slot: str, mention, provenance: "Provenance", anomalies: List[str]):
    """Enforce that a stored surface really is the source text, repairing it when it is not.

    A surface that does not occur in its unit is, by the contract, a mention recovered from
    context -- which the contract spells `null`. Models violate this by writing the full
    canonical name for an elided subject, and storing that verbatim would put a string into
    the graph as an `Entity.aliases` entry that never appeared in the source. So the value
    is repaired to null and the violation recorded, with the original text kept in the
    anomaly so nothing is lost.
    """
    if mention is None or mention.surface is None:
        return mention
    if appears_in(mention.surface, provenance.text):
        return mention
    anomalies.append(
        f"{slot} surface {mention.surface!r} does not occur in unit "
        f"{provenance.unit_index}; stored as null (mention recovered from context, or the "
        f"wrong unit was cited)"
    )
    return mention.model_copy(update={"surface": None})


def build_raw_triple(
    triple: LLMTriple,
    provenance: Provenance,
    context: Optional[ContextRef] = None,
    pass_index: int = 0,
) -> RawTriple:
    """Assemble a stored triple from a model answer plus deterministic provenance.

    The single entry point every extraction method goes through, so normalization and
    anomaly detection are identical across methods and a comparison between them measures
    the method rather than the bookkeeping.
    """
    temporal, anomalies = normalize_temporal(triple.temporal)

    subject = _literal_surface("subject", triple.subject, provenance, anomalies)
    obj = _literal_surface("object", triple.object, provenance, anomalies)

    if triple.object is not None:
        subj_name = " ".join(triple.subject.canonical_guess.split()).casefold()
        obj_name = " ".join(triple.object.canonical_guess.split()).casefold()
        if subj_name == obj_name:
            anomalies.append(f"subject and object are the same entity ({subj_name!r})")

    return RawTriple(
        subject=subject,
        predicate_raw=triple.predicate_raw.strip(),
        object=obj,
        temporal=temporal,
        confidence=triple.confidence,
        notes=triple.notes,
        provenance=provenance,
        context=context or ContextRef(),
        pass_index=pass_index,
        anomalies=anomalies,
    )


class UnitFailure(BaseModel):
    """A model call that returned nothing usable.

    Recorded, not raised, for the same reason as anomalies: one failed call used to take the
    whole document down with it, losing every call already paid for. The rest of the
    document is still extracted, and the units listed here can be re-run on their own.
    """

    units: List[int] = Field(description="Indices of the units the failed call covered.")
    pass_index: int = Field(default=0, ge=0)
    step: Optional[str] = Field(
        default=None,
        description="Document-graph runs only: inventory | statements | retry | gleaning.",
    )
    error: str = Field(
        description="length | content_filter | refusal | invalid_output | api_error; "
                    "document-graph runs also: miscopied (an answer whose copied text is "
                    "not in the source, asked again)."
    )
    detail: Optional[str] = Field(
        default=None,
        description="The error message, and whatever the model did return (a truncated "
                    "answer, a refusal), so the failure can be inspected without re-running.",
    )


class ExtractionRun(BaseModel):
    """How this document was extracted. The unit of comparison between methods."""

    method: str = Field(
        min_length=1,
        description="Method identifier, e.g. 'unit-context', 'two-pass', 'sequential-agent'.",
    )
    model: str
    started_at: str = Field(description="ISO 8601 UTC.")
    schema_version: int = SCHEMA_VERSION
    params: Dict[str, Any] = Field(
        default_factory=dict,
        description=(
            "Method-specific knobs recorded verbatim (chunk size, window chars, gleaning "
            "rounds, ...). Two runs of one method are only comparable if these match."
        ),
    )
    trace_id: Optional[str] = Field(
        default=None, description="Trace identifier for the call-level log of this run."
    )
    failures: List[UnitFailure] = Field(
        default_factory=list,
        description="Calls that returned nothing usable; their units have no triples.",
    )


class SourceMeta(BaseModel):
    doc_id: str = Field(min_length=1)
    article_id: Optional[str] = Field(
        default=None,
        description=(
            "The minisite this document belongs to; narrative and chronology share one. "
            "Set explicitly rather than derived from the filename."
        ),
    )
    part: Optional[str] = Field(
        default=None, description="Which part of the minisite, e.g. 'presentacion', 'cronologia'."
    )
    title: Optional[str] = None
    author: Optional[str] = None
    url: Optional[str] = Field(
        default=None,
        description="Canonical Memoria Chilena URL. Carried into the graph so an assertion "
                    "links back to its published source, and to honour CC BY-SA attribution.",
    )
    license: Optional[str] = None
    n_chars: int = Field(ge=0)
    text_sha1: Optional[str] = Field(
        default=None,
        description=(
            "Hash of the exact source text the offsets refer to. Lets a later reader prove "
            "the provenance spans still point at the text they were computed from."
        ),
    )


class DocumentExtraction(BaseModel):
    source: SourceMeta
    run: ExtractionRun
    triples: List[RawTriple]

    @property
    def anomaly_count(self) -> int:
        return sum(len(t.anomalies) for t in self.triples)


def verify_provenance(doc: DocumentExtraction, source_text: str) -> List[str]:
    """Check every triple's span against the original text. Returns the problems found.

    This is the project's central claim made testable: an empty list means every assertion
    in the document is anchored to the exact characters it came from.
    """
    problems: List[str] = []
    if doc.source.text_sha1 and doc.source.text_sha1 != hashlib.sha1(
        source_text.encode("utf-8")
    ).hexdigest():
        problems.append("source text does not match text_sha1: offsets refer to another revision")
    if doc.source.n_chars != len(source_text):
        problems.append(f"n_chars={doc.source.n_chars} but source text is {len(source_text)}")
    for i, t in enumerate(doc.triples):
        p = t.provenance
        if source_text[p.char_start:p.char_end] != p.text:
            problems.append(
                f"triple {i}: text[{p.char_start}:{p.char_end}] does not match the stored unit"
            )
    return problems
