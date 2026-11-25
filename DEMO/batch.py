"""CLI: the document-graph extraction of many minisites of the corpus, under a budget.

`run.py --method document-graph` extracts one minisite; this runs it over the minisites of
`data/corpus/manifest.json` (written by `corpus.py parse`) into one named run folder,
`data/output/<run>/<stem>.json`, the same file `run.py` would write.

- **Resumable.** A minisite whose output exists is not extracted again, so an interrupted
  batch continues where it stopped by running the same command.
- **Budget.** `--budget` (USD) is required for a paid run. The run's spending is the cost the
  endpoint reported for every call already saved in the folder, plus a reservation for each
  minisite in progress (its characters times the cost per character observed so far). A
  minisite starts only if that total stays within the budget.
- **Systemic failures stop it.** A minisite whose every call fails is not written (as in
  `run.py`), and three such minisites in a row stop the batch: that is a key, quota or
  balance problem, not the text.
- `--dry-run` prints the selection and the projected cost without calling anything.
- **The triple method.** `--triples-from <run>` extracts triples (`document-triples`) for
  the minisites that document-graph run holds, starting from each one's inventory there; a
  minisite the paired run lacks is left out. The selection options apply as usual.

Every minisite is one line of `batch.jsonl` in the run folder: what it cost, how many
statements, or why it failed.

Examples:
    python batch.py --run corpus-v3-01 --sample 50 --seed 1 --dry-run
    python batch.py --run corpus-v3-01 --around 3647 3430 3486 --size 60 --dry-run
    python batch.py --run corpus-v3-01 --sample 50 --seed 1 --budget 0.50 --workers 4
    python batch.py --run corpus-v3-01 --status
    python batch.py --run triples-v3-02 --triples-from corpus-v3-02 --budget 4 --workers 8
"""

from __future__ import annotations

import argparse
import json
import os
import random
import sys
import threading
import time
from collections import Counter
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional

from corpus import CORPUS_DIR, load_manifest
from extraction.calls import is_endpoint_failure

ROOT = Path(__file__).resolve().parent
OUTPUT_DIR = ROOT / "data" / "output"
# USD per source character before the run has measured its own: the pilot's most expensive
# minisite (Juan Antonio Ríos, 1.14 per million) with a margin.
DEFAULT_RATE = 1.5e-6
SYSTEMIC_STOP = 3
# "Model busy" (429) is the endpoint's and passes: such a minisite goes back in the queue, up to
# this many times, and no new one starts for COOLDOWN seconds. It never counts toward the stop.
RATE_LIMIT_RETRIES = 3
COOLDOWN = 60.0


def doc_cost(doc_json: dict) -> float:
    return sum(c.get("cost") or 0.0 for c in doc_json.get("run", {}).get("calls", []))


def doc_chars(record: dict) -> int:
    return record["narrative_chars"] + record["chronology_chars"]


def select(sites: List[dict], ids: Optional[List[int]] = None, sample: int = 0,
           seed: int = 0, limit: int = 0, max_chars: int = 0) -> List[dict]:
    """The minisites to extract, in a reproducible order."""
    chosen = [s for s in sites if s["files"].get("narrative") or s["files"].get("chronology")]
    if ids:
        wanted = set(ids)
        chosen = [s for s in chosen if s["article_id"] in wanted]
    if max_chars:
        chosen = [s for s in chosen if doc_chars(s) <= max_chars]
    if sample:
        chosen = random.Random(seed).sample(chosen, min(sample, len(chosen)))
    if limit:
        chosen = chosen[:limit]
    return chosen


def connected(sites: List[dict], links: dict, seeds: List[int], size: int) -> List[dict]:
    """A set of `size` minisites grown from `seeds` along the editors' links: each step adds
    the minisite with the most links to or from those already in (ties by fewer characters,
    then id), so a partial build is one dense region of the site rather than scattered
    minisites. `links` is `corpus.py`'s links.json; links to articles inside a minisite (`ui`)
    or to digitized objects (`od`) do not join minisites and are not followed."""
    by_id = {s["article_id"]: s for s in sites
             if s["files"].get("narrative") or s["files"].get("chronology")}
    edges: Dict[int, Counter] = {aid: Counter() for aid in by_id}
    for source, parts in links.items():
        a = int(source)
        for part in parts.values():
            for link in part:
                b = link["target"]
                if link["kind"] == "ut" and a in by_id and b in by_id and a != b:
                    edges[a][b] += 1
                    edges[b][a] += 1
    chosen = [aid for aid in dict.fromkeys(seeds) if aid in by_id][:size]
    score: Counter = Counter()
    for aid in chosen:
        score.update(edges[aid])
    while len(chosen) < size:
        taken = set(chosen)
        best = min((aid for aid in score if aid not in taken and score[aid] > 0),
                   key=lambda aid: (-score[aid], doc_chars(by_id[aid]), aid), default=None)
        if best is None:
            break
        chosen.append(best)
        score.update(edges[best])
    return [by_id[aid] for aid in chosen]


