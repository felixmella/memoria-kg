"""The document-graph load against a real Neo4j, with the fake model client.

Same throwaway database and rules as `test_integration_neo4j.py`: it is wiped before every
test, and the tests are skipped when it is down.
"""

import pytest

import load as load_cli
from graph.doc_aligner import EntryAligner, EntryJudgment, NormalizedPredicateAligner
from graph.doc_loader import load_document_graph

from tests.support import FakeClient, document, document_graph
from tests.test_integration_neo4j import conn, graph, load as load_triples  # noqa: F401

PAC = "Pedro Aguirre Cerda"
ENTITIES = [("e1", PAC, "PERSON"), ("e2", "Universidad de Chile", "ORG"),
            ("e3", "Arturo Alessandri Palma", "PERSON"), ("e4", "Ministro del Interior", "ROLE")]
DEGREE = ("titularse", [("sujeto", "e1"), ("de", '"abogado"'), ("de", "e2")])
APPOINTMENT = ("nombrar", [("sujeto", "e3"), ("objeto", "e1"), ("atributo", "e4")])
# One entity in two arguments: two edges between the same two nodes.
TRANSFER = ("trasladar", [("objeto", "e1"), ("de", "e2"), ("a", "e2")])


def load(graph, client, doc):
    entities = EntryAligner(graph, client, judge_model="judge")
    predicates = NormalizedPredicateAligner(graph, client, judge_model="judge",
                                            embed_model="embed")
    return load_document_graph(graph, doc, doc.source.article_id, entities, predicates, client,
                               embed_model="embed", load_trace_id="trace-1")


def test_a_document_graph_loads_as_stars_and_reloads_without_change(graph):
    doc = document_graph(ENTITIES, [[DEGREE], [APPOINTMENT, TRANSFER]])
    client = FakeClient()
    assert load(graph, client, doc).statements == 3
    again = load(graph, client, doc)
    assert (again.statements, again.existing) == (0, 3)
    [shape] = graph.run(
        "MATCH (st:Statement) "
        "RETURN count(st) AS statements, sum(COUNT { (st)-[:ARG]->() }) AS args, "
        "all(n IN collect(COUNT { (st)-[:HAS_PREDICATE]->() }) WHERE n = 1) AS one_predicate, "
        "all(n IN collect(COUNT { (st)-[:FROM]->() }) WHERE n = 1) AS one_source")
    assert shape == {"statements": 3, "args": 8, "one_predicate": True, "one_source": True}
    [counts] = graph.run("MATCH (e:Entity) WITH count(e) AS entities "
                         "MATCH ()-[m:MENTIONED_IN]->() RETURN entities, count(m) AS mentions")
    assert counts == {"entities": 4, "mentions": 4}


def test_the_queries_of_the_design_read_the_graph(graph):
    load(graph, FakeClient(), document_graph(ENTITIES, [[DEGREE], [APPOINTMENT]]))
    # Who appointed whom to which office.
    [row] = graph.run(
        "MATCH (s:Statement)-[:HAS_PREDICATE]->(:Predicate {label: 'nombrar'}) "
        "OPTIONAL MATCH (s)-[:ARG {role: 'sujeto'}]->(quien:Entity) "
        "OPTIONAL MATCH (s)-[:ARG {role: 'objeto'}]->(nombrado:Entity) "
        "OPTIONAL MATCH (s)-[:ARG {role: 'atributo'}]->(cargo:Entity) "
        "RETURN quien.canonical_name AS quien, nombrado.canonical_name AS nombrado, "
        "cargo.canonical_name AS cargo")
    assert row == {"quien": "Arturo Alessandri Palma", "nombrado": PAC,
                   "cargo": "Ministro del Interior"}
    # Everything stated about two entities at once, with the literals of the statement.
    [row] = graph.run(
        "MATCH (a:Entity {canonical_name: $a})<-[:ARG]-(s:Statement)-[:ARG]->"
        "(b:Entity {canonical_name: $b}) MATCH (s)-[:HAS_PREDICATE]->(p:Predicate) "
        "RETURN p.label AS predicate, s.literal_roles AS roles, s.literal_values AS literals, "
        "s.sentence AS sentence", a=PAC, b="Universidad de Chile")
    assert row == {"predicate": "titularse", "roles": ["de"], "literals": ["abogado"],
                   "sentence": "Oración número 0."}


