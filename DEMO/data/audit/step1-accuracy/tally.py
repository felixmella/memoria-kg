"""Unblind labels.txt with key.json and count, per model. Offline."""
import json
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
key = json.loads((HERE / "key.json").read_text(encoding="utf-8"))
NAMES = {"ref": "DeepSeek V4.1 Flash (ref)", "glm": "GLM-5.3-Flash", "v4f0731": "DeepSeek V4 Flash 0731"}
WRONG = {"X", "E", "P"}          # the stored fact is false or garbled
DETAIL = {"R", "T"}              # the fact is right, a role or its date is wrong
WEAK = {"L", "V", "T0", "D"}     # no error, but less than the unit gives
MINOR = {"g", "N", "e"}          # counted as correct

units = defaultdict(Counter)
sts = defaultdict(Counter)
codes = defaultdict(Counter)
where = defaultdict(list)
seen = set()
for line in (HERE / "labels.txt").read_text(encoding="utf-8").splitlines():
    if not line.strip() or line.startswith("#"):
        continue
    parts = line.split()
    uid, letter, complete = parts[0], parts[1], parts[2]
    seen.add((uid, letter))
    model = key[uid][letter]
    units[model][complete] += 1
    if len(parts) == 3:
        units[model]["silent"] += 1
    for item in parts[3:]:
        sid, lab = item.split("=")
        cs = set(lab.split("+"))
        sts[model]["n"] += 1
        for c in cs:
            codes[model][c] += 1
        if cs & WRONG:
            sts[model]["wrong"] += 1
            where[model].append(f"{uid} {sid}={lab}")
        elif cs & DETAIL:
            sts[model]["detail"] += 1
            where[model].append(f"{uid} {sid}={lab}")
        elif cs & WEAK:
            sts[model]["weak"] += 1
        else:
            sts[model]["correct"] += 1
missing = [(u, l) for u in key for l in "ABC" if (u, l) not in seen]
assert not missing, missing
# The contract (prompts_v3 AFIRMACION): a fact in which no entity participates is not
# extracted. In these units no entity participates, so nothing is owed: complete for all.
NO_ENTITY_UNITS = {"U14", "U23", "U36", "U50"}
contract = defaultdict(Counter)
for line in (HERE / "labels.txt").read_text(encoding="utf-8").splitlines():
    if line.strip() and not line.startswith("#"):
        uid, letter, complete = line.split()[:3]
        contract[key[uid][letter]]["y" if uid in NO_ENTITY_UNITS else complete] += 1

order = ["ref", "glm", "v4f0731"]
pct = lambda a, b: f"{100 * a / b:.0f}%" if b else "-"
rows = [
    ("Units complete (every fact, every participant)", lambda m: f"{units[m]['y']} of 50"),
    ("Units partly covered", lambda m: f"{units[m]['p']} of 50"),
    ("Units with nothing or almost nothing", lambda m: f"{units[m]['n']} of 50 ({units[m]['silent']} silent)"),
    ("Units complete, against the contract (no entity, nothing owed)", lambda m: f"{contract[m]['y']} of 50"),
    ("  partly / nothing", lambda m: f"{contract[m]['p']} / {contract[m]['n']}"),
    ("Statements", lambda m: str(sts[m]["n"])),
    ("  correct", lambda m: f"{sts[m]['correct']} ({pct(sts[m]['correct'], sts[m]['n'])})"),
    ("  faithful, but less than the unit gives", lambda m: f"{sts[m]['weak']} ({pct(sts[m]['weak'], sts[m]['n'])})"),
    ("  a role or the date wrong", lambda m: f"{sts[m]['detail']} ({pct(sts[m]['detail'], sts[m]['n'])})"),
    ("  false or garbled", lambda m: f"{sts[m]['wrong']} ({pct(sts[m]['wrong'], sts[m]['n'])})"),
    ("  faithful (not false or garbled)", lambda m: pct(sts[m]["n"] - sts[m]["wrong"], sts[m]["n"])),
]
print("|  |", " | ".join(NAMES[m] for m in order), "|")
print("|---|" + "---|" * len(order))
for label, fn in rows:
    print(f"| {label} |", " | ".join(fn(m) for m in order), "|")
print()
for m in order:
    print(NAMES[m], "codes:", dict(codes[m]))
    print("   errors at:", "; ".join(where[m]))
