"""Repositorio de `summaries`: resúmenes por entidad del ciclo de sueño.

No hay modelo de dominio para los resúmenes: se devuelven como dict con
`fact_ids` ya deserializado y `stale` como bool.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Sequence
from typing import Any

from recall.domain.ids import new_id, utc_now_iso
from recall.store.facts import fts_query


def insert(
    conn: sqlite3.Connection,
    entity_id: str,
    content: str,
    fact_ids: Sequence[str],
    commit_id: str,
) -> dict[str, Any]:
    """Inserta un resumen nuevo (el trigger mantiene `summaries_fts`)."""
    summary_id = new_id("sum")
    conn.execute(
        "INSERT INTO summaries (id, entity_id, content, fact_ids, commit_id, stale, created_at)"
        " VALUES (?, ?, ?, ?, ?, 0, ?)",
        (summary_id, entity_id, content, json.dumps(list(fact_ids)), commit_id, utc_now_iso()),
    )
    created = get(conn, summary_id)
    if created is None:
        raise RuntimeError(f"el resumen recién insertado no aparece: {summary_id}")
    return created


def get(conn: sqlite3.Connection, summary_id: str) -> dict[str, Any] | None:
    """Devuelve el resumen por id, o None."""
    row = conn.execute("SELECT * FROM summaries WHERE id = ?", (summary_id,)).fetchone()
    return _to_dict(row) if row else None


def latest_for_entity(
    conn: sqlite3.Connection, entity_id: str, include_stale: bool = False
) -> dict[str, Any] | None:
    """Resumen más reciente de una entidad (por defecto solo si no está obsoleto)."""
    sql = "SELECT * FROM summaries WHERE entity_id = ?"
    if not include_stale:
        sql += " AND stale = 0"
    sql += " ORDER BY created_at DESC, rowid DESC LIMIT 1"
    row = conn.execute(sql, (entity_id,)).fetchone()
    return _to_dict(row) if row else None


def mark_stale(conn: sqlite3.Connection, entity_id: str) -> int:
    """Marca obsoletos los resúmenes de una entidad. Devuelve filas afectadas."""
    cur = conn.execute(
        "UPDATE summaries SET stale = 1 WHERE entity_id = ? AND stale = 0", (entity_id,)
    )
    return cur.rowcount


def search_fts(
    conn: sqlite3.Connection, query: str, limit: int = 10, include_stale: bool = False
) -> list[dict[str, Any]]:
    """Búsqueda de texto completo (sin tildes) sobre el contenido de los resúmenes."""
    match = fts_query(query)
    if match is None:
        return []
    sql = (
        "SELECT s.* FROM summaries_fts JOIN summaries s ON s.rowid = summaries_fts.rowid"
        " WHERE summaries_fts MATCH ?"
    )
    if not include_stale:
        sql += " AND s.stale = 0"
    sql += " ORDER BY bm25(summaries_fts) LIMIT ?"
    rows = conn.execute(sql, (match, limit)).fetchall()
    return [_to_dict(row) for row in rows]


def _to_dict(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    data["fact_ids"] = json.loads(data["fact_ids"])
    data["stale"] = bool(data["stale"])
    return data


def entities_changed_since_summary(conn: sqlite3.Connection, limit: int = 10) -> list[str]:
    """Entidades sujeto con hechos tocados por algún commit posterior a su último resumen
    vigente (o sin resumen). Las usa el ciclo de sueño para decidir qué resumir."""
    rows = conn.execute(
        "SELECT f.subject_id, MAX(c.created_at) AS changed_at FROM commit_ops o"
        " JOIN commits c ON c.id = o.commit_id JOIN facts f ON f.id = o.fact_id"
        " WHERE NOT EXISTS (SELECT 1 FROM summaries s WHERE s.entity_id = f.subject_id"
        " AND s.stale = 0 AND s.created_at >= c.created_at)"
        " GROUP BY f.subject_id ORDER BY changed_at DESC, f.subject_id LIMIT ?",
        (limit,),
    ).fetchall()
    return [row["subject_id"] for row in rows]
