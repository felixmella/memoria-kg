"""The document-graph contract: the reference cases of the plan (section 6) written by hand,
which must pass every mechanical check and print in the compact notation, and one violation
per anomaly of section 8."""

import hashlib
import json

import pytest
from openai.lib._parsing import type_to_response_format_param

from extraction.docgraph import (
    Argument, DocumentGraph, EntityEntry, GraphRun, Inventory, InventoryAnswer,
    InventoryResponse, MinisiteSource, PartSource, Statement, StatementsAnswer,
    StatementsResponse, UnitProvenance, build_statement, compact, marker_in_unit,
    verify_graph_provenance,
)
from extraction.reader import parse_extraction
from extraction.schema import (
    DocumentExtraction, EntityType, TemporalInfo, TemporalKind, UnitKind,
)

from tests.support import document

# Units of the pilot documents, as segmented. Case 10 is the fragment as the plan words it:
# the article writes that nickname as an apposition.
TITULARSE = ("Así, superando la modestia de sus recursos y con un gran esfuerzo, logró titularse "
             "como profesor de castellano y filosofía en la Universidad de Chile en 1900 y de "
             "abogado de la misma casa de estudios, cuatro años más tarde.")
PROFESOR = ("Una vez recibido, fue profesor de Educación Cívica, Castellano y Filosofía en la "
            "Escuela de Suboficiales del Ejército, en el Liceo Barros Borgoño y en el Instituto "
            "Nacional.")
PROPUESTO = ("Referente a este último tema, no obstante haber propuesto en su libro El Problema "
             "Agrario (1929) que el Estado debía redistribuir las tierras improductivas y que su "
             "propio programa de gobierno contemplaba la reforma agraria, la que nunca llegó a "
             "efectuarse en estos años.")
NOBEL = ("En 1939 promovió el otorgamiento del Premio Nobel de Literatura a Gabriela Mistral, "
         "con quien lo unía una estrecha amistad, aunque ésta recién lo obtuvo en 1945.")
TOPAZE = ('Durante su mandato, la revista Topaze lo convirtió en "Don Tinto", debido a las viñas '
          'que poseía y su lema "gobernar es educar" fue modificado en "gobernar es viajar", '
          "debido a sus constantes salidas al exterior.")
JUSTICIA = ("1918\nEs nombrado ministro de Justicia e Instrucción Pública por el Presidente "
            "Juan Luis Sanfuentes.")
INTERIOR = "1924\nEs nombrado ministro del Interior por el Presidente Arturo Alessandri Palma."
EMBAJADOR = ("Durante el gobierno de Aguirre Cerda fue nombrado embajador en Francia (1939) y "
             "Portugal (1940) y rivalizó con Juan Antonio Ríos por el liderazgo del Partido "
             "Radical.")
APODADO = "Antonio Fernández era apodado Fernandito."
PUGILISMO = ("El origen del pugilismo en Chile se remonta a fines del siglo XIX cuando, tanto en "
             "Santiago como en Valparaíso, se multiplicaron gimnasios y cuadriláteros donde "
             "extranjeros residentes o de paso por el país, practicaban el deporte de los puños.")

