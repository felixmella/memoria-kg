"""Per-model request parameters (models.json) reach every chat call, and only their model's;
the client is built for the configured endpoint, never the `openai` package's default."""

import json

import pytest

import load
from extraction import models, tracing
from extraction.extract import extract_document
from extraction.schema import SourceMeta, UnitExtraction
from graph.aligner import JUDGE_MAX_TOKENS, JUDGE_TIMEOUT, EntityAligner, JudgeDecision

from tests.support import FakeClient, FakeConn

DEFAULTS = {"max_tokens": 8192}
LOCAL = {"reasoning_effort": "none", "max_tokens": 4096}


@pytest.fixture
def profiles(tmp_path, monkeypatch):
    path = tmp_path / "models.json"
    path.write_text(json.dumps({"defaults": DEFAULTS, "models": {"local-model": LOCAL}}),
                    encoding="utf-8")
    monkeypatch.setattr(models, "MODELS_PATH", path)


@pytest.fixture
def env(monkeypatch):
    """The endpoint variables, cleared; a stale OpenAI configuration is left in place."""
    for name in ("DEEPINFRA_API_KEY", "LLM_BASE_URL", "LLM_API_KEY",
                 "LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-stale")
    monkeypatch.setenv("OPENAI_BASE_URL", "https://stale.example/v1")
    return monkeypatch


def test_the_default_endpoint_is_deepinfra(env):
    assert models.endpoint_problem().startswith("DEEPINFRA_API_KEY is not set")
    env.setenv("DEEPINFRA_API_KEY", "di-key")
    assert models.endpoint_problem() is None
    client, traced = tracing.build_client()
    assert not traced
    assert str(client.base_url) == "https://api.deepinfra.com/v1/openai/"
    assert client.api_key == "di-key"


def test_a_local_endpoint_needs_no_key_and_never_receives_the_deepinfra_one(env):
    env.setenv("DEEPINFRA_API_KEY", "di-key")
    env.setenv("LLM_BASE_URL", "http://localhost:11434/v1")
    assert models.endpoint_problem() is None
    client, _ = tracing.build_client()
    assert str(client.base_url) == "http://localhost:11434/v1/"
    assert client.api_key == "local"


def test_the_default_embedding_model_has_a_dimension():
    from graph.embeddings import DEFAULT_EMBED_MODEL, EMBED_DIMS

    assert DEFAULT_EMBED_MODEL in EMBED_DIMS


def test_an_aligned_load_refuses_a_graph_embedded_by_another_model():
    stored = FakeConn({"size(n.embedding)": [{"dim": 1536}]})
    with pytest.raises(SystemExit, match="1536-dimensional"):
        load.assert_embedding_dim(stored, "BAAI/bge-m3", 1024)
    load.assert_embedding_dim(FakeConn({"size(n.embedding)": [{"dim": 1024}]}),
                              "BAAI/bge-m3", 1024)
    load.assert_embedding_dim(FakeConn(), "BAAI/bge-m3", 1024)  # an empty graph


def test_a_model_without_an_entry_gets_the_defaults(profiles):
    assert models.request_params("other-model") == DEFAULTS


def test_a_models_entry_overrides_the_defaults(profiles):
    assert models.request_params("local-model") == LOCAL


def test_no_models_file_means_no_extra_parameters(tmp_path, monkeypatch):
    monkeypatch.setattr(models, "MODELS_PATH", tmp_path / "missing.json")
    assert models.request_params("local-model") == {}


def test_extraction_calls_carry_their_models_parameters(profiles):
    text = "Pedro Aguirre Cerda nació en Pocuro."
    client = FakeClient(lambda fmt, msgs: UnitExtraction(is_assertion=False, triples=[]))
    source = SourceMeta(doc_id="Doc", n_chars=len(text))
    extract_document(text, source, client, model="local-model")
    extract_document(text, source, client, model="other-model")
    assert [c["extra"] for c in client.calls] == [LOCAL, DEFAULTS]


def test_judge_calls_carry_the_judge_models_parameters(profiles):
    client = FakeClient(lambda fmt, msgs: JudgeDecision(match_key=None, reason="-"))
    client.place("CORFO", "Corporación de Fomento de la Producción", 0.6)
    aligner = EntityAligner(FakeConn(), client, judge_model="local-model")
    for name in ("Corporación de Fomento de la Producción", "CORFO"):
        aligner.align(name, "ORG", "", client.vector(name))
    [call] = client.calls
    # The judge's own, tighter cap on its short answer replaces the model's, and a hung
    # request gives up after JUDGE_TIMEOUT seconds (a client option, not sent to the model).
    assert call["extra"] == {**LOCAL, "max_tokens": JUDGE_MAX_TOKENS, "timeout": JUDGE_TIMEOUT}


def test_a_variant_is_its_model_called_with_the_variants_parameters(tmp_path, monkeypatch):
    thinking = {"reasoning_effort": "medium", "max_tokens": 16384}
    path = tmp_path / "models.json"
    path.write_text(json.dumps({"defaults": DEFAULTS, "models": {
        "local-model": LOCAL, "local-model@thinking": thinking}}), encoding="utf-8")
    monkeypatch.setattr(models, "MODELS_PATH", path)
    assert (models.api_model("local-model@thinking"), models.api_model("org/name")) == (
        "local-model", "org/name")
    text = "Pedro Aguirre Cerda nació en Pocuro."
    client = FakeClient(lambda fmt, msgs: UnitExtraction(is_assertion=False, triples=[]))
    source = SourceMeta(doc_id="Doc", n_chars=len(text))
    doc = extract_document(text, source, client, model="local-model@thinking")
    extract_document(text, source, client, model="local-model")
    assert [(c["model"], c["extra"]) for c in client.calls] == [
        ("local-model", {**DEFAULTS, **thinking}), ("local-model", {**DEFAULTS, **LOCAL})]
    assert doc.run.model == "local-model@thinking"     # the run records which variant
