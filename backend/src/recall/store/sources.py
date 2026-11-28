"""Repositorio de `sources`: quién dijo algo y cuánto confiamos en ese origen."""

from __future__ import annotations

import sqlite3

from recall.domain.errors import NotFoundError
from recall.domain.ids import new_id, utc_now_iso
from recall.domain.models import Origin, Source
from recall.store._sql import insert_model, row_to_model, rows_to_models

_COLUMNS = ("id", "origin", "uri", "label", "trust", "created_at", "via_mcp")


def get(conn: sqlite3.Connection, source_id: str) -> Source | None:
    """Devuelve la fuente por id, o None."""
    row = conn.execute("SELECT * FROM sources WHERE id = ?", (source_id,)).fetchone()
    return row_to_model(Source, row) if row else None


def find(conn: sqlite3.Connection, origin: Origin | str, uri: str | None) -> Source | None:
    """Busca una fuente por (origin, uri); `uri=None` equivale a cadena vacía."""
    row = conn.execute(
        "SELECT * FROM sources WHERE origin = ? AND COALESCE(uri, '') = COALESCE(?, '')",
        (str(origin), uri),
    ).fetchone()
    return row_to_model(Source, row) if row else None


def get_or_create(
    conn: sqlite3.Connection,
    origin: Origin | str,
    uri: str | None,
    label: str,
    trust: float,
    *,
    via_mcp: bool = False,
) -> Source:
    """Devuelve la fuente (origin, uri) o la crea. Si ya existe NO cambia su confianza.

    `via_mcp=True` marca la fuente como entrada del agente, también cuando la fila ya
    existía (una fuente usada por el humano y por MCP deja de valer como corroboración).
    """
    existing = find(conn, origin, uri)
    if existing is not None:
        if via_mcp and not existing.via_mcp:
            conn.execute("UPDATE sources SET via_mcp = 1 WHERE id = ?", (existing.id,))
            return existing.model_copy(update={"via_mcp": True})
        return existing
    source = Source(
        id=new_id("src"),
        origin=Origin(str(origin)),
        uri=uri,
        label=label,
        trust=trust,
        created_at=utc_now_iso(),
        via_mcp=via_mcp,
    )
    insert_model(conn, "sources", _COLUMNS, source)
    return source


def update_trust(conn: sqlite3.Connection, source_id: str, trust: float) -> Source:
    """Cambia la confianza de una fuente (operación solo para humanos)."""
    if not 0.0 <= trust <= 1.0:
        raise ValueError(f"trust fuera de rango [0, 1]: {trust}")
    cur = conn.execute("UPDATE sources SET trust = ? WHERE id = ?", (trust, source_id))
    if cur.rowcount == 0:
        raise NotFoundError(f"fuente no encontrada: {source_id}", {"source_id": source_id})
    updated = get(conn, source_id)
    if updated is None:
        raise NotFoundError(f"fuente no encontrada: {source_id}", {"source_id": source_id})
    return updated


def list_all(conn: sqlite3.Connection) -> list[Source]:
    """Todas las fuentes, por fecha de creación."""
    rows = conn.execute("SELECT * FROM sources ORDER BY created_at, id").fetchall()
    return rows_to_models(Source, rows)
