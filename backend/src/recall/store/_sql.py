"""Utilidades internas de los repositorios (conversión fila ↔ modelo e inserciones).

Los nombres de tabla y columna salen siempre de constantes del propio módulo
(nunca de datos externos); los valores van siempre como parámetros ``?``.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping, Sequence
from typing import Any

from pydantic import BaseModel


def row_to_model[M: BaseModel](model: type[M], row: sqlite3.Row | Mapping[str, Any]) -> M:
    """Convierte una fila en un modelo, ignorando columnas que el modelo no declara."""
    data = dict(row)
    allowed = model.model_fields.keys()
    return model.model_validate({k: v for k, v in data.items() if k in allowed})


def rows_to_models[M: BaseModel](model: type[M], rows: Sequence[sqlite3.Row]) -> list[M]:
    """Convierte una lista de filas en modelos."""
    return [row_to_model(model, row) for row in rows]


def insert_values(
    conn: sqlite3.Connection, table: str, columns: Sequence[str], data: Mapping[str, Any]
) -> sqlite3.Cursor:
    """Inserta en ``table`` las ``columns`` (constantes) tomando los valores de ``data``."""
    cols = ", ".join(columns)
    marks = ", ".join("?" for _ in columns)
    return conn.execute(
        f"INSERT INTO {table} ({cols}) VALUES ({marks})",
        tuple(data.get(column) for column in columns),
    )


def insert_model(
    conn: sqlite3.Connection, table: str, columns: Sequence[str], model: BaseModel
) -> sqlite3.Cursor:
    """Inserta un modelo Pydantic (serializado en modo JSON: enums → valores)."""
    return insert_values(conn, table, columns, model.model_dump(mode="json"))


def placeholders(count: int) -> str:
    """Devuelve ``?, ?, …`` para una cláusula ``IN``."""
    if count < 1:
        raise ValueError("una cláusula IN necesita al menos un valor")
    return ", ".join("?" for _ in range(count))
