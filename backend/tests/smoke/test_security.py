"""Humo de `RECALL_ADMIN_TOKEN`, límite de peticiones, y arranque del contenedor.

Con token, las seis operaciones de humano exigen `Authorization: Bearer <token>`; las
lecturas, `POST /episodes` y `POST /recall` siguen públicas (modo jurado). Sin token, la
API se comporta como en local. El límite por IP solo cuenta las rutas que gastan LLM.
"""

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from recall.api.main import create_app
from recall.api.security import RateLimiter
from recall.api.settings import ApiSettings
from recall.llm.config import get_settings
from recall.service import RecallService
from recall.store.db import connect, migrate

EPISODE = {"content": "Ya me mudé a Bogotá.", "origin": "user_said", "source_label": "Chat"}
TOKEN = "secreto-de-prueba"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture(autouse=True)
def _hermetic_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[None]:
    """Ni la `.env` local ni las variables del proceso cambian estos tests."""
    for name in (
        "RECALL_ADMIN_TOKEN",
        "RECALL_RATE_LIMIT_PER_MIN",
        "RECALL_TRUST_PROXY",
        "RECALL_SEED_ON_START",
        "PORT",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("RECALL_LLM_MODE", "replay")
    monkeypatch.setenv("RECALL_REPLAY_DIR", str(tmp_path / "llm-cache"))
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _settings(**overrides: object) -> ApiSettings:
    return ApiSettings(RECALL_DB_PATH=":memory:", _env_file=None, **overrides)


@pytest.fixture
def conn() -> Iterator[sqlite3.Connection]:
    connection = connect(":memory:")
    migrate(connection)
    yield connection
    connection.close()


def _client(conn: sqlite3.Connection, **overrides: object) -> TestClient:
    return TestClient(create_app(conn=conn, settings=_settings(**overrides)))


@pytest.fixture
def admin_client(conn: sqlite3.Connection) -> Iterator[TestClient]:
    with _client(conn, RECALL_ADMIN_TOKEN=TOKEN) as client:
        yield client


@pytest.fixture
def open_client(conn: sqlite3.Connection) -> Iterator[TestClient]:
    """Sin `RECALL_ADMIN_TOKEN`: comportamiento local de siempre."""
    with _client(conn) as client:
        yield client


def _error(response: object) -> dict[str, object]:
    body = response.json()  # type: ignore[attr-defined]
    assert set(body) == {"error"}
    error = body["error"]
    assert set(error) == {"code", "message", "details"}
    return error


# --- token de admin: operaciones de humano ---


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("post", "/api/commits/cmt_NOEXISTE/revert", None),
        ("post", "/api/disputes/fct_NOEXISTE/resolve", {"action": "keep_current"}),
        ("patch", "/api/sources/src_NOEXISTE", {"trust": 0.5}),
        ("post", "/api/demo/reset", None),
        ("post", "/api/episodes/epi_NOEXISTE/reingest", None),
        ("post", "/api/sleep/run", None),
    ],
)
def test_human_operations_require_token(
    admin_client: TestClient, method: str, path: str, body: dict[str, object] | None
) -> None:
    response = getattr(admin_client, method)(path, json=body)
    assert response.status_code == 401, response.text
    error = _error(response)
    assert error["code"] == "unauthorized"
    assert error["message"]
    assert error["details"]["header"] == "Authorization: Bearer <RECALL_ADMIN_TOKEN>"


@pytest.mark.parametrize(
    "header",
    ["Bearer otro-token", f"bearer {TOKEN}x", "Token " + TOKEN, "Bearer", "Bearer   ", TOKEN],
)
def test_wrong_or_malformed_header_is_401(admin_client: TestClient, header: str) -> None:
    response = admin_client.post(
        "/api/commits/cmt_NOEXISTE/revert", headers={"Authorization": header}
    )
    assert response.status_code == 401
    assert _error(response)["code"] == "unauthorized"


