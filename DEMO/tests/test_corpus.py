"""The corpus collector: a minisite page -> the text files the extraction reads.

The page below is written by hand in the site's markup (the boxes `UT_texto_presentacion`
and `ut_cronologia_simple`, the editors' `mark_*` links); its text is invented.
"""

from corpus import (html_to_text, parse_chronology, parse_listing, parse_minisite,
                    split_epigraph, stem_for)

PAGE = """<html><head><title>Ana Pérez (1900-1980) - Memoria Chilena</title></head><body>
<div class="col9"><div class="presentacion margenabajo0">
<h1 class="titulo aid-1 cid-502">Ana Pérez (1900-1980)</h1></div></div>
<div id="presentacion"><div id="zzz"><div id="UT_texto_presentacion" class="articulocompleto tabs">
\t\t\t<p style="text-align: center; "><em>"Enseñar es<br>
aprender dos veces"</em></p>
<p style="text-align: center; ">Ana Pérez, en una carta.</p>
<p style="text-align: justify; ">Ana Pérez nació en
  <a class="mark_ut" href="w3-article-801.html">Los Andes</a> y estudió en la
<a class="mark_ut" href="w3-article-720.html">Universidad de Chile</a>.</p>
<p>Fue amiga de <a class="mark_ui" href="w3-article-93132.html">Pedro Urdemales</a>&nbsp;y
publicó <a class="mark_od" href="w3-article-8369.html"><em>Cuentos</em></a> (1930).</p>
<p>Ver también <a href="w3-article-5.html">este enlace</a>.</p>
<div style="display:none"></div></div></div></div>
<div id="cronologia"><div id="ut_cronologia_simple" class="recuadros">
<p class="fecha"><span class="pv-branch"><span class="pvid-1">1900</span></span></p>
<div class="seccion cid-508"><h2>Descripción</h2><p>Nace en <a class="mark_ut" href="w3-article-801.html">Los Andes</a>.</p></div>
<div style="display:none"></div>
<p class="fecha"><span>1930</span></p>
<div class="seccion cid-508"><h2>Descripción:</h2><p>Publica <em>Cuentos</em>.</p></div>
</div></div>
</body></html>"""


def test_minisite_texts_in_the_format_of_the_pilot_inputs():
    site = parse_minisite(PAGE, 1)
    assert site.title == "Ana Pérez (1900-1980)"
    assert site.narrative == (
        "Ana Pérez nació en Los Andes y estudió en la Universidad de Chile.\n\n"
        "Fue amiga de Pedro Urdemales y publicó Cuentos (1930).\n\n"
        "Ver también este enlace."
    )
    assert site.chronology == "1900\nNace en Los Andes.\n\n1930\nPublica Cuentos."
    assert site.chronology_entries == 2


def test_the_epigraph_is_set_apart_not_lost():
    site = parse_minisite(PAGE, 1)
    assert site.epigraph == '"Enseñar es\naprender dos veces"\n\nAna Pérez, en una carta.'
    assert "Enseñar" not in site.narrative


def test_a_text_of_centred_paragraphs_only_is_kept_as_the_text():
    epigraph, rest = split_epigraph('<p style="text-align: center">Solo esto.</p>')
    assert rest == ""
    page = PAGE.replace('<p style="text-align: justify; ">Ana', '<p style="text-align: center">Ana')
    page = page.replace("<p>Fue", '<p style="text-align: center">Fue')
    page = page.replace("<p>Ver", '<p style="text-align: center">Ver')
    site = parse_minisite(page, 1)
    assert site.narrative.startswith('"Enseñar es')
    assert site.epigraph == ""


def test_editor_links_have_exact_spans_in_the_text():
    site = parse_minisite(PAGE, 1)
    got = [(l.text, l.kind, l.target) for l in site.narrative_links]
    # A link without one of the editors' classes is not kept.
    assert got == [("Los Andes", "ut", 801), ("Universidad de Chile", "ut", 720),
                   ("Pedro Urdemales", "ui", 93132), ("Cuentos", "od", 8369)]
    for link in site.narrative_links:
        assert site.narrative[link.start:link.end] == link.text
    [chrono_link] = site.chronology_links
    assert site.chronology[chrono_link.start:chrono_link.end] == "Los Andes"
    assert chrono_link.target == 801


def test_whitespace_collapses_and_never_precedes_a_break():
    text, _ = html_to_text("<p>uno   dos\n tres </p>\n\n<p> cuatro<br>cinco</p>")
    assert text == "uno dos tres\n\ncuatro\ncinco"


def test_chronology_entry_without_a_description_is_skipped():
    box = ('<p class="fecha"><span>1900</span></p><div class="seccion"><h2>Descripción</h2>'
           '</div><p class="fecha"><span>1901</span></p><div class="seccion"><h2>Descripción'
           '</h2><p>Algo ocurre.</p></div>')
    assert parse_chronology(box) == ("1901\nAlgo ocurre.", [], 1)


def test_listing_drops_the_footer_pages_and_repeats():
    page = ('<a href="w3-article-3647.html">Pedro Aguirre Cerda (1879-1941)</a>'
            '<a href="w3-article-3647.html"><img></a>'
            '<a href="w3-article-123834.html">Quiénes somos</a>'
            '<a href="w3-article-577.html">Yolando Pino: Cuentos</a>')
    assert parse_listing(page) == {3647: "Pedro Aguirre Cerda (1879-1941)",
                                   577: "Yolando Pino: Cuentos"}


def test_stems_are_valid_windows_filenames_and_keep_plain_titles():
    assert stem_for("Pedro Aguirre Cerda (1879-1941)") == "Pedro Aguirre Cerda (1879-1941)"
    assert stem_for("Yolando Pino: Cuentos folclóricos") == "Yolando Pino - Cuentos folclóricos"
    assert stem_for('¿Qué es "esto"? A/B.') == "¿Qué es 'esto' A-B"


def test_invisible_characters_are_dropped_from_texts_and_titles():
    page = PAGE.replace("Ana Pérez nació", "Ana Pe\u00adrez na\u200bció").replace(
        "<h1 class=\"titulo aid-1 cid-502\">Ana Pérez", "<h1 class=\"titulo aid-1 cid-502\">Ana Pe\u00adrez")
    site = parse_minisite(page, 1)
    assert site.narrative.startswith("Ana Perez nació en Los Andes")
    assert site.title == "Ana Perez (1900-1980)"
    assert all(site.narrative[l.start:l.end] == l.text for l in site.narrative_links)


def test_the_sites_notes_about_the_minisite_are_set_apart():
    page = PAGE.replace(
        "<p>Ver también",
        "<p><em>La actualización de este minisitio se publicó durante julio de 2023.</em></p>"
        "<p>Ver también")
    site = parse_minisite(page, 1)
    assert site.site_notes == ("La actualización de este minisitio se publicó durante julio de 2023.",)
    assert "este minisitio" not in site.narrative
    assert site.narrative.endswith("(1930).\n\nVer también este enlace.")
    assert all(site.narrative[l.start:l.end] == l.text for l in site.narrative_links)


def test_a_long_title_gives_a_short_stem_that_keeps_its_id():
    title = ("Antonio de Herrera y Tordesillas: Historia General de los hechos de los "
             "castellanos en las Islas y tierra firme del mar Océano")
    stem = stem_for(title, 643)
    assert len(stem) <= 100 and stem.endswith(" [643]")
    assert stem.startswith("Antonio de Herrera y Tordesillas - Historia General")
    assert stem_for("Pedro Aguirre Cerda (1879-1941)", 3647) == "Pedro Aguirre Cerda (1879-1941)"
