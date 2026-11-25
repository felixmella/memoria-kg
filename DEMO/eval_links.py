"""CLI: measure entity alignment against the links Memoria Chilena's editors wrote.

The editors link a mention in a minisite to the page about what it names (`corpus.py` keeps
each link with its span in the text). Two mentions in different minisites that link to the
same page name the same thing, so in the graph they should be one entity; mentions linked to
different pages should not share one. This compares a built graph with that reference,
without labelling anything by hand and without calling a model.

A link is followed to the graph in three steps:

1. **Its sentence.** The unit of the document graph whose span holds the link.
2. **Its inventory entry.** The entry with a name or form written in that unit over the
   link's span (the largest overlap wins). None means the extraction did not treat what the
   editor linked as an entity; many links are not entities ("su muerte", "inflación"), so
   this rate is reported, not judged.
3. **Its graph entity.** The `MENTIONED_IN` edge of that entry. None means the entry was not
   loaded (no loaded statement cites it).

Then, over pairs of links in different minisites that both reached an entity:

- **same target**: the share that reached the same entity is the alignment's recall on the
  editors' identities;
- **different targets on one entity**: candidates for wrong merges, listed for reading (two
  pages can be about one thing, such as a minisite and an article inside another).

The editors often link a span wider than the entity («matanza del Seguro Obrero» to the
page of the Seguro Obrero), or a part of a longer name the inventory declared whole (the
words «Universidad de Chile» inside «Escuela de Derecho de la Universidad de Chile»). Either
reads as a split that is none. The scores are also given over the *tight* links only
(`tight`): those more than half of whose content words are in the name of the entry they
reached, and which cover more than half of the form they reached it by.

A minisite that is itself in the graph also counts as a mention of its own page, through the
entry named like its title, so a link to "Gabriela Mistral (1889-1957)" should reach the
entity of Gabriela Mistral's own minisite.

Without a snapshot only the first two steps run, and they need the extraction alone: how many
of the editors' links the inventories declare as an entity, and how many of those tightly.
That compares extraction models on the same minisites without aligning anything.

Example:
    python eval_links.py data/output/corpus-v3-01 data/snapshots/corpus-v3-01.json.gz
    python eval_links.py data/output/eval100-glm-5.3-flash        # the extraction alone
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import itertools
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Dict, List, NamedTuple, Optional, Tuple

from corpus import CORPUS_DIR
from extraction.schema import _flat


class Reached(NamedTuple):
    article_id: int
    doc_id: str
    kind: str
    target: int
    text: str
    entry: Optional[str]     # inventory id
    entry_name: Optional[str]
    entity: Optional[str]    # graph entity key
    cover: float = 1.0       # share of the entry's written form that the link spans


def _spans(unit_text: str, needle: str) -> List[Tuple[int, int]]:
    """Where `needle` occurs in `unit_text` as whole words, ignoring case."""
    if not needle.strip():
        return []
    pattern = r"(?<!\w)" + re.escape(needle.strip()) + r"(?!\w)"
    return [m.span() for m in re.finditer(pattern, unit_text, re.I)]


def entry_and_cover_at(units: List[dict], inventory: List[dict], part: str, start: int,
                       end: int) -> Tuple[Optional[dict], float]:
    """The inventory entry written over [start, end) of `part`, by name or form, and the
    share of that written form the link spans. The entry is the one whose written span is
    closest to the link's (the fewest characters in one and not the other; then the most in
    common). It must cover at least half of the link: a link on "fallecimiento de Aguirre
    Cerda" is about the death, not the person it names. A link on "Salvador Allende Gossens
    (1908-1973)" inside "el gobierno de Salvador Allende Gossens (1908-1973)" reaches
    "Salvador Allende", not "gobierno de Salvador Allende Gossens"."""
    unit = next((u for u in units if u["part"] == part
                 and u["char_start"] <= start < u["char_end"]), None)
    if unit is None:
        return None, 0.0
    s, e = start - unit["char_start"], end - unit["char_start"]
    best, best_rank, cover = None, None, 0.0
    for entry in inventory:
        for form in [entry["name"], *(entry.get("forms") or [])]:
            for a, b in _spans(unit["text"], form):
                overlap = min(b, e) - max(a, s)
                if overlap <= 0 or 2 * overlap < e - s:
                    continue
                rank = (max(b, e) - min(a, s) - overlap, -overlap)
                if best_rank is None or rank < best_rank:
                    best, best_rank, cover = entry, rank, overlap / (b - a)
    return best, cover


def entry_at(units: List[dict], inventory: List[dict], part: str, start: int,
             end: int) -> Optional[dict]:
    """The entry of `entry_and_cover_at`, alone."""
    return entry_and_cover_at(units, inventory, part, start, end)[0]


def mentions_from_snapshot(path: Path) -> Tuple[Dict[Tuple[str, str], str], Dict[str, str]]:
    """(doc_id, entry_id) -> entity key, and entity key -> its name, from a v3 snapshot."""
    snap = json.load(gzip.open(path, "rt", encoding="utf-8"))
    names = {n["key"]: n.get("canonical_name") or n.get("name")
             for n in snap["nodes"].get("Entity", [])}
    out = {}
    for r in snap["relationships"]:
        if r.get("type") != "MENTIONED_IN":
            continue
        p = r.get("props") or {}
        out[(p.get("doc_id"), p.get("entry_id"))] = r["start"][1]
    return out, names


def title_core(title: str) -> str:
    """A minisite title without its dates: "Gabriela Mistral (1889-1957)" -> "gabriela mistral"."""
    return _flat(re.sub(r"\s*\([^)]*\)\s*$", "", title))


def link_shift(part: dict, corpus_text: str, read_dirs: List[Path]) -> Optional[int]:
    """What to add to a link's offsets in the corpus text to get offsets in the text the run
    read, or None if the two texts differ in more than surrounding whitespace (the
    hand-collected pilot files open their chronologies with a blank line)."""
    if hashlib.sha1(corpus_text.encode("utf-8")).hexdigest() == part["text_sha1"]:
        return 0
    core = corpus_text.strip()
    for d in read_dirs:
        p = d / f"{part['doc_id']}.txt"
        if not p.exists():
            continue
        read = p.read_text(encoding="utf-8")
        if hashlib.sha1(read.encode("utf-8")).hexdigest() == part["text_sha1"] \
                and read.strip() == core:
            return read.index(core) - corpus_text.index(core)
    return None


def follow_links(docs: Dict[str, dict], manifest: dict, links: dict,
                 mentions: Dict[Tuple[str, str], str], corpus_dir: Path = CORPUS_DIR,
                 read_dirs: Optional[List[Path]] = None) -> Tuple[List[Reached], Counter]:
    """Every editor link of the documents in `docs` (keyed by doc_id), followed to the graph.
    A text that changed on the site since the run read it is left out."""
    by_stem = {r["stem"]: r for r in manifest["minisites"]}
    reached, problems = [], Counter()
    text_dir = corpus_dir / "text"
    read_dirs = read_dirs if read_dirs is not None else [Path(__file__).parent / "data" / "input"]
    for doc_id, doc in docs.items():
        record = by_stem.get(doc_id)
        if record is None:
            problems["document not in the corpus manifest"] += 1
            continue
        doc_links = links.get(str(record["article_id"]), {})
        part_names = {"presentacion": "narrative", "cronologia": "chronology"}
        for part in doc["source"]["parts"]:
            key = part_names.get(part["part"])
            corpus_file = text_dir / f"{part['doc_id']}.txt"
            if not corpus_file.exists():
                problems["part without a corpus text"] += 1
                continue
            shift = link_shift(part, corpus_file.read_text(encoding="utf-8"), read_dirs)
            if shift is None:
                problems["part whose text changed since it was extracted"] += 1
                continue
            for link in doc_links.get(key, []):
                entry, cover = entry_and_cover_at(doc["units"], doc["inventory"], part["part"],
                                                  link["start"] + shift, link["end"] + shift)
                entity = mentions.get((doc_id, entry["id"])) if entry else None
                reached.append(Reached(record["article_id"], doc_id, link["kind"],
                                       link["target"], link["text"],
                                       entry["id"] if entry else None,
                                       entry["name"] if entry else None, entity, cover))
        # The minisite as a mention of its own page.
        core = title_core(record["title"])
        own = next((e for e in doc["inventory"] if _flat(e["name"]) == core), None)
        if own and (doc_id, own["id"]) in mentions:
            reached.append(Reached(record["article_id"], doc_id, "self", record["article_id"],
                                   record["title"], own["id"], own["name"],
                                   mentions[(doc_id, own["id"])]))
    return reached, problems


_FUNCTION_WORDS = frozenset("de del la las los el y e en a al o por para con".split())


def _words(text: str) -> set:
    return {w for w in re.findall(r"[^\W\d_]+", _flat(text)) if w not in _FUNCTION_WORDS}


def tight(r: Reached) -> bool:
    """Whether a link is about the entry it reached, and no more or less than it: more than
    half of the content words of its text are in the entry's name, and it spans more than
    half of the form it reached the entry by. «Pinochet» reaching «Augusto Pinochet» by its
    form «Pinochet» is. A link on «Escuela de Derecho de la Universidad de Chile» reaching
    «Universidad de Chile» is not (the link is wider), and neither is a link on «Universidad
    de Chile» reaching the entry «Escuela de Derecho de la Universidad de Chile» (the entry
    is wider: the editor linked the university inside the school's name)."""
    if not r.entry_name:
        return False
    a = _words(r.text)
    return bool(a) and len(a & _words(r.entry_name)) / len(a) > 0.5 and r.cover > 0.5


def pair_scores(reached: List[Reached]) -> dict:
    """Pairs of reached links in different minisites: same target -> same entity?, and
    different targets that share an entity."""
    hits = [r for r in reached if r.entity]
    same_t = same_t_same_e = 0
    missed, conflicts = [], defaultdict(set)
    by_target = defaultdict(list)
    for r in hits:
        by_target[r.target].append(r)
    for target, group in by_target.items():
        for a, b in itertools.combinations(group, 2):
            if a.doc_id == b.doc_id:
                continue
            same_t += 1
            if a.entity == b.entity:
                same_t_same_e += 1
            else:
                missed.append((target, a, b))
    by_entity = defaultdict(set)
    for r in hits:
        by_entity[r.entity].add((r.target, r.doc_id, r.text))
    for entity, items in by_entity.items():
        targets = {t for t, _, _ in items}
        docs = {d for _, d, _ in items}
        if len(targets) > 1 and len(docs) > 1:
            conflicts[entity] = items
    # Per page: a page linked from several minisites counts once, however often it is
    # linked, and is whole when all its mentions reached one entity.
    shared = {t: g for t, g in by_target.items() if len({r.doc_id for r in g}) > 1}
    whole = sum(1 for g in shared.values() if len({r.entity for r in g}) == 1)
    return {"pairs_same_target": same_t, "pairs_same_target_same_entity": same_t_same_e,
            "pages_shared": len(shared), "pages_whole": whole,
            "missed": missed, "conflicts": conflicts}


def entry_rates(reached: List[Reached]) -> Dict[str, Tuple[int, int, int]]:
    """Per kind of link: those followed, those that reached an inventory entry, and those
    that reached it tightly (`tight`). This needs the extraction alone."""
    out = {}
    for kind in sorted({r.kind for r in reached}):
        rs = [r for r in reached if r.kind == kind]
        out[kind] = (len(rs), sum(1 for r in rs if r.entry), sum(1 for r in rs if tight(r)))
    return out


def entry_report(reached: List[Reached]) -> None:
    print("Links followed (kind: total, with an inventory entry, tightly)")
    for kind, (n, entry, close) in entry_rates(reached).items():
        print(f"  {kind:<5} {n:>6} {entry:>6} ({entry / n:.0%}) {close:>6} ({close / n:.0%})")


def report(reached: List[Reached], scores: dict, names: Dict[str, str], show: int = 15) -> None:
    kinds = Counter(r.kind for r in reached)
    print("Links followed (kind: total, with an inventory entry, with a graph entity)")
    for kind in sorted(kinds):
        rs = [r for r in reached if r.kind == kind]
        print(f"  {kind:<5} {len(rs):>6} {sum(1 for r in rs if r.entry):>6} "
              f"{sum(1 for r in rs if r.entity):>6}")
    n, k = scores["pairs_same_target"], scores["pairs_same_target_same_entity"]
    print(f"\nPairs of mentions in different minisites linked to the same page: {n}; "
          f"on the same entity: {k}" + (f" ({k / n:.0%})" if n else ""))
    pages, whole = scores["pages_shared"], scores["pages_whole"]
    print(f"Pages linked from mentions in several minisites: {pages}; all their mentions on one "
          f"entity: {whole}" + (f" ({whole / pages:.0%})" if pages else ""))
    print(f"Entities reached from different pages in different minisites (to read): "
          f"{len(scores['conflicts'])}")
    close = [r for r in reached if r.entity and tight(r)]
    t = pair_scores(close)
    if t["pairs_same_target"]:
        print(f"Tight links only ({len(close)} of {sum(1 for r in reached if r.entity)}): pairs "
              f"{t['pairs_same_target_same_entity'] / t['pairs_same_target']:.0%}, pages whole "
              f"{t['pages_whole']}/{t['pages_shared']} "
              f"({t['pages_whole'] / max(1, t['pages_shared']):.0%}), entities reached from "
              f"different pages {len(t['conflicts'])}")
    if scores["missed"]:
        print(f"\nSame page, different entities (first {show}):")
        for target, a, b in scores["missed"][:show]:
            print(f"  {target}: {a.text!r} -> {names.get(a.entity, a.entity)!r} | "
                  f"{b.text!r} -> {names.get(b.entity, b.entity)!r}")
    if scores["conflicts"]:
        print(f"\nOne entity, different pages (first {show}):")
        for entity, items in list(scores["conflicts"].items())[:show]:
            shown = sorted({(t, txt) for t, _, txt in items})
            print(f"  {names.get(entity, entity)!r}: {shown[:6]}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("run", type=Path, help="folder of the document-graph extraction")
    parser.add_argument("snapshot", type=Path, nargs="?", default=None,
                        help="snapshot of the graph built from it; without one, only the "
                             "extraction is scored")
    parser.add_argument("--corpus", type=Path, default=CORPUS_DIR)
    parser.add_argument("--show", type=int, default=15)
    args = parser.parse_args()
    manifest = json.loads((args.corpus / "manifest.json").read_text(encoding="utf-8"))
    links = json.loads((args.corpus / "links.json").read_text(encoding="utf-8"))
    docs = {}
    for p in sorted(args.run.glob("*.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        if d.get("run", {}).get("schema_version") == 3:
            docs[d["source"]["doc_id"]] = d
    if not docs:
        sys.exit(f"No document graphs (schema version 3) in {args.run}")
    mentions, names = mentions_from_snapshot(args.snapshot) if args.snapshot else ({}, {})
    reached, problems = follow_links(docs, manifest, links, mentions, args.corpus)
    for what, n in problems.items():
        print(f"Left out: {n} {what}")
    if args.snapshot is None:
        entry_report(reached)
        return
    report(reached, pair_scores(reached), names, args.show)


if __name__ == "__main__":
    main()
