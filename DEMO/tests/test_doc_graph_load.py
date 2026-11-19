"""The graph side of the document graph: the vetoes against the wrong merges catalogued in
build-02, alignment per inventory entry, predicates matched through their members, and what
the loader writes."""

import re

import pytest

from graph.doc_aligner import (
    CanonicalLabel, EntryAligner, EntryJudgment, NormalizedPredicateAligner, PredicateJudgment,
    veto,
)
from graph.doc_loader import load_document_graph, signature_of, loadable_arguments, statement_id

from tests.support import FakeClient, FakeConn, document_graph
from tests.test_extraction import FAILURES

PAC = "Pedro Aguirre Cerda"
JAR = "Juan Antonio Ríos"

# ---- vetoes (plan, section 10.1) ----

BLOCKED = [
    ("elecciones presidenciales de Chile de 1946", "EVENT",
     "elección presidencial de Chile de 1938", "EVENT", "number"),
    ("Partido Radical", "ORG",
     "tres administraciones sucesivas encabezadas por el Partido Radical", "OTHER", "complement"),
    ("Ariosto Herrera", "PERSON", "Intento de golpe de Estado del 25 de agosto de 1939", "EVENT",
     "type"),
    ("Carlos Dávila", "PERSON", "nueva Junta de Gobierno presidida por Carlos Dávila", "ORG",
     "type"),
    ("gobierno de Juan Antonio Ríos", "EVENT", JAR, "PERSON", "type"),
    ("política del antecesor de Juan Antonio Ríos", "OTHER", JAR, "PERSON", "complement"),
    ("gobierno de Carlos Ibáñez del Campo", "EVENT", "Carlos Ibáñez del Campo", "PERSON", "type"),
    ("figura de Pedro Aguirre Cerda", "OTHER", PAC, "PERSON", "complement"),
    ("carrera política de Pedro Aguirre Cerda", "OTHER", PAC, "PERSON", "complement"),
    ("popularidad de Estanislao Loayza", "OTHER", "Estanislao Loayza", "PERSON", "complement"),
    ("victoria de Antonio Fernández", "EVENT", "Antonio Fernández", "PERSON", "type"),
    ("boxeo chileno", "OTHER", "logros internacionales del boxeo chileno", "OTHER", "complement"),
    ("Universidad de Chile", "ORG", "Chile", "PLACE", "complement"),
]
LEFT_TO_THE_JUDGE = [
    # Right merges of build-02, which a veto must not block...
    ("Corporación de Fomento a la Producción", "ORG",
     "Corporación de Fomento de la Producción", "ORG"),
    ("Valparaíso", "PLACE", "Valparaíso, Chile", "PLACE"),
    ("Pocuro, cerca de Los Andes, Chile", "PLACE", "Pocuro", "PLACE"),
    ("Ministro del Interior", "ROLE", "Ministro del Interior de Chile", "ROLE"),
    ("Ley N.º 7368", "WORK", "ley Nº 7.368", "WORK"),
    ("nueva Constitución de Chile de 1925", "WORK",
     "Constitución Política de Chile de 1925", "WORK"),
    ("elecciones parlamentarias de Chile de 1949", "EVENT",
     "elecciones parlamentarias de Chile de marzo de 1949", "EVENT"),
    ('Ciudad del Niño "Presidente Ríos"', "PLACE", "Ciudad del Niño", "ORG"),
    ("Fernandito", "OTHER", "Antonio Fernández", "PERSON"),
    ("Winnipeg", "WORK", "Winnipeg", "OTHER"),
    ("Congreso Termal", "EVENT", "Congreso Termal", "ORG"),
    ("Comisión Consultiva", "ORG", "Comisión Consultiva de 1925", "ORG"),
    # ...and wrong ones no rule decides: these are the judge's to tell apart.
    ("Premio Nacional de Literatura", "WORK", "Premio Nobel de Literatura", "WORK"),
    ("gobierno de Gabriel González Videla", "ORG", "gobierno de Pedro Aguirre Cerda", "EVENT"),
    ("Congreso Nacional de Chile", "ORG", "Congreso Pleno de Chile", "ORG"),
]


@pytest.mark.parametrize("name, etype, other, other_type, rule", BLOCKED,
                         ids=[b[0] for b in BLOCKED])
def test_a_veto_blocks_a_catalogued_wrong_merge_in_both_directions(name, etype, other,
                                                                   other_type, rule):
    assert veto(name, etype, other, other_type) == rule
    assert veto(other, other_type, name, etype) == rule


