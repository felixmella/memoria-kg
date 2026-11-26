"""CLI: measure the entity judge on pairs of entries that share a name and a type.

The alignment judge decides whether an inventory entry is an entity the graph already holds.
The question it meets most often, and the one it can get wrong both ways, is the one a shared
name poses: the same thing seen from another minisite, or a homonym? This builds pairs whose
answer is known from a saved run and scores the judge on them:

- `linked` (same): two entries of one name and type, in different minisites, that the site's
  editors both linked to one page, the reference `eval_links.py` uses. `linked-hard` are the
  pairs whose descriptions look least alike (other years, few words in common), one per name;
  `linked-random` one pair per name at random.
- `homonym` (different): entries of one name and type that fall in different clusters of
  HOMONYMS, a short table of names the corpus uses for several things (two journals of one
  title; the juntas of 1810, 1891, 1924, 1932 and 1973), each cluster told by the page its
  entries are linked to or by the years of their statements. `homonym-same` are pairs inside
  one of those clusters.
- `toponym-level` (same, by policy): a place one minisite describes as a town and another as
  a province or region. Reported apart: that a place name is one node is a decision of this
  project, not something the editors recorded, and a few of these are different places.

Each pair is asked as the aligner asks it when the graph holds the first entry alone: the
second entry against an entity made from the first, among three other entities. That is the
state in which the judge has least to go by, and every shared entity passes through it once.
The prompt is built by the aligner's own code, so the benchmark follows its format.

    python judge_bench.py build data/output/corpus-v3-01 data/snapshots/corpus-v3-01-991.json.gz
    python judge_bench.py run --name final --budget 0.10     # paid: about USD 0.06 for 500 pairs
    python judge_bench.py report data/audit/judge-same-name/revised.jsonl data/audit/judge-same-name/final.jsonl

`revised.jsonl` holds the answers under the instructions of the revised process (v4),
`final.jsonl` under the final ones.

`run --system FILE` tries other instructions than the aligner's; `--fold dev` or `test` takes
half of the names, split by a hash of the name, to adjust on one half and confirm on the other.
`--max-tokens` and `--timeout` raise the aligner's output cap and timeout per call, for a judge
that reasons; the aligner itself keeps its own.
"""

from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import random
import re
import sys
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable, Dict, List, Optional

ROOT = Path(__file__).resolve().parent
BENCH_DIR = ROOT / "data" / "audit" / "judge-same-name"
PAIRS = BENCH_DIR / "pairs.json"
SEED = 7


# --------------------------------------------------------------------------------------
# The entries of a run, with the page the editors linked each to
# --------------------------------------------------------------------------------------