def test_correct_token_reaches_the_operation(admin_client: TestClient) -> None:
    revert = admin_client.post("/api/commits/cmt_NOEXISTE/revert", headers=AUTH)
    assert revert.status_code == 404, revert.text
    assert _error(revert)["code"] == "not_found"

    resolve = admin_client.post(
        "/api/disputes/fct_NOEXISTE/resolve", json={"action": "keep_current"}, headers=AUTH
    )
    assert resolve.status_code == 404

    source = admin_client.patch("/api/sources/src_NOEXISTE", json={"trust": 0.5}, headers=AUTH)
    assert source.status_code == 404

    reingest = admin_client.post("/api/episodes/epi_NOEXISTE/reingest", headers=AUTH)
    assert reingest.status_code == 404

    sleep = admin_client.post("/api/sleep/run", headers=AUTH)
    assert sleep.status_code == 200, sleep.text
    assert set(sleep.json()) == {
        "commit_id",
        "merged",
        "archived",
        "promoted",
        "summaries",
        "duration_ms",
    }

    demo = admin_client.post("/api/demo/reset", headers=AUTH)
    assert demo.status_code == 403
    assert _error(demo)["code"] == "forbidden"


def test_bearer_scheme_is_case_insensitive(admin_client: TestClient) -> None:
    response = admin_client.post(
        "/api/commits/cmt_NOEXISTE/revert", headers={"Authorization": f"bearer {TOKEN}"}
    )
    assert response.status_code == 404


# --- token de admin: lo público sigue público ---


def test_jury_mode_needs_no_token(admin_client: TestClient) -> None:
    episode = admin_client.post("/api/episodes", json=EPISODE)
    assert episode.status_code == 201, episode.text
    assert episode.json()["episode_id"].startswith("epi_")

    recall = admin_client.post("/api/recall", json={"question": "¿Dónde vive?"})
    assert recall.status_code == 200, recall.text
    assert "insufficient_evidence" in recall.json()

    for path in ("/api/health", "/api/graph", "/api/commits", "/api/disputes", "/api/facts"):
        assert admin_client.get(path).status_code == 200, path


# --- sin token: comportamiento local ---


def test_without_token_human_operations_are_open(open_client: TestClient) -> None:
    revert = open_client.post("/api/commits/cmt_NOEXISTE/revert")
    assert revert.status_code == 404
    assert _error(revert)["code"] == "not_found"

    resolve = open_client.post(
        "/api/disputes/fct_NOEXISTE/resolve", json={"action": "keep_current"}
    )
    assert resolve.status_code == 404

    assert open_client.patch("/api/sources/src_NO", json={"trust": 0.5}).status_code == 404
    assert open_client.post("/api/episodes/epi_NO/reingest").status_code == 404
    assert open_client.post("/api/sleep/run").status_code == 200
    assert open_client.post("/api/demo/reset").status_code == 403


def test_empty_token_means_open(conn: sqlite3.Connection) -> None:
    with _client(conn, RECALL_ADMIN_TOKEN="") as client:
        assert client.post("/api/commits/cmt_NOEXISTE/revert").status_code == 404


# --- límite de peticiones ---


def test_rate_limit_returns_429_after_the_limit(conn: sqlite3.Connection) -> None:
    with _client(conn, RECALL_RATE_LIMIT_PER_MIN=2) as client:
        assert client.post("/api/recall", json={"question": "a"}).status_code == 200
        assert client.post("/api/episodes", json=EPISODE).status_code == 201
        limited = client.post("/api/recall", json={"question": "b"})
        assert limited.status_code == 429, limited.text
        error = _error(limited)
        assert error["code"] == "rate_limited"
        assert error["details"] == {"limit_per_min": 2}

        # Las lecturas no gastan LLM: no pasan por el limitador.
        assert client.get("/api/health").status_code == 200
        assert client.get("/api/facts").status_code == 200