ENTITIES = [
    ("pac", "Pedro Aguirre Cerda", "PERSON", ["Pedro Aguirre Cerda", "Aguirre Cerda"]),
    ("uch", "Universidad de Chile", "ORG", ["Universidad de Chile", "la misma casa de estudios"]),
    ("topaze", "revista Topaze", "WORK", ["la revista Topaze"]),
    ("aap", "Arturo Alessandri Palma", "PERSON", ["Arturo Alessandri Palma"]),
    ("interior", "Ministro del Interior", "ROLE", ["ministro del Interior"]),
    ("jls", "Juan Luis Sanfuentes", "PERSON", ["Juan Luis Sanfuentes"]),
    ("justicia", "Ministro de Justicia e Instrucción Pública", "ROLE",
     ["ministro de Justicia e Instrucción Pública"]),
    ("nobel", "Premio Nobel de Literatura", "WORK", ["Premio Nobel de Literatura"]),
    ("mistral", "Gabriela Mistral", "PERSON", ["Gabriela Mistral"]),
    ("agrario", "El Problema Agrario", "WORK", ["El Problema Agrario"]),
    ("suboficiales", "Escuela de Suboficiales del Ejército", "ORG",
     ["Escuela de Suboficiales del Ejército"]),
    ("borgono", "Liceo Barros Borgoño", "ORG", ["Liceo Barros Borgoño"]),
    ("instituto", "Instituto Nacional", "ORG", ["Instituto Nacional"]),
    ("ggv", "Gabriel González Videla", "PERSON", ["Gabriel González Videla"]),
    ("jar", "Juan Antonio Ríos", "PERSON", ["Juan Antonio Ríos"]),
    ("radical", "Partido Radical", "ORG", ["Partido Radical"]),
    ("francia", "Francia", "PLACE", ["Francia"]),
    ("portugal", "Portugal", "PLACE", ["Portugal"]),
    ("fernandez", "Antonio Fernández", "PERSON", ["Antonio Fernández"]),
    ("pugilismo", "pugilismo", "OTHER", ["pugilismo", "el deporte de los puños"]),
]
TEXT = "\n\n".join([TITULARSE, PROFESOR, PROPUESTO, NOBEL, TOPAZE, JUSTICIA, INTERIOR, EMBAJADOR,
                    APODADO, PUGILISMO, "Pedro Aguirre Cerda.", "Gabriel González Videla."])


def entry(entity_id, name, etype, forms):
    return EntityEntry(id=entity_id, name=name, type=EntityType(etype), forms=forms)


def inventory(entities=ENTITIES, text=TEXT):
    inv = Inventory(text)
    for spec in entities:
        inv.add(entry(*spec))
    return inv


INVENTORY = inventory()


def when(value=None, kind=None, explicit=True, raw=None):
    if kind is None:
        kind = "unknown" if value is None else "period" if "/" in value else "year"
    return TemporalInfo(value=value, kind=TemporalKind(kind), explicit=explicit, raw_mention=raw)


def statement(predicate_text, predicate, args, time=None):
    """`args` are `(role, value)`: an inventory id, or a literal written in double quotes."""
    def arg(role, value):
        if value.startswith('"'):
            return Argument(role=role, literal=value.strip('"'))
        return Argument(role=role, entity=value)
    return Statement(predicate_text=predicate_text, predicate=predicate,
                     args=[arg(*a) for a in args], time=time or when(), confidence=0.9)


def unit(text, index=0, part="presentacion"):
    return UnitProvenance(unit_index=index, unit_kind=UnitKind.SENTENCE, char_start=0,
                          char_end=len(text), text=text, part=part)


def stored(st, text, inv=INVENTORY):
    return build_statement(st, unit(text), inv)


# ---- the reference cases ----

