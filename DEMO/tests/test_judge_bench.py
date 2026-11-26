"""The same-name benchmark of the entity judge: its pairs, its prompts and its scores."""

import json

import judge_bench as jb


def entry(doc, name, etype="WORK", description="Publicación chilena.", years=None, targets=(),
          statements=()):
    return {"doc": doc, "title": doc, "id": "e1", "name": name, "type": etype, "forms": [name],
            "description": description, "time": None, "statements": list(statements),
            "years": years, "targets": list(targets)}


ENTRIES = [
    # One journal, linked by the editors from two minisites to the same page...
    entry("A", "Zig-Zag", description="Revista chilena fundada en 1905.", years=[1905, 1905],
          targets=[3684], statements=["fundar {objeto: Zig-Zag}, 1905"]),
    entry("B", "Zig-Zag", description="Revista que Hugo Silva dirigió desde 1933.",
          years=[1933, 1933], targets=[3684]),
    # ...two newspapers of one name, told apart by the years of their statements...
    entry("C", "Aurora de Chile", description="Primer periódico chileno.", years=[1812, 1813]),
    entry("D", "Aurora de Chile", description="Publicación aparecida en 1938.", years=[1938, 1938]),
    entry("E", "Aurora de Chile", description="Periódico patriota.", years=[1812, 1812]),
    # ...a place described at two levels in several minisites...
    entry("F", "Antofagasta", "PLACE", "Provincia del norte de Chile."),
    entry("G", "Antofagasta", "PLACE", "Ciudad del norte de Chile."),
    entry("H", "Antofagasta", "PLACE", "Ciudad chilena."),
    entry("I", "Antofagasta", "PLACE", "Puerto del norte."),
    # ...and other entities to ask among.
    entry("J", "Revista Atenea"), entry("K", "El Mercurio"), entry("L", "La Nación"),
    entry("M", "Valparaíso", "PLACE", "Ciudad chilena."), entry("N", "Lima", "PLACE", "Capital."),
    entry("O", "Madrid", "PLACE", "Capital."),
]


def pairs_of(name):
    return [p for p in jb.build_pairs(ENTRIES) if p["set"] == name]


def test_pairs_take_their_answer_from_the_links_the_homonym_table_and_the_place_levels():
    linked = pairs_of("linked-hard") + pairs_of("linked-random")
    assert {(p["a"]["doc"], p["b"]["doc"]) for p in linked} <= {("A", "B"), ("B", "A")}
    assert linked and all(p["label"] == "same" for p in linked)
    homonyms = pairs_of("homonym")
    assert {frozenset((p["a"]["doc"], p["b"]["doc"])) for p in homonyms} == {
        frozenset("CD"), frozenset("DE")}
    assert all(p["label"] == "different" for p in homonyms)
    assert {frozenset((p["a"]["doc"], p["b"]["doc"])) for p in pairs_of("homonym-same")} == {
        frozenset("CE")}
    places = pairs_of("toponym-level")
    assert places and all("F" in (p["a"]["doc"], p["b"]["doc"]) for p in places)
    # The same entries give the same pairs, each with the entities it is asked among.
    again = jb.build_pairs(ENTRIES)
    assert json.dumps(again, sort_keys=True) == json.dumps(jb.build_pairs(ENTRIES), sort_keys=True)
    assert all(len(p["others"]) == 3 and p["fold"] in ("dev", "test") for p in again)
    assert all(o["entry"]["type"] == p["a"]["type"] for p in again for o in p["others"])


