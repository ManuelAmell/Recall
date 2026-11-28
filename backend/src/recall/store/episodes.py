"""Repositorio de `episodes`: texto crudo recibido (inmutable, nunca se borra)."""

from __future__ import annotations

import sqlite3

from recall.domain.models import Episode
from recall.store._sql import insert_model, row_to_model, rows_to_models

_COLUMNS = (
    "id",
    "source_id",
    "content",
    "content_hash",
    "occurred_at",
    "received_at",
    "namespace",
)


def insert(conn: sqlite3.Connection, episode: Episode) -> Episode:
    """Inserta un episodio. Falla con `sqlite3.IntegrityError` si el hash ya existe."""
    insert_model(conn, "episodes", _COLUMNS, episode)
    return episode


def get(conn: sqlite3.Connection, episode_id: str) -> Episode | None:
    """Devuelve el episodio por id, o None."""
    row = conn.execute("SELECT * FROM episodes WHERE id = ?", (episode_id,)).fetchone()
    return row_to_model(Episode, row) if row else None


def get_by_hash(conn: sqlite3.Connection, content_hash: str) -> Episode | None:
    """Devuelve el episodio con ese `content_hash` (idempotencia), o None."""
    row = conn.execute("SELECT * FROM episodes WHERE content_hash = ?", (content_hash,)).fetchone()
    return row_to_model(Episode, row) if row else None


def list_recent(conn: sqlite3.Connection, limit: int = 50) -> list[Episode]:
    """Últimos episodios recibidos."""
    rows = conn.execute(
        "SELECT * FROM episodes ORDER BY received_at DESC, id DESC LIMIT ?", (limit,)
    ).fetchall()
    return rows_to_models(Episode, rows)


def total_content_chars(conn: sqlite3.Connection) -> int:
    """Suma de caracteres de todos los episodios (estimación de tokens de contexto completo)."""
    row = conn.execute("SELECT COALESCE(SUM(LENGTH(content)), 0) FROM episodes").fetchone()
    return int(row[0])
