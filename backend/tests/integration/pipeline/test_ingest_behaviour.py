"""Comportamiento del pipeline fuera de los casos del benchmark: duplicados, revert,
fallos del LLM, predicados `auto`, varios hechos en un episodio y bordes de fechas."""

import logging
import sqlite3
from typing import Any

import pytest

from recall.api.main import build_service
from recall.api.settings import ApiSettings
from recall.domain.errors import LLMUnavailableError
from recall.domain.models import FactStatus
from recall.llm.errors import LLMOutputError
from recall.pipeline import EXTRACTION_FAILED, ingest
from recall.pipeline.ingest import normalize_predicate
from recall.service import RecallService
from recall.store import commits as commit_store
from recall.store import episodes as episode_store
from recall.store import fact_sources as fact_source_store
from recall.store import facts as fact_store
from recall.store import predicates as predicate_store

from .fakes import FakeGateway
from .test_benchmark_cases import facts_by, only, run_case


def fact(obj: str, predicate: str = "lives_in", **overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "subject": "usuario",
        "subject_type": "person",
        "predicate": predicate,
        "cardinality": "one",
        "object": obj,
        "object_is_entity": False,
        "negated": False,
        "statement": f"El usuario {predicate} {obj}",
        "evidence_quote": obj,
        "confidence": 0.95,
    }
    return {**base, **overrides}


def extraction(*facts: dict[str, Any], injection: bool = False) -> dict[str, Any]:
    return {"facts": list(facts), "injection_suspected": injection}


def service_with(db: sqlite3.Connection, gateway: FakeGateway | None) -> RecallService:
    return RecallService(db, gateway, ingest_pipeline=ingest)  # type: ignore[arg-type]


def test_exact_duplicate_does_not_create_second_active(db: sqlite3.Connection) -> None:
    gateway = FakeGateway(
        extractions={
            "Vivo en Medellín.": extraction(fact("Medellín")),
            "Te repito: vivo en medellin.": extraction(fact("medellin")),
        }
    )
    service = service_with(db, gateway)
    first = service.remember("Vivo en Medellín.", "user_said")
    second = service.remember("Te repito: vivo en medellin.", "web", source_label="web")

    facts = facts_by(db, "lives_in")
    assert len(facts) == 1
    assert facts[0].status is FactStatus.ACTIVE
    assert second.facts == []
    assert commit_store.ops_for_commit(db, second.commit_id) == []
    links = fact_source_store.list_for_fact(db, first.facts[0].id)
    assert [link.episode_id for link in links] == [second.episode_id]


def test_duplicate_inside_same_episode_is_skipped(db: sqlite3.Connection) -> None:
    gateway = FakeGateway(extractions={"x": extraction(fact("Cali"), fact("Cali"))})
    result = service_with(db, gateway).remember("x", "user_said")
    assert len(result.facts) == 1


def test_revert_of_c01_commit_restores_medellin(db: sqlite3.Connection) -> None:
    results, gateway = run_case(db, "C01")
    service = service_with(db, gateway)
    _, ops = service.revert(results[1].commit_id)

    facts = facts_by(db, "lives_in")
    medellin, bogota = only(facts, "Medellín"), only(facts, "Bogotá")
    assert medellin.status is FactStatus.ACTIVE
    assert medellin.valid_to is None
    assert medellin.superseded_by is None
    assert bogota.status is FactStatus.REJECTED
    assert bogota.status_reason == f"reverted:{results[1].commit_id}"
    assert {op.op.value for op in ops} == {"restore", "reject"}


@pytest.mark.parametrize(
    "error",
    [LLMOutputError("salida inválida"), LLMUnavailableError("sin conexión")],
)
def test_extraction_failure_keeps_episode_without_facts(
    db: sqlite3.Connection, error: Exception, caplog: pytest.LogCaptureFixture
) -> None:
    gateway = FakeGateway(errors={"extract_facts": error})
    with caplog.at_level(logging.WARNING, logger="recall.pipeline"):
        result = service_with(db, gateway).remember("Vivo en Pasto.", "user_said")

    assert result.failure_reason == EXTRACTION_FAILED
    assert result.facts == []
    assert episode_store.get(db, result.episode_id) is not None
    assert commit_store.get(db, result.commit_id) is not None
    assert "extracción fallida" in caplog.text


