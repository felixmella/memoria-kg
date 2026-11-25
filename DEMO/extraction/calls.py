"""One structured model call that cannot take the document down with it.

A document is extracted as a sequence of calls. Before this, any one of them failing -- an
answer cut off at the output limit, a content filter, an answer that fails validation, a
refusal, an API error that outlived the client's retries -- raised out of the method and lost
every call already paid for, and a refusal was silently read as "asserts nothing". Now a
failed call becomes a `UnitFailure` on the run, carrying whatever the model did return, and
the method goes on to the next unit.

Nothing is sent besides the messages, the answer's JSON schema and the model's parameters
from models.json. `temperature` is one of those: a model without it applies its own default.

The exception classes are the `openai` package's because it is the HTTP client for the
endpoint (see `extraction.models`); they are raised for any server it talks to.
"""

from __future__ import annotations

from typing import Any, List, Optional, Tuple

import openai
from pydantic import BaseModel, ValidationError

from .models import api_model, request_params
from .schema import UnitFailure


def structured_call(
    client,
    model: str,
    messages: list,
    response_format: type,
    units: List[int],
    pass_index: int = 0,
    extra: Optional[dict] = None,
) -> Tuple[Optional[BaseModel], Any, Optional[UnitFailure]]:
    """Returns `(parsed, usage, failure)`: exactly one of `parsed` and `failure` is set.

    `units` are the indices the call covers, so a failure says which units have no answer.
    """
    def failed(error: str, detail: Optional[str], usage: Any = None):
        return None, usage, UnitFailure(units=units, pass_index=pass_index, error=error,
                                        detail=detail)

    try:
        # `extra` wins over the model's parameters, so a caller can tighten one of them
        # (the alignment judges cap their short answers well below the default).
        completion = client.chat.completions.parse(
            model=api_model(model), messages=messages, response_format=response_format,
            **{**request_params(model), **(extra or {})}
        )
    except openai.LengthFinishReasonError as e:
        return failed("length", e.completion.choices[0].message.content, e.completion.usage)
    except openai.ContentFilterFinishReasonError as e:
        return failed("content_filter", str(e))
    except ValidationError as e:
        return failed("invalid_output", str(e))
    except openai.APIError as e:
        return failed("api_error", f"{type(e).__name__}: {e}")

    message = completion.choices[0].message
    if message.parsed is None:
        if getattr(message, "refusal", None):
            return failed("refusal", message.refusal, completion.usage)
        return failed("invalid_output", message.content, completion.usage)
    return message.parsed, completion.usage, None


# How `structured_call` names the exception of an API failure that is the endpoint's, not the
# call's: no connection, a timeout, rate limits or server errors past the client's retries,
# or the key or the balance refused (402). A 400 or 422 is the call's.
ENDPOINT_ERRORS = ("APIConnectionError", "APITimeoutError", "AuthenticationError",
                   "PermissionDeniedError", "RateLimitError", "InternalServerError")


def is_endpoint_failure(failure) -> bool:
    """Whether a recorded failure says nothing about the call, only that the endpoint did not
    serve it. Such a failure is not a result: an extraction with one is asked again whole
    (batch.py), and a judgment is not recorded (graph/aligner.py)."""
    detail = failure.detail or ""
    return failure.error == "api_error" and (detail.startswith(ENDPOINT_ERRORS)
                                             or "Error code: 402" in detail)
