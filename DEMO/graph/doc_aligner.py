"""Alignment for document graphs (schema version 3).

The same flow as `aligner.py` -- exact lookup, nearest candidates, a floor, a judge, commit --
with what the document graph changes:

*Entities are resolved once per inventory entry*, not once per mention. Identity inside a
document was decided by the extraction, so an entry is never compared with an entity another
entry of its own document created. The judge sees the entry as the inventory declares it
(name, type, forms, description) and the statements it takes part in.

*Deterministic vetoes run before the judge.* The wrong merges of build-02 were mostly an
entity merged with something about it ("gobierno de X" into X) or with a sibling that differs
in one token (two elections, two years). `veto` removes such candidates from what the judge
is shown; when none is left the entry becomes a new entity with route `veto:<rule>`.

*Predicates are compared in their normalized form* (infinitive, active voice), so forms that
differed in voice, tense or final preposition already coincide on the exact route. A canonical
predicate is matched through the embeddings of its members, never of its label: re-embedding
a label that had been broadened to cover its members made clusters attract ever more distant
members in build-02. The judge sees each predicate's signature, the roles it appears with and
the types of their arguments.

*The judges answer with a candidate number.* Asked to copy a hexadecimal key, the judge model
sometimes never stopped writing it.
"""

from __future__ import annotations

import re
from typing import Iterable, List, Literal, NamedTuple, Optional, TypedDict

import numpy as np
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field

from extraction.schema import _contains, _flat
from extraction.tracing import call_kwargs, observation

from .aligner import (
    EntityAligner,
    JudgeLookahead,
    PredicateAligner,
    Resolution,
    _ask,
    _failed_judgment,
    _key,
    _norm_key,
    _now,
    _render_example,
    _summary,
)

# Recorded on every load, so decisions made under different judge prompts are not confused.
ALIGN_PROMPT_VERSION = "v4"

# --------------------------------------------------------------------------------------
# Vetoes
# --------------------------------------------------------------------------------------

_NUMBER = re.compile(r"\d[\d.]*\d|\d")
# A person is never an event, an organization, a place, an office or a work. Other pairs go to
# the judge: ORG, EVENT and PLACE are confused legitimately ("Congreso Termal", "Ciudad del
# Niño"), and OTHER says nothing.
_NOT_A_PERSON = frozenset({"EVENT", "ORG", "PLACE", "ROLE", "WORK"})
# What can stand between a head and the entity it is about: "gobierno DE X", "junta presidida
# POR X". Articles after it are skipped.
_LINKS = frozenset("de del por a al en para con contra sobre entre tras desde hacia".split())
_ARTICLES = frozenset("el la los las".split())


def _numbers(name: str) -> set:
    return {m.group().replace(".", "") for m in _NUMBER.finditer(name)}


def veto(name: str, etype: str, candidate_name: str, candidate_type: str) -> Optional[str]:
    """The rule that says the two cannot be the same entity, or None when the judge decides.

    - `number`: both names carry numbers and neither set contains the other (1938 against
      1946; "Ley 7.368" against "Ley 7368" is the same number).
    - `type`: one is a person and the other an event, organization, place, office or work.
    - `complement`: one name contains the other after a preposition, so it is about it and
      not it ("gobierno de Juan Antonio Ríos" against "Juan Antonio Ríos"). A name that only
      extends the other ("Partido Radical de Chile", "Pocuro, cerca de Los Andes") is not.
    """
    a, b = _numbers(name), _numbers(candidate_name)
    if a and b and not (a <= b or b <= a):
        return "number"
    if {etype, candidate_type} & {"PERSON"} and {etype, candidate_type} & _NOT_A_PERSON:
        return "type"
    short, long = sorted((_flat(name), _flat(candidate_name)), key=len)
    if short and short != long and _contains(short, long):
        before = long[: re.search(rf"(?<!\w){re.escape(short)}(?!\w)", long).start()].split()
        while before and before[-1] in _ARTICLES:
            before.pop()
        if before and before[-1] in _LINKS:
            return "complement"
    return None


# --------------------------------------------------------------------------------------
# Entities
# --------------------------------------------------------------------------------------


class EntryJudgment(BaseModel):
    reason: str = Field(description="The specific evidence, in one sentence.")
    candidate: Optional[int] = Field(
        description="Number of the candidate that is the same real-world entity, or null.")


class EntryState(TypedDict, total=False):
    name: str
    etype: str
    vec: list
    forms: list
    known_as: str
    description: str
    time: str
    statements: list
    document: str
    exclude: frozenset
    candidates: list
    vetoed: list
    decision: dict
    entity_key: str