CASES = {
    "1 passive with agent": (INTERIOR, statement(
        "Es nombrado", "nombrar",
        [("sujeto", "aap"), ("objeto", "pac"), ("atributo", "interior")], when("1924", raw="1924")),
        "nombrar {sujeto: Arturo Alessandri Palma, objeto: Pedro Aguirre Cerda, "
        "atributo: Ministro del Interior}, 1924"),
    "2 the same construction": (JUSTICIA, statement(
        "Es nombrado", "nombrar",
        [("sujeto", "jls"), ("objeto", "pac"), ("atributo", "justicia")], when("1918", raw="1918")),
        "nombrar {sujeto: Juan Luis Sanfuentes, objeto: Pedro Aguirre Cerda, "
        "atributo: Ministro de Justicia e Instrucción Pública}, 1918"),
    "3a degree with como": (TITULARSE, statement(
        "logró titularse", "titularse",
        [("sujeto", "pac"), ("como", '"profesor de castellano y filosofía"'), ("en", "uch")],
        when("1900", raw="en 1900")),
        'titularse {sujeto: Pedro Aguirre Cerda, como: "profesor de castellano y filosofía", '
        "en: Universidad de Chile}, 1900"),
    "3b one marker, two things": (TITULARSE, statement(
        "logró titularse", "titularse",
        [("sujeto", "pac"), ("de", '"abogado"'), ("de", "uch")],
        when("1904", raw="cuatro años más tarde")),
        'titularse {sujeto: Pedro Aguirre Cerda, de: "abogado", de: Universidad de Chile}, 1904'),
    "4 quoted literal": (TOPAZE, statement(
        "convirtió", "convertir",
        [("sujeto", "topaze"), ("objeto", "pac"), ("en", '"Don Tinto"')],
        when("1938/1941", explicit=False)),
        'convertir {sujeto: revista Topaze, objeto: Pedro Aguirre Cerda, en: "Don Tinto"}, '
        "1938/1941"),
    "5 noun that governs entities": (NOBEL, statement(
        "promovió el otorgamiento", "promover el otorgamiento",
        [("sujeto", "pac"), ("de", "nobel"), ("a", "mistral")], when("1939", raw="En 1939")),
        "promover el otorgamiento {sujeto: Pedro Aguirre Cerda, de: Premio Nobel de Literatura, "
        "a: Gabriela Mistral}, 1939"),
    "6 clause as content": (PROPUESTO, statement(
        "haber propuesto", "proponer",
        [("sujeto", "pac"), ("objeto", '"el Estado debía redistribuir las tierras improductivas"'),
         ("en", "agrario")], when("1929", raw="(1929)")),
        'proponer {sujeto: Pedro Aguirre Cerda, objeto: "el Estado debía redistribuir las '
        'tierras improductivas", en: El Problema Agrario}, 1929'),
    "7 coordinated values": (PROFESOR, statement(
        "fue profesor", "ser profesor",
        [("sujeto", "pac"), ("de", '"Educación Cívica"'), ("de", '"Castellano"'),
         ("de", '"Filosofía"'), ("en", "suboficiales"), ("en", "borgono"), ("en", "instituto")],
        when("1904/1906", explicit=False)),
        'ser profesor {sujeto: Pedro Aguirre Cerda, de: "Educación Cívica", de: "Castellano", '
        'de: "Filosofía", en: Escuela de Suboficiales del Ejército, en: Liceo Barros Borgoño, '
        "en: Instituto Nacional}, 1904/1906"),
    "8 noun joined by a preposition": (EMBAJADOR, statement(
        "rivalizó", "rivalizar por el liderazgo",
        [("sujeto", "ggv"), ("con", "jar"), ("de", "radical")],
        when("1939/1940", explicit=False)),
        "rivalizar por el liderazgo {sujeto: Gabriel González Videla, con: Juan Antonio Ríos, "
        "de: Partido Radical}, 1939/1940"),
    "9a passive without agent": (EMBAJADOR, statement(
        "fue nombrado", "nombrar embajador", [("objeto", "ggv"), ("en", "francia")],
        when("1939", raw="(1939)")),
        "nombrar embajador {objeto: Gabriel González Videla, en: Francia}, 1939"),
    "9b elided marker repeated": (EMBAJADOR, statement(
        "fue nombrado", "nombrar embajador", [("objeto", "ggv"), ("en", "portugal")],
        when("1940", raw="(1940)")),
        "nombrar embajador {objeto: Gabriel González Videla, en: Portugal}, 1940"),
    "10 literal attribute": (APODADO, statement(
        "era apodado", "apodar", [("objeto", "fernandez"), ("atributo", '"Fernandito"')]),
        'apodar {objeto: Antonio Fernández, atributo: "Fernandito"}'),
    "11 time is not an argument": (PUGILISMO, statement(
        "se remonta", "remontarse", [("sujeto", "pugilismo")],
        when("XIX", kind="century", raw="a fines del siglo XIX")),
        "remontarse {sujeto: pugilismo}, XIX"),
}


@pytest.mark.parametrize("case", CASES)
def test_a_reference_case_passes_every_check_and_prints_compactly(case):
    text, st, expected = CASES[case]
    result = stored(st, text)
    assert result.anomalies == []
    assert compact(result, INVENTORY_NAMES) == expected


INVENTORY_NAMES = {e.id: e.name for e in INVENTORY.entries}


def test_the_reference_inventory_has_no_anomalies():
    assert [e.anomalies for e in INVENTORY.entries] == [[]] * len(ENTITIES)


def test_the_two_appointments_agree_in_predicate_and_roles():
    # The triple extraction wrote this one construction four ways (plan, section 3).
    one, two = CASES["1 passive with agent"][1], CASES["2 the same construction"][1]
    assert one.predicate == two.predicate
    assert [a.role for a in one.args] == [a.role for a in two.args]


