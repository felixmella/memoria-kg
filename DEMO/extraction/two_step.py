"""Extraction method `document-graph`: an inventory of the document, then its statements.

The document is a whole minisite. Its narrative is split into sentences and its chronology
into entries, numbered consecutively, and the model works on it in two steps:

*Step 1, inventory.* The model reads the document and declares each of its entities once. A
long document is inventoried by stretches, because its inventory does not fit one answer: each
call gets the whole document and what the earlier calls declared, and adds the entities of
its stretch.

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

*Entities left inside literals.* A statement whose participants are all literals connects to
nothing and is not loaded. When one of those literals names an inventory entity, the fact was
there to be stated (finalizar {sujeto: "las obras de reconstrucción del Fuerte Bulnes"}):
3,751 statements of corpus-v3-01 were lost that way. While a retry is left, such a unit is
asked again with those statements shown; the retry replaces the first answer only if it has
fewer of them and no fewer statements that connect to an entity (`entity_in_literal`).

*Miscopied answers.* The model served by DeepInfra sometimes derails inside an answer and
misspells what it copies from then on ("Unibersidad de Florencia", "Pabro Neruda"), whatever
the sampling parameters. The copy checks see it, so such an answer is treated as a failed one
while a retry is left: an inventory call where many names are not written in the document, and
a unit whose statements copy a predicate or a literal the unit does not contain, are recorded
as failures with error `miscopied` and asked again. For a unit the last attempt is kept
whatever it copies, with its anomalies, so a unit is never lost to this. For the inventory the
attempt with the most names written in the document is kept (ties to the later one), since a
retry can come back nearly empty; `run.params["inventory_kept_earlier"]` counts the stretches
where that was an earlier, miscopied answer.

The user message of every step-2 call of a document starts with the same text (topic,
document, inventory), so the provider's prompt cache serves it after the first call.

*The triple method* (`document-triples`, `triples=True`) is this method with step 2 asking
for triples (`prompts_triples.py`) and step 1 taken from a paired document-graph run
(`inventory_from`): its step-1 entries, checked again against the same text. The two graphs
then differ only in what step 2 may write. A triple is stored as a statement with roles
`sujeto` and `objeto`, and everything after the answer -- the checks, the retries, the
corrections, gleaning -- is the same code.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, NamedTuple, Optional, Tuple

from pydantic import BaseModel, ValidationError

from .calls import structured_call
from .docgraph import (
    ORIGIN_INVENTORY,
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
    TriplesAnswer,
    UnitProvenance,
    UnitStatements,
    UnitTriples,
    build_statement,
    compact,
    entities_in_literals,
    triple_statement,
)
from .prompts_v3 import (
    INVENTORY_PREFIX,
    INVENTORY_SYSTEM,
    PROMPT_VERSION,
    STATEMENTS_PREFIX,
    STATEMENTS_SYSTEM,
    inventory_user,
    render_document,
    render_inventory,
    statements_user,
)
from .schema import UnitFailure, UnitKind, _flat, digest_of
from .segment import split_blocks, split_sentences
from .tracing import call_kwargs, document_trace, flush

METHOD = "document-graph"
TRIPLES_METHOD = "document-triples"

# An inventory call is taken as miscopied when this many of its names, and this share of them,
# are not written in the document.
MISCOPY_MIN = 3
MISCOPY_SHARE = 0.10
# The statement anomalies that mean a copied fragment is not in its unit, or that the answer
# derailed into something that is not a predicate (JSON debris such as ":null", a noun).
COPY_ANOMALIES = ("literal_not_in_unit", "predicate_text_not_in_unit", "predicate_not_infinitive")
# A first inventory stretch with fewer entries than this per 1,000 characters is taken as a
# degenerate answer while a retry is left: three thematic minisites of corpus-v3-01 got one
# entity in some 60 tokens (the median is 7.5 per 1,000 characters).
THIN_PER_1000 = 1.0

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


def build_ranges(units: List[UnitProvenance], range_chars: int,
                 within_parts: bool = True) -> List[List[UnitProvenance]]:
    """Group units, in order, into ranges of at most `range_chars` of source text. A unit is
    never split, and with `within_parts` a range never holds units of two parts."""
    ranges: List[List[UnitProvenance]] = []
    current: List[UnitProvenance] = []
    size = 0
    for u in units:
        crosses = within_parts and current and u.part != current[-1].part
        if current and (crosses or size + len(u.text) > range_chars):
            ranges.append(current)
            current, size = [], 0
        current.append(u)
        size += len(u.text)
    if current:
        ranges.append(current)
    return ranges


def _tokens(usage: Any) -> Dict[str, Any]:
    details = getattr(usage, "prompt_tokens_details", None)
    return {
        "prompt_tokens": getattr(usage, "prompt_tokens", 0) or 0,
        "completion_tokens": getattr(usage, "completion_tokens", 0) or 0,
        "cached_tokens": getattr(details, "cached_tokens", 0) or 0,
        "cost": getattr(usage, "estimated_cost", None),  # DeepInfra reports it per call
    }


def lost_to_literals(built: List[StoredStatement]) -> List[StoredStatement]:
    """The statements that connect to no entity although a literal of theirs names one."""
    return [s for s in built if s.literal_entities
            and any(a.startswith("no_entity_argument") for a in s.anomalies)]


def better_than(retry: List[StoredStatement], first: List[StoredStatement]) -> bool:
    """Whether a unit's retry replaces its first answer: fewer statements lost to literals,
    and no fewer that connect to an entity."""
    def connected(built):
        return sum(1 for s in built
                   if not any(a.startswith("no_entity_argument") for a in s.anomalies))
    return (len(lost_to_literals(retry)) < len(lost_to_literals(first))
            and connected(retry) >= connected(first))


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
    inventory_chars: int = 8000,
    gleanings: int = 0,
    retries: int = 1,
    progress: Optional[Callable[[CallRecord], None]] = None,
    traced: bool = False,
    session_id: Optional[str] = None,
    triples: bool = False,
    inventory_from: Optional[DocumentGraph] = None,
) -> DocumentGraph:
    """Extract the document graph of one minisite.

    `source` describes the minisite; its `parts` are filled in here. `progress(call)` is
    called once per model call with its record, whose `error` is set when the call failed.

    With `triples`, step 2 asks for triples (the triple method). With `inventory_from`, a
    document graph of the same texts, step 1 is not run: its step-1 entries are the
    inventory. A different text raises `ValueError`.
    """
    from .prompts_triples import PROMPT_VERSION as TRIPLES_VERSION, TRIPLES_SYSTEM

    units, part_sources = segment_document(parts)
    if inventory_from is not None:
        paired = {p.part: p.text_sha1 for p in inventory_from.source.parts}
        if paired != {p.part: p.text_sha1 for p in part_sources}:
            raise ValueError(f"{source.doc_id}: the paired run read other texts")
    method = TRIPLES_METHOD if triples else METHOD
    step2_system = TRIPLES_SYSTEM if triples else STATEMENTS_SYSTEM
    step2_answer = TriplesAnswer if triples else StatementsAnswer
    source = source.model_copy(update={"parts": part_sources})
    by_index = {u.unit_index: u for u in units}
    document = render_document(units)
    topic = source.title or source.article_id or source.doc_id
    inventory = Inventory("\n\n".join(p.text for p in parts))
    statements: List[StoredStatement] = []
    answered: set = set()
    # Units whose answer left an entity inside the literal of an unloadable statement, with
    # that answer, waiting for the retry (`entity_in_literal`).
    pending: Dict[int, Tuple[List[StoredStatement], bool]] = {}
    coverage = Coverage(n_units=len(units))
    repeats_dropped = 0

    params = {
        "prompt_version": TRIPLES_VERSION if triples else PROMPT_VERSION,
        "n_units": len(units),
        "range_chars": range_chars,
        "inventory_chars": inventory_chars,
        "gleanings": gleanings,
        "retries": retries,
        "topic": topic,
        "document_digest": digest_of(document),
    }
    if inventory_from is not None:
        params["inventory_from"] = {
            "method": inventory_from.run.method, "model": inventory_from.run.model,
            "prompt_version": inventory_from.run.params.get("prompt_version"),
            "trace_id": inventory_from.run.trace_id,
            "started_at": inventory_from.run.started_at,
            "cost": round(sum(c.cost or 0.0 for c in inventory_from.run.calls
                              if c.step == "inventory"), 6),
        }
    run = GraphRun(
        method=method, model=model,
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

    def inventory_names() -> Dict[str, str]:
        return {e.id: e.name for e in inventory.entries}

    def take(answer: StatementsAnswer, asked: List[int], step: str, pass_index: int,
             record: CallRecord, final: bool) -> None:
        """Store what one step-2 answer says about the units it was asked about. Unless the
        answer is `final`, a unit with miscopied statements is left to be asked again."""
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
            result = validated(UnitTriples if triples else UnitStatements, raw, step,
                               pass_index, covered)
            if result is None:
                continue
            if triples:
                result = UnitStatements(unit=result.unit, has_statements=result.has_statements,
                                        statements=[triple_statement(t)
                                                    for t in result.statements])
            if result.unit not in asked:
                coverage.unit_out_of_range += 1
                continue
            if result.unit in seen:
                coverage.unit_duplicated += 1
                continue
            seen.add(result.unit)
            built = []
            for st in result.statements:
                for arg in st.args:
                    if arg.entity and arg.entity.strip() in stored_ids:
                        arg.entity = stored_ids[arg.entity.strip()]
                built.append(build_statement(st, by_index[result.unit], inventory, pass_index,
                                             triple=triples))
            miscopied = [a for s in built for a in s.anomalies
                         if a.split(":")[0] in COPY_ANOMALIES]
            if miscopied and not final:
                run.failures.append(UnitFailure(
                    units=[result.unit], pass_index=pass_index, step=step, error="miscopied",
                    detail="; ".join(miscopied) + "\n"
                           + json.dumps(raw, ensure_ascii=False, default=str)[:2000],
                ))
                continue
            has_statements = result.has_statements
            if step != "gleaning":
                lost = lost_to_literals(built)
                if result.unit in pending:
                    earlier, earlier_flag = pending.pop(result.unit)
                    if better_than(built, earlier):
                        coverage.corrected.append(result.unit)
                    else:
                        built, has_statements = earlier, earlier_flag
                elif lost and not final:
                    pending[result.unit] = (built, has_statements)
                    run.failures.append(UnitFailure(
                        units=[result.unit], pass_index=pass_index, step=step,
                        error="entity_in_literal",
                        detail="; ".join(compact(s, inventory_names()) for s in lost)))
                    continue
                answered.add(result.unit)
                if has_statements != bool(built):
                    coverage.flag_mismatch.append(result.unit)
            for stored in built:
                if _statement_key(stored) in known:
                    repeats_dropped += 1
                    continue
                statements.append(stored)
                record.statements += 1

    with document_trace(
        name=f"{method}:{source.doc_id}",
        traced=traced,
        input={"doc_id": source.doc_id, "n_units": len(units), "topic": topic,
               "parts": [p.model_dump(mode="json") for p in part_sources]},
        # A trace attribute holds at most 200 characters: the paired run is named by its trace.
        metadata={"method": method, "model": model,
                  **{k: v for k, v in params.items() if k != "inventory_from"},
                  **({"inventory_from_trace": params["inventory_from"]["trace_id"]}
                     if "inventory_from" in params else {})},
        tags=[method, model, params["prompt_version"]],
        session_id=session_id,
    ) as trace:
        run.trace_id = trace.id

        # Step 1: the inventory, one call per stretch of the document, or the paired run's.
        inventoried = False
        redeclared = kept_earlier = 0
        inventory_prefix = INVENTORY_PREFIX.format(topic=topic, document=document)
        attempts = 2 if retries > 0 else 1
        if inventory_from is not None:
            for e in inventory_from.inventory:
                if e.origin == ORIGIN_INVENTORY:
                    inventory.add(EntityEntry(id=e.id, name=e.name, type=e.type, forms=e.forms,
                                              known_as=e.known_as, description=e.description,
                                              time=e.time))
            inventoried = len(inventory) > 0
        for stretch in ([] if inventory_from is not None
                        else build_ranges(units, inventory_chars, within_parts=False)):
            asked = [u.unit_index for u in stretch]
            user = inventory_user(inventory_prefix, asked[0], asked[-1],
                                  so_far=render_inventory(inventory.entries) if inventory else "")
            # The answer kept is the attempt with the most names written in the document (ties
            # to the later one). A retry can come back worse than the answer it replaces --
            # one returned a single entity for a minisite whose first answer had 35 good names
            # and 4 names the text writes another way -- and keeping it would leave the
            # document without entities to state anything about.
            best: Optional[Tuple[int, int, list]] = None   # (written, attempt, entries)
            for attempt in range(1, attempts + 1):
                answer, record = call("inventory", INVENTORY_SYSTEM, user, InventoryAnswer, asked)
                entries = [] if answer is None else [
                    e for e in (validated(EntityEntry, raw, "inventory", 0, [])
                                for raw in answer.entities) if e is not None]
                unwritten = [e.name for e in entries if not inventory.writes(e.name)]
                if answer is not None and (best is None
                                           or len(entries) - len(unwritten) >= best[0]):
                    best = (len(entries) - len(unwritten), attempt, entries)
                chars = sum(len(u.text) for u in stretch)
                if attempt < attempts and len(unwritten) >= max(
                        MISCOPY_MIN, MISCOPY_SHARE * len(entries)):
                    run.failures.append(UnitFailure(
                        units=asked, step="inventory", error="miscopied",
                        detail=f"{len(unwritten)} of {len(entries)} names are not written in "
                               f"the document: " + "; ".join(unwritten[:30]),
                    ))
                    record.error = "miscopied"
                    answer = None
                elif (attempt < attempts and answer is not None and not inventory
                      and len(entries) < THIN_PER_1000 * chars / 1000):
                    run.failures.append(UnitFailure(
                        units=asked, step="inventory", error="thin",
                        detail=f"{len(entries)} entries for {chars} characters"))
                    record.error = "thin"
                    answer = None
                if answer is not None or attempt == attempts:
                    break
                if progress:
                    progress(record)
            if best is not None and best[1] < attempt:
                kept_earlier += 1
            entries = best[2] if best is not None else []
            if best is not None:
                inventoried = True
                before = len(inventory)
                for entry in entries:
                    twin = inventory.twin(entry) if before else None
                    if twin is not None:
                        # An entity an earlier stretch declared: it is one entry, and what
                        # this call adds to it are the forms it had not been given.
                        inventory.add_forms(twin, entry.forms)
                        redeclared += 1
                    else:
                        inventory.add(entry)
                record.entities = len(inventory) - before
            if progress:
                progress(record)
        run.params["inventory_redeclared"] = redeclared
        run.params["inventory_kept_earlier"] = kept_earlier

        # Step 2: the statements. Without an inventory there is nothing to state them about.
        if inventoried:
            prefix = STATEMENTS_PREFIX.format(
                topic=topic, document=document, inventory=render_inventory(inventory.entries))

            def ask(asked_units: List[UnitProvenance], step: str, pass_index: int = 0,
                    final: bool = True) -> None:
                asked = [u.unit_index for u in asked_units]
                added = [e for e in inventory.entries if e.origin == ORIGIN_STATEMENTS]
                found = ""
                if step == "gleaning":
                    names = {e.id: e.name for e in inventory.entries}
                    found = "\n".join(
                        f"[{s.provenance.unit_index}] {compact(s, names)}"
                        for s in statements if s.provenance.unit_index in asked) or "(nada)"
                corrections = "\n".join(
                    f"[{u}] {compact(s, inventory_names())} (nombra a "
                    + ", ".join(f"{i} · {inventory[i].name}" for i in s.literal_entities) + ")"
                    for u in asked if u in pending for s in lost_to_literals(pending[u][0]))
                user = statements_user(prefix, asked, found=found,
                                       added=render_inventory(added) if added else "",
                                       correction=corrections)
                answer, record = call(step, step2_system, user, step2_answer, asked,
                                      pass_index)
                if answer is not None:
                    take(answer, asked, step, pass_index, record, final)
                if progress:
                    progress(record)

            ranges = build_ranges(units, range_chars)
            run.params["n_ranges"] = len(ranges)
            for asked_units in ranges:
                ask(asked_units, "statements", final=retries <= 0)
            for attempt in range(1, max(0, retries) + 1):
                missing = [u for u in units if u.unit_index not in answered]
                if not missing:
                    break
                # Smaller ranges each round: a truncated answer needs less to write, and a
                # skipped unit is harder to skip in a short list.
                for asked_units in build_ranges(missing, max(1, range_chars // 2 ** attempt)):
                    ask(asked_units, "retry", final=attempt >= retries)
            for pass_index in range(1, max(0, gleanings) + 1):
                for asked_units in ranges:
                    ask(asked_units, "gleaning", pass_index)

        for unit, (kept, flag) in sorted(pending.items()):   # their retry never answered
            answered.add(unit)
            if flag != bool(kept):
                coverage.flag_mismatch.append(unit)
            statements.extend(kept)
        statements.sort(key=lambda s: s.provenance.unit_index)  # stable: call order within a unit
        for s in statements:  # against the final inventory, which later calls may have extended
            s.literal_entities = entities_in_literals(s, inventory)
        coverage.answered = len(answered)
        coverage.corrected.sort()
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
