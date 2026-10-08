"""Guardrails on the stored data.

Every input segments into exact spans of itself, and every saved extraction still loads under
the current contract and still points at the text it came from. The saved outputs are paid
for; a contract change that breaks them should fail here, not halfway through a load.
"""

from pathlib import Path

import pytest

from extraction.schema import DocumentExtraction, verify_provenance
from extraction.segment import split_blocks, split_sentences

DATA = Path(__file__).resolve().parent.parent / "data"
INPUTS = sorted((DATA / "input").glob("*.txt"))
# Named runs only. Files directly in data/output/ are ad hoc, and legacy-v1/ predates the
# versioned contract.
OUTPUTS = sorted(p for p in (DATA / "output").glob("*/*.json") if p.parent.name != "legacy-v1")


def _doc(path: Path) -> DocumentExtraction:
    return DocumentExtraction.model_validate_json(path.read_text(encoding="utf-8"))


def _input_of(doc: DocumentExtraction) -> Path:
    return DATA / "input" / f"{doc.source.doc_id}.txt"


@pytest.mark.parametrize("path", INPUTS, ids=lambda p: p.stem)
def test_units_are_exact_ordered_spans_of_the_input(path):
    text = path.read_text(encoding="utf-8")
    for split in (split_sentences, split_blocks):
        units = split(text)
        assert units
        for i, u in enumerate(units):
            assert u.index == i
            assert text[u.start:u.end] == u.text
        assert all(a.end <= b.start for a, b in zip(units, units[1:]))


@pytest.mark.parametrize("path", OUTPUTS, ids=lambda p: f"{p.parent.name}/{p.stem}")
def test_saved_extraction_loads_under_the_current_contract(path):
    assert _doc(path).triples


# Runs whose input has since been renamed (the luna* runs, on the pre-rename Pedro Aguirre
# Cerda text) can only be loaded, not checked against their source.
@pytest.mark.parametrize(
    "path", [p for p in OUTPUTS if _input_of(_doc(p)).exists()],
    ids=lambda p: f"{p.parent.name}/{p.stem}",
)
def test_saved_extraction_provenance_still_holds(path):
    doc = _doc(path)
    assert verify_provenance(doc, _input_of(doc).read_text(encoding="utf-8")) == []


@pytest.mark.parametrize("path", [p for p in INPUTS if p.stem != "sample_synthetic"],
                         ids=lambda p: p.stem)
def test_every_input_article_has_its_published_source(path):
    # CC BY-SA attribution, and the link from a statement back to its published page.
    from extraction.sources import published_source

    title = path.stem.removesuffix("_Chronology")
    assert published_source(title).get("url"), f"add {title!r} to data/input/sources.json"
