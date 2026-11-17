"""The metrics tool reproduces the baseline of the plan (section 3) from build-01's files, and
computes the same indicators for a document-graph run."""

from pathlib import Path

import metrics

OUTPUT = Path(__file__).resolve().parent.parent / "data" / "output"
SNAPSHOTS = OUTPUT.parent / "snapshots"


def test_the_baseline_indicators_of_build_01():
    rows = metrics.indicators(metrics.load_run(str(OUTPUT / "build-01")))
    assert rows["Documents (files)"] == "7"
    assert rows["Minisites"] == "4"
    assert rows["Units with at least one item"] == "143"
    assert rows["Items"] == "363"
    assert rows["Predicates that are only a connective"] == "12 of 363 (3%)"
    assert rows["Predicates ending in a preposition"] == "237 of 363 (65%)"
    assert rows["  of them, in en/de/a/por/con/como"] == "230"
    assert rows["Mentions typed OTHER, narratives"] == "106 of 517 (21%)"
    assert rows["Mentions typed OTHER, chronologies"] == "6 of 177 (3%)"
    assert rows["Distinct entity names"] == "303"
    assert rows["Output characters per source character"] == "7.6"
    assert rows["Anomalies"] == "16 of 363 (4%) items"


def test_the_indicators_of_a_document_graph_run():
    rows = metrics.indicators(metrics.load_run(str(OUTPUT / "dev-v3-smoke")))
    assert rows["Contract version"] == "3 (document graph)"
    assert rows["Minisites"] == "2"
    assert rows["Items"] == "121"
    assert rows["Units with at least one item"] == "62 of the 63 (98%)"
    assert rows["Inventory entries"] == "58"
    assert rows["  cited by no statement"] == "15 of 58 (26%)"
    assert rows["Statements without any entity"] == "26 of 121 (21%)"
    assert rows["Arguments"] == "273: 138 entities, 135 literals"
    assert rows["  no_entity_argument"] == "26"


def test_columns_of_runs_print_side_by_side(capsys):
    metrics.print_table({
        "a": {"Items": "1", "Only in a": "x"},
        "b": {"Items": "2"},
    })
    assert capsys.readouterr().out.splitlines() == [
        "Indicator | a | b", "Items     | 1 | 2", "Only in a | x | -"]


def test_the_reference_numbers_of_the_build_02_graph():
    import gzip
    import json

    snapshot = json.load(gzip.open(SNAPSHOTS / "build-02.json.gz", "rt", encoding="utf-8"))
    rows = metrics.graph_indicators(snapshot)
    assert rows["Graph model"] == "triples (SUBJECT, OBJECT)"
    assert (rows["Sources"], rows["Statements"], rows["Entities"], rows["Predicates"]) == (
        "4", "363", "216", "153")
    assert rows["  typed OTHER"] == "49 of 216 (23%)"
    assert rows["  with several members"] == "56"
    assert rows["  used by one statement"] == "82"
    assert rows["Statements that name one entity twice"] == "14"
    assert rows["Type-crossing merges"] == "31"
    assert rows["Relationships"].endswith("(1420)")
    assert "judge:match 106" in rows["Statements by predicate route"]
    # Subject and object decisions together: exact 283 + 106, judge:match 29 + 60, ...
    assert rows["Entity decisions by route (mentions)"].startswith(
        "exact 389, judge:new 114, new:below-threshold 101, judge:match 89")
