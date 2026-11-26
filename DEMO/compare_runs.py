"""CLI: document-graph extraction runs side by side, on the measures of the evaluation's rule
(ROADMAP.md 8.2). Offline: it reads the run folders, the corpus manifest and the editors' links.

    python compare_runs.py data/output/eval100-deepseek-v4.1-flash data/output/eval100-glm-5.3-flash --markdown
    # every run cut to the minisites all the --only folders wrote (the same texts):
    python compare_runs.py <runs ...> --markdown --only data/output/eval100-hy4-flash-thinking

What counts:
- **Failed calls** are those the endpoint or the answer's shape made fail; the detections
  that lead to a retry (`miscopied`, `entity_in_literal`, `thin`) are counted apart.
- **An error the checks catch** is any anomaly but `no_entity_argument` and `entity_unused`,
  which are measured on their own ("without an entity", "cited by no statement").
- **A minisite the run tried and did not write** (its last line in `batch.jsonl` is an error
  and there is no file: every call failed) counts against the run, unless `--only` cuts the
  runs to written minisites: its units unanswered, its calls failed, what they cost spent, and
  a call at the cap as `max_tokens` output tokens.
- **USD for the corpus** scales a run's cost by characters, over the manifest's minisites.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
from typing import Dict, List, Optional, Set

import eval_links
from corpus import CORPUS_DIR

OUTPUT_DIR = Path(__file__).resolve().parent / "data" / "output"
DETECTIONS = {"miscopied", "entity_in_literal", "thin"}
NOT_ERRORS = {"no_entity_argument", "entity_unused"}
LABELS = {
    "eval100-deepseek-v4.1-flash": "DeepSeek V4.1 Flash (reference)",
    "eval100-deepseek-v4.1-flash-repeat": "the same, again",
    "eval100-deepseek-v4.1-flash-thinking-low": "the same, thinking at `low`",
    "eval100-glm-5.3-flash": "GLM-5.3-Flash",
    "eval100-qwen3-235b": "Qwen3 235B A22B 2507",
    "eval100-deepseek-v4-flash": "DeepSeek V4 Flash 0731",
    "eval100-deepseek-v4-pro": "DeepSeek V4 Pro 0813",
    "eval100-gemma-4-26b": "Gemma 4 26B A4B",
    "eval100-hy4-flash": "Hy4-flash",
    "eval100-hy4-flash-thinking": "Hy4-flash, thinking",
}


def _escape(name: str) -> str:
    return "".join(f"[{c}]" if c in "[]*?" else c for c in name)


def units_of(stem: str, output_dir: Path = OUTPUT_DIR) -> int:
    """A minisite's units, from any document-graph run that wrote it: the units are the
    text's, the same in every run."""
    for path in sorted(output_dir.glob(f"*/{_escape(stem)}.json")):
        d = json.loads(path.read_text(encoding="utf-8"))
        if "coverage" in d:
            return d["coverage"]["n_units"]
    raise FileNotFoundError(f"no document-graph run has {stem!r}")


def lost(folder: Path) -> List[dict]:
    """The `batch.jsonl` lines of the minisites the run tried and did not write."""
    log = folder / "batch.jsonl"
    if not log.exists():
        return []
    last = {}
    for line in log.read_text(encoding="utf-8").splitlines():
        if line.strip():
            r = json.loads(line)
            last[r["stem"]] = r
    return [r for s, r in last.items() if r.get("error") and not (folder / f"{s}.json").exists()]


def measures(folder: Path, only: Optional[Set[str]] = None, manifest: Optional[dict] = None,
             links: Optional[dict] = None) -> Counter:
    """The measures of one run, on its minisites in `only` if given."""
    import metrics

    manifest = manifest or json.loads((CORPUS_DIR / "manifest.json").read_text(encoding="utf-8"))
    links = links if links is not None else json.loads((CORPUS_DIR / "links.json").read_text(encoding="utf-8"))
    docs = {}
    for p in sorted(folder.glob("*.json")):
        if only is None or p.stem in only:
            d = json.loads(p.read_text(encoding="utf-8"))
            docs[d["source"]["doc_id"]] = d
    m, failures = Counter(), Counter()
    for d in docs.values():
        cov, run = d["coverage"], d["run"]
        m["units"] += cov["n_units"]
        m["unanswered"] += len(cov.get("unit_missing") or [])
        m["calls"] += len(run["calls"])
        m["cost"] += sum(c.get("cost") or 0 for c in run["calls"])
        m["out_tokens"] += sum(c.get("completion_tokens") or 0 for c in run["calls"])
        for f in run.get("failures") or []:
            failures[f.get("error")] += 1
        for s in d["statements"]:
            args = s.get("args") or []
            m["statements"] += 1
            m["three_or_more"] += len(args) >= 3
            m["without_entity"] += not any(a.get("entity") for a in args)
            m["unanchored"] += (s.get("time") or {}).get("value") is None
            m["statements_with_errors"] += any(a.split(":")[0] not in NOT_ERRORS
                                               for a in s.get("anomalies") or [])
        for e in d["inventory"]:
            kinds = [a.split(":")[0] for a in e.get("anomalies") or []]
            m["entries"] += 1
            m["entries_with_errors"] += any(k not in NOT_ERRORS for k in kinds)
            m["entries_uncited"] += "entity_unused" in kinds
    m["failed_calls"] = sum(n for k, n in failures.items() if k not in DETECTIONS)
    m["detections"] = sum(n for k, n in failures.items() if k in DETECTIONS)
    gone = lost(folder) if only is None else []
    cap = next((((d["run"].get("params") or {}).get("request_params") or {}).get("max_tokens")
                for d in docs.values()), None)
    for r in gone:
        n = units_of(r["stem"], folder.parent)
        kind = (r.get("error") or ":").split(":")[1].strip()
        m["units"] += n
        m["unanswered"] += n
        m["calls"] += r.get("failures") or 0
        m["failed_calls"] += r.get("failures") or 0
        m["cost"] += r.get("cost") or 0
        if kind == "length" and cap:
            m["out_tokens"] += cap * (r.get("failures") or 0)
        failures[kind + " (lost)"] += r.get("failures") or 0
    reached, _ = eval_links.follow_links(docs, manifest, links, {}, CORPUS_DIR)
    m["links"], m["links_declared"], m["links_tight"] = eval_links.entry_rates(reached).get("ut", (0, 0, 0))
    literal = metrics.indicators([d for d in metrics.load_run(str(folder))
                                  if only is None or d.source.doc_id in only]).get(
        "Statements with an entity inside a literal", "")
    m["literal"] = int(literal.split(" ")[0]) if " of " in literal else 0
    m["docs"], m["lost"] = len(docs), len(gone)
    have = {p.stem for p in folder.glob("*.json") if only is None or p.stem in only}
    have |= {r["stem"] for r in gone}
    sizes = {r["stem"]: r["narrative_chars"] + r["chronology_chars"] for r in manifest["minisites"]}
    m["chars"] = sum(sizes.get(s, 0) for s in have)
    m["corpus_chars"] = sum(sizes.values())
    log = folder / "batch.jsonl"
    rows = ([json.loads(x) for x in log.read_text(encoding="utf-8").splitlines() if x.strip()]
            if log.exists() else [])
    secs = {r["stem"]: r["seconds"] for r in rows if r.get("seconds") and not r.get("error")
            and (only is None or r["stem"] in only)}
    m["seconds"] = sum(secs.values()) / len(secs) if secs else float("nan")
    m["failure_kinds"] = dict(failures)
    return m