class EntryResolution(NamedTuple):
    """Where an inventory entry landed and how. `score` and `candidate` are the similarity
    and name of the entity it was merged into, or of the nearest one it was kept apart from;
    `via` is how that candidate was found (`embedding`, `name`, `known_as`, `fuller`,
    `tokens`)."""

    key: str
    route: str
    score: Optional[float]
    candidate: Optional[str]
    reason: Optional[str]
    via: Optional[str] = None


ENTRY_JUDGE_SYSTEM = """\
Decides si una ENTRADA del inventario de entidades de un documento es la MISMA entidad del
mundo real que alguno de los CANDIDATOS de un grafo de conocimiento histórico.

Es la misma entidad cuando un nombre es variante del otro: una forma más o menos completa,
una sigla, otra grafía, un seudónimo o un apodo ("CORFO" = "Corporación de Fomento de la
Producción"; "Valparaíso" = "Valparaíso, Chile"; el seudónimo de un escritor y su nombre civil
son la misma persona).

Un nombre idéntico es un indicio a favor, no una prueba: muchos nombres se repiten (dos
periódicos homónimos de distintas décadas, dos juntas de gobierno, un poema y la película que
lleva su título). Compara las descripciones, las fechas y las afirmaciones. Si muestran cosas
distintas (otra fecha de fundación, otro autor, otra época, otro lugar), no es la misma; si
comparten el nombre y nada las distingue, sí lo es.

NO es la misma entidad, aunque los nombres se parezcan:
- un aspecto, un atributo, un período o una actividad de X frente a X ("gobierno de X",
  "carrera de X", "figura de X");
- un miembro, una parte o un subgrupo de X frente a X;
- un evento en que X participó o que X encabezó frente a X;
- el documento, el proyecto o la ley que creó X frente a X;
- la misma clase de cosa en otro año o lugar: dos elecciones, dos terremotos, dos medallas,
  dos juntas de gobierno. Un premio o una beca que se otorga muchas veces es, en cambio, una
  sola entidad: cada entrega es un hecho, no otra entidad;
- una persona frente a otra que su descripción nombra (su padre, su hija, su maestro);
- un grupo frente a la institución a la que pertenece, salvo que el nombre lo diga.

Un tipo distinto es un indicio en contra y solo se ignora con una razón clara.

Ante una duda real, candidate=null: una fusión que falta cuesta un nodo duplicado, una fusión
errónea cambia los hechos.

Responde primero reason, nombrando la evidencia concreta (el mismo nombre completo, una
sigla, las mismas fechas), y después candidate: el número del candidato, o null si ninguno
corresponde."""

# Words that never identify an entity by themselves, left out of the name-token index.
_STOPWORDS = frozenset(
    "de del la las los el y e en a al o u por para con sin sobre the of and".split())
# A name with at most this many significant words is short: a surname, a pseudonym, a
# single-word title. The embedding of a short name sits far from its full forms, and its
# neighbourhood is crowded, so such an entry also gets the entities whose names contain its
# words as candidates (the most mentioned first).
SHORT_NAME_WORDS = 2
TOKEN_CANDIDATES = 3
# What the description and the forms can add: entities named there by a fuller form of the
# entry's own name ("Andrés Bello" in the description of "Bello").
_MAX_NGRAM = 8


def _words(text: str) -> List[str]:
    return re.findall(r"[^\W_]+(?:['’.\-][^\W_]+)*", _flat(text))


def _significant(text: str) -> List[str]:
    return [w for w in _words(text) if len(w) >= 3 and w not in _STOPWORDS]


def name_key(text: str) -> str:
    """A name as the lexical lookups compare it: its words, folded, punctuation dropped."""
    return " ".join(_words(text))


def _year(value) -> Optional[int]:
    """The year of a stored date (a Neo4j or Python date, or text starting with one)."""
    if value is None:
        return None
    year = getattr(value, "year", None)
    if year is not None:
        return int(year)
    m = re.match(r"-?\d{1,4}", str(value))
    return int(m.group()) if m else None


def _span(first, last) -> str:
    """"1812–1813" for the years an entity's statements cover; "" when none is dated."""
    a, b = _year(first), _year(last)
    if a is None:
        return ""
    return str(a) if b is None or b == a else f"{a}–{b}"


