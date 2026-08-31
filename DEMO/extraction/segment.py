"""Sentence segmentation with exact character offsets.

Provenance is computed here, not by the LLM: we split the source text into sentences
and keep each sentence's `(start, end)` offsets into the *original* string. The LLM only
sees numbered sentences and never has to count characters.

This is a pragmatic, dependency-free splitter tuned for well-formed Spanish prose. It is
deliberately swappable: if segmentation quality ever matters, drop in spaCy
(`es_core_news_*`) behind the same `split_sentences` signature.
"""

from __future__ import annotations

import re
from typing import List, NamedTuple

_TERMINATORS = ".!?"
_CLOSERS = "\"'”’)]»"

# Tokens that end in a period but do not end a sentence.
_ABBREV = {
    "sr", "sra", "srta", "dr", "dra", "prof", "gral", "cnel", "tte", "cap", "sgto",
    "av", "avda", "fr", "fray", "sto", "sta", "san", "núm", "nro", "no", "vol", "ed",
    "etc", "ej", "ca", "pp", "p", "vs", "ss", "a.c", "d.c", "ee.uu", "ud", "uds",
}


class Sentence(NamedTuple):
    index: int
    text: str
    start: int
    end: int


def _last_token(text: str, end: int) -> str:
    """The alphanumeric/dotted token ending just before index `end`."""
    i = end
    while i > 0 and (text[i - 1].isalnum() or text[i - 1] in ".&"):
        i -= 1
    return text[i:end]


def _trim(text: str, s: int, e: int) -> tuple[int, int]:
    while s < e and text[s].isspace():
        s += 1
    while e > s and text[e - 1].isspace():
        e -= 1
    return s, e


def split_sentences(text: str) -> List[Sentence]:
    spans: List[Sentence] = []
    n = len(text)
    seg_start = 0
    i = 0

    def emit(end_exclusive: int) -> None:
        s, e = _trim(text, seg_start, end_exclusive)
        if e > s:
            spans.append(Sentence(len(spans), text[s:e], s, e))

    while i < n:
        if text[i] in _TERMINATORS:
            # Consume runs of terminators and trailing closing quotes/brackets.
            j = i + 1
            while j < n and (text[j] in _TERMINATORS or text[j] in _CLOSERS):
                j += 1
            # Skip spaces/tabs to find what follows.
            k = j
            while k < n and text[k] in " \t":
                k += 1

            boundary = False
            if k >= n or text[k] in "\r\n":
                boundary = True
            elif text[k].isupper() or text[k] in "¿¡\"“«(":
                tok = _last_token(text, i).lower().rstrip(".")
                # Not a boundary after a known abbreviation or a single-letter initial.
                if tok not in _ABBREV and len(tok) != 1:
                    boundary = True

            if boundary:
                emit(j)
                seg_start = k
                i = k
                continue
        i += 1

    emit(n)
    return spans


def split_blocks(text: str) -> List[Sentence]:
    """Split into blank-line-separated blocks, preserving offsets.

    Used for chronology mode, where each entry (year + date + event) is one block and must
    stay together so the date stays glued to its statement.
    """
    blocks: List[Sentence] = []
    pos = 0
    for m in re.finditer(r"\n[ \t]*\n[ \t\n]*", text):
        s, e = _trim(text, pos, m.start())
        if e > s:
            blocks.append(Sentence(len(blocks), text[s:e], s, e))
        pos = m.end()
    s, e = _trim(text, pos, len(text))
    if e > s:
        blocks.append(Sentence(len(blocks), text[s:e], s, e))
    return blocks


def build_context(text: str, start: int, end: int, max_chars: int) -> str:
    """Context window the LLM sees for a target sentence.

    Short documents (Memoria Chilena biographies, etc.) are passed whole. For longer
    sources we window around the target sentence so implicit time/entities can still be
    resolved without blowing up the prompt.
    """
    if len(text) <= max_chars:
        return text
    half = max_chars // 2
    s = max(0, start - half)
    e = min(len(text), end + half)
    return text[s:e]
