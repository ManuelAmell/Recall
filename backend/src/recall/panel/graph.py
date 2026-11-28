"""Grafo del panel: entidades como nodos, hechos con objeto-entidad como aristas y el
resto como literales.

- `as_of_commit`: el ciclo de vida de cada hecho sale de `versioning.state_as_of`; los
  hechos creados después de ese commit no aparecen.
- `valid_at`: tiempo del mundo (docs/02 §3): `valid_from <= t < valid_to` (NULL = abierto).
- Por defecto se excluyen `archived` y `rejected` (se piden con `include`).
"""

import sqlite3
from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict

from recall.domain.errors import NotFoundError, ValidationError
from recall.domain.models import Entity, EntityType, Fact, FactStatus
from recall.store import commits as commit_store
from recall.store import entities as entity_store
from recall.store import facts as fact_store
from recall.versioning import state_as_of

HIDDEN_BY_DEFAULT: frozenset[FactStatus] = frozenset({FactStatus.ARCHIVED, FactStatus.REJECTED})
_OUT = ConfigDict(frozen=True)


class GraphNode(BaseModel):
    """Entidad del grafo."""

    model_config = _OUT

    id: str
    label: str
    type: EntityType


class GraphEdge(BaseModel):
    """Hecho cuyo objeto es otra entidad."""

    model_config = _OUT

    id: str
    source: str
    target: str
    predicate: str
    status: FactStatus
    confidence: float


class GraphLiteral(BaseModel):
    """Hecho cuyo objeto es un valor literal."""

    model_config = _OUT

    fact_id: str
    entity_id: str
    predicate: str
    value: str
    status: FactStatus


class Graph(BaseModel):
    """Grafo completo para una vista del panel."""

    model_config = _OUT

    as_of_commit: str | None
    nodes: list[GraphNode]
    edges: list[GraphEdge]
    literals: list[GraphLiteral]


def parse_include(raw: str | None) -> frozenset[FactStatus]:
    """`"archived,rejected"` → estados ocultos que se quieren ver. Solo admite esos dos."""
    if raw is None or not raw.strip():
        return frozenset()
    wanted: set[FactStatus] = set()
    for item in (part.strip() for part in raw.split(",")):
        if not item:
            continue
        try:
            status = FactStatus(item)
        except ValueError as exc:
            raise ValidationError("valor de include desconocido", {"include": item}) from exc
        if status not in HIDDEN_BY_DEFAULT:
            raise ValidationError("include solo admite archived y rejected", {"include": item})
        wanted.add(status)
    return frozenset(wanted)


def normalize_valid_at(raw: str | None) -> str | None:
    """Fecha `YYYY-MM-DD` tal cual; fecha y hora → ISO 8601 UTC (sin zona = UTC)."""
    if raw is None or not raw.strip():
        return None
    value = raw.strip()
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValidationError("valid_at no es una fecha ISO 8601", {"valid_at": raw}) from exc
    if len(value) == 10:
        return parsed.date().isoformat()
    aware = parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)
    return aware.isoformat()


def build_graph(
    conn: sqlite3.Connection,
    *,
    as_of_commit: str | None = None,
    valid_at: str | None = None,
    include: Iterable[FactStatus] = (),
) -> Graph:
    """Construye el grafo. Sin `as_of_commit` usa el estado actual y devuelve HEAD."""
    visible = (set(FactStatus) - HIDDEN_BY_DEFAULT) | set(include)
    if as_of_commit is None:
        head = commit_store.head(conn)
        commit_id = head.id if head else None
        candidates = fact_store.list_by_status(conn, sorted(visible))
    else:
        if commit_store.get(conn, as_of_commit) is None:
            raise NotFoundError(
                f"commit no encontrado: {as_of_commit}", {"commit_id": as_of_commit}
            )
        commit_id = as_of_commit
        candidates = _facts_as_of(conn, as_of_commit)
    facts = [
        f
        for f in candidates
        if f.status in visible and (valid_at is None or _valid_at(f, valid_at))
    ]
    return _assemble(conn, commit_id, facts)


def _facts_as_of(conn: sqlite3.Connection, commit_id: str) -> list[Fact]:
    """Hechos existentes en `commit_id` con su ciclo de vida de ese momento."""
    state = state_as_of(conn, commit_id)
    current = fact_store.get_many(conn, list(state))
    return [_with_lifecycle(f, state[f.id]) for f in current]


def _with_lifecycle(fact: Fact, lifecycle: dict[str, Any]) -> Fact:
    return Fact.model_validate({**fact.model_dump(), **lifecycle})


def _valid_at(fact: Fact, t: str) -> bool:
    starts_ok = fact.valid_from is None or fact.valid_from <= t
    ends_ok = fact.valid_to is None or fact.valid_to > t
    return starts_ok and ends_ok


def _assemble(conn: sqlite3.Connection, commit_id: str | None, facts: list[Fact]) -> Graph:
    edges: list[GraphEdge] = []
    literals: list[GraphLiteral] = []
    entity_ids: list[str] = []
    for fact in facts:
        entity_ids.append(fact.subject_id)
        if fact.object_entity_id:
            entity_ids.append(fact.object_entity_id)
            edges.append(
                GraphEdge(
                    id=fact.id,
                    source=fact.subject_id,
                    target=fact.object_entity_id,
                    predicate=fact.predicate,
                    status=fact.status,
                    confidence=fact.confidence,
                )
            )
        else:
            literals.append(
                GraphLiteral(
                    fact_id=fact.id,
                    entity_id=fact.subject_id,
                    predicate=fact.predicate,
                    value=fact.object_value,
                    status=fact.status,
                )
            )
    nodes = [_node(conn, entity_id) for entity_id in dict.fromkeys(entity_ids)]
    return Graph(as_of_commit=commit_id, nodes=nodes, edges=edges, literals=literals)


def _node(conn: sqlite3.Connection, entity_id: str) -> GraphNode:
    entity: Entity | None = entity_store.get(conn, entity_id)
    if entity is None:
        raise NotFoundError(f"entidad no encontrada: {entity_id}", {"entity_id": entity_id})
    return GraphNode(id=entity.id, label=entity.name, type=entity.type)
