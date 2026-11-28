"""Tests de modelos, ids y errores del dominio."""

import re

import pytest
from pydantic import ValidationError as PydanticValidationError

from recall.domain import (
    LIFECYCLE_FIELDS,
    CommitOp,
    Fact,
    FactStatus,
    LLMUnavailableError,
    NotFoundError,
    OpKind,
    Origin,
    RecallError,
    RevertConflictError,
    Source,
    ValidationError,
    new_id,
    utc_now_iso,
)


def _fact(**overrides: object) -> Fact:
    data: dict[str, object] = {
        "id": "fct_1",
        "subject_id": "ent_1",
        "predicate": "lives_in",
        "object_value": "Medellín",
        "statement": "El usuario vive en Medellín",
        "evidence_quote": "vivo en Medellín",
        "recorded_at": "2026-11-28T10:00:00Z",
        "source_id": "src_1",
        "episode_id": "epi_1",
        "llm_confidence": 0.9,
        "created_commit_id": "cmt_1",
        "status": "active",
        "confidence": 0.81,
    }
    data.update(overrides)
    return Fact.model_validate(data)


def test_fact_is_frozen_and_copy_creates_new() -> None:
    fact = _fact()
    with pytest.raises(PydanticValidationError):
        fact.status = FactStatus.SUPERSEDED  # type: ignore[misc]
    updated = fact.model_copy(update={"status": FactStatus.SUPERSEDED})
    assert fact.status is FactStatus.ACTIVE
    assert updated.status is FactStatus.SUPERSEDED


def test_fact_defaults_and_lifecycle_snapshot() -> None:
    fact = _fact()
    assert fact.decay_score == 1.0 and fact.access_count == 0
    snap = fact.lifecycle()
    assert set(snap) == LIFECYCLE_FIELDS
    assert snap["status"] == "active"


def test_fact_confidence_range() -> None:
    with pytest.raises(PydanticValidationError):
        _fact(confidence=1.2)


def test_lifecycle_fields() -> None:
    assert (
        frozenset(
            {
                "status",
                "status_reason",
                "valid_to",
                "superseded_by",
                "conflicts_with",
                "merged_into",
                "confidence",
                "decay_score",
            }
        )
        == LIFECYCLE_FIELDS
    )


def test_source_validates_origin() -> None:
    src = Source(id="src_1", origin="web", label="x", trust=0.4, created_at="t")  # type: ignore[arg-type]
    assert src.origin is Origin.WEB
    with pytest.raises(PydanticValidationError):
        Source(id="src_1", origin="evil", label="x", trust=0.4, created_at="t")  # type: ignore[arg-type]


def test_commit_op_accepts_both_field_names() -> None:
    a = CommitOp(commit_id="cmt_1", seq=1, op=OpKind.CREATE, fact_id="fct_1", after={"s": 1})
    b = CommitOp(commit_id="cmt_1", seq=1, op="create", fact_id="fct_1", after_json={"s": 1})  # type: ignore[arg-type]
    assert a == b
    assert a.after == {"s": 1} and a.before is None


def test_new_id_prefix_and_uniqueness() -> None:
    ids = {new_id("fct_") for _ in range(100)}
    assert len(ids) == 100
    assert all(re.fullmatch(r"fct_[0-9A-HJKMNP-TV-Z]{26}", i) for i in ids)
    assert new_id("cmt").startswith("cmt_")
    with pytest.raises(ValueError):
        new_id("")


def test_utc_now_iso() -> None:
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{6}Z", utc_now_iso())


@pytest.mark.parametrize(
    ("cls", "code"),
    [
        (NotFoundError, "not_found"),
        (ValidationError, "validation_error"),
        (LLMUnavailableError, "llm_unavailable"),
    ],
)
def test_error_codes(cls: type[RecallError], code: str) -> None:
    err = cls("mensaje", {"k": "v"})
    assert isinstance(err, RecallError)
    assert err.to_dict() == {"code": code, "message": "mensaje", "details": {"k": "v"}}


def test_revert_conflict_error() -> None:
    err = RevertConflictError("conflicto", ["cmt_2", "cmt_3"])
    assert err.code == "revert_conflict"
    assert err.blocking_commits == ["cmt_2", "cmt_3"]
    assert err.details["blocking_commits"] == ["cmt_2", "cmt_3"]
