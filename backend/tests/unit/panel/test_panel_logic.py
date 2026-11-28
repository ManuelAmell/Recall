"""Tests de la lógica pura del panel (percentiles, include, valid_at, resolución, benchmark)."""

import json
from pathlib import Path

import pytest

from recall.domain.errors import ValidationError
from recall.domain.models import Fact, FactStatus, OpKind
from recall.panel.disputes import ResolveAction, plan_resolution
from recall.panel.graph import normalize_valid_at, parse_include
from recall.panel.metrics import latest_benchmark, percentile


def _fact(fid: str, status: FactStatus, **extra: object) -> Fact:
    data: dict[str, object] = {
        "id": fid,
        "subject_id": "ent_u",
        "predicate": "allergic_to",
        "object_value": "x",
        "statement": "s",
        "evidence_quote": "q",
        "recorded_at": "2026-01-01T00:00:00+00:00",
        "source_id": "src_1",
        "episode_id": "epi_1",
        "llm_confidence": 0.9,
        "created_commit_id": "cmt_1",
        "status": status,
        "confidence": 0.5,
    }
    data.update(extra)
    return Fact.model_validate(data)


def test_percentile_nearest_rank() -> None:
    assert percentile([], 50) is None
    assert percentile([30, 10, 20], 50) == 20.0
    assert percentile(list(range(1, 101)), 95) == 95.0
    assert percentile([7], 95) == 7.0


def test_parse_include() -> None:
    assert parse_include(None) == frozenset()
    assert parse_include("archived, rejected") == {FactStatus.ARCHIVED, FactStatus.REJECTED}
    with pytest.raises(ValidationError):
        parse_include("active")
    with pytest.raises(ValidationError):
        parse_include("cualquiera")


def test_normalize_valid_at() -> None:
    assert normalize_valid_at("2026-03-01") == "2026-03-01"
    assert normalize_valid_at("2026-03-01T10:00:00Z") == "2026-03-01T10:00:00+00:00"
    assert normalize_valid_at(None) is None
    with pytest.raises(ValidationError):
        normalize_valid_at("ayer")


def test_plan_keep_current_only_rejects_disputed() -> None:
    disputed = _fact("fct_new", FactStatus.DISPUTED, conflicts_with="fct_cur")
    current = _fact("fct_cur", FactStatus.ACTIVE)
    [change] = plan_resolution(disputed, current, ResolveAction.KEEP_CURRENT)
    assert change.target_id == "fct_new"
    assert change.updates == {"status": "rejected", "status_reason": "resolved:keep_current"}


def test_plan_accept_new_supersedes_current() -> None:
    disputed = _fact(
        "fct_new", FactStatus.DISPUTED, conflicts_with="fct_cur", valid_from="2026-07-01"
    )
    current = _fact("fct_cur", FactStatus.ACTIVE)
    promote, supersede = plan_resolution(disputed, current, ResolveAction.ACCEPT_NEW)
    assert promote.updates["status"] == "active"
    assert promote.updates["conflicts_with"] is None
    assert supersede.op is OpKind.SUPERSEDE
    assert supersede.updates == {
        "status": "superseded",
        "valid_to": "2026-07-01",
        "superseded_by": "fct_new",
    }


def test_plan_accept_new_without_current_only_promotes() -> None:
    disputed = _fact("fct_new", FactStatus.DISPUTED, status_reason="low_confidence")
    assert len(plan_resolution(disputed, None, ResolveAction.ACCEPT_NEW)) == 1


def test_plan_reject_both() -> None:
    disputed = _fact("fct_new", FactStatus.DISPUTED, conflicts_with="fct_cur")
    current = _fact("fct_cur", FactStatus.ACTIVE)
    changes = plan_resolution(disputed, current, ResolveAction.REJECT_BOTH)
    assert [c.target_id for c in changes] == ["fct_new", "fct_cur"]
    assert all(c.updates["status"] == "rejected" for c in changes)


def test_latest_benchmark(tmp_path: Path) -> None:
    assert latest_benchmark(tmp_path / "no-existe") == {"run_id": None, "status": "not_run"}
    assert latest_benchmark(tmp_path) == {"run_id": None, "status": "not_run"}
    (tmp_path / "20261128-1200.json").write_text(json.dumps({"accuracy": 0.5}))
    (tmp_path / "20261128-1300.json").write_text(json.dumps({"accuracy": 0.8}))
    latest = latest_benchmark(tmp_path)
    assert latest["run_id"] == "20261128-1300"
    assert latest["accuracy"] == 0.8
    assert latest["status"] == "completed"
    (tmp_path / "20261128-1400.json").write_text("{roto")
    assert latest_benchmark(tmp_path)["status"] == "invalid"
