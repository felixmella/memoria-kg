"""Hy4-flash's labels (labels2.txt) counted as tally.py counts the first three runs, and shown
beside them. Offline."""
import json
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
WRONG, DETAIL, WEAK = {"X", "E", "P"}, {"R", "T"}, {"L", "V", "T0", "D"}
NO_ENTITY_UNITS = {"U14", "U23", "U36", "U50"}


def count(path, keep):
    units, contract, sts = Counter(), Counter(), Counter()
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        parts = line.split()
        uid, letter, complete = parts[:3]
        if not keep(uid, letter):
            continue
        units[complete] += 1
        units["silent"] += len(parts) == 3
        contract["y" if uid in NO_ENTITY_UNITS else complete] += 1
        for item in parts[3:]:
            cs = set(item.split("=")[1].split("+"))
            sts["n"] += 1
            sts["wrong" if cs & WRONG else "detail" if cs & DETAIL else "weak" if cs & WEAK else "correct"] += 1
    return units, contract, sts


key = json.loads((HERE / "key.json").read_text(encoding="utf-8"))
cols = {name: count(HERE / "labels.txt", lambda u, l, m=m: key[u][l] == m)
        for name, m in (("Reference", "ref"), ("GLM-5.3-Flash", "glm"), ("V4 Flash 0731", "v4f0731"))}
cols["Hy4-flash"] = count(HERE / "labels2.txt", lambda u, l: True)
pct = lambda a, b: f"{100 * a / b:.0f}%" if b else "-"
print("| |", " | ".join(cols), "|")
print("|---|" + "---|" * len(cols))
for label, fn in (
    ("Statements", lambda u, c, s: str(s["n"])),
    ("false or garbled", lambda u, c, s: f"{s['wrong']} ({pct(s['wrong'], s['n'])})"),
    ("a role or the date wrong", lambda u, c, s: f"{s['detail']} ({pct(s['detail'], s['n'])})"),
    ("faithful, less than the unit gives", lambda u, c, s: f"{s['weak']} ({pct(s['weak'], s['n'])})"),
    ("correct", lambda u, c, s: f"{s['correct']} ({pct(s['correct'], s['n'])})"),
    ("Units complete", lambda u, c, s: f"{u['y']} of 50"),
    ("Units complete, under the prompt's rule on entities", lambda u, c, s: f"{c['y']} of 50"),
    ("Units silent", lambda u, c, s: str(u["silent"])),
):
    print(f"| {label} |", " | ".join(fn(*cols[k]) for k in cols), "|")
