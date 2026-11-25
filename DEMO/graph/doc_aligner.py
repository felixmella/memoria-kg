"""Alignment for document graphs (schema version 3).

The same flow as `aligner.py` -- exact lookup, nearest candidates, a floor, a judge, commit --
with what the document graph changes:

*Entities are resolved once per inventory entry*, not once per mention. Identity inside a
document was decided by the extraction, so an entry is never compared with an entity another
entry of its own document created, unless the two share a name or a form. The judge sees the
entry as the inventory declares it (name, type, forms, description) and the statements it
takes part in.

*An entity is matched through every name it holds.* The working set keeps one vector per
name: the one that created the entity and each name merged into it since. An entity whose
first name was an acronym is otherwise out of reach of its own full name: «Corporación de
Fomento de la Producción» scores 0.41 against «CORFO».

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

from extraction.schema import _contains, _drop_article, _flat
from extraction.tracing import call_kwargs, observation

from .aligner import (
    EntityAligner,
    JudgeLookahead,
    PredicateAligner,
    Resolution,
    _Vectors,
    _ask,
    _failed_judgment,
    _key,
    _norm_key,
    _now,
    _render_example,
    _summary,
)

# Recorded on every load, so decisions made under different judge prompts are not confused.
# The instructions are frozen with the process (git tag `process-final`). Graphs loaded
# before carry the development's numbers: v3 (corpus-v3-01), v4 (the revision); the final
# instructions were v5 until the freeze (REVISION_PLAN.md, section 10).
ALIGN_PROMPT_VERSION = "final"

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
      extends the other ("Partido Radical de Chile", "Pocuro, cerca de Los Andes") is not,
      and neither is a person's against a person's: "de" is part of "Pedro de Valdivia".
    """
    a, b = _numbers(name), _numbers(candidate_name)
    if a and b and not (a <= b or b <= a):
        return "number"
    if {etype, candidate_type} & {"PERSON"} and {etype, candidate_type} & _NOT_A_PERSON:
        return "type"
    if etype == candidate_type == "PERSON":
        return None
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
    known_as_vec: list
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

Lo que ves de cada lado son pistas, no hechos comprobados. La descripción la escribió un modelo
al leer un solo documento: presenta a la entidad desde ese documento (lo que hizo allí, la época
de que trata) y puede errar una fecha o un detalle. Las afirmaciones son solo las de ese
documento.

Es la misma entidad cuando un nombre es variante del otro: una forma más o menos completa,
una sigla, otra grafía, un seudónimo o un apodo ("CORFO" = "Corporación de Fomento de la
Producción"; "Valparaíso" = "Valparaíso, Chile"; el seudónimo de un escritor y su nombre civil
son la misma persona).

MISMO NOMBRE Y MISMO TIPO. Lo normal es que sea la misma entidad: responde su número, salvo que
haya evidencia concreta de que son dos cosas distintas. Es evidencia concreta:
- dos fechas de fundación, nacimiento, publicación o realización, cada una dicha de su lado, que
  no pueden ser de una sola cosa (un periódico de 1830 y otro fundado en 1921);
- una fecha de fundación, nacimiento o publicación de un lado y, del otro, un hecho anterior a
  ella; o una vida acotada de un lado (una revista publicada entre 1850 y 1856) y, del otro, un
  hecho posterior a su fin (un artículo aparecido en ella en 1880);
- otro autor, fundador o director; otro país u otra ciudad; otra clase de cosa (un poema y la
  película que lleva su título, un libro y la sección de una revista);
- otra persona: un padre y su hijo del mismo nombre, dos personas de épocas que una sola vida
  no cubre;
- un órgano o un acontecimiento que se repite con el mismo nombre: dos juntas de gobierno, dos
  elecciones, dos congresos, dos golpes de Estado.
No es evidencia: que una descripción sea vaga y la otra precisa; que cada una cuente un momento,
una función o un aspecto distinto de la entidad; que las afirmaciones sean de décadas distintas
cuando nada acota la vida de la entidad y esta pudo durar (una persona, un partido, una
institución, una ciudad).
Los títulos de revistas, periódicos y libros se repiten más que los nombres de personas o de
instituciones: con ellos, compara siempre los años y los responsables.
Un lugar es uno solo aunque un documento lo trate como ciudad, puerto, departamento, provincia
o región, o lo describa por lo que ocurrió o funcionó en él.
Si varios candidatos llevan ese mismo nombre y tipo, elige aquel al que corresponden las fechas,
la descripción y las afirmaciones de la entrada.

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
errónea cambia los hechos. La única excepción es la de arriba: el mismo nombre y el mismo tipo,
sin evidencia concreta de que sean dos cosas.

