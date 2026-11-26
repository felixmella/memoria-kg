"""A blind accuracy sheet (an informal pass of ROADMAP 8.8's labelling): the same units of
eval-100 for each contender, every unit's statements shown as A/B/C in an order drawn per
unit. The key is written to key.json, which is not read until the labels are in.
Offline; run from DEMO/:  python make_sheet.py"""
import json
import random
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNS = {"ref": "eval100-deepseek-v4.1-flash", "glm": "eval100-glm-5.3-flash",
        "v4f0731": "eval100-deepseek-v4-flash"}
N_UNITS = 50
SEED = 20261126
O = Path("data/output")

docs = {k: {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in (O / r).glob("*.json")}
        for k, r in RUNS.items()}
stems = sorted(set.intersection(*[set(d) for d in docs.values()]))
assert len(stems) == 100, len(stems)
pool = []
for s in stems:
    texts = [u["text"] for u in docs["ref"][s]["units"]]
    for k in RUNS:
        assert [u["text"] for u in docs[k][s]["units"]] == texts, (k, s)
    pool += [(s, u["unit_index"]) for u in docs["ref"][s]["units"] if len(u["text"].strip()) >= 25]
rng = random.Random(SEED)
sample = rng.sample(pool, N_UNITS)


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
    ref = docs["ref"][s]
    units = ref["units"]
    unit = next(u for u in units if u["unit_index"] == idx)
    prev = [u for u in units if u["part"] == unit["part"] and u["unit_index"] < idx]
    uid = f"U{n:02d}"
    lines.append(f"### {uid} · {ref['source'].get('title') or s} · {unit['part']} {idx} ({unit['unit_kind']})")
    if prev:
        lines.append(f"before: {prev[-1]['text'][-300:]}")
    lines.append(f"TEXT: {unit['text']}")
    order = list(RUNS)
    rng.shuffle(order)
    key[uid] = {}
    for letter, k in zip("ABC", order):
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

(HERE / "sheet.md").write_text("\n".join(lines), encoding="utf-8")
(HERE / "key.json").write_text(json.dumps(key, indent=1), encoding="utf-8")
print(f"{N_UNITS} units from {len({s for s, _ in sample})} minisites; "
      f"parts: {sum(1 for s, i in sample if next(u for u in docs['ref'][s]['units'] if u['unit_index'] == i)['part'] == 'presentacion')} narrative")
