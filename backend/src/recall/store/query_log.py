"""Repositorio de `query_log`: métricas por consulta (panel y benchmark)."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Sequence
from typing import Any

from recall.domain.ids import utc_now_iso


def insert(
    conn: sqlite3.Connection,
    *,
    question: str,
    retrieval_ms: int,
    total_ms: int,
    input_tokens: int,
    output_tokens: int,
    fact_ids: Sequence[str],
    system: str = "recall",
    valid_at: str | None = None,
    as_of_commit: str | None = None,
    fullctx_tokens: int | None = None,
    invalid_citations: int = 0,
    created_at: str | None = None,
) -> int:
    """Registra una consulta. Devuelve su id."""
    cur = conn.execute(
        "INSERT INTO query_log (question, system, valid_at, as_of_commit, retrieval_ms,"
        " total_ms, input_tokens, output_tokens, fullctx_tokens, fact_ids,"
        " invalid_citations, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            question,
            system,
            valid_at,
            as_of_commit,
            retrieval_ms,
            total_ms,
            input_tokens,
            output_tokens,
            fullctx_tokens,
            json.dumps(list(fact_ids)),
            invalid_citations,
            created_at or utc_now_iso(),
        ),
    )
    if cur.lastrowid is None:
        raise RuntimeError("SQLite no devolvió el id del registro de consulta")
    return cur.lastrowid


def list_recent(
    conn: sqlite3.Connection, limit: int = 50, system: str | None = None
) -> list[dict[str, Any]]:
    """Últimas consultas registradas (con `fact_ids` deserializado)."""
    if system is None:
        rows = conn.execute("SELECT * FROM query_log ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM query_log WHERE system = ? ORDER BY id DESC LIMIT ?", (system, limit)
        ).fetchall()
    return [{**dict(row), "fact_ids": json.loads(row["fact_ids"])} for row in rows]


def stats(conn: sqlite3.Connection, system: str = "recall") -> dict[str, Any]:
    """Agregados para el panel: nº de consultas, medias de latencia y tokens."""
    row = conn.execute(
        "SELECT COUNT(*) AS queries, AVG(total_ms) AS avg_total_ms,"
        " AVG(retrieval_ms) AS avg_retrieval_ms, AVG(input_tokens) AS avg_input_tokens,"
        " AVG(fullctx_tokens) AS avg_fullctx_tokens,"
        " SUM(invalid_citations) AS invalid_citations FROM query_log WHERE system = ?",
        (system,),
    ).fetchone()
    return dict(row)


def measurements(conn: sqlite3.Connection, system: str = "recall") -> list[dict[str, Any]]:
    """Latencias y tokens de cada consulta del sistema (para percentiles en Python)."""
    rows = conn.execute(
        "SELECT retrieval_ms, total_ms, input_tokens, fullctx_tokens FROM query_log"
        " WHERE system = ? ORDER BY id",
        (system,),
    ).fetchall()
    return [dict(row) for row in rows]
