"""The document-graph method against a scripted model: coverage, ranges, item-by-item
validation, the retry of unanswered units, failures, new entities, gleaning and the overwrite
guard."""

import argparse
import re
from pathlib import Path

import pytest

import run
from extraction import prompts_v3
from extraction.docgraph import (
    Coverage,
    InventoryAnswer, MinisiteSource, StatementsAnswer, compact, verify_graph_provenance,
)
from extraction.reader import parse_extraction
from extraction.two_step import (
    CHRONOLOGY, NARRATIVE, DocumentPart, build_ranges, extract_document_graph, segment_document,
)

from tests.test_extraction import FAILURES
from tests.support import FakeClient

NARRATIVE_TEXT = "Pedro Aguirre Cerda nació en Pocuro. Fue presidente de Chile. Murió en Santiago."
CHRONOLOGY_TEXT = ("1879\nPedro Aguirre Cerda nace en Pocuro\n\n"
                   "1938\nAsume como Presidente de la República\n\n"
                   "1941\nMuere en Santiago")
PARTS = [DocumentPart(NARRATIVE, "Doc", NARRATIVE_TEXT),
         DocumentPart(CHRONOLOGY, "Doc_Chronology", CHRONOLOGY_TEXT)]
SOURCE = MinisiteSource(doc_id="Doc", title="Pedro Aguirre Cerda (1879-1941)")
PAC = {"id": "e1", "name": "Pedro Aguirre Cerda", "type": "PERSON",
       "forms": ["Pedro Aguirre Cerda"]}
POCURO = {"id": "n1", "name": "Pocuro", "type": "PLACE", "forms": ["Pocuro"]}
UNKNOWN = {"value": None, "kind": "unknown", "explicit": False, "raw_mention": None}


def stated(predicate="ser", args=(("sujeto", "e1"),), **changes):
    """A statement as the model writes it; an argument value in double quotes is a literal."""
    return {"predicate_text": None, "predicate": predicate, "time": UNKNOWN, "confidence": 0.9,
            "args": [{"role": role, "literal": value.strip('"')} if value.startswith('"')
                     else {"role": role, "entity": value} for role, value in args], **changes}


def result(unit, *statements):
    return {"unit": unit, "has_statements": bool(statements), "statements": list(statements)}


def asked_units(user: str):
    return [int(n) for n in re.search(r"UNIDADES A RESPONDER: ([\d, ]+)", user).group(1).split(",")]


def model(respond=None, entities=(PAC,)):
    """A fake client. `respond(asked, user)` writes the answer of a step-2 call (a
    StatementsAnswer, or anything FakeClient takes as a failure); by default one statement
    per asked unit."""
    respond = respond or (lambda asked, user: StatementsAnswer(
        units=[result(u, stated()) for u in asked]))

    def answer(response_format, messages):
        if response_format is InventoryAnswer:
            if callable(entities):
                got = entities(messages[-1]["content"])   # a list, or a failure to raise
                return InventoryAnswer(entities=got) if isinstance(got, list) else got
            return entities if not isinstance(entities, tuple) \
                else InventoryAnswer(entities=list(entities))
        return respond(asked_units(messages[-1]["content"]), messages[-1]["content"])
    return FakeClient(answer)


def extract(client, **options):
    return extract_document_graph(PARTS, SOURCE, client, model="m", **options)


def steps(doc):
    return [(c.step, c.units) for c in doc.run.calls]


# ---- the document ----

def test_units_are_numbered_across_the_parts_and_keep_their_own_offsets():
    units, sources = segment_document(PARTS)
    assert [(u.unit_index, u.part, u.unit_kind.value) for u in units] == [
        (0, NARRATIVE, "sentence"), (1, NARRATIVE, "sentence"), (2, NARRATIVE, "sentence"),
        (3, CHRONOLOGY, "block"), (4, CHRONOLOGY, "block"), (5, CHRONOLOGY, "block")]
    assert [(s.doc_id, s.first_unit, s.n_units) for s in sources] == [
        ("Doc", 0, 3), ("Doc_Chronology", 3, 3)]
    assert CHRONOLOGY_TEXT[units[4].char_start:units[4].char_end] == units[4].text


