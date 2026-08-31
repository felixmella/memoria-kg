"""Step 2b: inductive entity alignment as a LangGraph state machine.

For each incoming entity mention the flow is: retrieve nearest existing entities (cosine
over an in-memory working set) -> route by similarity thresholds -> for the ambiguous middle
band, an LLM judge decides match-vs-new (seeing candidate sample statements to separate
homonyms) -> commit (reuse an existing entity or create a new one).

The working set is loaded from Neo4j at construction and grown as new entities are created,
so matching is correct and online within a load (no vector-index lag). Embeddings are still
stored on the nodes and a native Neo4j vector index is created for ad-hoc queries / scale.
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from typing import List, Optional, TypedDict

import numpy as np
from openai import OpenAI
from pydantic import BaseModel, Field
from langgraph.graph import END, START, StateGraph


def _norm_key(name: str) -> str:
    return " ".join(name.split()).casefold()


def _key(prefix: str, text: str) -> str:
    return prefix + hashlib.sha1(_norm_key(text).encode("utf-8")).hexdigest()[:12]


def _new_key(name: str) -> str:
    return _key("e_", name)


def _unit(v) -> np.ndarray:
    a = np.asarray(v, dtype=np.float32)
    n = np.linalg.norm(a)
    return a / n if n else a


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _add_usage(tokens: dict, comp) -> None:
    u = getattr(comp, "usage", None)
    if not u:
        return
    tokens["prompt"] += getattr(u, "prompt_tokens", 0) or 0
    tokens["completion"] += getattr(u, "completion_tokens", 0) or 0
    det = getattr(u, "prompt_tokens_details", None)
    if det is not None:
        tokens["cached"] += getattr(det, "cached_tokens", 0) or 0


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
    def __init__(self, conn, client: OpenAI, judge_model: str,
                 high: float = 0.93, low: float = 0.50, k: int = 5):
        self.conn = conn
        self.client = client
        self.judge_model = judge_model
        self.high, self.low, self.k = high, low, k
        self.keys: List[str] = []
        self.names: List[str] = []
        self.types: List[str] = []
        self.mat: Optional[np.ndarray] = None  # N x dim, unit-normalized
        self.stats = {"created": 0, "auto_matched": 0, "judged": 0, "judge_matched": 0}
        self.tokens = {"prompt": 0, "completion": 0, "cached": 0}
        self._load_existing()
        self.graph = self._build_graph()

    # ---- in-memory working set ----
    def _load_existing(self) -> None:
        rows = self.conn.run(
            "MATCH (e:Entity) WHERE e.embedding IS NOT NULL "
            "RETURN e.key AS key, e.canonical_name AS name, e.type AS type, e.embedding AS emb"
        )
        for r in rows:
            self._add_memory(r["key"], r["name"], r["type"], r["emb"])

    def _add_memory(self, key: str, name: str, etype: str, emb) -> None:
        v = _unit(emb).reshape(1, -1)
        self.mat = v if self.mat is None else np.vstack([self.mat, v])
        self.keys.append(key)
        self.names.append(name)
        self.types.append(etype)

    def _candidates(self, vec) -> list:
        if self.mat is None or not self.keys:
            return []
        sims = self.mat @ _unit(vec)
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
            "MATCH (e:Entity)<-[:SUBJECT|OBJECT]-(st:Statement) WHERE e.key IN $keys "
            "MATCH (st)-[:SUBJECT]->(s2), (st)-[:OBJECT]->(o2) "
            "RETURN e.key AS key, "
            "collect(DISTINCT (s2.canonical_name+' — '+st.predicate_raw+' — '+o2.canonical_name))[..3] AS ex",
            keys=keys,
        )
        return {r["key"]: r["ex"] for r in rows}

    # ---- graph nodes ----
    def _retrieve(self, state: AlignState) -> dict:
        cands = self._candidates(state["vec"])
        decision = None
        if not cands or cands[0]["score"] < self.low:
            decision = {"action": "create"}
        elif cands[0]["score"] >= self.high and cands[0]["type"] == state["etype"]:
            decision = {"action": "match", "key": cands[0]["key"]}
            self.stats["auto_matched"] += 1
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
        user = (
            f"ENTIDAD ENTRANTE:\n  name: {state['name']}\n  type: {state['etype']}\n"
            f"  mención: {state['surface']}{ctx}\n\nCANDIDATOS:\n" + "\n".join(lines)
            + "\n\n¿Con cuál candidato corresponde (match_key), si alguno?"
        )
        messages = [
            {"role": "system", "content": JUDGE_SYSTEM},
            {"role": "user", "content": user},
        ]
        try:
            comp = self.client.chat.completions.parse(
                model=self.judge_model, temperature=0, messages=messages,
                response_format=JudgeDecision,
            )
        except Exception as exc:
            if "temperature" in str(exc).lower():
                comp = self.client.chat.completions.parse(
                    model=self.judge_model, messages=messages, response_format=JudgeDecision,
                )
            else:
                raise
        _add_usage(self.tokens, comp)
        self.stats["judged"] += 1
        dec = comp.choices[0].message.parsed
        valid = {c["key"] for c in cands}
        if dec and dec.match_key in valid:
            self.stats["judge_matched"] += 1
            return {"decision": {"action": "match", "key": dec.match_key}}
        return {"decision": {"action": "create"}}

    def _commit(self, state: AlignState) -> dict:
        dec = state["decision"]
        if dec["action"] == "match":
            key = dec["key"]
            self.conn.run(
                "MATCH (e:Entity {key:$key}) SET e.aliases = "
                "CASE WHEN $name IN e.aliases THEN e.aliases ELSE e.aliases + $name END",
                key=key, name=state["name"],
            )
            return {"entity_key": key}
        key = _new_key(state["name"])
        self.conn.run(
            "MERGE (e:Entity {key:$key}) ON CREATE SET e.id=$key, e.canonical_name=$name, "
            "e.type=$etype, e.aliases=[$name], e.embedding=$emb, e.created_at=$now",
            key=key, name=state["name"], etype=state["etype"],
            emb=list(state["vec"]), now=_now(),
        )
        self._add_memory(key, state["name"], state["etype"], state["vec"])
        self.stats["created"] += 1
        return {"entity_key": key}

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
              sentence: str = "", notes: Optional[str] = None) -> str:
        out = self.graph.invoke(
            {"name": name, "etype": etype, "surface": surface, "vec": vec,
             "sentence": sentence, "notes": notes or ""}
        )
        return out["entity_key"]


# ======================================================================================
# Step 2c: predicate normalization (inductive canonical predicate vocabulary)
# ======================================================================================


class PredJudgeDecision(BaseModel):
    match_key: Optional[str] = Field(
        description="Key of the canonical predicate expressing the SAME relation, or null "
                    "if none match (a new relation)."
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
    candidates: list
    decision: dict
    pred_key: str


PRED_JUDGE_SYSTEM = """\
Decides si un PREDICADO ENTRANTE (una relación expresada en texto) expresa la MISMA relación
que alguno de los PREDICADOS CANÓNICOS de un grafo de conocimiento. Devuelve match_key SOLO
si significan lo mismo —admitiendo variantes de redacción, tiempo verbal o forma (p. ej.
"asumió como", "asume como" pueden ser la misma relación)—. NO los unas si son relaciones
distintas, OPUESTAS o conversas (p. ej. "nació en" y "murió en" son DISTINTAS; "hijo de" y
"padre de" son conversas, NO la misma). Si ninguno corresponde, match_key=null."""

REDEFINE_SYSTEM = """\
Te dan un conjunto de predicados en bruto que fueron agrupados como la MISMA relación. Da UNA
etiqueta canónica concisa en infinitivo que cubra a TODO el conjunto sin sesgarte a un solo
miembro (p. ej. {"fue nombrado","nombró","es nombrado"} -> "ser nombrado en un cargo"), y una
definición breve de la relación."""


class PredicateAligner:
    def __init__(self, conn, client: OpenAI, judge_model: str, embed_model: str,
                 high: float = 0.90, low: float = 0.55, k: int = 5):
        self.conn = conn
        self.client = client
        self.judge_model = judge_model
        self.embed_model = embed_model
        self.high, self.low, self.k = high, low, k
        self.keys: List[str] = []
        self.labels: List[str] = []
        self.members: List[list] = []
        self.mat: Optional[np.ndarray] = None
        self.stats = {"created": 0, "auto_matched": 0, "judged": 0,
                      "judge_matched": 0, "redefined": 0}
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
        v = _unit(emb).reshape(1, -1)
        self.mat = v if self.mat is None else np.vstack([self.mat, v])
        self.keys.append(key)
        self.labels.append(label)
        self.members.append(list(members))

    def _candidates(self, vec) -> list:
        if self.mat is None or not self.keys:
            return []
        sims = self.mat @ _unit(vec)
        order = np.argsort(-sims)[: self.k]
        return [
            {"key": self.keys[i], "label": self.labels[i],
             "members": self.members[i], "score": float(sims[i])}
            for i in order
        ]

    def _retrieve(self, state: PredAlignState) -> dict:
        cands = self._candidates(state["vec"])
        decision = None
        if not cands or cands[0]["score"] < self.low:
            decision = {"action": "create"}
        elif cands[0]["score"] >= self.high:
            decision = {"action": "match", "key": cands[0]["key"]}
            self.stats["auto_matched"] += 1
        return {"candidates": cands, "decision": decision}

    def _route(self, state: PredAlignState) -> str:
        return "commit" if state.get("decision") else "judge"

    def _judge(self, state: PredAlignState) -> dict:
        cands = state["candidates"]
        lines = [
            f"- key={c['key']} · canónico='{c['label']}' · sim={c['score']:.2f} · "
            f"variantes: {'; '.join(c['members'][:4])}"
            for c in cands
        ]
        user = (
            f'PREDICADO ENTRANTE: "{state["raw"]}"\n\nPREDICADOS CANÓNICOS:\n'
            + "\n".join(lines)
            + "\n\n¿Con cuál expresa la MISMA relación (match_key), si alguno?"
        )
        messages = [
            {"role": "system", "content": PRED_JUDGE_SYSTEM},
            {"role": "user", "content": user},
        ]
        try:
            comp = self.client.chat.completions.parse(
                model=self.judge_model, temperature=0, messages=messages,
                response_format=PredJudgeDecision,
            )
        except Exception as exc:
            if "temperature" in str(exc).lower():
                comp = self.client.chat.completions.parse(
                    model=self.judge_model, messages=messages,
                    response_format=PredJudgeDecision,
                )
            else:
                raise
        _add_usage(self.tokens, comp)
        self.stats["judged"] += 1
        dec = comp.choices[0].message.parsed
        valid = {c["key"] for c in cands}
        if dec and dec.match_key in valid:
            self.stats["judge_matched"] += 1
            return {"decision": {"action": "match", "key": dec.match_key}}
        return {"decision": {"action": "create"}}

    def _commit(self, state: PredAlignState) -> dict:
        dec, raw = state["decision"], state["raw"]
        if dec["action"] == "match":
            key = dec["key"]
            self.conn.run(
                "MATCH (p:Predicate {key:$key}) SET p.members = "
                "CASE WHEN $raw IN p.members THEN p.members ELSE p.members + $raw END",
                key=key, raw=raw,
            )
            i = self.keys.index(key)
            if raw not in self.members[i]:
                self.members[i].append(raw)
            return {"pred_key": key}
        key = _key("p_", raw)
        self.conn.run(
            "MERGE (p:Predicate {key:$key}) ON CREATE SET p.id=$key, p.label=$raw, "
            "p.members=[$raw], p.embedding=$emb, p.created_at=$now",
            key=key, raw=raw, emb=list(state["vec"]), now=_now(),
        )
        self._add_memory(key, raw, [raw], state["vec"])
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

    def align(self, raw: str, vec) -> str:
        return self.graph.invoke({"raw": raw, "vec": vec})["pred_key"]

    def redefine_all(self) -> None:
        """End-of-load: recompute each multi-member canonical's label/definition from its
        WHOLE member set (bias-minimizing), then re-embed the new label."""
        from .embeddings import embed_texts

        rows = self.conn.run(
            "MATCH (p:Predicate) WHERE size(p.members) > 1 "
            "RETURN p.key AS key, p.members AS members"
        )
        new: dict = {}
        for r in rows:
            user = "PREDICADOS EN BRUTO:\n" + "\n".join(f"- {m}" for m in r["members"])
            messages = [
                {"role": "system", "content": REDEFINE_SYSTEM},
                {"role": "user", "content": user},
            ]
            try:
                comp = self.client.chat.completions.parse(
                    model=self.judge_model, temperature=0, messages=messages,
                    response_format=CanonicalDef,
                )
            except Exception as exc:
                if "temperature" in str(exc).lower():
                    comp = self.client.chat.completions.parse(
                        model=self.judge_model, messages=messages,
                        response_format=CanonicalDef,
                    )
                else:
                    raise
            _add_usage(self.tokens, comp)
            d = comp.choices[0].message.parsed
            new[r["key"]] = (d.label, d.definition)

        if not new:
            return
        keys = list(new)
        vecs = embed_texts(self.client, [new[k][0] for k in keys], model=self.embed_model)
        for k, vec in zip(keys, vecs):
            label, definition = new[k]
            self.conn.run(
                "MATCH (p:Predicate {key:$key}) "
                "SET p.label=$label, p.definition=$definition, p.embedding=$emb",
                key=k, label=label, definition=definition, emb=list(vec),
            )
            self.stats["redefined"] += 1
