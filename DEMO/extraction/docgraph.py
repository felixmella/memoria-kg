"""The document-graph output contract (schema version 3).

Where the triple contract (`schema.py`, version 2) asks for subject, predicate, object, this
one asks for a *document graph*: an inventory that declares every entity of the document once,
and statements with any number of arguments. An argument has a role and a value; the value is
an inventory entity or a literal copied from the text. Three roles are reserved (`sujeto`,
`objeto`, `atributo`); any other role is the marker, the preposition or particle the text
introduces the argument with. The predicate is kept as written and also normalized to an
infinitive in the active voice.

The same three layers as version 2:

1. *LLM output* (`EntityEntry`, `Argument`, `Statement`, `UnitStatements`, and the answers of
   the two steps). Flat on purpose: a statement never contains another, and an argument has two
   optional fields instead of a discriminated union, because cheaper models follow complex
   structures worse.

2. *Deterministic provenance* (`UnitProvenance`), attached in Python. A document is a minisite:
   the units of its narrative and of its chronology are numbered consecutively, and each keeps
   its part and its offsets inside its own text.

3. *Stored* (`InventoryEntry`, `StoredStatement`, `DocumentGraph`): what the loader will read.

The mechanical checks compare what the model wrote against the text. What fails one is recorded
as an anomaly of the entry or the statement, written `<name>: <detail>` so anomalies can be
counted by name; nothing is dropped or corrected. `Inventory.add` and `build_statement` are the
only ways an entry or a statement gets stored, so every run is checked alike.
"""

from __future__ import annotations

import hashlib
import re
from typing import Any, ClassVar, Dict, Iterable, List, Mapping, Optional, Tuple

from pydantic import BaseModel, Field

from .schema import (
    EntityType,
    ExtractionRun,
    Provenance,
    TemporalInfo,
    UnitKind,
    _contains,
    _flat,
    appears_in,
    normalize_temporal,
)

SCHEMA_VERSION = 3

# Roles decided on the active-voice reading of the fact. Spanish, like the markers they share
# a field with, which are words copied from the text.
RESERVED_ROLES = ("sujeto", "objeto", "atributo")


# --------------------------------------------------------------------------------------
# Layer 1: LLM output
# --------------------------------------------------------------------------------------


class EntityEntry(BaseModel):
    """One entity of the document, declared once."""

    id: str = Field(description="Local to the document: e1, e2, ...")
    name: str = Field(description="The fullest form of the name written in the document.")
    type: EntityType
    forms: List[str] = Field(
        description="Every expression the document names the entity with, copied as written."
    )
    known_as: Optional[str] = Field(
        default=None,
        description="The full name the entity is known by outside the text, when the document "
                    "writes only a part of it, a pseudonym or an epithet. A hint for "
                    "alignment, like the description; null otherwise.",
    )
    description: Optional[str] = Field(
        default=None,
        description="What identifies the entity. A hint for alignment, not asserted knowledge.",
    )
    time: Optional[TemporalInfo] = Field(
        default=None, description="Only for named events and periods: their date or interval."
    )


class Argument(BaseModel):
    """A participant of a statement. Exactly one of `entity` and `literal` has a value, which
    is checked in Python (`argument_shape`), not by the schema."""

    role: str = Field(description="sujeto, objeto, atributo, or the marker copied from the unit.")
    entity: Optional[str] = Field(default=None, description="Id of an inventory entity.")
    literal: Optional[str] = Field(default=None, description="A fragment copied from the unit.")


class Statement(BaseModel):
    """What one unit says about one fact."""

    predicate_text: Optional[str] = Field(
        description="The verbal expression as written in the unit; null when it has no verb."
    )
    predicate: str = Field(
        description="Normalized predicate: infinitive, active voice, lowercase, no marker."
    )
    args: List[Argument]
    time: TemporalInfo
    confidence: float = Field(ge=0.0, le=1.0)
    notes: Optional[str] = Field(default=None, description="What was resolved from context.")


class UnitStatements(BaseModel):
    """The model's answer about one unit, citing the number we showed it."""

    unit: int = Field(ge=0)
    has_statements: bool
    statements: List[Statement]


class InventoryResponse(BaseModel):
    """Answer of step 1, as the model is asked to write it."""

    entities: List[EntityEntry]


