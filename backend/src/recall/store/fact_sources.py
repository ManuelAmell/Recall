"""Repositorio de `fact_sources`: corroboraciones de un hecho por varios episodios."""

from __future__ import annotations

import sqlite3

from recall.domain.models import FactSource
from recall.store._sql import rows_to_models


def add(conn: sqlite3.Connection, link: FactSource) -> bool:
    """Registra una corroboración. Devuelve False si ese episodio ya respaldaba el hecho."""
    cur = conn.execute(
        "INSERT OR IGNORE INTO fact_sources (fact_id, source_id, episode_id, added_at)"
        " VALUES (?, ?, ?, ?)",
        (link.fact_id, link.source_id, link.episode_id, link.added_at),
    )
    return cur.rowcount > 0


def list_for_fact(conn: sqlite3.Connection, fact_id: str) -> list[FactSource]:
    """Corroboraciones de un hecho por orden de llegada."""
    rows = conn.execute(
        "SELECT * FROM fact_sources WHERE fact_id = ? ORDER BY added_at", (fact_id,)
    ).fetchall()
    return rows_to_models(FactSource, rows)


def list_for_source(conn: sqlite3.Connection, source_id: str) -> list[FactSource]:
    """Corroboraciones aportadas por una fuente."""
    rows = conn.execute(
        "SELECT * FROM fact_sources WHERE source_id = ? ORDER BY added_at", (source_id,)
    ).fetchall()
    return rows_to_models(FactSource, rows)
