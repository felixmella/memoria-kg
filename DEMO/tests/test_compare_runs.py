"""compare_runs.py on saved pilot runs: the measures of the evaluation's rule, a minisite the run
did not write counted against it, and the cut to the same texts."""

from pathlib import Path

import compare_runs as cr

OUT = Path(cr.__file__).resolve().parent / "data" / "output"


def test_a_run_is_measured_as_the_pilots_table_records_it():
    m = cr.measures(OUT / "pilot-final-glm-5.3-flash")
    # EXPERIMENTS.md, "The pilots of the candidate models": GLM-5.3-Flash's column.
    assert (m["docs"], m["units"], m["unanswered"]) == (2, 86, 5)
    assert (m["calls"], m["failed_calls"], m["detections"]) == (14, 2, 13)
    assert (m["statements"], m["without_entity"], m["unanchored"], m["statements_with_errors"]) == (118, 3, 8, 2)
    assert (m["entries"], m["entries_with_errors"]) == (87, 2)
    assert (m["links"], m["links_declared"]) == (19, 16)
    assert round(m["cost"], 3) == 0.026 and m["lost"] == 0


def test_a_minisite_the_run_did_not_write_counts_against_it():
    m = cr.measures(OUT / "pilot-final-ling-3.0-flash-thinking")
    # One written; Juan Antonio Ríos lost its inventory at the cap twice: its 42 units are
    # unanswered and its two calls failed.
    assert (m["docs"], m["lost"], m["units"], m["unanswered"]) == (1, 1, 86, 42)
    assert (m["calls"], m["failed_calls"]) == (11, 4)
    assert m["failure_kinds"]["length (lost)"] == 2
    assert cr.units_of("Juan Antonio Ríos (1888-1946)") == 42


def test_cut_to_the_same_texts_a_run_is_measured_on_those_alone():
    boxeo = "El boxeo en Chile (1897-1985)"
    m = cr.measures(OUT / "pilot-final-glm-5.3-flash", only={boxeo})
    assert (m["docs"], m["units"], m["statements"], m["lost"]) == (1, 44, 53, 0)
    # Cut to written minisites, a run's lost ones are not counted: that is the other view.
    cut = cr.measures(OUT / "pilot-final-ling-3.0-flash-thinking", only={boxeo})
    assert (cut["docs"], cut["lost"], cut["units"]) == (1, 0, 44)
    assert "| Minisites | 1 (1 lost) |" in cr.table(
        {"x": cr.measures(OUT / "pilot-final-ling-3.0-flash-thinking")}, markdown=True)