class StatementsResponse(BaseModel):
    """Answer of step 2, as the model is asked to write it.

    `units` comes first because the answer is written in order: the model meets a missing
    entity while writing a statement, cites it with a provisional id and declares it afterwards.
    """

    units: List[UnitStatements]
    new_entities: List[EntityEntry] = Field(
        description="Entities the inventory missed, with provisional ids (n1, n2, ...)."
    )


class TripleValue(BaseModel):
    """One end of a triple. Exactly one of the two has a value, checked as for an argument."""

    entity: Optional[str] = Field(default=None, description="Id of an inventory entity.")
    literal: Optional[str] = Field(default=None, description="A fragment copied from the unit.")


class Triple(BaseModel):
    """What one unit says about one pair of participants of a fact: the triple method's answer
    (`--method document-triples`). Stored as a `Statement` with roles `sujeto` and `objeto`
    only (`triple_statement`), so both methods are loaded and measured alike."""

    predicate_text: Optional[str] = Field(
        description="The verbal expression as written in the unit; null when it has no verb."
    )
    predicate: str = Field(
        description="Normalized predicate: infinitive, lowercase, with the preposition that "
                    "introduces the object."
    )
    sujeto: TripleValue
    objeto: Optional[TripleValue] = Field(default=None, description="Null for one participant.")
    time: TemporalInfo
    confidence: float = Field(ge=0.0, le=1.0)
    notes: Optional[str] = Field(default=None, description="What was resolved from context.")


class UnitTriples(BaseModel):
    unit: int = Field(ge=0)
    has_statements: bool
    statements: List[Triple]


class TriplesResponse(BaseModel):
    """Answer of step 2 of the triple method. `units` first, as in `StatementsResponse`."""

    units: List[UnitTriples]
    new_entities: List[EntityEntry] = Field(
        description="Entities the inventory missed, with provisional ids (n1, n2, ...)."
    )


def triple_statement(t: Triple) -> Statement:
    """A triple as the statement the document graph stores: its ends become the arguments
    `sujeto` and `objeto`, an empty end none."""
    args = [Argument(role=role, entity=v.entity, literal=v.literal)
            for role, v in (("sujeto", t.sujeto), ("objeto", t.objeto))
            if v is not None and ((v.entity or "").strip() or (v.literal or "").strip())]
    return Statement(predicate_text=t.predicate_text, predicate=t.predicate, args=args,
                     time=t.time, confidence=t.confidence, notes=t.notes)


class _ItemwiseAnswer(BaseModel):
    """An answer whose items are validated one by one after the call.

    Parsed with the strict class, one invalid field would invalidate the whole answer and lose
    every unit of the call. These classes accept any item, so each unit and entry is validated
    on its own and only the failing one is lost. The model is still constrained by the strict
    schema: that is what `model_json_schema` returns, and what the client sends.
    """

    strict: ClassVar[type] = BaseModel

    @classmethod
    def model_json_schema(cls, *args: Any, **kwargs: Any) -> Dict[str, Any]:
        return cls.strict.model_json_schema(*args, **kwargs)


class InventoryAnswer(_ItemwiseAnswer):
    strict: ClassVar[type] = InventoryResponse

    entities: List[Any]


class StatementsAnswer(_ItemwiseAnswer):
    strict: ClassVar[type] = StatementsResponse

    units: List[Any]
    new_entities: List[Any] = Field(default_factory=list)


class TriplesAnswer(_ItemwiseAnswer):
    strict: ClassVar[type] = TriplesResponse

    units: List[Any]
    new_entities: List[Any] = Field(default_factory=list)


# --------------------------------------------------------------------------------------
# Layer 2: deterministic provenance
# --------------------------------------------------------------------------------------


class UnitProvenance(Provenance):
    """A unit of the document. `unit_index` counts across the parts of the minisite; the
    offsets are inside the unit's own part:

        part_text[char_start:char_end] == text
    """

    part: str = Field(description="Which text of the minisite: 'presentacion', 'cronologia'.")


# --------------------------------------------------------------------------------------
# Layer 3: stored
# --------------------------------------------------------------------------------------

ORIGIN_INVENTORY = "inventory"
ORIGIN_STATEMENTS = "statements"