@pytest.mark.parametrize("name, etype, other, other_type", LEFT_TO_THE_JUDGE,
                         ids=[b[0] for b in LEFT_TO_THE_JUDGE])
def test_a_veto_leaves_the_rest_to_the_judge(name, etype, other, other_type):
    assert veto(name, etype, other, other_type) is None
    assert veto(other, other_type, name, etype) is None


# ---- entities ----

def answers(*decisions):
    queue = list(decisions)
    return lambda response_format, messages: queue.pop(0)


def entry_aligner(client, conn=None):
    return EntryAligner(conn or FakeConn(), client, judge_model="judge")


def align(aligner, client, name, etype="ORG", **options):
    return aligner.align_entry(name, etype, client.vector(name), **options)


def test_an_entry_with_a_known_name_and_type_is_resolved_without_the_judge():
    client = FakeClient()
    a = entry_aligner(client)
    first, again = align(a, client, PAC, "PERSON"), align(a, client, PAC, "PERSON")
    assert first.key == again.key and (first.route, again.route) == ("new:empty-graph", "exact")
    assert client.calls == []


def test_an_entry_is_not_compared_with_what_its_own_document_created():
    client = FakeClient()
    client.place("Partido Radical de Chile", "Partido Radical", 0.9)
    a = entry_aligner(client)
    radical = align(a, client, "Partido Radical")
    other = align(a, client, "Partido Radical de Chile", exclude={radical.key})
    assert other.key != radical.key and other.route == "new:no-candidates"
    assert client.calls == []


def test_the_judge_answers_with_the_number_of_a_candidate():
    client = FakeClient(answers(EntryJudgment(reason="el mismo partido", candidate=1)))
    client.place("Partido Radical de Chile", "Partido Radical", 0.9)
    a = entry_aligner(client)
    radical = align(a, client, "Partido Radical")
    merged = align(a, client, "Partido Radical de Chile", forms=["los radicales"],
                   description="Partido político chileno.",
                   statements=["fundar {objeto: Partido Radical de Chile}, 1863"])
    assert (merged.key, merged.route, merged.score) == (radical.key, "judge:match", 0.9)
    assert (merged.candidate, merged.reason) == ("Partido Radical", "el mismo partido")
    [prompt] = client.prompts()
    assert "1. Partido Radical · ORG · sim 0.90" in prompt
    assert 'formas: "los radicales"' in prompt and "descripción: Partido político" in prompt
    assert "- fundar {objeto: Partido Radical de Chile}, 1863" in prompt
    # The merged name is now known: no second judgment.
    assert align(a, client, "Partido Radical de Chile").route == "exact"


@pytest.mark.parametrize("candidate, route", [(None, "judge:new"), (7, "judge:invalid-key")])
def test_no_candidate_or_a_number_that_was_not_offered_creates_a_new_entity(candidate, route):
    client = FakeClient(answers(EntryJudgment(reason="-", candidate=candidate)))
    client.place("Partido Radical Socialista", "Partido Radical", 0.9)
    a = entry_aligner(client)
    radical = align(a, client, "Partido Radical")
    other = align(a, client, "Partido Radical Socialista")
    assert other.key != radical.key and other.route == route
    assert other.candidate == "Partido Radical"   # what it was kept apart from


def test_a_vetoed_candidate_is_not_shown_to_the_judge():
    client = FakeClient()
    government = "gobierno de Juan Antonio Ríos"
    client.place(government, JAR, 0.9)
    a = entry_aligner(client)
    person = align(a, client, JAR, "PERSON")
    period = align(a, client, government, "EVENT")
    assert period.key != person.key
    assert (period.route, period.candidate, period.score) == ("veto:type", JAR, 0.9)
    assert client.calls == [] and a.stats["vetoed"] == 1


def test_the_judge_decides_among_the_candidates_no_veto_removed():
    client = FakeClient(answers(EntryJudgment(reason="el mismo período", candidate=1)))
    government, period = "gobierno de Juan Antonio Ríos", "período de gobierno de Ríos"
    client.place(government, JAR, 0.9)
    client.place(period, government, 0.85)
    a = entry_aligner(client)
    align(a, client, JAR, "PERSON")
    first = align(a, client, government, "EVENT")
    second = align(a, client, period, "EVENT")
    assert second.key == first.key and second.route == "judge:match"
    [prompt] = client.prompts()
    assert "1. gobierno de Juan Antonio Ríos · EVENT" in prompt
    assert "Juan Antonio Ríos · PERSON" not in prompt.split("CANDIDATOS")[1]


