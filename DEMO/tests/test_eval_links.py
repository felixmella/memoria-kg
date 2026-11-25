"""Following the editors' links to the graph, and scoring alignment against them."""

from eval_links import Reached, entry_at, entry_rates, link_shift, pair_scores

UNITS = [
    {"part": "presentacion", "char_start": 0, "char_end": 40,
     "text": "Ingresó al Partido Radical en su juventud."},
    {"part": "presentacion", "char_start": 41, "char_end": 80,
     "text": "La revista Topaze lo caricaturizó luego."},
]
INVENTORY = [
    {"id": "e1", "name": "Partido Radical", "forms": ["Partido Radical", "el partido"]},
    {"id": "e2", "name": "revista Topaze", "forms": ["La revista Topaze"]},
    {"id": "e3", "name": "Radical", "forms": []},
]


def test_a_link_reaches_the_entry_written_over_its_span():
    # "Partido Radical" at 11-26 of unit 0: the full name overlaps it more than "Radical".
    assert entry_at(UNITS, INVENTORY, "presentacion", 11, 26)["id"] == "e1"
    # "Topaze" inside "La revista Topaze" (unit 1 starts at 41).
    assert entry_at(UNITS, INVENTORY, "presentacion", 41 + 11, 41 + 17)["id"] == "e2"


def test_a_link_over_no_entry_or_outside_every_unit_reaches_nothing():
    assert entry_at(UNITS, INVENTORY, "presentacion", 30, 39) is None   # "juventud"
    assert entry_at(UNITS, INVENTORY, "cronologia", 11, 26) is None


def test_offsets_shift_when_the_run_read_the_text_with_a_leading_blank_line(tmp_path):
    import hashlib

    corpus_text = "1900\nNace.\n"
    read_text = "\n1900\nNace."
    (tmp_path / "Doc_Chronology.txt").write_text(read_text, encoding="utf-8", newline="\n")
    part = {"doc_id": "Doc_Chronology",
            "text_sha1": hashlib.sha1(read_text.encode("utf-8")).hexdigest()}
    assert link_shift(part, corpus_text, [tmp_path]) == 1
    same = {"doc_id": "Doc_Chronology",
            "text_sha1": hashlib.sha1(corpus_text.encode("utf-8")).hexdigest()}
    assert link_shift(same, corpus_text, [tmp_path]) == 0
    (tmp_path / "Doc_Chronology.txt").write_text("1901\nOtra cosa.", encoding="utf-8")
    assert link_shift(part, corpus_text, [tmp_path]) is None


def reached(doc, target, entity, text="x"):
    return Reached(0, doc, "ut", target, text, "e1", "name", entity)


def test_pairs_score_recall_on_shared_targets_and_list_entities_with_two_targets():
    rs = [
        reached("A", 3395, "partido"), reached("B", 3395, "partido"),   # same page, merged
        reached("C", 3395, "partido-2"),                                  # same page, apart
        reached("A", 3429, "mistral"), reached("B", 3429, "mistral"),
        reached("C", 3399, "mistral"),                                    # another page
        reached("A", 801, "andes"), reached("A", 801, "andes-2"),         # one document only
        reached("D", 720, None),                                          # not in the graph
    ]
    s = pair_scores(rs)
    # 3395: A-B same, A-C and B-C apart; 3429: A-B same. 801 pairs are within one document.
    assert (s["pairs_same_target"], s["pairs_same_target_same_entity"]) == (4, 2)
    assert set(s["conflicts"]) == {"mistral"}
    # Pages in several documents: 3395 (split) and 3429 (whole).
    assert (s["pages_shared"], s["pages_whole"]) == (2, 1)


def test_a_link_mostly_outside_an_entry_reaches_nothing():
    units = [{"part": "presentacion", "char_start": 0, "char_end": 41,
              "text": "Tras el fallecimiento de Aguirre Cerda, asumió."}]
    inventory = [{"id": "e1", "name": "Pedro Aguirre Cerda", "forms": ["Aguirre Cerda"]}]
    # The link covers "fallecimiento de Aguirre Cerda" (8-38): the name is 13 of its 30.
    assert entry_at(units, inventory, "presentacion", 8, 38) is None
    assert entry_at(units, inventory, "presentacion", 25, 38)["id"] == "e1"