class InventoryEntry(EntityEntry):
    origin: str = Field(
        default=ORIGIN_INVENTORY,
        description="'inventory' for step 1; 'statements' when step 2 declared it as missing.",
    )
    contains: List[str] = Field(
        default_factory=list,
        description="Ids of the entries whose name this name contains. An indicator, not an "
                    "anomaly: legitimate compounds do it too.",
    )
    anomalies: List[str] = Field(default_factory=list)


class StoredStatement(Statement):
    provenance: UnitProvenance
    pass_index: int = Field(
        default=0, ge=0, description="0 for the first answer about the unit; n for gleaning pass n."
    )
    literal_entities: List[str] = Field(
        default_factory=list,
        description="Ids of the inventory entities named inside a literal of this statement. "
                    "An indicator, not an anomaly: a clause given as content names entities "
                    "rightly, but any other literal that does should have been split.",
    )
    anomalies: List[str] = Field(default_factory=list)


class PartSource(BaseModel):
    """One text of the minisite, and the units it contributes."""

    part: str
    doc_id: str = Field(description="Stem of the input file.")
    unit_kind: UnitKind
    first_unit: int = Field(ge=0)
    n_units: int = Field(ge=0)
    n_chars: int = Field(ge=0)
    text_sha1: str


class MinisiteSource(BaseModel):
    doc_id: str = Field(min_length=1)
    article_id: Optional[str] = None
    title: Optional[str] = None
    author: Optional[str] = None
    url: Optional[str] = None
    license: Optional[str] = None
    parts: List[PartSource] = Field(default_factory=list)


class CallRecord(BaseModel):
    """One model call of the run, for the cost per step."""

    step: str = Field(description="inventory | statements | retry | gleaning")
    pass_index: int = 0
    units: List[int] = Field(default_factory=list, description="Units the call was asked about.")
    prompt_tokens: int = 0
    cached_tokens: int = 0
    completion_tokens: int = 0
    cost: Optional[float] = Field(
        default=None, description="USD, as the endpoint reports it for the call, if it does.")
    entities: int = Field(default=0, description="Entries this call added to the inventory.")
    statements: int = Field(default=0, description="Statements kept from this call.")
    error: Optional[str] = None


class GraphRun(ExtractionRun):
    schema_version: int = SCHEMA_VERSION
    calls: List[CallRecord] = Field(default_factory=list)


class Coverage(BaseModel):
    """Whether every unit got its answer."""

    n_units: int = 0
    answered: int = 0
    unit_missing: List[int] = Field(
        default_factory=list, description="Units still without an answer after the retries."
    )
    unit_duplicated: int = Field(
        default=0, description="Second answers about a unit in one call; the first is kept."
    )
    unit_out_of_range: int = Field(
        default=0, description="Answers about a unit the call was not asked about; not kept."
    )
    flag_mismatch: List[int] = Field(
        default_factory=list,
        description="Units whose has_statements disagrees with their list of statements.",
    )
    corrected: List[int] = Field(
        default_factory=list,
        description="Units whose statements are those of a retry that replaced a first answer "
                    "with an entity left inside a literal (`entity_in_literal`), so that their "
                    "faithfulness can be measured apart.",
    )


class DocumentGraph(BaseModel):
    source: MinisiteSource
    run: GraphRun
    units: List[UnitProvenance]
    inventory: List[InventoryEntry]
    statements: List[StoredStatement]
    coverage: Coverage = Field(default_factory=Coverage)

    @property
    def names(self) -> Dict[str, str]:
        return {e.id: e.name for e in self.inventory}

    @property
    def anomaly_count(self) -> int:
        return (sum(len(e.anomalies) for e in self.inventory)
                + sum(len(s.anomalies) for s in self.statements))


# --------------------------------------------------------------------------------------
# Compact notation
# --------------------------------------------------------------------------------------


