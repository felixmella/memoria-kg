"""Thin Neo4j (Aura) connection wrapper.

Reads NEO4J_URI / NEO4J_USERNAME / NEO4J_PASSWORD / NEO4J_DATABASE from the environment
(loaded from .env by the CLI). Works against Aura's `neo4j+s://` encrypted scheme out of
the box.
"""

from __future__ import annotations

import os
from typing import List, Optional

from neo4j import GraphDatabase


class Neo4jConnection:
    def __init__(
        self,
        uri: Optional[str] = None,
        user: Optional[str] = None,
        password: Optional[str] = None,
        database: Optional[str] = None,
    ):
        uri = uri or os.environ.get("NEO4J_URI")
        user = user or os.environ.get("NEO4J_USERNAME")
        password = password or os.environ.get("NEO4J_PASSWORD")
        self.database = database or os.environ.get("NEO4J_DATABASE") or "neo4j"
        if not (uri and user and password):
            raise RuntimeError(
                "NEO4J_URI / NEO4J_USERNAME / NEO4J_PASSWORD must be set (see .env)."
            )
        self._driver = GraphDatabase.driver(uri, auth=(user, password))

    def verify(self) -> None:
        self._driver.verify_connectivity()

    def run(self, query: str, **params) -> List[dict]:
        """Autocommit query; returns rows as dicts."""
        with self._driver.session(database=self.database) as session:
            return session.run(query, **params).data()

    def write(self, query: str, **params) -> List[dict]:
        """Single managed write transaction; returns rows as dicts."""
        with self._driver.session(database=self.database) as session:
            return session.execute_write(lambda tx: tx.run(query, **params).data())

    def close(self) -> None:
        self._driver.close()

    def __enter__(self) -> "Neo4jConnection":
        return self

    def __exit__(self, *exc) -> None:
        self.close()
