"""Alignment routes: when the judge is asked, and what its answers do to the graph.

The cases come from build-01, where they went wrong.
"""

import pytest

from graph.aligner import (
    JUDGE_ATTEMPTS, CanonicalDef, EntityAligner, JudgeDecision, PredicateAligner,
    PredJudgeDecision,
)

from tests.support import FakeClient, FakeConn
from tests.test_extraction import FAILURES

BRONZE = "medalla de bronce en boxeo en las Olimpiadas de Melbourne"
SILVER = "medalla de plata en boxeo en las Olimpiadas de Melbourne"


def entity_aligner(client, conn=None):
    return EntityAligner(conn or FakeConn(), client, judge_model="judge")


def predicate_aligner(client, conn=None):
    return PredicateAligner(conn or FakeConn(), client, judge_model="judge",
                            embed_model="embed")


def align_entity(aligner, client, name, etype="OTHER"):
    return aligner.align(name, etype, "", client.vector(name), sentence="Una oración.").key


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
    client = FakeClient(answers(
        PredJudgeDecision(relation="none", match_key=None, reason="otra dirección")))
    client.place(active, passive, 0.95)
    p = predicate_aligner(client)
    p.align(passive, client.vector(passive))
    p.align(active, client.vector(active))
    assert len(client.calls) == 1


def test_an_inverse_predicate_is_kept_apart_and_linked():
    # build-01 merged "venciendo la candidatura interna de" into "pierde las elecciones
    # internas ante", so Ríos's win read as his defeat. The judge's own reason said "inversa".
    lose = "pierde las elecciones internas ante"
    win = "venciendo la candidatura interna de"
    client = FakeClient()
    client.place(win, lose, 0.72)
    conn = FakeConn()
    p = predicate_aligner(client, conn)
    lose_key = p.align(lose, client.vector(lose)).key
    client.answer = answers(PredJudgeDecision(relation="inverse", match_key=lose_key,
                                              reason="relación inversa"))
    win_key = p.align(win, client.vector(win)).key
    assert win_key != lose_key
    assert p.stats["judge_inverse"] == 1
    created = conn.params_of("MERGE (p:Predicate")
    assert [c["inverse_of"] for c in created] == [None, lose_key]


def test_a_same_relation_predicate_is_merged():
    client = FakeClient()
    client.place("asume como", "asumió como", 0.8)
    p = predicate_aligner(client)
    key = p.align("asumió como", client.vector("asumió como")).key
    client.answer = answers(PredJudgeDecision(relation="same", match_key=key, reason="tiempo"))
    assert p.align("asume como", client.vector("asume como")).key == key


def test_a_key_given_with_relation_none_is_not_a_match():
    client = FakeClient()
    client.place("murió en", "nació en", 0.8)
    p = predicate_aligner(client)
    key = p.align("nació en", client.vector("nació en")).key
    client.answer = answers(PredJudgeDecision(relation="none", match_key=key, reason="opuestas"))
    assert p.align("murió en", client.vector("murió en")).key != key


def test_the_predicate_judge_sees_the_arguments_of_both_sides():
    lose = "pierde las elecciones internas ante"
    win = "venciendo la candidatura interna de"
    client = FakeClient(answers(PredJudgeDecision(relation="none", match_key=None, reason="-")))
    client.place(win, lose, 0.72)
    p = predicate_aligner(client)
    p.align(lose, client.vector(lose), subject=("Gabriel González Videla", "PERSON"),
            obj=("Juan Antonio Ríos", "PERSON"))
    p.align(win, client.vector(win), subject=("Juan Antonio Ríos", "PERSON"),
            obj=("Gabriel González Videla", "PERSON"), sentence="Es elegido candidato.")
    [prompt] = client.prompts()
    assert ("en: Juan Antonio Ríos (PERSON) — venciendo la candidatura interna de — "
            "Gabriel González Videla (PERSON)") in prompt
    assert "oración: «Es elegido candidato.»" in prompt
    assert ("ej: Gabriel González Videla (PERSON) — pierde las elecciones internas ante — "
            "Juan Antonio Ríos (PERSON)") in prompt


