"""Repositorio de `entities`: nodos del grafo y su nombre canónico."""

from __future__ import annotations

import re
import sqlite3
import unicodedata

from recall.domain.ids import new_id, utc_now_iso
from recall.domain.models import Entity, EntityType
from recall.store._sql import insert_model, row_to_model, rows_to_models

_COLUMNS = ("id", "name", "canonical_name", "type", "merged_into", "created_at")
_SPACES = re.compile(r"\s+")


def canonicalize(name: str) -> str:
    """Nombre canónico: minúsculas, sin tildes, sin espacios extremos y colapsados."""
    decomposed = unicodedata.normalize("NFKD", name)
    no_marks = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return _SPACES.sub(" ", no_marks).strip().lower()


def get(conn: sqlite3.Connection, entity_id: str) -> Entity | None:
    """Devuelve la entidad por id, o None."""
    row = conn.execute("SELECT * FROM entities WHERE id = ?", (entity_id,)).fetchone()
    return row_to_model(Entity, row) if row else None


def find_by_canonical(conn: sqlite3.Connection, name: str) -> Entity | None:
    """Busca la entidad vigente (no fusionada) cuyo nombre canónico coincide con `name`."""
    row = conn.execute(
        "SELECT * FROM entities WHERE canonical_name = ? AND merged_into IS NULL",
        (canonicalize(name),),
    ).fetchone()
    return row_to_model(Entity, row) if row else None


def get_or_create(conn: sqlite3.Connection, name: str, type: EntityType | str) -> Entity:
    """Devuelve la entidad con ese nombre canónico o la crea con el tipo indicado."""
    canonical = canonicalize(name)
    if not canonical:
        raise ValueError("el nombre de la entidad no puede estar vacío")
    existing = find_by_canonical(conn, canonical)
    if existing is not None:
        return existing
    entity = Entity(
        id=new_id("ent"),
        name=name.strip(),
        canonical_name=canonical,
        type=EntityType(str(type)),
        created_at=utc_now_iso(),
    )
    insert_model(conn, "entities", _COLUMNS, entity)
    return entity


def list_all(conn: sqlite3.Connection, include_merged: bool = False) -> list[Entity]:
    """Todas las entidades (por defecto, solo las no fusionadas)."""
    if include_merged:
        rows = conn.execute("SELECT * FROM entities ORDER BY created_at, id").fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM entities WHERE merged_into IS NULL ORDER BY created_at, id"
        ).fetchall()
    return rows_to_models(Entity, rows)
