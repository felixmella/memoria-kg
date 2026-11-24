"""The triple method (`document-triples`): the document graph restricted to two arguments,
starting from a paired document-graph run's inventory (REVISION_PLAN.md, section 3)."""

import pytest

from extraction import prompts_triples
from extraction.docgraph import (
    EntityEntry, Inventory, MinisiteSource, TriplesAnswer, check_statement, triple_statement,
    Triple,
)
from extraction.reader import parse_extraction
from extraction.two_step import NARRATIVE, DocumentPart, extract_document_graph

from tests.support import FakeClient
from tests.test_two_step import PARTS, SOURCE, UNKNOWN, asked_units, model, result, stated


def triple(predicate, sujeto, objeto=None, **changes):
    def end(value):
        if value is None:
            return None
        return {"literal": value.strip('"')} if value.startswith('"') else {"entity": value}
    return {"predicate_text": None, "predicate": predicate, "sujeto": end(sujeto),
            "objeto": end(objeto), "time": UNKNOWN, "confidence": 0.9, **changes}


POCURO = {"id": "e2", "name": "Pocuro", "type": "PLACE", "forms": ["Pocuro"]}


def paired_run():
    """A document-graph run of the same minisite: two step-1 entries and one step 2 added."""
    def respond(asked, user):
        from extraction.docgraph import StatementsAnswer
        return StatementsAnswer(
            units=[result(u, stated()) for u in asked],
            new_entities=[{"id": "n1", "name": "Santiago", "type": "PLACE",
                           "forms": ["Santiago"]}] if 2 in asked else [])
    from tests.test_two_step import PAC
    return extract_document_graph(PARTS, SOURCE, model(respond, entities=(PAC, POCURO)),
                                  model="m")


def triples_model(respond):
    def answer(response_format, messages):
        assert response_format is TriplesAnswer   # never an inventory call
        return respond(asked_units(messages[-1]["content"]), messages[-1]["content"])
    return FakeClient(answer)


def test_the_triple_method_reuses_the_paired_inventory_and_writes_two_roles_at_most():
    paired = paired_run()
    client = triples_model(lambda asked, user: TriplesAnswer(units=[
        result(u, triple("nacer en", "e1", "e2") if u == 0 else triple("morir", "e1"))
        for u in asked]))
    doc = extract_document_graph(PARTS, SOURCE, client, model="m", triples=True,
                                 inventory_from=paired)
    assert [c.step for c in doc.run.calls] == ["statements", "statements"]
    # The inventory is the paired run's step 1, not what its step 2 added.
    assert [(e.id, e.name, e.origin) for e in doc.inventory] == [
        ("e1", "Pedro Aguirre Cerda", "inventory"), ("e2", "Pocuro", "inventory")]
    assert "TRIPLETAS" in client.calls[0]["messages"][0]["content"]
    assert "e2 · PLACE · Pocuro" in client.prompts()[0]
    born = doc.statements[0]
    assert (born.predicate, [(a.role, a.entity) for a in born.args]) == (
        "nacer en", [("sujeto", "e1"), ("objeto", "e2")])
    assert born.anomalies == []
    assert [a.role for a in doc.statements[1].args] == ["sujeto"]
    assert doc.run.method == "document-triples"
    assert doc.run.params["prompt_version"] == prompts_triples.PROMPT_VERSION
    assert doc.run.params["inventory_from"]["method"] == "document-graph"
    # It is a document graph like any other: the reader opens it.
    assert parse_extraction(doc.model_dump(mode="json")).run.method == "document-triples"


def test_a_paired_run_of_other_texts_is_refused():
    paired = paired_run()
    other = [DocumentPart(NARRATIVE, "Doc", "Pedro Aguirre Cerda nació en Pocuro, Chile."),
             PARTS[1]]
    with pytest.raises(ValueError, match="other texts"):
        extract_document_graph(other, SOURCE, triples_model(lambda a, u: None), model="m",
                               triples=True, inventory_from=paired)


def test_a_triple_predicate_carries_the_preposition_of_its_object_and_the_unit_writes_it():
    entries = {"e1": EntityEntry(id="e1", name="Ana", type="PERSON", forms=["Ana"]),
               "e2": EntityEntry(id="e2", name="Julio Barros", type="PERSON",
                                 forms=["Julio Barros"])}
    unit = "Ana se casa con Julio Barros."
    def anomalies(predicate):
        st = triple_statement(Triple.model_validate(triple(predicate, "e1", "e2")))
        return [a.split(":")[0] for a in check_statement(st, unit, entries, triple=True)]
    assert anomalies("casarse con") == []
    assert anomalies("casarse en") == ["marker_not_in_unit"]
    # The document graph's check is what the triple's predicate would fail.
    st = triple_statement(Triple.model_validate(triple("casarse con", "e1", "e2")))
    assert "predicate_ends_with_marker" in " ".join(check_statement(st, unit, entries))


def test_an_empty_end_is_no_argument_and_a_triple_has_no_other_roles():
    st = triple_statement(Triple.model_validate(triple("morir", "e1", None)))
    assert [a.role for a in st.args] == ["sujeto"]
    st = triple_statement(Triple.model_validate({**triple("morir", "e1"),
                                                 "objeto": {"entity": None, "literal": " "}}))
    assert [a.role for a in st.args] == ["sujeto"]


def test_a_triple_run_loads_next_to_a_document_graph_run():
    from tests.test_doc_graph_load import entry_aligner, predicate_aligner, writing_conn
    from graph.doc_loader import load_document_graph

    paired = paired_run()
    doc = extract_document_graph(
        PARTS, SOURCE, triples_model(lambda asked, user: TriplesAnswer(units=[
            result(u, triple("nacer en", "e1", "e2")) for u in asked])),
        model="m", triples=True, inventory_from=paired)
    client, conn = FakeClient(), writing_conn()
    for d, article in ((paired, "graph"), (doc, "triples")):
        load_document_graph(conn, d, article, entry_aligner(client, conn),
                            predicate_aligner(client, conn), client, embed_model="embed")
    written = [r for p in conn.params_of("CREATE (st:Statement") for r in p["rows"]]
    methods = {r["st"]["extraction_method"] for r in written}
    assert methods == {"document-graph", "document-triples"}
    assert all({a["role"] for a in r["args"]} <= {"sujeto", "objeto"} for r in written
               if r["st"]["extraction_method"] == "document-triples")


def test_the_triple_prompt_shares_the_rules_and_takes_nothing_from_the_pilot():
    from extraction import prompts_v3

    system = prompts_triples.TRIPLES_SYSTEM
    for shared in (prompts_v3.ENTIDAD, prompts_v3.TIEMPO, prompts_v3.EJEMPLO_DOCUMENTO,
                   prompts_v3.EJEMPLO_INVENTARIO):
        assert shared in system
    for name in ["Aguirre Cerda", "González Videla", "Antonio Ríos", "Alessandri", "Topaze",
                 "Mistral", "Partido Radical"]:
        assert name.casefold() not in system.casefold(), name
    assert "e1 · ser elegido presidenta de · e16, 1920" in system