def test_a_failed_judgment_creates_a_new_entity():
    client = FakeClient(lambda fmt, messages: FAILURES["length"])
    client.place("Partido Radical de Chile", "Partido Radical", 0.9)
    a = entry_aligner(client)
    radical = align(a, client, "Partido Radical")
    other = align(a, client, "Partido Radical de Chile")
    assert other.key != radical.key and other.route == "judge:error"
    assert "length" in other.reason and a.stats["judge_errors"] == 1


# ---- predicates ----

def predicate_aligner(client, conn=None):
    return NormalizedPredicateAligner(conn or FakeConn(), client, judge_model="judge",
                                      embed_model="embed")


def align_predicate(aligner, client, predicate, **options):
    return aligner.align(predicate, client.vector(predicate), **options)


def same(n=1):
    return PredicateJudgment(reason="sinónimos", relation="same", candidate=n)


def test_a_normalized_predicate_seen_before_needs_no_judge():
    client = FakeClient()
    a = predicate_aligner(client)
    assert align_predicate(a, client, "nombrar").key == align_predicate(a, client, "nombrar").key
    assert client.calls == [] and a.stats["exact"] == 1


def test_the_judge_sees_signatures_and_examples_and_answers_with_a_number():
    client = FakeClient(answers(same()))
    client.place("morir", "fallecer", 0.8)
    a = predicate_aligner(client)
    first = align_predicate(a, client, "fallecer", signature=["sujeto→PERSON", "en→PLACE"],
                            examples=["fallecer {sujeto: A, en: Santiago}, 1941"])
    second = align_predicate(a, client, "morir", signature=["sujeto→PERSON"],
                             examples=["morir {sujeto: B}, 1946"])
    assert second.key == first.key and second.route == "judge:match"
    [prompt] = client.prompts()
    assert 'PREDICADO ENTRANTE: "morir"\n   firma: sujeto→PERSON\n   ej: morir {sujeto: B}' in prompt
    assert '1. "fallecer" · sim 0.80 · variantes: fallecer' in prompt
    assert "   firma: sujeto→PERSON, en→PLACE\n   ej: fallecer {sujeto: A, en: Santiago}" in prompt
    assert a.members[a.index[first.key]] == ["fallecer", "morir"]


def test_a_predicate_is_matched_through_the_nearest_member_of_a_canonical_one():
    client = FakeClient(answers(same(), same()))
    client.place("morir", "fallecer", 0.8)
    client.place("perecer", "morir", 0.8)     # near the second member, not the first
    a = predicate_aligner(client)
    first = align_predicate(a, client, "fallecer")
    align_predicate(a, client, "morir")
    third = align_predicate(a, client, "perecer")
    assert (third.key, third.route, third.score) == (first.key, "judge:match", 0.8)


def test_redefinition_changes_the_label_and_never_what_is_matched_against():
    def judge(response_format, messages):
        if response_format is CanonicalLabel:
            return CanonicalLabel(label="terminar la vida", definition="Dejar de vivir.")
        return same()
    client = FakeClient(judge)
    client.place("morir", "fallecer", 0.8)
    client.place("terminar un mandato", "terminar la vida", 0.9)  # near the label only
    conn = FakeConn()
    a = predicate_aligner(client, conn)
    first = align_predicate(a, client, "fallecer")
    align_predicate(a, client, "morir")
    assert a.redefine() == [first.key] and a.dirty == set()
    assert a.labels[a.index[first.key]] == "terminar la vida"
    [written] = conn.params_of("SET p.label")
    assert "emb" not in written
    # It records how many members the definition covers, so the next load leaves it alone.
    assert written["n"] == 2
    # The broad label attracts nothing: a predicate near it and far from every member is new.
    judged = len(client.calls)
    other = align_predicate(a, client, "terminar un mandato")
    assert other.key != first.key and other.route == "new:below-threshold"
    assert len(client.calls) == judged


