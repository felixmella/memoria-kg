"""Guardrails on the stored data.

Every input segments into exact spans of itself, and every saved extraction still loads under
the contract version that wrote it and still points at the text it came from. The saved outputs
are paid for; a contract change that breaks them should fail here, not halfway through a load.
"""

from pathlib import Path
from typing import Dict

import pytest

from extraction.docgraph import DocumentGraph, verify_graph_provenance
from extraction.reader import Extraction, read_extraction
from extraction.schema import verify_provenance
from extraction.segment import split_blocks, split_sentences

DATA = Path(__file__).resolve().parent.parent / "data"
INPUTS = sorted((DATA / "input").glob("*.txt"))
# Named runs only. Files directly in data/output/ are ad hoc, and legacy-v1/ predates the
# versioned contract.
OUTPUTS = sorted(p for p in (DATA / "output").glob("*/*.json") if p.parent.name != "legacy-v1")


def _inputs_of(doc: Extraction) -> Dict[str, Path]:
    """The input file of each text the extraction read: one for a version 2 document, one per
    part of the minisite for a document graph."""
    if isinstance(doc, DocumentGraph):
        return {p.part: DATA / "input" / f"{p.doc_id}.txt" for p in doc.source.parts}
    return {"": DATA / "input" / f"{doc.source.doc_id}.txt"}


def _has_inputs(path: Path) -> bool:
    return all(p.exists() for p in _inputs_of(read_extraction(path)).values())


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
def test_saved_extraction_loads_under_its_contract_version(path):
    doc = read_extraction(path)
    assert doc.statements if isinstance(doc, DocumentGraph) else doc.triples


# Runs whose input has since been renamed (the luna* runs, on the pre-rename Pedro Aguirre
# Cerda text) can only be loaded, not checked against their source.
@pytest.mark.parametrize(
    "path", [p for p in OUTPUTS if _has_inputs(p)], ids=lambda p: f"{p.parent.name}/{p.stem}",
)
def test_saved_extraction_provenance_still_holds(path):
    doc = read_extraction(path)
    texts = {part: p.read_text(encoding="utf-8") for part, p in _inputs_of(doc).items()}
    if isinstance(doc, DocumentGraph):
        assert verify_graph_provenance(doc, texts) == []
    else:
        assert verify_provenance(doc, texts[""]) == []


@pytest.mark.parametrize("path", [p for p in INPUTS if p.stem != "sample_synthetic"],
                         ids=lambda p: p.stem)
def test_every_input_article_has_its_published_source(path):
    # CC BY-SA attribution, and the link from a statement back to its published page.
    from extraction.sources import published_source

    title = path.stem.removesuffix("_Chronology")
    assert published_source(title).get("url"), f"add {title!r} to data/input/sources.json"
