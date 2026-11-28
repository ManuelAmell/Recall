"""Línea de vida de los hechos (`fact_history`, docs/03 §1). Solo lectura.

Dos modos excluyentes:
- `entity` + `predicate`: todos los hechos de ese sujeto con ese predicado, en cualquier
  estado (activos, sustituidos, en disputa, rechazados y archivados).
- `fact_id`: el linaje de ese hecho dentro de su par sujeto/predicado, siguiendo
  `superseded_by` y `conflicts_with` en ambos sentidos.

Orden cronológico por `valid_from` (o `recorded_at` si falta).
"""

import sqlite3
from collections import deque

from recall.domain.errors import NotFoundError, ValidationError
from recall.domain.models import Fact
from recall.store import entities as entity_store
from recall.store import facts as fact_store


def fact_history(
    conn: sqlite3.Connection,
    *,
    entity: str | None = None,
    predicate: str | None = None,
    fact_id: str | None = None,
) -> list[Fact]:
    """Hechos de la línea de vida pedida, del más antiguo al más reciente."""
    if fact_id is not None:
        if entity is not None or predicate is not None:
            raise ValidationError(
                "usa `fact_id` o bien `entity` + `predicate`, no ambos",
                {"fields": ["fact_id", "entity", "predicate"]},
            )
        return _sorted(_lineage(conn, fact_id))
    if entity is None or predicate is None:
        raise ValidationError(
            "fact_history necesita `fact_id` o bien `entity` + `predicate`",
            {"fields": ["fact_id", "entity", "predicate"]},
        )
    found = entity_store.find_by_canonical(conn, entity)
    if found is None:
        raise NotFoundError(f"entidad no encontrada: {entity}", {"entity": entity})
    return _sorted(_same_pair(conn, found.id, predicate))


def _same_pair(conn: sqlite3.Connection, subject_id: str, predicate: str) -> list[Fact]:
    return [
        f
        for f in fact_store.list_by_entity(conn, subject_id)
        if f.subject_id == subject_id and f.predicate == predicate
    ]


def _lineage(conn: sqlite3.Connection, fact_id: str) -> list[Fact]:
    start = fact_store.get(conn, fact_id)
    if start is None:
        raise NotFoundError(f"hecho no encontrado: {fact_id}", {"fact_id": fact_id})
    pool = {f.id: f for f in _same_pair(conn, start.subject_id, start.predicate)}
    neighbours: dict[str, set[str]] = {fid: set() for fid in pool}
    for fact in pool.values():
        for linked in (fact.superseded_by, fact.conflicts_with):
            if linked in pool:
                neighbours[fact.id].add(linked)
                neighbours[linked].add(fact.id)
    seen = {start.id}
    queue = deque([start.id])
    while queue:
        for nxt in neighbours.get(queue.popleft(), set()) - seen:
            seen.add(nxt)
            queue.append(nxt)
    return [pool.get(fid, start) for fid in seen]


def _sorted(facts: list[Fact]) -> list[Fact]:
    return sorted(facts, key=lambda f: (f.valid_from or f.recorded_at, f.recorded_at, f.id))
