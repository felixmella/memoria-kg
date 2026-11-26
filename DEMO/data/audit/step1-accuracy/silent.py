"""Narrative sentences one run leaves silent and the other does not: how many, and a sample to
judge whether the silence follows the contract (no fact with an entity) or misses one.
Offline; run from DEMO/."""
import json
import random
from pathlib import Path

O = Path("data/output")
A, B = "eval100-glm-5.3-flash", "eval100-deepseek-v4.1-flash"
docs = {r: {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in (O / r).glob("*.json")} for r in (A, B)}


def fmt(st, inv):
    out = []
    for a in st["args"]:
        if a.get("entity"):
            e = inv.get(a["entity"])
            out.append(f"{a['role']}: [{e['name'] if e else '?'}]")
        else:
            out.append(f"{a['role']}: \"{a.get('literal')}\"")
    return f"{st['predicate']}({'; '.join(out)})"


only = {A: [], B: []}
for s in docs[A]:
    has = {r: {st["provenance"]["unit_index"] for st in docs[r][s]["statements"]} for r in (A, B)}
    for u in docs[B][s]["units"]:
        if u["part"] != "presentacion":
            continue
        i = u["unit_index"]
        if i not in has[A] and i in has[B]:
            only[A].append((s, i))
        if i not in has[B] and i in has[A]:
            only[B].append((s, i))
print(f"narrative sentences silent in GLM only: {len(only[A])}; in the reference only: {len(only[B])}")
rng = random.Random(7)
for silent, other, n in ((A, B, 30), (B, A, 12)):
    print(f"\n======== silent in {silent.replace('eval100-', '')}, with {other.replace('eval100-', '')}'s statements ========")
    for k, (s, i) in enumerate(rng.sample(only[silent], n), 1):
        d = docs[other][s]
        inv = {e["id"]: e for e in d["inventory"]}
        unit = next(u for u in d["units"] if u["unit_index"] == i)
        print(f"[{k}] {s[:45]} #{i}: {unit['text'][:400]}")
        for st in d["statements"]:
            if st["provenance"]["unit_index"] == i:
                print("     -", fmt(st, inv))