def compact(st: Statement, names: Mapping[str, str], group: bool = False,
            with_time: bool = True) -> str:
    """A statement on one line, for logs, judge prompts, review sheets and tests:

        nombrar {sujeto: Arturo Alessandri Palma, objeto: Pedro Aguirre Cerda}, 1924
        titularse {sujeto: Pedro Aguirre Cerda, como: "profesor de castellano"}, 1900

    Literals are quoted; everything else is an entity, written with its inventory name (`names`
    maps ids to names). With `group`, values that share a role and a kind are bracketed.
    """
    def value(arg: Argument) -> str:
        if arg.entity:
            return names.get(arg.entity, f"?{arg.entity}")
        return f'"{arg.literal}"' if arg.literal else "?"

    if group:
        grouped: Dict[Tuple[str, bool], List[str]] = {}
        for arg in st.args:
            grouped.setdefault((arg.role, bool(arg.entity)), []).append(value(arg))
        body = ", ".join(
            f"{role}: {values[0]}" if len(values) == 1 else f"{role}: [{', '.join(values)}]"
            for (role, _), values in grouped.items()
        )
    else:
        body = ", ".join(f"{arg.role}: {value(arg)}" for arg in st.args)
    text = f"{st.predicate} {{{body}}}"
    if with_time and st.time.value:
        text += f", {st.time.value}"
    return text


# --------------------------------------------------------------------------------------
# Mechanical checks
# --------------------------------------------------------------------------------------

# A normalized predicate must not end in one of these: a preposition there is a marker that
# belongs to an argument.
MARKER_WORDS = frozenset(
    "a al ante bajo como con contra de del desde durante en entre hacia hasta mediante para "
    "por según sin sobre tras".split()
)

# The text writes "al" and "del" where the marker is "a" and "de".
_CONTRACTED = {"a": ("a", "al"), "de": ("de", "del")}

# First word of a normalized predicate (after "no", if the fact is negated): an infinitive,
# with the "se" of a pronominal verb.
_INFINITIVE = re.compile(r"[a-záéíóúüñ]*(?:ar|er|ir|ír)(?:se)?")


def marker_in_unit(marker: str, unit_text: str) -> bool:
    """Whether the unit writes the marker, as whole words. Checked per unit and not per
    position, because coordination can elide a marker ("embajador en Francia y Portugal")."""
    words = _flat(marker).split()
    if not words:
        return False
    unit = _flat(unit_text)
    return any(_contains(" ".join(words[:-1] + [last]), unit)
               for last in _CONTRACTED.get(words[-1], (words[-1],)))


def check_statement(st: Statement, unit_text: str,
                    entries: Mapping[str, EntityEntry], triple: bool = False) -> List[str]:
    """The anomalies of one statement against the unit it cites and the inventory.

    With `triple`, the statement is a triple of the triple method: its predicate carries the
    preposition that introduces its object, which must then be written in the unit, and its
    only roles are `sujeto` and `objeto` (`triple_shape`)."""
    anomalies: List[str] = []
    cited: List[EntityEntry] = []
    by_role: Dict[str, set] = {}
    anchored = False

    for arg in st.args:
        role = arg.role.strip()
        has_entity = bool(arg.entity and arg.entity.strip())
        has_literal = bool(arg.literal and arg.literal.strip())
        if has_entity == has_literal:
            shape = "both an entity and a literal" if has_entity else "no entity and no literal"
            anomalies.append(f"argument_shape: {role!r} has {shape}")
        if not role:
            anomalies.append("argument_shape: an argument has no role")
        else:
            if role != " ".join(role.split()).lower() or role.split()[-1] in ("al", "del"):
                anomalies.append(f"marker_not_normalized: {arg.role!r}")
            if _flat(role) not in RESERVED_ROLES and not marker_in_unit(role, unit_text):
                anomalies.append(f"marker_not_in_unit: {role!r}")
        if has_entity:
            entity_id = arg.entity.strip()
            if entity_id in entries:
                cited.append(entries[entity_id])
                by_role.setdefault(_flat(role), set()).add(entity_id)
            else:
                anomalies.append(f"unknown_entity_id: {entity_id!r}")
        if has_literal:
            if appears_in(arg.literal, unit_text):
                anchored = True
            else:
                anomalies.append(f"literal_not_in_unit: {arg.literal!r}")

    if not cited:
        anomalies.append("no_entity_argument: the statement connects to nothing in the graph")
    for entity_id in sorted(by_role.get("sujeto", set()) & by_role.get("objeto", set())):
        anomalies.append(f"same_entity_twice: {entity_id} is both sujeto and objeto")

    if st.predicate_text and st.predicate_text.strip():
        if appears_in(st.predicate_text, unit_text):
            anchored = True
        else:
            anomalies.append(f"predicate_text_not_in_unit: {st.predicate_text!r}")
    words = _flat(st.predicate).split()
    verb = words[1:2] if words[:1] == ["no"] else words[:1]  # a negated fact keeps its "no"
    if not verb or not _INFINITIVE.fullmatch(verb[0]):
        anomalies.append(f"predicate_not_infinitive: {st.predicate!r}")
    if triple:
        if words and words[-1] in MARKER_WORDS and not marker_in_unit(words[-1], unit_text):
            anomalies.append(f"marker_not_in_unit: {words[-1]!r}")
        roles = [_flat(a.role) for a in st.args]
        if len(roles) > 2 or any(r not in ("sujeto", "objeto") for r in roles)                 or len(set(roles)) < len(roles):
            anomalies.append(f"triple_shape: roles {roles}")
    elif words and words[-1] in MARKER_WORDS:
        anomalies.append(f"predicate_ends_with_marker: {st.predicate!r}")

    if not anchored and not any(appears_in(form, unit_text)
                                for entry in cited for form in [entry.name, *entry.forms]):
        anomalies.append("no_anchor_in_unit: the unit has no form of the cited entities, "
                         "nor the predicate, nor a literal")
    return anomalies


