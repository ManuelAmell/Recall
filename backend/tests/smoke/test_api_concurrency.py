"""La API con BD en archivo aguanta peticiones en paralelo (una conexión SQLite por hilo).

Regresión: con una única conexión compartida entre los hilos del threadpool de FastAPI,
`GET /api/facts/{id}` y `/api/graph` en paralelo daban 404/500 intermitentes
(`sqlite3.InterfaceError`).
"""

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from recall.api.main import create_app
from recall.api.panel_routes import get_panel_settings
from recall.api.settings import ApiSettings
from recall.panel.demo import PanelSettings
from recall.store.db import connect, migrate
from recall.versioning import commit as create_commit
from tests.panel_scenario import Scenario, build

ROUNDS = 8
WORKERS = 16


@pytest.fixture
def db_file(tmp_path: Path) -> Path:
    return tmp_path / "concurrency.db"


@pytest.fixture
def scenario(db_file: Path) -> Iterator[Scenario]:
    conn = connect(db_file)
    try:
        migrate(conn)
        yield build(conn)
    finally:
        conn.close()


@pytest.fixture
def demo_db(tmp_path: Path) -> Path:
    return tmp_path / "demo.db"


@pytest.fixture
def client(db_file: Path, demo_db: Path, scenario: Scenario) -> Iterator[TestClient]:
    settings = ApiSettings(RECALL_DB_PATH=str(db_file), _env_file=None)
    app = create_app(settings=settings)
    app.dependency_overrides[get_panel_settings] = lambda: PanelSettings(
        RECALL_DEMO=True, demo_db_path=demo_db, _env_file=None
    )
    with TestClient(app) as test_client:
        yield test_client


def _parallel_get(client: TestClient, paths: list[str]) -> list[tuple[str, int]]:
    def fetch(path: str) -> tuple[str, int]:
        return path, client.get(path).status_code

    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        return list(pool.map(fetch, paths))


def test_parallel_fact_and_graph_reads_never_fail(client: TestClient, scenario: Scenario) -> None:
    fact_ids = [scenario.a1.id, scenario.a2.id, scenario.b1.id, scenario.b2.id]
    paths = [f"/api/facts/{fid}" for fid in fact_ids] + ["/api/graph"]
    requests = paths * ROUNDS

    failures = [(path, status) for path, status in _parallel_get(client, requests) if status != 200]
    assert failures == []


def test_demo_reset_is_visible_from_every_thread(
    client: TestClient, scenario: Scenario, demo_db: Path
) -> None:
    fixture = connect(demo_db)
    migrate(fixture)
    seed = create_commit(
        fixture, kind="seed", message="seed: demo", author="system:seed", changes=[]
    )
    fixture.close()
    fact_path = f"/api/facts/{scenario.a1.id}"
    # Calienta el threadpool: cada hilo abre su propia conexión antes del reset.
    assert {status for _, status in _parallel_get(client, [fact_path] * ROUNDS * 4)} == {200}

    response = client.post("/api/demo/reset")
    assert response.status_code == 200, response.text
    assert response.json() == {"reset": True, "head": seed.id}

    after = _parallel_get(client, [fact_path] * ROUNDS * 4)
    assert {status for _, status in after} == {404}
    heads = {client.get("/api/commits").json()["commits"][0]["id"] for _ in range(ROUNDS)}
    assert heads == {seed.id}
