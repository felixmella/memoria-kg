"""CLI for Step 1 extraction.

Examples:
    # Inspect segmentation only (no API calls, no key needed):
    python run.py data/input/sample_synthetic.txt --segment-only

    # Full extraction -> JSON in data/output/:
    python run.py data/input/sample_synthetic.txt
    python run.py data/input/sample_synthetic.txt --model gpt-4.1
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from extraction.schema import SourceMeta
from extraction.segment import split_sentences

ROOT = Path(__file__).resolve().parent
DEFAULT_OUTPUT_DIR = ROOT / "data" / "output"
DEFAULT_MODEL = "gpt-4.1"


def load_env() -> None:
    """Load a local .env if present, without requiring python-dotenv."""
    env_path = ROOT / ".env"
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def cmd_segment_only(text: str) -> None:
    sentences = split_sentences(text)
    print(f"{len(sentences)} sentences\n")
    for s in sentences:
        print(f"[{s.index:>3}] ({s.start:>5}-{s.end:<5}) {s.text}")


def cmd_extract(args: argparse.Namespace, text: str, doc_id: str) -> None:
    load_env()
    if not os.environ.get("OPENAI_API_KEY"):
        sys.exit(
            "OPENAI_API_KEY is not set. Create a .env file (see .env.example) with:\n"
            "    OPENAI_API_KEY=sk-..."
        )

    model = args.model or os.environ.get("OPENAI_MODEL") or DEFAULT_MODEL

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

    # Imported lazily so --segment-only works without the openai package installed.
    from openai import OpenAI
    from extraction.extract import extract_document

    client = OpenAI()
    source = SourceMeta(
        doc_id=doc_id,
        title=args.title,
        author=args.author,
        url=args.url,
        license=args.license,
        n_chars=len(text),
    )

    totals = {"prompt": 0, "completion": 0, "total": 0, "cached": 0,
              "sentences": 0, "assertions": 0}

    def progress(sent, result, usage):
        totals["sentences"] += 1
        totals["assertions"] += int(result.is_assertion)
        if usage is not None:
            totals["prompt"] += getattr(usage, "prompt_tokens", 0) or 0
            totals["completion"] += getattr(usage, "completion_tokens", 0) or 0
            totals["total"] += getattr(usage, "total_tokens", 0) or 0
            details = getattr(usage, "prompt_tokens_details", None)
            if details is not None:
                totals["cached"] += getattr(details, "cached_tokens", 0) or 0
        mark = "+" if result.is_assertion else "."
        n = len(result.triples)
        print(f"  [{sent.index:>3}] {mark} {n} triple(s)  {sent.text[:70]}")

    ctx_note = f" [chronology mode, context from {args.chronology_context}]" if block_units else ""
    print(f"Extracting from {doc_id!r} with model {model}{ctx_note} ...")
    doc = extract_document(
        text=text,
        source=source,
        client=client,
        model=model,
        max_context_chars=args.max_context_chars,
        context_text=context_text,
        block_units=block_units,
        progress=progress,
    )

    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{doc_id}.json"
    out_path.write_text(
        json.dumps(doc.model_dump(), ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(
        f"\n{len(doc.triples)} triple(s) from {totals['assertions']}/{totals['sentences']}"
        f" asserting sentences -> {out_path}"
    )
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
                        help="Override model; otherwise OPENAI_MODEL from .env, else default")
    parser.add_argument("--max-context-chars", type=int, default=12000)
    parser.add_argument("--chronology-context", default=None, metavar="NARRATIVE.txt",
                        help="Chronology mode: treat the input as blank-line-separated "
                             "entries and use this file (the narrative biography) as context.")
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_DIR))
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
