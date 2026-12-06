"""Recuperación de hechos para `recall` y `search_facts` (sin LLM).

Flujo (ARCHITECTURE.md §4):
1. Entidades mencionadas en la pregunta (match del nombre canónico como n-grama).
2. Candidatos: hechos de esas entidades + FTS5 (`facts.search_fts_ranked`).
3. `score = relevancia × confidence × decay_score`, donde la relevancia combina el
   BM25 normalizado y si el hecho es de una entidad mencionada.
4. Expansión de un salto (sin LLM): se añaden, por debajo de los directos, los hechos
   utilizables cuyo sujeto es el sujeto o el objeto-entidad de un hecho entregado que
   enlaza dos entidades. Los disputados que compiten con un hecho añadido van aparte.
5. En `facts` van los activos (y los `superseded` solo si `valid_at` cae en su
   vigencia, docs/02 §3). Los `disputed` relacionados van aparte. Nunca `rejected`
   ni `archived`.

`as_of_commit` reconstruye el ciclo de vida de cada hecho tal como estaba en ese
commit (`versioning.state_as_of`); los hechos creados después no existen.
"""

from __future__ import annotations

import re
import sqlite3
import time
from collections.abc import Iterable, Sequence
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from recall.domain.errors import ValidationError
from recall.domain.models import LIFECYCLE_FIELDS, Entity, Fact, FactStatus
from recall.store import entities as entity_store
from recall.store import facts as fact_store
from recall.versioning import state_as_of

MAX_FACTS_LIMIT = 50
ENTITY_WEIGHT = 0.5
"""Peso de "el hecho es de una entidad mencionada" en la relevancia (el resto es BM25)."""
_FTS_POOL_MIN = 100
EXPANSION_FACTOR = 0.5
"""Los hechos añadidos por expansión puntúan como máximo la mitad del directo más bajo."""
_TOKEN = re.compile(r"\w+", re.UNICODE)


class ScoredFact(BaseModel):
    """Hecho candidato con su score final (mayor = mejor)."""

    model_config = ConfigDict(frozen=True)

    fact: Fact
    score: float


class RetrievalResult(BaseModel):
    """Salida de `retrieve`: hechos utilizables, disputados relacionados y latencia."""

    model_config = ConfigDict(frozen=True)

    facts: list[Fact]
    disputed: list[Fact]
    retrieval_ms: int
    scores: dict[str, float] = Field(default_factory=dict)


def retrieve(
    conn: sqlite3.Connection,
    question: str,
    *,
    valid_at: str | None = None,
    as_of_commit: str | None = None,
    max_facts: int = 20,
) -> RetrievalResult:
    """Top-`max_facts` hechos relevantes para `question` y los disputados relacionados."""
    _check_limit(max_facts)
    started = time.perf_counter()
    lifecycle = state_as_of(conn, as_of_commit) if as_of_commit is not None else None

    entity_ids = {e.id for e in mentioned_entities(conn, question)}
    relevance = _candidate_relevance(conn, question, entity_ids, max_facts)
    candidates = _apply_lifecycle(fact_store.get_many(conn, list(relevance)), lifecycle)

    usable: list[ScoredFact] = []
    disputed: list[ScoredFact] = []
    for fact in candidates:
        scored = ScoredFact(fact=fact, score=_score(fact, relevance[fact.id]))
        if fact.status is FactStatus.DISPUTED:
            disputed.append(scored)
        elif _is_usable(fact, valid_at):
            usable.append(scored)

    top = _top(usable, max_facts)
    expanded, rivals = _expand(conn, top, usable, set(relevance), lifecycle, valid_at)
    usable.extend(expanded)
    added = _top(expanded, max_facts - len(top))
    added_ids = {f.id for f in added}
    disputed.extend(s for s in rivals if s.fact.conflicts_with in added_ids)
    top = [*top, *added]
    delivered = {f.id for f in top}
    related = _top([s for s in disputed if _is_related(s.fact, delivered, entity_ids)], max_facts)
    elapsed = int((time.perf_counter() - started) * 1000)
    scores = {s.fact.id: round(s.score, 6) for s in [*usable, *disputed]}
    return RetrievalResult(
        facts=top,
        disputed=related,
        retrieval_ms=elapsed,
        scores={fid: scores[fid] for fid in [*delivered, *(f.id for f in related)]},
    )


