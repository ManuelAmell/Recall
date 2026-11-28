"""Tests de humo de las rutas del panel (docs/03 §2) con BD en memoria y sin LLM."""

import json
import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from recall.api.main import create_app
from recall.api.panel_routes import get_benchmark_results_dir, get_panel_settings
from recall.api.settings import ApiSettings
from recall.domain.ids import utc_now_iso
from recall.domain.models import FactSource
from recall.panel.demo import PanelSettings
from recall.store import fact_sources, query_log
from recall.store.db import connect, migrate
from recall.versioning import commit as create_commit
from tests.panel_scenario import Scenario, build

SETTINGS = ApiSettings(RECALL_DB_PATH=":memory:", _env_file=None)


@pytest.fixture
def conn() -> Iterator[sqlite3.Connection]:
    connection = connect(":memory:")
    migrate(connection)
    yield connection
    connection.close()


@pytest.fixture
def app(conn: sqlite3.Connection, tmp_path: Path) -> FastAPI:
    application = create_app(conn=conn, settings=SETTINGS)
    application.dependency_overrides[get_benchmark_results_dir] = lambda: tmp_path / "results"
    application.dependency_overrides[get_panel_settings] = lambda: PanelSettings(
        RECALL_DEMO=False, demo_db_path=tmp_path / "demo.db", _env_file=None
    )
    return application


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def sc(conn: sqlite3.Connection) -> Scenario:
    return build(conn)


def _edge_ids(body: dict) -> dict[str, str]:
    return {e["id"]: e["status"] for e in body["edges"]}


# --- /graph ---


def test_graph_as_of_before_and_after_supersede(client: TestClient, sc: Scenario) -> None:
    before = client.get("/api/graph", params={"as_of_commit": sc.c1_commit})
    assert before.status_code == 200, before.text
    body = before.json()
    assert body["as_of_commit"] == sc.c1_commit
    assert set(body) == {"as_of_commit", "nodes", "edges", "literals"}
    assert body["edges"] == [
        {
            "id": sc.a1.id,
            "source": sc.user.id,
            "target": sc.medellin.id,
            "predicate": "lives_in",
            "status": "active",
            "confidence": 0.855,
        }
    ]
    assert body["literals"] == [
        {
            "fact_id": sc.b1.id,
            "entity_id": sc.user.id,
            "predicate": "allergic_to",
            "value": "penicilina",
            "status": "active",
        }
    ]
    assert body["nodes"] == [
        {"id": sc.user.id, "label": "usuario", "type": "person"},
        {"id": sc.medellin.id, "label": "Medellín", "type": "place"},
    ]

    after = client.get("/api/graph", params={"as_of_commit": sc.c2_commit}).json()
    assert _edge_ids(after) == {sc.a1.id: "superseded", sc.a2.id: "active"}
    assert sc.b2.id not in {lit["fact_id"] for lit in after["literals"]}


def test_graph_head_default_and_valid_at(client: TestClient, sc: Scenario) -> None:
    head = client.get("/api/graph").json()
    assert head["as_of_commit"] == sc.c3_commit
    assert {lit["fact_id"]: lit["status"] for lit in head["literals"]} == {
        sc.b1.id: "active",
        sc.b2.id: "disputed",
    }
    march = client.get("/api/graph", params={"valid_at": "2026-03-01"}).json()
    assert _edge_ids(march) == {sc.a1.id: "superseded"}
    july = client.get("/api/graph", params={"valid_at": "2026-07-01T00:00:00Z"}).json()
    assert _edge_ids(july) == {sc.a2.id: "active"}


def test_graph_hides_rejected_unless_included(client: TestClient, sc: Scenario) -> None:
    client.post(f"/api/disputes/{sc.b2.id}/resolve", json={"action": "keep_current"})
    default = client.get("/api/graph").json()
    assert sc.b2.id not in {lit["fact_id"] for lit in default["literals"]}
    included = client.get("/api/graph", params={"include": "archived,rejected"}).json()
    assert {lit["fact_id"]: lit["status"] for lit in included["literals"]}[sc.b2.id] == "rejected"


def test_graph_errors(client: TestClient, sc: Scenario) -> None:
    assert client.get("/api/graph", params={"as_of_commit": "cmt_NO"}).status_code == 404
    bad = client.get("/api/graph", params={"include": "active"})
    assert bad.status_code == 422
    assert bad.json()["error"]["code"] == "validation_error"
    assert client.get("/api/graph", params={"valid_at": "ayer"}).status_code == 422


def test_graph_empty_db(client: TestClient) -> None:
    assert client.get("/api/graph").json() == {
        "as_of_commit": None,
        "nodes": [],
        "edges": [],
        "literals": [],
    }


