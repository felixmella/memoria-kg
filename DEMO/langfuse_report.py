"""CLI: two readings of Langfuse the run files do not hold (read-only, free).

    # reasoning against answer tokens over whole runs, through each file's trace:
    python langfuse_report.py reasoning data/output/eval100-deepseek-v4.1-flash-thinking-low
    # the traced calls of a window, by name: how many, how long, how many failed and why;
    # --every 10 splits them into 10-minute buckets (how the judge's latency moved):
    python langfuse_report.py calls --from 2026-11-26T16:00 --to 2026-11-26T17:27 \
        --names entity-judge predicate-judge --every 10

The keys are read from .env (LANGFUSE_BASE_URL, LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY) and
never printed. Only the observations endpoint is used: Langfuse retired the trace and session
listings (`/api/public/traces`, `/api/public/sessions/<id>` answer 410 Gone).
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Iterable, List, Optional

JUDGE_TIMEOUT = 45   # graph/aligner.py: a judge call longer than this was retried


def _client():
    import httpx

    return httpx.Client(base_url=os.environ["LANGFUSE_BASE_URL"].rstrip("/"), timeout=120,
                        auth=(os.environ["LANGFUSE_PUBLIC_KEY"], os.environ["LANGFUSE_SECRET_KEY"]))


def observations(client, **params) -> List[dict]:
    """Every observation the v2 endpoint returns for these filters, all pages."""
    rows, cursor = [], None
    while True:
        query = dict(params, limit=1000)
        if cursor:
            query["cursor"] = cursor
        r = client.get("/api/public/v2/observations", params=query)
        r.raise_for_status()
        body = r.json()
        rows += body["data"]
        cursor = (body.get("meta") or {}).get("cursor")
        if not cursor or not body["data"]:
            return rows


def _seconds(o: dict) -> Optional[float]:
    s, e = o.get("startTime"), o.get("endTime")
    if not (s and e):
        return None
    return (datetime.fromisoformat(e.replace("Z", "+00:00"))
            - datetime.fromisoformat(s.replace("Z", "+00:00"))).total_seconds()


def reasoning_totals(generations: Iterable[dict]) -> Dict[str, int]:
    """Answer and reasoning tokens of these generations. A call that failed at the cap has
    no usage in Langfuse, so it is counted apart (`failed`), not in the tokens."""
    out = Counter()
    for g in generations:
        if g.get("type") != "GENERATION":
            continue
        u = g.get("usageDetails") or {}
        out["answer"] += u.get("output") or 0
        out["reasoning"] += u.get("output_reasoning_tokens") or 0
        out["failed"] += g.get("level") == "ERROR"
    return dict(out)


def call_summary(generations: Iterable[dict], names: Optional[Iterable[str]] = None,
                 every: Optional[int] = None) -> Dict[str, dict]:
    """Per call name (and per bucket of `every` minutes): count, median, p90 and longest
    duration, how many ran past the judge's timeout, errors and their messages."""
    names = set(names) if names else None
    groups: Dict[str, List[dict]] = defaultdict(list)
    for g in generations:
        if g.get("type") != "GENERATION" or (names and g.get("name") not in names):
            continue
        key = g.get("name") or "?"
        if every:
            t = datetime.fromisoformat(g["startTime"].replace("Z", "+00:00"))
            key = f"{t:%H}:{t.minute // every * every:02d} {key}"
        groups[key].append(g)
    out = {}
    for key, gs in sorted(groups.items()):
        ds = sorted(d for d in (_seconds(g) for g in gs) if d is not None)
        out[key] = {
            "calls": len(gs),
            "median": statistics.median(ds) if ds else None,
            "p90": ds[int(0.9 * len(ds))] if ds else None,
            "max": ds[-1] if ds else None,
            "over_timeout": sum(1 for d in ds if d > JUDGE_TIMEOUT),
            "errors": sum(1 for g in gs if g.get("level") == "ERROR"),
            "messages": Counter((g.get("statusMessage") or "")[:80] for g in gs
                                if g.get("level") == "ERROR"),
        }
    return out


def _utc(value: str) -> str:
    t = datetime.fromisoformat(value)
    t = t if t.tzinfo else t.replace(tzinfo=timezone.utc)
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def main() -> None:
    from env import load_env

    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    rs = sub.add_parser("reasoning", help="answer and reasoning tokens of whole runs")
    rs.add_argument("runs", type=Path, nargs="+")
    cs = sub.add_parser("calls", help="the traced calls of a window, by name")
    cs.add_argument("--from", dest="start", required=True, help="ISO, UTC unless it says")
    cs.add_argument("--to", dest="end", default=None, help="ISO; otherwise now")
    cs.add_argument("--names", nargs="*", default=None, help="only these call names")
    cs.add_argument("--every", type=int, default=None, help="buckets of this many minutes")
    args = parser.parse_args()
    load_env()
    client = _client()
    if args.cmd == "reasoning":
        for folder in args.runs:
            gens = []
            for f in sorted(folder.glob("*.json")):
                tid = json.loads(f.read_text(encoding="utf-8"))["run"].get("trace_id")
                if tid:
                    gens += observations(client, traceId=tid, fields="core,usage")
            t = reasoning_totals(gens)
            total = t.get("answer", 0) + t.get("reasoning", 0)
            print(f"{folder.name}: answer {t.get('answer', 0):,}, reasoning {t.get('reasoning', 0):,} "
                  f"({t.get('reasoning', 0) / max(1, total):.0%} of what it generated); "
                  f"{t.get('failed', 0)} failed calls without usage")
    else:
        end = _utc(args.end) if args.end else datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        gens = observations(client, type="GENERATION", fromStartTime=_utc(args.start),
                            toStartTime=end, fields="core,basic")
        for key, s in call_summary(gens, args.names, args.every).items():
            if s["median"] is None:
                print(f"{key}: {s['calls']} calls")
                continue
            print(f"{key}: {s['calls']} calls, median {s['median']:.1f} s, p90 {s['p90']:.1f} s, "
                  f"max {s['max']:.1f} s, past {JUDGE_TIMEOUT} s {s['over_timeout']}, errors {s['errors']}")
            for message, n in s["messages"].most_common(3):
                print(f"    x{n} {message}")


if __name__ == "__main__":
    main()
