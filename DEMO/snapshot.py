"""CLI: copy the graph between databases through a portable snapshot file.

The graph is built once, on the local database, and copied from there -- never rebuilt per
database. Rebuilding would not even give the same graph: alignment asks a model, and a second
run can decide differently. A snapshot also outlives any database: last semester's graph was
lost with its Aura instance, and a snapshot file would have survived it.

Examples:
    # Export the local graph (the default target) to data/snapshots/<timestamp>.json.gz:
    python snapshot.py export

    # Restore it into Aura, wiping whatever Aura held:
    python snapshot.py import data/snapshots/20260921-1830.json.gz --to aura --reset

A snapshot holds every node with all its properties (embeddings included) and every
relationship, identified by each label's unique key, so importing it reproduces the graph
exactly and lets a later aligned load continue from it.
"""

from __future__ import annotations

import argparse
import datetime as dt
import gzip
import json
import sys
from pathlib import Path
from typing import Dict, Iterator, List

from env import load_env
from graph.connection import Neo4jConnection
from graph.embeddings import EMBED_DIM
from graph.model import ensure_constraints, ensure_vector_indexes

ROOT = Path(__file__).resolve().parent
SNAPSHOT_DIR = ROOT / "data" / "snapshots"
FORMAT = 1

# The unique key of every label in the graph model (see graph/model.py). A node with any other
# label makes export fail, rather than silently leaving part of the graph out of the file.
KEYS = {"Source": "article_id", "Entity": "key", "Predicate": "key", "Statement": "id"}
BATCH = 500
# Relationship types that can hold several edges between the same two nodes, and the
# properties that tell them apart: a statement can name one entity in two arguments, and an
# entity can come from two inventory entries of one document.
REL_KEYS = {"ARG": ("order",), "MENTIONED_IN": ("doc_id", "entry_id")}


def _encode(value):
    """Neo4j values -> JSON. Temporal types are tagged so they come back as the same types."""
    from neo4j.time import Date, DateTime

    if isinstance(value, Date):
        return {"$date": value.iso_format()}
    if isinstance(value, DateTime):
        return {"$datetime": value.iso_format()}
    if isinstance(value, list):
        return [_encode(v) for v in value]
    return value


def _decode(value):
    if isinstance(value, dict) and "$date" in value:
        return dt.date.fromisoformat(value["$date"])
    if isinstance(value, dict) and "$datetime" in value:
        return dt.datetime.fromisoformat(value["$datetime"])
    if isinstance(value, list):
        return [_decode(v) for v in value]
    return value


def _batches(rows: List[dict]) -> Iterator[List[dict]]:
    for i in range(0, len(rows), BATCH):
        yield rows[i:i + BATCH]


def _counts(conn: Neo4jConnection) -> Dict[str, int]:
    nodes = {r["l"]: r["n"] for r in conn.run(
        "MATCH (n) RETURN labels(n)[0] AS l, count(*) AS n")}
    rels = conn.run("MATCH ()-[r]->() RETURN count(r) AS n")[0]["n"]
    return {**nodes, "relationships": rels}


# The vectors of entities and predicates (of each name of an entity and each member of a
# predicate): most of a snapshot's size, and needed only to align more documents onto the graph.
VECTOR_PROPERTIES = ("embedding", "member_embeddings", "alias_embeddings")


def export_graph(conn: Neo4jConnection, embeddings: bool = True) -> dict:
    """The whole graph as a snapshot. Without `embeddings` it leaves out the vectors: such a
    snapshot reads, measures and imports like any other (metrics.py, eval_links.py, the
    explorer), but an aligned load cannot continue on the graph it restores, and load.py
    refuses to try (entities without embeddings)."""
    labels = {r["l"] for r in conn.run("MATCH (n) UNWIND labels(n) AS l RETURN DISTINCT l")}
    unknown = labels - set(KEYS)
    if unknown:
        raise SystemExit(f"Cannot export: labels {sorted(unknown)} have no unique key in KEYS.")

    nodes = {}
    with conn._driver.session(database=conn.database) as session:
        for label, key in KEYS.items():
            result = session.run(f"MATCH (n:{label}) RETURN properties(n) AS p")
            nodes[label] = [{k: _encode(v) for k, v in rec["p"].items()
                             if embeddings or k not in VECTOR_PROPERTIES} for rec in result]

        rels = []
        for rec in session.run(
            "MATCH (a)-[r]->(b) RETURN type(r) AS type, labels(a)[0] AS sl, labels(b)[0] AS el, "
            "a[$ak[labels(a)[0]]] AS s, b[$ak[labels(b)[0]]] AS e, properties(r) AS p",
            ak=KEYS,
        ):
            rels.append({"type": rec["type"], "start": [rec["sl"], rec["s"]],
                         "end": [rec["el"], rec["e"]],
                         "props": {k: _encode(v) for k, v in rec["p"].items()}})

    return {
        "format": FORMAT,
        "exported_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "source": conn.target,
        "embeddings": embeddings,
        "keys": KEYS,
        "counts": {**{l: len(n) for l, n in nodes.items() if n},
                   "relationships": len(rels)},
        "nodes": nodes,
        "relationships": rels,
    }