def test_a_pair_is_asked_as_the_aligner_asks_an_entry_against_an_entity_of_one_mention():
    [pair] = [p for p in pairs_of("homonym") if (p["a"]["doc"], p["b"]["doc"]) == ("C", "D")]
    [(asked, messages, candidates)] = jb.judge_prompts([pair])
    system, user = messages
    assert "MISMO NOMBRE Y MISMO TIPO" in system["content"]
    entry_part, offered = user["content"].split("CANDIDATOS")
    assert "nombre: Aurora de Chile" in entry_part and "aparecida en 1938" in entry_part
    assert ("1. Aurora de Chile · WORK · sim 1.00\n   descripción: Primer periódico chileno.\n"
            "   fechas de sus afirmaciones: 1812–1813") in offered
    assert len(candidates) == 4 and candidates[0]["name"] == "Aurora de Chile"
    # Other instructions can be tried on the same question.
    [(_, other, _)] = jb.judge_prompts([pair], system="Otras instrucciones.")
    assert other[0]["content"] == "Otras instrucciones." and other[1] == user


def test_a_split_of_one_entity_and_a_merge_of_two_are_the_errors_counted():
    def row(name, label, judged):
        return {"set": name, "label": label, "judged": judged}
    rows = [row("linked-hard", "same", "same"), row("linked-hard", "same", "different"),
            row("linked-hard", "same", "other"), row("linked-hard", "same", None),
            row("homonym", "different", "different"), row("homonym", "different", "same"),
            row("homonym", "different", "other")]
    assert jb.score(rows) == {"linked-hard": (1, 3), "homonym": (1, 3)}


def test_the_saved_benchmark_is_the_one_its_results_answer():
    pairs = json.loads(jb.PAIRS.read_text(encoding="utf-8"))
    ids = {p["id"] for p in pairs}
    for name in ("revised", "final"):
        rows = [json.loads(line) for line in
                (jb.BENCH_DIR / f"{name}.jsonl").read_text(encoding="utf-8").splitlines()]
        assert {r["id"] for r in rows} == ids
    revised, final = (jb.score([json.loads(line) for line in
                                (jb.BENCH_DIR / f"{n}.jsonl").read_text(encoding="utf-8").splitlines()])
                      for n in ("revised", "final"))
    # What the freeze review measured: fewer entities split, as many homonyms kept apart.
    split = lambda s: s["linked-hard"][0] + s["linked-random"][0]
    assert (split(revised), split(final)) == (13, 4)
    assert (revised["homonym"], final["homonym"]) == ((7, 126), (8, 126))


def test_a_judge_that_reasons_can_be_given_more_room_than_the_aligner_gives(monkeypatch):
    import types

    import openai

    import extraction.calls
    import extraction.models
    from graph.aligner import JUDGE_MAX_TOKENS, JUDGE_TIMEOUT

    seen = []

    def fake_call(client, model, messages, response_format, units, extra=None):
        seen.append(extra)
        usage = types.SimpleNamespace(
            estimated_cost=0.0, completion_tokens=180,
            completion_tokens_details=types.SimpleNamespace(reasoning_tokens=120))
        return types.SimpleNamespace(candidate=1, reason="la misma"), usage, None

    monkeypatch.setattr(openai, "OpenAI", lambda **kw: object())
    monkeypatch.setattr(extraction.models, "endpoint", lambda: ("http://localhost", "k"))
    monkeypatch.setattr(extraction.calls, "structured_call", fake_call)
    [pair] = [p for p in pairs_of("homonym") if (p["a"]["doc"], p["b"]["doc"]) == ("C", "D")]
    built = jb.judge_prompts([pair])
    [row] = jb.ask(built, "m", budget=1.0, workers=1)
    [again] = jb.ask(built, "m", budget=1.0, workers=1, max_tokens=16384, timeout=300)
    # By default the aligner's cap and timeout; given, the caller's.
    assert seen == [{"max_tokens": JUDGE_MAX_TOKENS, "timeout": JUDGE_TIMEOUT},
                    {"max_tokens": 16384, "timeout": 300}]
    assert row["judged"] == again["judged"] == "same"
    # Each answer keeps what it wrote, so a judge's length can be set against the cap.
    assert (row["tokens"], row["reasoning"]) == (180, 120)
