"""Repositorio de `predicates`: vocabulario y cardinalidad."""

from __future__ import annotations

import sqlite3

from recall.domain.models import Cardinality, Predicate
from recall.store._sql import row_to_model, rows_to_models

AUTO_DESCRIPTION = "auto"


def get(conn: sqlite3.Connection, name: str) -> Predicate | None:
    """Devuelve el predicado, o None."""
    row = conn.execute("SELECT * FROM predicates WHERE name = ?", (name,)).fetchone()
    return row_to_model(Predicate, row) if row else None


def list_all(conn: sqlite3.Connection) -> list[Predicate]:
    """Todo el vocabulario, por nombre."""
    rows = conn.execute("SELECT * FROM predicates ORDER BY name").fetchall()
    return rows_to_models(Predicate, rows)


def ensure(
    conn: sqlite3.Connection,
    name: str,
    cardinality: Cardinality | str,
    description: str = AUTO_DESCRIPTION,
) -> Predicate:
    """Devuelve el predicado; si no existe lo crea (por defecto con `description='auto'`).

    Si ya existe, conserva su cardinalidad y descripción originales.
    """
    conn.execute(
        "INSERT OR IGNORE INTO predicates (name, cardinality, description) VALUES (?, ?, ?)",
        (name, str(Cardinality(str(cardinality))), description),
    )
    predicate = get(conn, name)
    if predicate is None:
        raise KeyError(f"no se pudo asegurar el predicado: {name}")
    return predicate