def collect(run_dir: Path, snapshot: Path, corpus_dir: Path) -> List[dict]:
    """Every entry of the run that reached the graph: what its document says of it, and the
    pages its tight editor links point to (`eval_links.tight`)."""
    import eval_links as el
    from extraction.docgraph import DocumentGraph, compact

    manifest = json.loads((corpus_dir / "manifest.json").read_text(encoding="utf-8"))
    links = json.loads((corpus_dir / "links.json").read_text(encoding="utf-8"))
    docs = {}
    for path in sorted(run_dir.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("run", {}).get("schema_version") == 3:
            docs[data["source"]["doc_id"]] = data
    mentions, _ = el.mentions_from_snapshot(snapshot)
    reached, _ = el.follow_links(docs, manifest, links, mentions, corpus_dir)
    targets = defaultdict(set)
    for r in reached:
        if r.entity and el.tight(r):
            targets[(r.doc_id, r.entry)].add(r.target)
    entries = []
    for doc_id, data in docs.items():
        graph = DocumentGraph.model_validate(data)
        names = graph.names
        stated, years = defaultdict(list), defaultdict(list)
        for s in graph.statements:
            for entity_id in {a.entity for a in s.args if a.entity}:
                stated[entity_id].append(compact(s, names))
                year = re.match(r"\d{4}", s.time.value or "")
                if year:
                    years[entity_id].append(int(year.group()))
        for e in graph.inventory:
            if (doc_id, e.id) in mentions:
                entries.append({
                    "doc": doc_id, "title": graph.source.title, "id": e.id, "name": e.name,
                    "type": e.type.value, "forms": e.forms, "description": e.description,
                    "time": e.time.value if e.time else None,
                    "statements": stated[e.id][:8],
                    "years": [min(years[e.id]), max(years[e.id])] if years[e.id] else None,
                    "targets": sorted(targets.get((doc_id, e.id), []))})
    return entries


# --------------------------------------------------------------------------------------
# Pairs with a known answer
# --------------------------------------------------------------------------------------


def name_key(text: str) -> str:
    return " ".join(re.findall(r"[^\W_]+(?:['’.\-][^\W_]+)*", text.casefold()))


def _between(e: dict, first: int, last: int) -> bool:
    return e["years"] is not None and first <= e["years"][0] and e["years"][1] <= last


def _says(e: dict, *words: str) -> bool:
    return any(w in (e["description"] or "").casefold() for w in words)


def _linked(e: dict, *pages: int) -> bool:
    return bool(set(e["targets"]) & set(pages))


# Names the corpus uses for several things: (name, type) -> the cluster of an entry, or None
# when the entry does not say which it is. A cluster is told by the page the editors linked
# the entry to (the numbers are Memoria Chilena's article ids) or by the years of its
# statements. Read from corpus-v3-01, where each of these names was one node.
HOMONYMS: Dict[tuple, Callable[[dict], Optional[str]]] = {
    ("aurora de chile", "WORK"): lambda e: "1812" if _linked(e, 3500) or _between(e, 1810, 1815)
    else "1938" if _linked(e, 636564) or _between(e, 1930, 1945) else None,
    ("chile ilustrado", "WORK"): lambda e: "1872" if _linked(e, 8381)
    else "1902" if _linked(e, 132343) else None,
    ("la democracia", "WORK"): lambda e: next((y for y in ("1888", "1899", "1891") if _says(e, y)), None),
    ("la hora", "WORK"): lambda e: "1930" if _says(e, "puente alto") else "1935" if _says(e, "1935") else None,
    ("la mujer", "WORK"): lambda e: "1877" if (_linked(e, 618435) and not _linked(e, 97168))
    or (_says(e, "1877") and not _says(e, "1897")) else "poema" if _says(e, "poema") else None,
    ("los nuevos", "WORK"): lambda e: "libro" if _linked(e, 543921)
    else "seccion" if _linked(e, 614164) or _says(e, "claridad") else None,
    ("nada", "WORK"): lambda e: "poema" if _says(e, "pezoa") else "libro" if _says(e, "urriola") else None,
    ("obras completas", "WORK"): lambda e: e["doc"],          # of a different author each
    ("prospecto", "WORK"): lambda e: e["doc"],                # of a different journal each
    ("partido nacional", "ORG"): lambda e: "xix" if _linked(e, 96628, 97364) or _between(e, 1850, 1935)
    else "1966" if _linked(e, 95215, 680) or _between(e, 1960, 1975) else None,
    ("pluma y lápiz", "WORK"): lambda e: "1900" if _linked(e, 774) else "1912" if _linked(e, 100725) else None,
    ("revista chilena", "WORK"): lambda e: "1875" if _linked(e, 3539) or _between(e, 1870, 1881)
    else "1917" if _linked(e, 334454, 97488) or _between(e, 1915, 1931) else None,
    ("revista de artes y letras", "WORK"): lambda e: "1884" if _linked(e, 31646) or _between(e, 1884, 1890)
    else "1918" if _linked(e, 3678) else None,
    ("revista de santiago", "WORK"): lambda e: None if len(e["targets"]) > 1
    else "1848" if _linked(e, 3680) or _between(e, 1848, 1855)
    else "1872" if _linked(e, 350150) or _between(e, 1870, 1873)
    else "1899" if _linked(e, 656292) or _between(e, 1897, 1899) else None,
    ("revista de valparaíso", "WORK"): lambda e: None if len(e["targets"]) > 1
    else "1842" if _linked(e, 100794, 97512) or _between(e, 1842, 1842)
    else "1873" if _linked(e, 97452) or _between(e, 1873, 1874) else None,
    ("junta de gobierno", "ORG"): lambda e: next((label for label, a, b in (
        ("1810", 1810, 1813), ("1891", 1891, 1891), ("1924", 1924, 1925), ("1932", 1932, 1932),
        ("1973", 1973, 1990)) if _between(e, a, b)), None),
    ("junta militar", "ORG"): lambda e: "1924" if _between(e, 1924, 1925)
    else "1973" if _between(e, 1973, 1990) else None,
    ("el monje", "WORK"): lambda e: "pelicula" if _says(e, "película") else "poema" if _says(e, "poema") else None,
    ("gaceta de chile", "WORK"): lambda e: "1818" if _says(e, "1818") else "revista",
}

_AREA = re.compile(r"\b(región|provincia|departamento|territorio)\b")
_TOWN = re.compile(r"\b(ciudad|puerto|localidad|comuna|villa|pueblo)\b")


def _level(e: dict) -> Optional[str]:
    text = e["description"].casefold()
    area, town = bool(_AREA.search(text)), bool(_TOWN.search(text))
    if area and not (town or "capital" in text):
        return "area"
    return "town" if town and not area else None


def unlike(a: dict, b: dict) -> float:
    """How unlike two descriptions of one name look: other years, few words in common, and
    statements of years far apart."""
    def years(e): return set(re.findall(r"\b(?:1[5-9]\d\d|20[0-2]\d)\b", e["description"] or ""))
    def words(e): return set(re.findall(r"\w{4,}", (e["description"] or "").casefold()))
    ya, yb, wa, wb = years(a), years(b), words(a), words(b)
    apart = 0
    if a["years"] and b["years"]:
        apart = max(0, max(a["years"][0], b["years"][0]) - min(a["years"][1], b["years"][1]))
    return 2 * bool(ya and yb and not ya & yb) + 1 - len(wa & wb) / max(1, len(wa | wb)) \
        + min(apart, 100) / 50


def build_pairs(entries: List[dict], seed: int = SEED, hard: int = 160,
                at_random: int = 140) -> List[dict]:
    """The benchmark pairs: (a, b) asks whether entry b is the entity entry a made. Each pair
    carries the three other entities it is asked among (`others`, with the similarity each
    is shown at): entries of the same type, two of them with a word of the name when there
    are such, as the nearest names by embedding usually have."""
    rng = random.Random(seed)
    groups = defaultdict(list)
    for e in entries:
        groups[(name_key(e["name"]), e["type"])].append(e)
    pairs: List[dict] = []

    for key, cluster_of in HOMONYMS.items():
        labelled = [(e, cluster_of(e)) for e in groups.get(key, [])]
        labelled = [(e, c) for e, c in labelled if c is not None]
        different, same = [], []
        for (a, ca), (b, cb) in itertools.permutations(labelled, 2):
            if a["doc"] != b["doc"]:
                (same if ca == cb else different).append((a, b))
        rng.shuffle(different)
        rng.shuffle(same)
        pairs += [{"label": "different", "set": "homonym", "a": a, "b": b} for a, b in different[:8]]
        pairs += [{"label": "same", "set": "homonym-same", "a": a, "b": b} for a, b in same[:3]]

    linked = []
    for key, group in groups.items():
        if key in HOMONYMS:
            continue
        one_page = [e for e in group if len(e["targets"]) == 1 and e["description"]]
        found = [(a, b) for a, b in itertools.permutations(one_page, 2)
                 if a["doc"] != b["doc"] and a["targets"] == b["targets"]]
        if found:
            found.sort(key=lambda p: -unlike(*p))
            linked.append((key, found))
    rng.shuffle(linked)
    hardest = sorted(((unlike(*found[0]), key, found[0]) for key, found in linked),
                     key=lambda x: -x[0])[:hard]
    pairs += [{"label": "same", "set": "linked-hard", "a": a, "b": b} for _, _, (a, b) in hardest]
    taken = {(p["a"]["doc"], p["a"]["id"], p["b"]["doc"], p["b"]["id"]) for p in pairs}
    added = 0
    for key, found in linked:
        a, b = rng.choice(found)
        if (a["doc"], a["id"], b["doc"], b["id"]) not in taken and added < at_random:
            pairs.append({"label": "same", "set": "linked-random", "a": a, "b": b})
            added += 1

    places = defaultdict(list)
    for e in entries:
        if e["type"] == "PLACE" and e["description"]:
            places[name_key(e["name"])].append(e)
    for name, group in sorted(places.items()):
        areas = [e for e in group if _level(e) == "area"]
        towns = [e for e in group if _level(e) == "town"]
        chilean = "chile" in " ".join(e["description"].casefold() for e in group)
        if chilean and areas and towns and len({e["doc"] for e in group}) >= 4:
            found = [(a, b) for a in areas for b in towns if a["doc"] != b["doc"]]
            found += [(b, a) for a, b in found]
            rng.shuffle(found)
            pairs += [{"label": "same", "set": "toponym-level", "a": a, "b": b} for a, b in found[:3]]

    by_type = defaultdict(list)
    for e in entries:
        if e["description"]:
            by_type[e["type"]].append(e)
    for i, p in enumerate(pairs):
        p["id"] = i
        digest = int(hashlib.sha1(name_key(p["a"]["name"]).encode("utf-8")).hexdigest(), 16)
        p["fold"] = "dev" if digest % 2 == 0 else "test"
        draw = random.Random(i)
        words = {w for w in name_key(p["b"]["name"]).split() if len(w) > 3}
        pool = [e for e in by_type[p["a"]["type"]]
                if name_key(e["name"]) != name_key(p["a"]["name"])]
        near = [e for e in pool if words & set(name_key(e["name"]).split())]
        others = (draw.sample(near, min(2, len(near))) + draw.sample(pool, min(3, len(pool))))[:3]
        p["others"] = [{"entry": e, "score": round(draw.uniform(0.58, 0.84), 2)} for e in others]
    return pairs


# --------------------------------------------------------------------------------------
# Asking the judge
# --------------------------------------------------------------------------------------


class _NoGraph:
    """The aligner is used for its prompt only: an empty graph that is never written."""

    def run(self, query: str, **params) -> list:
        return []

    write = run


def judge_prompts(pairs: List[dict], system: Optional[str] = None) -> list:
    """`(pair, messages, candidates)` per pair, the messages as the aligner would send them:
    entry `b` against the entity entry `a` made, and the pair's three other entities."""
    from graph.doc_aligner import EntryAligner

    aligner = EntryAligner(_NoGraph(), None, "judge")
    built = []
    for p in pairs:
        a, b = p["a"], p["b"]
        shown, candidates = {}, []
        for i, (e, score) in enumerate([(a, 1.0)] + [(o["entry"], o["score"])
                                                     for o in p["others"]]):
            key = f"k{i}"
            candidates.append({"key": key, "name": e["name"], "type": e["type"], "score": score,
                               "via": "embedding"})
            shown[key] = {"aliases": [e["name"]], "descriptions": [e["description"]],
                          "first": (e["years"] or [None])[0], "last": (e["years"] or [None, None])[1],
                          "statements": e["statements"][:3]}
        candidates.sort(key=lambda c: -c["score"])
        aligner._shown_samples = lambda keys, shown=shown: {k: shown[k] for k in keys}
        state = aligner.entry_state(b["name"], b["type"], None, b["forms"], b["description"],
                                    b["statements"][:5], b["title"] or b["doc"], (), None,
                                    b["time"], None)
        state["candidates"] = candidates
        messages, _ = aligner._judge_request(state)
        if system is not None:
            messages[0] = {"role": "system", "content": system}
        built.append((p, messages, candidates))
    return built


def ask(built: list, model: str, budget: float, workers: int = 8,
        max_tokens: Optional[int] = None, timeout: Optional[float] = None) -> List[dict]:
    """The judge's answer to each prompt, until the endpoint's reported cost reaches `budget`.
    Each call has the aligner's output cap and timeout unless `max_tokens` and `timeout` say
    otherwise: a judge that reasons needs more of both than the aligner gives."""
    from openai import OpenAI

    from extraction.calls import structured_call
    from extraction.models import endpoint
    from graph.aligner import JUDGE_MAX_TOKENS, JUDGE_TIMEOUT
    from graph.doc_aligner import EntryJudgment

    # A plain client, not the traced one: these calls measure the judge and belong to no
    # build, so they stay out of the builds' Langfuse sessions.
    base_url, api_key = endpoint()
    client = OpenAI(base_url=base_url, api_key=api_key, max_retries=6, timeout=120)
    extra = {"max_tokens": max_tokens or JUDGE_MAX_TOKENS, "timeout": timeout or JUDGE_TIMEOUT}
    spent = {"usd": 0.0, "stopped": 0}

    def one(item) -> dict:
        p, messages, candidates = item
        row = {"id": p["id"], "set": p["set"], "label": p["label"], "fold": p["fold"],
               "name": p["a"]["name"], "type": p["a"]["type"]}
        if spent["usd"] >= budget:
            spent["stopped"] += 1
            return {**row, "judged": None, "reason": None, "error": "budget"}
        answer, usage, failure = structured_call(
            client, model, messages, EntryJudgment, units=[], extra=extra)
        spent["usd"] += getattr(usage, "estimated_cost", None) or 0.0
        # What the call wrote, reasoning included, and how much of it was reasoning: what
        # tells whether a judge would fit the aligner's own cap.
        details = getattr(usage, "completion_tokens_details", None)
        row["tokens"] = getattr(usage, "completion_tokens", None)
        row["reasoning"] = getattr(details, "reasoning_tokens", None) if details else None
        if failure is not None:
            return {**row, "judged": None, "reason": None, "error": failure.error}
        chosen = None
        if answer.candidate is not None and 1 <= answer.candidate <= len(candidates):
            chosen = candidates[answer.candidate - 1]
        same = chosen is not None and name_key(chosen["name"]) == name_key(p["a"]["name"])
        return {**row, "judged": "same" if same else "other" if chosen else "different",
                "reason": answer.reason, "error": None}

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        rows = list(pool.map(one, built))
    print(f"{len(rows) - spent['stopped']} judgments, USD {spent['usd']:.4f} as the endpoint "
          f"reports it" + (f"; {spent['stopped']} not asked: the budget was reached"
                           if spent["stopped"] else ""))
    return rows


# --------------------------------------------------------------------------------------
# Scores
# --------------------------------------------------------------------------------------


def score(rows: List[dict]) -> Dict[str, tuple]:
    """Per set: `(wrong, asked)`. A pair of one entity is wrong when the judge took the entry
    for another entity than every candidate ("different"); a pair of homonyms, when it took
    it for the candidate of its name ("same"). Choosing another candidate is counted with
    neither: the three others are drawn at random and a few are the same entity."""
    out = {}
    for name in sorted({r["set"] for r in rows}):
        answered = [r for r in rows if r["set"] == name and r["judged"]]
        wrong = "same" if answered and answered[0]["label"] == "different" else "different"
        out[name] = (sum(1 for r in answered if r["judged"] == wrong), len(answered))
    return out


def report(columns: Dict[str, List[dict]]) -> None:
    names = sorted({s for rows in columns.values() for s in score(rows)})
    width = max(len(n) for n in names)
    print("wrong of asked".ljust(width) + " | " + " | ".join(c.ljust(18) for c in columns))
    for name in names:
        cells = []
        for rows in columns.values():
            wrong, asked = score(rows).get(name, (0, 0))
            cells.append((f"{wrong} of {asked} ({wrong / asked:.1%})" if asked else "-").ljust(18))
        print(name.ljust(width) + " | " + " | ".join(cells))
    for column, rows in columns.items():
        same = [r for r in rows if r["judged"] and r["set"].startswith("linked")]
        split = sum(1 for r in same if r["judged"] == "different")
        if same:
            print(f"{column}: of {len(same)} pairs the editors link to one page, "
                  f"{split} kept apart ({split / len(same):.1%})")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    build = sub.add_parser("build", help="pairs from a saved run and its graph (offline)")
    build.add_argument("run", type=Path, help="folder of the document-graph extraction")
    build.add_argument("snapshot", type=Path, help="snapshot of the graph built from it")
    build.add_argument("--out", type=Path, default=PAIRS)
    run = sub.add_parser("run", help="ask the judge (paid)")
    run.add_argument("--pairs", type=Path, default=PAIRS)
    run.add_argument("--name", required=True, help="results file: <pairs folder>/<name>.jsonl")
    run.add_argument("--system", type=Path, default=None,
                     help="instructions to try instead of the aligner's")
    run.add_argument("--model", default=None, help="otherwise JUDGE_MODEL from .env")
    run.add_argument("--fold", choices=["dev", "test", "all"], default="all")
    run.add_argument("--budget", type=float, default=None, help="USD this run may spend")
    run.add_argument("--workers", type=int, default=8)
    run.add_argument("--max-tokens", type=int, default=None,
                     help="output cap per call; otherwise the aligner's (a judge that reasons "
                          "needs more)")
    run.add_argument("--timeout", type=float, default=None,
                     help="seconds per call; otherwise the aligner's")
    shown = sub.add_parser("report", help="scores of saved results, one column per file")
    shown.add_argument("results", type=Path, nargs="+")
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    if args.cmd == "build":
        from corpus import CORPUS_DIR
        entries = collect(args.run, args.snapshot, CORPUS_DIR)
        pairs = build_pairs(entries)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(pairs, ensure_ascii=False), encoding="utf-8")
        counts = Counter((p["set"], p["label"]) for p in pairs)
        print(f"{len(entries)} entries; {len(pairs)} pairs -> {args.out}")
        for (name, label), n in sorted(counts.items()):
            print(f"  {name:<14} {label:<10} {n}")
    elif args.cmd == "run":
        import os

        from env import load_env
        from extraction.models import endpoint_problem
        load_env()
        pairs = [p for p in json.loads(args.pairs.read_text(encoding="utf-8"))
                 if args.fold in ("all", p["fold"])]
        model = args.model or os.environ.get("JUDGE_MODEL")
        if not model:
            sys.exit("No judge model set. Pass --model, or set JUDGE_MODEL in .env.")
        if args.budget is None:
            sys.exit(f"A paid run needs --budget (USD); {len(pairs)} judgments cost about "
                     f"USD {len(pairs) * 0.00013:.2f} with DeepSeek V4.1 Flash on DeepInfra.")
        if endpoint_problem():
            sys.exit(endpoint_problem())
        system = args.system.read_text(encoding="utf-8").rstrip("\n") if args.system else None
        rows = ask(judge_prompts(pairs, system), model, args.budget, args.workers,
                   args.max_tokens, args.timeout)
        out = args.pairs.parent / f"{args.name}.jsonl"
        out.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows),
                       encoding="utf-8")
        report({args.name: rows})
    else:
        report({p.stem: [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines()]
                for p in args.results})


if __name__ == "__main__":
    main()