def test_compact_notation_can_group_the_values_of_a_role():
    assert compact(CASES["7 coordinated values"][1], INVENTORY_NAMES, group=True) == (
        'ser profesor {sujeto: Pedro Aguirre Cerda, de: ["Educación Cívica", "Castellano", '
        '"Filosofía"], en: [Escuela de Suboficiales del Ejército, Liceo Barros Borgoño, '
        "Instituto Nacional]}, 1904/1906")
    # A literal and an entity under one marker are different things and stay apart.
    assert compact(CASES["3b one marker, two things"][1], INVENTORY_NAMES, group=True,
                   with_time=False) == (
        'titularse {sujeto: Pedro Aguirre Cerda, de: "abogado", de: Universidad de Chile}')


def test_compact_notation_marks_an_id_that_is_not_in_the_inventory():
    st = statement("fundó", "fundar", [("sujeto", "pac"), ("objeto", "e99")])
    assert compact(st, INVENTORY_NAMES) == "fundar {sujeto: Pedro Aguirre Cerda, objeto: ?e99}"


# ---- one violation per statement anomaly ----

def anomalies(st, text=INTERIOR, inv=INVENTORY):
    return [a.split(":")[0] for a in stored(st, text, inv).anomalies]


def appointment(**changes):
    base = dict(predicate_text="Es nombrado", predicate="nombrar",
                args=[("sujeto", "aap"), ("objeto", "pac"), ("atributo", "interior")])
    return statement(**{**base, **changes})


def test_an_id_outside_the_inventory():
    assert anomalies(appointment(args=[("sujeto", "aap"), ("objeto", "e99")])) == [
        "unknown_entity_id"]


def test_a_literal_that_is_not_in_the_unit():
    assert anomalies(appointment(args=[("objeto", "pac"), ("atributo", '"ministro de Guerra"')])
                     ) == ["literal_not_in_unit"]


def test_a_marker_that_is_not_in_the_unit():
    assert anomalies(appointment(args=[("objeto", "pac"), ("mediante", "aap")])) == [
        "marker_not_in_unit"]
    # "por" is in the unit; that it should not have been copied (rule R1) is not mechanical.
    assert anomalies(appointment(args=[("objeto", "pac"), ("por", "aap")])) == []


def test_a_marker_matches_its_contraction_and_whole_words_only():
    assert marker_in_unit("de", "ministro del Interior")
    assert marker_in_unit("a", "viajó al sur")
    assert marker_in_unit("junto a", "gobernó junto al Partido Radical")
    assert marker_in_unit("a través de", "A través del diario")
    assert not marker_in_unit("a", "llegó la carta")
    assert not marker_in_unit("en", "viene de Valparaíso")


def test_a_marker_written_as_the_text_contracts_it_or_capitalized():
    assert anomalies(appointment(args=[("objeto", "pac"), ("del", "interior")])) == [
        "marker_not_normalized"]
    assert anomalies(appointment(args=[("Sujeto", "aap"), ("objeto", "pac")])) == [
        "marker_not_normalized"]


def test_a_statement_attributed_to_the_wrong_unit():
    assert anomalies(appointment(predicate_text=None), text=APODADO) == ["no_anchor_in_unit"]


def test_an_argument_with_both_values_or_with_neither():
    both = appointment()
    both.args[0] = Argument(role="sujeto", entity="aap", literal="el Presidente")
    neither = appointment()
    neither.args[2] = Argument(role="atributo")
    assert anomalies(both) == ["argument_shape"]
    assert anomalies(neither) == ["argument_shape"]


def test_a_statement_without_any_entity():
    assert anomalies(appointment(args=[("atributo", '"ministro del Interior"')])) == [
        "no_entity_argument"]


def test_a_copied_predicate_that_is_not_in_the_unit():
    assert anomalies(appointment(predicate_text="fue nombrado")) == ["predicate_text_not_in_unit"]


@pytest.mark.parametrize("predicate", ["nombrar ministro de", "ser elegido por", "titularse en"])
def test_a_normalized_predicate_that_ends_in_a_marker(predicate):
    assert anomalies(appointment(predicate=predicate)) == ["predicate_ends_with_marker"]