def pct(a, b) -> str:
    return f"{100 * a / b:.1f}%" if b else "-"


ROWS = [
    ("Minisites", lambda m: f"{m['docs']}" + (f" ({m['lost']} lost)" if m["lost"] else "")),
    ("Units unanswered", lambda m: f"{m['unanswered']} ({pct(m['unanswered'], m['units'])})"),
    ("Failed calls", lambda m: f"{m['failed_calls']} of {m['calls']} ({pct(m['failed_calls'], m['calls'])})"),
    ("Retries for a detection", lambda m: str(m["detections"])),
    ("Statements", lambda m: str(m["statements"])),
    ("  per unit", lambda m: f"{m['statements'] / max(1, m['units']):.2f}"),
    ("  with three or more participants", lambda m: pct(m["three_or_more"], m["statements"])),
    ("  without an entity", lambda m: pct(m["without_entity"], m["statements"])),
    ("  unanchored in time", lambda m: pct(m["unanchored"], m["statements"])),
    ("  with an error the checks catch", lambda m: pct(m["statements_with_errors"], m["statements"])),
    ("  with an entity inside a literal", lambda m: pct(m["literal"], m["statements"])),
    ("Inventory entries", lambda m: str(m["entries"])),
    ("  cited by no statement", lambda m: pct(m["entries_uncited"], m["entries"])),
    ("  with an error the checks catch", lambda m: pct(m["entries_with_errors"], m["entries"])),
    ("Editors' links to minisites declared",
     lambda m: f"{m['links_declared']} of {m['links']} ({pct(m['links_declared'], m['links'])})"),
    ("  tightly", lambda m: pct(m["links_tight"], m["links"])),
    ("Output tokens", lambda m: f"{m['out_tokens']:,}"),
    ("USD", lambda m: f"{m['cost']:.3f}"),
    ("USD for the corpus, projected", lambda m: f"{m['cost'] * m['corpus_chars'] / max(1, m['chars']):.1f}"),
    ("Seconds per minisite", lambda m: f"{m['seconds']:.0f}"),
]


def table(data: Dict[str, Counter], markdown: bool = False) -> str:
    names = list(data)
    if markdown:
        lines = ["| | " + " | ".join(LABELS.get(n, n) for n in names) + " |",
                 "|---|" + "---|" * len(names)]
        lines += [f"| {label.strip()} | " + " | ".join(fn(data[n]) for n in names) + " |"
                  for label, fn in ROWS]
    else:
        width = max(len(label) for label, _ in ROWS)
        lines = [" " * width + "".join(f"{n.replace('eval100-', ''):>24}" for n in names)]
        lines += [f"{label:<{width}}" + "".join(f"{fn(data[n]):>24}" for n in names)
                  for label, fn in ROWS]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("runs", type=Path, nargs="+", help="run folders, data/output/<run>")
    parser.add_argument("--only", type=Path, nargs="+", default=None, metavar="FOLDER",
                        help="cut every run to the minisites all these folders wrote")
    parser.add_argument("--markdown", action="store_true", help="a Markdown table")
    args = parser.parse_args()
    only = None
    if args.only:
        only = set.intersection(*({p.stem for p in f.glob("*.json")} for f in args.only))
        print(f"{len(only)} minisites in every --only folder")
    data = {r.name: measures(r, only) for r in args.runs}
    print(table(data, args.markdown))
    for name, m in data.items():
        print(name, "failures:", m["failure_kinds"])


if __name__ == "__main__":
    main()
