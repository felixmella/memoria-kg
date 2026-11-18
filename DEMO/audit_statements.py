"""CLI: a sample of extracted statements as a sheet to label by hand, and its scores.

Nothing in the pipeline measures whether a statement says what its sentence says. This draws
a reproducible sample from a run -- stratified by document, so every minisite is in it in
proportion to what was extracted from it -- and writes one row per statement: the sentence,
the statement in compact notation, its time, and columns to fill in:

    faithful   si / no       the sentence states it (an inference the text makes counts)
    roles      si / no       participants and roles right (the subject is who acts, ...)
    complete   si / no       no participant the sentence gives was dropped
    time       si / no / vago  the time is right, wrong, or right but vaguer than the text
    note       free text

A triple run (schema version 2) is sampled the same way, its triple written
`subject —predicate→ object`, so the two structures can be labelled with one sheet format.

    python audit_statements.py sample data/output/pilot-v3-01 --n 100 --seed 1
    python audit_statements.py score data/audit/pilot-v3-01-statements.csv

`sample` writes data/audit/<run>-statements.csv (semicolon-separated UTF-8 with BOM, as
`audit_alignment.py`) and refuses to replace a sheet, which may hold labels. Each row has a
`key` from the document, the unit and the statement, so labels can be carried to a re-export.
`score` prints, per column, the share of "si" among the labelled rows with a Wilson 95%
interval.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import math
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Dict, List, Tuple

from extraction.docgraph import DocumentGraph, compact
from extraction.reader import read_extraction

AUDIT_DIR = Path(__file__).resolve().parent / "data" / "audit"
LABELS = ["faithful", "roles", "complete", "time"]
FIELDS = ["key", "document", "unit", "part", "sentence", "statement", "time_value",
          "time_raw", "anomalies", *LABELS, "note"]


def rows_of(path: Path) -> List[dict]:
    """One row per statement (or triple) of a saved extraction, labels empty."""
    doc = read_extraction(path)
    rows = []
    if isinstance(doc, DocumentGraph):
        names = doc.names
        for st in doc.statements:
            p = st.provenance
            rows.append({"document": doc.source.doc_id, "unit": p.unit_index, "part": p.part,
                         "sentence": p.text, "statement": compact(st, names, with_time=False),
                         "time_value": st.time.value if st.time else "",
                         "time_raw": (st.time.raw_mention or "") if st.time else "",
                         "anomalies": " | ".join(st.anomalies)})
    else:
        for t in doc.triples:
            p = t.provenance
            subj = t.subject.canonical_guess
            obj = t.object.canonical_guess if t.object else "∅"
            rows.append({"document": doc.source.doc_id, "unit": p.unit_index,
                         "part": getattr(p, "part", None) or "", "sentence": p.text,
                         "statement": f"{subj} —{t.predicate_raw}→ {obj}",
                         "time_value": t.temporal.value if t.temporal else "",
                         "time_raw": (t.temporal.raw_mention or "") if t.temporal else "",
                         "anomalies": " | ".join(t.anomalies)})
    for r in rows:
        digest = hashlib.sha1(f"{r['document']}|{r['unit']}|{r['statement']}".encode("utf-8"))
        r["key"] = digest.hexdigest()[:12]
    return rows


def stratified(rows_by_doc: Dict[str, List[dict]], n: int, seed: int) -> List[dict]:
    """`n` rows, each document's share proportional to its rows (largest remainders), drawn
    with one seeded generator; returned in document and unit order."""
    total = sum(len(r) for r in rows_by_doc.values())
    n = min(n, total)
    quotas = {d: n * len(r) / total for d, r in rows_by_doc.items()}
    counts = {d: int(q) for d, q in quotas.items()}
    for d in sorted(quotas, key=lambda d: (counts[d] - quotas[d], d))[:n - sum(counts.values())]:
        counts[d] += 1
    rng = random.Random(seed)
    picked = []
    for d in sorted(rows_by_doc):
        picked += rng.sample(rows_by_doc[d], counts[d])
    return sorted(picked, key=lambda r: (r["document"], r["unit"]))


def wilson(k: int, n: int, z: float = 1.96) -> Tuple[float, float]:
    if not n:
        return (0.0, 0.0)
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return (max(0.0, centre - half), min(1.0, centre + half))


def score(sheet: Path) -> Dict[str, Counter]:
    with sheet.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f, delimiter=";"))
    counts = {label: Counter((r.get(label) or "").strip().lower() for r in rows)
              for label in LABELS}
    print(f"{sheet.name}: {len(rows)} rows")
    for label in LABELS:
        c = counts[label]
        labelled = sum(v for k, v in c.items() if k)
        yes = c.get("si", 0) + c.get("sí", 0)
        if not labelled:
            print(f"  {label:<9} not labelled")
            continue
        lo, hi = wilson(yes, labelled)
        rest = ", ".join(f"{k} {v}" for k, v in sorted(c.items()) if k and k not in ("si", "sí"))
        print(f"  {label:<9} {yes}/{labelled} si = {yes / labelled:.0%} "
              f"(95% {lo:.0%}-{hi:.0%})" + (f"; {rest}" if rest else ""))
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sample", help="write a sheet to label")
    s.add_argument("run", type=Path, help="a run folder (or one extraction file)")
    s.add_argument("--n", type=int, default=100)
    s.add_argument("--seed", type=int, default=1)
    s.add_argument("--out", type=Path, default=None)
    c = sub.add_parser("score", help="precision per column of a labelled sheet")
    c.add_argument("sheet", type=Path)
    args = parser.parse_args()

    if args.cmd == "score":
        score(args.sheet)
        return
    files = sorted(args.run.glob("*.json")) if args.run.is_dir() else [args.run]
    by_doc: Dict[str, List[dict]] = defaultdict(list)
    for f in files:
        for r in rows_of(f):
            by_doc[r["document"]].append(r)
    if not by_doc:
        sys.exit(f"No statements in {args.run}")
    out = args.out or AUDIT_DIR / f"{args.run.name if args.run.is_dir() else args.run.stem}-statements.csv"
    if out.exists():
        sys.exit(f"{out} exists and may hold labels; pass another --out.")
    picked = stratified(by_doc, args.n, args.seed)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS, delimiter=";", extrasaction="ignore")
        writer.writeheader()
        for r in picked:
            writer.writerow({**r, **{label: "" for label in LABELS}, "note": ""})
    per_doc = Counter(r["document"] for r in picked)
    print(f"{len(picked)} of {sum(len(v) for v in by_doc.values())} statements -> {out}")
    for d, k in sorted(per_doc.items()):
        print(f"  {k:>4}  {d}")


if __name__ == "__main__":
    main()