@pytest.mark.parametrize("predicate", ["es nombrado", "nombrado ministro", "nombrarlo", "",
                                       "no", "no nombrado"])
def test_a_normalized_predicate_that_is_not_an_infinitive(predicate):
    assert anomalies(appointment(predicate=predicate)) == ["predicate_not_infinitive"]


def test_a_predicate_that_is_only_a_connective_fails_both_predicate_checks():
    # The twelve connective-only triples of build-01: "por el liderazgo de", "a", "en", ...
    assert anomalies(appointment(predicate="por el liderazgo de")) == [
        "predicate_not_infinitive", "predicate_ends_with_marker"]


@pytest.mark.parametrize("predicate", ["ir", "ser", "irse", "reír", "titularse", "dar a luz",
                                       "no aceptar"])
def test_infinitives(predicate):
    assert anomalies(appointment(predicate=predicate)) == []


def test_one_entity_as_subject_and_object():
    assert anomalies(appointment(args=[("sujeto", "pac"), ("objeto", "pac")])) == [
        "same_entity_twice"]


def test_time_is_normalized_and_its_violations_recorded_as_in_version_2():
    result = stored(appointment(time=when("1941/", kind="period")), INTERIOR)
    assert result.time.value == "1941/.." and result.anomalies == []
    assert anomalies(appointment(time=when("unknown", kind="year"))) == ["time"]


def test_entities_named_inside_a_literal_are_listed():
    whole = appointment(args=[("objeto", "pac"),
                              ("atributo", '"ministro del Interior por el Presidente Arturo '
                                           'Alessandri Palma"')])
    assert stored(whole, INTERIOR).literal_entities == ["aap", "interior"]
    assert stored(CASES["3a degree with como"][1], TITULARSE).literal_entities == []


# ---- the inventory ----

def kinds(inventory_entry):
    return [a.split(":")[0] for a in inventory_entry.anomalies]


def test_a_misspelled_entry_is_kept_with_what_is_wrong_with_it():
    # The extraction model of build-deepinfra-01 misspells names it copies.
    inv = inventory([("e1", "Gabrel Gonzales Videla", "PERSON", ["Gabrel Gonzales Videla"])])
    [e] = inv.entries
    assert kinds(e) == ["form_not_in_document", "name_not_in_document", "entity_not_in_document"]


def test_a_name_completed_from_outside_the_text_but_with_a_written_form():
    inv = inventory([("e1", "Partido Radical de Chile", "ORG", ["Partido Radical"])])
    assert kinds(inv.entries[0]) == ["name_not_in_document"]


def test_a_form_that_is_not_written_in_the_document():
    inv = inventory([("e1", "Partido Radical", "ORG", ["Partido Radical", "el radicalismo"])])
    assert inv.entries[0].anomalies == ["form_not_in_document: 'el radicalismo'"]


def test_a_repeated_id_gets_the_next_free_one():
    inv = inventory([("e1", "Francia", "PLACE", ["Francia"]),
                     ("e1", "Portugal", "PLACE", ["Portugal"])])
    assert [e.id for e in inv.entries] == ["e1", "e2"]
    assert [kinds(e) for e in inv.entries] == [[], ["duplicate_id"]]


def test_two_entries_with_the_same_name_and_type():
    inv = inventory([("e1", "Partido Radical", "ORG", ["Partido Radical"]),
                     ("e2", "partido  radical", "ORG", ["Partido Radical"]),
                     ("e3", "Partido Radical", "EVENT", ["Partido Radical"])])
    assert [kinds(e) for e in inv.entries] == [[], ["duplicate_entity"], []]


def test_entities_declared_by_step_2_get_the_next_ids():
    inv = inventory([("e1", "Francia", "PLACE", ["Francia"])])
    ids = inv.add_new([entry("n1", "Portugal", "PLACE", ["Portugal"]),
                       entry("e1", "Chile", "PLACE", ["Chile"])])
    assert ids == {"n1": "e2"}                      # "e1" keeps meaning Francia
    assert [(e.id, e.name, e.origin) for e in inv.entries][1:] == [
        ("e2", "Portugal", "statements"), ("e3", "Chile", "statements")]
    assert kinds(inv["e3"]) == ["duplicate_id"]


