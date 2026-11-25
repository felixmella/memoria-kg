"""Indicators of saved extraction runs, computed by one code for both contract versions.

    python metrics.py data/output/build-01
    python metrics.py data/output/build-deepinfra-01 data/output/pilot-v3-01     # side by side
    python metrics.py data/output/pilot-v3-01 --statements                       # also list them
    python metrics.py data/snapshots/build-02.json.gz data/snapshots/build-d.json.gz   # graphs

Each argument is a run folder (or single files) or a graph snapshot (`.json.gz`, written by
`snapshot.py`); each becomes a column. Offline: it reads the saved files only.

The graph indicators read either graph model. A triple graph records one entity decision per
mention (on its statements) and a document graph one per inventory entry (on `MENTIONED_IN`),
so their route counts are not on the same unit. A *type-crossing merge* is a name that landed
on an entity of another type; a statement *names one entity twice* when two of its
participants are the same node. The indicators are the ones the plan uses to compare the triple extraction
with the document graph (IMPLEMENTATION_PLAN.md, section 3), defined here once:

- *items*: triples of a version 2 run, statements of a version 3 run. One statement can stand
  for several triples, so compare coverage by units and entities, not by items.
- *predicate*: the raw predicate of a triple, the normalized predicate of a statement.
  "Ends in a preposition" looks at its last word; "only a connective" means its first word is
  one of a, en, por, de, como, para, con (a verb never comes first there).
- *mentions*: the subject and object of each triple; the entity arguments of each statement.
- *a name contains another*: another name of the run occurs in it as whole words.
- *output per source character*: the JSON of what the model wrote (model-layer fields only,
  the inventory included for version 3) over the characters of the source texts.
- *unanchored*: items whose time has no value (unknown or atemporal).
"""

from __future__ import annotations

import argparse
import gzip
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Dict, Iterable, List, Optional

from extraction.docgraph import (
    DocumentGraph, EntityEntry, Statement, compact, entities_in_literals,
)
from extraction.reader import Extraction, read_extraction
from extraction.schema import LLMTriple, _contains, _flat

PREPOSITIONS = frozenset(
    "a al ante bajo como con contra de del desde durante en entre hacia hasta mediante para "
    "por según sin sobre tras".split()
)
SIX_MARKERS = frozenset("en de a por con como".split())
CONNECTIVES = frozenset("a en por de como para con".split())


def load_run(target: str) -> List[Extraction]:
    path = Path(target)
    files = sorted(path.glob("*.json")) if path.is_dir() else [path]
    if not files:
        sys.exit(f"No extraction files in {target}")
    return [read_extraction(f) for f in files]


def _model_json(model_type: type, stored) -> int:
    answer = model_type(**stored.model_dump(include=set(model_type.model_fields)))
    return len(json.dumps(answer.model_dump(mode="json"), ensure_ascii=False))


def _share(n: int, total: int) -> str:
    return f"{n} of {total} ({100 * n / total:.0f}%)" if total else "0 of 0"


def _containing(names: Iterable[str]) -> int:
    """How many distinct names contain another name of the set as whole words.

    Only a name all of whose words are words of `n` can occur in `n` that way, so each name
    is tried against the names filed under their rarest word, not against all of them: the
    count is the same, and 10,000 names take seconds instead of hours."""
    flat = sorted({_flat(n) for n in names})
    words = {n: set(re.findall(r"\w+", n)) for n in flat}
    frequency = Counter(w for ws in words.values() for w in ws)
    filed: Dict[str, List[str]] = defaultdict(list)
    wordless = []
    for name, ws in words.items():
        if ws:
            filed[min(ws, key=lambda w: (frequency[w], w))].append(name)
        else:
            wordless.append(name)
    count = 0
    for n in flat:
        ws = words[n]
        candidates = wordless + [o for w in ws for o in filed.get(w, ()) if words[o] <= ws]
        if any(o != n and _contains(o, n) for o in candidates):
            count += 1
    return count


def _predicate_rows(predicates: List[str]) -> Dict[str, str]:
    words = [_flat(p).split() or [""] for p in predicates]
    total = len(predicates)
    return {
        "Distinct predicates": str(len({_flat(p) for p in predicates})),
        "Predicates that are only a connective": _share(
            sum(1 for w in words if w[0] in CONNECTIVES), total),
        "Predicates ending in a preposition": _share(
            sum(1 for w in words if w[-1] in PREPOSITIONS), total),
        "  of them, in en/de/a/por/con/como": str(sum(1 for w in words if w[-1] in SIX_MARKERS)),
    }


