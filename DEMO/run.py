"""CLI for Step 1 extraction.

Examples:
    # Inspect segmentation only (no API calls, no key needed):
    python run.py data/input/sample_synthetic.txt --segment-only

    # Full extraction -> JSON in data/output/:
    python run.py data/input/sample_synthetic.txt
    python run.py data/input/sample_synthetic.txt --model Qwen/Qwen3.6-35B-A3B

    # Document graph of a whole minisite: the narrative, plus its chronology when the file
    # "<narrative>_Chronology.txt" is next to it.
    python run.py "data/input/Carlos Ibáñez del Campo (1877-1960).txt" --method document-graph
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


def output_path(args: argparse.Namespace, doc_id: str) -> Path:
    """Where the run writes. Refuses, before any call is paid for, to replace a file that is
    already there: a saved extraction cannot be reproduced."""
    out_path = Path(args.output_dir) / f"{doc_id}.json"
    if out_path.exists() and not args.force:
        sys.exit(f"{out_path} already exists; nothing was run. Pass another --output-dir, or "
                 f"--force to overwrite it.")
    return out_path


def extraction_model(args: argparse.Namespace) -> str:
    load_env()
    # One source of truth: --model for a one-off, otherwise EXTRACT_MODEL from .env. No
    # hardcoded fallback -- a stale default silently running the wrong model is worse than
    # a clear failure, and the model is recorded on every run for comparison.
    model = args.model or os.environ.get("EXTRACT_MODEL")
    if not model:
        sys.exit(
            "No model set. Pass --model, or set EXTRACT_MODEL in .env (see .env.example)."
        )
    return model


def model_client(args: argparse.Namespace):
    """`(client, traced)` for the model endpoint, or exit saying why no call can be made."""
    from extraction.models import endpoint_problem
    from extraction.tracing import build_client, tracing_available

    if endpoint_problem():
        sys.exit(endpoint_problem())
    client, traced = build_client()
    if traced:
        print(f"Langfuse tracing: ON (session {args.session or '-'})")
    else:
        _, why = tracing_available()
        print(f"Langfuse tracing: OFF ({why})")
    return client, traced


def minisite_parts(args: argparse.Namespace, in_path: Path, text: str, doc_id: str) -> list:
    """The texts of the minisite whose narrative is `in_path`: the narrative, and its
    chronology when there is one."""
    from extraction.two_step import CHRONOLOGY, NARRATIVE, DocumentPart

    if doc_id.endswith("_Chronology"):
        sys.exit(f"{doc_id} is a chronology. document-graph extracts a whole minisite: pass "
                 f"its narrative, and the chronology next to it is read too.")
    chronology = Path(args.chronology) if args.chronology \
        else in_path.with_name(f"{doc_id}_Chronology.txt")
    if args.chronology and not chronology.exists():
        sys.exit(f"Chronology file not found: {chronology}")
    parts = [DocumentPart(NARRATIVE, doc_id, text)]
    if chronology.exists() and not args.no_chronology:
        parts.append(DocumentPart(CHRONOLOGY, chronology.stem,
                                  chronology.read_text(encoding="utf-8")))
    return parts


def print_graph_summary(doc, out_path: Path) -> None:
    from collections import Counter

    cov = doc.coverage
    with_statements = len({s.provenance.unit_index for s in doc.statements})
    late = sum(1 for e in doc.inventory if e.origin != "inventory")
    print(f"\n{len(doc.inventory)} entit(ies) ({late} declared in step 2), "
          f"{len(doc.statements)} statement(s) from {with_statements}/{cov.n_units} unit(s); "
          f"{cov.answered} unit(s) answered -> {out_path}")
    if cov.unit_missing or cov.unit_duplicated or cov.unit_out_of_range or cov.flag_mismatch:
        print(f"Coverage: missing {cov.unit_missing}, duplicated {cov.unit_duplicated}, "
              f"out of range {cov.unit_out_of_range}, flag mismatch {cov.flag_mismatch}")
    if doc.run.failures:
        print(f"FAILURES: {len(doc.run.failures)} (recorded in run.failures):")
        for f in doc.run.failures:
            print(f"  {f.step} units {f.units}: {f.error}  {(f.detail or '')[:90]!r}")
    for label, items in (("Inventory", doc.inventory), ("Statement", doc.statements)):
        kinds = Counter(a.split(":")[0] for item in items for a in item.anomalies)
        if kinds:
            flagged = sum(1 for item in items if item.anomalies)
            print(f"{label} anomalies: {sum(kinds.values())} across {flagged} of {len(items)}")
            for k, n in kinds.most_common():
                print(f"  {n:>3}  {k}")
    if doc.run.trace_id:
        print(f"Langfuse trace: {doc.run.trace_id}")
    totals: Counter = Counter()
    for c in doc.run.calls:
        for step in (c.step, "total"):
            totals[step, "calls"] += 1
            totals[step, "prompt"] += c.prompt_tokens
            totals[step, "cached"] += c.cached_tokens
            totals[step, "completion"] += c.completion_tokens
            totals[step, "cost"] += c.cost or 0
    print(f"Tokens (model {doc.run.model}):")
    for step in [*dict.fromkeys(c.step for c in doc.run.calls), "total"]:
        cost = f"  USD {totals[step, 'cost']:.4f}" if totals[step, "cost"] else ""
        print(f"  {step:<10} calls={totals[step, 'calls']:<3} prompt={totals[step, 'prompt']}"
              f"  cached={totals[step, 'cached']}  completion={totals[step, 'completion']}{cost}")


def cmd_document_graph(args: argparse.Namespace, in_path: Path, text: str, doc_id: str) -> None:
    """The document-graph extraction of one minisite: narrative and chronology together."""
    parts = minisite_parts(args, in_path, text, doc_id)
    out_path = output_path(args, doc_id)
    model = extraction_model(args)

    from extraction.docgraph import MinisiteSource
    from extraction.models import request_params
    from extraction.two_step import extract_document_graph

    client, traced = model_client(args)
    title = args.title or doc_id
    published = published_source(title)
    source = MinisiteSource(
        doc_id=doc_id, article_id=args.article_id or title, title=title,
        author=args.author or published.get("author"),
        url=args.url or published.get("url"),
        license=args.license or published.get("license"),
    )

    def progress(call):
        where = f"units {call.units[0]}-{call.units[-1]}" if call.units else "document"
        tokens = (f"in {call.prompt_tokens} (cached {call.cached_tokens}) "
                  f"out {call.completion_tokens}")
        if call.error:
            print(f"  {call.step:<10} {where:<14} ! call failed: {call.error}  [{tokens}]")
        else:
            print(f"  {call.step:<10} {where:<14} {call.entities} entit(ies), "
                  f"{call.statements} statement(s)  [{tokens}]")

    print(f"Extracting {doc_id!r} ({' + '.join(p.part for p in parts)}) with model {model} "
          f"[method document-graph] ...")
    doc = extract_document_graph(
        parts, source, client, model, range_chars=args.range_chars,
        inventory_chars=args.inventory_chars, gleanings=args.gleanings,
        retries=args.retries, progress=progress, traced=traced, session_id=args.session,
    )
    params = request_params(model)
    if params:
        doc.run.params["request_params"] = params

    failures = doc.run.failures
    if failures and not doc.statements:
        # Typically a systemic problem (key, quota, model name, a rejected schema).
        first = failures[0]
        sys.exit(f"\nNo statements, and {len(failures)} failure(s); nothing written.\n"
                 f"  first failure: {first.step}: {first.error}: {(first.detail or '')[:300]}")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(doc.model_dump(mode="json"), ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print_graph_summary(doc, out_path)


def cmd_extract(args: argparse.Namespace, text: str, doc_id: str) -> None:
    # Memoria Chilena tabs: the chronology file carries the suffix, the narrative does not.
    part = args.part or ("cronologia" if doc_id.endswith("_Chronology") else "presentacion")
    if part == "cronologia" and not args.chronology_context:
        # Checked before any call is paid for: without it the entries are split into
        # sentences, so a date can land in a different unit from the event it dates.
        sys.exit(f"{doc_id} is a chronology, but no --chronology-context was given. Pass its "
                 f"narrative (--chronology-context <narrative>.txt), or --part presentacion "
                 f"to extract it as narrative text on purpose.")
    out_path = output_path(args, doc_id)
    model = extraction_model(args)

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
    from extraction.models import request_params
    from extraction.sequential import extract_document_sequential
    from extraction.whole import extract_document_whole

    client, traced = model_client(args)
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

    out_path.parent.mkdir(parents=True, exist_ok=True)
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
                        choices=["unit-context", "sequential-state", "whole-article",
                                 "document-graph"],
                        help="unit-context: one call per unit with the document as context "
                             "(O(n^2) input, needs the document to fit). sequential-state: "
                             "one call per chunk carrying bounded state (O(n), no whole-text "
                             "step). whole-article: the entire article in a single call. "
                             "document-graph: the whole minisite (narrative and chronology) "
                             "as an entity inventory plus statements with roles; it writes "
                             "schema version 3, the other three write triples (version 2).")
    parser.add_argument("--gleanings", type=int, default=0, metavar="N",
                        help="whole-article and document-graph: N extra passes asking only "
                             "for what the previous pass missed. Counters the recall loss of "
                             "putting a lot of text in one call; costs one more pass of input "
                             "each.")
    parser.add_argument("--range-chars", type=int, default=2000,
                        help="document-graph only: source characters of units per "
                             "statements call")
    parser.add_argument("--inventory-chars", type=int, default=8000,
                        help="document-graph only: source characters of units per inventory "
                             "call; a longer minisite is inventoried in several calls")
    parser.add_argument("--retries", type=int, default=1, metavar="N",
                        help="document-graph only: rounds asking again for the units left "
                             "without an answer")
    parser.add_argument("--chronology", default=None, metavar="CHRONOLOGY.txt",
                        help="document-graph only: the minisite's chronology; otherwise "
                             "<input>_Chronology.txt when it exists")
    parser.add_argument("--no-chronology", action="store_true",
                        help="document-graph only: extract the narrative alone")
    parser.add_argument("--force", action="store_true",
                        help="Overwrite the output file if it exists; without it the run "
                             "refuses to start")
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
    elif args.method == "document-graph":
        cmd_document_graph(args, in_path, text, doc_id)
    else:
        cmd_extract(args, text, doc_id)


if __name__ == "__main__":
    main()
