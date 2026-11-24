"""A picture of a whole graph, from its snapshot: every entity, laid out by force.

Two views of the same document graph (schema version 3):

    entities     entities only, two of them linked when some statement has both as
                 arguments; the clusters (periods, subjects) show best here
    statements   the graph as stored: each Statement a small grey point linked to the
                 entities that take part in it (ARG)

Both draw the main connected component, colour entities by type, size them by degree and
name the 40 most connected. No model is called and nothing is written to a database.

    python overview_figure.py data/snapshots/corpus-v3-01-991.json.gz \
        data/figures/corpus-v3-01-entidades.png --mode entities

It needs `igraph` and `matplotlib`, which the pipeline does not:
`pip install -r requirements-figures.txt`. The layout (DrL) is random, so two renders
differ in placement, not in content.
"""

from __future__ import annotations

import argparse
import gzip
import json
import sys
import time
from collections import Counter
from itertools import combinations
from pathlib import Path

COLOURS = {"PERSON": "#4ea1ff", "WORK": "#ffb347", "ORG": "#7bd88f", "PLACE": "#ff6b6b",
           "EVENT": "#c792ea", "ROLE": "#f8e45c", "OTHER": "#9aa0a6"}
STATEMENT_COLOUR = "#d0d6de"
BACKGROUND = "#0b0e14"
NAMED = 40


def _dots(n: int) -> str:
    """12345 -> '12.345', as the report writes numbers."""
    return f"{n:_}".replace("_", ".")


def read_graph(path: Path):
    """Entities {key: (name, type)} and the ARG edges as (statement id, entity key)."""
    snap = json.load(gzip.open(path, "rt", encoding="utf-8"))
    entities = {}
    for node in snap["nodes"]["Entity"]:
        props = node.get("props", node)
        entities[props["key"]] = (props["canonical_name"], props["type"])
    rels = snap["relationships"]
    args = rels["ARG"] if isinstance(rels, dict) else [r for r in rels if r.get("type") == "ARG"]
    return entities, [(r["start"][1], r["end"][1]) for r in args]


def build(entities, args, mode: str):
    """The igraph graph of the chosen view, and for each vertex its kind and its name."""
    import igraph as ig

    if mode == "entities":
        by_statement: dict = {}
        for st, e in args:
            by_statement.setdefault(st, set()).add(e)
        pairs = Counter()
        for members in by_statement.values():
            pairs.update(combinations(sorted(members), 2))
        keys = sorted({k for pair in pairs for k in pair})
        index = {k: i for i, k in enumerate(keys)}
        g = ig.Graph(n=len(keys), edges=[(index[a], index[b]) for a, b in pairs])
        g.es["weight"] = list(pairs.values())
        kinds = [entities[k][1] for k in keys]
        names = [entities[k][0] for k in keys]
    else:
        index, kinds, names, edges = {}, [], [], []

        def vertex(key, kind, name):
            if key not in index:
                index[key] = len(kinds)
                kinds.append(kind)
                names.append(name)
            return index[key]

        for st, e in args:
            edges.append((vertex(("S", st), "STATEMENT", ""),
                          vertex(("E", e), entities[e][1], entities[e][0])))
        g = ig.Graph(n=len(kinds), edges=edges).simplify()
    g.vs["kind"] = kinds
    g.vs["name"] = names
    return g


def draw(g, out: Path, mode: str, subtitle: str) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.collections import LineCollection

    weights = g.es["weight"] if "weight" in g.es.attributes() else None
    xy = g.layout_drl(weights=weights).coords
    xs, ys = zip(*xy)
    deg = g.degree()
    kinds = g.vs["kind"]

    fig = plt.figure(figsize=(16, 16), dpi=200, facecolor=BACKGROUND)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_facecolor(BACKGROUND)
    ax.axis("off")
    ax.add_collection(LineCollection([(xy[e.source], xy[e.target]) for e in g.es],
                                     colors="#8fa3bf", linewidths=0.15 if mode == "entities" else 0.12,
                                     alpha=0.06 if mode == "entities" else 0.05))
    statements = [i for i, k in enumerate(kinds) if k == "STATEMENT"]
    entity_ix = [i for i, k in enumerate(kinds) if k != "STATEMENT"]
    if statements:
        ax.scatter([xs[i] for i in statements], [ys[i] for i in statements], s=0.25,
                   c=STATEMENT_COLOUR, alpha=0.35, linewidths=0)
    scale = (0.6, 0.35) if mode == "entities" else (0.8, 0.3)
    ax.scatter([xs[i] for i in entity_ix], [ys[i] for i in entity_ix],
               s=[scale[0] + scale[1] * deg[i] ** 0.75 for i in entity_ix],
               c=[COLOURS.get(kinds[i], COLOURS["OTHER"]) for i in entity_ix],
               alpha=0.85 if mode == "entities" else 0.9, linewidths=0)
    for i in sorted(entity_ix, key=lambda i: -deg[i])[:NAMED]:
        ax.text(xs[i], ys[i], g.vs[i]["name"], color="white", fontsize=7, alpha=0.9,
                ha="center", va="bottom")
    if statements:
        ax.scatter([], [], c=STATEMENT_COLOUR, s=40, label=f"Afirmación ({_dots(len(statements))})")
    counts = Counter(kinds[i] for i in entity_ix)
    for kind, colour in COLOURS.items():
        ax.scatter([], [], c=colour, s=40, label=f"{kind} ({_dots(counts.get(kind, 0))})")
    ax.legend(loc="lower left", frameon=False, labelcolor="white", fontsize=11)
    ax.text(0.01, 0.985, "Memoria Chilena — grafo del corpus completo", transform=ax.transAxes,
            color="white", fontsize=16, va="top")
    ax.text(0.01, 0.962, subtitle, transform=ax.transAxes, color="#b0b8c4", fontsize=11, va="top")
    ax.autoscale()
    fig.savefig(out, facecolor=fig.get_facecolor())
    plt.close(fig)
    # A palette of 256 colours keeps the picture as it is at a third of the size.
    from PIL import Image
    with Image.open(out) as im:
        im.convert("RGB").quantize(colors=256, method=Image.Quantize.MEDIANCUT).save(
            out, optimize=True)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("snapshot", type=Path, help="a graph snapshot (snapshot.py export)")
    ap.add_argument("out", type=Path, help="the PNG to write")
    ap.add_argument("--mode", choices=["entities", "statements"], default="entities")
    args = ap.parse_args(argv)

    t0 = time.time()
    entities, arg_edges = read_graph(args.snapshot)
    g = build(entities, arg_edges, args.mode)
    main_part = g.connected_components().giant()
    statements = sum(1 for k in main_part.vs["kind"] if k == "STATEMENT")
    shown = main_part.vcount() - statements
    if args.mode == "entities":
        subtitle = (f"Cada punto es una entidad; una línea une dos entidades que aparecen en una "
                    f"misma afirmación. Componente principal: {_dots(shown)} de las "
                    f"{_dots(len(entities))} entidades, {_dots(main_part.ecount())} pares.")
    else:
        subtitle = (f"Cada afirmación (gris) unida a las entidades que participan en ella. "
                    f"Componente principal: {_dots(statements)} afirmaciones y "
                    f"{_dots(shown)} entidades.")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    draw(main_part, args.out, args.mode, subtitle)
    print(f"{args.out}: {main_part.vcount()} vertices, {main_part.ecount()} edges "
          f"({time.time() - t0:.0f} s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