def test_the_entry_closest_to_the_link_wins_over_a_longer_one_that_contains_it():
    text = "Estudió en la Escuela de Derecho de la Universidad de Chile y en el gobierno de Salvador Allende Gossens (1908-1973)."
    units = [{"part": "presentacion", "char_start": 0, "char_end": len(text), "text": text}]
    inventory = [
        {"id": "e1", "name": "Escuela de Derecho de la Universidad de Chile", "forms": []},
        {"id": "e2", "name": "Universidad de Chile", "forms": []},
        {"id": "e3", "name": "gobierno de Salvador Allende Gossens", "forms": []},
        {"id": "e4", "name": "Salvador Allende", "forms": ["Salvador Allende Gossens"]},
    ]
    s = text.index("Universidad de Chile")
    assert entry_at(units, inventory, "presentacion", s, s + 20)["id"] == "e2"
    s = text.index("Salvador Allende Gossens (1908-1973)")
    assert entry_at(units, inventory, "presentacion", s, s + 36)["id"] == "e4"


def test_a_link_inside_a_longer_name_is_not_tight():
    # The editors linked «Universidad de Chile» inside «Escuela de Derecho de la Universidad
    # de Chile», which the inventory declared whole: 9 such mentions were half of the missed
    # pairs of corpus-v3-01, and none is a split.
    from eval_links import entry_and_cover_at, tight

    text = "Estudió en la Escuela de Derecho de la Universidad de Chile."
    units = [{"part": "presentacion", "char_start": 0, "char_end": len(text), "text": text}]
    school = {"id": "e1", "name": "Escuela de Derecho de la Universidad de Chile", "forms": []}
    start = text.index("Universidad de Chile")
    entry, cover = entry_and_cover_at(units, [school], "presentacion", start, start + 20)
    assert entry is school and 0.4 < cover < 0.5
    inside = Reached(1, "A", "ut", 720, "Universidad de Chile", "e1", school["name"], "k", cover)
    assert not tight(inside)
    # A short form the document itself uses is the whole of what the link spans.
    short = {"id": "e2", "name": "Augusto Pinochet Ugarte", "forms": ["Pinochet"]}
    text2 = "El general Pinochet asumió."
    units2 = [{"part": "presentacion", "char_start": 0, "char_end": len(text2), "text": text2}]
    entry, cover = entry_and_cover_at(units2, [short], "presentacion", 11, 19)
    assert entry is short and cover == 1.0
    assert tight(Reached(1, "A", "ut", 3, "Pinochet", "e2", short["name"], "k", cover))


def test_a_tight_link_names_the_entry_it_reached_and_a_wide_one_does_not():
    from eval_links import Reached, tight

    def reached(text, entry):
        return Reached(1, "Doc", "ui", 720, text, "e1", entry, "e_x")
    assert tight(reached("Universidad de Chile", "Universidad de Chile"))
    assert tight(reached("Pinochet", "Augusto Pinochet"))           # half of the words
    assert not tight(reached("Escuela de Derecho de la Universidad de Chile",
                             "Universidad de Chile"))
    assert not tight(reached("Pedro Aguirre Cerda (1879-1941)", None))


def test_without_a_graph_the_links_are_scored_on_the_inventories_alone():
    rs = [Reached(0, "A", "ut", 1, "Partido Radical", "e1", "Partido Radical", None),
          Reached(0, "A", "ut", 2, "juventud", None, None, None),
          # The university inside the school's name: reached, but not tightly.
          Reached(0, "B", "ut", 3, "Universidad de Chile", "e9",
                  "Escuela de Derecho de la Universidad de Chile", None, 0.4),
          Reached(0, "B", "od", 5, "retrato", None, None, None)]
    assert entry_rates(rs) == {"od": (1, 0, 0), "ut": (3, 2, 1)}
