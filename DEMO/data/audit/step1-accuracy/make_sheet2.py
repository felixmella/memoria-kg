"""The same 50 units as make_sheet.py, for Hy4-flash, added to step 1 afterwards (Ling-3.0-flash
failed its pilot and has no run on the 100). Each unit's statements from eval100-hy4-flash and
eval100-glm-5.3-flash are shown as A and B in an order drawn per unit, so Hy4-flash is
labelled blind and GLM-5.3-Flash a second time, which measures the labeller's consistency.
Writes sheet2.md and key2.json; the units are drawn as make_sheet.py draws them, and checked
against sheet.md. Offline; run from DEMO/:  python make_sheet2.py"""
import json
import random
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNS = {"hy4": "eval100-hy4-flash", "glm": "eval100-glm-5.3-flash"}
POOL_FROM = "eval100-deepseek-v4.1-flash"     # the units are the text's, the same in every run
N_UNITS, SEED, ORDER_SEED = 50, 20261126, 20261127
O = Path("data/output")

ref = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in (O / POOL_FROM).glob("*.json")}
docs = {k: {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in (O / r).glob("*.json")}
        for k, r in RUNS.items()}
stems = sorted(ref)
pool = []
for s in stems:
    for k in RUNS:
        assert [u["text"] for u in docs[k][s]["units"]] == [u["text"] for u in ref[s]["units"]], (k, s)
    pool += [(s, u["unit_index"]) for u in ref[s]["units"] if len(u["text"].strip()) >= 25]
sample = random.Random(SEED).sample(pool, N_UNITS)
first = re.findall(r"^### (U\d\d) · .* · (\w+) (\d+) \(", (HERE / "sheet.md").read_text(encoding="utf-8"), re.M)
assert [(p, int(i)) for _, p, i in first] == [
    (next(u for u in ref[s]["units"] if u["unit_index"] == i)["part"], i) for s, i in sample]
rng = random.Random(ORDER_SEED)


def arg_text(a, inv):
    if a.get("entity"):
        e = inv.get(a["entity"])
        if e is None:
            return f"{a['role']}: [?{a['entity']}]"
        forms = [f for f in e.get("forms") or [] if f != e["name"]][:3]
        extra = f" ~ {' / '.join(forms)}" if forms else ""
        return f"{a['role']}: [{e['name']} · {e['type']}{extra}]"
    return f"{a['role']}: \"{a.get('literal')}\""


def time_text(t, units, here):
    if not t or t.get("value") is None:
        return "t: —"
    how = "explicit" if t.get("explicit") else "inferred"
    out = f"t: {t['value']} ({t.get('kind')}, {how}" + (f", «{t['raw_mention']}»" if t.get("raw_mention") else "") + ")"
    if not t.get("explicit"):
        year = re.match(r"-?\d{3,4}", str(t["value"]))
        if year:
            hits = [u for u in units if year.group(0) in u["text"] and u["unit_index"] != here][:2]
            for u in hits:
                out += f"\n          where {year.group(0)} is written: [{u['part'][:5]} {u['unit_index']}] {u['text'][:180]}"
            if not hits:
                out += f"\n          ({year.group(0)} is written nowhere else in the minisite)"
    return out


lines, key = [], {}
for n, (s, idx) in enumerate(sample, 1):
    units = ref[s]["units"]
    unit = next(u for u in units if u["unit_index"] == idx)
    prev = [u for u in units if u["part"] == unit["part"] and u["unit_index"] < idx]
    uid = f"U{n:02d}"
    lines.append(f"### {uid} · {ref[s]['source'].get('title') or s} · {unit['part']} {idx} ({unit['unit_kind']})")
    if prev:
        lines.append(f"before: {prev[-1]['text'][-300:]}")
    lines.append(f"TEXT: {unit['text']}")
    order = list(RUNS)
    rng.shuffle(order)
    key[uid] = {}
    for letter, k in zip("AB", order):
        key[uid][letter] = k
        d = docs[k][s]
        inv = {e["id"]: e for e in d["inventory"]}
        sts = [st for st in d["statements"] if st["provenance"]["unit_index"] == idx]
        missing = idx in (d["coverage"].get("unit_missing") or [])
        if not sts:
            lines.append(f"{letter}: (no statements{'; unit unanswered' if missing else ''})")
            continue
        lines.append(f"{letter}:")
        for j, st in enumerate(sts, 1):
            args = "; ".join(arg_text(a, inv) for a in st["args"])
            lines.append(f"  {letter}{j}. {st['predicate']}({args})")
            lines.append(f"      {time_text(st.get('time'), units, idx)}")
            if st.get("notes"):
                lines.append(f"      notes: {st['notes'][:160]}")
    lines.append("")

(HERE / "sheet2.md").write_text("\n".join(lines), encoding="utf-8")
(HERE / "key2.json").write_text(json.dumps(key, indent=1), encoding="utf-8")
print(f"{N_UNITS} units, the same as sheet.md")