Responde primero reason, nombrando la evidencia concreta (el mismo nombre completo, una
sigla, las mismas fechas), y después candidate: el número del candidato, o null si ninguno
corresponde."""

# Words that never identify an entity by themselves, left out of the name-token index.
_STOPWORDS = frozenset(
    "de del la las los el y e en a al o u por para con sin sobre the of and".split())
# A name with at most this many significant words is short: a surname, a pseudonym, a
# title, a name without its last part. The embedding of a short name sits far from its fuller
# forms, and its neighbourhood is crowded, so such an entry also gets the entities whose names
# contain its words as candidates (the most mentioned first).
SHORT_NAME_WORDS = 3
TOKEN_CANDIDATES = 3
# The reverse: entities named by a phrase inside the entry's own name, the longest phrase
# first («Partido Comunista» for «Partido Comunista de Chile», which ranked it 11th by
# embedding among 1,300 entities); and entities named exactly as one of the entry's forms.
CONTAINED_CANDIDATES = 2
FORM_CANDIDATES = 3
# The entities nearest to the embedding of an entry's known_as, when it has one: the graph
# may hold the full name in another form («Augusto José Ramón Pinochet Ugarte»).
KNOWN_AS_CANDIDATES = 3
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


def _years_of(statements: Iterable[str], time: Optional[str] = None) -> List[int]:
    """The years that date statements written in compact notation (`... }, 1811-09-04`), and
    those of an entry's own time."""
    tails = [s.rsplit("}", 1)[-1] for s in statements] + [time or ""]
    return [int(y) for tail in tails for y in re.findall(r"(?<!\d)\d{4}(?!\d)", tail)]


