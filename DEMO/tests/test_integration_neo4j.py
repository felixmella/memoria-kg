"""The aligned load against a real Neo4j, with the fake OpenAI client.

What the fakes cannot check: that the Cypher does what the Python around it assumes. Runs
only when the throwaway test database is up, and is skipped otherwise:

    docker compose --profile test up -d neo4j-test

It wipes that database before every test, so it refuses any other.
"""

import os
import re

import pytest

from graph.aligner import EntityAligner, JudgeDecision, PredicateAligner, PredJudgeDecision
from graph.connection import Neo4jConnection
from graph.loader import load_document_aligned
from graph.model import ensure_constraints, ensure_vector_indexes

from tests.support import DIM, FakeClient, document, merge_into_top

URI = os.environ.get("NEO4J_TEST_URI", "bolt://localhost:7688")
PASSWORD = os.environ.get("NEO4J_TEST_PASSWORD", "testpassword")

PERSON = ("Juan Antonio Ríos", "PERSON")
RIVAL = ("Gabriel González Videla", "PERSON")


@pytest.fixture(scope="module")
def conn():
    if URI.endswith(":7687") or URI in {os.environ.get("NEO4J_LOCAL_URI"),
                                         os.environ.get("NEO4J_URI")}:
        pytest.skip(f"refusing to wipe {URI}: not the test database")
    try:
        c = Neo4jConnection(URI, "neo4j", PASSWORD)
        c.verify()
    except Exception:
        pytest.skip("test Neo4j is not running: docker compose --profile test up -d neo4j-test")
    yield c
    c.close()


@pytest.fixture
def graph(conn):
    conn.run("MATCH (n) DETACH DELETE n")
    ensure_constraints(conn)
    ensure_vector_indexes(conn, dim=DIM)
    return conn


def load(graph, client, doc):
    """One aligned load, with aligners built fresh from the graph as load.py builds them."""
    entities = EntityAligner(graph, client, judge_model="judge")
    predicates = PredicateAligner(graph, client, judge_model="judge", embed_model="embed")
    return load_document_aligned(graph, doc, doc.source.article_id, entities, predicates,
                                 client, embed_model="embed")


def test_a_load_and_its_reload(graph):
    dgic = ("Dirección General de Informaciones y Cultura", "ORG")
    doc = document([[(dgic, "promoció", ("actividades turísticas", "OTHER")),
                     (dgic, "promoció", ("actividades culturales", "OTHER"))],
                    [(dgic, "fue fundada", None)]])
    client = FakeClient(merge_into_top)
    client.place("actividades culturales", "actividades turísticas", 0.8)

    assert load(graph, client, doc).statements == 3
    assert load(graph, client, doc).existing == 3
    [shape] = graph.run(
        "MATCH (st:Statement) "
        "RETURN count(st) AS n, "
        "all(s IN collect(COUNT { (st)-[:SUBJECT]->() }) WHERE s = 1) AS one_subject, "
        "all(s IN collect(COUNT { (st)-[:HAS_PREDICATE]->() }) WHERE s = 1) AS one_predicate, "
        "all(s IN collect(COUNT { (st)-[:FROM]->() }) WHERE s = 1) AS one_source, "
        "sum(COUNT { (st)-[:OBJECT]->() }) AS objects"
    )
    assert shape == {"n": 3, "one_subject": True, "one_predicate": True, "one_source": True,
                     "objects": 2}


def test_statement_alignment_fields_are_stored(graph):
    client = FakeClient()
    load(graph, client, document([[(PERSON, "nació en", ("Cañete", "PLACE"))]]))
    [st] = graph.run("MATCH (st:Statement) RETURN st {.*} AS st")
    st = st["st"]
    assert (st["subject_name"], st["object_type"]) == ("Juan Antonio Ríos", "PLACE")
    assert st["subject_route"] == "new:empty-graph"
    assert "alignment_anomalies" not in st  # null properties are not stored


def test_predicate_examples_are_read_back_from_an_earlier_load(graph):
    client = FakeClient(lambda fmt, messages: PredJudgeDecision(
        relation="none", match_key=None, reason="-"))
    load(graph, client, document([[(RIVAL, "falleció en", ("Santiago", "PLACE"))]]))
    client.place("fallece en", "falleció en", 0.8)
    load(graph, client, document([[(PERSON, "fallece en", ("Santiago", "PLACE"))]],
                                 doc_id="Otro (1888-1946)"))
    [prompt] = [p for p in client.prompts() if "PREDICADO ENTRANTE" in p]
    assert "ej: Gabriel González Videla (PERSON) — falleció en — Santiago (PLACE)" in prompt


def test_an_inverse_predicate_is_stored_with_its_link(graph):
    def judge(response_format, messages):
        key = re.search(r"key=(\S+)", messages[-1]["content"]).group(1)
        if response_format is PredJudgeDecision:
            return PredJudgeDecision(relation="inverse", match_key=key, reason="inversa")
        return JudgeDecision(match_key=None, reason="-")

    client = FakeClient(judge)
    lose, win = "pierde las elecciones internas ante", "venciendo la candidatura interna de"
    client.place(win, lose, 0.72)
    load(graph, client, document([[(RIVAL, lose, PERSON)], [(PERSON, win, RIVAL)]]))
    rows = graph.run("MATCH (p:Predicate) RETURN p.label AS label, p.key AS key, "
                     "p.inverse_of AS inverse_of")
    by_label = {r["label"]: r for r in rows}
    assert by_label[win]["inverse_of"] == by_label[lose]["key"]
    assert by_label[lose]["inverse_of"] is None


def test_a_snapshot_round_trip_reproduces_the_graph(graph):
    from snapshot import export_graph, import_graph

    client = FakeClient()
    load(graph, client, document([[(PERSON, "nació en", ("Cañete", "PLACE"))],
                                  [(PERSON, "falleció", None)]]))
    before = export_graph(graph)
    graph.run("MATCH (n) DETACH DELETE n")
    import_graph(graph, before)
    after = export_graph(graph)

    def nodes(snap):  # export order is not defined; sort each label by its unique key
        return {label: sorted(rows, key=lambda r: r[snap["keys"][label]])
                for label, rows in snap["nodes"].items()}

    def rels(snap):
        return sorted(snap["relationships"], key=lambda r: (r["type"], r["start"], r["end"]))

    assert after["counts"] == before["counts"]
    assert nodes(after) == nodes(before) and rels(after) == rels(before)