def indicators(docs: List[Extraction]) -> Dict[str, str]:
    """The indicator table of one run, as ordered `label -> value` text."""
    graphs = [d for d in docs if isinstance(d, DocumentGraph)]
    triples = [d for d in docs if not isinstance(d, DocumentGraph)]
    if graphs and triples:
        sys.exit("A run mixes contract versions; give them as separate columns.")
    rows = _graph_rows(graphs) if graphs else _triple_rows(triples)
    kinds = Counter(a.split(":")[0].split(";")[0] if graphs else "contract violation"
                    for d in docs for item in _items(d) for a in item.anomalies)
    for kind, n in kinds.most_common():
        rows[f"  {kind}"] = str(n)
    failures = Counter(f.error for d in docs for f in d.run.failures)
    rows["Failed calls or items"] = str(sum(failures.values())) + (
        f" ({', '.join(f'{k} {n}' for k, n in failures.items())})" if failures else "")
    return rows


def _items(doc: Extraction) -> list:
    if isinstance(doc, DocumentGraph):
        return [*doc.inventory, *doc.statements]
    return doc.triples


def _triple_rows(docs: list) -> Dict[str, str]:
    items = [(d, t) for d in docs for t in d.triples]
    mentions = [(d.source.part, m) for d, t in items for m in (t.subject, t.object) if m]
    names = {m.canonical_guess for _, m in mentions}
    source = sum(d.source.n_chars for d in docs)
    output = sum(_model_json(LLMTriple, t) for _, t in items)
    rows = {
        "Contract version": "2 (triples)",
        "Models": ", ".join(sorted({d.run.model for d in docs})),
        "Documents (files)": str(len(docs)),
        "Minisites": str(len({d.source.article_id or d.source.doc_id for d in docs})),
        "Source characters": str(source),
        "Units with at least one item": str(
            len({(d.source.doc_id, t.provenance.unit_index) for d, t in items})),
        "Items": str(len(items)),
        "Items with three or more participants": "0 (a triple has at most two)",
        **_predicate_rows([t.predicate_raw for _, t in items]),
        "Mentions typed OTHER, narratives": _share(
            sum(1 for p, m in mentions if p != "cronologia" and m.type.value == "OTHER"),
            sum(1 for p, _ in mentions if p != "cronologia")),
        "Mentions typed OTHER, chronologies": _share(
            sum(1 for p, m in mentions if p == "cronologia" and m.type.value == "OTHER"),
            sum(1 for p, _ in mentions if p == "cronologia")),
        "Distinct entity names": str(len({_flat(n) for n in names})),
        "Names that contain another name": str(_containing(names)),
        "Unanchored items": _share(sum(1 for _, t in items if t.temporal.value is None),
                                   len(items)),
        "Output characters per source character": f"{output / source:.1f}" if source else "-",
        "Anomalies": _share(sum(1 for _, t in items if t.anomalies), len(items)) + " items",
    }
    return rows


