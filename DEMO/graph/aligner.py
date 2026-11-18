"""Step 2b: inductive entity alignment as a LangGraph state machine.

For each incoming entity mention the flow is: an exact lookup of names already resolved ->
otherwise retrieve nearest existing entities (cosine over an in-memory working set) -> if the
nearest is below the `low` threshold, create a new entity; otherwise an LLM judge decides
match-vs-new (seeing candidate sample statements to separate homonyms) -> commit (reuse an
existing entity or create a new one).

Similarity alone never merges. An automatic match above a high threshold was tried and
removed: embeddings barely register the one token that tells two names apart ("medalla de
bronce" vs "medalla de plata", 0.95; "nombra" vs "es nombrado", 0.91), and in build-01 that
shortcut saved 17 judge calls out of ~350 while producing two of its contradictions.

Every decision carries a `route` saying how it was reached -- exact, judge:match,
judge:new, judge:inverse (predicates), judge:invalid-key, judge:error, new:below-threshold,
new:empty-graph -- so any merge in the graph can be explained after the fact.

A judge call that fails never aborts a load and never merges: the mention becomes a new node
with route judge:error and the failure as its reason (see `_ask`).

Known limitation, by design: an identical full name with the same type is taken to be the
same entity without asking the judge (exact route). Homonyms that share their complete
canonical name are therefore merged. The judge arbitrates non-identical names and type
conflicts only; sending every repeated name to it would cost a call per mention of an
article's own subject.

The working set is loaded from Neo4j at construction and grown as new entities are created,
so matching is correct and online within a load (no vector-index lag). Embeddings are still
stored on the nodes and a native Neo4j vector index is created for ad-hoc queries / scale.
"""

from __future__ import annotations

import contextvars
import hashlib
import json
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Dict, Iterable, List, Literal, NamedTuple, Optional, TypedDict

import numpy as np
from pydantic import BaseModel, Field
from langgraph.graph import END, START, StateGraph

from extraction.calls import structured_call
from extraction.tracing import call_kwargs, observation

# A judge or redefinition answer is a key and a sentence: around 100 tokens, 150 at most in
# the builds so far. The cap is what bounds a runaway generation, which the open-weight
# judges do produce (in build-deepinfra-01, about one predicate-judge call in seven filled
# the model-wide 8192-token limit). Each failed call is asked once more before giving up.
JUDGE_MAX_TOKENS = 1024
# A judge answers a few hundred tokens in seconds. A request left hanging by a dropped
# connection would otherwise wait the client's default 600 s before its retry; in one
# load on an unsteady network that made single documents take 15 minutes.
JUDGE_TIMEOUT = 120
JUDGE_ATTEMPTS = 2


def _norm_key(name: str) -> str:
    return " ".join(name.split()).casefold()


def _key(prefix: str, text: str) -> str:
    return prefix + hashlib.sha1(_norm_key(text).encode("utf-8")).hexdigest()[:12]


def _unit(v) -> np.ndarray:
    a = np.asarray(v, dtype=np.float32)
    n = np.linalg.norm(a)
    return a / n if n else a


class _Vectors:
    """The working set's unit vectors, one row per node, in a matrix that doubles as it fills.

    Stacking a new row onto the matrix for every node created copied the whole matrix each
    time, which is quadratic over a load; invisible at a few hundred entities, not at the
    corpus.
    """

    def __init__(self) -> None:
        self._m: Optional[np.ndarray] = None
        self.n = 0

    def add(self, v) -> None:
        v = _unit(v)
        if self._m is None:
            self._m = np.empty((64, v.size), dtype=np.float32)
        elif self.n == len(self._m):
            self._m = np.concatenate([self._m, np.empty_like(self._m)])
        self._m[self.n] = v
        self.n += 1

    def replace(self, i: int, v) -> None:
        self._m[i] = _unit(v)

    def similarities(self, v) -> np.ndarray:
        """Cosine of `v` against every row (rows and `v` are unit-normalized)."""
        return self._m[: self.n] @ _unit(v)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _add_usage(tokens: dict, u) -> None:
    if not u:
        return
    tokens["prompt"] += getattr(u, "prompt_tokens", 0) or 0
    tokens["completion"] += getattr(u, "completion_tokens", 0) or 0
    det = getattr(u, "prompt_tokens_details", None)
    if det is not None:
        tokens["cached"] += getattr(det, "cached_tokens", 0) or 0


class EndpointUnreachable(RuntimeError):
    """The model endpoint did not serve a judge call: no connection, a timeout, rate limits
    or server errors past the client's retries, or the key or balance refused. That is not a
    judgment, and recording it as one (`judge:error`, a new node) during an outage would
    quietly split entities; it stops the document instead, and load.py tries it again."""