def search_facts(
    conn: sqlite3.Connection,
    query: str,
    entity: str | None = None,
    status: Sequence[FactStatus | str] | None = None,
    limit: int = 20,
) -> list[Fact]:
    """Búsqueda sin LLM (MCP `search_facts`, `GET /api/facts`). Por defecto solo activos.

    `entity` es el nombre de la entidad sujeto (se compara por nombre canónico). Si la
    consulta no tiene términos buscables, devuelve los hechos de la entidad o del estado.
    """
    if limit < 1 or limit > 500:
        raise ValidationError("limit debe estar entre 1 y 500", {"limit": limit})
    statuses = _parse_statuses(status)
    subject_id: str | None = None
    if entity is not None and entity.strip():
        found = entity_store.find_by_canonical(conn, entity)
        if found is None:
            return []
        subject_id = found.id
    if fact_store.fts_query(query) is not None:
        ranked = fact_store.search_fts_ranked(conn, query, statuses, limit, subject_id)
        return [fact for fact, _ in ranked]
    if subject_id is not None:
        allowed = set(statuses)
        by_entity = fact_store.list_by_entity(conn, subject_id)
        return [f for f in by_entity if f.subject_id == subject_id and f.status in allowed][:limit]
    return fact_store.list_by_status(conn, statuses, limit)


def mentioned_entities(conn: sqlite3.Connection, question: str) -> list[Entity]:
    """Entidades cuyo nombre canónico aparece en la pregunta como secuencia de palabras."""
    haystack = f" {' '.join(_tokens(question))} "
    if not haystack.strip():
        return []
    found: list[Entity] = []
    for entity in entity_store.list_all(conn):
        needle = " ".join(_tokens(entity.canonical_name))
        if needle and f" {needle} " in haystack:
            found.append(entity)
    return found


def in_valid_window(fact: Fact, at: str) -> bool:
    """`valid_from <= at < valid_to` (extremos nulos = abiertos), comparando en ISO."""
    point = _norm_ts(at)
    if fact.valid_from is not None and _norm_ts(fact.valid_from) > point:
        return False
    return fact.valid_to is None or _norm_ts(fact.valid_to) > point


# --- internos ---


def _candidate_relevance(
    conn: sqlite3.Connection, question: str, entity_ids: set[str], max_facts: int
) -> dict[str, float]:
    """fact_id → relevancia en [0, 1] (BM25 normalizado y bonus por entidad)."""
    pool = max(_FTS_POOL_MIN, max_facts * 5)
    ranked = fact_store.search_fts_ranked(conn, question, statuses=None, limit=pool)
    best = max((abs(score) for _, score in ranked), default=0.0)
    bm25: dict[str, float] = {
        fact.id: (abs(score) / best if best > 0 else 0.0) for fact, score in ranked
    }
    entity_hits: set[str] = set()
    for entity_id in entity_ids:
        entity_hits.update(f.id for f in fact_store.list_by_entity(conn, entity_id))
    weight = ENTITY_WEIGHT if entity_ids else 0.0
    return {
        fid: (1.0 - weight) * bm25.get(fid, 0.0) + weight * (1.0 if fid in entity_hits else 0.0)
        for fid in [*bm25, *entity_hits]
    }


