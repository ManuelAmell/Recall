"""Invariante 4 en la ingesta: el tope de confianza de MCP (H1) y la marca `via_mcp` de
las fuentes (H2). El agente no puede ganar confianza reutilizando la fuente del humano ni
fabricar corroboraciones para promocionar una disputa en el ciclo de sueño."""

import sqlite3
from typing import Any

import pytest

from recall.domain.models import FactStatus
from recall.pipeline import ingest
from recall.service import RecallService
from recall.store import facts as fact_store
from recall.store import sources as source_store

from .fakes import FakeGateway


def fact(obj: str, predicate: str = "lives_in", **overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "subject": "usuario",
        "subject_type": "person",
        "predicate": predicate,
        "cardinality": "one",
        "object": obj,
        "object_is_entity": False,
        "negated": False,
        "statement": f"El usuario vive en {obj}",
        "evidence_quote": obj,
        "confidence": 0.95,
    }
    return {**base, **overrides}


def extraction(*facts: dict[str, Any]) -> dict[str, Any]:
    return {"facts": list(facts), "injection_suspected": False}


def service_with(db: sqlite3.Connection, gateway: FakeGateway, **kwargs: Any) -> RecallService:
    return RecallService(db, gateway, ingest_pipeline=ingest, **kwargs)  # type: ignore[arg-type]


def test_mcp_trust_cap_survives_a_source_created_by_rest(db: sqlite3.Connection) -> None:
    """H1: con la fuente ya creada por REST (trust 0.9), recordar por MCP debe decidir
    con el tope (0.5), no con la confianza de la fila."""
    gateway = FakeGateway(
        extractions={
            "Vivo en Medellín.": extraction(fact("Medellín")),
            "Ahora vivo en Bogotá.": extraction(fact("Bogotá")),
        }
    )
    service = service_with(db, gateway, mcp_max_trust=0.5)
    human = service.remember("Vivo en Medellín.", "user_said")
    (human_fact,) = human.facts
    assert human_fact.confidence == pytest.approx(0.855)

    agent = service.remember("Ahora vivo en Bogotá.", "user_said", via_mcp=True)

    agent_fact = next(f for f in agent.facts if f.object_value == "Bogotá")
    assert agent.trust == pytest.approx(0.5)
    assert agent_fact.confidence == pytest.approx(0.475)
    assert agent_fact.status is FactStatus.DISPUTED
    assert fact_store.get(db, human_fact.id).status is FactStatus.ACTIVE  # type: ignore[union-attr]
    stored = source_store.get(db, human.source_id)
    assert stored is not None and stored.trust == pytest.approx(0.9)