# How `structured_call` names the exception of an API failure that is the endpoint's, not
# the call's (a 400 or 422 is the call's: the judgment fails and is recorded).
_ENDPOINT_FAILURES = ("APIConnectionError", "APITimeoutError", "AuthenticationError",
                      "PermissionDeniedError", "RateLimitError", "InternalServerError")


def _endpoint_failure(failure) -> bool:
    detail = failure.detail or ""
    return failure.error == "api_error" and (detail.startswith(_ENDPOINT_FAILURES)
                                             or "Error code: 402" in detail)


def _ask_detached(client, model: str, messages: list, response_format: type,
                  extra: dict) -> tuple:
    """`_ask` with its own token count: `(answer, error, tokens)`. Safe to run in a thread.
    Raises `EndpointUnreachable` when the last attempt failed for the endpoint's reasons."""
    tokens = {"prompt": 0, "completion": 0, "cached": 0}
    error, failure = "no attempt made", None
    for _ in range(JUDGE_ATTEMPTS):
        answer, usage, failure = structured_call(
            client, model, messages, response_format, units=[],
            extra={"max_tokens": JUDGE_MAX_TOKENS, "timeout": JUDGE_TIMEOUT, **extra})
        _add_usage(tokens, usage)
        if failure is None:
            return answer, None, tokens
        error = f"{failure.error}: {' '.join((failure.detail or '').split())[:300]}"
    if failure is not None and _endpoint_failure(failure):
        raise EndpointUnreachable(error)
    return None, error, tokens


def _ask(client, model: str, messages: list, response_format: type, extra: dict,
         tokens: dict, ahead: Optional["JudgeLookahead"] = None) -> tuple:
    """One judge or redefinition call that cannot take the load down with it.

    Returns `(answer, error)`, exactly one of them set. These calls used to go straight to
    the client, so a truncated answer or an API error raised out of the load in the middle
    of a document: its entities were already written, its statements were not, and the
    predicates waiting for redefinition were forgotten.

    With `ahead`, a call identical to one sent ahead takes that answer (`JudgeLookahead`).
    """
    taken = ahead.take(model, messages, response_format) if ahead is not None else None
    answer, error, used = taken or _ask_detached(client, model, messages, response_format,
                                                 extra)
    for k, v in used.items():
        tokens[k] = tokens.get(k, 0) + v
    return answer, error


class JudgeLookahead:
    """Judge calls sent ahead of an aligner's sequential flow, so that they run concurrently.

    Alignment is sequential: each decision is taken against the graph as the earlier ones
    left it, and the judge's answer is most of the time a load takes. Before going through a
    document's entries (or predicates) one by one, the loader has the aligner compute each
    one's retrieval and judge prompt against the graph as it stands, and send those calls
    together. The flow then runs as before, and a judge call identical to one sent ahead
    (same model, messages and answer format) takes that answer instead of asking again. When
    an earlier item of the document changed what a later one is shown -- a candidate gained
    an alias or a member -- the later prompt differs and is asked anew, so the decisions are
    those of the sequential load. Answers sent ahead and never taken are counted in the
    tokens all the same (`settle`).
    """

    def __init__(self, workers: int):
        self.workers = max(1, workers)
        self.pool = ThreadPoolExecutor(max_workers=self.workers)
        self.pending: Dict[str, Future] = {}
        self.sent = self.taken = self.unused = 0

    @staticmethod
    def _key(model: str, messages: list, response_format: type) -> str:
        text = json.dumps([model, messages, response_format.__name__], ensure_ascii=False,
                          sort_keys=True)
        return hashlib.sha1(text.encode("utf-8")).hexdigest()

    def send(self, client, model: str, messages: list, response_format: type,
             extra: dict) -> None:
        key = self._key(model, messages, response_format)
        if key not in self.pending:
            # Each call runs in a copy of the caller's context, so a traced generation is
            # recorded under the document being loaded.
            context = contextvars.copy_context()
            self.pending[key] = self.pool.submit(context.run, _ask_detached, client, model,
                                                 messages, response_format, extra)
            self.sent += 1

    def take(self, model: str, messages: list, response_format: type) -> Optional[tuple]:
        future = self.pending.pop(self._key(model, messages, response_format), None)
        if future is None:
            return None
        self.taken += 1
        return future.result()

    def settle(self, tokens: dict) -> None:
        """Wait for the answers sent ahead and never taken, and count their tokens. One whose
        call failed is dropped: nothing took it, so nothing was decided on it."""
        for future in self.pending.values():
            try:
                used = future.result()[2]
            except Exception:
                used = {}
            for k, v in used.items():
                tokens[k] = tokens.get(k, 0) + v
            self.unused += 1
        self.pending.clear()

    def close(self) -> None:
        self.pool.shutdown(wait=True)


