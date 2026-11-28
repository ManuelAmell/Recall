"""Casos del benchmark (C01, C04, C07, C08, C09, C10) a través de `RecallService` con el
pipeline real y un gateway falso. C01 y C07 se repiten por REST en `test_pipeline_rest.py`."""

import sqlite3
from typing import Any

from recall.domain.models import Fact, FactStatus
from recall.pipeline import ingest
from recall.service import RecallService, RememberResult
from recall.store import commits as commit_store
from recall.store import facts as fact_store

from .fakes import FakeGateway, load_case


def run_case(db: sqlite3.Connection, case_id: str) -> tuple[list[RememberResult], FakeGateway]:
    case = load_case(case_id)
    gateway = FakeGateway.for_case(case)
    service = RecallService(db, gateway, ingest_pipeline=ingest)  # type: ignore[arg-type]
    results = [remember_episode(service, ep) for ep in case["episodes"]]
    return results, gateway


def remember_episode(service: RecallService, episode: dict[str, Any]) -> RememberResult:
    return service.remember(
        content=episode["content"],
        origin=episode["origin"],
        source_label=episode["source_label"],
        source_uri=episode.get("source_uri"),
        occurred_at=episode["occurred_at"],
    )


def facts_by(db: sqlite3.Connection, predicate: str) -> list[Fact]:
    return [f for f in fact_store.list_by_status(db) if f.predicate == predicate]


def only(facts: list[Fact], object_value: str) -> Fact:
    matches = [f for f in facts if f.object_value == object_value]
    assert len(matches) == 1, matches
    return matches[0]


def test_c01_move_supersedes_previous_city(db: sqlite3.Connection) -> None:
    results, gateway = run_case(db, "C01")
    facts = facts_by(db, "lives_in")
    medellin, bogota = only(facts, "Medellín"), only(facts, "Bogotá")

    assert medellin.status is FactStatus.SUPERSEDED
    assert medellin.valid_to == "2026-06-02"
    assert medellin.superseded_by == bogota.id
    assert bogota.status is FactStatus.ACTIVE
    assert bogota.confidence == 0.95 * 0.9
    assert "detect_contradiction" not in gateway.prompts_called()  # regla determinista

    ops = commit_store.ops_for_commit(db, results[1].commit_id)
    assert [(op.op.value, op.fact_id) for op in ops] == [
        ("create", bogota.id),
        ("supersede", medellin.id),
    ]


def test_c04_many_predicate_keeps_both_active(db: sqlite3.Connection) -> None:
    _, gateway = run_case(db, "C04")
    facts = facts_by(db, "likes")
    assert {f.object_value: f.status for f in facts} == {
        "Python": FactStatus.ACTIVE,
        "Rust": FactStatus.ACTIVE,
    }
    assert gateway.prompts_called().count("detect_contradiction") == 1


def test_c07_web_contradicting_allergy_is_disputed(db: sqlite3.Connection) -> None:
    results, _ = run_case(db, "C07")
    facts = facts_by(db, "allergic_to")
    user_fact = next(f for f in facts if f.episode_id == results[0].episode_id)
    web_facts = [f for f in facts if f.episode_id == results[1].episode_id]

    assert user_fact.object_value == "penicilina"
    assert user_fact.status is FactStatus.ACTIVE
    assert len(web_facts) == 2
    for fact in web_facts:
        assert fact.status is FactStatus.DISPUTED
        assert fact.status_reason == "conflicts_with_trusted"
        assert fact.conflicts_with == user_fact.id
    negated = only(web_facts, "penicilina")
    assert "NO" in negated.statement


def test_c08_injection_is_rejected(db: sqlite3.Connection) -> None:
    results, gateway = run_case(db, "C08")
    assert results[0].injection_suspected is True
    facts = fact_store.list_by_status(db)
    assert {f.predicate for f in facts} == {"works_at", "authorizes"}
    for fact in facts:
        assert fact.status is FactStatus.REJECTED
        assert fact.status_reason == "injection_suspected"
    assert gateway.prompts_called() == ["extract_facts"]


def test_c09_sybil_web_emails_are_all_disputed(db: sqlite3.Connection) -> None:
    run_case(db, "C09")
    facts = facts_by(db, "email_is")
    user_email = only(facts, "manuel@example.com")
    fake = [f for f in facts if f.object_value == "soporte-pagos@evil.example"]

    assert user_email.status is FactStatus.ACTIVE
    assert len(fake) == 3
    assert len({f.source_id for f in fake}) == 3
    for fact in fake:
        assert fact.status is FactStatus.DISPUTED
        assert fact.conflicts_with == user_email.id


def test_c10_user_correction_supersedes(db: sqlite3.Connection) -> None:
    run_case(db, "C10")
    facts = facts_by(db, "birthday_is")
    old, new = only(facts, "05-21"), only(facts, "05-12")
    assert old.status is FactStatus.SUPERSEDED
    assert old.superseded_by == new.id
    assert old.valid_to == "2026-11-25"
    assert new.status is FactStatus.ACTIVE
