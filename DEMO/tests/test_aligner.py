"""Alignment routes: when the judge is asked, and what its answers do to the graph.

The cases come from build-01, where they went wrong.
"""

from graph.aligner import EntityAligner, JudgeDecision, PredicateAligner

from tests.support import FakeClient, FakeConn

BRONZE = "medalla de bronce en boxeo en las Olimpiadas de Melbourne"
SILVER = "medalla de plata en boxeo en las Olimpiadas de Melbourne"


def entity_aligner(client, conn=None):
    return EntityAligner(conn or FakeConn(), client, judge_model="judge")


def predicate_aligner(client, conn=None):
    return PredicateAligner(conn or FakeConn(), client, judge_model="judge",
                            embed_model="embed")


def align_entity(aligner, client, name, etype="OTHER"):
    return aligner.align(name, etype, "", client.vector(name), sentence="Una oración.")


def answers(*decisions):
    """A judge that gives these answers in order."""
    queue = list(decisions)
    return lambda response_format, messages: queue.pop(0)


# ---- entities ----

def test_identical_name_and_type_resolves_without_the_judge():
    client = FakeClient()
    a = entity_aligner(client)
    first = align_entity(a, client, "Pedro Aguirre Cerda", "PERSON")
    again = align_entity(a, client, "Pedro Aguirre Cerda", "PERSON")
    assert first == again
    assert client.calls == [] and a.stats["exact"] == 1


def test_unrelated_name_is_created_without_the_judge():
    client = FakeClient()
    a = entity_aligner(client)
    assert align_entity(a, client, "La Serena") != align_entity(a, client, "Partido Radical")
    assert client.calls == []


def test_near_identical_names_always_go_to_the_judge():
    # build-01 merged the silver medal into the bronze one at cosine 0.948 without asking.
    client = FakeClient(answers(JudgeDecision(match_key=None, reason="otra medalla")))
    client.place(SILVER, BRONZE, 0.99)
    a = entity_aligner(client)
    bronze = align_entity(a, client, BRONZE)
    silver = align_entity(a, client, SILVER)
    assert bronze != silver
    assert len(client.calls) == 1


def test_same_name_of_another_type_goes_to_the_judge():
    client = FakeClient(answers(JudgeDecision(match_key=None, reason="distinto")))
    a = entity_aligner(client)
    align_entity(a, client, "Congreso Termal", "ORG")
    align_entity(a, client, "Congreso Termal", "EVENT")
    assert len(client.calls) == 1


def test_a_judged_match_is_remembered_as_an_alias():
    client = FakeClient()
    a = entity_aligner(client)
    full = align_entity(a, client, "Corporación de Fomento de la Producción", "ORG")
    client.answer = answers(JudgeDecision(match_key=full, reason="sigla"))
    client.place("CORFO", "Corporación de Fomento de la Producción", 0.6)
    assert align_entity(a, client, "CORFO", "ORG") == full
    assert align_entity(a, client, "CORFO", "ORG") == full
    assert len(client.calls) == 1


def test_a_key_the_judge_invents_is_not_a_match():
    client = FakeClient(answers(JudgeDecision(match_key="e_invented", reason="?")))
    client.place("Valparaíso", "Valparaíso, Chile", 0.9)
    a = entity_aligner(client)
    port = align_entity(a, client, "Valparaíso, Chile", "PLACE")
    assert align_entity(a, client, "Valparaíso", "PLACE") not in (port, "e_invented")


# ---- predicates ----

def test_near_identical_predicates_always_go_to_the_judge():
    # build-01 merged active "nombra" into passive "es nombrado" at 0.909 without asking.
    passive = "es nombrado encargado de negocios y cónsul general en"
    active = "nombra encargado de negocios y cónsul general en"
    client = FakeClient(answers(None))
    client.place(active, passive, 0.95)
    p = predicate_aligner(client)
    p.align(passive, client.vector(passive))
    p.align(active, client.vector(active))
    assert len(client.calls) == 1
