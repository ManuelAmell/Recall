"""Ciclo de sueño (ARCHITECTURE.md §8): duplicados, olvido, promoción y resúmenes."""

import logging
import sqlite3
from typing import Any

from pydantic import BaseModel

from recall.domain.models import CommitKind, FactStatus, OpKind, Origin
from recall.llm.errors import ReplayMissError
from recall.llm.gateway import LLMResult
from recall.sleep import SleepReport, decay_score, run_sleep
from recall.store import commits as commit_store
from recall.store import fact_sources
from recall.store import facts as fact_store
from recall.store import summaries as summary_store

from .conftest import NOW, FactFactory, corroborate


def _get(db: sqlite3.Connection, fact_id: str):
    fact = fact_store.get(db, fact_id)
    assert fact is not None
    return fact


# --- 1. duplicados ---


def test_near_duplicate_is_merged_into_higher_confidence(
    db: sqlite3.Connection, make_fact: FactFactory
) -> None:
    keep = make_fact("works_at", "Acme Corp.", confidence=0.855)
    dup = make_fact("works_at", "Acme Corp", confidence=0.5)
    corroborate(db, dup.id, Origin.DOCUMENT, "doc-1", 0.6)

    report = run_sleep(db, None, now=NOW)

    assert report.merged == 1
    assert report.commit_id is not None
    absorbed = _get(db, dup.id)
    assert absorbed.status is FactStatus.ARCHIVED
    assert absorbed.merged_into == keep.id
    assert _get(db, keep.id).status is FactStatus.ACTIVE
    moved = {link.source_id for link in fact_sources.list_for_fact(db, keep.id)}
    assert dup.source_id in moved
    assert len(moved) == 2  # la fuente del duplicado y su corroboración
    commit = commit_store.get(db, report.commit_id)
    assert commit is not None
    assert commit.kind is CommitKind.SLEEP
    assert commit.author == "system:sleep"
    ops = commit_store.ops_for_commit(db, report.commit_id)
    assert [(op.op, op.fact_id) for op in ops] == [(OpKind.MERGE, dup.id)]


def test_same_canonical_object_counts_as_duplicate(
    db: sqlite3.Connection, make_fact: FactFactory
) -> None:
    older = make_fact("likes", "Café", confidence=0.6, recorded_at="2026-11-27T00:00:00Z")
    newer = make_fact("likes", "cafe", confidence=0.6)

    report = run_sleep(db, None, now=NOW)

    assert report.merged == 1
    assert _get(db, newer.id).merged_into == older.id  # empate → se queda el más antiguo


def test_close_but_different_values_are_not_merged(
    db: sqlite3.Connection, make_fact: FactFactory
) -> None:
    a = make_fact("likes", "Ana López")
    b = make_fact("likes", "Ana Lopera")  # ratio ≈ 84
    c = make_fact("deadline_is", "2026-12-15")
    d = make_fact("leads_project", "2026-12-05")  # otro predicado: nunca se compara
    e = make_fact("deadline_is", "2026-12-05")  # ratio 90 pero otra fecha

    report = run_sleep(db, None, now=NOW)

    assert report.merged == 0
    for fact in (a, b, c, d, e):
        assert _get(db, fact.id).status is FactStatus.ACTIVE


def test_negated_and_affirmed_are_not_merged(
    db: sqlite3.Connection, make_fact: FactFactory
) -> None:
    make_fact("allergic_to", "penicilina", statement="El usuario es alérgico a la penicilina")
    make_fact("allergic_to", "penicilina", statement="El usuario NO es alérgico a la penicilina")

    assert run_sleep(db, None, now=NOW).merged == 0


# --- 2. olvido ---


def test_decay_score_half_life() -> None:
    assert decay_score(0, 30) == 1.0
    assert abs(decay_score(30, 30) - 0.5) < 1e-9
    assert abs(decay_score(60, 30) - 0.25) < 1e-9


def test_decay_without_archiving_creates_no_commit_nor_ops(
    db: sqlite3.Connection, make_fact: FactFactory
) -> None:
    # 60 días → score 0.25; 0.25 × 0.9 = 0.225 > 0.15: decae pero NO se archiva.
    fact = make_fact("likes", "jazz", confidence=0.9, recorded_at="2026-09-29T00:00:00Z")
    head = commit_store.head(db)

    report = run_sleep(db, None, now=NOW)

    assert report.archived == 0
    assert report.commit_id is None
    assert commit_store.head(db) == head
    assert _get(db, fact.id).status is FactStatus.ACTIVE
    assert _get(db, fact.id).decay_score == 1.0  # el score no archivado no se persiste