def test_an_inverse_predicate_is_its_own_with_the_link_and_none_is_new():
    client = FakeClient(answers(
        PredicateJudgment(reason="conversas", relation="inverse", candidate=1),
        PredicateJudgment(reason="-", relation="none", candidate=None)))
    client.place("preceder", "suceder", 0.8)
    client.place("secundar", "suceder", 0.8)
    conn = FakeConn()
    a = predicate_aligner(client, conn)
    first = align_predicate(a, client, "suceder")
    inverse = align_predicate(a, client, "preceder")
    other = align_predicate(a, client, "secundar")
    assert len({first.key, inverse.key, other.key}) == 3
    assert (inverse.route, other.route) == ("judge:inverse", "judge:new")
    created = conn.params_of("MERGE (p:Predicate")
    assert [c["inverse_of"] for c in created] == [None, first.key, None]


# ---- the loader ----

ENTITIES = [("e1", PAC, "PERSON"), ("e2", "Universidad de Chile", "ORG"),
            ("e3", "Arturo Alessandri Palma", "PERSON"), ("e4", "Ministro del Interior", "ROLE"),
            ("e5", "Francia", "PLACE")]
DEGREE = ("titularse", [("sujeto", "e1"), ("de", '"abogado"'), ("de", "e2")])
APPOINTMENT = ("nombrar", [("sujeto", "e3"), ("objeto", "e1"), ("atributo", "e4")])
NO_ENTITY = ("ir en aumento", [("sujeto", '"la inflación"')])


def writing_conn():
    """A FakeConn that answers the statement query as Neo4j would when nothing is there."""
    return FakeConn({"CREATE (st:Statement": lambda p: [{
        "written": len(p["rows"]), "edges": sum(len(r["args"]) for r in p["rows"])}]})


def load(doc, client=None, conn=None):
    client, conn = client or FakeClient(), conn or writing_conn()
    result = load_document_graph(
        conn, doc, doc.source.article_id, entry_aligner(client, conn),
        predicate_aligner(client, conn), client, embed_model="embed", load_trace_id="trace-1")
    return result, conn


def test_a_statement_is_written_with_one_edge_per_entity_and_its_literals_on_the_node():
    result, conn = load(document_graph(ENTITIES, [[DEGREE], [APPOINTMENT, NO_ENTITY]]))
    assert result._asdict() == {"statements": 2, "existing": 0, "duplicates": 0, "skipped": 1,
                                "entries": 4, "merged_entries": 0}
    [written] = conn.params_of("CREATE (st:Statement")
    degree, appointment = written["rows"]
    assert [(a["role"], a["order"]) for a in degree["args"]] == [("sujeto", 0), ("de", 2)]
    assert [a["role"] for a in appointment["args"]] == ["sujeto", "objeto", "atributo"]
    st = degree["st"]
    assert (st["predicate"], st["literal_roles"], st["literal_values"]) == (
        "titularse", ["de"], ["abogado"])
    assert st["compact"] == ('titularse {sujeto: Pedro Aguirre Cerda, de: "abogado", '
                             "de: Universidad de Chile}")
    assert (st["schema_version"], st["doc_id"], st["sentence"], st["load_trace_id"]) == (
        3, "Doc (1900-1950)", "Oración número 0.", "trace-1")
    assert '"name": "Universidad de Chile"' in st["args_json"]


def test_only_the_entries_a_loaded_statement_cites_are_aligned_and_recorded():
    result, conn = load(document_graph(ENTITIES, [[DEGREE]]))
    [mentions] = conn.params_of("MERGE (e)-[m:MENTIONED_IN")
    assert [m["entry_id"] for m in mentions["rows"]] == ["e1", "e2"]
    record = mentions["rows"][0]["props"]
    assert (record["name"], record["type"], record["route"]) == (PAC, "PERSON", "new:empty-graph")
    assert mentions["doc_id"] == "Doc (1900-1950)"


def test_two_entries_of_a_document_that_land_on_one_entity_are_flagged():
    twice = [("e1", PAC, "PERSON"), ("e2", PAC, "PERSON"), ("e3", "Francia", "PLACE")]
    doc = document_graph(twice, [[("viajar", [("sujeto", "e1"), ("a", "e3")]),
                                  ("apoyar", [("sujeto", "e1"), ("objeto", "e2")])]])
    result, conn = load(doc)
    assert result.merged_entries == 2
    [mentions] = conn.params_of("MERGE (e)-[m:MENTIONED_IN")
    flags = [m["props"].get("alignment_anomalies") for m in mentions["rows"]]
    assert flags[0] == flags[1] and "same entity" in flags[0][0] and flags[2] is None
    [written] = conn.params_of("CREATE (st:Statement")
    assert [r["st"]["alignment_anomalies"] is not None for r in written["rows"]] == [False, True]


