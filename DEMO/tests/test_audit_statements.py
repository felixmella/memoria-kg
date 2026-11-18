"""The statement labelling sheet: a reproducible stratified sample, and its scores."""

import csv

from audit_statements import FIELDS, score, stratified, wilson


def rows(doc, n):
    return [{"document": doc, "unit": i, "key": f"{doc}{i}"} for i in range(n)]


def test_each_document_gets_its_share_and_the_sample_is_reproducible():
    by_doc = {"A": rows("A", 60), "B": rows("B", 30), "C": rows("C", 10)}
    picked = stratified(by_doc, 20, seed=1)
    per_doc = {d: sum(1 for r in picked if r["document"] == d) for d in by_doc}
    assert per_doc == {"A": 12, "B": 6, "C": 2}
    assert picked == stratified(by_doc, 20, seed=1)
    assert picked != stratified(by_doc, 20, seed=2)
    assert picked == sorted(picked, key=lambda r: (r["document"], r["unit"]))


def test_largest_remainders_fill_the_sample_and_it_never_exceeds_the_rows():
    by_doc = {"A": rows("A", 1), "B": rows("B", 1), "C": rows("C", 1)}
    assert len(stratified(by_doc, 2, seed=0)) == 2
    assert len(stratified(by_doc, 10, seed=0)) == 3


def test_wilson_interval():
    lo, hi = wilson(45, 50)
    assert round(lo, 3) == 0.786 and round(hi, 3) == 0.957
    assert wilson(0, 0) == (0.0, 0.0)


def test_score_counts_only_labelled_rows(tmp_path, capsys):
    sheet = tmp_path / "s.csv"
    with sheet.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, delimiter=";")
        w.writeheader()
        for faithful, time in [("si", "si"), ("Sí", "vago"), ("no", ""), ("", "")]:
            w.writerow({k: "" for k in FIELDS} | {"faithful": faithful, "time": time})
    counts = score(sheet)
    out = capsys.readouterr().out
    assert "faithful  2/3 si = 67%" in out
    assert "roles     not labelled" in out
    assert counts["time"]["vago"] == 1