def entities_in_literals(st: Statement, entries: Mapping[str, EntityEntry]) -> List[str]:
    """Ids of the entries whose name or a form is written inside a literal of the statement."""
    literals = [a.literal for a in st.args if a.literal and a.literal.strip()]
    return [e.id for e in entries.values()
            if any(appears_in(form, literal) for literal in literals
                   for form in [e.name, *e.forms])]


def build_statement(st: Statement, provenance: UnitProvenance,
                    entries: Mapping[str, EntityEntry], pass_index: int = 0,
                    triple: bool = False) -> StoredStatement:
    """Assemble a stored statement from a model answer plus its unit.

    The single entry point, as `build_raw_triple` is for triples: time is normalized, every
    check is applied, and the statement is kept whatever they find.
    """
    time, time_anomalies = normalize_temporal(st.time)
    anomalies = check_statement(st, provenance.text, entries, triple=triple)
    anomalies += [f"time: {a}" for a in time_anomalies]
    return StoredStatement(
        predicate_text=(st.predicate_text or "").strip() or None,
        predicate=st.predicate.strip(),
        args=st.args,
        time=time,
        confidence=st.confidence,
        notes=st.notes,
        provenance=provenance,
        pass_index=pass_index,
        literal_entities=entities_in_literals(st, entries),
        anomalies=anomalies,
    )