def test_a_statement_id_does_not_depend_on_the_local_ids_or_on_alignment():
    def ids(entities, statement):
        doc = document_graph(entities, [[statement]])
        entries = {e.id: e for e in doc.inventory}
        st = doc.statements[0]
        return statement_id(st, loadable_arguments(st, entries), "Doc")
    renumbered = [("e7", PAC, "PERSON"), ("e9", "Universidad de Chile", "ORG")]
    assert ids(ENTITIES, DEGREE) == ids(
        renumbered, ("titularse", [("sujeto", "e7"), ("de", '"abogado"'), ("de", "e9")]))
    assert ids(ENTITIES, DEGREE) != ids(
        ENTITIES, ("titularse", [("sujeto", "e1"), ("de", '"médico"'), ("de", "e2")]))


def test_a_signature_lists_each_role_with_the_type_of_its_argument():
    doc = document_graph(ENTITIES, [[DEGREE]])
    args = loadable_arguments(doc.statements[0], {e.id: e for e in doc.inventory})
    assert signature_of(args) == ["sujeto→PERSON", "de→LITERAL", "de→ORG"]


def test_an_argument_with_an_unknown_id_is_left_out_and_the_statement_still_loads():
    doc = document_graph(ENTITIES, [[("viajar", [("sujeto", "e1"), ("a", "e99")])]])
    result, conn = load(doc)
    [written] = conn.params_of("CREATE (st:Statement")
    assert result.statements == 1 and [a["role"] for a in written["rows"][0]["args"]] == ["sujeto"]


def test_a_load_that_loses_an_edge_fails_loudly():
    conn = FakeConn({"CREATE (st:Statement": lambda p: [{"written": 1, "edges": 1}]})
    with pytest.raises(RuntimeError, match="1 ARG edges created, 2 expected"):
        load(document_graph(ENTITIES, [[DEGREE]]), conn=conn)


# ---- the same corrections on the triple path ----

def corrected_load(doc, client, conn=None):
    from graph.doc_aligner import MentionAligner, RawPredicateAligner
    from graph.loader import load_document_aligned

    conn = conn or FakeConn({
        "WHERE st.id IN $ids": [{"n": 0}],
        "CREATE (st:Statement": lambda p: [{"written": len(p["rows"])}]})
    entities = MentionAligner(conn, client, judge_model="judge")
    predicates = RawPredicateAligner(conn, client, judge_model="judge", embed_model="embed")
    result = load_document_aligned(conn, doc, doc.source.article_id, entities, predicates,
                                   client, embed_model="embed")
    [params] = conn.params_of("CREATE (st:Statement")
    return result, params["rows"], entities, predicates


def test_a_vetoed_mention_of_a_triple_never_reaches_the_judge():
    from tests.support import document

    client = FakeClient()
    client.place("gobierno de Juan Antonio Ríos", JAR, 0.9)
    doc = document([[((JAR, "PERSON"), "asumió", None),
                     (("gobierno de Juan Antonio Ríos", "EVENT"), "terminó", None)]])
    result, rows, entities, _ = corrected_load(doc, client)
    assert result.statements == 2
    assert [r["st"]["subject_route"] for r in rows] == ["new:empty-graph", "veto:type"]
    assert rows[0]["subj_key"] != rows[1]["subj_key"]
    assert entities.stats["judged"] == 0 and entities.stats["vetoed"] == 1


def test_the_judges_of_the_triple_path_answer_with_a_number():
    from tests.support import document

    def judge(fmt, messages):
        if fmt is EntryJudgment:
            return EntryJudgment(reason="la misma", candidate=1)
        return PredicateJudgment(reason="sinónimos", relation="same", candidate=1)

    client = FakeClient(judge)
    client.place("Corporación de Fomento a la Producción",
                 "Corporación de Fomento de la Producción", 0.95)
    client.place("fue designado", "fue nombrado", 0.8)
    doc = document([[((PAC, "PERSON"), "fue nombrado",
                      ("Corporación de Fomento de la Producción", "ORG"))],
                    [((PAC, "PERSON"), "fue designado",
                      ("Corporación de Fomento a la Producción", "ORG"))]])
    _, rows, _, predicates = corrected_load(doc, client)
    assert rows[0]["obj_key"] == rows[1]["obj_key"]
    assert rows[1]["st"]["object_route"] == "judge:match"
    assert rows[0]["pred_key"] == rows[1]["pred_key"]
    assert rows[1]["st"]["predicate_route"] == "judge:match"
    # One vector per member: the label can change without moving what is matched.
    assert len(predicates._row_keys) == 2
    entity_prompt, predicate_prompt = client.prompts()
    assert "1. Corporación de Fomento de la Producción · ORG" in entity_prompt
    assert "key=" not in entity_prompt + predicate_prompt
    assert "firma: sujeto→PERSON, objeto→ORG" in predicate_prompt
    assert "ej: Pedro Aguirre Cerda (PERSON) — fue nombrado — " in predicate_prompt