def test_the_document_is_shown_numbered_under_its_parts_one_unit_per_line():
    units, _ = segment_document(PARTS)
    assert prompts_v3.render_document(units).splitlines() == [
        "PRESENTACIÓN",
        "[0] Pedro Aguirre Cerda nació en Pocuro.",
        "[1] Fue presidente de Chile.",
        "[2] Murió en Santiago.",
        "",
        "CRONOLOGÍA",
        "[3] 1879 Pedro Aguirre Cerda nace en Pocuro",
        "[4] 1938 Asume como Presidente de la República",
        "[5] 1941 Muere en Santiago",
    ]


def test_a_range_holds_whole_units_of_one_part():
    units, _ = segment_document(PARTS)
    def indices(range_chars):
        return [[u.unit_index for u in r] for r in build_ranges(units, range_chars)]
    assert indices(2000) == [[0, 1, 2], [3, 4, 5]]
    assert indices(60) == [[0, 1], [2], [3], [4], [5]]
    assert indices(1) == [[0], [1], [2], [3], [4], [5]]


# ---- the two steps ----

def test_an_inventory_call_then_one_statements_call_per_range():
    client = model()
    doc = extract(client)
    assert steps(doc) == [("inventory", [0, 1, 2, 3, 4, 5]), ("statements", [0, 1, 2]),
                          ("statements", [3, 4, 5])]
    assert [c["response_format"] for c in client.calls] == [
        InventoryAnswer, StatementsAnswer, StatementsAnswer]
    assert [s.provenance.unit_index for s in doc.statements] == [0, 1, 2, 3, 4, 5]
    assert (doc.coverage.answered, doc.coverage.unit_missing) == (6, [])
    assert doc.run.failures == []
    assert (doc.run.schema_version, doc.run.params["prompt_version"]) == (3, "final")
    assert doc.run.params["n_ranges"] == 2


def test_the_statements_calls_of_a_document_share_their_prompt_up_to_the_units_asked():
    client = model()
    extract(client, range_chars=60)
    systems = {c["messages"][0]["content"] for c in client.calls[1:]}
    prefixes = {p.split("UNIDADES A RESPONDER")[0] for p in client.prompts()[1:]}
    assert len(client.calls) == 6 and len(systems) == 1 and len(prefixes) == 1
    [prefix] = prefixes
    assert "[4] 1938 Asume como Presidente de la República" in prefix
    assert 'e1 · PERSON · Pedro Aguirre Cerda · formas: "Pedro Aguirre Cerda"' in prefix


def test_the_stored_document_round_trips_and_points_at_its_texts():
    doc = extract(model())
    assert parse_extraction(doc.model_dump(mode="json")) == doc
    texts = {NARRATIVE: NARRATIVE_TEXT, CHRONOLOGY: CHRONOLOGY_TEXT}
    assert verify_graph_provenance(doc, texts) == []
    assert [(p.part, p.doc_id) for p in doc.source.parts] == [
        (NARRATIVE, "Doc"), (CHRONOLOGY, "Doc_Chronology")]


def test_statements_are_checked_against_their_unit_and_the_inventory():
    def respond(asked, user):
        by_unit = {
            0: [stated("nacer", [("sujeto", "e1"), ("en", '"Pocuro"')])],
            1: [stated("ser presidente de", [("sujeto", "e1"), ("de", "e7")],
                       predicate_text="Fue presidente")],
        }
        return StatementsAnswer(units=[result(u, *by_unit.get(u, [])) for u in asked])
    doc = extract(model(respond))
    clean, flagged = doc.statements
    assert compact(clean, doc.names) == 'nacer {sujeto: Pedro Aguirre Cerda, en: "Pocuro"}'
    assert clean.anomalies == []
    assert [a.split(":")[0] for a in flagged.anomalies] == [
        "unknown_entity_id", "predicate_ends_with_marker"]
    assert doc.coverage.answered == 6 and len(doc.statements) == 2


# ---- what can go wrong with an answer ----

def test_an_invalid_unit_costs_only_itself_and_is_asked_again():
    def respond(asked, user):
        broken = len(asked) > 1   # the first answer about unit 1 is invalid, the retry is not
        return StatementsAnswer(units=[
            result(u, stated(confidence=7 if broken and u == 1 else 0.9)) for u in asked])
    doc = extract(model(respond))
    assert steps(doc)[1:] == [("statements", [0, 1, 2]), ("statements", [3, 4, 5]),
                              ("retry", [1])]
    [failure] = doc.run.failures
    assert (failure.units, failure.step, failure.error) == ([1], "statements", "invalid_output")
    assert "confidence" in failure.detail and '"unit": 1' in failure.detail
    assert [s.provenance.unit_index for s in doc.statements] == [0, 1, 2, 3, 4, 5]
    assert doc.coverage.unit_missing == []


