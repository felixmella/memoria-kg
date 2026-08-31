"""Pydantic schema for Step 1: raw extraction.

Two layers of models:

1. The *LLM output* models (`SentenceExtraction`, `LLMTriple`, ...): exactly what the model
   returns for a single target sentence. The model never reports character offsets (LLMs are
   unreliable at counting characters); provenance is attached deterministically by us.

2. The *stored* models (`RawTriple`, `DocumentExtraction`): the final structured format that
   Step 2 (entity / predicate alignment + graph insertion) consumes. No canonical predicates,
   no entity IDs, no database — only faithful raw triples with reliable provenance, temporal
   info, and the deterministic extraction metadata (model + timestamp).
"""

from __future__ import annotations

from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, Field


class TemporalKind(str, Enum):
    DATE = "date"          # full or partial calendar date, e.g. 1833-09-11
    YEAR = "year"          # a single year, e.g. 1833
    CENTURY = "century"    # e.g. XIX
    PERIOD = "period"      # a range or named span, e.g. 1830/1850 (may be inferred)
    ATEMPORAL = "atemporal"  # relation with genuinely no temporal placement at all
    UNKNOWN = "unknown"    # situated in time but not anchorable from the text


class EntityType(str, Enum):
    PERSON = "PERSON"
    ORG = "ORG"
    PLACE = "PLACE"
    EVENT = "EVENT"
    WORK = "WORK"
    ROLE = "ROLE"
    OTHER = "OTHER"


class EntityMention(BaseModel):
    surface: str = Field(
        description=(
            "The MINIMAL mention of the entity exactly as it appears in the text: a name, "
            "or a short pronoun/phrase like 'él', 'Se', 'su gestión'. Never the whole "
            "clause, the verb, or other entities."
        )
    )
    canonical_guess: str = Field(
        description=(
            "The fullest, most precise form inferable from context: full personal name, "
            "complete place name, institution name with acronyms expanded. This is the "
            "extraction-time hint for later entity alignment."
        )
    )
    type: EntityType = Field(
        description="Entity category; use OTHER when none clearly fits."
    )


class TemporalInfo(BaseModel):
    value: Optional[str] = Field(
        description=(
            "Normalized temporal value: '1833', '1833-09-11', 'XIX', or a range '1900/1904'. "
            "Null only when kind is 'atemporal' or 'unknown'."
        )
    )
    kind: TemporalKind
    explicit: bool = Field(
        description=(
            "True if the time is stated in the TARGET sentence; false if it was inherited or "
            "inferred from the surrounding context."
        )
    )
    raw_mention: Optional[str] = Field(
        description="The textual time expression this came from, if any; otherwise null."
    )


class LLMTriple(BaseModel):
    """A single Subject-Predicate-Object assertion as returned by the model."""

    subject: EntityMention
    predicate_raw: str = Field(
        description=(
            "ONLY the relation (verb or relational phrase), as expressed in the text, "
            "WITHOUT subject or object tokens and WITHOUT normalizing to any canonical "
            "vocabulary. Keep it concise. When the relation is conveyed by a convention "
            "(birth/death in '(Place, year - Place, year)', appositions, 'Hijo de X') rather "
            "than an explicit verb, use a short infinitive predicate ('nacer en', 'morir en', "
            "'ser hijo de'); never copy punctuation/parentheses."
        )
    )
    object: Optional[EntityMention] = Field(
        description="The object entity, or null for INTRANSITIVE assertions that have no "
                    "object (e.g. 'X falleció', 'X nació', 'X renunció'). Never fabricate "
                    "one, repeat the subject, or use a date or an appositive title as the "
                    "object."
    )
    temporal: TemporalInfo
    confidence: float = Field(
        ge=0.0,
        le=1.0,
        description="0..1 confidence the assertion is correct and faithful to the text.",
    )
    notes: Optional[str] = Field(
        description=(
            "What was resolved from context (coreference, inherited/inferred date, expanded "
            "acronym), or null."
        )
    )


class SentenceExtraction(BaseModel):
    """The model's full answer for one target sentence."""

    is_assertion: bool = Field(
        description=(
            "True if the target sentence asserts at least one concrete, relational fact. "
            "Purely narrative, rhetorical, figurative or evaluative sentences are not."
        )
    )
    triples: List[LLMTriple]


# --------------------------------------------------------------------------------------
# Stored models (LLM output + deterministic provenance/metadata attached by us)
# --------------------------------------------------------------------------------------


class RawTriple(BaseModel):
    subject: EntityMention
    predicate_raw: str
    object: Optional[EntityMention] = None
    temporal: TemporalInfo
    confidence: float
    notes: Optional[str] = None

    # Provenance, computed in Python (not by the LLM):
    sentence_index: int
    char_start: int
    char_end: int
    sentence: str


class SourceMeta(BaseModel):
    doc_id: str
    title: Optional[str] = None
    author: Optional[str] = None
    url: Optional[str] = None
    license: Optional[str] = None
    n_chars: int


class DocumentExtraction(BaseModel):
    source: SourceMeta
    # Deterministic extraction metadata for the whole run (propagated to each Statement at
    # graph-load time in Step 2):
    extraction_model: str
    extracted_at: str  # ISO 8601 UTC
    triples: List[RawTriple]
