"""Langfuse tracing, shared by the extraction methods and the graph pipeline.

Why this file exists separately from any one method: the point of tracing here is to
*compare* methods and to audit the graph. That only works if everything emits the same trace
shape — one trace per document, one generation per model call, the same metadata keys — so
the grouping lives here rather than being re-invented per caller.

Tracing degrades gracefully. With no Langfuse keys, or without the package installed, this
returns an untraced client and no-op spans, so `--segment-only`, offline work and a
first run without credentials all behave exactly as before.

Langfuse Python SDK v4:
    from langfuse import get_client, propagate_attributes
    from langfuse.openai import OpenAI      # the `openai` client, traced; wraps
                                            # chat.completions.parse too

Environment:
    LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY
    LANGFUSE_BASE_URL   https://cloud.langfuse.com     (EU)
                        https://us.cloud.langfuse.com  (US)
"""

from __future__ import annotations

import os
from contextlib import contextmanager
from typing import Any, Dict, Iterator, Optional, Tuple

REQUIRED_ENV = ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY")


def tracing_available() -> Tuple[bool, str]:
    """Whether tracing can run, and a one-line reason when it cannot."""
    missing = [k for k in REQUIRED_ENV if not os.environ.get(k)]
    if missing:
        return False, f"{', '.join(missing)} not set"
    try:
        import langfuse  # noqa: F401
    except ImportError:
        return False, "the 'langfuse' package is not installed"
    return True, ""


# Seconds a request may take before the client gives up on it and retries. The longest
# legitimate call, an extraction answer of up to 16,384 tokens, takes about four minutes; the
# client's own default (600 s) let a request left hanging by a dropped connection hold a
# worker for ten. Judges and embeddings set shorter timeouts of their own.
REQUEST_TIMEOUT = 300.0


def build_client(max_retries: int = 5) -> Tuple[Any, bool]:
    """Return `(client, traced)`: a client for the model endpoint (`extraction.models`).

    The client is the `openai` package's, used as a generic client for the endpoint's
    protocol. Base URL and key are always passed explicitly, so the package's own defaults
    (api.openai.com, OPENAI_API_KEY) never apply.

    `max_retries` is handled by the client itself, which retries connection errors, 429s
    (DeepInfra answers one when a model is busy) and 5xx with backoff. A document is one long
    sequence of calls, and losing the whole run to a single transient failure would waste
    everything already paid for.
    """
    from .models import endpoint

    base_url, api_key = endpoint()
    traced, _ = tracing_available()
    if traced:
        # v4 renamed LANGFUSE_HOST to LANGFUSE_BASE_URL; some docs still show the old name.
        # Accept either so an existing .env keeps working.
        if os.environ.get("LANGFUSE_HOST") and not os.environ.get("LANGFUSE_BASE_URL"):
            os.environ["LANGFUSE_BASE_URL"] = os.environ["LANGFUSE_HOST"]
        from langfuse.openai import OpenAI  # type: ignore

        return OpenAI(base_url=base_url, api_key=api_key, max_retries=max_retries,
                      timeout=REQUEST_TIMEOUT), True
    from openai import OpenAI

    return OpenAI(base_url=base_url, api_key=api_key, max_retries=max_retries,
                      timeout=REQUEST_TIMEOUT), False


class _NoTrace:
    """Stand-in when tracing is off, so callers never branch on it."""

    id: Optional[str] = None

    def update(self, **kwargs: Any) -> None:
        pass


class _Trace:
    def __init__(self, span: Any, trace_id: Optional[str]) -> None:
        self._span = span
        self.id = trace_id

    def update(self, **kwargs: Any) -> None:
        self._span.update(**kwargs)


@contextmanager
def document_trace(
    name: str,
    traced: bool,
    input: Any = None,
    metadata: Optional[Dict[str, Any]] = None,
    tags: Optional[list] = None,
    session_id: Optional[str] = None,
) -> Iterator[Any]:
    """One trace per document; every model call inside it becomes a nested generation.

    `session_id` groups the documents of one experiment, so several methods run over the
    same article can be read side by side in the Langfuse UI. `tags` should carry the
    method name and model, which is what makes a comparison filterable.
    """
    if not traced:
        yield _NoTrace()
        return

    from langfuse import get_client, propagate_attributes  # type: ignore

    client = get_client()
    with client.start_as_current_observation(as_type="span", name=name, input=input) as span:
        with propagate_attributes(
            session_id=session_id, tags=tags or [], metadata=metadata or {}, trace_name=name
        ):
            yield _Trace(span, client.get_current_trace_id())


@contextmanager
def observation(
    name: str,
    traced: bool,
    as_type: str = "span",
    input: Any = None,
    metadata: Optional[Dict[str, Any]] = None,
) -> Iterator[Any]:
    """One step nested under the current trace: an alignment decision, a pass.

    Unlike `document_trace` it starts no trace and propagates nothing, so it is cheap to use
    per item. It is for work that is not itself a model call -- a decision reached by exact
    lookup or by similarity never calls a model, yet belongs in the record. Model calls made
    inside it are captured by the wrapped client and nest under it.
    """
    if not traced:
        yield _NoTrace()
        return

    from langfuse import get_client  # type: ignore

    client = get_client()
    with client.start_as_current_observation(
        as_type=as_type, name=name, input=input, metadata=metadata
    ) as obs:
        yield _Trace(obs, client.get_current_trace_id())


def call_kwargs(traced: bool, name: str, **metadata: Any) -> Dict[str, Any]:
    """Extra kwargs naming one model call in the trace.

    Only for the Langfuse-wrapped client, which strips them; the untraced client would
    reject them as unknown arguments.
    """
    if not traced:
        return {}
    return {"name": name, "metadata": metadata}


def flush(traced: bool) -> None:
    """Send buffered spans. Required in a short-lived script or the tail is lost."""
    if not traced:
        return
    from langfuse import get_client  # type: ignore

    get_client().flush()