def test_a_skipped_unit_is_asked_again_and_stays_missing_when_never_answered():
    def skipping_unit_4(asked, user):
        return StatementsAnswer(units=[result(u, stated()) for u in asked if u != 4])
    doc = extract(model(skipping_unit_4), retries=2)
    assert steps(doc)[3:] == [("retry", [4]), ("retry", [4])]
    assert doc.coverage.unit_missing == [4] and doc.coverage.answered == 5
    assert steps(extract(model(skipping_unit_4), retries=0))[3:] == []


@pytest.mark.parametrize("error", FAILURES)
def test_a_failed_statements_call_is_recorded_and_its_units_asked_again_in_smaller_ranges(error):
    def respond(asked, user):
        if asked == [0, 1, 2]:
            return FAILURES[error]
        return StatementsAnswer(units=[result(u, stated()) for u in asked])
    doc = extract(model(respond), range_chars=120)
    assert steps(doc)[1:] == [("statements", [0, 1, 2]), ("statements", [3, 4, 5]),
                              ("retry", [0, 1]), ("retry", [2])]
    [failure] = doc.run.failures
    assert (failure.units, failure.step, failure.error) == ([0, 1, 2], "statements", error)
    assert doc.run.calls[1].error == error
    assert doc.coverage.unit_missing == []


def test_without_an_inventory_no_statements_are_asked_for():
    doc = extract(model(entities=FAILURES["length"]))
    assert steps(doc) == [("inventory", [0, 1, 2, 3, 4, 5])] * 2   # asked once more
    assert [(f.step, f.error) for f in doc.run.failures] == [("inventory", "length")] * 2
    assert doc.statements == [] and doc.coverage.unit_missing == [0, 1, 2, 3, 4, 5]


def test_a_long_document_is_inventoried_by_stretches_that_see_the_inventory_so_far():
    def entities(user):
        if "INVENTARIO HASTA AHORA" not in user:
            return [PAC]
        # The second stretch repeats an entity, with a new form, and declares a new one.
        return [{**PAC, "id": "e2", "forms": ["Presidente de la República"]},
                {**POCURO, "id": "e2"}]
    client = model(entities=entities)
    doc = extract(client, inventory_chars=110)
    assert steps(doc)[:2] == [("inventory", [0, 1, 2]), ("inventory", [3, 4, 5])]
    first, second = client.prompts()[:2]
    assert first.endswith("UNIDADES A INVENTARIAR: de la 0 a la 2")
    assert second.endswith("UNIDADES A INVENTARIAR: de la 3 a la 5")
    assert 'e1 · PERSON · Pedro Aguirre Cerda' in second.split("INVENTARIO HASTA AHORA")[1]
    assert second.startswith(first.split("\nUNIDADES A INVENTARIAR")[0])
    assert [(e.id, e.name, e.forms) for e in doc.inventory] == [
        ("e1", "Pedro Aguirre Cerda", ["Pedro Aguirre Cerda", "Presidente de la República"]),
        ("e2", "Pocuro", ["Pocuro"])]
    assert doc.run.params["inventory_redeclared"] == 1
    assert [c.entities for c in doc.run.calls[:2]] == [1, 1]


MISSPELLED = [{"id": f"e{i}", "name": name, "type": "PLACE", "forms": [name]}
              for i, name in enumerate(["Pocurro", "Santiado", "Chille"], start=2)]


def test_a_miscopied_inventory_is_asked_again_and_the_second_answer_is_kept():
    answers = iter([[PAC, *MISSPELLED], [PAC, {**POCURO, "id": "e2"}]])
    doc = extract(model(entities=lambda user: next(answers)))
    assert [(c.step, c.error) for c in doc.run.calls[:2]] == [
        ("inventory", "miscopied"), ("inventory", None)]
    assert [e.name for e in doc.inventory] == ["Pedro Aguirre Cerda", "Pocuro"]
    [failure] = doc.run.failures
    assert failure.error == "miscopied" and "Pocurro; Santiado; Chille" in failure.detail

    # A second miscopied answer is kept, with what is wrong with each entry.
    doc = extract(model(entities=(PAC, *MISSPELLED)))
    assert len(doc.inventory) == 4 and len(doc.run.failures) == 1
    assert sum("name_not_in_document" in " ".join(e.anomalies) for e in doc.inventory) == 3
    # And without retries the first answer is the last one.
    assert len(extract(model(entities=(PAC, *MISSPELLED)), retries=0).run.failures) == 0


