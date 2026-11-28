"""Tests de `retrieval.answer`: validación de citas, sin evidencia y query_log."""

import sqlite3
import threading

import pytest

from recall.domain.errors import LLMUnavailableError, ValidationError
from recall.domain.models import CommitKind, FactStatus, Origin
from recall.llm.schemas import AnswerResult, Citation
from recall.retrieval.answer import NO_EVIDENCE_ANSWER, answer, validate_citations
from recall.store import entities, query_log, sources
from recall.store import episodes as episode_store
from recall.store import facts as fact_store
from recall.versioning import FactChange, commit

from .conftest import FakeGateway, Scenario, make_episode, make_fact


def _reply(text: str, cited: list[str], disputed: list[str] | None = None) -> AnswerResult:
    return AnswerResult(
        answer=text,
        citations=[Citation(fact_id=fid, supports="respalda") for fid in cited],
        disputed_mentioned=disputed or [],
        insufficient_evidence=False,
        confidence="high",
    )


def test_answer_cites_delivered_fact_and_logs(db: sqlite3.Connection, scenario: Scenario) -> None:
    gateway = FakeGateway(_reply(f"Vive en Bogotá [{scenario.bogota}].", [scenario.bogota]))
    result = answer(db, gateway, "¿Dónde vive el usuario?", write_lock=threading.Lock())

    assert result.answer == f"Vive en Bogotá [{scenario.bogota}]."
    assert [c.fact_id for c in result.citations] == [scenario.bogota]
    assert result.invalid_citations == 0
    assert result.metrics.input_tokens == 600 and result.metrics.output_tokens == 50
    assert result.metrics.total_ms >= result.metrics.retrieval_ms >= 0

    (call,) = gateway.calls
    assert call["prompt"] == "answer_with_citations"
    variables = call["variables"]
    assert (
        f"[{scenario.bogota}] El usuario vive en Bogotá | desde 2026-06-02"
        in (variables["facts_as_lines"])
    )
    assert "fuente: Chat con usuario (user_said)" in variables["facts_as_lines"]
    assert variables["valid_at_or_null"] == "null"
    # solo fecha (YYYY-MM-DD): con hora, la clave de replay cambiaría en cada consulta
    assert len(variables["now"]) == 10 and variables["now"][4] == "-"
    assert variables["question"] == "¿Dónde vive el usuario?"

    (row,) = query_log.list_recent(db)
    assert row["system"] == "recall"
    assert scenario.bogota in row["fact_ids"]
    assert row["input_tokens"] == 600
    assert row["fullctx_tokens"] == episode_store.total_content_chars(db) // 4 > 0
    touched = fact_store.get(db, scenario.bogota)
    assert touched is not None and touched.access_count == 1


def test_invented_citation_is_dropped_and_counted(
    db: sqlite3.Connection, scenario: Scenario
) -> None:
    text = f"Vive en Bogotá [{scenario.bogota}] y en Marte [fct_INVENTADO]."
    gateway = FakeGateway(_reply(text, [scenario.bogota, "fct_INVENTADO"]))
    result = answer(db, gateway, "¿Dónde vive el usuario?")

    assert [c.fact_id for c in result.citations] == [scenario.bogota]
    assert "fct_INVENTADO" not in result.answer
    assert result.invalid_citations == 1
    (row,) = query_log.list_recent(db)
    assert row["invalid_citations"] == 1


def test_disputed_is_separate_and_cannot_be_cited(
    db: sqlite3.Connection, scenario: Scenario
) -> None:
    text = (
        f"Es alérgico a la penicilina [{scenario.allergy}]. Hay una afirmación en disputa "
        f"[{scenario.not_allergic}]."
    )
    reply = _reply(text, [scenario.allergy, scenario.not_allergic], [scenario.not_allergic])
    gateway = FakeGateway(reply)
    result = answer(db, gateway, "¿A qué medicamento es alérgico el usuario?")

    variables = gateway.calls[0]["variables"]
    assert scenario.not_allergic not in variables["facts_as_lines"]
    assert f"[{scenario.not_allergic}]" in variables["disputed_as_lines"]
    assert f"compite con {scenario.allergy}" in variables["disputed_as_lines"]
    assert [c.fact_id for c in result.citations] == [scenario.allergy]
    assert result.disputed_mentioned == [scenario.not_allergic]
    assert f"[{scenario.not_allergic}]" in result.answer
    assert result.invalid_citations == 1


def test_no_evidence_does_not_call_llm(db: sqlite3.Connection, scenario: Scenario) -> None:
    gateway = FakeGateway(_reply("no debería llamarse", []))
    result = answer(db, gateway, "¿Color favorito?")

    assert gateway.calls == []
    assert result.insufficient_evidence is True
    assert result.answer == NO_EVIDENCE_ANSWER
    assert result.citations == [] and result.metrics.input_tokens == 0
    (row,) = query_log.list_recent(db)
    assert row["input_tokens"] == 0 and row["fact_ids"] == []


def test_no_evidence_with_only_disputed_warns_without_llm(db: sqlite3.Connection) -> None:
    web = sources.get_or_create(db, Origin.WEB, None, "foro", 0.4)
    user = entities.get_or_create(db, "usuario", "person")
    ep = make_episode(db, web, "El usuario trabaja en Acme.")
    lone = make_fact(
        user.id,
        web,
        ep,
        "works_at",
        "Acme",
        "El usuario trabaja en Acme",
        status=FactStatus.DISPUTED,
        status_reason="low_confidence",
        confidence=0.2,
    )
    commit(db, kind=CommitKind.INGEST, message="m", author="t", changes=[FactChange.create(lone)])

    gateway = FakeGateway(_reply("x", []))
    result = answer(db, gateway, "¿Dónde trabaja el usuario?")
    assert gateway.calls == []
    assert result.insufficient_evidence is True
    assert result.disputed_mentioned == [lone.id]
    assert "en disputa" in result.answer


def test_valid_at_is_passed_and_filters(db: sqlite3.Connection, scenario: Scenario) -> None:
    gateway = FakeGateway(_reply(f"Medellín [{scenario.medellin}]", [scenario.medellin]))
    result = answer(db, gateway, "¿Dónde vivía el usuario?", valid_at="2026-03-15")
    variables = gateway.calls[0]["variables"]
    assert variables["valid_at_or_null"] == "2026-03-15"
    assert scenario.medellin in variables["facts_as_lines"]
    assert scenario.bogota not in variables["facts_as_lines"]
    assert [c.fact_id for c in result.citations] == [scenario.medellin]


def test_requires_gateway_when_there_are_facts(db: sqlite3.Connection, scenario: Scenario) -> None:
    with pytest.raises(LLMUnavailableError):
        answer(db, None, "¿Dónde vive el usuario?")


def test_empty_question_is_rejected(db: sqlite3.Connection) -> None:
    with pytest.raises(ValidationError):
        answer(db, None, "   ")


def test_validate_citations_counts_stray_and_bad_mentions() -> None:
    raw = _reply("A [fct_1]. B [fct_X]. C [fct_D].", ["fct_1"], ["fct_D", "fct_Z"])
    cleaned, invalid = validate_citations(raw, ["fct_1"], ["fct_D"])
    assert cleaned.answer == "A [fct_1]. B. C [fct_D]."
    assert cleaned.disputed_mentioned == ["fct_D"]
    assert invalid == 2