class EntryAligner(EntityAligner):
    """`EntityAligner` for inventory entries. Same working set, keys and aliases, so the
    entities it writes are those of any aligned graph.

    Nothing merges without the judge. An identical name is a candidate like any other: in
    corpus-v3-01, where it decided alone, 15,114 entries joined by name and every homonym
    became one node (two newspapers of 1812 and 1938, two military juntas). Besides the
    nearest names by embedding, an entry's candidates are the entities that hold its exact
    name, the one its `known_as` names, those named by a fuller form of its name in its
    description or forms, and for a short name the entities whose names contain its words.
    Those come whatever their similarity; the vetoes still apply.
    """

    # MentionAligner (triples, history) keeps the exact route of the first aligner.
    judge_identical_names = True
    lexical_candidates = True

    def __init__(self, conn, client, judge_model: str, low: float = 0.50, k: int = 5,
                 traced: bool = False):
        self._holders: dict = {}        # flat alias -> {key}, any type
        self._tokens: dict = {}         # significant word -> {key}
        self._row: dict = {}            # key -> row of the working set
        self.mention_count: dict = {}   # key -> entries resolved to it
        super().__init__(conn, client, judge_model, low=low, k=k, traced=traced)
        self.stats.setdefault("identical", 0)
        self.stats.setdefault("lexical", 0)

    # ---- working set ----
    def _load_existing(self) -> None:
        super()._load_existing()
        for r in self.conn.run("MATCH (e:Entity)-[m:MENTIONED_IN]->() "
                               "RETURN e.key AS key, count(m) AS n"):
            self.mention_count[r["key"]] = r["n"]

    def _add_memory(self, key: str, name: str, etype: str, emb) -> None:
        self._row[key] = len(self.keys)
        super()._add_memory(key, name, etype, emb)

    def _register_alias(self, name: str, etype: str, key: str) -> None:
        super()._register_alias(name, etype, key)
        self._holders.setdefault(name_key(name), set()).add(key)
        for w in _significant(name):
            self._tokens.setdefault(w, set()).add(key)

    def _commit(self, state: EntryState) -> dict:
        out = super()._commit(state)
        self.mention_count[out["entity_key"]] = self.mention_count.get(out["entity_key"], 0) + 1
        return out

    # ---- candidates ----
    def _candidate(self, key: str, vec, via: str) -> dict:
        i = self._row[key]
        score = float(self.vectors.similarities(vec)[i]) if vec is not None else 0.0
        return {"key": key, "name": self.names[i], "type": self.types[i], "score": score,
                "via": via}

    def _candidates(self, vec, exclude: Iterable[str] = ()) -> list:
        if not self.keys:
            return []
        exclude = set(exclude)
        sims = self.vectors.similarities(vec)
        found = []
        for i in np.argsort(-sims):
            if self.keys[i] not in exclude:
                found.append({"key": self.keys[i], "name": self.names[i],
                              "type": self.types[i], "score": float(sims[i]),
                              "via": "embedding"})
                if len(found) == self.k:
                    break
        return found

    def _lexical(self, state: EntryState, exclude: set, taken: set) -> list:
        """The candidates found by name rather than by embedding (see the class docstring),
        each once, in that order of strength."""
        if not self.lexical_candidates or not self.keys:
            return []
        name, etype, vec = state["name"], state["etype"], state["vec"]
        out: List[dict] = []

        def add(keys, via, same_type=True):
            for key in sorted(keys):
                if key in exclude or key in taken or key not in self._row:
                    continue
                if same_type and self.types[self._row[key]] != etype:
                    continue
                taken.add(key)
                out.append(self._candidate(key, vec, via))

        if self.judge_identical_names:
            add(self._holders.get(name_key(name), ()), "name", same_type=False)
        if state.get("known_as"):
            add(self._holders.get(name_key(state["known_as"]), ()), "known_as", same_type=False)
        own = _significant(name)
        if own:
            pattern = [re.compile(rf"(?<!\w){re.escape(w)}(?!\w)") for w in own]
            for text in [state.get("description") or "", *(state.get("forms") or [])]:
                words = _words(text)
                for n in range(len(own) + 1, min(len(words), _MAX_NGRAM) + 1):
                    for i in range(len(words) - n + 1):
                        gram = " ".join(words[i:i + n])
                        if gram in self._holders and all(p.search(gram) for p in pattern):
                            add(self._holders[gram], "fuller")
        if 1 <= len(own) <= SHORT_NAME_WORDS:
            postings = [self._tokens.get(w, set()) for w in own]
            holders = set.intersection(*postings) if all(postings) else set()
            ranked = sorted((k for k in holders if k not in exclude and k not in taken
                             and self.types[self._row[k]] == etype),
                            key=lambda k: (-self.mention_count.get(k, 0), k))
            add(ranked[:TOKEN_CANDIDATES], "tokens")
        return out

    def _samples(self, keys: List[str]) -> dict:
        if not keys:
            return {}
        rows = self.conn.run(
            "MATCH (e:Entity) WHERE e.key IN $keys "
            "OPTIONAL MATCH (e)<-[:ARG]-(st:Statement) "
            "WITH e, collect(DISTINCT st.compact)[..3] AS statements, "
            "min(st.time_start) AS first, max(coalesce(st.time_end, st.time_start)) AS last "
            "OPTIONAL MATCH (e)-[m:MENTIONED_IN]->(:Source) "
            "RETURN e.key AS key, e.aliases AS aliases, statements, first, last, "
            "collect(DISTINCT m.description)[..3] AS descriptions",
            keys=keys,
        )
        return {r["key"]: r for r in rows}

    def _retrieve(self, state: EntryState) -> dict:
        exclude = set(state.get("exclude") or ())
        if not self.judge_identical_names:
            known = self._alias.get((_norm_key(state["name"]), state["etype"]))
            if known is not None:
                self.stats["exact"] += 1
                return {"candidates": [], "vetoed": [],
                        "decision": {"action": "match", "key": known, "route": "exact"}}
        found = self._candidates(state["vec"], exclude)
        near = found if found and found[0]["score"] >= self.low else []
        lexical = self._lexical(state, exclude, {c["key"] for c in near})
        if not found and not lexical:
            route = "new:empty-graph" if not self.keys else "new:no-candidates"
            return {"candidates": [], "vetoed": [], "decision": {"action": "create", "route": route}}
        if not near and not lexical:
            return {"candidates": found, "vetoed": [],
                    "decision": {"action": "create", "route": "new:below-threshold"}}
        offered = sorted(near + lexical, key=lambda c: -c["score"])
        kept, vetoed = [], []
        for c in offered:
            rule = veto(state["name"], state["etype"], c["name"], c["type"])
            (vetoed if rule else kept).append({**c, "veto": rule} if rule else c)
        if not any(c["score"] >= self.low or c["via"] != "embedding" for c in kept):
            # Every candidate worth judging was ruled out. `candidates` keeps the vetoed ones
            # first, so the record shows what the entry was kept apart from.
            self.stats["vetoed"] = self.stats.get("vetoed", 0) + 1
            return {"candidates": vetoed + kept, "vetoed": vetoed,
                    "decision": {"action": "create", "route": f"veto:{vetoed[0]['veto']}"}}
        if any(name_key(c["name"]) == name_key(state["name"]) for c in kept):
            self.stats["identical"] += 1
        if any(c["via"] != "embedding" for c in kept):
            self.stats["lexical"] += 1
        return {"candidates": kept, "vetoed": vetoed, "decision": None}

    lookahead: Optional[JudgeLookahead] = None

    @staticmethod
    def entry_state(name: str, etype: str, vec, forms: Optional[List[str]] = None,
                    description: Optional[str] = None, statements: Optional[List[str]] = None,
                    document: str = "", exclude: Iterable[str] = (),
                    known_as: Optional[str] = None, time: Optional[str] = None) -> dict:
        """What the flow starts from for one entry (see `align_entry`)."""
        return {"name": name, "etype": etype, "vec": vec, "forms": forms or [],
                "known_as": known_as or "", "description": description or "",
                "time": time or "", "statements": statements or [],
                "document": document, "exclude": frozenset(exclude)}

    def look_ahead(self, items: List[dict]) -> None:
        """Send ahead the judge calls these entries (`entry_state`) would make against the
        graph as it stands (`JudgeLookahead`). Nothing is decided or written here."""
        if self.lookahead is None:
            return
        counted, self.stats = self.stats, dict(self.stats)   # retrieval counts its routes
        try:
            for item in items:
                state = {**item, **self._retrieve(item)}
                if state.get("decision") is None:
                    messages, extra = self._judge_request(state)
                    self.lookahead.send(self.client, self.judge_model, messages, EntryJudgment,
                                        extra)
        finally:
            self.stats = counted

    def _judge_request(self, state: EntryState) -> tuple:
        """The judge's messages for an entry and its candidates, and the call's extras."""
        cands = state["candidates"]
        known = self._samples([c["key"] for c in cands])
        lines = []
        for n, c in enumerate(cands, start=1):
            info = known.get(c["key"]) or {}
            lines.append(f"{n}. {c['name']} · {c['type']} · sim {c['score']:.2f}")
            others = [a for a in info.get("aliases") or [] if a != c["name"]]
            if others:
                lines.append(f"   también nombrada: {'; '.join(others[:5])}")
            for description in info.get("descriptions") or []:
                if description:
                    lines.append(f"   descripción: {description}")
            span = _span(info.get("first"), info.get("last"))
            if span:
                lines.append(f"   fechas de sus afirmaciones: {span}")
            lines += [f"   - {s}" for s in info.get("statements") or [] if s]
        entry = [f"  nombre: {state['name']}", f"  tipo: {state['etype']}"]
        if state.get("forms"):
            entry.append("  formas: " + ", ".join(f'"{f}"' for f in state["forms"][:8]))
        if state.get("known_as"):
            entry.append(f"  conocida como: {state['known_as']}")
        if state.get("description"):
            entry.append(f"  descripción: {state['description']}")
        if state.get("time"):
            entry.append(f"  fecha: {state['time']}")
        if state.get("statements"):
            entry.append(f"  afirmaciones en su documento ({state.get('document') or '-'}):")
            entry += [f"   - {s}" for s in state["statements"][:5]]
        user = ("ENTRADA\n" + "\n".join(entry) + "\n\nCANDIDATOS\n" + "\n".join(lines)
                + "\n\n¿Cuál candidato es la misma entidad, si alguno (reason, candidate)?")
        messages = [{"role": "system", "content": ENTRY_JUDGE_SYSTEM},
                    {"role": "user", "content": user}]
        return messages, call_kwargs(self.traced, "entity-judge", incoming=state["name"],
                                     type=state["etype"], top_score=round(cands[0]["score"], 3))

    def _judge(self, state: EntryState) -> dict:
        cands = state["candidates"]
        messages, extra = self._judge_request(state)
        answer, error = _ask(self.client, self.judge_model, messages, EntryJudgment, extra,
                             self.tokens, self.lookahead)
        self.stats["judged"] += 1
        if error:
            self.stats["judge_errors"] += 1
            return {"decision": _failed_judgment(error)}
        if answer.candidate is None:
            return {"decision": {"action": "create", "route": "judge:new",
                                 "reason": answer.reason}}
        if not 1 <= answer.candidate <= len(cands):
            return {"decision": {"action": "create", "route": "judge:invalid-key",
                                 "reason": answer.reason, "invalid_key": str(answer.candidate)}}
        self.stats["judge_matched"] += 1
        return {"decision": {"action": "match", "key": cands[answer.candidate - 1]["key"],
                             "route": "judge:match", "reason": answer.reason}}

    def _build_graph(self):
        b = StateGraph(EntryState)
        b.add_node("retrieve", self._retrieve)
        b.add_node("judge", self._judge)
        b.add_node("commit", self._commit)
        b.add_edge(START, "retrieve")
        b.add_conditional_edges("retrieve", self._route, {"judge": "judge", "commit": "commit"})
        b.add_edge("judge", "commit")
        b.add_edge("commit", END)
        return b.compile()

    def align_entry(self, name: str, etype: str, vec, forms: Optional[List[str]] = None,
                    description: Optional[str] = None, statements: Optional[List[str]] = None,
                    document: str = "", exclude: Iterable[str] = (),
                    known_as: Optional[str] = None, time: Optional[str] = None
                    ) -> EntryResolution:
        """Resolve one inventory entry. `statements` are those of its document it takes part
        in, in compact notation; `exclude` are the keys of the entities other entries of the
        same document created."""
        with observation("align-entity", self.traced,
                         input={"name": name, "type": etype, "forms": forms or [],
                                "known_as": known_as, "description": description,
                                "document": document,
                                "sentence": " | ".join((statements or [])[:3])}) as obs:
            out = self.graph.invoke(self.entry_state(name, etype, vec, forms, description,
                                                     statements, document, exclude,
                                                     known_as, time))
            summary = _summary(out, "entity_key")
            if out.get("vetoed"):
                summary["vetoed"] = [{"name": c["name"], "type": c["type"], "rule": c["veto"],
                                      "score": round(c["score"], 3)} for c in out["vetoed"]]
            summary["via"] = [c.get("via") for c in (out.get("candidates") or [])[:3]]
            obs.update(output=summary)
        d, cands = out["decision"], out.get("candidates") or []
        if d["action"] == "match":
            target = next((c for c in cands if c["key"] == d["key"]), None)
        else:
            target = cands[0] if cands else None
        return EntryResolution(
            key=out["entity_key"], route=d["route"],
            score=None if target is None else round(target["score"], 4),
            candidate=None if target is None else target["name"],
            reason=d.get("reason"),
            via=None if target is None else target.get("via"),
        )