def _expand(
    conn: sqlite3.Connection,
    top: Sequence[Fact],
    usable: Sequence[ScoredFact],
    seen: set[str],
    lifecycle: dict[str, dict[str, Any]] | None,
    valid_at: str | None,
) -> tuple[list[ScoredFact], list[ScoredFact]]:
    """Hechos utilizables y disputados de las entidades vecinas, sin repetir candidatos.
    Los utilizables nunca son disputados, rechazados ni archivados (`_is_usable`)."""
    linked = [f for f in top if f.object_entity_id is not None]
    hubs = {f.subject_id for f in linked} | {str(f.object_entity_id) for f in linked}
    if not hubs:
        return [], []
    delivered = {f.id for f in top}
    floor = min((s.score for s in usable if s.fact.id in delivered), default=1.0)
    found: dict[str, Fact] = {}
    for hub in sorted(hubs):
        for fact in fact_store.list_by_entity(conn, hub):
            if fact.subject_id == hub and fact.id not in seen:
                found[fact.id] = fact
    scored = [
        ScoredFact(fact=fact, score=_score(fact, EXPANSION_FACTOR * floor))
        for fact in _apply_lifecycle(found.values(), lifecycle)
    ]
    return (
        [s for s in scored if _is_usable(s.fact, valid_at)],
        [s for s in scored if s.fact.status is FactStatus.DISPUTED],
    )


def _apply_lifecycle(
    facts: Iterable[Fact], lifecycle: dict[str, dict[str, Any]] | None
) -> list[Fact]:
    """Con `as_of_commit`, sustituye el ciclo de vida por el de ese commit."""
    if lifecycle is None:
        return list(facts)
    result: list[Fact] = []
    for fact in facts:
        state = lifecycle.get(fact.id)
        if state is None:
            continue
        updates = {k: v for k, v in state.items() if k in LIFECYCLE_FIELDS}
        if "status" in updates:
            updates["status"] = FactStatus(str(updates["status"]))
        result.append(fact.model_copy(update=updates))
    return result


def _is_usable(fact: Fact, valid_at: str | None) -> bool:
    if valid_at is None:
        return fact.status is FactStatus.ACTIVE
    if fact.status not in (FactStatus.ACTIVE, FactStatus.SUPERSEDED):
        return False
    return in_valid_window(fact, valid_at)


def _is_related(fact: Fact, delivered: set[str], entity_ids: set[str]) -> bool:
    """Un disputado es relevante si compite con un hecho entregado o es de una entidad
    mencionada; si la pregunta no menciona entidades, basta con el match FTS."""
    if fact.conflicts_with is not None and fact.conflicts_with in delivered:
        return True
    if not entity_ids:
        return True
    return fact.subject_id in entity_ids or fact.object_entity_id in entity_ids


def _score(fact: Fact, relevance: float) -> float:
    return relevance * fact.confidence * fact.decay_score


def _top(scored: Sequence[ScoredFact], limit: int) -> list[Fact]:
    positive = [s for s in scored if s.score > 0]
    ordered = sorted(positive, key=lambda s: (-s.score, s.fact.recorded_at, s.fact.id))
    return [s.fact for s in ordered[:limit]]


def _tokens(text: str) -> list[str]:
    return _TOKEN.findall(entity_store.canonicalize(text))


def _norm_ts(value: str) -> str:
    """Normaliza ISO 8601 para comparar fechas con y sin hora (`2026-06-02` = medianoche)."""
    text = value.strip().replace(" ", "T")
    if text.endswith("Z"):
        text = text[:-1]
    if text.endswith("+00:00"):
        text = text[:-6]
    if len(text) == 10:
        text += "T00:00:00"
    return text


def _parse_statuses(status: Sequence[FactStatus | str] | None) -> list[str]:
    if status is None or len(status) == 0:
        return [FactStatus.ACTIVE.value]
    try:
        return [FactStatus(str(s)).value for s in status]
    except ValueError as exc:
        raise ValidationError(
            "estado de hecho desconocido", {"status": [str(s) for s in status]}
        ) from exc


def _check_limit(max_facts: int) -> None:
    if max_facts < 1 or max_facts > MAX_FACTS_LIMIT:
        raise ValidationError(
            f"max_facts debe estar entre 1 y {MAX_FACTS_LIMIT}", {"max_facts": max_facts}
        )


__all__ = [
    "MAX_FACTS_LIMIT",
    "RetrievalResult",
    "ScoredFact",
    "in_valid_window",
    "mentioned_entities",
    "retrieve",
    "search_facts",
]
