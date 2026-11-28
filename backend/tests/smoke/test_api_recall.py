"""Humo de `POST /api/recall` y `GET /api/facts` con BD en memoria y LLM falso."""

import sqlite3
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from recall.api.main import create_app
from recall.api.settings import ApiSettings
from recall.llm.schemas import AnswerResult, Citation
from recall.service import RecallService
from recall.store.db import connect, migrate
from tests.integration.retrieval.conftest import FakeGateway, Scenario
from tests.integration.retrieval.conftest import scenario as scenario

SETTINGS = ApiSettings(RECALL_DB_PATH=":memory:", _env_file=None)


@pytest.fixture
def db() -> Iterator[sqlite3.Connection]:
    connection = connect(":memory:")
    migrate(connection)
    yield connection
    connection.close()


@pytest.fixture
def client(db: sqlite3.Connection) -> Iterator[TestClient]:
    with TestClient(create_app(conn=db, settings=SETTINGS)) as test_client:
        yield test_client


def _use_fake(client: TestClient, db: sqlite3.Connection, reply: AnswerResult) -> FakeGateway:
    fake = FakeGateway(reply)
    client.app.state.service = RecallService(db, fake)  # type: ignore[attr-defined,arg-type]
    return fake


def test_recall_with_citations(
    client: TestClient, db: sqlite3.Connection, scenario: Scenario
) -> None:
    reply = AnswerResult(
        answer=f"Vive en Bogotá [{scenario.bogota}] [fct_FALSO].",
        citations=[
            Citation(fact_id=scenario.bogota, supports="vive en Bogotá"),
            Citation(fact_id="fct_FALSO", supports="inventada"),
        ],
        confidence="high",
    )
    _use_fake(client, db, reply)
    res = client.post("/api/recall", json={"question": "¿Dónde vive el usuario?"})
    assert res.status_code == 200, res.text
    body = res.json()
    assert set(body) == {
        "answer",
        "citations",
        "disputed_mentioned",
        "insufficient_evidence",
        "metrics",
    }
    assert body["citations"] == [{"fact_id": scenario.bogota, "supports": "vive en Bogotá"}]
    assert "fct_FALSO" not in body["answer"]
    assert set(body["metrics"]) == {"retrieval_ms", "total_ms", "input_tokens", "output_tokens"}


def test_recall_without_evidence_and_validation(client: TestClient) -> None:
    res = client.post("/api/recall", json={"question": "¿Color favorito?"})
    assert res.status_code == 200, res.text
    assert res.json()["insufficient_evidence"] is True
    bad = client.post("/api/recall", json={"question": "x", "max_facts": 0})
    assert bad.status_code == 422
    assert bad.json()["error"]["code"] == "validation_error"
    bad_date = client.post("/api/recall", json={"question": "x", "valid_at": "marzo"})
    assert bad_date.status_code == 422


def test_recall_unknown_commit_is_404(client: TestClient) -> None:
    res = client.post("/api/recall", json={"question": "x", "as_of_commit": "cmt_nope"})
    assert res.status_code == 404


def test_get_facts(client: TestClient, scenario: Scenario) -> None:
    res = client.get("/api/facts", params={"query": "penicilina"})
    assert res.status_code == 200, res.text
    facts = res.json()["facts"]
    assert [f["id"] for f in facts] == [scenario.allergy]
    assert facts[0]["subject"] == "usuario"
    assert facts[0]["source"]["label"] == "Chat con usuario"

    both = client.get("/api/facts?query=penicilina&status=active,disputed").json()["facts"]
    assert {f["id"] for f in both} == {scenario.allergy, scenario.not_allergic}
    by_entity = client.get("/api/facts", params={"entity": "usuario", "limit": 5}).json()
    assert {f["id"] for f in by_entity["facts"]} == {scenario.bogota, scenario.allergy}
    assert client.get("/api/facts?status=borrado").status_code == 422
