"""The graph side of the document graph: the vetoes against the wrong merges catalogued in
build-02, alignment per inventory entry, predicates matched through their members, and what
the loader writes."""

import re

import pytest

from graph.doc_aligner import (
    CanonicalDefinition, CanonicalLabel, EntryAligner, EntryJudgment, NormalizedPredicateAligner,
    PredicateJudgment,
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
    # A person's name with a particle is not about the person its tail names (corpus-v3-01
    # vetoed «José de San Martín» against «San Martín»).
    ("Valdivia", "PERSON", "Pedro de Valdivia", "PERSON"),
    ("José de San Martín", "PERSON", "San Martín", "PERSON"),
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


def mention_rows(conn):
    """Every MENTIONED_IN row written so far: one write per entry, as each is decided."""
    return [r for p in conn.params_of("MERGE (e)-[m:MENTIONED_IN") for r in p["rows"]]


AURORA_1812 = "Primer periódico chileno, fundado en 1812 por Camilo Henríquez."
AURORA_1938 = ("Publicación de la Alianza de Intelectuales de Chile para la Defensa de la "
               "Cultura, aparecida en agosto de 1938.")


def test_an_identical_name_is_a_candidate_for_the_judge_not_a_decision():
    # corpus-v3-01: «Aurora de Chile» of 1938 joined the newspaper of 1812 by its name alone,
    # though its entry said when it appeared.
    client = FakeClient(answers(
        EntryJudgment(reason="otra publicación, de 1938", candidate=None),
        EntryJudgment(reason="el periódico de 1812", candidate=1)))
    conn = FakeConn({"collect(DISTINCT m.description)": lambda p: [
        {"key": k, "aliases": ["Aurora de Chile"], "statements": [], "first": 1812,
         "last": 1813, "descriptions": [AURORA_1812]} for k in p["keys"]]})
    a = entry_aligner(client, conn)
    newspaper = align(a, client, "Aurora de Chile", "WORK", description=AURORA_1812)
    homage = align(a, client, "Aurora de Chile", "WORK", description=AURORA_1938)
    assert homage.key != newspaper.key and homage.route == "judge:new"
    assert (homage.candidate, homage.score, homage.via) == ("Aurora de Chile", 1.0, "embedding")
    prompt = client.prompts()[0]
    assert "1. Aurora de Chile · WORK · sim 1.00" in prompt
    assert f"descripción: {AURORA_1812}" in prompt and "fechas de sus afirmaciones: 1812–1813" in prompt
    assert f"descripción: {AURORA_1938}" in prompt.split("CANDIDATOS")[0]
    # Two entities now hold the name; a third entry is judged against both.
    again = align(a, client, "Aurora de Chile", "WORK", description="Periódico de 1812.")
    assert again.route == "judge:match" and again.key in {newspaper.key, homage.key}
    assert client.prompts()[1].count("Aurora de Chile · WORK · sim 1.00") == 2
    assert a.stats["identical"] == 2


def test_a_name_merged_into_an_entity_brings_it_back_however_far_its_vector():
    client = FakeClient(answers(EntryJudgment(reason="la sigla", candidate=1),
                                EntryJudgment(reason="la sigla otra vez", candidate=1)))
    client.place("CORFO", "Corporación de Fomento de la Producción", 0.55)
    a = entry_aligner(client)
    corfo = align(a, client, "Corporación de Fomento de la Producción")
    assert align(a, client, "CORFO").key == corfo.key
    # Met again with a vector far from the entity's own name (as an acronym's can be), the
    # name it was merged under still brings the entity in.
    client.place("CORFO", "algo sin relación", 0.99)
    again = align(a, client, "CORFO")
    assert (again.key, again.route, again.via) == (corfo.key, "judge:match", "name")


def test_an_entity_is_matched_through_every_name_merged_into_it():
    # validation-v4-60: the graph met «CORFO» first, then merged «Corporación de Fomento a la
    # Producción» into it (known_as). «Corporación de Fomento de la Producción» came next:
    # 0.41 from «CORFO», rank 528, so the entity was not offered and a second one was made.
    full, variant = "Corporación de Fomento a la Producción", "Corporación de Fomento de la Producción"
    client = FakeClient(answers(EntryJudgment(reason="la sigla", candidate=1),
                                EntryJudgment(reason="otra grafía", candidate=1)))
    client.place(full, "CORFO", 0.41)
    client.place(variant, full, 0.97)
    conn = FakeConn()
    a = entry_aligner(client, conn)
    corfo = align(a, client, "CORFO")
    assert align(a, client, full, known_as="CORFO").key == corfo.key
    r = align(a, client, variant)
    assert (r.key, r.route, r.via, r.candidate) == (corfo.key, "judge:match", "embedding", "CORFO")
    assert r.score == 0.97                     # of the nearest name the entity holds
    assert "1. CORFO · ORG · sim 0.97" in client.prompts()[-1]
    # The vector of each merged name is kept on the node, for a later load to read back.
    stored = conn.params_of("SET e.alias_embeddings")
    assert [p["key"] for p in stored] == [corfo.key, corfo.key] and len(stored[0]["emb"]) == 1024
    again = EntryAligner(FakeConn({
        "e.embedding IS NOT NULL": [{"key": corfo.key, "name": "CORFO", "type": "ORG",
                                     "emb": client.vector("CORFO").tolist(),
                                     "aliases": ["CORFO", full], "typed": None}],
        "e.alias_embeddings IS NOT NULL": [{"key": corfo.key, "dim": 1024,
                                            "flat": client.vector(full).tolist()}]}),
        client, judge_model="judge")
    [first] = again._candidates(client.vector(variant))
    assert (first["key"], round(first["score"], 2)) == (corfo.key, 0.97)


def test_an_entity_named_by_a_phrase_of_the_entry_s_name_is_a_candidate():
    # validation-v4-60: «Partido Comunista de Chile» ranked «Partido Comunista» 11th (0.805)
    # behind other names ending in «de Chile», and the party became two entities.
    def judge(fmt, messages):
        user = messages[-1]["content"]
        number = re.search(r"\n(\d)\. Partido Comunista · ORG", user)
        same = "nombre: Partido Comunista de Chile" in user and number
        return EntryJudgment(reason="-", candidate=int(number.group(1)) if same else None)

    client = FakeClient(judge)
    a = entry_aligner(client)
    party = align(a, client, "Partido Comunista")
    client.place("Partido Comunista de Chile", "Partido Comunista", 0.805)
    for i, other in enumerate(["Movimiento Nacionalista de Chile", "Federación Obrera de Chile",
                               "Confederación de Trabajadores de Chile", "Acción Sindical Chilena",
                               "Federación de Obreros de Chile"]):
        client.place(other, "Partido Comunista de Chile", 0.90 - i / 100)
        assert align(a, client, other).key != party.key
    client.calls.clear()
    r = align(a, client, "Partido Comunista de Chile")
    assert (r.key, r.route, r.via, r.score) == (party.key, "judge:match", "contained", 0.805)
    assert "\n6. Partido Comunista · ORG · sim 0.8" in client.prompts()[0]
    # A name that is about another one is still vetoed, whatever found it.
    calls = len(client.calls)
    school = align(a, client, "Escuela de Cuadros del Partido Comunista")
    assert (school.key != party.key, school.route, len(client.calls)) == (
        True, "veto:complement", calls)


def test_an_entity_named_as_one_of_the_entry_s_forms_is_a_candidate():
    client = FakeClient(answers(EntryJudgment(reason="el general", candidate=1)))
    client.place("Augusto José Ramón Pinochet Ugarte", "Pinochet", 0.30)
    a = entry_aligner(client)
    short = align(a, client, "Pinochet", "PERSON")
    r = align(a, client, "Augusto José Ramón Pinochet Ugarte", "PERSON",
              forms=["Augusto Pinochet Ugarte", "el general Pinochet", "Pinochet"])
    assert (r.key, r.route, r.via) == (short.key, "judge:match", "forms")


def test_an_entity_of_the_same_document_is_shown_with_what_the_document_says_of_it():
    # validation-v4-60: Germán Riesco's minisite declares the president and his son of the
    # same name. The son was judged against the entity his father's entry had just created,
    # shown without a description or a statement: both are written when the document is.
    client = FakeClient(answers(EntryJudgment(reason="es el hijo", candidate=None)))
    conn = FakeConn({"collect(DISTINCT m.description)": lambda p: [
        {"key": k, "aliases": ["Germán Riesco Errázuriz"], "statements": [], "first": None,
         "last": None, "descriptions": []} for k in p["keys"]]})
    a = entry_aligner(client, conn)
    father = align(a, client, "Germán Riesco Errázuriz", "PERSON",
                   description="Abogado y político chileno, Presidente de la República entre 1901 y 1906.",
                   statements=["nacer {sujeto: Germán Riesco Errázuriz, en: Rancagua}, 1854",
                               "morir {sujeto: Germán Riesco Errázuriz}, 1916"])
    son = align(a, client, "Germán Riesco Errázuriz", "PERSON",
                description="Parlamentario y ministro de Estado chileno, hijo de Germán Riesco Errázuriz.")
    assert son.key != father.key and son.route == "judge:new"
    offered = client.prompts()[0].split("CANDIDATOS")[1]
    assert "descripción: Abogado y político chileno, Presidente de la República" in offered
    assert "fechas de sus afirmaciones: 1854–1916" in offered
    assert "- nacer {sujeto: Germán Riesco Errázuriz, en: Rancagua}, 1854" in offered
    a.new_document()            # the next document reads the graph, which now holds them
    assert a._fresh == {}


def test_the_judge_is_told_what_separates_two_entities_of_one_name():
    from graph.doc_aligner import ALIGN_PROMPT_VERSION, ENTRY_JUDGE_SYSTEM

    assert ALIGN_PROMPT_VERSION == "final"
    for rule in ["MISMO NOMBRE Y MISMO TIPO", "evidencia concreta",
                 "un padre y su hijo del mismo nombre", "dos juntas de gobierno",
                 "Un lugar es uno solo aunque un documento lo trate como ciudad",
                 "son pistas, no hechos comprobados", "Ante una duda real, candidate=null"]:
        assert rule in ENTRY_JUDGE_SYSTEM, rule


def test_the_triple_path_keeps_the_exact_route_of_its_builds():
    from graph.doc_aligner import MentionAligner

    client = FakeClient()
    a = MentionAligner(FakeConn(), client, judge_model="judge")
    first = a.align(PAC, "PERSON", PAC, client.vector(PAC))
    again = a.align(PAC, "PERSON", PAC, client.vector(PAC))
    assert first.key == again.key and again.route == "exact" and client.calls == []


def pinochet_graph(client, a):
    """The neighbourhood «Pinochet» met in corpus-v3-01 (bge-m3): five names nearer than the
    dictator's, who ranked 10th at 0.62; the nearest, «Pinocheques», at 0.6996."""
    near = [("Tancredo Pinochet", "PERSON", 0.80), ("José Pinochet Lebrun", "PERSON", 0.78),
            ("El Caso Pinochet", "EVENT", 0.75), ("El accidente Pinochet", "EVENT", 0.74),
            ("Pinocheques", "EVENT", 0.6996)]
    for name, _, cosine in near:
        client.place(name, "Pinochet", cosine)
    client.place("Augusto José Ramón Pinochet Ugarte", "Pinochet", 0.62)
    keys = {}
    for name, etype in [(n, t) for n, t, _ in near] + [
            ("Augusto José Ramón Pinochet Ugarte", "PERSON")]:
        keys[name] = align(a, client, name, etype).key
    a.mention_count[keys["Augusto José Ramón Pinochet Ugarte"]] = 40
    return keys


def test_a_short_name_is_also_compared_with_the_entities_whose_names_contain_it():
    def judge(fmt, messages):
        user = messages[-1]["content"]
        number = re.search(r"\n(\d)\. Augusto José Ramón Pinochet Ugarte", user)
        return EntryJudgment(reason="el general", candidate=int(number.group(1)) if number else None)

    client = FakeClient(judge)
    a = entry_aligner(client)
    keys = pinochet_graph(client, a)
    client.calls.clear()
    r = align(a, client, "Pinochet", "PERSON",
              description="General y dictador chileno, jefe del régimen militar entre 1973 y 1990.")
    assert (r.key, r.route, r.via) == (keys["Augusto José Ramón Pinochet Ugarte"], "judge:match",
                                       "tokens")
    [prompt] = client.prompts()
    offered = prompt.split("CANDIDATOS")[1]
    assert "El Caso Pinochet" not in offered          # vetoed: a person is not an event
    assert "Tancredo Pinochet · PERSON · sim 0.80" in offered


def test_a_pseudonym_reaches_the_entity_its_known_as_names_whatever_its_similarity():
    # «Alone» ranked 17,357th from Hernán Díaz Arrieta in corpus-v3-01 (0.24).
    client = FakeClient(answers(EntryJudgment(reason="seudónimo de Díaz Arrieta", candidate=1)))
    client.place("Alone", "Hernán Díaz Arrieta", 0.24)
    a = entry_aligner(client)
    critic = align(a, client, "Hernán Díaz Arrieta", "PERSON")
    r = align(a, client, "Alone", "PERSON", known_as="Hernán Díaz Arrieta",
              description="Seudónimo del crítico literario chileno Hernán Díaz Arrieta.")
    assert (r.key, r.route, r.via) == (critic.key, "judge:match", "known_as")
    assert "conocida como: Hernán Díaz Arrieta" in client.prompts()[0]
    # Without known_as, an unrelated name far below the floor is still new, unjudged.
    other = align(a, client, "Iris", "PERSON", description="Escritora chilena.")
    assert other.route == "new:below-threshold" and len(client.calls) == 1


def test_a_fuller_form_of_the_name_in_the_description_is_a_candidate():
    # «Bello», in Andrés Bello's own minisite, missed the 0.70 floor at 0.676 and became an
    # entity of its own, which a lieutenant Bello of 1913 later joined by name.
    client = FakeClient(answers(EntryJudgment(reason="el humanista", candidate=1)))
    client.place("Bello", "Andrés Bello", 0.45)
    a = entry_aligner(client)
    humanist = align(a, client, "Andrés Bello", "PERSON")
    r = align(a, client, "Bello", "PERSON",
              description="Andrés Bello, humanista venezolano-chileno (1781-1865).")
    assert (r.key, r.via) == (humanist.key, "fuller")


def test_entries_of_one_document_that_share_a_form_are_compared():
    # Bello's own minisite declared «Andrés Bello» and «Bello» (forms «Bello», «el Educador»).
    client = FakeClient(answers(EntryJudgment(reason="la misma persona", candidate=1)))
    client.place("Bello", "Andrés Bello", 0.68)
    doc = document_graph(
        [("e1", "Andrés Bello", "PERSON", ["Andrés Bello", "Bello"]),
         ("e2", "Bello", "PERSON", ["Bello", "el Educador"]), ("e3", "Caracas", "PLACE")],
        [[("nacer", [("sujeto", "e1"), ("en", "e3")]),
          ("escribir", [("sujeto", "e2"), ("objeto", '"la Gramática"')])]])
    result, conn = load(doc, client)
    keys = {m["entry_id"]: m["key"] for m in mention_rows(conn)}
    assert keys["e1"] == keys["e2"] and result.merged_entries == 2
    # Caracas shares no form with either: it is never offered to them, nor they to it.
    assert "Caracas · PLACE" not in client.prompts()[0]
    # The entity of the same document is shown with what the document says of it.
    assert "- nacer {sujeto: Andrés Bello, en: Caracas}" in client.prompts()[0]


def test_a_document_loaded_again_keeps_the_decisions_its_first_attempt_recorded():
    client = FakeClient()
    doc = document_graph(ENTITIES, [[DEGREE]])
    conn = FakeConn({
        "MENTIONED_IN {doc_id: $doc_id}": [{"entry_id": "e1", "key": "e_first", "route": "new:empty-graph"},
                                           {"entry_id": "e2", "key": "e_univ", "route": "judge:match"}],
        "CREATE (st:Statement": lambda p: [{"written": len(p["rows"]),
                                            "edges": sum(len(r["args"]) for r in p["rows"])}]})
    result, conn = load(doc, client, conn)
    [written] = conn.params_of("CREATE (st:Statement")
    assert [a["key"] for a in written["rows"][0]["args"]] == ["e_first", "e_univ"]
    assert conn.params_of("MERGE (e)-[m:MENTIONED_IN") == [] and client.calls == []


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
    # The merged name is now an alias: met again, its entity is offered as a candidate with
    # the identical name, and the judge decides again.
    client.answer = answers(EntryJudgment(reason="el mismo nombre", candidate=1))
    again = align(a, client, "Partido Radical de Chile")
    assert (again.key, again.route) == (radical.key, "judge:match")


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


def use(statements=1, objeto=0, **signature):
    """A predicate's usage in a document: its statements, how many with an objeto, and the
    count of each signature item (keyword `sujeto_PERSON=2` is "sujeto→PERSON": 2)."""
    return {"statements": statements, "objeto": objeto,
            "signature": {k.replace("_", "→", 1): v for k, v in signature.items()}}


def test_the_judge_sees_signatures_and_examples_and_answers_with_a_number():
    client = FakeClient(answers(same()))
    client.place("morir", "fallecer", 0.8)
    a = predicate_aligner(client)
    first = align_predicate(a, client, "fallecer", signature=["sujeto→PERSON", "en→PLACE"],
                            examples=["fallecer {sujeto: A, en: Santiago}, 1941"],
                            usage=use(3, sujeto_PERSON=3, en_PLACE=2))
    second = align_predicate(a, client, "morir", signature=["sujeto→PERSON"],
                             examples=["morir {sujeto: B}, 1946"], usage=use(1, sujeto_PERSON=1))
    assert second.key == first.key and second.route == "judge:match"
    [prompt] = client.prompts()
    assert ('PREDICADO ENTRANTE: "morir"\n   firma: sujeto→PERSON (1)\n'
            '   ej: morir {sujeto: B}') in prompt
    assert '1. "fallecer" · sim 0.80 · variantes: fallecer (3)' in prompt
    assert ("   firma: sujeto→PERSON (3), en→PLACE (2)\n"
            "   ej: fallecer {sujeto: A, en: Santiago}") in prompt
    assert a.members[a.index[first.key]] == ["fallecer", "morir"]
    assert a.member_counts[first.key] == [3, 1]


def test_a_predicate_is_matched_through_the_nearest_member_of_a_canonical_one():
    client = FakeClient(answers(same(), same()))
    client.place("morir", "fallecer", 0.8)
    client.place("perecer", "morir", 0.8)     # near the second member, not the first
    a = predicate_aligner(client)
    first = align_predicate(a, client, "fallecer")
    align_predicate(a, client, "morir")
    third = align_predicate(a, client, "perecer")
    assert (third.key, third.route, third.score) == (first.key, "judge:match", 0.8)


def test_a_judged_form_is_judged_again_in_every_document_only_its_founder_is_not():
    # corpus-v3-01: «reasumir» founded a cluster in Arturo Alessandri's minisite, «asumir»
    # and «volver» joined it there ("volver a la Presidencia"), and from then on 393
    # «asumir» and 84 «volver» joined it unjudged, labelled «reasumir».
    verdicts = iter([
        same(1),                                                  # Alessandri: asumir
        PredicateJudgment(reason="asumir no es reasumir", relation="none", candidate=None),
    ])
    client = FakeClient(lambda fmt, messages: next(verdicts))
    client.place("asumir", "reasumir", 0.85)
    client.place("volver", "reasumir", 0.7)
    a = predicate_aligner(client)
    resumed = align_predicate(a, client, "reasumir", usage=use(1, 1))
    assert align_predicate(a, client, "asumir", usage=use(2, 2)).key == resumed.key
    # «volver a la Presidencia» takes no direct object, «reasumir el mando» does: vetoed.
    returned = align_predicate(a, client, "volver", usage=use(1, 0))
    assert returned.key != resumed.key and returned.route == "veto:diathesis"
    assert a.labels[a.index[resumed.key]] == "asumir"
    # Another document: «asumir» is not bound to the cluster it joined; it is judged again.
    took_office = align_predicate(a, client, "asumir", usage=use(5, 5))
    assert took_office.route == "judge:new" and took_office.key != resumed.key
    second = client.prompts()[1]
    assert '"asumir" · sim 1.00 · variantes: asumir (2); reasumir (1)' in second
    # «volver» founded a predicate of its own and nothing else holds it: no judge.
    calls = len(client.calls)
    assert align_predicate(a, client, "volver", usage=use(3, 0)).key == returned.key
    # «asumir» now has a predicate of its own and is a member of another: its next use is
    # judged against the other one only, and joins it when the judge says so...
    client.answer = answers(same(1))
    again = align_predicate(a, client, "asumir", usage=use(1, 1))
    assert (again.key, again.route) == (resumed.key, "judge:match")
    assert len(client.calls) == calls + 1
    offered = client.prompts()[-1].split("PREDICADOS CANÓNICOS")[1]
    assert offered.count("variantes: asumir") == 1 and "reasumir (1)" in offered


def test_a_form_has_one_canonical_predicate_of_its_own():
    # validation-v4-60: «pasar» was first judged into «convertirse» («pasar a ser bicameral»);
    # after that each use the judge took for none of its clusters founded another one, and
    # the graph had three canonical predicates labelled «pasar».
    none = PredicateJudgment(reason="otro sentido", relation="none", candidate=None)
    client = FakeClient(answers(same(1), none, none, same(1)))
    client.place("pasar", "convertirse", 0.63)
    conn = FakeConn()
    a = predicate_aligner(client, conn)
    become = align_predicate(a, client, "convertirse", usage=use(3, 0))
    assert align_predicate(a, client, "pasar", usage=use(1, 0)).key == become.key
    moved = align_predicate(a, client, "pasar", usage=use(2, 0))      # «pasar a Madrid»
    assert moved.route == "judge:new" and moved.key != become.key
    passed = align_predicate(a, client, "pasar", usage=use(1, 0))     # «pasar por la Escuela»
    assert (passed.key, passed.route) == (moved.key, "judge:own")
    assert a.member_counts[moved.key] == [3]
    # Its own predicate is where a use goes otherwise: it is not offered to the judge.
    offered = client.prompts()[-1].split("PREDICADOS CANÓNICOS")[1]
    assert '"convertirse"' in offered and '"pasar"' not in offered
    # The judge can still send a use to the other predicate that holds the form.
    assert align_predicate(a, client, "pasar", usage=use(1, 0)).key == become.key
    assert len(conn.params_of("MERGE (p:Predicate")) == 2


def test_a_form_of_its_own_stays_there_when_no_other_predicate_is_near_or_fits():
    client = FakeClient(answers(same(1)))
    client.place("comenzar", "iniciar", 0.75)
    a = predicate_aligner(client)
    start = align_predicate(a, client, "iniciar", usage=use(4, 4))
    assert align_predicate(a, client, "comenzar", usage=use(2, 2)).key == start.key
    # «la guerra comienza» has no direct object: «iniciar» is vetoed, «comenzar» is founded.
    began = align_predicate(a, client, "comenzar", usage=use(3, 0))
    assert began.route == "veto:diathesis" and began.key != start.key
    # From then on the uses without an object go to it without a judge...
    calls = len(client.calls)
    again = align_predicate(a, client, "comenzar", usage=use(2, 0))
    assert (again.key, again.route, len(client.calls)) == (began.key, "exact", calls)


def test_a_predicate_with_a_direct_object_is_not_offered_a_cluster_without_one():
    # «llevar a cabo» (an agent carries out an act) joined «realizarse», «ocurrir» (an event
    # happens): one role structure each.
    client = FakeClient(answers(same(1)))
    client.place("llevar a cabo", "ocurrir", 0.75)
    client.place("acontecer", "ocurrir", 0.8)
    a = predicate_aligner(client)
    happen = align_predicate(a, client, "ocurrir", usage=use(4, 0, sujeto_EVENT=4))
    carried = align_predicate(a, client, "llevar a cabo",
                              usage=use(2, 2, sujeto_PERSON=2, objeto_EVENT=2))
    assert carried.key != happen.key and carried.route == "veto:diathesis"
    assert client.calls == []
    # One without an object reaches the judge as before.
    assert align_predicate(a, client, "acontecer", usage=use(1, 0)).key == happen.key


def test_a_canonical_predicate_is_named_after_its_most_used_member_and_only_defined():
    def judge(response_format, messages):
        if response_format is CanonicalDefinition:
            return CanonicalDefinition(definition="Dejar de vivir.")
        return same()
    client = FakeClient(judge)
    client.place("morir", "fallecer", 0.8)
    client.place("terminar un mandato", "terminar la vida", 0.9)
    conn = FakeConn()
    a = predicate_aligner(client, conn)
    first = align_predicate(a, client, "fallecer", usage=use(2))
    align_predicate(a, client, "morir", usage=use(5))
    assert a.labels[a.index[first.key]] == "morir"
    assert a.redefine() == [first.key] and a.dirty == set()
    [written] = conn.params_of("SET p.label=$label, p.definition")
    assert (written["label"], written["definition"], written["n"]) == ("morir", "Dejar de vivir.", 2)
    asked = [c for c in client.calls if c["response_format"] is CanonicalDefinition]
    assert "- fallecer (2)\n- morir (5)" in asked[0]["messages"][-1]["content"]


def test_a_definition_is_written_from_statements_that_use_the_predicate():
    # validation-v4-60: from its members alone, «nombrar» (74) with «designar» (34) was
    # defined as "atribuir un nombre o denominación", and «dictar» (a law) as teaching.
    appointed = "nombrar {sujeto: Ramón Barros Luco, objeto: Arturo Alessandri Palma, atributo: Ministro de Hacienda}, 1913"

    def judge(response_format, messages):
        if response_format is CanonicalDefinition:
            return CanonicalDefinition(definition="Designar a alguien para un cargo.")
        return same()
    client = FakeClient(judge)
    client.place("designar", "nombrar", 0.8)
    conn = FakeConn({"collect(st.compact)[..2] AS examples": [
        {"form": "nombrar", "n": 74, "examples": [appointed]},
        {"form": "designar", "n": 34, "examples": ["designar {sujeto: A, objeto: B}, 1918"]}]})
    a = predicate_aligner(client, conn)
    first = align_predicate(a, client, "nombrar", usage=use(74, 74))
    align_predicate(a, client, "designar", usage=use(34, 34))
    assert a.redefine() == [first.key]
    [asked] = [c for c in client.calls if c["response_format"] is CanonicalDefinition]
    user = asked["messages"][-1]["content"]
    assert f"EJEMPLOS:\n- {appointed}\n- designar {{sujeto: A, objeto: B}}, 1918" in user
    system = asked["messages"][0]["content"]
    assert "define el de los ejemplos" in system and "no los definas uno por uno" in system
    # Matching stays on the members: a predicate far from both is new, unjudged.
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
    # One write per entry, as soon as it is decided.
    writes = conn.params_of("MERGE (e)-[m:MENTIONED_IN")
    assert [[m["entry_id"] for m in w["rows"]] for w in writes] == [["e1"], ["e2"]]
    record = writes[0]["rows"][0]["props"]
    assert (record["name"], record["type"], record["route"]) == (PAC, "PERSON", "new:empty-graph")
    assert writes[0]["doc_id"] == "Doc (1900-1950)"


def test_two_entries_of_a_document_that_land_on_one_entity_are_flagged():
    twice = [("e1", PAC, "PERSON"), ("e2", PAC, "PERSON"), ("e3", "Francia", "PLACE")]
    doc = document_graph(twice, [[("viajar", [("sujeto", "e1"), ("a", "e3")]),
                                  ("apoyar", [("sujeto", "e1"), ("objeto", "e2")])]])
    client = FakeClient(answers(EntryJudgment(reason="la misma persona", candidate=1)))
    result, conn = load(doc, client)
    assert result.merged_entries == 2
    [flagged] = conn.params_of("SET m.alignment_anomalies")
    assert [f["entry_id"] for f in flagged["rows"]] == ["e1", "e2"]
    assert all("same entity" in f["anomalies"][0] for f in flagged["rows"])
    [written] = conn.params_of("CREATE (st:Statement")
    assert [r["st"]["alignment_anomalies"] is not None for r in written["rows"]] == [False, True]


def test_a_document_stopped_among_its_entries_keeps_what_it_had_decided():
    # A judge call that the endpoint does not serve stops a document in the middle; load.py
    # runs it again. Until the decisions were written one by one, the second attempt aligned
    # every entry again, against the entities the first had just created.
    from graph.aligner import EndpointUnreachable

    doc = document_graph(ENTITIES, [[DEGREE], [APPOINTMENT]])
    written = {}

    def conn_with_memory():
        def recorded(params):
            return [{"entry_id": i, "key": k, "route": "new:empty-graph"}
                    for i, k in written.items()]
        conn = FakeConn({"MENTIONED_IN {doc_id: $doc_id}": recorded,
                         "CREATE (st:Statement": lambda p: [{
                             "written": len(p["rows"]),
                             "edges": sum(len(r["args"]) for r in p["rows"])}]})
        real = conn.write

        def write(query, **params):
            if "MERGE (e)-[m:MENTIONED_IN" in query:
                written.update({r["entry_id"]: r["key"] for r in params["rows"]})
            return real(query, **params)
        conn.write = write
        return conn

    class Outage(FakeClient):
        def _embed(self, model, input, **extra):
            return super()._embed(model, input, **extra)

    client = FakeClient()
    aligner = entry_aligner(client)
    calls = {"n": 0}
    align_entry = aligner.align_entry

    def failing(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 3:
            raise EndpointUnreachable("api_error: APIConnectionError: Connection error.")
        return align_entry(*args, **kwargs)
    aligner.align_entry = failing
    with pytest.raises(EndpointUnreachable):
        load_document_graph(conn_with_memory(), doc, doc.source.article_id, aligner,
                            predicate_aligner(client), client, embed_model="embed")
    assert list(written) == ["e1", "e2"]
    aligner.align_entry = align_entry
    aligned = []
    aligner.align_entry = lambda name, *a, **k: aligned.append(name) or align_entry(name, *a, **k)
    conn = conn_with_memory()
    load_document_graph(conn, doc, doc.source.article_id, aligner, predicate_aligner(client),
                        client, embed_model="embed")
    assert aligned == ["Arturo Alessandri Palma", "Ministro del Interior"]
    assert [r["entry_id"] for r in mention_rows(conn)] == ["e3", "e4"]


def test_a_document_tried_again_keeps_the_predicates_it_had_decided():
    # Aligning a predicate twice would count its statements twice in its canonical predicate.
    doc = document_graph(ENTITIES, [[DEGREE], [APPOINTMENT]])
    client = FakeClient()
    conn = FakeConn({
        "RETURN src.pending_predicates AS pending": [
            {"pending": '{"titularse": ["p_first", "judge:match", 0.81]}'}],
        "CREATE (st:Statement": lambda p: [{"written": len(p["rows"]),
                                            "edges": sum(len(r["args"]) for r in p["rows"])}]})
    predicates = predicate_aligner(client, conn)
    load_document_graph(conn, doc, doc.source.article_id, entry_aligner(client, conn),
                        predicates, client, embed_model="embed")
    [rows] = [p["rows"] for p in conn.params_of("CREATE (st:Statement")]
    assert [(r["pred_key"], r["st"]["predicate_route"]) for r in rows][0] == ("p_first", "judge:match")
    assert predicates.members == [["nombrar"]] and "p_first" in predicates.touched
    # Each decision is noted as it is taken, and the note is dropped with the statements in.
    [noted] = conn.params_of("SET src.pending_predicates = $pending")
    assert '"nombrar"' in noted["pending"] and '"titularse"' in noted["pending"]
    assert "REMOVE src.pending_predicates" in conn.queries[-1][0]


def test_the_source_records_its_load():
    result, conn = load(document_graph(ENTITIES, [[DEGREE], [APPOINTMENT, NO_ENTITY]]))
    [written] = conn.params_of("SET src += $record")
    record = written["record"]
    assert (record["n_statements_extracted"], record["n_statements_loaded"],
            record["n_statements_without_entity"]) == (3, 2, 1)
    assert (record["n_entries"], record["n_entries_cited"], record["n_units"]) == (5, 4, 2)
    assert (record["judge_model"], record["embed_model"], record["align_prompt_version"]) == (
        "judge", "embed", "final")
    assert (record["entity_floor"], record["predicate_floor"]) == (0.5, 0.6)
    assert (record["extraction_method"], record["load_trace_id"]) == ("test", "trace-1")
    assert "inventory_from_run" not in record and record["loaded_at"]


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
    return CanonicalDefinition(definition="-")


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
    mentions = [(r["entry_id"], r["key"], r["props"]["route"]) for r in mention_rows(conn)]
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
    # "designar" joined "nombrar" before "elegir" was judged, but inside a document every
    # candidate is shown as it stood when the document began: "elegir" saw the prompt sent
    # ahead for it, so no answer went unused and nothing was asked twice.
    assert predicates.lookahead.unused == 0 and entities.lookahead.unused == 0
    assert len(judged) == len(seq_judged)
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


def test_known_as_also_brings_the_entities_nearest_to_it():
    # The graph holds the dictator as «Augusto José Ramón Pinochet Ugarte»; an entry «Pinochet»
    # says it is known as «Augusto Pinochet Ugarte», which no entity is named exactly.
    full = "Augusto José Ramón Pinochet Ugarte"
    client = FakeClient(answers(EntryJudgment(reason="el dictador", candidate=1)))
    client.place("Augusto Pinochet Ugarte", full, 0.93)
    client.place("Pinochet", full, 0.30)
    conn = writing_conn()
    entities, predicates = entry_aligner(client, conn), predicate_aligner(client, conn)
    first = document_graph([("e1", full, "PERSON")], [[("nacer", [("sujeto", "e1")])]],
                           doc_id="Uno (1900-1950)")
    second = document_graph([("e1", "Pinochet", "PERSON")], [[("morir", [("sujeto", "e1")])]],
                            doc_id="Dos (1900-1950)")
    second.inventory[0].known_as = "Augusto Pinochet Ugarte"
    for doc in (first, second):
        load_document_graph(conn, doc, doc.source.article_id, entities, predicates, client,
                            embed_model="embed")
    rows = mention_rows(conn)
    assert rows[0]["key"] == rows[1]["key"]
    assert (rows[1]["props"]["route"], rows[1]["props"]["via"]) == ("judge:match", "known_as")
    assert "conocida como: Augusto Pinochet Ugarte" in client.prompts()[0]


def test_mention_counts_change_between_documents_not_inside_one():
    client = FakeClient(answers(*[EntryJudgment(reason="la misma", candidate=1)] * 3))
    a = entry_aligner(client)
    first = align(a, client, "Valparaíso", "PLACE")
    align(a, client, "Valparaíso", "PLACE")
    assert a.mention_count.get(first.key, 0) == 0      # the document is still being aligned
    a.look_ahead([])                                    # the next document begins
    assert a.mention_count[first.key] == 2


def test_inside_a_document_a_canonical_predicate_is_shown_as_it_stood_when_it_began():
    client = FakeClient(answers(same(1), same(1)))
    client.place("designar", "nombrar", 0.8)
    client.place("elegir", "nombrar", 0.75)
    a = predicate_aligner(client)
    a.look_ahead([])                                   # the first document
    align_predicate(a, client, "nombrar", usage=use(1, 1))
    a.look_ahead([])                                   # the second one begins
    align_predicate(a, client, "designar", usage=use(4, 4))
    align_predicate(a, client, "elegir", usage=use(1, 1))
    first, second = client.prompts()
    assert 'variantes: nombrar (1)' in first and 'variantes: nombrar (1)' in second
    a.look_ahead([])                                   # the next document sees the change
    assert 'designar (4)' in a._shown_candidate(a._founded("nombrar"))[1]