class EntryAligner(EntityAligner):
    """`EntityAligner` for inventory entries. Same working set, keys and aliases, so the
    entities it writes are those of any aligned graph.

    Nothing merges without the judge. An identical name is a candidate like any other: in
    corpus-v3-01, where it decided alone, 15,114 entries joined by name and every homonym
    became one node (two newspapers of 1812 and 1938, two military juntas). The judge is told
    that an entity of the same name and type is the same one unless something concrete says
    otherwise: asked without that, it kept apart 4% of the pairs the site's editors link to
    one page (a party described from two decades, a city and its province).

    Besides the nearest entities by embedding, each scored by its nearest name, an entry's
    candidates are those found by name, whatever their similarity (`_lexical`): the entities
    that hold its exact name, the one its `known_as` names, those named exactly as one of
    its forms, those named by a fuller form of its name in its description or forms, those
    named by a phrase inside its name, and for a short name those whose names contain its
    words. The vetoes still apply.
    """

    # MentionAligner (triples, history) keeps the exact route of the first aligner, and its
    # one vector per entity.
    judge_identical_names = True
    lexical_candidates = True
    alias_vectors = True

    def __init__(self, conn, client, judge_model: str, low: float = 0.50, k: int = 5,
                 traced: bool = False):
        self._holders: dict = {}        # flat alias -> {key}, any type
        self._tokens: dict = {}         # significant word -> {key}
        self._row: dict = {}            # key -> row of the working set
        # The vectors of the names merged into an entity after the one that created it, and
        # the row of the entity each belongs to.
        self._alias_vectors = _Vectors()
        self._alias_rows: List[int] = []
        # What the document being aligned said of the entities it created: their statements
        # reach the graph only when the document is written, and without this a later entry
        # of the same document would be shown an empty candidate.
        self._fresh: dict = {}
        self.mention_count: dict = {}   # key -> entries resolved to it, before this document
        self._counted: dict = {}        # ... and those of the document being aligned
        # What the judge is shown of each candidate, as it stood when the document began
        # (`new_document`); None until a document loader marks the first one.
        self._shown: Optional[dict] = None
        super().__init__(conn, client, judge_model, low=low, k=k, traced=traced)
        self.stats.setdefault("identical", 0)
        self.stats.setdefault("lexical", 0)

    # ---- working set ----
    def _load_existing(self) -> None:
        super()._load_existing()
        for r in self.conn.run("MATCH (e:Entity)-[m:MENTIONED_IN]->() "
                               "RETURN e.key AS key, count(m) AS n"):
            self.mention_count[r["key"]] = r["n"]
        if not self.alias_vectors:
            return
        for r in self.conn.run("MATCH (e:Entity) WHERE e.alias_embeddings IS NOT NULL "
                               "RETURN e.key AS key, e.alias_embeddings AS flat, "
                               "size(e.embedding) AS dim"):
            flat, dim = r["flat"] or [], r["dim"]
            if r["key"] in self._row and dim:
                for i in range(0, len(flat) - dim + 1, dim):
                    self._add_alias_vector(r["key"], flat[i:i + dim])

    def _add_memory(self, key: str, name: str, etype: str, emb) -> None:
        self._row[key] = len(self.keys)
        super()._add_memory(key, name, etype, emb)

    def _register_alias(self, name: str, etype: str, key: str) -> None:
        super()._register_alias(name, etype, key)
        self._holders.setdefault(name_key(name), set()).add(key)
        for w in _significant(name):
            self._tokens.setdefault(w, set()).add(key)

    def _add_alias_vector(self, key: str, vec) -> None:
        self._alias_vectors.add(vec)
        self._alias_rows.append(self._row[key])

    def _scores(self, vec) -> np.ndarray:
        """Cosine of `vec` against every entity of the working set: against the nearest of
        the names it holds."""
        sims = self.vectors.similarities(vec)
        if self._alias_rows:
            np.maximum.at(sims, np.asarray(self._alias_rows, dtype=np.intp),
                          self._alias_vectors.similarities(vec))
        return sims

    def _commit(self, state: EntryState) -> dict:
        dec = state["decision"]
        # A name the entity did not hold yet brings its vector to the working set.
        new_name = (self.alias_vectors and dec["action"] == "match"
                    and state.get("vec") is not None
                    and dec["key"] not in self._holders.get(name_key(state["name"]), ()))
        out = super()._commit(state)
        key = out["entity_key"]
        if new_name:
            self._add_alias_vector(key, state["vec"])
            self.conn.run("MATCH (e:Entity {key:$key}) SET e.alias_embeddings = "
                          "coalesce(e.alias_embeddings, []) + $emb",
                          key=key, emb=list(state["vec"]))
        if dec["action"] != "match":
            years = _years_of(state.get("statements") or [], state.get("time"))
            self._fresh[key] = {
                "descriptions": [state["description"]] if state.get("description") else [],
                "statements": list(state.get("statements") or [])[:3],
                "first": min(years) if years else None, "last": max(years) if years else None}
        self._counted[key] = self._counted.get(key, 0) + 1
        return out

    def new_document(self) -> None:
        """Count the entries of the document just aligned. Short names rank their candidates
        by these counts, which stay as they were when a document began, so the judge calls
        sent ahead for it (`look_ahead`) are the ones its entries make."""
        for key, n in self._counted.items():
            self.mention_count[key] = self.mention_count.get(key, 0) + n
        self._counted.clear()
        self._fresh.clear()
        self._shown = {}

    # ---- candidates ----
    def _candidate(self, key: str, scores, via: str) -> dict:
        i = self._row[key]
        return {"key": key, "name": self.names[i], "type": self.types[i],
                "score": float(scores[i]) if scores is not None else 0.0, "via": via}

    def _candidates(self, vec, exclude: Iterable[str] = ()) -> list:
        if not self.keys:
            return []
        exclude = set(exclude)
        sims = self._scores(vec)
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
        each once, in that order of strength. `via` says which lookup found each."""
        if not self.lexical_candidates or not self.keys:
            return []
        name, etype, vec = state["name"], state["etype"], state["vec"]
        scores = self._scores(vec) if vec is not None else None
        out: List[dict] = []

        def add(keys, via, same_type=True, limit=0) -> int:
            added = 0
            for key in keys:
                if key in exclude or key in taken or key not in self._row:
                    continue
                if same_type and self.types[self._row[key]] != etype:
                    continue
                taken.add(key)
                out.append(self._candidate(key, scores, via))
                added += 1
                if added == limit:
                    break
            return added

        def most_mentioned(keys) -> list:
            return sorted(keys, key=lambda k: (-self.mention_count.get(k, 0), k))

        own_key = name_key(name)
        if self.judge_identical_names:
            add(sorted(self._holders.get(own_key, ())), "name", same_type=False)
        if state.get("known_as"):
            add(sorted(self._holders.get(name_key(state["known_as"]), ())), "known_as",
                same_type=False)
        if state.get("known_as_vec") is not None:
            sims = self._scores(state["known_as_vec"])
            add([self.keys[i] for i in np.argsort(-sims)[:KNOWN_AS_CANDIDATES]
                 if sims[i] >= self.low], "known_as", same_type=False)
        # Entities named exactly as the document names this one, with or without the article.
        named_alike: set = set()
        for form in state.get("forms") or []:
            for key in {name_key(form), name_key(_drop_article(_flat(form)))} - {own_key, ""}:
                named_alike |= self._holders.get(key, set())
        add(most_mentioned(named_alike), "forms", limit=FORM_CANDIDATES)
        own = _significant(name)
        if own:
            pattern = [re.compile(rf"(?<!\w){re.escape(w)}(?!\w)") for w in own]
            for text in [state.get("description") or "", *(state.get("forms") or [])]:
                words = _words(text)
                for n in range(len(own) + 1, min(len(words), _MAX_NGRAM) + 1):
                    for i in range(len(words) - n + 1):
                        gram = " ".join(words[i:i + n])
                        if gram in self._holders and all(p.search(gram) for p in pattern):
                            add(sorted(self._holders[gram]), "fuller")
        # Entities named by a phrase of this entry's name, the longest phrases first.
        words, left = _words(name), CONTAINED_CANDIDATES
        for n in range(len(words) - 1, 0, -1):
            for i in range(len(words) - n + 1):
                gram = " ".join(words[i:i + n])
                if left > 0 and gram in self._holders and _significant(gram):
                    left -= add(most_mentioned(self._holders[gram]), "contained", limit=left)
        if 1 <= len(own) <= SHORT_NAME_WORDS:
            postings = [self._tokens.get(w, set()) for w in own]
            holders = set.intersection(*postings) if all(postings) else set()
            add(most_mentioned(holders), "tokens", limit=TOKEN_CANDIDATES)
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
        found = {r["key"]: dict(r) for r in rows}
        for key in keys:
            fresh = self._fresh.get(key)
            if not fresh:
                continue
            info = found.setdefault(key, {"key": key})
            if not [d for d in info.get("descriptions") or [] if d]:
                info["descriptions"] = fresh["descriptions"]
            if not [s for s in info.get("statements") or [] if s]:
                info["statements"] = fresh["statements"]
                if info.get("first") is None:
                    info["first"], info["last"] = fresh["first"], fresh["last"]
        return found

    def _shown_samples(self, keys: List[str]) -> dict:
        """`_samples`, the first one read for a candidate in a document kept for the rest of
        it: an alias an earlier entry gave a candidate would otherwise change the prompt of a
        later entry, and the judge call sent ahead for it would go unused (and be paid)."""
        if self._shown is None:
            return self._samples(keys)
        missing = [k for k in keys if k not in self._shown]
        if missing:
            found = self._samples(missing)
            self._shown.update({k: found.get(k) or {} for k in missing})
        return {k: self._shown[k] for k in keys}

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
                    known_as: Optional[str] = None, time: Optional[str] = None,
                    known_as_vec=None) -> dict:
        """What the flow starts from for one entry (see `align_entry`)."""
        return {"name": name, "etype": etype, "vec": vec, "forms": forms or [],
                "known_as": known_as or "", "known_as_vec": known_as_vec,
                "description": description or "",
                "time": time or "", "statements": statements or [],
                "document": document, "exclude": frozenset(exclude)}

    def look_ahead(self, items: List[dict]) -> None:
        """Send ahead the judge calls these entries (`entry_state`) would make against the
        graph as it stands (`JudgeLookahead`). Nothing is decided or written here. It is
        called once per document, before its entries, which is when the counts of the
        previous one are taken in (`new_document`)."""
        self.new_document()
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
        known = self._shown_samples([c["key"] for c in cands])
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
                    known_as: Optional[str] = None, time: Optional[str] = None,
                    known_as_vec=None) -> EntryResolution:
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
                                                     known_as, time, known_as_vec))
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


class CanonicalDefinition(BaseModel):
    definition: str = Field(description="One-line definition of the relation.")


class NormalizedPredicateState(TypedDict, total=False):
    raw: str
    vec: list
    signature: list
    examples: list
    usage: dict            # {"statements": n, "objeto": n with an objeto, "signature": {item: n}}
    candidates: list
    vetoed: list
    decision: dict
    pred_key: str


# The judge prompt of prompt v3, kept for the triple path (RAW_JUDGE_SYSTEM): its builds are
# history.
_NORMALIZED_JUDGE_V3 = """\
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