# --- /disputes ---


def test_list_disputes(client: TestClient, conn: sqlite3.Connection, sc: Scenario) -> None:
    other = fact_sources.add(
        conn,
        FactSource(
            fact_id=sc.b2.id,
            source_id=sc.chat.id,
            episode_id=sc.b2.episode_id,
            added_at=utc_now_iso(),
        ),
    )
    assert other
    body = client.get("/api/disputes").json()
    [dispute] = body["disputes"]
    assert dispute["disputed"]["id"] == sc.b2.id
    assert dispute["disputed"]["source"]["origin"] == "web"
    assert dispute["current"]["id"] == sc.b1.id
    assert dispute["current"]["subject"] == "usuario"
    assert dispute["reason"] == "conflicts_with_trusted"
    assert dispute["corroborations"] == 1


def test_resolve_accept_new(client: TestClient, sc: Scenario) -> None:
    response = client.post(
        f"/api/disputes/{sc.b2.id}/resolve", json={"action": "accept_new", "note": "confirmado"}
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["kind"] == "resolve"
    assert body["action"] == "accept_new"
    assert [(c["fact_id"], c["op"]) for c in body["changes"]] == [
        (sc.b2.id, "resolve"),
        (sc.b1.id, "supersede"),
    ]

    [commit] = [c for c in client.get("/api/commits").json()["commits"] if c["kind"] == "resolve"]
    assert commit["id"] == body["commit_id"]
    assert commit["author"] == "human:panel"
    assert "confirmado" in commit["message"]

    new = client.get(f"/api/facts/{sc.b2.id}").json()["fact"]
    old = client.get(f"/api/facts/{sc.b1.id}").json()["fact"]
    assert new["status"] == "active"
    assert old["status"] == "superseded"
    assert old["superseded_by"] == sc.b2.id
    assert old["valid_to"]
    assert client.get("/api/disputes").json() == {"disputes": []}

    # viaje en el tiempo: antes de resolver seguía en disputa
    past = client.get("/api/graph", params={"as_of_commit": sc.c3_commit}).json()
    assert {lit["fact_id"]: lit["status"] for lit in past["literals"]}[sc.b2.id] == "disputed"


def test_resolve_keep_current_and_reject_both(
    client: TestClient, conn: sqlite3.Connection, sc: Scenario
) -> None:
    keep = client.post(f"/api/disputes/{sc.b2.id}/resolve", json={"action": "keep_current"})
    assert keep.status_code == 200
    detail = client.get(f"/api/facts/{sc.b2.id}").json()["fact"]
    assert (detail["status"], detail["status_reason"]) == ("rejected", "resolved:keep_current")
    assert client.get(f"/api/facts/{sc.b1.id}").json()["fact"]["status"] == "active"

    again = client.post(f"/api/disputes/{sc.b2.id}/resolve", json={"action": "reject_both"})
    assert again.status_code == 422
    assert again.json()["error"]["code"] == "validation_error"


def test_resolve_reject_both(client: TestClient, sc: Scenario) -> None:
    body = client.post(f"/api/disputes/{sc.b2.id}/resolve", json={"action": "reject_both"}).json()
    assert {c["fact_id"] for c in body["changes"]} == {sc.b1.id, sc.b2.id}
    for fid in (sc.b1.id, sc.b2.id):
        assert client.get(f"/api/facts/{fid}").json()["fact"]["status"] == "rejected"


def test_resolve_errors(client: TestClient, sc: Scenario) -> None:
    missing = client.post("/api/disputes/fct_NO/resolve", json={"action": "keep_current"})
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "not_found"
    active = client.post(f"/api/disputes/{sc.b1.id}/resolve", json={"action": "keep_current"})
    assert active.status_code == 422
    bad = client.post(f"/api/disputes/{sc.b2.id}/resolve", json={"action": "borrar"})
    assert bad.status_code == 422


# --- PATCH /sources ---


def test_patch_source_trust_without_commit(client: TestClient, sc: Scenario) -> None:
    commits_before = len(client.get("/api/commits").json()["commits"])
    response = client.patch(f"/api/sources/{sc.web.id}", json={"trust": 0.2})
    assert response.status_code == 200, response.text
    assert response.json()["trust"] == 0.2
    assert len(client.get("/api/commits").json()["commits"]) == commits_before
    assert client.patch(f"/api/sources/{sc.web.id}", json={"trust": 1.5}).status_code == 422
    assert client.patch("/api/sources/src_NO", json={"trust": 0.5}).status_code == 404


# --- /events ---


def test_events(client: TestClient, sc: Scenario) -> None:
    recent = client.get("/api/events").json()
    assert [c["id"] for c in recent["commits"]] == [sc.c1_commit, sc.c2_commit, sc.c3_commit]
    assert recent["head"] == sc.c3_commit
    since = client.get("/api/events", params={"since": sc.c1_commit}).json()
    assert [c["id"] for c in since["commits"]] == [sc.c2_commit, sc.c3_commit]
    assert since["commits"][0]["ops_count"] == 2
    assert client.get("/api/events", params={"since": sc.c3_commit}).json()["commits"] == []
    assert client.get("/api/events", params={"since": "cmt_NO"}).status_code == 404


# --- /metrics ---


def test_metrics_empty_matches_docs(client: TestClient) -> None:
    assert client.get("/api/metrics").json() == {
        "live": {
            "queries": 0,
            "retrieval_ms_p50": None,
            "total_ms_p50": None,
            "total_ms_p95": None,
            "avg_input_tokens": None,
            "avg_fullctx_tokens": None,
        },
        "benchmark": {"run_id": None, "status": "not_run"},
    }


def test_metrics_with_queries_and_benchmark(
    client: TestClient, conn: sqlite3.Connection, tmp_path: Path
) -> None:
    for total in (100, 200, 300, 400):
        query_log.insert(
            conn,
            question="q",
            retrieval_ms=total // 10,
            total_ms=total,
            input_tokens=500,
            output_tokens=50,
            fact_ids=[],
            fullctx_tokens=5000,
        )
    query_log.insert(
        conn,
        question="q",
        retrieval_ms=1,
        total_ms=1,
        input_tokens=1,
        output_tokens=1,
        fact_ids=[],
        system="rag",
    )
    (tmp_path / "results").mkdir()
    (tmp_path / "results" / "20261128-1400.json").write_text(json.dumps({"accuracy": 0.9}))
    body = client.get("/api/metrics").json()
    assert body["live"] == {
        "queries": 4,
        "retrieval_ms_p50": 20.0,
        "total_ms_p50": 200.0,
        "total_ms_p95": 400.0,
        "avg_input_tokens": 500.0,
        "avg_fullctx_tokens": 5000.0,
    }
    assert body["benchmark"]["run_id"] == "20261128-1400"
    assert body["benchmark"]["accuracy"] == 0.9


# --- /demo/reset ---


def test_demo_reset_forbidden_without_flag(client: TestClient) -> None:
    response = client.post("/api/demo/reset")
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "forbidden"


def _enable_demo(app: FastAPI, demo_db: Path) -> None:
    app.dependency_overrides[get_panel_settings] = lambda: PanelSettings(
        RECALL_DEMO=True, demo_db_path=demo_db, _env_file=None
    )


def test_demo_reset_restores_fixture(
    app: FastAPI, client: TestClient, sc: Scenario, tmp_path: Path
) -> None:
    fixture = connect(str(tmp_path / "demo.db"))
    migrate(fixture)
    seed = create_commit(
        fixture, kind="seed", message="seed: demo", author="system:seed", changes=[]
    )
    fixture.close()
    _enable_demo(app, tmp_path / "demo.db")

    response = client.post("/api/demo/reset")
    assert response.status_code == 200, response.text
    assert response.json() == {"reset": True, "head": seed.id}
    assert client.get("/api/graph").json()["nodes"] == []
    assert client.get(f"/api/facts/{sc.a1.id}").status_code == 404
    assert (tmp_path / "demo.db").is_file()


def test_demo_reset_without_fixture_runs_seed(
    app: FastAPI, client: TestClient, sc: Scenario, tmp_path: Path
) -> None:
    _enable_demo(app, tmp_path / "no-existe.db")
    body = client.post("/api/demo/reset").json()
    assert body["reset"] is True
    [commit] = client.get("/api/commits").json()["commits"]
    assert commit["id"] == body["head"]
    assert commit["kind"] == "seed"
    assert client.get("/api/disputes").json() == {"disputes": []}


def test_demo_reset_file_db_runs_seed_cli(tmp_path: Path) -> None:
    db_file = tmp_path / "recall.db"
    conn = connect(str(db_file))
    try:
        app = create_app(conn=conn, settings=SETTINGS)
        build(conn)
        _enable_demo(app, tmp_path / "no-existe.db")
        with TestClient(app) as client:
            body = client.post("/api/demo/reset").json()
            commits = client.get("/api/commits").json()["commits"]
        assert [c["kind"] for c in commits] == ["seed"]
        assert commits[0]["id"] == body["head"]
    finally:
        conn.close()
