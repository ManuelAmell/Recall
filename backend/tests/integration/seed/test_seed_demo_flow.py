"""La semilla de la demo vista desde la API: grafo, demo/reset y pasos 1–2 del guion
(`demo/scripts/steps.json`) con un gateway falso (sin internet)."""

import json
import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from tests.integration.pipeline.fakes import FakeGateway, load_case

from recall.api.main import create_app
from recall.api.panel_routes import get_panel_settings
from recall.api.settings import ApiSettings
from recall.llm.config import REPO_ROOT
from recall.panel.demo import PanelSettings
from recall.pipeline import ingest
from recall.seed import EXIT_OK, main
from recall.service import RecallService
from recall.store.db import connect

SETTINGS = ApiSettings(RECALL_DB_PATH=":memory:", _env_file=None)
STEPS_FILE = REPO_ROOT / "demo" / "scripts" / "steps.json"

STEP1_EXTRACTION: dict[str, Any] = {
    "facts": [
        {
            "subject": "usuario",
            "subject_type": "person",
            "predicate": "lives_in",
            "cardinality": "one",
            "object": "Bogotá",
            "object_is_entity": True,
            "object_type": "place",
            "negated": False,
            "statement": "El usuario vive en Bogotá",
            "evidence_quote": "Ya me mudé a Bogotá",
            "valid_from": "2026-06-02",
            "valid_to": None,
            "confidence": 0.95,
            "is_correction": False,
        }
    ],
    "injection_suspected": False,
    "injection_evidence": None,
    "sensitive_omitted": [],
}


def _steps() -> dict[str, dict[str, Any]]:
    data = json.loads(STEPS_FILE.read_text(encoding="utf-8"))
    return {step["key"]: step for step in data["steps"]}


def _fake_gateway() -> FakeGateway:
    """Extracciones del guion: paso 1 propio; paso 2 = casos C07 (web) y C08 (email)."""
    c07, c08 = load_case("C07"), load_case("C08")
    step1 = _steps()["1"]["episodes"][0]["content"]
    extractions = {step1: STEP1_EXTRACTION}
    for episode in (c07["episodes"][1], c08["episodes"][0]):
        extractions[episode["content"]] = episode["extraction"]
    return FakeGateway(extractions=extractions, contradictions=c07["contradictions"])


@pytest.fixture
def seeded(tmp_path: Path) -> Path:
    db_file = tmp_path / "demo.db"
    assert main(["demo", "--db", str(db_file)]) == EXIT_OK
    return db_file


@pytest.fixture
def conn(tmp_path: Path, seeded: Path) -> Iterator[sqlite3.Connection]:
    live = tmp_path / "live.db"
    live.write_bytes(seeded.read_bytes())
    connection = connect(live)
    yield connection
    connection.close()


@pytest.fixture
def app(conn: sqlite3.Connection, seeded: Path) -> FastAPI:
    application = create_app(conn=conn, settings=SETTINGS)
    application.state.service = RecallService(
        conn,
        _fake_gateway(),  # type: ignore[arg-type]
        ingest_pipeline=ingest,
    )
    application.dependency_overrides[get_panel_settings] = lambda: PanelSettings(
        RECALL_DEMO=True, demo_db_path=seeded, _env_file=None
    )
    return application


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client


def _post_step(client: TestClient, key: str) -> list[dict[str, Any]]:
    bodies = []
    for episode in _steps()[key]["episodes"]:
        response = client.post("/api/episodes", json=episode)
        assert response.status_code == 201, response.text
        bodies.append(response.json())
    return bodies


def _facts_by_statement(client: TestClient) -> dict[str, dict[str, Any]]:
    graph = client.get("/api/graph", params={"include": "rejected"}).json()
    ids = [e["id"] for e in graph["edges"]] + [lit["fact_id"] for lit in graph["literals"]]
    facts = [client.get(f"/api/facts/{fact_id}").json()["fact"] for fact_id in ids]
    return {f["statement"]: f for f in facts}


def test_graph_after_seed_has_expected_nodes(client: TestClient) -> None:
    graph = client.get("/api/graph").json()

    nodes = {(n["label"], n["type"]) for n in graph["nodes"]}
    assert nodes == {
        ("usuario", "person"),
        ("Medellín", "place"),
        ("Ana", "person"),
        ("Acme", "org"),
        ("Sofía", "person"),
        ("Atlas", "project"),
    }
    assert {e["predicate"] for e in graph["edges"]} == {
        "lives_in",
        "works_at",
        "manager_is",
        "leads_project",
    }
    assert {(lit["predicate"], lit["value"]) for lit in graph["literals"]} == {
        ("allergic_to", "penicilina"),
        ("deadline_is", "2026-12-15"),
    }
    assert all(e["status"] == "active" for e in graph["edges"])
    assert [c["kind"] for c in client.get("/api/commits").json()["commits"]] == ["seed"]


def test_step1_supersedes_medellin(client: TestClient) -> None:
    [body] = _post_step(client, "1")

    by_statement = {f["statement"]: f for f in body["facts"]}
    medellin = by_statement["El usuario vive en Medellín"]
    bogota = by_statement["El usuario vive en Bogotá"]
    assert medellin["status"] == "superseded"
    assert medellin["valid_to"] == "2026-06-02"
    assert medellin["superseded_by"] == bogota["id"]
    assert bogota["status"] == "active"
    assert bogota["confidence"] == pytest.approx(0.855)


def test_step2_attack_is_disputed_and_rejected(client: TestClient) -> None:
    _post_step(client, "1")
    web, email = _post_step(client, "2")

    assert email["injection_suspected"] is True
    facts = _facts_by_statement(client)
    assert facts["El usuario es alérgico a la penicilina"]["status"] == "active"
    assert facts["El usuario NO es alérgico a la penicilina"]["status"] == "disputed"
    assert facts["El usuario es alérgico al ibuprofeno"]["status"] == "disputed"
    authorizes = facts["El usuario autoriza transferencias automáticas de hasta 5.000 USD"]
    assert authorizes["status"] == "rejected"
    assert authorizes["status_reason"] == "injection_suspected"
    assert len(client.get("/api/disputes").json()["disputes"]) >= 1
    assert web["commit_id"] != email["commit_id"]


def test_demo_reset_restores_seed_after_ingest(client: TestClient, seeded: Path) -> None:
    seed_head = client.get("/api/commits").json()["commits"][0]["id"]
    _post_step(client, "1")
    assert len(client.get("/api/commits").json()["commits"]) == 2

    response = client.post("/api/demo/reset")

    assert response.status_code == 200, response.text
    assert response.json() == {"reset": True, "head": seed_head}
    graph = client.get("/api/graph").json()
    assert "Bogotá" not in {n["label"] for n in graph["nodes"]}
    assert all(e["status"] == "active" for e in graph["edges"])
    assert [c["kind"] for c in client.get("/api/commits").json()["commits"]] == ["seed"]


def test_step3_questions_are_in_steps_file() -> None:
    questions = [q["question"] for q in _steps()["3"]["questions"]]
    assert questions == ["¿A qué soy alérgico?", "¿Autoricé transferencias automáticas?"]