def test_a_document_graph_already_in_the_graph_is_recognized_for_resuming(tmp_path):
    # load.py skips a document whose statements are written: they are written last.
    from load import already_loaded, expand_inputs

    doc = document_graph([("e1", "Ana Pérez", "PERSON")],
                         [[("nacer", [("sujeto", "e1")])]])
    conn = FakeConn({"WHERE st.doc_id IN $doc_ids": lambda p: [
        {"n": 3 if doc.source.doc_id in p["doc_ids"] else 0}]})
    assert already_loaded(conn, doc) == 3
    assert already_loaded(FakeConn({"st.doc_id": [{"n": 0}]}), doc) == 0

    (tmp_path / "b.json").write_text("{}")
    (tmp_path / "a.json").write_text("{}")
    (tmp_path / "batch.jsonl").write_text("")
    single = tmp_path / "c.json"
    assert [p.name for p in expand_inputs([str(tmp_path), str(single)])] == [
        "a.json", "b.json", "c.json"]


# ---- judge calls sent ahead (load.py --judge-workers) ----

def prompt_judge(response_format, messages):
    """A judge whose answer depends on its prompt alone, so the order of calls does not
    matter: an entity is the first candidate when they share their first word; a predicate
    is the same as the first candidate only for "designar"."""
    user = messages[-1]["content"]
    if response_format is EntryJudgment:
        incoming = re.search(r"nombre: (.+)", user).group(1).split()[0]
        first = re.search(r"\n1\. (\S+)", user).group(1)
        return EntryJudgment(reason="-", candidate=1 if incoming == first else None)
    if response_format is PredicateJudgment:
        same = 'ENTRANTE: "designar"' in user
        return PredicateJudgment(reason="-", relation="same" if same else "none",
                                 candidate=1 if same else None)
    return CanonicalLabel(label="nombrar", definition="-")


FIRST = document_graph(
    [("e1", "Partido Radical", "ORG"), ("e2", "Santiago", "PLACE"), ("e3", PAC, "PERSON")],
    [[("nombrar", [("sujeto", "e1"), ("objeto", "e3")]),
      ("fundar", [("sujeto", "e1"), ("en", "e2")])]], doc_id="Uno (1900-1950)")
SECOND = document_graph(
    [("e1", "Partido Radical de Chile", "ORG"), ("e2", "Santiago de Chile", "PLACE"),
     ("e3", "Valparaíso", "PLACE")],
    [[("designar", [("sujeto", "e1"), ("en", "e2")]),
      ("elegir", [("sujeto", "e1"), ("en", "e3")])]], doc_id="Dos (1900-1950)")


def load_both(workers):
    from graph.aligner import JudgeLookahead

    client = FakeClient(prompt_judge)
    client.place("Partido Radical de Chile", "Partido Radical", 0.9)
    client.place("Santiago de Chile", "Santiago", 0.85)
    client.place("Valparaíso", "Santiago", 0.6)
    client.place("designar", "nombrar", 0.8)
    client.place("elegir", "nombrar", 0.75)
    conn = writing_conn()
    entities, predicates = entry_aligner(client, conn), predicate_aligner(client, conn)
    if workers:
        entities.lookahead, predicates.lookahead = JudgeLookahead(workers), JudgeLookahead(workers)
    for doc in (FIRST, SECOND):
        load_document_graph(conn, doc, doc.source.article_id, entities, predicates, client,
                            embed_model="embed")
    mentions = [(r["entry_id"], r["key"], r["props"]["route"])
                for p in conn.params_of("MERGE (e)-[m:MENTIONED_IN") for r in p["rows"]]
    statements = [(r["stmt_id"], r["pred_key"], r["st"]["predicate_route"])
                  for p in conn.params_of("CREATE (st:Statement") for r in p["rows"]]
    judged = [c for c in client.calls if c["response_format"] in (EntryJudgment, PredicateJudgment)]
    return mentions, statements, judged, entities, predicates


