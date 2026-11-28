"""`POST /api/sleep/run`, diff/revert del commit de sueño y casos C07–C10 tras dormir."""

import sqlite3
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from tests.integration.pipeline.test_benchmark_cases import run_case

from recall.api.main import create_app
from recall.api.settings import ApiSettings
from recall.domain.models import FactStatus
from recall.service import RecallService
from recall.sleep import run_sleep
from recall.store import commits as commit_store
from recall.store import facts as fact_store

from .conftest import FactFactory

SETTINGS = ApiSettings(RECALL_DB_PATH=":memory:", _env_file=None)


@pytest.fixture
def client(db: sqlite3.Connection) -> Iterator[TestClient]:
    app = create_app(conn=db, settings=SETTINGS)
    app.state.service = RecallService(db, None)  # sin LLM: no hay resúmenes ni red
    with TestClient(app) as test_client:
        yield test_client


def test_sleep_endpoint_shape_diff_and_revert(
    db: sqlite3.Connection, client: TestClient, make_fact: FactFactory
) -> None:
    keep = make_fact("works_at", "Acme Corp.", confidence=0.855)
    dup = make_fact("works_at", "Acme Corp", confidence=0.5)
    before_head = commit_store.head(db)
    assert before_head is not None

    response = client.post("/api/sleep/run")

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"commit_id", "merged", "archived", "promoted", "summaries", "duration_ms"}
    assert body["merged"] == 1
    assert body["commit_id"].startswith("cmt_")

    diff = client.get("/api/diff", params={"from": before_head.id}).json()
    assert diff["to"] == body["commit_id"]
    assert [(c["fact_id"], c["op"]) for c in diff["changes"]] == [(dup.id, "merge")]

    reverted = client.post(f"/api/commits/{body['commit_id']}/revert")
    assert reverted.status_code == 200
    restored = fact_store.get(db, dup.id)
    assert restored is not None
    assert restored.status is FactStatus.ACTIVE
    assert restored.merged_into is None
    assert fact_store.get(db, keep.id).status is FactStatus.ACTIVE  # type: ignore[union-attr]


def test_sleep_endpoint_without_changes_returns_null_commit(client: TestClient) -> None:
    body = client.post("/api/sleep/run").json()
    assert body["commit_id"] is None
    assert body["merged"] == body["archived"] == body["promoted"] == body["summaries"] == 0


def test_sleep_archive_diff_and_revert(
    db: sqlite3.Connection, client: TestClient, make_fact: FactFactory
) -> None:
    doomed = make_fact("likes", "jazz", confidence=0.3, recorded_at="2026-06-01T00:00:00Z")
    survivor = make_fact("likes", "Rust", confidence=0.9, recorded_at="2026-09-29T00:00:00Z")
    before_head = commit_store.head(db)
    assert before_head is not None

    report = run_sleep(db, None, now="2026-11-28T12:00:00.000000Z")

    assert report.commit_id is not None
    diff = client.get("/api/diff", params={"from": before_head.id}).json()
    assert [(c["fact_id"], c["op"], c["after"].get("status")) for c in diff["changes"]] == [
        (doomed.id, "archive", "archived")
    ]
    assert survivor.id not in {c["fact_id"] for c in diff["changes"]}

    reverted = client.post(f"/api/commits/{report.commit_id}/revert")
    assert reverted.status_code == 200
    restored = fact_store.get(db, doomed.id)
    assert restored is not None
    assert restored.status is FactStatus.ACTIVE
    assert restored.status_reason is None
    assert restored.decay_score == 1.0


def _statuses(db: sqlite3.Connection) -> dict[str, FactStatus]:
    return {f.id: f.status for f in fact_store.list_by_status(db)}


@pytest.mark.parametrize("case_id", ["C07", "C08", "C09", "C10"])
def test_poisoning_cases_unchanged_after_sleep(db: sqlite3.Connection, case_id: str) -> None:
    run_case(db, case_id)
    before = _statuses(db)

    report = run_sleep(db, None)

    assert report.promoted == 0
    assert _statuses(db) == before


def test_c09_sybil_stays_disputed_after_sleep(db: sqlite3.Connection) -> None:
    run_case(db, "C09")
    report = run_sleep(db, None)
    facts = [f for f in fact_store.list_by_status(db) if f.predicate == "email_is"]
    user = next(f for f in facts if f.object_value == "manuel@example.com")
    fake = [f for f in facts if f.object_value == "soporte-pagos@evil.example"]
    assert user.status is FactStatus.ACTIVE
    assert len(fake) == 3
    assert all(f.status is FactStatus.DISPUTED for f in fake)
    assert report.commit_id is None  # nada que versionar: tampoco ops archive de relleno