NORMALIZED_JUDGE_SYSTEM = """\
Decides si un PREDICADO ENTRANTE expresa la misma relación que alguno de los PREDICADOS
CANÓNICOS de un grafo de conocimiento histórico. Todos están normalizados: en infinitivo y en
voz activa. Cada canónico se nombra por su variante más usada y trae sus variantes (con
cuántas afirmaciones usan cada una), su firma (los roles con que aparece y el tipo de cada
argumento, con su frecuencia; LITERAL es un texto y no una entidad) y ejemplos de
afirmaciones. El entrante trae su firma y sus afirmaciones en un documento.

Un verbo puede tener varios sentidos ("volver a Chile" y "volver a la presidencia"): juzga el
sentido que tiene en las afirmaciones del entrante, no el verbo aislado.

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
aceptar"); una relación y su comienzo, su continuación, su repetición o su término ("elegir" /
"reelegir", "publicar" / "dejar de publicar"); un predicado con objeto directo y otro sin él,
porque sus roles no se corresponden ("realizar un acto" / "ocurrir"). Ante la duda, "none".

Responde primero reason y después relation y candidate: el número del candidato, o null con
"none"."""

LABEL_SYSTEM = """\
Te dan predicados normalizados que fueron agrupados como la MISMA relación. Da UNA etiqueta
canónica concisa, en infinitivo, que valga para todo el conjunto, y una definición breve de la
relación. Prefiere uno de los propios predicados si los cubre a todos. No unas dos relaciones
con "o"."""

DEFINITION_SYSTEM = """\
Te dan predicados normalizados que fueron agrupados como la MISMA relación, cada uno con el
número de afirmaciones que lo usan, y ejemplos de esas afirmaciones. Da UNA definición breve de
la relación tal como se usa en los ejemplos, en una línea, que valga para todos los predicados:
no los definas uno por uno, no empieces por su nombre y no unas dos relaciones con "o". Un
verbo puede tener otros sentidos: define el de los ejemplos."""

# Statements shown to the model that writes a definition: without them it defined «nombrar»
# (to appoint, 74 statements) as giving a name, and «dictar» (a law) as teaching a class.
DEFINITION_EXAMPLES = 6

# A cluster of fewer statements says too little about whether its predicates take a direct
# object.
DIATHESIS_MIN = 3
DIATHESIS_SHARE = 0.2