def test_examples_of_predicates_from_earlier_loads_come_from_the_graph():
    stored = {"key": "p_old", "label": "fallecer", "members": ["falleció en"],
              "emb": FakeClient().vector("falleció en").tolist()}
    conn = FakeConn({
        "MATCH (p:Predicate) WHERE p.embedding": [stored],
        "HAS_PREDICATE": lambda params: [
            {"key": "p_old", "ex": ["Pedro Aguirre Cerda (PERSON) — falleció en — Santiago (PLACE)"]}
        ],
    })
    client = FakeClient(answers(PredJudgeDecision(relation="same", match_key="p_old", reason="-")))
    client.place("fallece en", "falleció en", 0.8)
    p = predicate_aligner(client, conn)
    assert p.align("fallece en", client.vector("fallece en"),
                   subject=("Juan Antonio Ríos", "PERSON"), obj=("Santiago", "PLACE")).key == "p_old"
    assert "ej: Pedro Aguirre Cerda (PERSON) — falleció en — Santiago (PLACE)" in client.prompts()[0]


def test_a_resolution_says_how_it_was_reached():
    client = FakeClient()
    a = entity_aligner(client)
    first = a.align("Corporación de Fomento de la Producción", "ORG", "",
                    client.vector("Corporación de Fomento de la Producción"))
    assert (first.route, first.score) == ("new:empty-graph", None)
    client.answer = answers(JudgeDecision(match_key=first.key, reason="sigla"))
    client.place("CORFO", "Corporación de Fomento de la Producción", 0.6)
    merged = a.align("CORFO", "ORG", "", client.vector("CORFO"))
    assert (merged.key, merged.route, merged.score) == (first.key, "judge:match", 0.6)
    again = a.align("CORFO", "ORG", "", client.vector("CORFO"))
    assert (again.route, again.score) == ("exact", None)


def test_the_working_set_grows_past_its_initial_capacity():
    client = FakeClient()
    a = entity_aligner(client)
    keys = [align_entity(a, client, f"Entidad número {i}") for i in range(200)]
    assert len(set(keys)) == 200 and a.vectors.n == 200
    assert align_entity(a, client, "Entidad número 150") == keys[150]  # exact, still found
    nearest = a._candidates(client.vector("Entidad número 199"))[0]
    assert nearest["key"] == keys[199] and round(nearest["score"], 4) == 1.0


def test_redefinition_relabels_a_merged_predicate_and_its_vector():
    client = FakeClient()
    client.place("asume como", "asumió como", 0.8)
    conn = FakeConn({"WHERE p.key IN $keys AND size(p.members)": lambda params: [
        {"key": params["keys"][0], "members": ["asumió como", "asume como"]}]})
    p = predicate_aligner(client, conn)
    key = p.align("asumió como", client.vector("asumió como")).key
    client.answer = answers(PredJudgeDecision(relation="same", match_key=key, reason="-"),
                            CanonicalDef(label="asumir un cargo", definition="..."))
    p.align("asume como", client.vector("asume como"))
    assert p.redefine() == [key] and p.dirty == set()
    assert p.labels[p.index[key]] == "asumir un cargo"
    # A later mention is compared against the new label's embedding.
    top = p._candidates(client.vector("asumir un cargo"))[0]
    assert top["key"] == key and round(top["score"], 4) == 1.0



# ---- a judge that fails ----
# In build-deepinfra-01 one predicate-judge call in about seven ran to the output limit, and
# each one aborted the load of its document.

# A connection error is the endpoint's, not the judgment's: see the tests below.
JUDGMENT_FAILURES = [e for e in FAILURES if e != "api_error"]


