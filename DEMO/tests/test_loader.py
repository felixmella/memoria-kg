"""What the aligned load writes: one Statement per distinct triple, identified by the triple."""

import pytest

from graph.aligner import EntityAligner, PredicateAligner
from graph.loader import build_rows, load_document_aligned

from tests.support import FakeClient, FakeConn, document, merge_into_top

DGIC = ("Dirección General de Informaciones y Cultura", "ORG")


def graph_conn(existing=0, lost=0):
    """A graph that reports `existing` of the incoming statements as already present, and
    writes all the others except `lost`."""
    return FakeConn({
        "WHERE st.id IN $ids": [{"n": existing}],
        "CREATE (st:Statement": lambda p: [{"written": len(p["rows"]) - existing - lost}],
    })


def load(doc, client, conn):
    entities = EntityAligner(conn, client, judge_model="judge")
    predicates = PredicateAligner(conn, client, judge_model="judge", embed_model="embed")
    return load_document_aligned(conn, doc, doc.source.article_id, entities, predicates,
                                 client, embed_model="embed")


def written(conn):
    [params] = conn.params_of("CREATE (st:Statement")
    return params["rows"]


def test_triples_whose_objects_merge_stay_two_statements():
    # build-01: both objects were merged into one entity, the two statements got one id,
    # and MERGE kept only the first.
    doc = document([[(DGIC, "promoció", ("actividades turísticas", "OTHER")),
                     (DGIC, "promoció", ("actividades culturales", "OTHER"))]])
    client = FakeClient(merge_into_top)
    client.place("actividades culturales", "actividades turísticas", 0.8)
    conn = graph_conn()
    result = load(doc, client, conn)
    rows = written(conn)
    assert rows[0]["obj_key"] == rows[1]["obj_key"]
    assert rows[0]["stmt_id"] != rows[1]["stmt_id"]
    assert (result.statements, result.duplicates) == (2, 0)


def test_a_triple_emitted_twice_is_written_once():
    triple = (DGIC, "promoció", ("actividades turísticas", "OTHER"))
    conn = graph_conn()
    result = load(document([[triple, triple]]), FakeClient(), conn)
    assert len(written(conn)) == 1
    assert (result.statements, result.duplicates) == (1, 1)


def test_a_triple_has_the_same_id_in_both_load_paths():
    doc = document([[(DGIC, "fue fundada en", ("Santiago", "PLACE"))]])
    conn = graph_conn()
    load(doc, FakeClient(), conn)
    assert written(conn)[0]["stmt_id"] == build_rows(doc, doc.source.article_id)[0]["stmt_id"]


def test_statements_already_in_the_graph_are_counted_not_rewritten():
    doc = document([[(DGIC, "fue fundada en", ("Santiago", "PLACE"))]])
    result = load(doc, FakeClient(), graph_conn(existing=1))
    assert (result.statements, result.existing) == (0, 1)


def test_a_statement_that_matches_no_node_is_an_error_not_a_silent_loss():
    doc = document([[(DGIC, "fue fundada en", ("Santiago", "PLACE"))]])
    with pytest.raises(RuntimeError, match="1 lost"):
        load(doc, FakeClient(), graph_conn(lost=1))


def test_a_statement_records_what_was_aligned_and_how():
    doc = document([[(("Juan Antonio Ríos", "PERSON"), "nació en", ("Cañete", "PLACE"))],
                    [(("Juan Antonio Ríos", "PERSON"), "falleció", None)]])
    conn = graph_conn()
    load(doc, FakeClient(), conn)
    born, died = (row["st"] for row in written(conn))
    assert (born["subject_name"], born["subject_type"]) == ("Juan Antonio Ríos", "PERSON")
    assert (born["object_name"], born["object_type"]) == ("Cañete", "PLACE")
    assert (born["subject_route"], born["object_route"]) == ("new:empty-graph",
                                                            "new:below-threshold")
    assert born["predicate_route"] == "new:empty-graph"
    assert died["subject_route"] == "exact" and died["object_route"] is None
    assert born["alignment_anomalies"] is None


def test_a_subject_and_object_merged_into_one_entity_are_flagged():
    # build-01: "Fernandito" was rightly merged into Antonio Fernández, which turned the
    # nickname statement into "Antonio Fernández era apodado Antonio Fernández".
    doc = document([[(("Antonio Fernández", "PERSON"), "era apodado", ("Fernandito", "OTHER"))]])
    client = FakeClient(merge_into_top)
    client.place("Fernandito", "Antonio Fernández", 0.66)
    conn = graph_conn()
    load(doc, client, conn)
    [row] = written(conn)
    assert row["subj_key"] == row["obj_key"]
    assert row["st"]["alignment_anomalies"] == [
        "subject 'Antonio Fernández' and object 'Fernandito' were aligned to the same entity"
    ]