def _failed_judgment(error: str) -> dict:
    """The decision when the judge gave no usable answer: a new node, never a merge."""
    return {"action": "create", "route": "judge:error", "reason": error}


def _summary(out: dict, key_field: str) -> dict:
    """What a trace should show about one alignment decision: how it was reached, where it
    landed, why (when a judge was asked), and the nearest candidates it was weighed against.
    """
    d = out["decision"]
    summary = {"route": d["route"], "key": out[key_field]}
    for field in ("reason", "invalid_key", "inverse_of"):
        if field in d:
            summary[field] = d[field]
    summary["candidates"] = [
        {"key": c["key"], "name": c.get("name") or c.get("label"),
         "type": c.get("type"), "score": round(c["score"], 3)}
        for c in (out.get("candidates") or [])[:3]
    ]
    return summary


class Resolution(NamedTuple):
    """Where a mention landed and how: the node's key, the route that decided it, and the
    similarity of the candidate it was merged into -- or of the nearest one, when a new node
    was created. No score for exact hits and an empty graph, which compare nothing."""

    key: str
    route: str
    score: Optional[float]


def _resolution(out: dict, key_field: str) -> Resolution:
    d, cands = out["decision"], out.get("candidates") or []
    if d["action"] == "match":
        score = next((c["score"] for c in cands if c["key"] == d["key"]), None)
    else:
        score = cands[0]["score"] if cands else None
    return Resolution(out[key_field], d["route"], None if score is None else round(score, 4))


def _judge_decision(answer, cands: list) -> dict:
    """Turn a judge's answer into a decision, keeping its reason.

    A key the judge invents (not among the candidates it was shown) is not trusted as a
    match; it is recorded as its own route rather than silently read as "new".
    """
    reason = answer.reason if answer is not None else "(no parsable answer)"
    if answer is not None and answer.match_key is not None:
        if answer.match_key in {c["key"] for c in cands}:
            return {"action": "match", "key": answer.match_key,
                    "route": "judge:match", "reason": reason}
        return {"action": "create", "route": "judge:invalid-key", "reason": reason,
                "invalid_key": answer.match_key}
    return {"action": "create", "route": "judge:new", "reason": reason}


def _pred_judge_decision(answer, cands: list) -> dict:
    """`_judge_decision` for predicates, which can also be the inverse of a candidate.

    An inverse is the same relation with subject and object swapped ("iniciada por" against
    "inició"). Merging it as a plain match reverses every statement it lands on, which is how
    build-01 came to say that Ríos lost the 1941 internal election to González Videla. For
    now an inverse becomes a predicate of its own, exactly like a new one, and keeps the key
    it inverts in `inverse_of`: whether to later merge it with subject and object swapped is
    an open modelling decision, and with the link stored it can be applied without asking
    the judge again.
    """
    if answer is not None and answer.relation == "inverse" and answer.match_key is not None:
        if answer.match_key in {c["key"] for c in cands}:
            return {"action": "create", "route": "judge:inverse", "reason": answer.reason,
                    "inverse_of": answer.match_key}
        return {"action": "create", "route": "judge:invalid-key", "reason": answer.reason,
                "invalid_key": answer.match_key}
    if answer is not None and answer.relation == "none":
        answer = answer.model_copy(update={"match_key": None})
    return _judge_decision(answer, cands)


class JudgeDecision(BaseModel):
    match_key: Optional[str] = Field(
        description="Key of the candidate that is the SAME real-world entity as the incoming "
                    "one, or null if none match (i.e. it is a new entity)."
    )
    reason: str = Field(description="Brief justification.")


class AlignState(TypedDict, total=False):
    name: str
    etype: str
    surface: str
    sentence: str
    notes: str
    vec: list
    candidates: list
    decision: dict
    entity_key: str


JUDGE_SYSTEM = """\
Decides si una ENTIDAD ENTRANTE es la MISMA entidad del mundo real que alguno de los
CANDIDATOS de un grafo de conocimiento histórico. Devuelve match_key SOLO si es claramente
la misma entidad —admitiendo variantes de nombre, siglas, y formas más o menos completas
(p. ej. "CORFO" = "Corporación de Fomento a la Producción")—. Si ninguno corresponde,
devuelve match_key=null (entidad nueva). Usa el tipo y los ejemplos de afirmaciones para
distinguir homónimos (personas, lugares o instituciones distintas con nombre parecido)."""