def _graph_rows(docs: List[DocumentGraph]) -> Dict[str, str]:
    statements = [(d, s) for d in docs for s in d.statements]
    entries = [e for d in docs for e in d.inventory]
    args = [(s.provenance.part, d, a) for d, s in statements for a in s.args]
    entity_args = [(part, d.names and next((e for e in d.inventory if e.id == a.entity), None))
                   for part, d, a in args if a.entity]
    entity_args = [(part, e) for part, e in entity_args if e is not None]
    used = {(id(d), a.entity) for _, d, a in args if a.entity}
    used_names = {e.name for d in docs for e in d.inventory if (id(d), e.id) in used}
    source = sum(p.n_chars for d in docs for p in d.source.parts)
    output = (sum(_model_json(Statement, s) for _, s in statements)
              + sum(_model_json(EntityEntry, e) for e in entries))
    no_entity = sum(1 for _, s in statements if not any(a.entity for a in s.args))
    swallowed = sum(1 for d, s in statements
                    if entities_in_literals(s, {e.id: e for e in d.inventory}))
    calls = [c for d in docs for c in d.run.calls]
    roles = Counter(a.role for _, _, a in args)
    rows = {
        "Contract version": "3 (document graph)",
        "Models": ", ".join(sorted({d.run.model for d in docs})),
        "Documents (files)": str(len(docs)),
        "Minisites": str(len(docs)),
        "Source characters": str(source),
        "Units with at least one item": _share(
            len({(id(d), s.provenance.unit_index) for d, s in statements}),
            sum(len(d.units) for d in docs)).replace(" of ", " of the ", 1),
        "Items": str(len(statements)),
        "Items with three or more participants": _share(
            sum(1 for _, s in statements if len(s.args) >= 3), len(statements)),
        **_predicate_rows([s.predicate for _, s in statements]),
        "Mentions typed OTHER, narratives": _share(
            sum(1 for p, e in entity_args if p != "cronologia" and e.type.value == "OTHER"),
            sum(1 for p, _ in entity_args if p != "cronologia")),
        "Mentions typed OTHER, chronologies": _share(
            sum(1 for p, e in entity_args if p == "cronologia" and e.type.value == "OTHER"),
            sum(1 for p, _ in entity_args if p == "cronologia")),
        "Distinct entity names": f"{len({_flat(n) for n in used_names})} in statements, "
                                 f"{len({_flat(e.name) for e in entries})} in inventories",
        "Names that contain another name": str(_containing(used_names)),
        "Unanchored items": _share(sum(1 for _, s in statements if s.time.value is None),
                                   len(statements)),
        "Output characters per source character": f"{output / source:.1f}" if source else "-",
        "Inventory entries": str(len(entries)),
        "  typed OTHER": _share(sum(1 for e in entries if e.type.value == "OTHER"), len(entries)),
        "  declared in step 2": str(sum(1 for e in entries if e.origin != "inventory")),
        "  cited by no statement": _share(len(entries) - len(used), len(entries)),
        "Arguments": f"{len(args)}: {sum(1 for _, _, a in args if a.entity)} entities, "
                     f"{sum(1 for _, _, a in args if a.literal)} literals",
        "  roles": ", ".join(f"{r} {n}" for r, n in roles.most_common(10)),
        "Statements without any entity": _share(no_entity, len(statements)),
        "Statements with an entity inside a literal": _share(swallowed, len(statements)),
        "Units left unanswered": str(sum(len(d.coverage.unit_missing) for d in docs)),
        "Units rewritten by a correction retry": str(
            sum(len(d.coverage.corrected) for d in docs)),
        "Tokens: prompt (cached) / completion": (
            f"{sum(c.prompt_tokens for c in calls)} ({sum(c.cached_tokens for c in calls)}) / "
            f"{sum(c.completion_tokens for c in calls)}"),
        "Cost USD, as reported per call": (
            f"{sum(c.cost for c in calls if c.cost):.3f}" if any(c.cost for c in calls) else "-"),
        "Anomalies": (_share(sum(1 for _, s in statements if s.anomalies), len(statements))
                      + " statements, "
                      + _share(sum(1 for e in entries if e.anomalies), len(entries)) + " entries"),
    }
    return rows


def _routes(counter: Counter) -> str:
    return ", ".join(f"{route} {n}" for route, n in counter.most_common()) or "-"