@pytest.mark.parametrize("retry", [[], FAILURES["api_error"]], ids=["nearly empty", "failed"])
def test_a_retry_worse_than_the_miscopied_answer_does_not_replace_it(retry):
    # The first answer has two names written in the document and three that are not; the
    # retry has none. Keeping the retry would leave the document without entities.
    answers = iter([[PAC, {**POCURO, "id": "e2"}, *MISSPELLED], retry])
    doc = extract(model(entities=lambda user: next(answers)))
    assert [(c.step, c.error) for c in doc.run.calls[:1]] == [("inventory", "miscopied")]
    assert [e.name for e in doc.inventory][:2] == ["Pedro Aguirre Cerda", "Pocuro"]
    assert len(doc.inventory) == 5
    assert sum("name_not_in_document" in " ".join(e.anomalies) for e in doc.inventory) == 3
    assert doc.run.params["inventory_kept_earlier"] == 1
    assert doc.statements   # step 2 ran on that inventory


def test_a_unit_with_miscopied_statements_is_asked_again_and_then_kept_as_it_comes():
    garbled = stated("nacer", [("sujeto", "e1"), ("en", '"Pocurro"')], predicate_text="nasió")

    def respond(asked, user):
        return StatementsAnswer(units=[result(u, garbled if u == 0 else stated()) for u in asked])
    doc = extract(model(respond))
    assert steps(doc)[1:] == [("statements", [0, 1, 2]), ("statements", [3, 4, 5]),
                              ("retry", [0])]
    [failure] = doc.run.failures
    assert (failure.units, failure.error) == ([0], "miscopied")
    assert "literal_not_in_unit: 'Pocurro'" in failure.detail
    [kept] = [s for s in doc.statements if s.provenance.unit_index == 0]
    assert [a.split(":")[0] for a in kept.anomalies] == [
        "literal_not_in_unit", "predicate_text_not_in_unit"]
    assert doc.coverage.unit_missing == []


def test_an_invalid_inventory_entry_costs_only_itself():
    doc = extract(model(entities=(PAC, {"id": "e2", "name": "Pocuro", "type": "TOWN",
                                        "forms": ["Pocuro"]})))
    assert [e.name for e in doc.inventory] == ["Pedro Aguirre Cerda"]
    [failure] = doc.run.failures
    assert (failure.step, failure.error) == ("inventory", "invalid_output")
    assert "TOWN" in failure.detail


def test_repeated_and_unasked_answers_are_counted_and_not_kept():
    def respond(asked, user):
        units = [result(u, stated()) for u in asked]
        return StatementsAnswer(units=units + units[:1] + [result(99, stated()),
                                                           result(asked[0] + 3, stated())])
    doc = extract(model(respond))
    assert len(doc.statements) == 6
    assert doc.coverage.unit_duplicated == 2
    assert doc.coverage.unit_out_of_range == 4   # unit 99, and the other range's unit, twice


def test_a_flag_that_disagrees_with_the_statements_keeps_them_and_is_recorded():
    def respond(asked, user):
        units = [result(u, stated()) for u in asked]
        units[0]["has_statements"] = False
        return StatementsAnswer(units=units)
    doc = extract(model(respond))
    assert len(doc.statements) == 6 and doc.coverage.flag_mismatch == [0, 3]


# ---- entities the inventory missed ----