# --------------------------------------------------------------------------------------
# Predicates
# --------------------------------------------------------------------------------------


class PredicateJudgment(BaseModel):
    reason: str = Field(description="Brief justification.")
    relation: Literal["same", "inverse", "none"]
    candidate: Optional[int] = Field(
        description="Number of the candidate meant by 'same' or 'inverse'; null for 'none'.")


class CanonicalLabel(BaseModel):
    label: str = Field(description="Concise canonical predicate, an infinitive, for the set.")
    definition: str = Field(description="One-line definition of the relation.")


class NormalizedPredicateState(TypedDict, total=False):
    raw: str
    vec: list
    signature: list
    examples: list
    candidates: list
    decision: dict
    pred_key: str


NORMALIZED_JUDGE_SYSTEM = """\
Decides si un PREDICADO ENTRANTE expresa la misma relación que alguno de los PREDICADOS
CANÓNICOS de un grafo de conocimiento histórico. Todos están normalizados: en infinitivo y en
voz activa. Cada uno trae su firma (los roles con que aparece y el tipo de cada argumento;
LITERAL es un texto y no una entidad) y ejemplos de afirmaciones.

Responde relation:
- "same": significan lo mismo y sus roles se corresponden ("fallecer" = "morir"; "designar" =
  "nombrar").
- "inverse": la misma relación con sujeto y objeto intercambiados, por ser conversas
  ("suceder" / "preceder").
- "none": ningún candidato expresa la misma relación.

No son la misma relación: realizar un acto y recibirlo o tener su resultado ("nombrar" frente
a "desempeñar un cargo", "apoyar" frente a "recibir apoyo"); entrar y salir ("ingresar" /
"renunciar"); ser elegido y ejercer; integrar y encabezar; un hecho y su intento, propuesta o
promesa ("fundar" / "proponer fundar"); una relación y su negación ("aceptar" / "no
aceptar"). Dos predicados con firmas que no se corresponden rara vez son el mismo. Ante la
duda, "none".

Responde primero reason y después relation y candidate: el número del candidato, o null con
"none"."""