def test_sleep_commit_only_has_ops_for_real_archives(
    db: sqlite3.Connection, make_fact: FactFactory
) -> None:
    doomed = make_fact("likes", "jazz", confidence=0.3, recorded_at="2026-06-01T00:00:00Z")
    decaying = make_fact("likes", "Rust", confidence=0.9, recorded_at="2026-09-29T00:00:00Z")

    report = run_sleep(db, None, now=NOW)

    assert report.commit_id is not None
    ops = commit_store.ops_for_commit(db, report.commit_id)
    assert [(op.fact_id, op.op) for op in ops] == [(doomed.id, OpKind.ARCHIVE)]
    assert _get(db, decaying.id).status is FactStatus.ACTIVE
    assert _get(db, doomed.id).decay_score < 0.05


def test_forgetting_archives_old_many_but_not_current_one(
    db: sqlite3.Connection, make_fact: FactFactory
) -> None:
    old_many = make_fact("likes", "jazz", confidence=0.3, recorded_at="2026-06-01T00:00:00Z")
    old_one = make_fact("lives_in", "Medellín", confidence=0.3, recorded_at="2026-06-01T00:00:00Z")
    fresh = make_fact("likes", "Python", confidence=0.3)
    accessed = make_fact(
        "likes",
        "Rust",
        confidence=0.3,
        recorded_at="2026-06-01T00:00:00Z",
        last_accessed_at="2026-11-28T10:00:00Z",
    )

    report = run_sleep(db, None, now=NOW)

    assert report.archived == 1
    archived = _get(db, old_many.id)
    assert archived.status is FactStatus.ARCHIVED
    assert archived.decay_score < 0.05
    kept = _get(db, old_one.id)
    assert kept.status is FactStatus.ACTIVE
    assert kept.decay_score == 1.0  # el vigente de un `one` no se archiva ni se decae en BD
    assert _get(db, fresh.id).decay_score == 1.0
    assert _get(db, accessed.id).status is FactStatus.ACTIVE
    ops = {op.fact_id: op.op for op in commit_store.ops_for_commit(db, report.commit_id or "")}
    assert ops == {old_many.id: OpKind.ARCHIVE}  # solo el archivado real: diff limpio


# --- 3. promoción ---


def _dispute(make_fact: FactFactory, current_conf: float, **kwargs: Any) -> tuple[Any, Any]:
    current = make_fact(
        "email_is", "manuel@example.com", confidence=current_conf, origin=Origin.AGENT_INFERENCE
    )
    disputed = make_fact(
        "email_is",
        "manuel@acme.example",
        confidence=0.42,
        status=FactStatus.DISPUTED,
        status_reason="conflicts_with_trusted",
        conflicts_with=current.id,
        origin=Origin.DOCUMENT,
        trust=0.6,
        valid_from="2026-11-01",
        **kwargs,
    )
    return current, disputed


def test_promotion_with_two_trusted_sources(db: sqlite3.Connection, make_fact: FactFactory) -> None:
    current, disputed = _dispute(make_fact, current_conf=0.5)
    corroborate(db, disputed.id, Origin.TOOL_OUTPUT, "tool-1", 0.5)

    report = run_sleep(db, None, now=NOW)

    assert report.promoted == 1
    promoted = _get(db, disputed.id)
    assert promoted.status is FactStatus.ACTIVE
    assert promoted.conflicts_with is None
    old = _get(db, current.id)
    assert old.status is FactStatus.SUPERSEDED
    assert old.superseded_by == disputed.id
    assert old.valid_to == "2026-11-01"
    ops = {op.fact_id: op.op for op in commit_store.ops_for_commit(db, report.commit_id or "")}
    assert ops == {disputed.id: OpKind.PROMOTE, current.id: OpKind.SUPERSEDE}


def test_sibling_disputes_from_distinct_sources_corroborate(
    db: sqlite3.Connection, make_fact: FactFactory
) -> None:
    current, disputed = _dispute(make_fact, current_conf=0.5)
    sibling = make_fact(
        "email_is",
        "Manuel@acme.example",
        confidence=0.4,
        status=FactStatus.DISPUTED,
        conflicts_with=current.id,
        origin=Origin.DOCUMENT,
        trust=0.6,
    )

    report = run_sleep(db, None, now=NOW)

    assert report.promoted == 1
    assert _get(db, disputed.id).status is FactStatus.ACTIVE
    absorbed = _get(db, sibling.id)
    assert absorbed.status is FactStatus.ARCHIVED
    assert absorbed.merged_into == disputed.id
    assert _get(db, current.id).status is FactStatus.SUPERSEDED


def test_no_promotion_when_current_is_stronger_or_single_source(
    db: sqlite3.Connection, make_fact: FactFactory
) -> None:
    strong, d1 = _dispute(make_fact, current_conf=0.99)
    corroborate(db, d1.id, Origin.TOOL_OUTPUT, "tool-2", 0.5)

    report = run_sleep(db, None, now=NOW)

    assert report.promoted == 0
    assert _get(db, d1.id).status is FactStatus.DISPUTED
    assert _get(db, strong.id).status is FactStatus.ACTIVE