def test_an_entity_declared_in_step_2_gets_the_next_id_and_later_calls_are_told():
    def respond(asked, user):
        if asked == [0, 1, 2]:
            return StatementsAnswer(
                units=[result(0, stated("nacer", [("sujeto", "e1"), ("en", "n1")])),
                       result(1), result(2)],
                new_entities=[POCURO])
        return StatementsAnswer(
            units=[result(3, stated("nacer", [("sujeto", "e1"), ("en", "e2")])),
                   result(4), result(5)])
    client = model(respond)
    doc = extract(client)
    assert [(e.id, e.name, e.origin) for e in doc.inventory] == [
        ("e1", "Pedro Aguirre Cerda", "inventory"), ("e2", "Pocuro", "statements")]
    assert [compact(s, doc.names) for s in doc.statements] == [
        "nacer {sujeto: Pedro Aguirre Cerda, en: Pocuro}"] * 2
    assert [s.anomalies for s in doc.statements] == [[], []]
    assert doc.run.calls[1].entities == 1
    first, second = client.prompts()[1:]
    assert "ENTIDADES AGREGADAS" not in first
    assert 'e2 · PLACE · Pocuro · formas: "Pocuro"' in second.split("ENTIDADES AGREGADAS")[1]
    # The added entity comes after the shared prefix, which stays the same.
    assert second.startswith(first.split("\nUNIDADES A RESPONDER")[0])


def test_an_entity_no_statement_cites_is_marked():
    doc = extract(model(entities=(PAC, {**POCURO, "id": "e2"})))
    assert [e.anomalies for e in doc.inventory] == [[], ["entity_unused: no statement cites it"]]


# ---- gleaning ----

def test_gleaning_shows_what_was_found_and_keeps_only_what_is_new():
    born = stated("nacer", [("sujeto", "e1"), ("en", '"Pocuro"')])

    def respond(asked, user):
        if "YA EXTRAÍDO" not in user:
            return StatementsAnswer(units=[result(u, *([born] if u == 0 else [])) for u in asked])
        if 0 not in asked:
            return StatementsAnswer(units=[result(u) for u in asked])
        return StatementsAnswer(units=[
            result(0, born), result(1, stated("ser", [("sujeto", "e1"), ("atributo", '"presidente"')])),
            result(2)])
    client = model(respond)
    doc = extract(client, gleanings=1)
    assert steps(doc)[3:] == [("gleaning", [0, 1, 2]), ("gleaning", [3, 4, 5])]
    assert '[0] nacer {sujeto: Pedro Aguirre Cerda, en: "Pocuro"}' in client.prompts()[3]
    assert "(nada)" in client.prompts()[4]
    assert [(s.provenance.unit_index, s.pass_index) for s in doc.statements] == [(0, 0), (1, 1)]
    assert doc.run.params["gleaning_repeats_dropped"] == 1
    assert doc.coverage.flag_mismatch == []


# ---- the prompts ----

PILOT = ["Pedro Aguirre Cerda (1879-1941)", "Gabriel González Videla (1898-1980)",
         "Juan Antonio Ríos (1888-1946)", "El boxeo en Chile (1897-1985)"]
INPUT = Path(run.ROOT) / "data" / "input"


def test_the_prompts_take_nothing_from_the_pilot_documents():
    prompts = (prompts_v3.INVENTORY_SYSTEM + prompts_v3.STATEMENTS_SYSTEM).casefold()
    for name in ["Aguirre Cerda", "González Videla", "Antonio Ríos", "Alessandri", "Topaze",
                 "Don Tinto", "Fernandito", "Mistral", "Partido Radical", "Premio Nobel"]:
        assert name.casefold() not in prompts, name
    for title in PILOT:
        for suffix in ("", "_Chronology"):
            path = INPUT / f"{title}{suffix}.txt"
            if path.exists():
                parts = [DocumentPart(CHRONOLOGY if suffix else NARRATIVE, title,
                                      path.read_text(encoding="utf-8"))]
                for u in segment_document(parts)[0]:
                    assert " ".join(u.text.split()).casefold() not in prompts, u.text


# ---- run.py and load.py ----

def test_load_takes_one_contract_version_at_a_time_and_document_graphs_only_aligned(tmp_path):
    import load
    from tests.support import document

    graph, triples = tmp_path / "Doc.json", tmp_path / "Triples.json"
    graph.write_text(extract(model()).model_dump_json(), encoding="utf-8")
    triples.write_text(document([[(("A", "PERSON"), "ser", None)]]).model_dump_json(),
                       encoding="utf-8")
    assert len(load.read_inputs([str(graph)], align=True)) == 1
    with pytest.raises(SystemExit, match="loaded with --align"):
        load.read_inputs([str(graph)], align=False)
    with pytest.raises(SystemExit, match="mix contract versions"):
        load.read_inputs([str(graph), str(triples)], align=True)


