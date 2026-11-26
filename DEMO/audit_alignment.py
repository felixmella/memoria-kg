"""CLI: export a build's judged alignment decisions as a sheet to label by hand.

Alignment precision is the number the thesis needs and the pipeline cannot produce by itself.
Every decision the judge made -- a merge, a "new", an inverse -- becomes one row: what came
in, the candidate it was merged into or kept apart from, their similarity, the judge's reason
and the sentence. Fill in `correct` (si / no) and `note`. Exact repeats and creations below
the similarity floor compared nothing and are left out.

The decisions are read from the build's Langfuse session, where each is a span; the graph
keeps only the outcome. A snapshot, when given, supplies the sentence for predicate decisions
made before the spans carried it.

    python audit_alignment.py build-01 --snapshot data/snapshots/build-01.json.gz

Writes data/audit/<session>-alignment.csv: semicolon-separated UTF-8 with BOM, which is what
Excel expects under a Spanish (Chile) locale.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import os
import sys
from pathlib import Path
from typing import Dict, Iterator, List, Optional, Tuple

AUDIT_DIR = Path(__file__).resolve().parent / "data" / "audit"
JUDGED = ("judge:match", "judge:new", "judge:inverse", "judge:invalid-key", "judge:error",
          "auto")
FIELDS = ["kind", "document", "route", "incoming", "incoming_type", "decision", "candidate",
          "candidate_type", "score", "reason", "sentence", "correct", "note"]
DECISION = {"judge:match": "merged into", "auto": "merged into (no judge)",
            "judge:inverse": "inverse of", "judge:new": "kept apart from",
            "judge:invalid-key": "kept apart from",
            "judge:error": "kept apart from (judge failed)"}


def _json(value):
    return json.loads(value) if isinstance(value, str) else (value or {})


def rows_from(observations: List[dict], document: str,
              sentences: Optional[Dict[Tuple[str, str], str]] = None) -> List[dict]:
    """One row per judged decision among one load trace's observations.

    `sentences` maps (document, raw predicate) to a sentence it was read from, for predicate
    spans that did not record one.
    """
    rows = []
    for o in sorted(observations, key=lambda o: o["startTime"]):
        if o.get("name") not in ("align-entity", "align-predicate"):
            continue
        given, out = _json(o.get("input")), _json(o.get("output"))
        route = out.get("route") or ""
        if route not in JUDGED and not route.startswith("veto:"):
            continue
        candidates = out.get("candidates") or []
        by_key = {c["key"]: c for c in candidates}
        if route in ("judge:match", "auto"):
            target = by_key.get(out["key"], {"key": out["key"]})
        elif route == "judge:inverse":
            target = by_key.get(out.get("inverse_of"), {"key": out.get("inverse_of")})
        else:  # kept apart: show the nearest candidate it was judged distinct from
            target = candidates[0] if candidates else {}
        entity = o["name"] == "align-entity"
        incoming = given.get("name") if entity else given.get("raw")
        sentence = given.get("sentence") or given.get("example") or ""
        if not entity and not sentence and sentences:
            sentence = sentences.get((document, incoming), "")
        rows.append({
            "kind": "entity" if entity else "predicate",
            "document": document,
            "route": route,
            "incoming": incoming,
            "incoming_type": given.get("type") or "",
            "decision": DECISION.get(route, f"kept apart from ({route})"),
            "candidate": target.get("name") or target.get("key") or "",
            "candidate_type": target.get("type") or "",
            "score": target.get("score", ""),
            "reason": out.get("reason", ""),
            "sentence": sentence,
            "correct": "",
            "note": "",
        })
    return rows


def _sentences_from(snapshot: Path) -> Dict[Tuple[str, str], str]:
    snap = json.load(gzip.open(snapshot, "rt", encoding="utf-8"))
    out: Dict[Tuple[str, str], str] = {}
    for st in snap["nodes"].get("Statement", []):
        out.setdefault((st["doc_id"], st["predicate_raw"]), st["sentence"])
    return out


def _session_loads(session: str, client=None) -> Iterator[Tuple[str, List[dict]]]:
    """(document, observations) for every graph-load trace of a Langfuse session, in the
    order the documents were loaded.

    Langfuse retired the trace listing this used to read (`/api/public/traces` and
    `/api/public/sessions/<id>` answer 410 Gone), so the session's observations are read
    directly and grouped by trace; each trace is named by its root observation. A trace with
    no root observation yet (a document still loading, or one stopped halfway) is left out."""
    if client is None:
        import httpx

        client = httpx.Client(base_url=os.environ["LANGFUSE_BASE_URL"].rstrip("/"), timeout=120,
                              auth=(os.environ["LANGFUSE_PUBLIC_KEY"],
                                    os.environ["LANGFUSE_SECRET_KEY"]))
    by_trace: Dict[str, List[dict]] = {}
    cursor = None
    while True:
        params = {"sessionId": session, "limit": 1000, "fields": "core,basic,io"}
        if cursor:
            params["cursor"] = cursor
        r = client.get("/api/public/v2/observations", params=params)
        r.raise_for_status()
        body = r.json()
        for o in body["data"]:
            by_trace.setdefault(o["traceId"], []).append(o)
        cursor = (body.get("meta") or {}).get("cursor")
        if not cursor or not body["data"]:
            break
    loads = []
    for observations in by_trace.values():
        root = next((o for o in observations if o.get("isRootObservation")), None)
        if root is not None and (root.get("name") or "").startswith("graph-load:"):
            loads.append((root.get("startTime") or "", root["name"].split(":", 1)[1],
                          observations))
    for _, document, observations in sorted(loads, key=lambda t: t[0]):
        yield document, observations


def main() -> None:
    from env import load_env

    parser = argparse.ArgumentParser(description="Export judged alignment decisions to label")
    parser.add_argument("session", help="Langfuse session of the build, e.g. build-01")
    parser.add_argument("--snapshot", default=None,
                        help="the build's snapshot, for predicate sentences the spans lack")
    parser.add_argument("--out", default=None,
                        help="default: data/audit/<session>-alignment.csv")
    args = parser.parse_args()

    load_env()
    if not (os.environ.get("LANGFUSE_PUBLIC_KEY") and os.environ.get("LANGFUSE_SECRET_KEY")):
        sys.exit("LANGFUSE_PUBLIC_KEY / LANGFUSE_SECRET_KEY must be set (see .env.example).")
    sentences = _sentences_from(Path(args.snapshot)) if args.snapshot else None
    rows = [row for document, observations in _session_loads(args.session)
            for row in rows_from(observations, document, sentences)]
    if not rows:
        sys.exit(f"No judged alignment decisions in session {args.session!r}.")

    out = Path(args.out) if args.out else AUDIT_DIR / f"{args.session}-alignment.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS, delimiter=";")
        writer.writeheader()
        writer.writerows(rows)
    merged = sum(1 for r in rows if r["decision"].startswith("merged"))
    print(f"{len(rows)} judged decisions ({merged} merges) -> {out}")


if __name__ == "__main__":
    main()