class Inventory(Mapping[str, InventoryEntry]):
    """The entries of one document, checked against its text as they are added.

    Ids are unique once stored. An entry keeps the id the model gave it unless that id is taken,
    and an entity declared by step 2 always gets the next free one; the checks then run on what
    is stored, so the inventory shown to step 2 is the one the statements are checked against.
    """

    def __init__(self, document_text: str) -> None:
        self._text = document_text
        self._entries: Dict[str, InventoryEntry] = {}

    def __getitem__(self, entity_id: str) -> InventoryEntry:
        return self._entries[entity_id]

    def __iter__(self):
        return iter(self._entries)

    def __len__(self) -> int:
        return len(self._entries)

    @property
    def entries(self) -> List[InventoryEntry]:
        return list(self._entries.values())

    def _next_id(self) -> str:
        n = len(self._entries) + 1
        while f"e{n}" in self._entries:
            n += 1
        return f"e{n}"

    def _store(self, entry: EntityEntry, entity_id: str, origin: str,
               anomalies: List[str]) -> InventoryEntry:
        name = entry.name.strip()
        forms = [f.strip() for f in entry.forms]
        in_document = [appears_in(f, self._text) for f in forms]
        anomalies += [f"form_not_in_document: {f!r}" for f, ok in zip(forms, in_document) if not ok]
        named = appears_in(name, self._text)
        if not named:
            anomalies.append(f"name_not_in_document: {name!r}")
        if not named and not any(in_document):
            anomalies.append("entity_not_in_document: no form of the entry is written in it")
        twin = self.twin(entry)
        if twin is not None:
            anomalies.append(f"duplicate_entity: same name and type as {twin.id}")
        time = entry.time
        if time is not None:
            time, time_anomalies = normalize_temporal(time)
            anomalies += [f"time: {a}" for a in time_anomalies]
        known_as = (entry.known_as or "").strip() or None
        stored = InventoryEntry(
            id=entity_id, name=name, type=entry.type, forms=forms,
            known_as=None if known_as is not None and _flat(known_as) == _flat(name) else known_as,
            description=entry.description, time=time, origin=origin, anomalies=anomalies,
        )
        self._entries[entity_id] = stored
        return stored

    def writes(self, expression: str) -> bool:
        """Whether the document writes the expression, as the checks compare text."""
        return appears_in(expression.strip(), self._text)

    def twin(self, entry: EntityEntry) -> Optional[InventoryEntry]:
        """The stored entry with the same normalized name and type, if any."""
        return next((e for e in self._entries.values()
                     if _flat(e.name) == _flat(entry.name) and e.type == entry.type), None)

    def add_forms(self, stored: InventoryEntry, forms: Iterable[str]) -> None:
        """Add to a stored entry the forms it does not have yet, checked like its own."""
        for form in (f.strip() for f in forms):
            if _flat(form) not in {_flat(f) for f in stored.forms}:
                stored.forms.append(form)
                if not appears_in(form, self._text):
                    stored.anomalies.append(f"form_not_in_document: {form!r}")

    def add(self, entry: EntityEntry) -> InventoryEntry:
        """Store an entry of step 1."""
        given = entry.id.strip()
        if given and given not in self._entries:
            return self._store(entry, given, ORIGIN_INVENTORY, [])
        entity_id = self._next_id()
        return self._store(entry, entity_id, ORIGIN_INVENTORY, [
            f"duplicate_id: declared as {given!r}, which is taken or empty; stored as {entity_id}"
        ])

    def add_new(self, entries: Iterable[EntityEntry]) -> Dict[str, str]:
        """Store the entities one step-2 call declared as missing.

        Returns the stored id of each provisional id, to rewrite that call's arguments with. A
        provisional id that is already an inventory id keeps meaning the inventory entry.
        """
        stored_ids: Dict[str, str] = {}
        for entry in entries:
            given = entry.id.strip()
            entity_id = self._next_id()
            if given and given not in self._entries and given not in stored_ids:
                stored_ids[given] = entity_id
                self._store(entry, entity_id, ORIGIN_STATEMENTS, [])
            else:
                self._store(entry, entity_id, ORIGIN_STATEMENTS, [
                    f"duplicate_id: declared as {given!r}, which is taken or empty; "
                    f"stored as {entity_id}"
                ])
        return stored_ids

    def close(self, statements: Iterable[Statement]) -> List[InventoryEntry]:
        """Finish the inventory once every statement is in: mark the entries no statement
        cites, and record which names contain another entry's name."""
        used = {a.entity for s in statements for a in s.args if a.entity}
        flat = {e.id: _flat(e.name) for e in self._entries.values()}
        for entry in self._entries.values():
            if entry.id not in used and not any(
                    a.startswith("entity_unused") for a in entry.anomalies):
                entry.anomalies.append("entity_unused: no statement cites it")
            entry.contains = [other for other, name in flat.items()
                              if name != flat[entry.id] and _contains(name, flat[entry.id])]
        return self.entries


def verify_graph_provenance(doc: DocumentGraph, texts: Mapping[str, str]) -> List[str]:
    """Check every unit and statement of a document graph against the original texts, given
    by part. An empty list means each statement is anchored to the characters it came from."""
    problems: List[str] = []
    for part in doc.source.parts:
        text = texts.get(part.part)
        if text is None:
            problems.append(f"no text given for part {part.part!r}")
        elif part.text_sha1 != hashlib.sha1(text.encode("utf-8")).hexdigest():
            problems.append(f"{part.part}: text does not match text_sha1")
    units = {u.unit_index: u for u in doc.units}
    for u in doc.units:
        if texts.get(u.part, "")[u.char_start:u.char_end] != u.text:
            problems.append(f"unit {u.unit_index}: {u.part}[{u.char_start}:{u.char_end}] does "
                            f"not match the stored text")
    for i, st in enumerate(doc.statements):
        if units.get(st.provenance.unit_index) != st.provenance:
            problems.append(f"statement {i}: its provenance is not unit "
                            f"{st.provenance.unit_index} of the document")
    return problems
