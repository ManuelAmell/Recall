"""Repositorio de `facts`: aristas temporales del grafo.

El contenido de un hecho es inmutable. Solo `update_lifecycle` cambia campos de
ciclo de vida (y quien lo llama debe registrar la op en `commit_ops`), y `touch`
actualiza la telemetría de acceso. Nunca se ejecuta DELETE sobre esta tabla.
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from recall.domain.errors import NotFoundError
from recall.domain.ids import utc_now_iso
from recall.domain.models import LIFECYCLE_FIELDS, Fact, FactStatus
from recall.store._sql import insert_model, placeholders, row_to_model, rows_to_models

_COLUMNS = (
    "id",
    "subject_id",
    "predicate",
    "object_value",
    "object_entity_id",
    "statement",
    "evidence_quote",
    "valid_from",
    "recorded_at",
    "source_id",
    "episode_id",
    "llm_confidence",
    "created_commit_id",
    "valid_to",
    "status",
    "status_reason",
    "confidence",
    "superseded_by",
    "conflicts_with",
    "merged_into",
    "decay_score",
    "last_accessed_at",
    "access_count",
)
_TOKEN = re.compile(r"\w+", re.UNICODE)


def insert(conn: sqlite3.Connection, fact: Fact) -> Fact:
    """Inserta un hecho (el trigger mantiene `facts_fts`)."""
    insert_model(conn, "facts", _COLUMNS, fact)
    return fact


def get(conn: sqlite3.Connection, fact_id: str) -> Fact | None:
    """Devuelve el hecho por id, o None."""
    row = conn.execute("SELECT * FROM facts WHERE id = ?", (fact_id,)).fetchone()
    return row_to_model(Fact, row) if row else None


def get_many(conn: sqlite3.Connection, fact_ids: Sequence[str]) -> list[Fact]:
    """Devuelve los hechos existentes de `fact_ids` en el mismo orden."""
    if not fact_ids:
        return []
    rows = conn.execute(
        f"SELECT * FROM facts WHERE id IN ({placeholders(len(fact_ids))})", tuple(fact_ids)
    ).fetchall()
    by_id = {row["id"]: row_to_model(Fact, row) for row in rows}
    return [by_id[fid] for fid in fact_ids if fid in by_id]


def update_lifecycle(conn: sqlite3.Connection, fact_id: str, fields: Mapping[str, Any]) -> Fact:
    """Actualiza solo campos de ciclo de vida. Otro campo → `ValueError`.

    Devuelve el hecho ya actualizado. Si no existe → `NotFoundError`.
    """
    if not fields:
        raise ValueError("update_lifecycle necesita al menos un campo")
    forbidden = sorted(set(fields) - LIFECYCLE_FIELDS)
    if forbidden:
        raise ValueError(f"campos no modificables (contenido inmutable): {forbidden}")
    names = sorted(fields)
    values = [_to_db(fields[name]) for name in names]
    assignments = ", ".join(f"{name} = ?" for name in names)
    cur = conn.execute(f"UPDATE facts SET {assignments} WHERE id = ?", (*values, fact_id))
    if cur.rowcount == 0:
        raise NotFoundError(f"hecho no encontrado: {fact_id}", {"fact_id": fact_id})
    updated = get(conn, fact_id)
    if updated is None:
        raise NotFoundError(f"hecho no encontrado: {fact_id}", {"fact_id": fact_id})
    return updated


def list_active_by_subject_predicate(
    conn: sqlite3.Connection, subject_id: str, predicate: str
) -> list[Fact]:
    """Candidatos de contradicción: hechos activos con el mismo sujeto y predicado."""
    rows = conn.execute(
        "SELECT * FROM facts WHERE subject_id = ? AND predicate = ? AND status = 'active'"
        " ORDER BY recorded_at, id",
        (subject_id, predicate),
    ).fetchall()
    return rows_to_models(Fact, rows)


def list_by_status(
    conn: sqlite3.Connection,
    statuses: Iterable[FactStatus | str] | None = None,
    limit: int | None = None,
) -> list[Fact]:
    """Hechos con alguno de los estados dados (None = todos), por fecha de registro."""
    sql = "SELECT * FROM facts"
    params: list[Any] = []
    status_list = _status_values(statuses)
    if status_list is not None:
        sql += f" WHERE status IN ({placeholders(len(status_list))})"
        params.extend(status_list)
    sql += " ORDER BY recorded_at, id"
    if limit is not None:
        sql += " LIMIT ?"
        params.append(limit)
    return rows_to_models(Fact, conn.execute(sql, params).fetchall())


def list_by_entity(conn: sqlite3.Connection, entity_id: str) -> list[Fact]:
    """Hechos donde la entidad es sujeto u objeto."""
    rows = conn.execute(
        "SELECT * FROM facts WHERE subject_id = ? OR object_entity_id = ? ORDER BY recorded_at, id",
        (entity_id, entity_id),
    ).fetchall()
    return rows_to_models(Fact, rows)


def fts_query(text: str) -> str | None:
    """Convierte texto libre en una consulta FTS5 segura (tokens entre comillas, OR).

    Devuelve None si no hay tokens buscables.
    """
    tokens = _TOKEN.findall(text)
    if not tokens:
        return None
    return " OR ".join('"' + token.replace('"', '""') + '"' for token in tokens)


def search_fts_ranked(
    conn: sqlite3.Connection,
    query: str,
    statuses: Iterable[FactStatus | str] | None = None,
    limit: int = 20,
    subject_id: str | None = None,
) -> list[tuple[Fact, float]]:
    """Búsqueda BM25 sobre `statement`. Devuelve (hecho, score); menor score = mejor.

    `subject_id` restringe la búsqueda a los hechos de esa entidad sujeto.
    """
    match = fts_query(query)
    if match is None:
        return []
    sql = (
        "SELECT f.*, bm25(facts_fts) AS fts_score FROM facts_fts"
        " JOIN facts f ON f.rowid = facts_fts.rowid WHERE facts_fts MATCH ?"
    )
    params: list[Any] = [match]
    status_list = _status_values(statuses)
    if status_list is not None:
        sql += f" AND f.status IN ({placeholders(len(status_list))})"
        params.extend(status_list)
    if subject_id is not None:
        sql += " AND f.subject_id = ?"
        params.append(subject_id)
    sql += " ORDER BY fts_score LIMIT ?"
    params.append(limit)
    rows = conn.execute(sql, params).fetchall()
    return [(row_to_model(Fact, row), float(row["fts_score"])) for row in rows]


def search_fts(
    conn: sqlite3.Connection,
    query: str,
    statuses: Iterable[FactStatus | str] | None = None,
    limit: int = 20,
    subject_id: str | None = None,
) -> list[Fact]:
    """Búsqueda de texto completo (sin tildes, por relevancia) sobre `statement`."""
    return [fact for fact, _ in search_fts_ranked(conn, query, statuses, limit, subject_id)]


def touch(conn: sqlite3.Connection, fact_ids: Sequence[str], at: str | None = None) -> int:
    """Registra un acceso (telemetría no versionada). Devuelve filas actualizadas."""
    if not fact_ids:
        return 0
    cur = conn.execute(
        "UPDATE facts SET last_accessed_at = ?, access_count = access_count + 1"
        f" WHERE id IN ({placeholders(len(fact_ids))})",
        (at or utc_now_iso(), *fact_ids),
    )
    return cur.rowcount


def _status_values(statuses: Iterable[FactStatus | str] | None) -> list[str] | None:
    if statuses is None:
        return None
    values = [str(FactStatus(str(status))) for status in statuses]
    if not values:
        raise ValueError("la lista de estados no puede estar vacía")
    return values


def _to_db(value: Any) -> Any:
    if isinstance(value, FactStatus):
        return value.value
    return value
