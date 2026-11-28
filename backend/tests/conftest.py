"""Fixtures compartidos por toda la suite."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator

import pytest

from recall.store.db import connect, migrate


@pytest.fixture
def db() -> Iterator[sqlite3.Connection]:
    """BD SQLite en memoria, ya migrada y con el vocabulario inicial de predicados."""
    conn = connect(":memory:")
    migrate(conn)
    try:
        yield conn
    finally:
        conn.close()