def graph_indicators(snapshot: dict) -> Dict[str, str]:
    """The indicator table of one graph snapshot, for either graph model."""
    nodes, rels = snapshot["nodes"], snapshot["relationships"]
    entities = {e["key"]: e for e in nodes.get("Entity", [])}
    statements = {s["id"]: s for s in nodes.get("Statement", [])}
    predicates = nodes.get("Predicate", [])
    document_graph = any(r["type"] == "ARG" for r in rels)

    source_of = {r["start"][1]: r["end"][1] for r in rels if r["type"] == "FROM"}
    participants: Dict[str, List[str]] = {}
    for r in rels:
        if r["type"] in ("SUBJECT", "OBJECT", "ARG"):
            participants.setdefault(r["start"][1], []).append(r["end"][1])
    sources_of: Dict[str, set] = {}
    for st, keys in participants.items():
        for key in keys:
            sources_of.setdefault(key, set()).add(source_of.get(st))
    uses = Counter(r["end"][1] for r in rels if r["type"] == "HAS_PREDICATE")

    if document_graph:
        entity_routes = Counter(r["props"].get("route") for r in rels
                                if r["type"] == "MENTIONED_IN")
        unit = "entries"
    else:
        entity_routes = Counter(s[f] for s in statements.values()
                                for f in ("subject_route", "object_route") if s.get(f))
        unit = "mentions"
    crossing = sum(1 for e in entities.values() for typed in e.get("typed_aliases") or []
                   if typed.partition("|")[0] != e["type"])
    # Entries of a document graph that joined an entity on the exact route: equal names from
    # different minisites merge without the judge (plan, decision 4), so they are listed.
    exact = sorted({entities[r["start"][1]]["canonical_name"] for r in rels
                    if r["type"] == "MENTIONED_IN" and r["props"].get("route") == "exact"})
    rows = _snapshot_rows(nodes, rels, entities, statements, predicates, document_graph,
                       sources_of, participants, uses, entity_routes, unit, crossing)
    if document_graph:
        rows["Entities joined by an exact name"] = f"{len(exact)}: {', '.join(exact)}" if exact else "0"
        names = Counter((_flat(e["canonical_name"]), e["type"]) for e in entities.values())
        rows["Names held by several entities of one type"] = str(
            sum(1 for n in names.values() if n > 1))
        via = Counter(r["props"].get("via") for r in rels
                      if r["type"] == "MENTIONED_IN" and r["props"].get("via"))
        if via:
            rows["Entity decisions by candidate source"] = _routes(via)
        rows["Predicate labels that are no member"] = str(sum(
            1 for p in predicates if len(p.get("members") or []) > 1
            and p.get("label") not in p["members"]))
        labels = Counter(_flat(p.get("label") or "") for p in predicates)
        rows["Predicate labels held by several predicates"] = str(
            sum(1 for n in labels.values() if n > 1))
        loaded = [s for s in nodes.get("Source", []) if s.get("n_statements_extracted")]
        if loaded:   # graphs whose Sources record their load (graph/doc_loader.py)
            extracted = sum(s["n_statements_extracted"] for s in loaded)
            rows["Statements extracted, of the Sources in the graph"] = str(extracted)
            rows["  of them without any entity (not loaded)"] = _share(
                sum(s.get("n_statements_without_entity") or 0 for s in loaded), extracted)
            rows["Aligned with (judge; embeddings; floors; prompts)"] = "; ".join(sorted({
                f"{s.get('judge_model')}; {s.get('embed_model')}; {s.get('entity_floor')}/"
                f"{s.get('predicate_floor')}; {s.get('align_prompt_version')}" for s in loaded}))
        stated, disagree = facts_in_several_texts(statements, rels)
        rows["Facts stated in two or more texts"] = str(stated)
        rows["  whose times do not overlap"] = _share(disagree, stated)
    return rows


def _date(value) -> Optional[str]:
    """A snapshot's date (`{"$date": "1920-01-01"}`) as ISO text, which orders as dates do."""
    if isinstance(value, dict):
        value = value.get("$date")
    return str(value) if value else None


def facts_in_several_texts(statements: Dict[str, dict], rels: List[dict]) -> tuple:
    """How many facts (one canonical predicate with one set of entities) are stated in two or
    more texts, and how many of those disagree on their time: two of their intervals, from
    different texts, do not overlap. Comparing intervals, not start years, keeps a period
    ("worked there 1920-1925") from reading as a disagreement with a year inside it."""
    predicate_of = {r["start"][1]: r["end"][1] for r in rels if r["type"] == "HAS_PREDICATE"}
    entities_of: Dict[str, set] = {}
    for r in rels:
        if r["type"] == "ARG":
            entities_of.setdefault(r["start"][1], set()).add(r["end"][1])
    facts: Dict[tuple, List[dict]] = {}
    for sid, st in statements.items():
        if sid in predicate_of and entities_of.get(sid):
            facts.setdefault((predicate_of[sid], frozenset(entities_of[sid])), []).append(st)
    stated = disagree = 0
    for sts in facts.values():
        if len({s.get("doc_id") for s in sts}) < 2:
            continue
        stated += 1
        dated = [(s.get("doc_id"), _date(s.get("time_start")),
                  _date(s.get("time_end")) or _date(s.get("time_start")))
                 for s in sts if _date(s.get("time_start"))]
        if any(a[0] != b[0] and a[2] < b[1] for a in dated for b in dated):
            disagree += 1
    return stated, disagree