def diathesis_veto(incoming: Optional[dict], candidate: Optional[list]) -> bool:
    """Whether a predicate and a canonical one cannot share roles: one takes a direct object
    in every statement and the other in under a fifth of its own, or the reverse.

    corpus-v3-01 joined such pairs 29 times («llevar a cabo» into a cluster of «ocurrir»,
    «admitir» into «integrarse», «transformar» into «convertirse»), and with them the
    `sujeto` of an agent and the `sujeto` of what happens came to mean the same role.
    `incoming` is the usage in the document, `candidate` [statements, with an objeto].
    """
    if not incoming or not candidate or not incoming.get("statements"):
        return False
    total, with_object = candidate
    if total < DIATHESIS_MIN:
        return False
    share = with_object / total
    mine = incoming["objeto"] / incoming["statements"]
    return (mine == 1 and share < DIATHESIS_SHARE) or (mine == 0 and share > 1 - DIATHESIS_SHARE)


def _counted(items: dict, limit: int) -> str:
    return ", ".join(f"{k} ({v})" for k, v in sorted(items.items(), key=lambda x: -x[1])[:limit])


class NormalizedPredicateAligner(PredicateAligner):
    """`PredicateAligner` over normalized predicates, matching through member embeddings.

    *A judgment binds one document, not the form.* Only the form that founded a canonical
    predicate joins it without the judge, and only while no other canonical predicate holds
    it. Any other use of a form is judged in its document, with every other canonical
    predicate that holds it among the candidates. In corpus-v3-01 «asumir» joined the cluster
    that «reasumir» had founded after one judgment of Alessandri's «volver a la Presidencia»,
    and 391 statements of «asumir» followed it unjudged; «pasar», «cumplir» and «llevar» did
    the same elsewhere.

    *A form has one canonical predicate of its own at most.* A use the judge takes for none
    of the others founds it the first time and stays in it afterwards (`judge:own`): the
    form's own predicate is not offered to the judge, it is where the use goes otherwise.
    Without this a form first judged into another cluster founded a new one each time the
    judge said "none" («pasar» three times in 60 minisites, all labelled «pasar»), while a
    form that had founded its cluster kept every sense in it.

    *A canonical predicate is named after the member most statements use*, and the model is
    asked only for its definition: asked for a label, it wrote «reasumir» over 393 «asumir».
    Two canonical predicates can then carry one label, when a form is the most used member
    of one and has founded another for another sense (3 labels in 60 minisites). Naming the
    first after another member was tried and undone: it called 88 «asumir» «reasumir» again.
    """

    judge_system = NORMALIZED_JUDGE_SYSTEM
    founder_only = True       # RawPredicateAligner (triples, history) keeps the member route
    label_by_use = True

    def __init__(self, conn, client, judge_model: str, embed_model: str,
                 low: float = 0.60, k: int = 5, traced: bool = False):
        self._row_keys: List[str] = []   # predicate key of each vector row (one per member)
        self.signatures: dict = {}       # key -> {"sujeto→PERSON": n, ...}
        self.member_counts: dict = {}    # key -> [statements per member]
        self.diathesis: dict = {}        # key -> [statements, with an objeto]
        self._holding: dict = {}         # normalized form -> {keys of the clusters holding it}
        self._home: dict = {}            # normalized form -> key of the cluster it founded
        # What the judge is shown of each candidate, as it stood when the document began; None
        # until a document loader marks the first one (`look_ahead`).
        self._shown: Optional[dict] = None
        super().__init__(conn, client, judge_model, embed_model, low=low, k=k, traced=traced)
        self.stats.setdefault("vetoed", 0)

    def _load_existing(self) -> None:
        rows = self.conn.run(
            "MATCH (p:Predicate) WHERE p.embedding IS NOT NULL "
            "RETURN p.key AS key, p.label AS label, p.members AS members, p.embedding AS emb, "
            "p.member_embeddings AS member_embeddings, p.signature AS signature, "
            "p.signature_counts AS signature_counts, p.member_counts AS member_counts, "
            "p.n_statements AS n_statements, p.n_objeto AS n_objeto"
        )
        for r in rows:
            members = r["members"] or []
            flat = r.get("member_embeddings") or []
            dim = len(r["emb"])
            vectors = [flat[i:i + dim] for i in range(0, len(flat), dim)]
            if len(vectors) != len(members):  # written before members kept their vectors
                vectors = [r["emb"]]
            signature = r.get("signature") or []
            counts = r.get("signature_counts") or [1] * len(signature)
            self._add_memory(r["key"], r["label"], members, r["emb"], vectors,
                             dict(zip(signature, counts)),
                             r.get("member_counts") or [0] * len(members),
                             [r.get("n_statements") or 0, r.get("n_objeto") or 0])

    def _add_memory(self, key: str, label: str, members: list, emb,
                    vectors: Optional[list] = None, signature=(), member_counts=None,
                    diathesis=None) -> None:
        self.index[key] = len(self.keys)
        self.keys.append(key)
        self.labels.append(label)
        self.members.append(list(members))
        self.signatures[key] = (dict(signature) if isinstance(signature, dict)
                                else {s: 1 for s in signature})
        self.member_counts[key] = list(member_counts or [0] * len(members))
        self.diathesis[key] = list(diathesis or [0, 0])
        for v in vectors or [emb]:
            self.vectors.add(v)
            self._row_keys.append(key)
        for m in members:
            self._member.setdefault(_norm_key(m), key)
            self._holding.setdefault(_norm_key(m), set()).add(key)
        if members:
            self._home.setdefault(_norm_key(members[0]), key)

    def _own(self, raw: str) -> Optional[str]:
        """The canonical predicate this form founded, if it founded one."""
        return self._home.get(_norm_key(raw)) if self.founder_only else None

    def _founded(self, raw: str) -> Optional[str]:
        """The canonical predicate a form joins without the judge: the one it founded, if no
        other holds it."""
        own = self._own(raw)
        return own if own is not None and self._holding.get(_norm_key(raw), set()) <= {own} \
            else None

    def _retrieve(self, state: NormalizedPredicateState) -> dict:
        raw = state["raw"]
        if self.founder_only:
            known = self._founded(raw)
        else:
            known = self._member.get(_norm_key(raw))
        if known is not None:
            self.stats["exact"] += 1
            return {"candidates": [], "vetoed": [],
                    "decision": {"action": "match", "key": known, "route": "exact"}}
        own = self._own(raw)

        def unjudged(route: str) -> dict:
            """Where a use goes when no other canonical predicate is near enough to ask about:
            to the one its form founded, or to a new one."""
            if own is None:
                return {"action": "create", "route": route}
            self.stats["exact"] += 1
            return {"action": "match", "key": own, "route": "exact"}

        found = self._candidates(state["vec"], exclude=() if own is None else (own,))
        held = [k for k in sorted(self._holding.get(_norm_key(raw), ()))
                if k != own and k not in {c["key"] for c in found}]
        found += [self._candidate(k, state["vec"]) for k in held]
        found.sort(key=lambda c: -c["score"])
        if not found:
            return {"candidates": [], "vetoed": [], "decision": unjudged("new:empty-graph")}
        if found[0]["score"] < self.low:
            return {"candidates": found, "vetoed": [],
                    "decision": unjudged("new:below-threshold")}
        kept, vetoed = [], []
        for c in found:
            rule = "diathesis" if diathesis_veto(state.get("usage"),
                                                 self.diathesis.get(c["key"])) else None
            (vetoed if rule else kept).append({**c, "veto": rule} if rule else c)
        if not kept or kept[0]["score"] < self.low:
            self.stats["vetoed"] += 1
            return {"candidates": vetoed + kept, "vetoed": vetoed,
                    "decision": unjudged("veto:diathesis")}
        return {"candidates": kept, "vetoed": vetoed, "decision": None}

    def _candidate(self, key: str, vec) -> dict:
        sims = self.vectors.similarities(vec)
        rows = [i for i, k in enumerate(self._row_keys) if k == key]
        return {"key": key, "label": self.labels[self.index[key]],
                "members": self.members[self.index[key]],
                "score": float(max(sims[i] for i in rows))}

    def _candidates(self, vec, exclude: Iterable[str] = ()) -> list:
        """The nearest canonical predicates, each scored by its nearest member."""
        if not self._row_keys:
            return []
        sims = self.vectors.similarities(vec)
        best: dict = {}
        for i in np.argsort(-sims):
            key = self._row_keys[i]
            if key not in best and key not in exclude:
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
                        examples: Optional[List[str]] = None,
                        usage: Optional[dict] = None) -> dict:
        """What the flow starts from for one normalized predicate (see `align`)."""
        return {"raw": raw, "vec": vec, "signature": signature or [],
                "examples": examples or [], "usage": usage or {}}

    def look_ahead(self, items: List[dict]) -> None:
        """Send ahead the judge calls these predicates (`predicate_state`) would make against
        the graph as it stands (`JudgeLookahead`). Nothing is decided or written here. It is
        called once per document, before its predicates: from then on, until the next
        document, each candidate is shown to the judge as it stood at that moment
        (`_shown_candidate`), so that counts an earlier predicate of the document changed do
        not make a later prompt differ from the one sent ahead."""
        self._shown = {}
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

    def _members_line(self, key: str) -> str:
        members = self.members[self.index[key]]
        counts = self.member_counts.get(key) or []
        if self.label_by_use and any(counts):
            order = sorted(range(len(members)), key=lambda i: (-counts[i], i))
            return "; ".join(f"{members[i]} ({counts[i]})" for i in order[:6])
        return "; ".join(members[:5])

    def _shown_candidate(self, key: str) -> List[str]:
        """The lines that show a canonical predicate to the judge, after its number and
        similarity: its label and members, its signature, its examples."""
        if self._shown is not None and key in self._shown:
            return self._shown[key]
        signature = self.signatures.get(key) or {}
        lines = [f"\"{self.labels[self.index[key]]}\"", f"variantes: {self._members_line(key)}"]
        if signature:
            shown = (_counted(signature, 8) if self.label_by_use
                     else ", ".join(list(signature)[:10]))
            lines.append(f"   firma: {shown}")
        lines += [f"   ej: {ex}" for ex in self._samples([key]).get(key, []) if ex]
        if self._shown is not None:
            self._shown[key] = lines
        return lines

    def _judge_request(self, state: NormalizedPredicateState) -> tuple:
        """The judge's messages for a predicate and its candidates, and the call's extras."""
        cands = state["candidates"]
        lines = []
        for n, c in enumerate(cands, start=1):
            label, members, *rest = self._shown_candidate(c["key"])
            lines.append(f"{n}. {label} · sim {c['score']:.2f} · {members}")
            lines += rest
        incoming = [f'PREDICADO ENTRANTE: "{state["raw"]}"']
        usage = state.get("usage") or {}
        if usage.get("signature"):
            incoming.append(f"   firma: {_counted(usage['signature'], 8)}")
        elif state.get("signature"):
            incoming.append(f"   firma: {', '.join(state['signature'][:10])}")
        incoming += [f"   ej: {ex}" for ex in (state.get("examples") or [])[:3]]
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

    def _fresh_key(self, raw: str) -> str:
        """A key no canonical predicate holds: a form judged apart from every cluster that
        holds it founds another one."""
        key, n = _key("p_", raw), 1
        while key in self.index:
            n += 1
            key = _key("p_", f"{raw}#{n}")
        return key

    def _count_use(self, key: str, raw: str, usage: dict) -> None:
        """Add one document's use of `raw` to the counts of canonical predicate `key`, and
        keep its label on the member most statements use."""
        i = self.index[key]
        members = self.members[i]
        counts = self.member_counts.setdefault(key, [0] * len(members))
        counts += [0] * (len(members) - len(counts))
        n = int(usage.get("statements") or 0)
        j = next(j for j, m in enumerate(members) if _norm_key(m) == _norm_key(raw))
        counts[j] += n
        d = self.diathesis.setdefault(key, [0, 0])
        d[0] += n
        d[1] += int(usage.get("objeto") or 0)
        signature = self.signatures.setdefault(key, {})
        for item, c in (usage.get("signature") or {}).items():
            signature[item] = signature.get(item, 0) + c
        if self.label_by_use and any(counts):
            self.labels[i] = self._label_by_use(key)

    def _label_by_use(self, key: str) -> str:
        """The member most statements use (the earlier one on a tie)."""
        members = self.members[self.index[key]]
        counts = self.member_counts.get(key) or []
        return members[max(range(len(members)),
                           key=lambda j: (counts[j] if j < len(counts) else 0, -j))]

    def _commit(self, state: NormalizedPredicateState) -> dict:
        dec, raw, vec = state["decision"], state["raw"], list(state["vec"])
        own = self._own(raw)
        if dec["action"] != "match" and own is not None:
            # The judge took this use for none of the other canonical predicates (or gave no
            # usable answer): it stays in the one its form founded.
            dec = {**dec, "action": "match", "key": own,
                   "route": "judge:own" if dec["route"] == "judge:new" else dec["route"]}
        usage = dict(state.get("usage") or {})
        if not usage.get("signature") and state.get("signature"):
            usage["signature"] = {s: 1 for s in state["signature"]}
        if dec["action"] == "match":
            key = dec["key"]
            members = self.members[self.index[key]]
            new_member = _norm_key(raw) not in {_norm_key(m) for m in members}
            if new_member:
                members.append(raw)
                self._member.setdefault(_norm_key(raw), key)
                self._holding.setdefault(_norm_key(raw), set()).add(key)
                self.vectors.add(vec)
                self._row_keys.append(key)
                self.dirty.add(key)
            self._count_use(key, raw, usage)
            signature = self.signatures[key]
            self.conn.run(
                "MATCH (p:Predicate {key:$key}) SET p.signature = $signature, "
                "p.signature_counts = $signature_counts, p.label = $label, "
                "p.member_counts = $member_counts, p.n_statements = $n_statements, "
                "p.n_objeto = $n_objeto, "
                "p.members = CASE WHEN $new THEN p.members + $raw ELSE p.members END, "
                "p.member_embeddings = CASE WHEN $new "
                "THEN coalesce(p.member_embeddings, p.embedding) + $emb "
                "ELSE p.member_embeddings END",
                key=key, raw=raw, emb=vec, new=new_member,
                **self._counts_params(key),
            )
        else:
            key = self._fresh_key(raw)
            self._add_memory(key, raw, [raw], vec)
            self._count_use(key, raw, usage)
            self.conn.run(
                "MERGE (p:Predicate {key:$key}) ON CREATE SET p.id=$key, p.label=$raw, "
                "p.members=[$raw], p.embedding=$emb, p.member_embeddings=$emb, "
                "p.signature=$signature, p.signature_counts=$signature_counts, "
                "p.member_counts=$member_counts, p.n_statements=$n_statements, "
                "p.n_objeto=$n_objeto, p.created_at=$now, p.inverse_of=$inverse_of",
                key=key, raw=raw, emb=vec, now=_now(), inverse_of=dec.get("inverse_of"),
                **{k: v for k, v in self._counts_params(key).items() if k != "label"},
            )
            self.stats["created"] += 1
        for example in state.get("examples") or []:
            self._remember_example(key, example)
        self.touched.add(key)
        return {"pred_key": key, "decision": dec}

    def _counts_params(self, key: str) -> dict:
        signature = sorted(self.signatures.get(key, {}).items(), key=lambda x: -x[1])
        n_statements, n_objeto = self.diathesis.get(key, [0, 0])
        return {"signature": [s for s, _ in signature],
                "signature_counts": [c for _, c in signature],
                "member_counts": self.member_counts.get(key, []),
                "label": self.labels[self.index[key]],
                "n_statements": n_statements, "n_objeto": n_objeto}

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
              examples: Optional[List[str]] = None, usage: Optional[dict] = None):
        """Resolve one normalized predicate. `signature` is the roles and argument types it
        has in the document being loaded, `examples` statements of that document using it,
        and `usage` how many statements use it there, how many with an `objeto`, and each
        signature item's count."""
        from .aligner import _resolution

        with observation("align-predicate", self.traced,
                         input={"raw": raw, "signature": signature or [],
                                "example": " | ".join((examples or [])[:2]) or None}) as obs:
            out = self.graph.invoke(self.predicate_state(raw, vec, signature, examples, usage))
            summary = _summary(out, "pred_key")
            if out.get("vetoed"):
                summary["vetoed"] = [{"label": c["label"], "rule": c["veto"],
                                      "score": round(c["score"], 3)} for c in out["vetoed"]]
            obs.update(output=summary)
        return _resolution(out, "pred_key")

    def _definition_examples(self, key: str) -> List[str]:
        """Statements of the graph that use a canonical predicate, the most used members
        first and two of each at most."""
        rows = self.conn.run(
            "MATCH (p:Predicate {key:$key})<-[:HAS_PREDICATE]-(st:Statement) "
            "WITH st.predicate AS form, count(*) AS n, collect(st.compact)[..2] AS examples "
            "RETURN form, n, examples ORDER BY n DESC, form LIMIT 4", key=key)
        found = [ex for r in rows for ex in r.get("examples") or [] if ex]
        return found[:DEFINITION_EXAMPLES] or list(self._examples.get(key) or [])

    def redefine(self, keys: Optional[Iterable[str]] = None) -> List[str]:
        """End of load: a definition for each canonical predicate whose members changed,
        written from its members and statements that use them. The label is the member most
        statements use (`_count_use`); matching stays on the member embeddings, which do not
        change. A predicate whose call fails stays in `self.dirty`."""
        targets = [k for k in (self.dirty if keys is None else keys)
                   if k in self.index and len(self.members[self.index[k]]) > 1]
        done = []
        for key in targets:
            members = self.members[self.index[key]]
            counts = self.member_counts.get(key) or [0] * len(members)
            listed = "\n".join(f"- {m} ({c})" for m, c in zip(members, counts))
            examples = self._definition_examples(key)
            if examples:
                listed += "\n\nEJEMPLOS:\n" + "\n".join(f"- {ex}" for ex in examples)
            answer, error = _ask(
                self.client, self.judge_model,
                [{"role": "system", "content": DEFINITION_SYSTEM},
                 {"role": "user", "content": "PREDICADOS:\n" + listed}],
                CanonicalDefinition,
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
                key=key, label=self.labels[self.index[key]], definition=answer.definition,
                n=len(members))
            self.stats["redefined"] += 1
            done.append(key)
        self.dirty.difference_update(done)
        return done


