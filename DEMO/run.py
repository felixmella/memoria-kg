"""CLI for Step 1 extraction.

Examples:
    # Inspect segmentation only (no API calls, no key needed):
    python run.py data/input/sample_synthetic.txt --segment-only

    # Full extraction -> JSON in data/output/:
    python run.py data/input/sample_synthetic.txt
    python run.py data/input/sample_synthetic.txt --model Qwen/Qwen3.6-35B-A3B
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

from env import load_env
from extraction.schema import SourceMeta
from extraction.sources import published_source
from extraction.segment import split_sentences

ROOT = Path(__file__).resolve().parent
DEFAULT_OUTPUT_DIR = ROOT / "data" / "output"

# Input files are named for the Memoria Chilena article they hold, verbatim -- "Pedro Aguirre
# Cerda (1879-1941).txt", "Ferrocarril Caldera-Copiapó.txt" -- with the chronology tab of the
# same minisite carrying a suffix. The stem is therefore the article title, which is also the
# topic every extraction method wants: it names what the article is about, so an elided subject
# resolves without having to be discovered first.
PART_SUFFIXES = ("_Chronology", "_Memoria_Chilena")


def title_from_stem(stem: str) -> str:
    """The article title (and topic) a filename encodes."""
    for suffix in PART_SUFFIXES:
        if stem.lower().endswith(suffix.lower()):
            return stem[: -len(suffix)]
    return stem


def cmd_segment_only(text: str) -> None:
    sentences = split_sentences(text)
    print(f"{len(sentences)} sentences\n")
    for s in sentences:
        print(f"[{s.index:>3}] ({s.start:>5}-{s.end:<5}) {s.text}")


def cmd_extract(args: argparse.Namespace, text: str, doc_id: str) -> None:
    # Memoria Chilena tabs: the chronology file carries the suffix, the narrative does not.
    part = args.part or ("cronologia" if doc_id.endswith("_Chronology") else "presentacion")
    if part == "cronologia" and not args.chronology_context:
        # Checked before any call is paid for: without it the entries are split into
        # sentences, so a date can land in a different unit from the event it dates.
        sys.exit(f"{doc_id} is a chronology, but no --chronology-context was given. Pass its "
                 f"narrative (--chronology-context <narrative>.txt), or --part presentacion "
                 f"to extract it as narrative text on purpose.")

    load_env()
    # One source of truth: --model for a one-off, otherwise EXTRACT_MODEL from .env. No
    # hardcoded fallback -- a stale default silently running the wrong model is worse than
    # a clear failure, and the model is recorded on every run for comparison.
    model = args.model or os.environ.get("EXTRACT_MODEL")
    if not model:
        sys.exit(
            "No model set. Pass --model, or set EXTRACT_MODEL in .env (see .env.example)."
        )

    # Chronology mode: process the input as blank-line-separated blocks (each entry keeps
    # its date with its event) and send the given narrative file as context for every block.
    context_text = None
    block_units = False
    if args.chronology_context:
        ctx_path = Path(args.chronology_context)
        if not ctx_path.exists():
            sys.exit(f"Chronology context file not found: {ctx_path}")
        context_text = ctx_path.read_text(encoding="utf-8")
        block_units = True

    # Imported lazily so --segment-only works without the model client installed.
    from extraction.extract import extract_document
    from extraction.models import endpoint_problem, request_params
    from extraction.sequential import extract_document_sequential
    from extraction.tracing import build_client, tracing_available

    from extraction.whole import extract_document_whole

    if endpoint_problem():
        sys.exit(endpoint_problem())
    client, traced = build_client()
    if traced:
        print(f"Langfuse tracing: ON (session {args.session or '-'})")
    else:
        _, why = tracing_available()
        print(f"Langfuse tracing: OFF ({why})")
    # The title doubles as the topic handed to the model; both default to what the filename
    # says rather than being left null as they were before.
    title = args.title or title_from_stem(doc_id)
    published = published_source(title)  # URL and attribution, data/input/sources.json
    source = SourceMeta(
        doc_id=doc_id,
        article_id=args.article_id or title,
        part=part,
        title=title,
        author=args.author or published.get("author"),
        url=args.url or published.get("url"),
        license=args.license or published.get("license"),
        n_chars=len(text),
        text_sha1=hashlib.sha1(text.encode("utf-8")).hexdigest(),
    )

    totals = {"prompt": 0, "completion": 0, "total": 0, "cached": 0,
              "sentences": 0, "assertions": 0}

    def count_usage(usage):
        if usage is None:
            return
        totals["prompt"] += getattr(usage, "prompt_tokens", 0) or 0
        totals["completion"] += getattr(usage, "completion_tokens", 0) or 0
        totals["total"] += getattr(usage, "total_tokens", 0) or 0
        details = getattr(usage, "prompt_tokens_details", None)
        if details is not None:
            totals["cached"] += getattr(details, "cached_tokens", 0) or 0

    # Each method calls back once per model call; `result` is None when the call failed.
    def progress(sent, result, usage):
        totals["sentences"] += 1
        count_usage(usage)
        if result is None:
            print(f"  [{sent.index:>3}] ! call failed  {sent.text[:70]}")
            return
        totals["assertions"] += int(result.is_assertion)
        mark = "+" if result.is_assertion else "."
        n = len(result.triples)
        print(f"  [{sent.index:>3}] {mark} {n} triple(s)  {sent.text[:70]}")

    def progress_pass(units_, result, usage):
        totals["sentences"] = len(units_)
        count_usage(usage)
        if result is None:
            print("  pass: ! call failed")
            return
        n_assert = sum(1 for u in result.units if u.is_assertion)
        totals["assertions"] = max(totals["assertions"], n_assert)
        n = sum(len(u.triples) for u in result.units)
        print(f"  pass: answered {len(result.units)}/{len(units_)} unit(s), "
              f"{n_assert} asserting, {n} triple(s)")

    def progress_chunk(chunk, result, usage):
        totals["sentences"] += len(chunk)
        count_usage(usage)
        if result is None:
            print(f"  [{chunk[0].index:>3}-{chunk[-1].index:<3}] ! call failed  "
                  f"{chunk[0].text[:52]}")
            return
        n_assert = sum(1 for u in result.units if u.is_assertion)
        totals["assertions"] += n_assert
        n = sum(len(u.triples) for u in result.units)
        print(f"  [{chunk[0].index:>3}-{chunk[-1].index:<3}] {n_assert}/{len(chunk)} "
              f"asserting, {n} triple(s)  {chunk[0].text[:52]}")

    ctx_note = f" [chronology mode, context from {args.chronology_context}]" if block_units else ""
    print(f"Extracting from {doc_id!r} with model {model} "
          f"[method {args.method}]{ctx_note} ...")

    if args.method == "whole-article":
        if context_text is not None:
            sys.exit("--chronology-context is a unit-context option; whole-article already "
                     "sends the entire text in one call.")
        doc = extract_document_whole(
            text=text,
            source=source,
            client=client,
            model=model,
            gleanings=args.gleanings,
            block_units=block_units,
            progress=progress_pass,
            traced=traced,
            session_id=args.session,
        )
    elif args.method == "sequential-state":
        if context_text is not None:
            sys.exit("--chronology-context is a unit-context option; sequential-state "
                     "carries its own state instead of a sibling document.")
        doc = extract_document_sequential(
            text=text,
            source=source,
            client=client,
            model=model,
            chunk_chars=args.chunk_chars,
            max_state_entities=args.max_state_entities,
            block_units=block_units,
            progress=progress_chunk,
            traced=traced,
            session_id=args.session,
        )
    else:
        doc = extract_document(
            text=text,
            source=source,
            client=client,
            model=model,
            max_context_chars=args.max_context_chars,
            context_text=context_text,
            context_doc_id=Path(args.chronology_context).stem if args.chronology_context else None,
            block_units=block_units,
            progress=progress,
            traced=traced,
            session_id=args.session,
        )

    # Per-model request parameters (models.json) change what the model returns, so a run
    # records them next to the model name.
    params = request_params(model)
    if params:
        doc.run.params["request_params"] = params

    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{doc_id}.json"
    failures = doc.run.failures
    if failures and not doc.triples:
        # Typically a systemic problem (key, quota, model name). Writing would replace an
        # earlier good extraction of this document with an empty one.
        first = failures[0]
        sys.exit(f"\nNo triples, and {len(failures)} call(s) failed; nothing written, "
                 f"{out_path} left as it was.\n  first failure: {first.error}: "
                 f"{(first.detail or '')[:300]}")
    out_path.write_text(
        json.dumps(doc.model_dump(), ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(
        f"\n{len(doc.triples)} triple(s) from {totals['assertions']}/{totals['sentences']}"
        f" asserting unit(s) -> {out_path}"
    )
    if failures:
        print(f"FAILED calls: {len(failures)}; their units have no triples "
              f"(recorded in run.failures):")
        for f in failures:
            print(f"  units {f.units}: {f.error}  {(f.detail or '')[:90]!r}")
    if doc.anomaly_count:
        from collections import Counter
        kinds = Counter(a.split(";")[0].split(":")[0]
                        for t in doc.triples for a in t.anomalies)
        flagged = sum(1 for t in doc.triples if t.anomalies)
        print(f"Contract anomalies: {doc.anomaly_count} across {flagged} triple(s)")
        for k, n in kinds.most_common():
            print(f"  {n:>3}  {k}")
    if doc.run.trace_id:
        print(f"Langfuse trace: {doc.run.trace_id}")
    cached = totals["cached"]
    prompt = totals["prompt"]
    pct = f" ({100 * cached // prompt}% of prompt)" if prompt else ""
    print(
        f"Tokens: prompt={prompt}  cached={cached}{pct}  completion={totals['completion']}"
        f"  total={totals['total']}  (model {model})"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Step 1 historical-text triple extraction")
    parser.add_argument("input", help="Path to a .txt historical source")
    parser.add_argument("--segment-only", action="store_true",
                        help="Print sentence segmentation and exit (no API calls)")
    parser.add_argument("--model", default=None,
                        help="Override the model for this run; otherwise EXTRACT_MODEL from .env")
    parser.add_argument("--method", default="unit-context",
                        choices=["unit-context", "sequential-state", "whole-article"],
                        help="unit-context: one call per unit with the document as context "
                             "(O(n^2) input, needs the document to fit). sequential-state: "
                             "one call per chunk carrying bounded state (O(n), no whole-text "
                             "step). whole-article: the entire article in a single call.")
    parser.add_argument("--gleanings", type=int, default=0, metavar="N",
                        help="whole-article only: N extra passes asking only for what the "
                             "previous pass missed. Counters the recall loss of putting a lot "
                             "of text in one call; costs one more pass of input each.")
    parser.add_argument("--max-context-chars", type=int, default=12000,
                        help="unit-context only")
    parser.add_argument("--chunk-chars", type=int, default=2000,
                        help="sequential-state only: characters of units per call")
    parser.add_argument("--max-state-entities", type=int, default=40,
                        help="sequential-state only: cap on the carried entity registry")
    parser.add_argument("--chronology-context", default=None, metavar="NARRATIVE.txt",
                        help="Chronology mode: treat the input as blank-line-separated "
                             "entries and use this file (the narrative biography) as context.")
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_DIR))
    parser.add_argument("--session", default=None, metavar="ID",
                        help="Langfuse session grouping several runs into one experiment, "
                             "so different methods over the same article stay comparable.")
    parser.add_argument("--article-id", default=None,
                        help="Minisite this document belongs to (narrative and chronology "
                             "share one); otherwise the article title in the filename.")
    parser.add_argument("--part", default=None, metavar="presentacion|cronologia",
                        help="Which tab of the minisite; otherwise cronologia for a "
                             "_Chronology file and presentacion for the rest.")
    parser.add_argument("--title", default=None)
    parser.add_argument("--author", default=None)
    parser.add_argument("--url", default=None)
    parser.add_argument("--license", default=None)
    args = parser.parse_args()

    in_path = Path(args.input)
    if not in_path.exists():
        sys.exit(f"Input file not found: {in_path}")
    text = in_path.read_text(encoding="utf-8")
    doc_id = in_path.stem

    if args.segment_only:
        cmd_segment_only(text)
    else:
        cmd_extract(args, text, doc_id)


if __name__ == "__main__":
    main()
