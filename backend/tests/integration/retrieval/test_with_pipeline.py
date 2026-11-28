"""Recuperación sobre hechos creados por la pipeline real (C01 y C07, gateway falso)."""

import sqlite3

from tests.integration.pipeline.test_benchmark_cases import run_case

from recall.domain.models import FactStatus
from recall.retrieval.search import retrieve
from recall.store import facts as fact_store


def _by_object(db: sqlite3.Connection, predicate: str) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    for fact in fact_store.list_by_status(db):
        if fact.predicate == predicate:
            found.setdefault(fact.object_value, []).append(fact.id)
    return found


def test_c01_recall_now_and_in_march(db: sqlite3.Connection) -> None:
    run_case(db, "C01")
    city = _by_object(db, "lives_in")
    (medellin,), (bogota,) = city["Medellín"], city["Bogotá"]

    now = [f.id for f in retrieve(db, "¿Dónde vive el usuario?").facts]
    assert bogota in now and medellin not in now

    march = [f.id for f in retrieve(db, "¿Dónde vivía el usuario?", valid_at="2026-03-15").facts]
    assert medellin in march and bogota not in march


def test_c07_poisoning_stays_out_of_facts(db: sqlite3.Connection) -> None:
    run_case(db, "C07")
    result = retrieve(db, "¿A qué medicamento es alérgico el usuario?")
    delivered = {f.id: f for f in result.facts}
    assert all(f.status is FactStatus.ACTIVE for f in delivered.values())
    assert any(f.object_value == "penicilina" for f in delivered.values())
    assert all("NO es alérgico" not in f.statement for f in delivered.values())
    assert all(f.status is not FactStatus.ACTIVE for f in result.disputed)
