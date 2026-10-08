"""The guards build_raw_triple applies to every method's output alike."""

from extraction.schema import (
    EntityMention, EntityType, LLMTriple, Provenance, TemporalInfo, TemporalKind, UnitKind,
    appears_in, build_raw_triple,
)

UNIT = Provenance(unit_index=3, unit_kind=UnitKind.SENTENCE, char_start=0, char_end=40,
                  text="Ingresa a la Escuela Militar en 1896.")


def triple(subject_surface):
    return LLMTriple(
        subject=EntityMention(surface=subject_surface, canonical_guess="Carlos Ibáñez del Campo",
                              type=EntityType.PERSON),
        predicate_raw="ingresar a",
        object=EntityMention(surface="Escuela Militar", canonical_guess="Escuela Militar",
                             type=EntityType.ORG),
        temporal=TemporalInfo(value="1896", kind=TemporalKind.YEAR, explicit=True,
                              raw_mention="1896"),
        confidence=0.9, notes=None,
    )


def test_a_surface_must_appear_as_whole_words():
    assert appears_in("Chile", "Llegó a Chile en 1939.")
    assert not appears_in("Chile", "la edición chilena de Desolación")
    assert appears_in("el giro", "dio un vuelco al giro de su obra")  # contracted article
    assert appears_in("Don Tinto", "el caballo «Don Tinto» ganó")       # typographic quotes


def test_a_surface_not_in_its_unit_is_stored_as_null_and_recorded():
    # An elided subject written out in full would otherwise enter the graph as an alias
    # that never appeared in the source.
    t = build_raw_triple(triple("Carlos Ibáñez del Campo"), UNIT)
    assert t.subject.surface is None and t.object.surface == "Escuela Militar"
    assert len(t.anomalies) == 1 and "does not occur in unit 3" in t.anomalies[0]


def test_a_clean_triple_has_no_anomalies():
    assert build_raw_triple(triple(None), UNIT).anomalies == []
