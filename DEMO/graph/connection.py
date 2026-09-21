"""Thin Neo4j connection wrapper, for either of the two databases the project uses.

    local  the source of truth: Neo4j in Docker (DEMO/docker-compose.yml)
           NEO4J_LOCAL_URI / NEO4J_LOCAL_USERNAME / NEO4J_LOCAL_PASSWORD [/ NEO4J_LOCAL_DATABASE]
    aura   the showcase copy, restored from local
           NEO4J_URI / NEO4J_USERNAME / NEO4J_PASSWORD [/ NEO4J_DATABASE]

Settings are read from the environment (the CLIs load DEMO/.env first). Explicit arguments
override them.
"""

from __future__ import annotations

import os
from typing import List, Optional

from neo4j import GraphDatabase

TARGETS = {
    "local": ("NEO4J_LOCAL_URI", "NEO4J_LOCAL_USERNAME", "NEO4J_LOCAL_PASSWORD",
              "NEO4J_LOCAL_DATABASE"),
    "aura": ("NEO4J_URI", "NEO4J_USERNAME", "NEO4J_PASSWORD", "NEO4J_DATABASE"),
}


class Neo4jConnection:
    def __init__(
        self,
        uri: Optional[str] = None,
        user: Optional[str] = None,
        password: Optional[str] = None,
        database: Optional[str] = None,
        *,
        target: str = "local",
    ):
        if target not in TARGETS:
            raise ValueError(f"unknown target {target!r}; expected one of {sorted(TARGETS)}")
        uri_var, user_var, password_var, database_var = TARGETS[target]
        self.target = target
        uri = uri or os.environ.get(uri_var)
        user = user or os.environ.get(user_var)
        password = password or os.environ.get(password_var)
        self.database = database or os.environ.get(database_var) or "neo4j"
        if not (uri and user and password):
            raise RuntimeError(
                f"{uri_var} / {user_var} / {password_var} must be set for target "
                f"'{target}' (see .env.example)."
            )
        # Server notifications off: on an empty or partly built graph every query that names
        # a relationship type or property not written yet ("OBJECT does not exist") produces a
        # warning, which buries real output. They carry no information for fixed queries.
        self._driver = GraphDatabase.driver(uri, auth=(user, password),
                                            notifications_min_severity="OFF")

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
