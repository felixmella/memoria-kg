"""DEMO/.env, loaded into the environment by every CLI (run.py, load.py, snapshot.py)."""

from __future__ import annotations

import os
from pathlib import Path

ENV_PATH = Path(__file__).resolve().parent / ".env"


def load_env() -> None:
    """Load DEMO/.env if present, without requiring python-dotenv.

    Variables already set in the environment win, so a one-off `VAR=... python run.py`
    overrides the file.
    """
    if not ENV_PATH.exists():
        return
    for line in ENV_PATH.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))
