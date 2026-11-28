"""Paso 4 del sueño: resúmenes por entidad con el LLM rápido (prompt `sleep_cycle`).

Solo se resumen entidades con hechos tocados después de su último resumen vigente. En el
MVP las fusiones son deterministas, así que `clusters_json` va vacío (sin Tarea A). Si el
LLM no está disponible (sin clave, replay sin caché, salida inválida) se registra con
`logging.warning` y el ciclo sigue sin resúmenes.
"""

import json
import logging
import sqlite3
from typing import Any

from recall.domain.models import FactStatus
from recall.llm.errors import LLMOutputError, LLMUnavailableError
from recall.llm.gateway import LLMGateway
from recall.llm.schemas import EntitySummary, SleepResult
from recall.store import entities as entity_store
from recall.store import facts as fact_store
from recall.store import summaries as summary_store

logger = logging.getLogger("recall.sleep")

PROMPT_NAME = "sleep_cycle"
MAX_ENTITIES = 10
MAX_FACTS_PER_ENTITY = 30
_SUMMARY_STATUSES = (FactStatus.ACTIVE, FactStatus.SUPERSEDED)


def request_summaries(conn: sqlite3.Connection, gateway: LLMGateway) -> list[EntitySummary]:
    """Pide los resúmenes pendientes. Devuelve [] si no hay nada que resumir o si el LLM
    falla (con aviso en el log). Filtra entidades e ids que no se enviaron."""
    payload = _entities_payload(conn)
    if not payload:
        return []
    try:
        result = gateway.complete_json(
            PROMPT_NAME,
            {"clusters_json": "[]", "entities_json": json.dumps(payload, ensure_ascii=False)},
            SleepResult,
        )
    except (LLMUnavailableError, LLMOutputError, NotImplementedError) as exc:
        logger.warning("ciclo de sueño sin resúmenes: el LLM falló (%s)", exc)
        return []
    sent = {e["entity_id"]: {f["id"] for f in e["facts"]} for e in payload}
    valid: list[EntitySummary] = []
    for item in result.data.summaries:
        allowed = sent.get(item.entity_id)
        if allowed is None or not item.summary.strip():
            continue
        fact_ids = [fid for fid in item.fact_ids if fid in allowed]
        valid.append(item.model_copy(update={"fact_ids": fact_ids}))
    return valid


def store_summaries(conn: sqlite3.Connection, items: list[EntitySummary], commit_id: str) -> int:
    """Marca obsoletos los resúmenes previos e inserta los nuevos. Devuelve cuántos."""
    for item in items:
        summary_store.mark_stale(conn, item.entity_id)
        summary_store.insert(conn, item.entity_id, item.summary, item.fact_ids, commit_id)
    return len(items)


def _entities_payload(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    payload: list[dict[str, Any]] = []
    for entity_id in summary_store.entities_changed_since_summary(conn, MAX_ENTITIES):
        entity = entity_store.get(conn, entity_id)
        facts = [
            f
            for f in fact_store.list_by_entity(conn, entity_id)
            if f.subject_id == entity_id and f.status in _SUMMARY_STATUSES
        ][-MAX_FACTS_PER_ENTITY:]
        if entity is None or not facts:
            continue
        payload.append(
            {
                "entity_id": entity.id,
                "name": entity.name,
                "facts": [
                    {
                        "id": f.id,
                        "statement": f.statement,
                        "predicate": f.predicate,
                        "object": f.object_value,
                        "valid_from": f.valid_from,
                        "valid_to": f.valid_to,
                        "status": f.status.value,
                        "confidence": round(f.confidence, 3),
                        "recorded_at": f.recorded_at,
                    }
                    for f in facts
                ],
            }
        )
    return payload
