"""Segmentation rules that provenance and per-unit cost depend on."""

from extraction.segment import build_context, split_blocks, split_sentences


def texts(text):
    return [s.text for s in split_sentences(text)]


def test_inline_citation_is_not_split():
    assert texts("Fue publicado (Santiago: Ed. Universitaria, 1990. p. 23). Luego viajó.") == [
        "Fue publicado (Santiago: Ed. Universitaria, 1990. p. 23).",
        "Luego viajó.",
    ]


def test_abbreviations_and_initials_do_not_end_a_sentence():
    assert texts("Viajó a EE.UU. en 1945 y volvió.") == ["Viajó a EE.UU. en 1945 y volvió."]
    assert texts("Trabajó en la Cía. Sudamericana de Vapores. Después fue ministro.") == [
        "Trabajó en la Cía. Sudamericana de Vapores.",
        "Después fue ministro.",
    ]
    assert texts("El autor era Pedro J. Montt. Ocurrió en 1891.") == [
        "El autor era Pedro J. Montt.",
        "Ocurrió en 1891.",
    ]


def test_blank_line_ends_a_unit_without_punctuation():
    assert texts("Presentación\n\nEl texto empieza.") == ["Presentación", "El texto empieza."]


def test_blocks_keep_the_date_with_its_entry():
    blocks = split_blocks("1938\n25 de octubre. Es elegido.\n\n1941\nFallece en Santiago.\n")
    assert [b.text for b in blocks] == [
        "1938\n25 de octubre. Es elegido.",
        "1941\nFallece en Santiago.",
    ]


def test_short_document_is_its_own_context():
    text = "Una oración. Otra oración."
    assert build_context(text, 13, 26, max_chars=100) == (text, 0, len(text))


def test_long_document_context_is_a_fixed_grid():
    # Units inside one grid segment share a byte-identical context, which is what keeps
    # the prompt prefix cacheable.
    text = "".join(f"Oración número {i:03d}. " for i in range(100))
    units = split_sentences(text)
    first, second = units[0], units[1]
    ctx_a = build_context(text, first.start, first.end, max_chars=500)
    ctx_b = build_context(text, second.start, second.end, max_chars=500)
    assert ctx_a == ctx_b
    for u in units:
        ctx, start, end = build_context(text, u.start, u.end, max_chars=500)
        assert start <= u.start and u.end <= end and ctx == text[start:end]


def test_ordinary_words_that_look_like_abbreviations_still_end_a_sentence():
    assert texts("Le ofrecieron el cargo y dijo que no. Luego partió a Europa.") == [
        "Le ofrecieron el cargo y dijo que no.",
        "Luego partió a Europa.",
    ]
    assert texts("Vivió en la calle No. 5 de Santiago.") == ["Vivió en la calle No. 5 de Santiago."]