def import_graph(conn: Neo4jConnection, snap: dict) -> None:
    if snap.get("format") != FORMAT:
        raise SystemExit(f"Unsupported snapshot format {snap.get('format')!r}.")
    ensure_constraints(conn)
    dim = next((len(n["embedding"]) for n in snap["nodes"].get("Entity", [])
                if isinstance(n.get("embedding"), list)), EMBED_DIM)
    ensure_vector_indexes(conn, dim=dim)

    for label, rows in snap["nodes"].items():
        key = KEYS[label]  # labels are only ever interpolated from this constant
        for batch in _batches(rows):
            conn.write(
                f"UNWIND $rows AS r MERGE (n:{label} {{{key}: r.{key}}}) SET n = r",
                rows=[{k: _decode(v) for k, v in r.items()} for r in batch],
            )

    groups: Dict[tuple, List[dict]] = {}
    for r in snap["relationships"]:
        groups.setdefault((r["type"], r["start"][0], r["end"][0]), []).append(r)
    for (rtype, sl, el), rows in groups.items():
        if sl not in KEYS or el not in KEYS or not rtype.replace("_", "").isalnum():
            raise SystemExit(f"Refusing unexpected relationship {rtype} ({sl} -> {el}).")
        # Merged on its distinguishing properties: merging on the type alone would collapse
        # two ARG edges between a statement and an entity into one.
        identity = ", ".join(f"{k}: r.p.{k}" for k in REL_KEYS.get(rtype, ()))
        for batch in _batches(rows):
            conn.write(
                f"UNWIND $rows AS r "
                f"MATCH (a:{sl} {{{KEYS[sl]}: r.s}}) MATCH (b:{el} {{{KEYS[el]}: r.e}}) "
                f"MERGE (a)-[x:{rtype} {{{identity}}}]->(b) SET x = r.p",
                rows=[{"s": r["start"][1], "e": r["end"][1],
                       "p": {k: _decode(v) for k, v in r["props"].items()}} for r in batch],
            )


def main() -> None:
    parser = argparse.ArgumentParser(description="Export or import a graph snapshot")
    sub = parser.add_subparsers(dest="cmd", required=True)
    exp = sub.add_parser("export", help="write the graph to a snapshot file")
    exp.add_argument("--from", dest="source", choices=["local", "aura"], default="local")
    exp.add_argument("--out", default=None, help="default: data/snapshots/<timestamp>.json.gz")
    exp.add_argument("--no-embeddings", action="store_true",
                     help="leave out the vectors: a fraction of the size, enough to read and "
                          "measure the graph, not to align more documents onto it")
    imp = sub.add_parser("import", help="load a snapshot file into a database")
    imp.add_argument("file")
    imp.add_argument("--to", dest="target", choices=["local", "aura"], default="aura")
    imp.add_argument("--reset", action="store_true",
                     help="wipe the target first (required if it is not empty)")
    args = parser.parse_args()

    load_env()
    target = args.source if args.cmd == "export" else args.target
    try:
        conn = Neo4jConnection(target=target)
        conn.verify()
    except Exception as exc:
        sys.exit(f"Could not connect to Neo4j ({target}): {exc}")

    if args.cmd == "export":
        snap = export_graph(conn, embeddings=not args.no_embeddings)
        out = Path(args.out) if args.out else (
            SNAPSHOT_DIR / f"{dt.datetime.now():%Y%m%d-%H%M}.json.gz")
        out.parent.mkdir(parents=True, exist_ok=True)
        with gzip.open(out, "wt", encoding="utf-8") as f:
            json.dump(snap, f, ensure_ascii=False)
        # MB of 2**20 bytes, as GitHub and Windows count them, so the sizes match theirs.
        print(f"Exported {args.source}: {snap['counts']} -> {out} "
              f"({out.stat().st_size / 2**20:.1f} MB)")
    else:
        with gzip.open(args.file, "rt", encoding="utf-8") as f:
            snap = json.load(f)
        existing = conn.run("MATCH (n) RETURN count(n) AS n")[0]["n"]
        if existing and not args.reset:
            sys.exit(f"{args.target} already holds {existing} nodes. Pass --reset to replace "
                     "them; a snapshot is never merged into another graph.")
        if args.reset:
            conn.run("MATCH (n) DETACH DELETE n")
        import_graph(conn, snap)
        if snap.get("embeddings") is False:
            print("This snapshot has no embeddings: the graph can be read and measured, but "
                  "no aligned load can continue on it.")
        now = _counts(conn)
        match = all(now.get(k, 0) == v for k, v in snap["counts"].items())
        print(f"Imported into {args.target}: {now}")
        print("Counts match the snapshot." if match else
              f"MISMATCH with the snapshot: {snap['counts']}")
        if not match:
            sys.exit(1)
    conn.close()


if __name__ == "__main__":
    main()
