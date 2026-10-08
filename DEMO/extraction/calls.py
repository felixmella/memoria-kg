"""One structured model call that cannot take the document down with it.

A document is extracted as a sequence of calls. Before this, any one of them failing -- an
answer cut off at the output limit, a content filter, an answer that fails validation, a
refusal, an API error that outlived the SDK's retries -- raised out of the method and lost
every call already paid for, and a refusal was silently read as "asserts nothing". Now a
failed call becomes a `UnitFailure` on the run, carrying whatever the model did return, and
the method goes on to the next unit.

`temperature` is deliberately not sent. The 5.x tiers reject any value but their default,
and every model applies its own default when the parameter is absent -- so passing it bought
nothing and cost a rejected request per call.
"""

from __future__ import annotations

from typing import Any, List, Optional, Tuple

import openai
from pydantic import BaseModel, ValidationError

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
        completion = client.chat.completions.parse(
            model=model, messages=messages, response_format=response_format, **(extra or {})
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
