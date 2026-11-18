"""Prototype: a self-contained explorer page built from a document-graph snapshot.

    python explorer/build.py data/snapshots/pilot-v3-01.json.gz --out explorer.html

The page needs no database: the graph is embedded in it as JSON, so it opens from a file,
can be published as is, and survives the database it came from. For the pilot graph that is
about 200 KB. A corpus graph would be split per entity instead; this is the prototype for
the query chapter, to decide its scope.

What the page offers is what the design promises (report, section "Consulta y
visualización"): find an entity by any name the texts give it, its statements in time with
the part it plays in each, from each statement to its sentence and its minisite, a date
filter, its neighbourhood, and the versions of one fact across sentences.
"""

from __future__ import annotations

import argparse
import base64
import gzip
import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Optional

HERE = Path(__file__).resolve().parent


def year(value) -> int | None:
    """A Neo4j date as the snapshot encodes it ({"$date": "1920-01-01"}) -> 1920."""
    if isinstance(value, dict):
        value = value.get("$date")
    m = re.match(r"(-?\d{1,4})", str(value or ""))
    return int(m.group(1)) if m else None


def export(snapshot: Path) -> dict:
    snap = json.load(gzip.open(snapshot, "rt", encoding="utf-8"))
    nodes, rels = snap["nodes"], snap["relationships"]
    if not any(r["type"] == "ARG" for r in rels):
        raise SystemExit(f"{snapshot} is not a document graph (no ARG edges).")
    sources = {s["article_id"]: {"title": s.get("title") or s["article_id"], "url": s.get("url")}
               for s in nodes.get("Source", [])}
    stmt_source, forms, mentioned = {}, defaultdict(set), defaultdict(set)
    for r in rels:
        if r["type"] == "FROM":
            stmt_source[r["start"][1]] = r["end"][1]
        elif r["type"] == "MENTIONED_IN":
            p = r.get("props") or {}
            key = r["start"][1]
            forms[key].update(f for f in (p.get("forms") or []) if f)
            if p.get("name"):
                forms[key].add(p["name"])
            mentioned[key].add(r["end"][1])
    entities = {}
    for e in nodes.get("Entity", []):
        name = e.get("canonical_name") or e["key"]
        entities[e["key"]] = {"n": name, "t": e.get("type") or "OTHER",
                              "f": sorted(forms[e["key"]] - {name}),
                              "src": sorted(mentioned[e["key"]])}
    statements = []
    for s in nodes.get("Statement", []):
        args = []
        for a in json.loads(s.get("args_json") or "[]"):
            args.append([a["role"], a.get("entity"), a.get("literal")])
        statements.append({
            "id": s["id"], "p": s.get("predicate_canonical") or s.get("predicate"),
            "pn": s.get("predicate"), "pt": s.get("predicate_text"),
            "s": s.get("sentence"), "tv": s.get("time_value"),
            "ts": year(s.get("time_start")), "te": year(s.get("time_end")),
            "src": stmt_source.get(s["id"]), "part": s.get("doc_part"),
            "u": s.get("sentence_index"), "a": args,
        })
    statements.sort(key=lambda st: (st["ts"] is None, st["ts"] or 0, st["src"] or "", st["u"] or 0))
    return {"sources": sources, "entities": entities, "statements": statements,
            "snapshot": snapshot.name, "counts": snap.get("counts", {})}


# A published page holds at most 16 MB. Past this much JSON the graph is embedded gzipped and
# base64-encoded (about a quarter of the size), and the browser unpacks it as the page opens.
COMPRESS_ABOVE = 8_000_000


def build(snapshot: Path, compress: Optional[bool] = None) -> str:
    data = json.dumps(export(snapshot), ensure_ascii=False, separators=(",", ":"))
    page = (HERE / "template.html").read_text(encoding="utf-8")
    if compress is None:
        compress = len(data.encode("utf-8")) > COMPRESS_ABOVE
    if compress:
        packed = base64.b64encode(gzip.compress(data.encode("utf-8"), compresslevel=9))
        return page.replace('/*GRAPH_GZIP*/""', '"' + packed.decode("ascii") + '"')
    # "</" inside the JSON would end the script element early.
    return page.replace("/*GRAPH_DATA*/null", data.replace("</", "<\\/"))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--compress", action="store_true",
                        help="embed the graph gzipped even when it is small")
    args = parser.parse_args()
    page = build(args.snapshot, compress=True if args.compress else None)
    args.out.write_text(page, encoding="utf-8")
    print(f"{args.out}: {len(page) / 1024:.0f} KB")


if __name__ == "__main__":
    main()