@pytest.mark.parametrize("error", JUDGMENT_FAILURES)
def test_a_failed_entity_judgment_creates_a_new_entity_and_says_so(error):
    client = FakeClient(lambda response_format, messages: FAILURES[error])
    client.place(SILVER, BRONZE, 0.9)
    a = entity_aligner(client)
    bronze = align_entity(a, client, BRONZE)
    silver = a.align(SILVER, "OTHER", "", client.vector(SILVER))
    assert silver.key != bronze and silver.route == "judge:error"
    assert len(client.calls) == JUDGE_ATTEMPTS and a.stats["judge_errors"] == 1


def test_a_judgment_that_fails_once_is_asked_again():
    client = FakeClient(answers(FAILURES["length"], JudgeDecision(match_key=None, reason="-")))
    client.place(SILVER, BRONZE, 0.9)
    a = entity_aligner(client)
    align_entity(a, client, BRONZE)
    assert a.align(SILVER, "OTHER", "", client.vector(SILVER)).route == "judge:new"
    assert a.stats["judge_errors"] == 0


@pytest.mark.parametrize("error", JUDGMENT_FAILURES)
def test_a_failed_predicate_judgment_creates_a_new_predicate_and_says_so(error):
    client = FakeClient(lambda response_format, messages: FAILURES[error])
    client.place("es nombrado", "fue nombrado", 0.9)
    p = predicate_aligner(client)
    first = p.align("fue nombrado", client.vector("fue nombrado"))
    second = p.align("es nombrado", client.vector("es nombrado"))
    assert second.key != first.key and second.route == "judge:error"
    assert p.stats["judge_errors"] == 1


def test_a_failed_redefinition_keeps_the_label_and_stays_pending():
    def answer(response_format, messages):
        if response_format is CanonicalDef:
            return FAILURES["length"]
        return PredJudgeDecision(relation="same", match_key=first.key, reason="-")

    client = FakeClient(answer)
    client.place("es nombrado", "fue nombrado", 0.9)
    conn = FakeConn({"size(p.members) > 1": lambda params: [
        {"key": k, "members": ["fue nombrado", "es nombrado"]} for k in params["keys"]]})
    p = predicate_aligner(client, conn)
    first = p.align("fue nombrado", client.vector("fue nombrado"))
    p.align("es nombrado", client.vector("es nombrado"))
    assert p.redefine() == []
    assert p.dirty == {first.key} and p.stats["redefine_errors"] == 1
    assert p.labels[p.index[first.key]] == "fue nombrado"


def test_an_endpoint_that_cannot_be_reached_stops_the_decision_instead_of_recording_one():
    from graph.aligner import EndpointUnreachable

    client = FakeClient(lambda response_format, messages: FAILURES["api_error"])
    client.place(SILVER, BRONZE, 0.9)
    a = entity_aligner(client)
    align_entity(a, client, BRONZE)
    with pytest.raises(EndpointUnreachable, match="APIConnectionError"):
        a.align(SILVER, "OTHER", "", client.vector(SILVER))
    assert len(client.calls) == JUDGE_ATTEMPTS and a.stats["judge_errors"] == 0


@pytest.mark.parametrize("detail, endpoint", [
    ("APIConnectionError: Connection error.", True),
    ("APITimeoutError: Request timed out.", True),
    ("RateLimitError: Error code: 429", True),
    ("InternalServerError: Error code: 503", True),
    ("APIStatusError: Error code: 402 - insufficient balance", True),
    ("BadRequestError: Error code: 400 - schema", False),
    ("UnprocessableEntityError: Error code: 422", False),
])
def test_which_api_failures_are_the_endpoints(detail, endpoint):
    from types import SimpleNamespace

    from graph.aligner import _endpoint_failure

    assert _endpoint_failure(SimpleNamespace(error="api_error", detail=detail)) is endpoint
    assert not _endpoint_failure(SimpleNamespace(error="length", detail=detail))