def test_the_alignment_decision_is_kept_on_the_mention(graph):
    client = FakeClient(lambda fmt, messages: EntryJudgment(reason="la misma", candidate=1))
    load(graph, client, document_graph(ENTITIES, [[DEGREE]]))
    client.place("Universidad de Chile, Santiago", "Universidad de Chile", 0.9)
    other = document_graph(
        [("e1", "Gabriela Mistral", "PERSON"), ("e2", "Universidad de Chile, Santiago", "ORG")],
        [[("visitar", [("sujeto", "e1"), ("objeto", "e2")])]], doc_id="Otro (1889-1957)")
    load(graph, client, other)
    rows = graph.run(
        "MATCH (e:Entity {canonical_name: 'Universidad de Chile'})-[m:MENTIONED_IN]->(s:Source) "
        "RETURN s.article_id AS source, m.name AS name, m.route AS route, m.score AS score, "
        "m.reason AS reason ORDER BY source")
    assert rows == [
        {"source": "Doc (1900-1950)", "name": "Universidad de Chile",
         "route": "new:no-candidates", "score": None, "reason": None},
        {"source": "Otro (1889-1957)", "name": "Universidad de Chile, Santiago",
         "route": "judge:match", "score": 0.9, "reason": "la misma"},
    ]
    # The judge was shown the candidate's statement, read back from the first load.
    [prompt] = client.prompts()
    assert '- titularse {sujeto: Pedro Aguirre Cerda, de: "abogado", de: Universidad de Chile}' \
        in prompt


def test_a_canonical_predicate_keeps_one_vector_per_member_across_loads(graph):
    from graph.doc_aligner import PredicateJudgment

    client = FakeClient(lambda fmt, messages: PredicateJudgment(
        reason="sinónimos", relation="same", candidate=1))
    client.place("designar", "nombrar", 0.8)
    load(graph, client, document_graph(ENTITIES, [[APPOINTMENT]]))
    load(graph, client, document_graph(
        ENTITIES, [[("designar", [("sujeto", "e3"), ("objeto", "e1")])]], doc_id="Otro"))
    [p] = graph.run("MATCH (p:Predicate) RETURN p.members AS members, p.signature AS signature, "
                    "p.signature_counts AS counts, p.member_counts AS member_counts, "
                    "p.n_statements AS n, p.n_objeto AS n_objeto, p.label AS label, "
                    "size(p.member_embeddings) AS floats, size(p.embedding) AS dim")
    assert p["members"] == ["nombrar", "designar"] and p["floats"] == 2 * p["dim"]
    assert p["signature"] == ["sujeto→PERSON", "objeto→PERSON", "atributo→ROLE"]
    assert (p["counts"], p["member_counts"], p["n"], p["n_objeto"]) == ([2, 2, 1], [1, 1], 2, 2)
    # A fresh aligner reads both members and the counts back. The founding form joins its
    # predicate exactly; the joined one is judged again, in its own document.
    again = NormalizedPredicateAligner(graph, client, judge_model="judge", embed_model="embed")
    assert len(again._row_keys) == 2 and again.diathesis[again.keys[0]] == [2, 2]
    assert again.align("nombrar", client.vector("nombrar")).route == "exact"
    judged = len(client.calls)
    assert again.align("designar", client.vector("designar")).route == "judge:match"
    assert len(client.calls) == judged + 1


def test_a_snapshot_round_trip_keeps_two_edges_between_the_same_nodes(graph):
    from snapshot import export_graph, import_graph

    load(graph, FakeClient(), document_graph(ENTITIES, [[TRANSFER]]))
    before = export_graph(graph)
    graph.run("MATCH (n) DETACH DELETE n")
    import_graph(graph, before)
    after = export_graph(graph)
    assert after["counts"] == before["counts"]
    roles = graph.run("MATCH (:Statement)-[a:ARG]->(e:Entity {canonical_name: $name}) "
                      "RETURN a.role AS role ORDER BY a.order", name="Universidad de Chile")
    assert [r["role"] for r in roles] == ["de", "a"]