LABEL_SYSTEM = """\
Te dan predicados normalizados que fueron agrupados como la MISMA relación. Da UNA etiqueta
canónica concisa, en infinitivo, que valga para todo el conjunto, y una definición breve de la
relación. Prefiere uno de los propios predicados si los cubre a todos. No unas dos relaciones
con "o"."""


class NormalizedPredicateAligner(PredicateAligner):
    """`PredicateAligner` over normalized predicates, matching through member embeddings."""

    judge_system = NORMALIZED_JUDGE_SYSTEM

    def __init__(self, conn, client, judge_model: str, embed_model: str,
                 low: float = 0.55, k: int = 5, traced: bool = False):
        self._row_keys: List[str] = []   # predicate key of each vector row (one per member)
        self.signatures: dict = {}       # key -> ["sujeto→PERSON", ...]
        super().__init__(conn, client, judge_model, embed_model, low=low, k=k, traced=traced)

    def _load_existing(self) -> None:
        rows = self.conn.run(
            "MATCH (p:Predicate) WHERE p.embedding IS NOT NULL "
            "RETURN p.key AS key, p.label AS label, p.members AS members, p.embedding AS emb, "
            "p.member_embeddings AS member_embeddings, p.signature AS signature"
        )
        for r in rows:
            members = r["members"] or []
            flat = r.get("member_embeddings") or []
            dim = len(r["emb"])
            vectors = [flat[i:i + dim] for i in range(0, len(flat), dim)]
            if len(vectors) != len(members):  # written before members kept their vectors
                vectors = [r["emb"]]
            self._add_memory(r["key"], r["label"], members, r["emb"], vectors,
                             r.get("signature") or [])

    def _add_memory(self, key: str, label: str, members: list, emb,
                    vectors: Optional[list] = None, signature: Iterable[str] = ()) -> None:
        self.index[key] = len(self.keys)
        self.keys.append(key)
        self.labels.append(label)
        self.members.append(list(members))
        self.signatures[key] = list(signature)
        for v in vectors or [emb]:
            self.vectors.add(v)
            self._row_keys.append(key)
        for m in members:
            self._member.setdefault(_norm_key(m), key)

    def _candidates(self, vec) -> list:
        """The nearest canonical predicates, each scored by its nearest member."""
        if not self._row_keys:
            return []
        sims = self.vectors.similarities(vec)
        best: dict = {}
        for i in np.argsort(-sims):
            key = self._row_keys[i]
            if key not in best:
                best[key] = float(sims[i])
                if len(best) == self.k:
                    break
        return [{"key": key, "label": self.labels[self.index[key]],
                 "members": self.members[self.index[key]], "score": score}
                for key, score in best.items()]

    def _samples(self, keys: List[str]) -> dict:
        out = {k: self._examples[k] for k in keys if self._examples.get(k)}
        missing = [k for k in keys if k not in out]
        if missing:
            rows = self.conn.run(
                "MATCH (p:Predicate)<-[:HAS_PREDICATE]-(st:Statement) WHERE p.key IN $keys "
                "RETURN p.key AS key, collect(st.compact)[..2] AS ex",
                keys=missing,
            )
            out.update({r["key"]: r["ex"] for r in rows})
        return out

    lookahead: Optional[JudgeLookahead] = None

    @staticmethod
    def predicate_state(raw: str, vec, signature: Optional[List[str]] = None,
                        examples: Optional[List[str]] = None) -> dict:
        """What the flow starts from for one normalized predicate (see `align`)."""
        return {"raw": raw, "vec": vec, "signature": signature or [],
                "examples": examples or []}

    def look_ahead(self, items: List[dict]) -> None:
        """Send ahead the judge calls these predicates (`predicate_state`) would make against
        the graph as it stands (`JudgeLookahead`). Nothing is decided or written here."""
        if self.lookahead is None:
            return
        counted, self.stats = self.stats, dict(self.stats)   # retrieval counts its routes
        try:
            for item in items:
                state = {**item, **self._retrieve(item)}
                if state.get("decision") is None:
                    messages, extra = self._judge_request(state)
                    self.lookahead.send(self.client, self.judge_model, messages,
                                        PredicateJudgment, extra)
        finally:
            self.stats = counted

    def _judge_request(self, state: NormalizedPredicateState) -> tuple:
        """The judge's messages for a predicate and its candidates, and the call's extras."""
        cands = state["candidates"]
        samples = self._samples([c["key"] for c in cands])
        lines = []
        for n, c in enumerate(cands, start=1):
            lines.append(f"{n}. \"{c['label']}\" · sim {c['score']:.2f} · variantes: "
                         f"{'; '.join(c['members'][:5])}")
            signature = self.signatures.get(c["key"]) or []
            if signature:
                lines.append(f"   firma: {', '.join(signature[:10])}")
            lines += [f"   ej: {ex}" for ex in samples.get(c["key"], []) if ex]
        incoming = [f'PREDICADO ENTRANTE: "{state["raw"]}"']
        if state.get("signature"):
            incoming.append(f"   firma: {', '.join(state['signature'][:10])}")
        incoming += [f"   ej: {ex}" for ex in (state.get("examples") or [])[:2]]
        user = ("\n".join(incoming) + "\n\nPREDICADOS CANÓNICOS\n" + "\n".join(lines)
                + "\n\n¿Expresa la misma relación que algún candidato (reason, relation, "
                  "candidate)?")
        messages = [{"role": "system", "content": self.judge_system},
                    {"role": "user", "content": user}]
        return messages, call_kwargs(self.traced, "predicate-judge", incoming=state["raw"],
                                     top_score=round(cands[0]["score"], 3))

    def _judge(self, state: NormalizedPredicateState) -> dict:
        cands = state["candidates"]
        messages, extra = self._judge_request(state)
        answer, error = _ask(self.client, self.judge_model, messages, PredicateJudgment, extra,
                             self.tokens, self.lookahead)
        self.stats["judged"] += 1
        if error:
            self.stats["judge_errors"] += 1
            return {"decision": _failed_judgment(error)}
        if answer.relation == "none" or answer.candidate is None:
            return {"decision": {"action": "create", "route": "judge:new",
                                 "reason": answer.reason}}
        if not 1 <= answer.candidate <= len(cands):
            return {"decision": {"action": "create", "route": "judge:invalid-key",
                                 "reason": answer.reason, "invalid_key": str(answer.candidate)}}
        key = cands[answer.candidate - 1]["key"]
        if answer.relation == "inverse":
            self.stats["judge_inverse"] += 1
            return {"decision": {"action": "create", "route": "judge:inverse",
                                 "reason": answer.reason, "inverse_of": key}}
        self.stats["judge_matched"] += 1
        return {"decision": {"action": "match", "key": key, "route": "judge:match",
                             "reason": answer.reason}}

    def _commit(self, state: NormalizedPredicateState) -> dict:
        dec, raw, vec = state["decision"], state["raw"], list(state["vec"])
        signature = list(state.get("signature") or [])
        if dec["action"] == "match":
            key = dec["key"]
            members = self.members[self.index[key]]
            known = self.signatures.setdefault(key, [])
            known += [s for s in signature if s not in known]
            new_member = _norm_key(raw) not in {_norm_key(m) for m in members}
            if new_member:
                members.append(raw)
                self._member.setdefault(_norm_key(raw), key)
                self.vectors.add(vec)
                self._row_keys.append(key)
                self.dirty.add(key)
            self.conn.run(
                "MATCH (p:Predicate {key:$key}) SET p.signature = $signature, "
                "p.members = CASE WHEN $new THEN p.members + $raw ELSE p.members END, "
                "p.member_embeddings = CASE WHEN $new "
                "THEN coalesce(p.member_embeddings, p.embedding) + $emb "
                "ELSE p.member_embeddings END",
                key=key, raw=raw, emb=vec, new=new_member, signature=known,
            )
        else:
            key = _key("p_", raw)
            self.conn.run(
                "MERGE (p:Predicate {key:$key}) ON CREATE SET p.id=$key, p.label=$raw, "
                "p.members=[$raw], p.embedding=$emb, p.member_embeddings=$emb, "
                "p.signature=$signature, p.created_at=$now, p.inverse_of=$inverse_of",
                key=key, raw=raw, emb=vec, signature=signature, now=_now(),
                inverse_of=dec.get("inverse_of"),
            )
            self._add_memory(key, raw, [raw], vec, signature=signature)
            self.stats["created"] += 1
        for example in state.get("examples") or []:
            self._remember_example(key, example)
        self.touched.add(key)
        return {"pred_key": key}

    def _build_graph(self):
        b = StateGraph(NormalizedPredicateState)
        b.add_node("retrieve", self._retrieve)
        b.add_node("judge", self._judge)
        b.add_node("commit", self._commit)
        b.add_edge(START, "retrieve")
        b.add_conditional_edges("retrieve", self._route, {"judge": "judge", "commit": "commit"})
        b.add_edge("judge", "commit")
        b.add_edge("commit", END)
        return b.compile()

    def align(self, raw: str, vec, signature: Optional[List[str]] = None,
              examples: Optional[List[str]] = None):
        """Resolve one normalized predicate. `signature` is the roles and argument types it
        has in the document being loaded, `examples` statements of that document using it."""
        from .aligner import _resolution

        with observation("align-predicate", self.traced,
                         input={"raw": raw, "signature": signature or [],
                                "example": " | ".join((examples or [])[:2]) or None}) as obs:
            out = self.graph.invoke(self.predicate_state(raw, vec, signature, examples))
            obs.update(output=_summary(out, "pred_key"))
        return _resolution(out, "pred_key")

    def redefine(self, keys: Optional[Iterable[str]] = None) -> List[str]:
        """End of load: give each canonical predicate whose members changed a label and a
        definition for its whole set. The label is for display; matching stays on the member
        embeddings, which do not change. A predicate whose call fails keeps its label and
        stays in `self.dirty`."""
        targets = [k for k in (self.dirty if keys is None else keys)
                   if k in self.index and len(self.members[self.index[k]]) > 1]
        done = []
        for key in targets:
            members = self.members[self.index[key]]
            answer, error = _ask(
                self.client, self.judge_model,
                [{"role": "system", "content": LABEL_SYSTEM},
                 {"role": "user", "content": "PREDICADOS:\n" + "\n".join(f"- {m}" for m in members)}],
                CanonicalLabel,
                call_kwargs(self.traced, "predicate-redefine", key=key, n_members=len(members)),
                self.tokens)
            if error:
                self.stats["redefine_errors"] += 1
                continue
            # defined_members: how many members the definition covers, so the next load knows
            # this one is current (`pending_redefinitions`).
            self.conn.run(
                "MATCH (p:Predicate {key:$key}) SET p.label=$label, p.definition=$definition, "
                "p.defined_members=$n",
                key=key, label=answer.label, definition=answer.definition, n=len(members))
            self.labels[self.index[key]] = answer.label
            self.stats["redefined"] += 1
            done.append(key)
        self.dirty.difference_update(done)
        return done