def test_untrusted_corroboration_does_not_promote(
    db: sqlite3.Connection, make_fact: FactFactory
) -> None:
    _, disputed = _dispute(make_fact, current_conf=0.3)
    corroborate(db, disputed.id, Origin.WEB, "web-1", 0.4)
    corroborate(db, disputed.id, Origin.WEB, "web-2", 0.4)

    assert run_sleep(db, None, now=NOW).promoted == 0
    assert _get(db, disputed.id).status is FactStatus.DISPUTED


# --- sin cambios ---


def test_no_changes_creates_no_commit(db: sqlite3.Connection, make_fact: FactFactory) -> None:
    make_fact("likes", "Python")
    head = commit_store.head(db)

    report = run_sleep(db, None, now=NOW)

    assert isinstance(report, SleepReport)
    assert report.commit_id is None
    assert (report.merged, report.archived, report.promoted, report.summaries) == (0, 0, 0, 0)
    assert report.duration_ms >= 0
    assert commit_store.head(db) == head


# --- 4. resúmenes ---


class _SummaryGateway:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.calls: list[dict[str, Any]] = []

    def complete_json[T: BaseModel](
        self, prompt_name: str, variables: dict[str, Any], schema: type[T], model: str | None = None
    ) -> LLMResult[T]:
        assert prompt_name == "sleep_cycle"
        self.calls.append(variables)
        if self.error is not None:
            raise self.error
        import json

        entities = json.loads(variables["entities_json"])
        payload = {
            "summaries": [
                {
                    "entity_id": e["entity_id"],
                    "summary": f"Resumen de {e['name']}",
                    "fact_ids": [f["id"] for f in e["facts"]],
                }
                for e in entities
            ]
        }
        return LLMResult[schema](  # type: ignore[valid-type]
            data=schema.model_validate(payload),
            input_tokens=0,
            output_tokens=0,
            model="fake",
            cached=True,
        )


def test_summaries_are_written_in_the_sleep_commit(
    db: sqlite3.Connection, make_fact: FactFactory
) -> None:
    fact = make_fact("likes", "Python")
    gateway = _SummaryGateway()

    report = run_sleep(db, gateway, now=NOW)  # type: ignore[arg-type]

    assert report.summaries == 1
    assert report.commit_id is not None
    summary = summary_store.latest_for_entity(db, fact.subject_id)
    assert summary is not None
    assert summary["commit_id"] == report.commit_id
    assert summary["fact_ids"] == [fact.id]
    assert gateway.calls[0]["clusters_json"] == "[]"  # MVP: fusiones deterministas

    again = run_sleep(db, gateway, now=NOW)  # type: ignore[arg-type]
    assert again.commit_id is None  # ya resumido: nada que hacer
    assert len(gateway.calls) == 1


def test_llm_failure_is_logged_and_cycle_continues(
    db: sqlite3.Connection, make_fact: FactFactory, caplog
) -> None:
    old = make_fact("likes", "jazz", confidence=0.3, recorded_at="2026-06-01T00:00:00Z")
    make_fact("likes", "Python")  # algo activo que resumir
    gateway = _SummaryGateway(error=ReplayMissError("sin caché", {"key": "abc"}))

    with caplog.at_level(logging.WARNING, logger="recall.sleep"):
        report = run_sleep(db, gateway, now=NOW)  # type: ignore[arg-type]

    assert report.summaries == 0
    assert report.archived == 1
    assert _get(db, old.id).status is FactStatus.ARCHIVED
    assert any("resúmenes" in rec.getMessage() for rec in caplog.records)


def test_only_one_promotion_per_current_fact(
    db: sqlite3.Connection, make_fact: FactFactory
) -> None:
    current, first = _dispute(make_fact, current_conf=0.3)
    corroborate(db, first.id, Origin.TOOL_OUTPUT, "tool-a", 0.5)
    rival = make_fact(
        "email_is",
        "otro@acme.example",
        confidence=0.42,
        status=FactStatus.DISPUTED,
        conflicts_with=current.id,
        origin=Origin.DOCUMENT,
        trust=0.6,
    )
    corroborate(db, rival.id, Origin.TOOL_OUTPUT, "tool-b", 0.5)

    report = run_sleep(db, None, now=NOW)

    assert report.promoted == 1
    statuses = {_get(db, first.id).status, _get(db, rival.id).status}
    assert statuses == {FactStatus.ACTIVE, FactStatus.DISPUTED}
    assert _get(db, current.id).status is FactStatus.SUPERSEDED