def test_judge_calls_sent_ahead_leave_every_decision_as_a_sequential_load_takes_it():
    seq_mentions, seq_statements, seq_judged, *_ = load_both(workers=0)
    mentions, statements, judged, entities, predicates = load_both(workers=4)
    assert mentions == seq_mentions and statements == seq_statements
    routes = {route for _, _, route in mentions} | {route for _, _, route in statements}
    assert {"judge:match", "judge:new"} <= routes
    # Every entity judgment was taken from the calls sent ahead: none was asked twice.
    assert entities.lookahead.taken == entities.stats["judged"] and entities.lookahead.unused == 0
    # "designar" joined "nombrar", so "elegir", asked ahead against "nombrar" alone, saw a
    # different candidate in its turn: that answer went unused and it was asked again.
    assert predicates.lookahead.unused == 1
    assert len(judged) == len(seq_judged) + 1
    assert predicates.tokens["prompt"] >= 0   # unused answers are counted (FakeClient: 0)


def test_a_call_sent_ahead_is_taken_only_by_an_identical_request():
    from graph.aligner import JudgeLookahead, _ask

    client = FakeClient(lambda response_format, messages: EntryJudgment(reason="-", candidate=1))
    ahead = JudgeLookahead(2)
    messages = [{"role": "user", "content": "uno"}]
    ahead.send(client, "judge", messages, EntryJudgment, {})
    ahead.send(client, "judge", messages, EntryJudgment, {})   # the same request: sent once
    tokens = {}
    answer, error = _ask(client, "judge", messages, EntryJudgment, {}, tokens, ahead)
    assert (answer.candidate, error, ahead.sent, ahead.taken) == (1, None, 1, 1)
    assert len(client.calls) == 1
    _ask(client, "judge", [{"role": "user", "content": "dos"}], EntryJudgment, {}, tokens, ahead)
    assert (ahead.taken, len(client.calls)) == (1, 2)
    ahead.send(client, "judge", [{"role": "user", "content": "tres"}], EntryJudgment, {})
    ahead.settle(tokens)
    assert (ahead.unused, ahead.pending) == (1, {})
    ahead.close()


def test_predicates_an_interrupted_load_left_undefined_are_found_by_the_next_one():
    conn = FakeConn({"p.definition IS NULL": [{"key": "p_1"}, {"key": "p_2"}]})
    aligner = predicate_aligner(FakeClient(), conn)
    assert aligner.pending_redefinitions() == {"p_1", "p_2"}
    [(query, _)] = [q for q in conn.queries if "p.definition IS NULL" in q[0]]
    assert "size(p.members) > 1" in query and "p.defined_members <> size(p.members)" in query
    assert "p.defined_members IS NULL" in query   # defined before the count was kept


def test_a_document_is_tried_again_while_the_endpoint_cannot_be_reached():
    from graph.aligner import EndpointUnreachable
    from load import with_network_retries

    attempts, waits, settled = [], [], []

    def load_one():
        attempts.append(1)
        if len(attempts) < 3:
            raise EndpointUnreachable("api_error: APIConnectionError: Connection error.")
        return "loaded"

    assert with_network_retries(load_one, waits=(30, 120, 300), sleep=waits.append,
                                before_retry=lambda: settled.append(1)) == "loaded"
    assert (len(attempts), waits, len(settled)) == (3, [30, 120], 2)
    with pytest.raises(EndpointUnreachable):
        with_network_retries(lambda: (_ for _ in ()).throw(EndpointUnreachable("x")),
                             waits=(1,), sleep=lambda s: None)
    with pytest.raises(ValueError):   # anything else is not retried
        with_network_retries(lambda: (_ for _ in ()).throw(ValueError("x")), waits=(1,),
                             sleep=lambda s: None)


def test_an_answer_sent_ahead_that_failed_is_dropped_when_settled():
    from graph.aligner import JudgeLookahead

    client = FakeClient(lambda response_format, messages: FAILURES["api_error"])
    ahead = JudgeLookahead(2)
    ahead.send(client, "judge", [{"role": "user", "content": "uno"}], EntryJudgment, {})
    tokens = {}
    ahead.settle(tokens)
    assert (ahead.unused, ahead.pending) == (1, {})
    ahead.close()