# --------------------------------------------------------------------------------------
# The same corrections for triples (plan, section 10)
# --------------------------------------------------------------------------------------

RAW_JUDGE_SYSTEM = _NORMALIZED_JUDGE_V3.replace(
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
    founder_only = False
    label_by_use = False

    def __init__(self, conn, client, judge_model: str, embed_model: str,
                 low: float = 0.55, k: int = 5, traced: bool = False):
        super().__init__(conn, client, judge_model, embed_model, low=low, k=k, traced=traced)

    def redefine(self, keys: Optional[Iterable[str]] = None) -> List[str]:
        """End of load: a label and a definition for each canonical predicate whose members
        changed, written by the judge model, as the triple builds had it. Matching stays on
        the member embeddings."""
        targets = [k for k in (self.dirty if keys is None else keys)
                   if k in self.index and len(self.members[self.index[k]]) > 1]
        done = []
        for key in targets:
            members = self.members[self.index[key]]
            answer, error = _ask(
                self.client, self.judge_model,
                [{"role": "system", "content": LABEL_SYSTEM},
                 {"role": "user",
                  "content": "PREDICADOS:\n" + "\n".join(f"- {m}" for m in members)}],
                CanonicalLabel,
                call_kwargs(self.traced, "predicate-redefine", key=key, n_members=len(members)),
                self.tokens)
            if error:
                self.stats["redefine_errors"] += 1
                continue
            self.conn.run(
                "MATCH (p:Predicate {key:$key}) SET p.label=$label, p.definition=$definition, "
                "p.defined_members=$n",
                key=key, label=answer.label, definition=answer.definition, n=len(members))
            self.labels[self.index[key]] = answer.label
            self.stats["redefined"] += 1
            done.append(key)
        self.dirty.difference_update(done)
        return done

    def align(self, raw: str, vec, subject: Optional[tuple] = None,
              obj: Optional[tuple] = None, sentence: str = "") -> Resolution:
        signature = [f"sujeto→{subject[1]}"] if subject else []
        signature += [f"objeto→{obj[1]}"] if subject and obj else []
        examples = [_render_example(subject, raw, obj)] if subject else []
        return NormalizedPredicateAligner.align(self, raw, vec, signature, examples)
