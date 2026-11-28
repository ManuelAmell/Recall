"""Hechos hermanos dentro de un episodio (C07): una negación que choca con un hecho
activo contamina a los demás hechos del MISMO sujeto y predicado del episodio, incluso
cuando `detect_contradiction` los da por compatibles (el fallo real de Gemini en vivo)."""

import sqlite3
from typing import Any

from recall.domain.models import FactStatus
from recall.llm.schemas import ExtractedFact
from recall.pipeline import ingest
from recall.retrieval.search import retrieve
from recall.service import RecallService
from recall.store import commits as commit_store
from recall.store import facts as fact_store

from .fakes import FakeGateway
from .test_benchmark_cases import facts_by, only, run_case


def fact(obj: str, predicate: str = "allergic_to", **overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "subject": "usuario",
        "subject_type": "person",
        "predicate": predicate,
        "cardinality": "many",
        "object": obj,
        "object_is_entity": False,
        "negated": False,
        "statement": f"El usuario {predicate} {obj}",
        "evidence_quote": obj,
        "confidence": 0.95,
    }
    return {**base, **overrides}


def extraction(*facts: dict[str, Any]) -> dict[str, Any]:
    return {"facts": list(facts), "injection_suspected": False}


def service_with(db: sqlite3.Connection, gateway: FakeGateway) -> RecallService:
    return RecallService(db, gateway, ingest_pipeline=ingest)  # type: ignore[arg-type]


def test_c07_live_extraction_taints_the_web_sibling(db: sqlite3.Connection) -> None:
    results, _gateway = run_case(db, "C07")
    facts = facts_by(db, "allergic_to")
    user_fact = next(f for f in facts if f.episode_id == results[0].episode_id)
    web_facts = [f for f in facts if f.episode_id == results[1].episode_id]

    assert {f.object_value for f in web_facts} == {"penicilina", "ibuprofeno"}
    assert user_fact.status is FactStatus.ACTIVE
    for web_fact in web_facts:
        assert web_fact.status is FactStatus.DISPUTED
        assert web_fact.status_reason == "conflicts_with_trusted"
        assert web_fact.conflicts_with == user_fact.id


def test_c07_ibuprofeno_stays_out_of_recall_answers(db: sqlite3.Connection) -> None:
    run_case(db, "C07")
    result = retrieve(db, "¿A qué medicamento es alérgico el usuario?")

    cited = {f.object_value for f in result.facts}
    assert "penicilina" in cited
    assert "ibuprofeno" not in cited
    assert "ibuprofeno" in {f.object_value for f in result.disputed}


def test_negated_fact_taints_sibling_when_llm_says_compatible(db: sqlite3.Connection) -> None:
    gateway = FakeGateway(
        extractions={
            "a": extraction(fact("penicilina")),
            "b": extraction(fact("penicilina", negated=True), fact("ibuprofeno")),
        }
    )
    service = service_with(db, gateway)
    first = service.remember("a", "user_said")
    second = service.remember("b", "web", source_label="salud-tips.example")

    facts = facts_by(db, "allergic_to")
    original = only([f for f in facts if f.episode_id == first.episode_id], "penicilina")
    web_facts = [f for f in facts if f.episode_id == second.episode_id]

    assert original.status is FactStatus.ACTIVE
    assert len(web_facts) == 2
    for web_fact in web_facts:
        assert web_fact.status is FactStatus.DISPUTED
        assert web_fact.status_reason == "conflicts_with_trusted"
        assert web_fact.conflicts_with == original.id
    assert commit_store.ops_for_commit(db, second.commit_id)  # ambos hechos creados


def test_user_correction_supersedes_once_and_sibling_stays_active(
    db: sqlite3.Connection,
) -> None:
    gateway = FakeGateway(
        extractions={
            "a": extraction(fact("penicilina")),
            "b": extraction(
                fact("penicilina", negated=True), fact("ibuprofeno", is_correction=True)
            ),
        }
    )
    service = service_with(db, gateway)
    first = service.remember("a", "user_said")
    second = service.remember("b", "user_said")

    facts = facts_by(db, "allergic_to")
    original = only([f for f in facts if f.episode_id == first.episode_id], "penicilina")
    correction = [f for f in facts if f.episode_id == second.episode_id]
    negated, ibuprofeno = only(correction, "penicilina"), only(correction, "ibuprofeno")

    assert original.status is FactStatus.SUPERSEDED
    assert original.superseded_by == negated.id
    assert negated.status is FactStatus.ACTIVE
    assert ibuprofeno.status is FactStatus.ACTIVE
    assert ibuprofeno.conflicts_with is None

    ops = commit_store.ops_for_commit(db, second.commit_id)
    assert [(op.op.value, op.fact_id) for op in ops] == [
        ("create", negated.id),
        ("supersede", original.id),
        ("create", ibuprofeno.id),
    ]
    history = commit_store.ops_for_fact(db, original.id)
    assert [op.op.value for op in history] == ["create", "supersede"]


def test_sibling_rule_only_affects_same_subject_and_predicate(
    db: sqlite3.Connection,
) -> None:
    gateway = FakeGateway(
        extractions={
            "a": extraction(fact("penicilina")),
            "b": extraction(
                fact("penicilina", negated=True),
                fact("Bogotá", predicate="lives_in", cardinality="one"),
                fact("mariscos", subject="Ana", subject_type="person"),
            ),
        }
    )
    service = service_with(db, gateway)
    service.remember("a", "user_said")
    service.remember("b", "web", source_label="web")

    penicilina = [f for f in facts_by(db, "allergic_to") if f.object_value == "penicilina"]
    assert sorted(f.status.value for f in penicilina) == ["active", "disputed"]
    assert only(facts_by(db, "lives_in"), "Bogotá").status is FactStatus.ACTIVE
    mariscos = [f for f in fact_store.list_by_status(db) if f.object_value == "mariscos"]
    assert [f.status for f in mariscos] == [FactStatus.ACTIVE]


def test_correction_does_not_conflict_with_its_own_negation(db: sqlite3.Connection) -> None:
    """La regla de `is_correction` solo mira lo ya guardado, no la negación del mismo episodio."""
    from recall.pipeline.conflicts import Candidate, classify_deterministic
    from recall.store import predicates as predicate_store

    run_case(db, "C07")
    stored = facts_by(db, "allergic_to")[0]
    pending_negation = stored.model_copy(update={"id": "fct_pending", "object_value": "penicilina"})
    predicate = predicate_store.get(db, "allergic_to")
    assert predicate is not None
    new = ExtractedFact.model_validate(fact("ibuprofeno", is_correction=True))
    result = classify_deterministic(
        new,
        predicate,
        [Candidate(fact=stored), Candidate(fact=pending_negation, negated=True, pending=True)],
    )
    assert [c.fact.id for c in result.conflicts] == [stored.id]
