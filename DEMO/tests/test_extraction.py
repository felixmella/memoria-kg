"""A failed model call costs its own unit, never the document."""

import re
from types import SimpleNamespace

import httpx
import openai
import pytest
from pydantic import ValidationError

from extraction.extract import extract_document
from extraction.schema import (
    DocumentExtraction, EntityMention, EntityType, LLMTriple, MultiUnitExtraction, SourceMeta,
    TemporalInfo, TemporalKind, UnitExtraction, UnitResult,
)
from extraction.sequential import extract_document_sequential
from extraction.whole import extract_document_whole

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


# ---- methods that answer about several units per call ----

def answers_every_unit_shown(fail_on=None, repeat_first=False):
    """Answers each numbered unit in the prompt with one triple; fails the call (with
    `fail_on`'s failure) when one of its numbered units says "presidente". Only the
    numbered units count: the carried state quotes the previous unit."""
    def answer(response_format, messages):
        block = messages[-1]["content"].split("YA EXTRAÍDO")[0]
        numbered = re.findall(r"^\[(\d+)\] (.*)$", block, re.M)
        if fail_on and any("presidente" in text for _, text in numbered):
            return FAILURES[fail_on]
        shown = [int(i) for i, _ in numbered]
        results = [UnitResult(unit_index=i, **asserts_one_triple().model_dump()) for i in shown]
        return MultiUnitExtraction(units=results + results[:1] * repeat_first)
    return answer


def test_sequential_records_a_failed_chunk_and_extracts_the_rest():
    client = FakeClient(answers_every_unit_shown(fail_on="length"))
    doc = extract_document_sequential(TEXT, SOURCE, client, model="m", chunk_chars=30)
    assert len(client.calls) == 3
    assert [t.provenance.unit_index for t in doc.triples] == [0, 2]
    [failure] = doc.run.failures
    assert (failure.units, failure.error) == ([1], "length")


def test_whole_article_records_a_failed_pass_and_still_gleans():
    first = {"failed": False}

    def answer(response_format, messages):
        if not first["failed"]:
            first["failed"] = True
            return FAILURES["api_error"]
        return answers_every_unit_shown()(response_format, messages)

    doc = extract_document_whole(TEXT, SOURCE, FakeClient(answer), model="m", gleanings=1)
    [failure] = doc.run.failures
    assert (failure.units, failure.pass_index, failure.error) == ([0, 1, 2], 0, "api_error")
    assert {t.pass_index for t in doc.triples} == {1} and len(doc.triples) == 3


@pytest.mark.parametrize("extract", [extract_document_sequential, extract_document_whole])
def test_a_unit_answered_twice_in_one_call_counts_once(extract):
    client = FakeClient(answers_every_unit_shown(repeat_first=True))
    doc = extract(TEXT, SOURCE, client, model="m")
    assert len(doc.triples) == 3
    assert doc.run.params["repeated_unit_answers"] == 1