def arguments(tmp_path, **changes):
    return argparse.Namespace(**{"output_dir": str(tmp_path), "force": False, "chronology": None,
                                 "no_chronology": False, **changes})


def test_a_run_refuses_to_start_over_an_existing_output(tmp_path):
    args = arguments(tmp_path)
    assert run.output_path(args, "Doc") == tmp_path / "Doc.json"
    (tmp_path / "Doc.json").write_text("{}", encoding="utf-8")
    with pytest.raises(SystemExit, match="already exists"):
        run.output_path(args, "Doc")
    assert run.output_path(arguments(tmp_path, force=True), "Doc") == tmp_path / "Doc.json"


def test_a_minisite_is_its_narrative_and_the_chronology_next_to_it(tmp_path):
    narrative = tmp_path / "Doc.txt"
    narrative.write_text(NARRATIVE_TEXT, encoding="utf-8")
    assert [p.part for p in run.minisite_parts(arguments(tmp_path), narrative, NARRATIVE_TEXT,
                                               "Doc")] == [NARRATIVE]
    (tmp_path / "Doc_Chronology.txt").write_text(CHRONOLOGY_TEXT, encoding="utf-8")
    parts = run.minisite_parts(arguments(tmp_path), narrative, NARRATIVE_TEXT, "Doc")
    assert [(p.part, p.doc_id) for p in parts] == [(NARRATIVE, "Doc"),
                                                   (CHRONOLOGY, "Doc_Chronology")]
    assert len(run.minisite_parts(arguments(tmp_path, no_chronology=True), narrative,
                                  NARRATIVE_TEXT, "Doc")) == 1
    with pytest.raises(SystemExit, match="is a chronology"):
        run.minisite_parts(arguments(tmp_path), tmp_path / "Doc_Chronology.txt",
                           CHRONOLOGY_TEXT, "Doc_Chronology")


# ---- the checks of prompt v4 (REVISION_PLAN.md, section 7) ----

BULNES_TEXT = "Las obras de reconstrucción del Fuerte Bulnes terminaron en 1943."
BULNES = {"id": "e1", "name": "Fuerte Bulnes", "type": "PLACE", "forms": ["Fuerte Bulnes"]}
LOST = stated("finalizar", [("sujeto", '"las obras de reconstrucción del Fuerte Bulnes"')])
SPLIT = stated("finalizar las obras de reconstrucción", [("de", "e1")])


def bulnes(respond, **options):
    client = model(respond, entities=(BULNES,))
    doc = extract_document_graph([DocumentPart(NARRATIVE, "Bulnes", BULNES_TEXT)],
                                 MinisiteSource(doc_id="Bulnes", title="El fuerte Bulnes"),
                                 client, model="m", **options)
    return doc, client


def test_an_entity_left_inside_the_literal_of_an_unloadable_statement_is_asked_again():
    # corpus-v3-01, «El fuerte Bulnes»: the fact named the fort only inside a literal, so it
    # connected to nothing and was not loaded.
    answers = iter([[LOST], [SPLIT]])
    doc, client = bulnes(lambda asked, user: StatementsAnswer(
        units=[result(0, *next(answers))]))
    assert steps(doc)[1:] == [("statements", [0]), ("retry", [0])]
    [failure] = doc.run.failures
    assert failure.error == "entity_in_literal" and "Fuerte Bulnes" in failure.detail
    retry = client.prompts()[-1]
    assert "CORRECCIÓN" in retry and "(nombra a e1 · Fuerte Bulnes)" in retry
    assert retry.index("CORRECCIÓN") < retry.index("UNIDADES A RESPONDER")
    [kept] = doc.statements
    assert (kept.predicate, kept.args[0].entity) == ("finalizar las obras de reconstrucción", "e1")
    assert doc.coverage.unit_missing == [] and "CORRECCIÓN" not in client.prompts()[1]
    # The unit is listed as rewritten by a correction, so its faithfulness can be measured
    # apart; a file written before the list existed reads as none.
    assert doc.coverage.corrected == [0]
    assert Coverage.model_validate({"n_units": 1, "answered": 1}).corrected == []


@pytest.mark.parametrize("retry", [[LOST], [], FAILURES["api_error"]],
                         ids=["the same", "nothing", "failed"])
