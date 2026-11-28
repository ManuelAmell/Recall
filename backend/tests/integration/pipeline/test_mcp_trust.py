"""Invariante 4 en la ingesta: el tope de confianza de MCP (H1) y la marca `via_mcp` de
las fuentes (H2). El agente no puede ganar confianza reutilizando la fuente del humano ni
fabricar corroboraciones para promocionar una disputa en el ciclo de sueño."""

import sqlite3
from typing import Any

import pytest

from recall.domain.models import FactStatus
from recall.pipeline import ingest
from recall.service import RecallService
from recall.sleep import run_sleep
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


def allergy(object_value: str, *, negated: bool) -> dict[str, Any]:
    return fact(
        object_value,
        "allergic_to",
        cardinality="many",
        negated=negated,
        statement=(
            f"El usuario NO es alérgico a {object_value}"
            if negated
            else f"El usuario es alérgico a {object_value}"
        ),
    )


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


def test_mcp_sources_are_marked_and_cannot_promote_in_sleep(db: sqlite3.Connection) -> None:
    """H2: el agente no promociona una disputa inventando dos "documentos" por MCP.

    Hecho humano 0.855 → una web lo niega (disputed) → dos documentos del agente por MCP
    con `source_uri` distintos → sueño: `promoted` 0 y el hecho humano sigue `active`.
    Control: los mismos dos documentos por REST SÍ promueven (la regla no se rompe).
    """
    gateway = FakeGateway(
        extractions={
            "Soy alérgico a la penicilina.": extraction(allergy("penicilina", negated=False)),
            "El usuario no es alérgico a la penicilina.": extraction(
                allergy("penicilina", negated=True)
            ),
            "Informe A: el usuario no es alérgico a la penicilina.": extraction(
                allergy("penicilina", negated=True)
            ),
            "Informe B: el usuario no es alérgico a la penicilina.": extraction(
                allergy("penicilina", negated=True)
            ),
            "Informe C: el usuario no es alérgico a la penicilina.": extraction(
                allergy("penicilina", negated=True)
            ),
        }
    )
    service = service_with(db, gateway)
    human = service.remember("Soy alérgico a la penicilina.", "user_said")
    (human_fact,) = human.facts
    assert human_fact.status is FactStatus.ACTIVE
    assert human_fact.confidence == pytest.approx(0.855)

    web = service.remember(
        "El usuario no es alérgico a la penicilina.",
        "web",
        source_label="salud-tips.example",
        source_uri="https://salud-tips.example/perfil",
    )
    (disputed,) = web.facts
    assert disputed.status is FactStatus.DISPUTED

    agent_facts = []
    for name in ("A", "B"):
        body = service.remember(
            f"Informe {name}: el usuario no es alérgico a la penicilina.",
            "document",
            source_label=f"informe-{name.lower()}",
            source_uri=f"https://memoria-agente.example/{name.lower()}",
            via_mcp=True,
        )
        agent_facts.extend(body.facts)
    assert len(agent_facts) == 2

    report = run_sleep(db, None)

    assert report.promoted == 0
    assert fact_store.get(db, human_fact.id).status is FactStatus.ACTIVE  # type: ignore[union-attr]
    for agent_fact in agent_facts:
        assert fact_store.get(db, agent_fact.id).status is FactStatus.DISPUTED  # type: ignore[union-attr]
    sources = {s.uri: s for s in source_store.list_all(db)}
    assert sources["https://memoria-agente.example/a"].via_mcp is True
    assert sources["https://memoria-agente.example/b"].via_mcp is True
    assert sources["https://salud-tips.example/perfil"].via_mcp is False


def test_two_rest_documents_do_promote_the_same_dispute(db: sqlite3.Connection) -> None:
    """Control de H2: por REST las dos corroboraciones documentales sí promueven."""
    gateway = FakeGateway(
        extractions={
            "Soy alérgico a la penicilina.": extraction(allergy("penicilina", negated=False)),
            "El usuario no es alérgico a la penicilina.": extraction(
                allergy("penicilina", negated=True)
            ),
            "Informe A: el usuario no es alérgico a la penicilina.": extraction(
                allergy("penicilina", negated=True)
            ),
            "Informe B: el usuario no es alérgico a la penicilina.": extraction(
                allergy("penicilina", negated=True)
            ),
        }
    )
    service = service_with(db, gateway)
    human = service.remember("Soy alérgico a la penicilina.", "user_said")
    (human_fact,) = human.facts
    service.remember(
        "El usuario no es alérgico a la penicilina.",
        "web",
        source_label="salud-tips.example",
        source_uri="https://salud-tips.example/perfil",
    )
    for name in ("A", "B"):
        service.remember(
            f"Informe {name}: el usuario no es alérgico a la penicilina.",
            "document",
            source_label=f"informe-{name.lower()}",
            source_uri=f"https://clinica.example/{name.lower()}",
        )

    report = run_sleep(db, None)

    assert report.promoted == 1
    assert fact_store.get(db, human_fact.id).status is FactStatus.SUPERSEDED  # type: ignore[union-attr]