@dataclass
class Ledger:
    """What the run has spent and reserved, shared by the workers."""

    budget: float
    spent: float = 0.0
    chars_done: int = 0
    reserved: Dict[str, float] = field(default_factory=dict)
    lock: threading.Lock = field(default_factory=threading.Lock)

    @property
    def rate(self) -> float:
        if self.chars_done < 20_000:  # too little measured to trust
            return max(DEFAULT_RATE, self.spent / self.chars_done) if self.chars_done else \
                DEFAULT_RATE
        return self.spent / self.chars_done

    def reserve(self, stem: str, chars: int) -> bool:
        with self.lock:
            need = chars * self.rate
            if self.spent + sum(self.reserved.values()) + need > self.budget:
                return False
            self.reserved[stem] = need
            return True

    def settle(self, stem: str, cost: float, chars: int) -> None:
        with self.lock:
            self.reserved.pop(stem, None)
            self.spent += cost
            if cost:
                self.chars_done += chars


def existing_outputs(run_dir: Path) -> Dict[str, dict]:
    out = {}
    for p in run_dir.glob("*.json"):
        try:
            out[p.stem] = json.loads(p.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass  # a file cut short is extracted again
    return out


def parts_of(record: dict, text_dir: Path):
    from extraction.two_step import CHRONOLOGY, NARRATIVE, DocumentPart

    parts = []
    for part, key in ((NARRATIVE, "narrative"), (CHRONOLOGY, "chronology")):
        name = record["files"].get(key)
        if name:
            path = text_dir / name
            parts.append(DocumentPart(part, path.stem, path.read_text(encoding="utf-8")))
    return parts


def source_of(record: dict, manifest: dict):
    from extraction.docgraph import MinisiteSource

    return MinisiteSource(
        doc_id=record["stem"], article_id=record["title"], title=record["title"],
        author=manifest.get("source"), url=record["url"], license=manifest.get("license"),
    )


Extractor = Callable[[dict], "object"]  # manifest record -> DocumentGraph


def run_batch(todo: List[dict], extract: Extractor, run_dir: Path, ledger: Ledger,
              workers: int = 1, log: Callable[[str], None] = print,
              cooldown: float = COOLDOWN) -> dict:
    """Extract `todo` with `extract`, writing one file per minisite. Returns counts."""
    run_dir.mkdir(parents=True, exist_ok=True)
    journal = run_dir / "batch.jsonl"
    jlock = threading.Lock()
    counts = {"written": 0, "failed": 0, "requeued": 0, "skipped_budget": 0}
    state = {"systemic": 0, "stop": None, "cooldown_until": 0.0}

    def note(entry: dict) -> None:
        entry["at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        with jlock:
            with journal.open("a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def one(record: dict) -> str:
        stem, chars = record["stem"], doc_chars(record)
        started = time.time()
        try:
            doc = extract(record)
        except Exception as exc:  # a bug or an unexpected endpoint answer: keep going
            ledger.settle(stem, 0.0, chars)
            with jlock:
                counts["failed"] += 1
                state["systemic"] += 1
            note({"stem": stem, "article_id": record["article_id"], "error": repr(exc)[:500]})
            log(f"  ! {stem}: {exc!r}"[:300])
            return "failed"
        data = doc.model_dump(mode="json")
        cost = doc_cost(data)
        ledger.settle(stem, cost, chars)
        entry = {"stem": stem, "article_id": record["article_id"], "chars": chars,
                 "cost": round(cost, 6), "statements": len(doc.statements),
                 "entities": len(doc.inventory), "failures": len(doc.run.failures),
                 "seconds": round(time.time() - started, 1)}
        # A call the endpoint did not serve (an outage, the balance) leaves a minisite with
        # holes that say nothing about the text: it is not written, so a later run
        # extracts it whole.
        unserved = [f for f in doc.run.failures if is_endpoint_failure(f)]
        busy = bool(unserved) and all((f.detail or "").startswith("RateLimitError")
                                      for f in unserved)
        if unserved or (not doc.statements and doc.run.failures):
            if not busy:
                with jlock:
                    counts["failed"] += 1
                    state["systemic"] += 1
            first = (unserved or doc.run.failures)[0]
            entry["error"] = f"{first.step}: {first.error}: {(first.detail or '')[:300]}"
            note(entry)
            log(f"  ! {stem}: nothing written ({entry['error'][:200]})")
            return "busy" if busy else "failed"
        # Written aside and renamed, so an interrupted batch never leaves half a file.
        tmp = run_dir / f"{stem}.json.part"
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, run_dir / f"{stem}.json")
        with jlock:
            state["systemic"] = 0
            counts["written"] += 1
        note(entry)
        log(f"  {stem}: {entry['statements']} statements, {entry['entities']} entities, "
            f"USD {cost:.4f}, {entry['seconds']} s  [run total USD {ledger.spent:.3f}]")
        return "written"

    queue = list(todo)
    tries: Counter = Counter()
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        running: Dict = {}   # future -> its record
        while queue or running:
            while (queue and len(running) < max(1, workers) and not state["stop"]
                   and time.time() >= state["cooldown_until"]):
                record = queue[0]
                if not ledger.reserve(record["stem"], doc_chars(record)):
                    if not running:
                        state["stop"] = "budget"
                    break
                queue.pop(0)
                running[pool.submit(one, record)] = record
            if not running:
                if state["stop"] or not queue:
                    break
                time.sleep(max(0.0, min(5.0, state["cooldown_until"] - time.time())))
                continue
            done, _ = wait(list(running), timeout=5, return_when=FIRST_COMPLETED)
            for future in done:
                record = running.pop(future)
                if future.result() != "busy":
                    continue
                tries[record["stem"]] += 1
                if tries[record["stem"]] <= RATE_LIMIT_RETRIES:
                    queue.append(record)
                    counts["requeued"] += 1
                else:
                    counts["failed"] += 1
                if time.time() >= state["cooldown_until"]:
                    log(f"The model is busy; no new minisite starts for {cooldown:g} s.")
                state["cooldown_until"] = time.time() + cooldown
            if state["systemic"] >= SYSTEMIC_STOP and not state["stop"]:
                state["stop"] = "systemic"
                log(f"Stopping: {SYSTEMIC_STOP} minisites in a row failed entirely; see "
                    f"{journal}.")
    counts["skipped_budget"] = len(queue) if state["stop"] == "budget" else 0
    counts["not_started"] = len(queue)
    counts["stop"] = state["stop"]
    return counts


def status(run_dir: Path, sites: List[dict]) -> None:
    done = existing_outputs(run_dir)
    by_stem = {s["stem"]: s for s in sites}
    spent = sum(doc_cost(d) for d in done.values())
    chars = sum(doc_chars(by_stem[s]) for s in done if s in by_stem)
    total = sum(doc_chars(s) for s in sites)
    rate = spent / chars if chars else DEFAULT_RATE
    print(f"{run_dir.name}: {len(done)} minisites extracted, {chars:,} characters, "
          f"USD {spent:.3f} ({rate * 1e6:.2f} per million characters)")
    rest = total - chars
    print(f"The rest of the corpus: {len(sites) - len(done)} minisites, {rest:,} characters, "
          f"about USD {rest * rate:.2f} at that rate")
    journal = run_dir / "batch.jsonl"
    if journal.exists():
        errors = [json.loads(l) for l in journal.read_text(encoding="utf-8").splitlines()
                  if '"error"' in l]
        if errors:
            print(f"{len(errors)} failed attempt(s) in batch.jsonl; last: "
                  f"{errors[-1]['stem']}: {errors[-1]['error'][:200]}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--run", required=True, help="run name: data/output/<run>/")
    parser.add_argument("--corpus", type=Path, default=CORPUS_DIR)
    parser.add_argument("--ids", type=int, nargs="*", help="only these article ids")
    parser.add_argument("--sample", type=int, default=0,
                        help="a random sample of this many minisites (with --seed)")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--limit", type=int, default=0, help="at most this many minisites")
    parser.add_argument("--around", type=int, nargs="*", metavar="ID",
                        help="grow a connected set from these minisites along the editors' "
                             "links, of --size minisites")
    parser.add_argument("--size", type=int, default=50, help="with --around")
    parser.add_argument("--max-chars", type=int, default=0,
                        help="leave out minisites longer than this (characters)")
    parser.add_argument("--budget", type=float, default=None,
                        help="USD this run may spend in all, counting what it already spent")
    parser.add_argument("--workers", type=int, default=4, help="minisites extracted at once")
    parser.add_argument("--model", default=None, help="otherwise EXTRACT_MODEL from .env")
    parser.add_argument("--range-chars", type=int, default=2000)
    parser.add_argument("--inventory-chars", type=int, default=8000)
    parser.add_argument("--retries", type=int, default=1)
    parser.add_argument("--dry-run", action="store_true", help="no calls: selection and cost")
    parser.add_argument("--status", action="store_true", help="what the run has done so far")
    parser.add_argument("--triples-from", default=None, metavar="RUN",
                        help="the triple method, from the inventories of this document-graph "
                             "run (data/output/RUN/)")
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(line_buffering=True)   # a log file shows each minisite as it ends

    manifest = load_manifest(args.corpus)
    sites = manifest["minisites"]
    run_dir = OUTPUT_DIR / args.run
    if args.status:
        status(run_dir, sites)
        return

    if args.around:
        links = json.loads((args.corpus / "links.json").read_text(encoding="utf-8"))
        args.ids = (args.ids or []) + [s["article_id"] for s in
                                       connected(sites, links, args.around, args.size)]
    chosen = select(sites, args.ids, args.sample, args.seed, args.limit, args.max_chars)
    paired_dir = OUTPUT_DIR / args.triples_from if args.triples_from else None
    if paired_dir is not None:
        if paired_dir == run_dir:
            sys.exit("--triples-from names the run being written.")
        held = {s["stem"] for s in chosen if (paired_dir / f"{s['stem']}.json").exists()}
        if len(held) < len(chosen):
            print(f"{len(chosen) - len(held)} selected minisite(s) are not in {paired_dir}: "
                  f"left out.")
        chosen = [s for s in chosen if s["stem"] in held]
    done = existing_outputs(run_dir)
    todo = [s for s in chosen if s["stem"] not in done]
    spent = sum(doc_cost(d) for d in done.values())
    chars = sum(doc_chars(s) for s in todo)
    print(f"{len(chosen)} minisites selected; {len(chosen) - len(todo)} already in {run_dir}; "
          f"{len(todo)} to extract, {chars:,} characters, projected USD "
          f"{chars * DEFAULT_RATE:.2f} at {DEFAULT_RATE * 1e6:.2f} per million "
          f"(spent so far USD {spent:.3f}).")
    if args.dry_run or not todo:
        return
    if args.budget is None:
        sys.exit("A paid run needs --budget (USD for the whole run, including what it has "
                 "already spent).")

    from env import load_env
    from extraction.models import endpoint_problem, request_params
    from extraction.tracing import build_client, flush, tracing_available
    from extraction.two_step import extract_document_graph

    load_env()
    model = args.model or os.environ.get("EXTRACT_MODEL")
    if not model:
        sys.exit("No model set. Pass --model, or set EXTRACT_MODEL in .env.")
    if endpoint_problem():
        sys.exit(endpoint_problem())
    client, traced = build_client()
    print(f"Model {model}; Langfuse tracing {'ON' if traced else 'OFF'} "
          f"({tracing_available()[1] if not traced else 'session ' + args.run}); "
          f"budget USD {args.budget:.2f}, {args.workers} worker(s).")
    text_dir = args.corpus / "text"
    params = request_params(model)

    def extract(record: dict):
        paired = None
        if paired_dir is not None:
            from extraction.reader import read_extraction
            paired = read_extraction(paired_dir / f"{record['stem']}.json")
        doc = extract_document_graph(
            parts_of(record, text_dir), source_of(record, manifest), client, model,
            range_chars=args.range_chars, inventory_chars=args.inventory_chars,
            retries=args.retries, traced=traced, session_id=args.run,
            triples=paired is not None, inventory_from=paired,
        )
        if paired is not None:
            doc.run.params["inventory_from"]["run"] = args.triples_from
        if params:
            doc.run.params["request_params"] = params
        return doc

    ledger = Ledger(budget=args.budget, spent=spent,
                    chars_done=sum(doc_chars(s) for s in chosen if s["stem"] in done))
    counts = run_batch(todo, extract, run_dir, ledger, workers=args.workers)
    flush(traced)
    print(f"\nWritten {counts['written']}, failed {counts['failed']}, not started "
          f"{counts['not_started']}" + (f" (stopped: {counts['stop']})" if counts["stop"] else "")
          + f". Run total USD {ledger.spent:.3f}.")


if __name__ == "__main__":
    main()