def _snapshot_rows(nodes, rels, entities, statements, predicates, document_graph, sources_of,
                participants, uses, entity_routes, unit, crossing) -> Dict[str, str]:
    return {
        "Graph model": "document graph (ARG)" if document_graph else "triples (SUBJECT, OBJECT)",
        "Sources": str(len(nodes.get("Source", []))),
        "Statements": str(len(statements)),
        "Entities": str(len(entities)),
        "  typed OTHER": _share(sum(1 for e in entities.values() if e["type"] == "OTHER"),
                                len(entities)),
        "  in more than one minisite": str(sum(1 for s in sources_of.values() if len(s) > 1)),
        "  without any statement": str(sum(1 for k in entities if k not in sources_of)),
        "Names merged into another entity": str(
            sum(len(e.get("aliases") or [None]) - 1 for e in entities.values())),
        "Type-crossing merges": str(crossing),
        f"Entity decisions by route ({unit})": _routes(entity_routes),
        "  that reached the judge": str(
            sum(n for route, n in entity_routes.items() if (route or "").startswith("judge:"))),
        "  stopped by a veto": str(
            sum(n for route, n in entity_routes.items() if (route or "").startswith("veto:"))),
        "Predicates": str(len(predicates)),
        "  with several members": str(sum(1 for p in predicates if len(p.get("members") or []) > 1)),
        "  used by one statement": str(sum(1 for p in predicates if uses.get(p["key"]) == 1)),
        "Statements by predicate route": _routes(
            Counter(s.get("predicate_route") for s in statements.values())),
        "Statements that name one entity twice": str(
            sum(1 for keys in participants.values() if len(set(keys)) < len(keys))),
        "Statements flagged by alignment": str(
            sum(1 for s in statements.values() if s.get("alignment_anomalies"))),
        "Relationships": ", ".join(
            f"{t} {n}" for t, n in sorted(Counter(r["type"] for r in rels).items()))
                         + f" ({len(rels)})",
    }


def print_table(columns: Dict[str, Dict[str, str]]) -> None:
    labels: List[str] = []
    for rows in columns.values():
        labels += [label for label in rows if label not in labels]
    width = max(len(label) for label in labels)
    if len(columns) == 1:
        [(name, rows)] = columns.items()
        print(name)
        for label in labels:
            print(f"  {label:<{width}}  {rows[label]}")
        return
    print(" | ".join(["Indicator".ljust(width), *columns]))
    for label in labels:
        print(" | ".join([label.ljust(width), *(rows.get(label, "-") for rows in columns.values())]))


def print_statements(docs: List[Extraction]) -> None:
    """Every statement of a version 3 run under its unit, in compact notation."""
    for doc in docs:
        if not isinstance(doc, DocumentGraph):
            continue
        names = doc.names
        print(f"\n== {doc.source.doc_id}")
        for e in doc.inventory:
            flags = "".join(f"  ! {a}" for a in e.anomalies)
            print(f"  {e.id} {e.type.value} · {e.name} · {e.forms}{flags}")
        for u in doc.units:
            print(f"[{u.unit_index}] {' '.join(u.text.split())}")
            for s in doc.statements:
                if s.provenance.unit_index != u.unit_index:
                    continue
                inferred = "" if s.time.explicit else " (inferred)"
                print(f"      {compact(s, names)}{inferred}   <{s.predicate_text}>")
                for a in s.anomalies:
                    print(f"          ! {a}")
                if s.literal_entities:
                    inside = ", ".join(names.get(i, i) for i in s.literal_entities)
                    print(f"          ~ inside a literal: {inside}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Indicators of saved extraction runs")
    parser.add_argument("runs", nargs="+", help="Run folders (or JSON files), one column each")
    parser.add_argument("--statements", action="store_true",
                        help="Also print every statement of the document-graph runs")
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    snapshots = [r for r in args.runs if r.endswith(".json.gz")]
    if snapshots:
        print_table({Path(r).name[:-len(".json.gz")]: graph_indicators(
            json.load(gzip.open(r, "rt", encoding="utf-8"))) for r in snapshots})
        print()
    runs = {(f"{Path(r).parent.name}/{Path(r).stem}" if Path(r).is_file() else Path(r).name):
            load_run(r) for r in args.runs if r not in snapshots}
    if not runs:
        return
    print_table({name: indicators(docs) for name, docs in runs.items()})
    if args.statements:
        for docs in runs.values():
            print_statements(docs)


if __name__ == "__main__":
    main()