def test_closing_marks_unused_entries_and_names_that_contain_another():
    inv = inventory([("e1", "Pedro Aguirre Cerda", "PERSON", ["Aguirre Cerda"]),
                     ("e2", "gobierno de Aguirre Cerda", "EVENT", ["el gobierno de Aguirre Cerda"]),
                     ("e3", "Aguirre Cerda", "PERSON", ["Aguirre Cerda"])],
                    text="Pedro Aguirre Cerda. " + EMBAJADOR)
    inv.close([statement("fue nombrado", "nombrar", [("objeto", "e1")])])
    assert [kinds(e) for e in inv.entries] == [[], ["entity_unused"], ["entity_unused"]]
    assert [e.contains for e in inv.entries] == [["e3"], ["e3"], []]


# ---- the answers, and the stored file ----

EXAMPLE = {
    "entities": [
        {"id": "e1", "name": "Pedro Aguirre Cerda", "type": "PERSON",
         "forms": ["Pedro Aguirre Cerda"]},
        {"id": "e2", "name": "Universidad de Chile", "type": "ORG",
         "forms": ["Universidad de Chile", "la misma casa de estudios"]},
    ],
    "units": [
        {"unit": 4, "has_statements": True, "statements": [
            {"predicate_text": "logró titularse", "predicate": "titularse",
             "args": [{"role": "sujeto", "entity": "e1"},
                      {"role": "como", "literal": "profesor de castellano y filosofía"},
                      {"role": "en", "entity": "e2"}],
             "time": {"value": "1900", "kind": "year", "explicit": True, "raw_mention": "en 1900"},
             "confidence": 0.9}]},
    ],
}


def test_the_example_of_the_plan_is_a_valid_answer_of_each_step():
    entities = InventoryResponse.model_validate({"entities": EXAMPLE["entities"]}).entities
    answer = StatementsResponse.model_validate({"units": EXAMPLE["units"], "new_entities": []})
    names = {e.id: e.name for e in entities}
    assert compact(answer.units[0].statements[0], names) == CASES["3a degree with como"][2]


@pytest.mark.parametrize("lenient, strict", [(InventoryAnswer, InventoryResponse),
                                             (StatementsAnswer, StatementsResponse)])
def test_an_itemwise_answer_constrains_the_model_with_the_strict_schema(lenient, strict):
    sent = type_to_response_format_param(lenient)["json_schema"]
    assert sent["schema"] == type_to_response_format_param(strict)["json_schema"]["schema"]
    assert sent["strict"] is True
    # ...and accepts items the strict class would reject, to validate them one by one.
    assert StatementsAnswer.model_validate({"units": [{"unit": "x"}]}).units == [{"unit": "x"}]


def graph_document():
    text = INTERIOR
    u = UnitProvenance(unit_index=0, unit_kind=UnitKind.BLOCK, char_start=0, char_end=len(text),
                       text=text, part="cronologia")
    part = PartSource(part="cronologia", doc_id="Doc_Chronology", unit_kind=UnitKind.BLOCK,
                      first_unit=0, n_units=1, n_chars=len(text),
                      text_sha1=hashlib.sha1(text.encode("utf-8")).hexdigest())
    return DocumentGraph(
        source=MinisiteSource(doc_id="Doc", parts=[part]),
        run=GraphRun(method="document-graph", model="m", started_at="2026-01-01T00:00:00+00:00"),
        units=[u], inventory=INVENTORY.entries,
        statements=[build_statement(CASES["1 passive with agent"][1], u, INVENTORY)],
    ), text


def test_the_reader_opens_both_contract_versions():
    doc, _ = graph_document()
    assert parse_extraction(json.loads(doc.model_dump_json())) == doc
    triples = document([[(("A", "PERSON"), "ser", None)]])
    assert isinstance(parse_extraction(json.loads(triples.model_dump_json())), DocumentExtraction)
    with pytest.raises(ValueError, match="schema_version 4"):
        parse_extraction({"run": {"schema_version": 4}})


def test_provenance_of_a_document_graph_is_checked_per_part():
    doc, text = graph_document()
    assert verify_graph_provenance(doc, {"cronologia": text}) == []
    assert len(verify_graph_provenance(doc, {"cronologia": text.replace("1924", "1925")})) == 2