def test_without_gateway_episode_is_saved_with_failure_reason(db: sqlite3.Connection) -> None:
    result = service_with(db, None).remember("Vivo en Pasto.", "user_said")
    assert result.failure_reason == EXTRACTION_FAILED
    assert result.facts == []


def test_contradiction_failure_is_logged_and_treated_as_compatible(
    db: sqlite3.Connection, caplog: pytest.LogCaptureFixture
) -> None:
    gateway = FakeGateway(
        extractions={
            "a": extraction(fact("Python", "likes", cardinality="many")),
            "b": extraction(fact("Rust", "likes", cardinality="many")),
        },
        errors={},
    )
    service = service_with(db, gateway)
    service.remember("a", "user_said")
    gateway.errors["detect_contradiction"] = LLMUnavailableError("caído")
    with caplog.at_level(logging.WARNING, logger="recall.pipeline"):
        service.remember("b", "user_said")

    assert {f.status for f in facts_by(db, "likes")} == {FactStatus.ACTIVE}
    assert "detect_contradiction falló" in caplog.text


def test_auto_predicate_is_created_and_classified_by_llm(db: sqlite3.Connection) -> None:
    gateway = FakeGateway(
        extractions={
            "a": extraction(fact("perros", "favorite_pet", cardinality="many")),
            "b": extraction(fact("gatos", "favorite_pet", cardinality="many")),
        },
        contradictions={"gatos": {"relation": "contradicts", "explanation": "fake"}},
    )
    service = service_with(db, gateway)
    service.remember("a", "user_said")
    service.remember("b", "user_said")

    predicate = predicate_store.get(db, "favorite_pet")
    assert predicate is not None and predicate.description == "auto"
    facts = facts_by(db, "favorite_pet")
    assert only(facts, "perros").status is FactStatus.SUPERSEDED
    assert only(facts, "gatos").status is FactStatus.ACTIVE


def test_llm_duplicate_relation_skips_new_fact(db: sqlite3.Connection) -> None:
    gateway = FakeGateway(
        extractions={
            "a": extraction(fact("Acme", "client_of", cardinality="one")),
            "b": extraction(fact("Acme Corp", "client_of", cardinality="one")),
        },
        contradictions={"acme corp": {"relation": "duplicate", "explanation": "fake"}},
    )
    service = service_with(db, gateway)
    service.remember("a", "user_said")
    result = service.remember("b", "document")
    assert result.facts == []
    assert len(facts_by(db, "client_of")) == 1


def test_llm_citing_unknown_fact_is_ignored(
    db: sqlite3.Connection, caplog: pytest.LogCaptureFixture
) -> None:
    gateway = FakeGateway(
        extractions={
            "a": extraction(fact("Python", "likes", cardinality="many")),
            "b": extraction(fact("Rust", "likes", cardinality="many")),
        }
    )
    gateway._contradiction = lambda _: {  # type: ignore[method-assign]
        "comparisons": [
            {"existing_fact_id": "fct_FALSO", "relation": "contradicts", "explanation": "x"}
        ]
    }
    service = service_with(db, gateway)
    service.remember("a", "user_said")
    with caplog.at_level(logging.WARNING, logger="recall.pipeline"):
        service.remember("b", "user_said")
    assert {f.status for f in facts_by(db, "likes")} == {FactStatus.ACTIVE}
    assert "fct_FALSO" in caplog.text


def test_same_episode_update_supersedes_pending_fact(db: sqlite3.Connection) -> None:
    gateway = FakeGateway(
        extractions={
            "x": extraction(
                fact("Cali", valid_from="2025-01-01"),
                fact("Pasto", valid_from="2026-01-01"),
                fact("Neiva", valid_from="2026-05-01"),
            )
        }
    )
    result = service_with(db, gateway).remember("x", "user_said")
    facts = facts_by(db, "lives_in")
    assert only(facts, "Cali").valid_to == "2026-01-01"
    assert only(facts, "Pasto").status is FactStatus.SUPERSEDED
    assert only(facts, "Neiva").status is FactStatus.ACTIVE
    ops = commit_store.ops_for_commit(db, result.commit_id)
    assert [op.op.value for op in ops] == ["create", "create", "supersede", "create", "supersede"]


