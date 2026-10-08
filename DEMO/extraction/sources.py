"""Where each input article is published, for the Source nodes and CC BY-SA attribution.

`data/input/sources.json` maps an article title -- an input filename without its part
suffix -- to its Memoria Chilena URL, plus the attribution and license shared by all of
them. run.py fills a document's SourceMeta from it unless the command line says otherwise,
and load.py fills in documents extracted before it existed.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

SOURCES_PATH = Path(__file__).resolve().parent.parent / "data" / "input" / "sources.json"


def published_source(title: Optional[str]) -> dict:
    """`{url, author, license}` for an article title, or {} when it is not listed."""
    if not title or not SOURCES_PATH.exists():
        return {}
    sources = json.loads(SOURCES_PATH.read_text(encoding="utf-8"))
    url = sources["articles"].get(title)
    if url is None:
        return {}
    return {"url": url, "author": sources["attribution"], "license": sources["license"]}