def test_rate_limit_is_off_by_default(open_client: TestClient) -> None:
    for _ in range(20):
        assert open_client.post("/api/recall", json={"question": "x"}).status_code == 200


def test_forwarded_for_counts_separately_only_with_trust_proxy(conn: sqlite3.Connection) -> None:
    with _client(conn, RECALL_RATE_LIMIT_PER_MIN=1, RECALL_TRUST_PROXY=True) as client:
        first = {"X-Forwarded-For": "203.0.113.1"}
        second = {"X-Forwarded-For": "203.0.113.2, 10.0.0.1"}
        assert client.post("/api/recall", json={"question": "a"}, headers=first).status_code == 200
        assert client.post("/api/recall", json={"question": "b"}, headers=first).status_code == 429
        assert client.post("/api/recall", json={"question": "c"}, headers=second).status_code == 200


def test_forwarded_for_is_ignored_without_trust_proxy(conn: sqlite3.Connection) -> None:
    with _client(conn, RECALL_RATE_LIMIT_PER_MIN=1) as client:
        headers = {"X-Forwarded-For": "203.0.113.9"}
        first = client.post("/api/recall", json={"question": "a"}, headers=headers)
        second = client.post("/api/recall", json={"question": "b"}, headers=headers)
        assert first.status_code == 200
        assert second.status_code == 429


def test_rate_limiter_fixed_window() -> None:
    limiter = RateLimiter(2)
    assert limiter.allow("a", now=0.0)
    assert limiter.allow("a", now=30.0)
    assert not limiter.allow("a", now=59.9)
    assert limiter.allow("a", now=60.0)  # ventana nueva
    assert limiter.allow("b", now=60.0)  # otra IP, otra ventana


def test_rate_limiter_with_zero_is_unlimited() -> None:
    limiter = RateLimiter(0)
    assert all(limiter.allow("a", now=0.0) for _ in range(100))


# --- arranque del contenedor (disco persistente) ---


def test_seed_on_start_fills_an_empty_database(tmp_path: Path) -> None:
    settings = ApiSettings(
        RECALL_DB_PATH=str(tmp_path / "recall.db"),
        RECALL_SEED_ON_START=True,
        _env_file=None,
    )
    with TestClient(create_app(settings=settings)) as client:
        graph = client.get("/api/graph").json()
        assert {n["label"] for n in graph["nodes"]} >= {"usuario", "Medellín", "Ana"}
        commits = client.get("/api/commits").json()["commits"]
        assert [c["kind"] for c in commits] == ["seed"]
        seed_head = commits[0]["id"]

    # Segundo arranque: la BD ya tiene commits y el seed no se repite.
    with TestClient(create_app(settings=settings)) as client:
        commits = client.get("/api/commits").json()["commits"]
        assert [c["id"] for c in commits] == [seed_head]


def test_seed_on_start_does_not_touch_a_populated_database(conn: sqlite3.Connection) -> None:
    service = RecallService(conn)
    existing = service.seed()
    app = create_app(conn=conn, settings=_settings(RECALL_SEED_ON_START=True))
    with TestClient(app) as client:
        commits = client.get("/api/commits").json()["commits"]
    assert [c["id"] for c in commits] == [existing.id]
    assert [c["kind"] for c in commits] == ["seed"]


def test_port_env_wins_over_api_port() -> None:
    assert _settings().effective_port == 8000
    assert _settings(RECALL_API_PORT=9000).effective_port == 9000
    assert _settings(RECALL_API_PORT=9000, PORT=10000).effective_port == 10000


def test_cors_allows_authorization_header(conn: sqlite3.Connection) -> None:
    settings = _settings(RECALL_CORS_ORIGINS="https://recall.vercel.app")
    with TestClient(create_app(conn=conn, settings=settings)) as client:
        response = client.options(
            "/api/sleep/run",
            headers={
                "Origin": "https://recall.vercel.app",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "authorization",
            },
        )
    assert response.status_code == 200
    assert "authorization" in response.headers["access-control-allow-headers"].lower()