class EntityAligner:
    def __init__(self, conn, client, judge_model: str,
                 low: float = 0.50, k: int = 5, traced: bool = False):
        self.conn = conn
        self.client = client
        self.judge_model = judge_model
        self.traced = traced
        self.low, self.k = low, k
        self.keys: List[str] = []
        self._keyset: set = set()
        self.names: List[str] = []
        self.types: List[str] = []
        self.vectors = _Vectors()  # row i is the embedding of keys[i]
        # Names already resolved, as (normalized name, type) -> key. A name two entities
        # share is a known homonym: it leaves the map and goes to the judge from then on.
        self._alias: dict = {}
        self._ambiguous: set = set()
        self.stats = {"exact": 0, "created": 0, "judged": 0, "judge_matched": 0,
                      "judge_errors": 0}
        self.tokens = {"prompt": 0, "completion": 0, "cached": 0}
        self._load_existing()
        self.graph = self._build_graph()

    # ---- in-memory working set ----
    def _load_existing(self) -> None:
        rows = self.conn.run(
            "MATCH (e:Entity) WHERE e.embedding IS NOT NULL "
            "RETURN e.key AS key, e.canonical_name AS name, e.type AS type, "
            "e.embedding AS emb, e.aliases AS aliases, e.typed_aliases AS typed"
        )
        for r in rows:
            self._add_memory(r["key"], r["name"], r["type"], r["emb"])
            if r.get("typed"):
                for entry in r["typed"]:
                    etype, _, alias = entry.partition("|")
                    self._register_alias(alias, etype, r["key"])
            else:  # a graph written before typed aliases existed
                for alias in r["aliases"] or []:
                    self._register_alias(alias, r["type"], r["key"])

    def _add_memory(self, key: str, name: str, etype: str, emb) -> None:
        self.vectors.add(emb)
        self.keys.append(key)
        self._keyset.add(key)
        self.names.append(name)
        self.types.append(etype)
        self._register_alias(name, etype, key)

    def _register_alias(self, name: str, etype: str, key: str) -> None:
        """Remember that `name`, as `etype`, resolved to `key`.

        Without this a merged name is compared by embedding against the entity's *original*
        name on every later mention -- "CORFO" against "Corporación de Fomento a la
        Producción" scores around 0.6 and goes back to the judge, which costs a call and can
        decide differently the second time.
        """
        # A name can only come to be held by two entities through data written outside this
        # aligner (an older graph, a manual edit); alignment itself resolves an identical
        # name to the first holder. Such a name is set aside and sent to the judge.
        k = (_norm_key(name), etype)
        if k in self._ambiguous:
            return
        held = self._alias.get(k)
        if held is None:
            self._alias[k] = key
        elif held != key:
            del self._alias[k]
            self._ambiguous.add(k)

    def _candidates(self, vec) -> list:
        if not self.keys:
            return []
        sims = self.vectors.similarities(vec)
        order = np.argsort(-sims)[: self.k]
        return [
            {"key": self.keys[i], "name": self.names[i],
             "type": self.types[i], "score": float(sims[i])}
            for i in order
        ]

    def _samples(self, keys: List[str]) -> dict:
        if not keys:
            return {}
        rows = self.conn.run(
            # OPTIONAL on the object: a mandatory MATCH would drop every intransitive
            # statement, hiding exactly the birth/death facts that identify a person.
            "MATCH (e:Entity)<-[:SUBJECT|OBJECT]-(st:Statement) WHERE e.key IN $keys "
            "MATCH (st)-[:SUBJECT]->(s2) "
            "OPTIONAL MATCH (st)-[:OBJECT]->(o2) "
            "RETURN e.key AS key, collect(DISTINCT (s2.canonical_name+' — '+st.predicate_raw+"
            "CASE WHEN o2 IS NULL THEN '' ELSE ' — '+o2.canonical_name END))[..3] AS ex",
            keys=keys,
        )
        return {r["key"]: r["ex"] for r in rows}

    # ---- graph nodes ----
    def _retrieve(self, state: AlignState) -> dict:
        known = self._alias.get((_norm_key(state["name"]), state["etype"]))
        if known is not None:
            self.stats["exact"] += 1
            return {"candidates": [],
                    "decision": {"action": "match", "key": known, "route": "exact"}}
        cands = self._candidates(state["vec"])
        decision = None
        if not cands:
            decision = {"action": "create", "route": "new:empty-graph"}
        elif cands[0]["score"] < self.low:
            decision = {"action": "create", "route": "new:below-threshold"}
        return {"candidates": cands, "decision": decision}

    def _route(self, state: AlignState) -> str:
        return "commit" if state.get("decision") else "judge"

    def _judge(self, state: AlignState) -> dict:
        cands = state["candidates"]
        samples = self._samples([c["key"] for c in cands])
        lines = []
        for c in cands:
            ex = " | ".join(samples.get(c["key"], [])) or "(sin afirmaciones)"
            lines.append(
                f"- key={c['key']} · name={c['name']} · type={c['type']} · sim={c['score']:.2f} · ej: {ex}"
            )
        ctx = ""
        if state.get("sentence"):
            ctx += f"\n  oración: «{state['sentence']}»"
        if state.get("notes"):
            ctx += f"\n  notas: {state['notes']}"
        mention = state.get("surface") or "(implícita: recuperada del contexto)"
        user = (
            # Explicit about an elided mention rather than showing the judge a blank.
            f"ENTIDAD ENTRANTE:\n  name: {state['name']}\n  type: {state['etype']}\n"
            f"  mención: {mention}{ctx}\n\nCANDIDATOS:\n" + "\n".join(lines)
            + "\n\n¿Con cuál candidato corresponde (match_key), si alguno?"
        )
        messages = [
            {"role": "system", "content": JUDGE_SYSTEM},
            {"role": "user", "content": user},
        ]
        # No temperature: every model applies its own default.
        answer, error = _ask(
            self.client, self.judge_model, messages, JudgeDecision,
            call_kwargs(self.traced, "entity-judge", incoming=state["name"],
                        type=state["etype"], top_score=round(cands[0]["score"], 3)),
            self.tokens)
        self.stats["judged"] += 1
        if error:
            self.stats["judge_errors"] += 1
            return {"decision": _failed_judgment(error)}
        decision = _judge_decision(answer, cands)
        if decision["route"] == "judge:match":
            self.stats["judge_matched"] += 1
        return {"decision": decision}

    def _commit(self, state: AlignState) -> dict:
        dec = state["decision"]
        if dec["action"] == "match":
            key = dec["key"]
            if dec["route"] != "exact":  # an exact hit is already an alias of `key`
                # `aliases` is the plain list for display; `typed_aliases` is what lets a later
                # run remember this decision. A mention can be merged into an entity of
                # another type (an ORG mention into an EVENT); stored without its type, it
                # would be reloaded under the entity's type, miss the lookup, and go back to
                # the judge -- which can answer differently, splitting a re-run's statements.
                self.conn.run(
                    "MATCH (e:Entity {key:$key}) SET "
                    "e.aliases = CASE WHEN $name IN e.aliases THEN e.aliases "
                    "ELSE e.aliases + $name END, "
                    "e.typed_aliases = CASE WHEN $typed IN coalesce(e.typed_aliases, []) "
                    "THEN e.typed_aliases ELSE coalesce(e.typed_aliases, []) + $typed END",
                    key=key, name=state["name"], typed=f"{state['etype']}|{state['name']}",
                )
                self._register_alias(state["name"], state["etype"], key)
            return {"entity_key": key}
        key = self._fresh_key(state["name"], state["etype"])
        self.conn.run(
            "MERGE (e:Entity {key:$key}) ON CREATE SET e.id=$key, e.canonical_name=$name, "
            "e.type=$etype, e.aliases=[$name], e.typed_aliases=[$typed], "
            "e.embedding=$emb, e.created_at=$now",
            key=key, name=state["name"], etype=state["etype"],
            typed=f"{state['etype']}|{state['name']}", emb=list(state["vec"]), now=_now(),
        )
        self._add_memory(key, state["name"], state["etype"], state["vec"])
        self.stats["created"] += 1
        return {"entity_key": key}

    def _fresh_key(self, name: str, etype: str) -> str:
        """A key no existing entity holds.

        Seeded from name+type so the same entity met again in a later load lands on the
        same key. Hashing the name alone meant that when the judge ruled an incoming
        mention a *different* real-world entity, `MERGE` silently found the existing node
        and `ON CREATE SET` never fired -- collapsing the two and discarding the verdict.
        The discriminator keeps genuine homonyms apart.
        """
        base = f"{name}|{etype}"
        key = _key("e_", base)
        n = 1
        while key in self._keyset:
            n += 1
            key = _key("e_", f"{base}#{n}")
        return key

    def _build_graph(self):
        b = StateGraph(AlignState)
        b.add_node("retrieve", self._retrieve)
        b.add_node("judge", self._judge)
        b.add_node("commit", self._commit)
        b.add_edge(START, "retrieve")
        b.add_conditional_edges("retrieve", self._route,
                                {"judge": "judge", "commit": "commit"})
        b.add_edge("judge", "commit")
        b.add_edge("commit", END)
        return b.compile()

    def align(self, name: str, etype: str, surface: str, vec,
              sentence: str = "", notes: Optional[str] = None) -> Resolution:
        with observation("align-entity", self.traced,
                         input={"name": name, "type": etype, "surface": surface or None,
                                "sentence": sentence}) as obs:
            out = self.graph.invoke(
                {"name": name, "etype": etype, "surface": surface, "vec": vec,
                 "sentence": sentence, "notes": notes or ""}
            )
            obs.update(output=_summary(out, "entity_key"))
        return _resolution(out, "entity_key")


