"""Extraction method `document-graph`: an inventory of the document, then its statements.

The document is a whole minisite. Its narrative is split into sentences and its chronology
into entries, numbered consecutively, and the model works on it in two steps:

*Step 1, inventory.* One call reads the document and declares each of its entities once.

*Step 2, statements.* Each call gets the document and the inventory and answers for a range of
units, one result per unit. Ranges are needed, not an optimization: a long chronology would
not fit the output limit in one answer, and a model extracts less per unit of text from a
larger block. A range never crosses from the narrative into the chronology. The model may
declare an entity the inventory missed; it gets the next id and later calls are told about it.

Everything the model writes is checked against the text in Python (`docgraph.py`): what fails
is recorded on the entry or the statement, and a failed call or an invalid item is recorded on
the run. Nothing raises, and nothing already paid for is lost to a later failure.

An answer is validated item by item. Units left without an answer, because the model skipped
them, their result was invalid or their call failed, are asked again in smaller ranges
(`retries` rounds). `gleanings` adds passes that show what was found and ask only for what is
missing, as in `whole.py`.

The user message of every step-2 call of a document starts with the same text (topic,
document, inventory), so the provider's prompt cache serves it after the first call.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, NamedTuple, Optional, Tuple

from pydantic import BaseModel, ValidationError

from .calls import structured_call
from .docgraph import (
    ORIGIN_STATEMENTS,
    CallRecord,
    Coverage,
    DocumentGraph,
    EntityEntry,
    GraphRun,
    Inventory,
    InventoryAnswer,
    MinisiteSource,
    PartSource,
    StatementsAnswer,
    StoredStatement,
    UnitProvenance,
    UnitStatements,
    build_statement,
    compact,
)
from .prompts_v3 import (
    INVENTORY_SYSTEM,
    INVENTORY_USER,
    PROMPT_VERSION,
    STATEMENTS_PREFIX,
    STATEMENTS_SYSTEM,
    render_document,
    render_inventory,
    statements_user,
)
from .schema import UnitFailure, UnitKind, _flat, digest_of
from .segment import split_blocks, split_sentences
from .tracing import call_kwargs, document_trace, flush

METHOD = "document-graph"

NARRATIVE = "presentacion"
CHRONOLOGY = "cronologia"


class DocumentPart(NamedTuple):
    """One text of the minisite. A chronology is split into its entries, anything else into
    sentences."""

    part: str    # NARRATIVE or CHRONOLOGY
    doc_id: str  # stem of the input file
    text: str


def segment_document(parts: List[DocumentPart]) -> Tuple[List[UnitProvenance], List[PartSource]]:
    """The units of the document, numbered across its parts, and what each part contributes.
    Offsets stay those of the unit inside its own text."""
    units: List[UnitProvenance] = []
    sources: List[PartSource] = []
    for p in parts:
        blocks = p.part == CHRONOLOGY
        kind = UnitKind.BLOCK if blocks else UnitKind.SENTENCE
        spans = split_blocks(p.text) if blocks else split_sentences(p.text)
        first = len(units)
        units += [UnitProvenance(unit_index=first + s.index, unit_kind=kind, char_start=s.start,
                                 char_end=s.end, text=s.text, part=p.part) for s in spans]
        sources.append(PartSource(
            part=p.part, doc_id=p.doc_id, unit_kind=kind, first_unit=first, n_units=len(spans),
            n_chars=len(p.text), text_sha1=hashlib.sha1(p.text.encode("utf-8")).hexdigest(),
        ))
    return units, sources


def build_ranges(units: List[UnitProvenance], range_chars: int) -> List[List[UnitProvenance]]:
    """Group units, in order, into ranges of at most `range_chars` of source text. A unit is
    never split and a range never holds units of two parts."""
    ranges: List[List[UnitProvenance]] = []
    current: List[UnitProvenance] = []
    size = 0
    for u in units:
        if current and (u.part != current[-1].part or size + len(u.text) > range_chars):
            ranges.append(current)
            current, size = [], 0
        current.append(u)
        size += len(u.text)
    if current:
        ranges.append(current)
    return ranges


def _tokens(usage: Any) -> Dict[str, int]:
    details = getattr(usage, "prompt_tokens_details", None)
    return {
        "prompt_tokens": getattr(usage, "prompt_tokens", 0) or 0,
        "completion_tokens": getattr(usage, "completion_tokens", 0) or 0,
        "cached_tokens": getattr(details, "cached_tokens", 0) or 0,
    }


def _statement_key(st: StoredStatement) -> tuple:
    """What makes a gleaned statement a repeat of one the unit already has."""
    return (st.provenance.unit_index, _flat(st.predicate),
            frozenset((_flat(a.role), a.entity or _flat(a.literal or "")) for a in st.args))


def extract_document_graph(
    parts: List[DocumentPart],
    source: MinisiteSource,
    client,
    model: str,
    range_chars: int = 2000,
    gleanings: int = 0,
    retries: int = 1,
    progress: Optional[Callable[[CallRecord], None]] = None,
    traced: bool = False,
    session_id: Optional[str] = None,
) -> DocumentGraph:
    """Extract the document graph of one minisite.

    `source` describes the minisite; its `parts` are filled in here. `progress(call)` is
    called once per model call with its record, whose `error` is set when the call failed.
    """
    units, part_sources = segment_document(parts)
    source = source.model_copy(update={"parts": part_sources})
    by_index = {u.unit_index: u for u in units}
    document = render_document(units)
    topic = source.title or source.article_id or source.doc_id
    inventory = Inventory("\n\n".join(p.text for p in parts))
    statements: List[StoredStatement] = []
    answered: set = set()
    coverage = Coverage(n_units=len(units))
    repeats_dropped = 0

    params = {
        "prompt_version": PROMPT_VERSION,
        "n_units": len(units),
        "range_chars": range_chars,
        "gleanings": gleanings,
        "retries": retries,
        "topic": topic,
        "document_digest": digest_of(document),
    }
    run = GraphRun(
        method=METHOD, model=model,
        started_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        params=params,
    )

    def call(step: str, system: str, user: str, answer_type: type, asked: List[int],
             pass_index: int = 0) -> Tuple[Optional[BaseModel], CallRecord]:
        name = step if not asked else f"{step}-{asked[0]}-{asked[-1]}"
        answer, usage, failure = structured_call(
            client, model,
            [{"role": "system", "content": system}, {"role": "user", "content": user}],
            answer_type, units=asked, pass_index=pass_index,
            extra=call_kwargs(traced, name, doc_id=source.doc_id, step=step,
                              pass_index=pass_index, n_units=len(asked)),
        )
        record = CallRecord(step=step, pass_index=pass_index, units=asked, **_tokens(usage))
        if failure is not None:
            failure.step = step
            run.failures.append(failure)
            record.error = failure.error
        run.calls.append(record)
        return answer, record

    def validated(model_type: type, raw: Any, step: str, pass_index: int,
                  covered: List[int]) -> Optional[BaseModel]:
        """One item of an answer, or None with the failure recorded."""
        try:
            return model_type.model_validate(raw)
        except ValidationError as e:
            run.failures.append(UnitFailure(
                units=covered, pass_index=pass_index, step=step, error="invalid_output",
                detail=f"{e}\n{json.dumps(raw, ensure_ascii=False, default=str)[:2000]}",
            ))
            return None

    def take(answer: StatementsAnswer, asked: List[int], step: str, pass_index: int,
             record: CallRecord) -> None:
        """Store what one step-2 answer says about the units it was asked about."""
        nonlocal repeats_dropped
        declared = [e for e in (validated(EntityEntry, raw, step, pass_index, [])
                                for raw in answer.new_entities) if e is not None]
        stored_ids = inventory.add_new(declared)
        record.entities = len(declared)
        known = {_statement_key(s) for s in statements} if step == "gleaning" else set()
        seen: set = set()
        for raw in answer.units:
            cited = raw.get("unit") if isinstance(raw, dict) else None
            covered = [cited] if type(cited) is int and cited in asked else []
            result = validated(UnitStatements, raw, step, pass_index, covered)
            if result is None:
                continue
            if result.unit not in asked:
                coverage.unit_out_of_range += 1
                continue
            if result.unit in seen:
                coverage.unit_duplicated += 1
                continue
            seen.add(result.unit)
            if step != "gleaning":
                answered.add(result.unit)
                if result.has_statements != bool(result.statements):
                    coverage.flag_mismatch.append(result.unit)
            for st in result.statements:
                for arg in st.args:
                    if arg.entity and arg.entity.strip() in stored_ids:
                        arg.entity = stored_ids[arg.entity.strip()]
                stored = build_statement(st, by_index[result.unit], inventory, pass_index)
                if _statement_key(stored) in known:
                    repeats_dropped += 1
                    continue
                statements.append(stored)
                record.statements += 1

    with document_trace(
        name=f"{METHOD}:{source.doc_id}",
        traced=traced,
        input={"doc_id": source.doc_id, "n_units": len(units), "topic": topic,
               "parts": [p.model_dump(mode="json") for p in part_sources]},
        metadata={"method": METHOD, "model": model, **params},
        tags=[METHOD, model, PROMPT_VERSION],
        session_id=session_id,
    ) as trace:
        run.trace_id = trace.id

        # Step 1: the inventory.
        answer, record = call("inventory", INVENTORY_SYSTEM,
                              INVENTORY_USER.format(topic=topic, document=document),
                              InventoryAnswer, [])
        if answer is not None:
            for raw in answer.entities:
                entry = validated(EntityEntry, raw, "inventory", 0, [])
                if entry is not None:
                    inventory.add(entry)
            record.entities = len(inventory)
        if progress:
            progress(record)

        # Step 2: the statements. Without an inventory there is nothing to state them about.
        if answer is not None:
            prefix = STATEMENTS_PREFIX.format(
                topic=topic, document=document, inventory=render_inventory(inventory.entries))

            def ask(asked_units: List[UnitProvenance], step: str, pass_index: int = 0) -> None:
                asked = [u.unit_index for u in asked_units]
                added = [e for e in inventory.entries if e.origin == ORIGIN_STATEMENTS]
                found = ""
                if step == "gleaning":
                    names = {e.id: e.name for e in inventory.entries}
                    found = "\n".join(
                        f"[{s.provenance.unit_index}] {compact(s, names)}"
                        for s in statements if s.provenance.unit_index in asked) or "(nada)"
                user = statements_user(prefix, asked, found=found,
                                       added=render_inventory(added) if added else "")
                answer, record = call(step, STATEMENTS_SYSTEM, user, StatementsAnswer, asked,
                                      pass_index)
                if answer is not None:
                    take(answer, asked, step, pass_index, record)
                if progress:
                    progress(record)

            ranges = build_ranges(units, range_chars)
            run.params["n_ranges"] = len(ranges)
            for asked_units in ranges:
                ask(asked_units, "statements")
            for attempt in range(1, max(0, retries) + 1):
                missing = [u for u in units if u.unit_index not in answered]
                if not missing:
                    break
                # Smaller ranges each round: a truncated answer needs less to write, and a
                # skipped unit is harder to skip in a short list.
                for asked_units in build_ranges(missing, max(1, range_chars // 2 ** attempt)):
                    ask(asked_units, "retry")
            for pass_index in range(1, max(0, gleanings) + 1):
                for asked_units in ranges:
                    ask(asked_units, "gleaning", pass_index)

        statements.sort(key=lambda s: s.provenance.unit_index)  # stable: call order within a unit
        coverage.answered = len(answered)
        coverage.unit_missing = [u.unit_index for u in units if u.unit_index not in answered]
        doc = DocumentGraph(source=source, run=run, units=units,
                            inventory=inventory.close(statements), statements=statements,
                            coverage=coverage)
        run.params["gleaning_repeats_dropped"] = repeats_dropped
        trace.update(output={
            "n_entities": len(doc.inventory),
            "n_statements": len(doc.statements),
            "n_anomalies": doc.anomaly_count,
            "units_answered": coverage.answered,
            "units_missing": len(coverage.unit_missing),
            "unit_duplicated": coverage.unit_duplicated,
            "unit_out_of_range": coverage.unit_out_of_range,
            "n_failures": len(run.failures),
            "gleaned": sum(1 for s in doc.statements if s.pass_index > 0),
        })

    flush(traced)
    return doc
