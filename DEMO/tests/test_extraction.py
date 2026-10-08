"""A failed model call costs its own unit, never the document."""

from types import SimpleNamespace

import httpx
import openai
import pytest
from pydantic import ValidationError

from extraction.extract import extract_document
from extraction.schema import (
    DocumentExtraction, EntityMention, EntityType, LLMTriple, SourceMeta, TemporalInfo,
    TemporalKind, UnitExtraction,
)

from tests.support import FakeClient, Refusal

TEXT = "Pedro Aguirre Cerda nació en Pocuro. Fue presidente de Chile. Murió en Santiago."
SOURCE = SourceMeta(doc_id="Pedro Aguirre Cerda (1879-1941)", n_chars=len(TEXT))


def asserts_one_triple():
    return UnitExtraction(is_assertion=True, triples=[LLMTriple(
        subject=EntityMention(surface=None, canonical_guess="Pedro Aguirre Cerda",
                              type=EntityType.PERSON),
        predicate_raw="ser", object=None,
        temporal=TemporalInfo(value=None, kind=TemporalKind.UNKNOWN, explicit=False,
                              raw_mention=None),
        confidence=0.9, notes=None,
    )])


def invalid_output():
    try:
        UnitExtraction.model_validate({})
    except ValidationError as e:
        return e


TRUNCATED = '{"is_assertion": true, "triples": [{"subject'
FAILURES = {
    "length": openai.LengthFinishReasonError(completion=SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=TRUNCATED))], usage=None)),
    "content_filter": openai.ContentFilterFinishReasonError(),
    "invalid_output": invalid_output(),
    "api_error": openai.APIConnectionError(
        request=httpx.Request("POST", "https://api.openai.com/v1/chat/completions")),
    "refusal": Refusal("No puedo ayudar con eso."),
}


def failing_on_the_second_sentence(failure):
    def answer(response_format, messages):
        target = messages[-1]["content"].split("ORACIÓN OBJETIVO")[1]
        return failure if "presidente" in target else asserts_one_triple()
    return answer


@pytest.mark.parametrize("error", FAILURES)
def test_a_failed_call_is_recorded_and_the_rest_is_extracted(error):
    client = FakeClient(failing_on_the_second_sentence(FAILURES[error]))
    doc = extract_document(TEXT, SOURCE, client, model="m")
    assert len(client.calls) == 3
    assert [t.provenance.unit_index for t in doc.triples] == [0, 2]
    [failure] = doc.run.failures
    assert (failure.units, failure.error) == ([1], error)


def test_a_failure_keeps_what_the_model_did_return():
    client = FakeClient(failing_on_the_second_sentence(FAILURES["length"]))
    [failure] = extract_document(TEXT, SOURCE, client, model="m").run.failures
    assert failure.detail == TRUNCATED


def test_progress_sees_a_failed_call_as_none():
    seen = []
    client = FakeClient(failing_on_the_second_sentence(FAILURES["refusal"]))
    extract_document(TEXT, SOURCE, client, model="m",
                     progress=lambda unit, result, usage: seen.append(result is None))
    assert seen == [False, True, False]


def test_a_document_with_failures_round_trips():
    client = FakeClient(failing_on_the_second_sentence(FAILURES["length"]))
    doc = extract_document(TEXT, SOURCE, client, model="m")
    assert DocumentExtraction.model_validate_json(doc.model_dump_json()) == doc
