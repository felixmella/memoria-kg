"""Where model calls go, and the request parameters each model gets.

Every model call (extraction, alignment judges, embeddings) goes to one endpoint serving
open-weight models: DeepInfra by default, or a local server such as Ollama when LLM_BASE_URL
points at it. Both speak the chat-completions and embeddings wire protocol that the `openai`
Python package implements, so that package is the HTTP client; nothing is ever sent to
OpenAI, because the client is always built with an explicit base URL.

Environment (DEMO/.env):
    DEEPINFRA_API_KEY   key for DeepInfra, the default endpoint
    LLM_BASE_URL        another endpoint instead, e.g. http://localhost:11434/v1 for Ollama
    LLM_API_KEY         its key, if it wants one; the DeepInfra key is never sent to it

Models need parameters the others must not receive -- a reasoning model thinks for minutes
per call unless sent `reasoning_effort="none"` -- so they live in DEMO/models.json, keyed by
model name, on top of `defaults` sent with every model.

A name there may carry a variant after "@" (`org/name@thinking`): the same model, called
under its own name with that entry's parameters. Runs record the full name, so two runs of
one model with different parameters stay apart in every file.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

MODELS_PATH = Path(__file__).resolve().parent.parent / "models.json"

DEEPINFRA_BASE_URL = "https://api.deepinfra.com/v1/openai"


def endpoint() -> Tuple[str, Optional[str]]:
    """`(base_url, api_key)` of the endpoint in use; the key is None when it is missing."""
    base_url = os.environ.get("LLM_BASE_URL")
    if base_url:
        # A local server ignores the key, but the client refuses to be built without one.
        return base_url, os.environ.get("LLM_API_KEY") or "local"
    return DEEPINFRA_BASE_URL, os.environ.get("DEEPINFRA_API_KEY")


def endpoint_problem() -> Optional[str]:
    """Why no model call can be made, as a message for the user; None when one can."""
    base_url, api_key = endpoint()
    if api_key:
        return None
    return ("DEEPINFRA_API_KEY is not set. Put it in .env (see .env.example), or set "
            "LLM_BASE_URL to use a local server instead.")


def api_model(model: str) -> str:
    """The name the endpoint knows: a variant's model (`org/name@thinking` -> `org/name`)."""
    return model.split("@", 1)[0]


def request_params(model: str) -> Dict[str, Any]:
    """Extra keyword arguments for every chat call made with `model`.

    The file's `defaults`, overridden by the model's own entry; {} without the file.
    """
    if not MODELS_PATH.exists():
        return {}
    profiles = json.loads(MODELS_PATH.read_text(encoding="utf-8"))
    return {**profiles.get("defaults", {}), **profiles.get("models", {}).get(model, {})}
