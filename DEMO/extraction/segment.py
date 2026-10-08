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

# Tokens that end in a period but do not end a sentence. Not "no" (número) or "san": both are
# also ordinary words that end sentences ("dijo que no."), and "No. 5" never splits anyway,
# since a boundary needs a capital after the period.
_ABBREV = {
    "sr", "sra", "srta", "dr", "dra", "prof", "gral", "cnel", "tte", "cap", "sgto",
    "av", "avda", "fr", "fray", "sto", "sta", "núm", "nro", "vol", "ed",
    "etc", "ej", "ca", "pp", "p", "vs", "ss", "a.c", "d.c", "ee.uu", "ud", "uds",
    # Company forms: in this corpus these are almost always mid-sentence ("Compañía de
    # Aceros del Pacífico S.A. (CAP)"), and splitting there cuts a clause in half.
    "s.a", "ltda", "cía", "cia", "aa.vv", "ibíd", "ibid", "op", "cit",
}

# A blank line ends a unit even without terminal punctuation.
_BLANK_LINE = re.compile(r"\n[ \t]*\n[ \t\n]*")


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

    depth = 0  # open parentheses
    while i < n:
        ch = text[i]

        # Paragraph break. Headers ("Presentación"), epigraphs and chronology entries often
        # carry no terminal punctuation; without this they glue onto the paragraph that
        # follows, sending the model one unit that spans unrelated material.
        if ch == "\n":
            m = _BLANK_LINE.match(text, i)
            if m:
                emit(i)
                seg_start = m.end()
                i = m.end()
                depth = 0
                continue

        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)

        # Never split inside parentheses: Memoria Chilena embeds bibliographic citations
        # inline, and each internal period would otherwise shatter one citation into
        # several separate "sentences", each costing a full call.
        if ch in _TERMINATORS and depth == 0:
            # A period directly between two letters is internal to an abbreviation
            # (EE.UU., S.A.). No dictionary entry can catch it: at that period the token
            # seen so far is only "EE".
            if ch == "." and 0 < i < n - 1 and text[i - 1].isalpha() and text[i + 1].isalpha():
                i += 1
                continue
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


def build_context(text: str, start: int, end: int, max_chars: int) -> tuple[str, int, int]:
    """Context window for a target unit, as `(context, ctx_start, ctx_end)`.

    Short documents (Memoria Chilena articles, etc.) are passed whole, so every unit in the
    document sees a byte-identical context.

    Longer documents are cut on a FIXED GRID rather than by a window centred on the target.
    A centred window slides with each unit, so the prompt prefix differs on every call and
    provider-side prompt caching never hits -- which made the context roughly ten times more
    expensive per token exactly when the document was large enough to need windowing. On a
    fixed grid, all units inside one segment share the same context string and the prefix
    stays cacheable. Only a unit straddling a segment edge widens its own context, so those
    few pay full price.
    """
    n = len(text)
    if n <= max_chars:
        return text, 0, n
    segments = -(-n // max_chars)          # ceil
    size = -(-n // segments)
    idx = min(start // size, segments - 1)
    s_start, s_end = idx * size, min(n, (idx + 1) * size)
    s_start, s_end = min(s_start, start), max(s_end, end)
    return text[s_start:s_end], s_start, s_end