def test_a_snapshot_without_embeddings_restores_the_graph_but_not_its_vectors(graph):
    from snapshot import VECTOR_PROPERTIES, export_graph, import_graph

    load(graph, FakeClient(), document_graph(ENTITIES, [[TRANSFER]]))
    full = export_graph(graph)
    slim = export_graph(graph, embeddings=False)
    assert slim["embeddings"] is False and slim["counts"] == full["counts"]
    assert not any(k in node for nodes in slim["nodes"].values() for node in nodes
                   for k in VECTOR_PROPERTIES)
    graph.run("MATCH (n) DETACH DELETE n")
    import_graph(graph, slim)
    assert export_graph(graph)["counts"] == full["counts"]
    # An aligned load would duplicate every entity it cannot see: load.py refuses.
    with pytest.raises(SystemExit, match="naive load"):
        load_cli.assert_uniform_mode(graph, aligned=True)


def test_a_graph_holds_one_model_or_the_other(graph):
    load(graph, FakeClient(), document_graph(ENTITIES, [[DEGREE]]))
    load_cli.assert_graph_model(graph, document_graph=True)
    with pytest.raises(SystemExit, match="already holds document graphs"):
        load_cli.assert_graph_model(graph, document_graph=False)

    graph.run("MATCH (n) DETACH DELETE n")
    load_triples(graph, FakeClient(), document([[((PAC, "PERSON"), "nació en",
                                                  ("Pocuro", "PLACE"))]]))
    with pytest.raises(SystemExit, match="already holds triples"):
        load_cli.assert_graph_model(graph, document_graph=True)


def test_the_corrected_aligners_load_triples_and_reload_them(graph):
    from graph.doc_aligner import MentionAligner, RawPredicateAligner
    from graph.loader import load_document_aligned

    def corrected(client, doc):
        entities = MentionAligner(graph, client, judge_model="judge")
        predicates = RawPredicateAligner(graph, client, judge_model="judge", embed_model="embed")
        return load_document_aligned(graph, doc, doc.source.article_id, entities, predicates,
                                     client, embed_model="embed")

    client = FakeClient(lambda fmt, messages: EntryJudgment(reason="la misma", candidate=1))
    client.place("gobierno de Pedro Aguirre Cerda", PAC, 0.9)
    client.place("Aguirre Cerda", PAC, 0.9)
    doc = document([[((PAC, "PERSON"), "nació en", ("Pocuro", "PLACE"))],
                    [(("gobierno de Pedro Aguirre Cerda", "EVENT"), "creó", ("CORFO", "ORG")),
                     (("Aguirre Cerda", "PERSON"), "murió", None)]])
    assert corrected(client, doc).statements == 3
    again = corrected(client, doc)
    assert (again.statements, again.existing) == (0, 3)
    rows = graph.run("MATCH (st:Statement)-[:SUBJECT]->(e:Entity) "
                     "RETURN e.canonical_name AS name, st.subject_route AS route "
                     "ORDER BY st.predicate_raw DESC")
    assert rows == [{"name": PAC, "route": "new:empty-graph"},
                    {"name": PAC, "route": "judge:match"},
                    {"name": "gobierno de Pedro Aguirre Cerda", "route": "veto:type"}]
    # In a later document the judge is shown the candidate's statements, read back from the
    # triples of the graph.
    client.place("Pedro Aguirre", PAC, 0.9)
    corrected(client, document([[(("Pedro Aguirre", "PERSON"), "viajó", None)]], doc_id="Otro"))
    assert "   - Pedro Aguirre Cerda — nació en — Pocuro" in client.prompts()[-1]


def test_a_load_interrupted_before_its_statements_resumes_with_its_recorded_decisions(graph):
    client = FakeClient(lambda fmt, messages: EntryJudgment(reason="otra", candidate=None))
    doc = document_graph(ENTITIES, [[DEGREE], [APPOINTMENT]])
    load(graph, client, doc)
    before = {r["entry"]: r["key"] for r in graph.run(
        "MATCH (e:Entity)-[m:MENTIONED_IN]->() RETURN m.entry_id AS entry, e.key AS key")}
    graph.run("MATCH (st:Statement) DETACH DELETE st")   # stopped before writing them
    judged = len(client.calls)
    again = load(graph, client, doc)
    assert again.statements == 2 and len(client.calls) == judged
    after = {r["entry"]: r["key"] for r in graph.run(
        "MATCH (e:Entity)-[m:MENTIONED_IN]->() RETURN m.entry_id AS entry, e.key AS key")}
    assert after == before
    [n] = graph.run("MATCH (e:Entity) RETURN count(e) AS n")
    assert n["n"] == 4