# --------------------------------------------------------------------------------------
# The same corrections for triples (plan, section 10)
# --------------------------------------------------------------------------------------

RAW_JUDGE_SYSTEM = NORMALIZED_JUDGE_SYSTEM.replace(
    """Todos están normalizados: en infinitivo y en
voz activa.""",
    """Están escritos como en el
texto, con su tiempo verbal y su preposición: una variante de redacción o de tiempo no cambia
la relación ("asumió como" = "asume como").""").replace(
    """por ser conversas
  ("suceder" / "preceder").""",
    """por voz activa frente a
  pasiva ("derrotó a" / "fue derrotado por") o por ser conversas ("suceder" / "preceder").""")
assert RAW_JUDGE_SYSTEM.count("asumió como") == 1 and "fue derrotado por" in RAW_JUDGE_SYSTEM


class MentionAligner(EntryAligner):
    """`EntityAligner` for the mentions of triples, with the corrections of the entry
    aligner: the vetoes, the judge's rules on what is not the same entity, and a numbered
    answer. A mention is resolved each time it appears, as in `EntityAligner`, and an
    identical name still takes the exact route: the triple builds (pilot-v2-01) are history
    and are not revised."""

    judge_identical_names = False
    lexical_candidates = False

    def _samples(self, keys: List[str]) -> dict:
        return {key: {"statements": examples}
                for key, examples in EntityAligner._samples(self, keys).items()}

    def align(self, name: str, etype: str, surface: str, vec,
              sentence: str = "", notes: Optional[str] = None) -> Resolution:
        r = self.align_entry(name, etype, vec,
                             forms=[surface] if surface and surface != name else None,
                             description=notes, statements=[sentence] if sentence else None)
        return Resolution(r.key, r.route, r.score)


class RawPredicateAligner(NormalizedPredicateAligner):
    """`PredicateAligner` for the raw predicates of triples, with the corrections of the
    normalized one: matching through member embeddings, a label that is display only, a
    numbered answer, and the signature (subject and object types) shown to the judge."""

    judge_system = RAW_JUDGE_SYSTEM
    _samples = PredicateAligner._samples

    def align(self, raw: str, vec, subject: Optional[tuple] = None,
              obj: Optional[tuple] = None, sentence: str = "") -> Resolution:
        signature = [f"sujeto→{subject[1]}"] if subject else []
        signature += [f"objeto→{obj[1]}"] if subject and obj else []
        examples = [_render_example(subject, raw, obj)] if subject else []
        return NormalizedPredicateAligner.align(self, raw, vec, signature, examples)