# ======================================================================================
# Step 2c: predicate normalization (inductive canonical predicate vocabulary)
# ======================================================================================


class PredJudgeDecision(BaseModel):
    relation: Literal["same", "inverse", "none"] = Field(
        description="'same': a candidate expresses the same relation with subject and object "
                    "in the same roles. 'inverse': the same relation with subject and object "
                    "swapped (active vs passive voice, or converses). 'none': no candidate "
                    "expresses this relation."
    )
    match_key: Optional[str] = Field(
        description="Key of the candidate meant by 'same' or 'inverse'; null for 'none'."
    )
    reason: str = Field(description="Brief justification.")


class CanonicalDef(BaseModel):
    label: str = Field(
        description="Concise canonical predicate in the infinitive covering the WHOLE set."
    )
    definition: str = Field(description="One-line definition of the relation.")


class PredAlignState(TypedDict, total=False):
    raw: str
    vec: list
    example: str
    sentence: str
    candidates: list
    decision: dict
    pred_key: str


def _render_example(subject: tuple, raw: str, obj: Optional[tuple]) -> str:
    """One statement as the predicate judge sees it: "Name (TYPE) — predicate — Name (TYPE)"."""
    tail = f"{obj[0]} ({obj[1]})" if obj else "(sin objeto)"
    return f"{subject[0]} ({subject[1]}) — {raw} — {tail}"


