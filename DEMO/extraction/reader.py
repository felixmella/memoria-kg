"""Open a saved extraction, whichever contract version wrote it.

Version 2 files are triples (`schema.DocumentExtraction`), version 3 files are document graphs
(`docgraph.DocumentGraph`). Every file records its version in `run.schema_version`, so whatever
reads saved runs goes through here and branches on the type it gets back.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Union

from . import docgraph, schema

Extraction = Union[schema.DocumentExtraction, docgraph.DocumentGraph]

_MODELS = {
    schema.SCHEMA_VERSION: schema.DocumentExtraction,
    docgraph.SCHEMA_VERSION: docgraph.DocumentGraph,
}


def parse_extraction(data: dict) -> Extraction:
    run = data.get("run") if isinstance(data, dict) else None
    version = run.get("schema_version") if isinstance(run, dict) else None
    model = _MODELS.get(version)
    if model is None:
        raise ValueError(f"unknown schema_version {version!r}; this code reads "
                         f"{sorted(_MODELS)}")
    return model.model_validate(data)


def read_extraction(path: Union[str, Path]) -> Extraction:
    return parse_extraction(json.loads(Path(path).read_text(encoding="utf-8")))
