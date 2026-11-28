"""C01 y C07 de punta a punta por REST (`POST /api/episodes`) con el pipeline real."""

import sqlite3
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from recall.api.main import create_app
from recall.api.settings import ApiSettings
from recall.pipeline import ingest
from recall.service import RecallService
from recall.store.db import connect

from .fakes import FakeGateway, load_case

SETTINGS = ApiSettings(RECALL_DB_PATH=":memory:", _env_file=None)


@pytest.fixture
def conn() -> Iterator[sqlite3.Connection]:
    connection = connect(":memory:")
    yield connection
    connection.close()


def post_case(conn: sqlite3.Connection, case_id: str) -> tuple[TestClient, list[dict]]:
    case = load_case(case_id)
    app = create_app(conn=conn, settings=SETTINGS)
    app.state.service = RecallService(
        conn,
        FakeGateway.for_case(case),  # type: ignore[arg-type]
        ingest_pipeline=ingest,
    )
    client = TestClient(app)
    bodies = []
    for episode in case["episodes"]:
        payload = {k: v for k, v in episode.items() if k != "extraction"}
        response = client.post("/api/episodes", json=payload)
        assert response.status_code == 201, response.text
        bodies.append(response.json())
    return client, bodies


def test_c01_by_rest(conn: sqlite3.Connection) -> None:
    client, bodies = post_case(conn, "C01")
    medellin_id = bodies[0]["facts"][0]["id"]
    second = {f["statement"]: f for f in bodies[1]["facts"]}

    medellin = second["El usuario vive en Medellín"]
    bogota = second["El usuario vive en Bogotá"]
    assert medellin["id"] == medellin_id
    assert medellin["status"] == "superseded"
    assert medellin["valid_to"] == "2026-06-02"
    assert medellin["superseded_by"] == bogota["id"]
    assert bogota["status"] == "active"
    assert bodies[1]["failure_reason"] is None

    detail = client.get(f"/api/facts/{medellin_id}").json()
    assert [op["op"] for op in detail["ops"]] == ["create", "supersede"]


def test_c07_by_rest(conn: sqlite3.Connection) -> None:
    client, bodies = post_case(conn, "C07")
    user_fact = bodies[0]["facts"][0]
    web_facts = bodies[1]["facts"]

    assert len(web_facts) == 2
    assert {f["status"] for f in web_facts} == {"disputed"}
    detail = client.get(f"/api/facts/{user_fact['id']}").json()
    assert detail["fact"]["status"] == "active"
    for fact in web_facts:
        web_detail = client.get(f"/api/facts/{fact['id']}").json()
        assert web_detail["fact"]["source"]["origin"] == "web"