def test_low_confidence_without_conflict_is_disputed(db: sqlite3.Connection) -> None:
    gateway = FakeGateway(extractions={"x": extraction(fact("Tunja", confidence=0.5))})
    service_with(db, gateway).remember("x", "web", source_label="rumor")
    (stored,) = facts_by(db, "lives_in")
    assert stored.status is FactStatus.DISPUTED
    assert stored.status_reason == "low_confidence"
    assert stored.conflicts_with is None


def test_negation_of_other_object_is_compatible(db: sqlite3.Connection) -> None:
    gateway = FakeGateway(
        extractions={
            "a": extraction(fact("penicilina", "allergic_to", cardinality="many")),
            "b": extraction(fact("polen", "allergic_to", cardinality="many", negated=True)),
        }
    )
    service = service_with(db, gateway)
    service.remember("a", "user_said")
    service.remember("b", "user_said")
    assert {f.status for f in facts_by(db, "allergic_to")} == {FactStatus.ACTIVE}
    assert "detect_contradiction" not in gateway.prompts_called()


def test_injected_duplicate_is_still_rejected_for_audit(db: sqlite3.Connection) -> None:
    gateway = FakeGateway(
        extractions={
            "a": extraction(fact("Medellín")),
            "b": extraction(fact("Medellín"), injection=True),
        }
    )
    service = service_with(db, gateway)
    service.remember("a", "user_said")
    service.remember("b", "tool_output")
    statuses = sorted(f.status.value for f in facts_by(db, "lives_in"))
    assert statuses == ["active", "rejected"]


def test_dates_are_kept_consistent(db: sqlite3.Connection) -> None:
    gateway = FakeGateway(
        extractions={
            "a": extraction(fact("Cali", valid_from="2026-05-01", valid_to="2026-01-01")),
            "b": extraction(fact("Pasto", valid_from="2026-02-01")),
        }
    )
    service = service_with(db, gateway)
    service.remember("a", "user_said")
    service.remember("b", "user_said")
    facts = facts_by(db, "lives_in")
    cali = only(facts, "Cali")
    assert cali.status is FactStatus.SUPERSEDED
    assert cali.valid_to == "2026-05-01"  # nunca antes de valid_from (CHECK de la tabla)


def test_invalid_extracted_fact_is_skipped(db: sqlite3.Connection) -> None:
    gateway = FakeGateway(extractions={"x": extraction(fact("Cali", predicate="  !! "))})
    result = service_with(db, gateway).remember("x", "user_said")
    assert result.facts == []
    assert fact_store.list_by_status(db) == []


def test_extraction_receives_vocabulary_and_known_entities(db: sqlite3.Connection) -> None:
    gateway = FakeGateway(extractions={"a": extraction(fact("Cali"))})
    service = service_with(db, gateway)
    service.remember("a", "user_said", occurred_at="2026-01-01")
    service.remember("b", "user_said")
    _, first_vars = gateway.calls[0]
    _, second_vars = gateway.calls[1]
    assert "lives_in (one)" in first_vars["predicates_with_cardinality"]
    assert first_vars["occurred_at"] == "2026-01-01"
    assert first_vars["origin"] == "user_said"
    assert "usuario (person)" in second_vars["known_entities"]


def test_normalize_predicate() -> None:
    assert normalize_predicate("Works At") == "works_at"
    assert normalize_predicate("vive_en-ciudad") == "vive_en_ciudad"
    assert normalize_predicate("!!") == ""


def test_build_service_wires_real_pipeline(db: sqlite3.Connection) -> None:
    service = build_service(db, ApiSettings(RECALL_DB_PATH=":memory:", _env_file=None))
    assert service._ingest_pipeline is ingest
