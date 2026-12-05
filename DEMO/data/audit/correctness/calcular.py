"""Calcula el resultado de la revisión de correctitud a partir de revision_final.xlsx.

    python calcular.py          (desde esta carpeta)

Da, por versión, las afirmaciones correctas, con un error menor e incorrectas, las unidades
completas (en total y por parte) y las que quedan sin afirmaciones, y las unidades que solo una
de dos versiones deja completas: las cifras de la revisión en el informe.
"""

from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

from openpyxl import load_workbook

BASE = Path(__file__).resolve().parent
ORDER = ["corpus-v3-01", "Referencia", "Grafo final", "Tripletas"]
VERDICTS = ["correcta", "error menor", "incorrecta"]
LABELS = {"correcta": "correctas", "error menor": "con un error menor", "incorrecta": "incorrectas"}
PAIRS = [("corpus-v3-01", "Referencia"), ("Referencia", "Grafo final"), ("Grafo final", "Tripletas"),
         ("corpus-v3-01", "Grafo final")]


def share(k: int, n: int) -> str:
    return f"{k} ({100 * k / n:.0f} %)" if n else "–"


def read(path: Path) -> dict:
    """Por unidad: la parte, si afirma hechos, y por versión su completitud y sus juicios."""
    ws = load_workbook(path, read_only=True)["Revisión"]
    rows = ws.iter_rows(values_only=True)
    head = next(rows)
    ix = {c: head.index(c) for c in head}
    units = {}
    for r in rows:
        u, v = r[ix["Unidad"]], r[ix["Versión"]]
        if not u:
            continue
        if not v:
            units[u] = {"parte": r[ix["Parte"]], "texto": r[ix["Juicio"]], "c": {}, "st": {x: [] for x in ORDER}}
        elif r[ix["N°"]] is None:
            units[u]["c"][v] = r[ix["Juicio"]]
        else:
            units[u]["st"][v].append(r[ix["Juicio"]])
    return units


def main():
    units = read(BASE / "revision_final.xlsx")
    facts = {u: x for u, x in units.items() if x["texto"] == "afirma hechos"}
    n_facts = len(facts)
    parts = Counter(x["parte"] for x in facts.values())
    st = {v: Counter(j for x in units.values() for j in x["st"][v]) for v in ORDER}
    n_st = {v: sum(st[v].values()) for v in ORDER}
    complete = {v: sum(x["c"].get(v) == "completa" for x in facts.values()) for v in ORDER}
    by_part = {v: {p: sum(x["c"].get(v) == "completa" for x in facts.values() if x["parte"] == p) for p in parts}
               for v in ORDER}
    empty = {v: sum(1 for x in facts.values() if not x["st"][v]) for v in ORDER}

    out = ["# Resultado de la revisión de correctitud", "",
           f"{len(units)} unidades, {n_facts} de ellas afirman hechos; {sum(n_st.values())} afirmaciones.", "",
           "| | " + " | ".join(ORDER) + " |", "|---|" + "---|" * len(ORDER),
           "| Afirmaciones revisadas | " + " | ".join(str(n_st[v]) for v in ORDER) + " |"]
    for verdict in VERDICTS:
        out.append(f"| {LABELS[verdict]} | " + " | ".join(share(st[v][verdict], n_st[v]) for v in ORDER) + " |")
    out.append(f"| Unidades completas, de {n_facts} | " + " | ".join(share(complete[v], n_facts) for v in ORDER) + " |")
    for p in sorted(parts):
        out.append(f"| {p}, de {parts[p]} | " + " | ".join(str(by_part[v][p]) for v in ORDER) + " |")
    out.append("| Unidades sin afirmaciones en el grafo | " + " | ".join(str(empty[v]) for v in ORDER) + " |")

    out += ["", f"Unidades que solo una de dos versiones deja completas, de las {n_facts} que afirman hechos:", "",
            "| Comparación | Solo la primera | Solo la segunda |", "|---|---|---|"]
    for x, y in PAIRS:
        b = sum(u["c"].get(x) == "completa" and u["c"].get(y) == "incompleta" for u in facts.values())
        c = sum(u["c"].get(x) == "incompleta" and u["c"].get(y) == "completa" for u in facts.values())
        out.append(f"| {x} frente a {y} | {b} | {c} |")
    sys.stdout.reconfigure(encoding="utf-8")
    print("\n".join(out))


if __name__ == "__main__":
    main()