def test_a_retry_no_better_than_the_first_answer_leaves_it_in_place(retry):
    first = [LOST, stated("reconstruir", [("objeto", "e1")])]

    def respond(asked, user):
        if "CORRECCIÓN" not in user:
            return StatementsAnswer(units=[result(0, *first)])
        return retry if not isinstance(retry, list) else StatementsAnswer(
            units=[result(0, *retry)])
    doc, _ = bulnes(respond)
    assert [s.predicate for s in doc.statements] == ["finalizar", "reconstruir"]
    assert doc.coverage.unit_missing == [] and doc.coverage.corrected == []


def test_without_retries_an_entity_inside_a_literal_stays_as_written():
    doc, client = bulnes(lambda asked, user: StatementsAnswer(units=[result(0, LOST)]),
                         retries=0)
    assert [s.predicate for s in doc.statements] == ["finalizar"] and doc.run.failures == []
    assert doc.statements[0].literal_entities == ["e1"]


def test_a_predicate_that_is_debris_of_a_derailed_answer_is_asked_again():
    debris = stated(":null", [("sujeto", "e1")])

    def respond(asked, user):   # derails in the first call only, which asks for three units
        return StatementsAnswer(units=[result(u, debris if u == 0 and len(asked) > 1
                                              else stated()) for u in asked])
    doc = extract(model(respond))
    assert ("retry", [0]) in steps(doc)
    [failure] = doc.run.failures
    assert failure.error == "miscopied" and "predicate_not_infinitive: ':null'" in failure.detail
    assert [s.predicate for s in doc.statements if s.provenance.unit_index == 0] == ["ser"]


def test_a_thin_first_inventory_is_asked_again_and_the_fuller_answer_kept():
    # «La energía hidráulica en Chile»: one entity for 7,569 characters.
    names = ["Endesa", "Maipo", "Biobío", "Arica"]
    text = " ".join(f"La central de {n} fue construida por la empresa estatal en la región."
                    for n in names * 5)
    places = [{"id": f"e{i}", "name": n, "type": "PLACE", "forms": [n]}
              for i, n in enumerate(names, start=1)]
    answers = iter([[places[0]], places])
    client = model(entities=lambda user: next(answers))
    doc = extract_document_graph([DocumentPart(NARRATIVE, "Hidro", text)],
                                 MinisiteSource(doc_id="Hidro", title="La energía hidráulica"),
                                 client, model="m")
    assert [(c.step, c.error) for c in doc.run.calls[:2]] == [("inventory", "thin"),
                                                               ("inventory", None)]
    assert [e.name for e in doc.inventory] == names
    assert "1 entries for" in doc.run.failures[0].detail


def test_the_inventory_asks_for_known_as_and_keeps_it_unless_it_repeats_the_name():
    from extraction.docgraph import EntityEntry, Inventory, InventoryResponse

    assert "known_as" in InventoryResponse.model_json_schema()["$defs"]["EntityEntry"]["properties"]
    assert "known_as:" in prompts_v3.INVENTORY_SYSTEM
    inventory = Inventory("Alone elogió el libro. Bello escribió la Gramática.")
    alone = inventory.add(EntityEntry(id="e1", name="Alone", type="PERSON", forms=["Alone"],
                                      known_as=" Hernán Díaz Arrieta "))
    bello = inventory.add(EntityEntry(id="e2", name="Bello", type="PERSON", forms=["Bello"],
                                      known_as="bello"))
    assert (alone.known_as, bello.known_as) == ("Hernán Díaz Arrieta", None)


def test_the_v4_rules_are_in_the_prompts():
    statements, inventory = prompts_v3.STATEMENTS_SYSTEM, prompts_v3.INVENTORY_SYSTEM
    assert prompts_v3.PROMPT_VERSION == "final"
    for prompt in (statements, inventory):
        assert "Un premio, una beca o una distinción es siempre OTHER" in prompt
    assert "no toma la fecha de la entrada" in statements      # G4
    assert "Una edad" in statements                            # G11
    assert "nacer {sujeto: e15, en: e13}\n" in statements      # the example shows G4


def test_the_correction_keeps_what_the_literal_said():
    text = prompts_v3.statements_user("PREFIJO", [3], correction="[3] finalizar {sujeto: \"x\"}")
    assert "gestionar la apertura {de: e12}, nunca gestionar {objeto: e12}" in text
    assert text.endswith("UNIDADES A RESPONDER: 3")