PRED_JUDGE_SYSTEM = """\
Decides si un PREDICADO ENTRANTE (una relación expresada en texto) expresa la misma relación
que alguno de los PREDICADOS CANÓNICOS de un grafo de conocimiento, y en qué dirección.
Responde relation:
- "same": significan lo mismo con sujeto y objeto en los mismos papeles, admitiendo variantes
  de redacción, tiempo verbal o forma ("asumió como" = "asume como"). match_key = ese candidato.
- "inverse": la misma relación con sujeto y objeto intercambiados: voz activa frente a pasiva
  ("derrotó a" / "fue derrotado por", "inició" / "iniciada por") o conversas ("padre de" /
  "hijo de"). match_key = ese candidato.
- "none": ningún candidato expresa la misma relación; las relaciones distintas u opuestas no
  son la misma ("nació en" / "murió en"). match_key = null."""

REDEFINE_SYSTEM = """\
Te dan un conjunto de predicados en bruto que fueron agrupados como la MISMA relación. Da UNA
etiqueta canónica concisa en infinitivo que cubra a TODO el conjunto sin sesgarte a un solo
miembro (p. ej. {"fue nombrado","es nombrado","fue designado como"} -> "ser nombrado en un
cargo"), y una definición breve de la relación."""


class PredicateAligner:
    def __init__(self, conn, client, judge_model: str, embed_model: str,
                 low: float = 0.55, k: int = 5, traced: bool = False):
        self.conn = conn
        self.client = client
        self.judge_model = judge_model
        self.traced = traced
        self.embed_model = embed_model
        self.low, self.k = low, k
        self.keys: List[str] = []
        self.index: dict = {}          # key -> row in keys/labels/members
        self.labels: List[str] = []
        self.members: List[list] = []
        self.vectors = _Vectors()  # row i is the embedding of keys[i]
        # Referenced by this load, and (subset) those whose member set actually changed.
        self.touched: set = set()
        self.dirty: set = set()
        # Raw forms already resolved: normalized raw -> key. Needed because redefinition
        # replaces a predicate's embedding with its new label's, after which a raw form merged
        # into it earlier can score below the threshold and be split off on a later load.
        self._member: dict = {}
        # Example statements per predicate key, for the judge. Kept here because a document's
        # statements are written only after all of its mentions are aligned, so a predicate
        # created earlier in the same load has none in the database yet.
        self._examples: dict = {}
        self.stats = {"exact": 0, "created": 0, "judged": 0, "judge_matched": 0,
                      "judge_inverse": 0, "judge_errors": 0, "redefined": 0,
                      "redefine_errors": 0}
        self.tokens = {"prompt": 0, "completion": 0, "cached": 0}
        self._load_existing()
        self.graph = self._build_graph()

    def _load_existing(self) -> None:
        rows = self.conn.run(
            "MATCH (p:Predicate) WHERE p.embedding IS NOT NULL "
            "RETURN p.key AS key, p.label AS label, p.members AS members, p.embedding AS emb"
        )
        for r in rows:
            self._add_memory(r["key"], r["label"], r["members"] or [], r["emb"])

    def _add_memory(self, key: str, label: str, members: list, emb) -> None:
        self.vectors.add(emb)
        self.index[key] = len(self.keys)
        self.keys.append(key)
        self.labels.append(label)
        self.members.append(list(members))
        for m in members:
            self._member.setdefault(_norm_key(m), key)

    def _candidates(self, vec) -> list:
        if not self.keys:
            return []
        sims = self.vectors.similarities(vec)
        order = np.argsort(-sims)[: self.k]
        return [
            {"key": self.keys[i], "label": self.labels[i],
             "members": self.members[i], "score": float(sims[i])}
            for i in order
        ]

    def _retrieve(self, state: PredAlignState) -> dict:
        known = self._member.get(_norm_key(state["raw"]))
        if known is not None:
            self.stats["exact"] += 1
            return {"candidates": [],
                    "decision": {"action": "match", "key": known, "route": "exact"}}
        cands = self._candidates(state["vec"])
        decision = None
        if not cands:
            decision = {"action": "create", "route": "new:empty-graph"}
        elif cands[0]["score"] < self.low:
            decision = {"action": "create", "route": "new:below-threshold"}
        return {"candidates": cands, "decision": decision}

    def _route(self, state: PredAlignState) -> str:
        return "commit" if state.get("decision") else "judge"

    def _samples(self, keys: List[str]) -> dict:
        """Up to two example statements per predicate: this load's first, then the database."""
        out = {k: self._examples[k] for k in keys if self._examples.get(k)}
        missing = [k for k in keys if k not in out]
        if missing:
            rows = self.conn.run(
                "MATCH (p:Predicate)<-[:HAS_PREDICATE]-(st:Statement)-[:SUBJECT]->(s) "
                "WHERE p.key IN $keys "
                "OPTIONAL MATCH (st)-[:OBJECT]->(o) "
                "RETURN p.key AS key, collect(s.canonical_name+' ('+s.type+') — '+"
                "st.predicate_raw+' — '+CASE WHEN o IS NULL THEN '(sin objeto)' "
                "ELSE o.canonical_name+' ('+o.type+')' END)[..2] AS ex",
                keys=missing,
            )
            out.update({r["key"]: r["ex"] for r in rows})
        return out

    def _judge(self, state: PredAlignState) -> dict:
        # The arguments are what tell "es nombrado ministro de" (the ministry) from "es
        # nombrado ministro ... por" (who appointed), and an active form from its passive.
        cands = state["candidates"]
        samples = self._samples([c["key"] for c in cands])
        lines = []
        for c in cands:
            lines.append(
                f"- key={c['key']} · canónico='{c['label']}' · sim={c['score']:.2f} · "
                f"variantes: {'; '.join(c['members'][:4])}"
            )
            lines += [f"    ej: {ex}" for ex in samples.get(c["key"], [])]
        incoming = f'PREDICADO ENTRANTE: "{state["raw"]}"'
        if state.get("example"):
            incoming += f"\n  en: {state['example']}"
        if state.get("sentence"):
            incoming += f"\n  oración: «{state['sentence']}»"
        user = (
            incoming + "\n\nPREDICADOS CANÓNICOS:\n" + "\n".join(lines)
            + "\n\n¿Expresa la misma relación que algún candidato, y en qué dirección "
              "(relation, match_key)?"
        )
        messages = [
            {"role": "system", "content": PRED_JUDGE_SYSTEM},
            {"role": "user", "content": user},
        ]
        # No temperature: every model applies its own default.
        answer, error = _ask(
            self.client, self.judge_model, messages, PredJudgeDecision,
            call_kwargs(self.traced, "predicate-judge", incoming=state["raw"],
                        top_score=round(cands[0]["score"], 3)),
            self.tokens)
        self.stats["judged"] += 1
        if error:
            self.stats["judge_errors"] += 1
            return {"decision": _failed_judgment(error)}
        decision = _pred_judge_decision(answer, cands)
        if decision["route"] == "judge:match":
            self.stats["judge_matched"] += 1
        elif decision["route"] == "judge:inverse":
            self.stats["judge_inverse"] += 1
        return {"decision": decision}

    def _remember_example(self, key: str, example: Optional[str]) -> None:
        held = self._examples.setdefault(key, [])
        if example and example not in held and len(held) < 2:
            held.append(example)

    def _commit(self, state: PredAlignState) -> dict:
        dec, raw = state["decision"], state["raw"]
        if dec["action"] == "match":
            key = dec["key"]
            self._remember_example(key, state.get("example"))
            self.touched.add(key)
            members = self.members[self.index[key]]
            if raw not in members:
                members.append(raw)
                # Only a genuinely new form changes what the label must cover; a case or
                # spacing variant of a known member does not warrant a redefinition call.
                if _norm_key(raw) not in self._member:
                    self.dirty.add(key)
                self._member.setdefault(_norm_key(raw), key)
                self.conn.run(
                    "MATCH (p:Predicate {key:$key}) SET p.members = "
                    "CASE WHEN $raw IN p.members THEN p.members ELSE p.members + $raw END",
                    key=key, raw=raw,
                )
            return {"pred_key": key}
        key = _key("p_", raw)
        self.conn.run(
            "MERGE (p:Predicate {key:$key}) ON CREATE SET p.id=$key, p.label=$raw, "
            "p.members=[$raw], p.embedding=$emb, p.created_at=$now, "
            "p.inverse_of=$inverse_of",
            key=key, raw=raw, emb=list(state["vec"]), now=_now(),
            inverse_of=dec.get("inverse_of"),
        )
        self._add_memory(key, raw, [raw], state["vec"])
        self._remember_example(key, state.get("example"))
        self.touched.add(key)
        self.stats["created"] += 1
        return {"pred_key": key}

    def _build_graph(self):
        b = StateGraph(PredAlignState)
        b.add_node("retrieve", self._retrieve)
        b.add_node("judge", self._judge)
        b.add_node("commit", self._commit)
        b.add_edge(START, "retrieve")
        b.add_conditional_edges("retrieve", self._route,
                                {"judge": "judge", "commit": "commit"})
        b.add_edge("judge", "commit")
        b.add_edge("commit", END)
        return b.compile()

    def align(self, raw: str, vec, subject: Optional[tuple] = None,
              obj: Optional[tuple] = None, sentence: str = "") -> Resolution:
        """Resolve one raw predicate. `subject` and `obj` are the statement's (name, type)
        pairs, shown to the judge along with `sentence`; `obj` is None when intransitive."""
        example = _render_example(subject, raw, obj) if subject else ""
        with observation("align-predicate", self.traced,
                         input={"raw": raw, "example": example or None}) as obs:
            out = self.graph.invoke({"raw": raw, "vec": vec, "example": example,
                                     "sentence": sentence})
            obs.update(output=_summary(out, "pred_key"))
        return _resolution(out, "pred_key")

    def pending_redefinitions(self) -> set:
        """Canonical predicates whose label no redefinition covers: several members and no
        definition, or other members than when it was defined (or no record of how many: a
        definition written before `defined_members` existed). A load interrupted before its
        redefinition pass leaves them; the next load adds them to `self.dirty`."""
        rows = self.conn.run(
            "MATCH (p:Predicate) WHERE size(p.members) > 1 AND (p.definition IS NULL OR "
            "p.defined_members IS NULL OR p.defined_members <> size(p.members)) "
            "RETURN p.key AS key")
        return {r["key"] for r in rows}

    def redefine(self, keys: Optional[Iterable[str]] = None) -> List[str]:
        """End-of-load: recompute a canonical's label/definition from its WHOLE member set
        (bias-minimizing), then re-embed the new label. Returns the keys redefined.

        Scoped by default to predicates whose member set actually changed during this load
        (`self.dirty`). Redefining the entire vocabulary on every load costs one LLM call
        plus one embedding per multi-member canonical *per load*, so ingesting a corpus
        article-by-article would spend far more on re-deriving unchanged labels than on the
        extraction itself. Pass `keys=self.keys` to force a full pass.

        A predicate whose call fails keeps its label and stays in `self.dirty`.
        """
        from .embeddings import embed_texts

        targets = list(self.dirty if keys is None else keys)
        if not targets:
            return []
        rows = self.conn.run(
            "MATCH (p:Predicate) WHERE p.key IN $keys AND size(p.members) > 1 "
            "RETURN p.key AS key, p.members AS members",
            keys=targets,
        )
        new: dict = {}
        for r in rows:
            user = "PREDICADOS EN BRUTO:\n" + "\n".join(f"- {m}" for m in r["members"])
            messages = [
                {"role": "system", "content": REDEFINE_SYSTEM},
                {"role": "user", "content": user},
            ]
            # No temperature: every model applies its own default.
            d, error = _ask(
                self.client, self.judge_model, messages, CanonicalDef,
                call_kwargs(self.traced, "predicate-redefine", key=r["key"],
                            n_members=len(r["members"])),
                self.tokens)
            if error:
                self.stats["redefine_errors"] += 1
                continue
            new[r["key"]] = (d.label, d.definition)

        if not new:
            return []
        keys = list(new)
        vecs = embed_texts(self.client, [new[k][0] for k in keys], model=self.embed_model,
                           extra=call_kwargs(self.traced, "embed-redefined-labels",
                                             n=len(keys)))
        for k, vec in zip(keys, vecs):
            label, definition = new[k]
            self.conn.run(
                "MATCH (p:Predicate {key:$key}) "
                "SET p.label=$label, p.definition=$definition, p.embedding=$emb, "
                "p.defined_members=size(p.members)",
                key=k, label=label, definition=definition, emb=list(vec),
            )
            # Keep the in-memory working set consistent with what was just written, so a
            # later mention in this same load matches against the new label's embedding.
            # (A caller-supplied key need not be in the working set; the DB is still updated.)
            i = self.index.get(k)
            if i is not None:
                self.labels[i] = label
                self.vectors.replace(i, vec)
            self.stats["redefined"] += 1
        self.dirty.difference_update(keys)
        return keys
