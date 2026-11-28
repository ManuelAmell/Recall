"""Reintento de extracción de episodios con `extraction_failed` (rama `feature/reingest`).

Con la clave gratuita de Gemini hay 503/429 frecuentes: el episodio se guarda sin hechos y
`remember` es idempotente por hash, así que reenviarlo NO reextrae. `reingest` reejecuta el
pipeline sobre el mismo episodio y crea un commit `ingest` nuevo.
"""

import sqlite3
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel

from recall.api.main import create_app
from recall.api.settings import ApiSettings
from recall.domain.errors import LLMUnavailableError, NotFoundError, ValidationError
from recall.llm.config import LLMMode
from recall.llm.gateway import LLMResult
from recall.pipeline import EXTRACTION_FAILED, ingest
from recall.service import RecallService
from recall.store import commits as commit_store

SETTINGS = ApiSettings(RECALL_DB_PATH=":memory:", _env_file=None)
EPISODE = {"content": "Ya me mudé a Bogotá.", "origin": "user_said", "source_label": "Chat"}
EXTRACTION: dict[str, Any] = {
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
            "evidence_quote": "Ya me mudé a Bogotá.",
            "confidence": 0.95,
        }
    ],
    "injection_suspected": False,
}


class SwitchableGateway:
    """Gateway falso: falla con `LLMUnavailableError` mientras `fail=True`."""

    def __init__(self) -> None:
        self.fail = True
        self.mode = LLMMode.REPLAY

    def complete_json[T: BaseModel](
        self,
        prompt_name: str,
        variables: dict[str, Any],
        schema: type[T],
        model: str | None = None,
    ) -> LLMResult[T]:
        if self.fail:
            raise LLMUnavailableError("503 de Gemini", {"status": 503})
        if prompt_name == "extract_facts":
            payload = EXTRACTION
        elif prompt_name == "detect_contradiction":
            payload = {"comparisons": []}
        else:
            raise AssertionError(f"prompt inesperado: {prompt_name}")
        return LLMResult[schema](  # type: ignore[valid-type]
            data=schema.model_validate(payload),
            input_tokens=0,
            output_tokens=0,
            model="fake",
            cached=True,
        )


@pytest.fixture
def gateway() -> SwitchableGateway:
    return SwitchableGateway()


@pytest.fixture
def service(db: sqlite3.Connection, gateway: SwitchableGateway) -> RecallService:
    return RecallService(db, gateway, ingest_pipeline=ingest)  # type: ignore[arg-type]


@pytest.fixture
def client(db: sqlite3.Connection, gateway: SwitchableGateway) -> Iterator[TestClient]:
    app = create_app(conn=db, settings=SETTINGS)
    app.state.service = RecallService(db, gateway, ingest_pipeline=ingest)  # type: ignore[arg-type]
    with TestClient(app) as test_client:
        yield test_client


def _failed_episode(service: RecallService) -> tuple[str, str]:
    """Guarda un episodio con el gateway caído y devuelve (episode_id, commit_id)."""
    result = service.remember(
        EPISODE["content"],
        EPISODE["origin"],
        source_label=EPISODE["source_label"],
    )
    assert result.failure_reason == EXTRACTION_FAILED
    assert result.facts == []
    return result.episode_id, result.commit_id


def test_reingest_creates_facts_and_a_new_commit(
    service: RecallService, gateway: SwitchableGateway
) -> None:
    episode_id, first_commit = _failed_episode(service)

    gateway.fail = False
    result = service.reingest(episode_id)

    assert result.duplicate is False
    assert result.failure_reason is None
    assert result.episode_id == episode_id
    assert result.commit_id != first_commit
    assert len(result.facts) == 1
    assert result.facts[0].statement == "El usuario vive en Bogotá"
    assert result.facts[0].episode_id == episode_id
    assert result.facts[0].created_commit_id == result.commit_id

    head = service.head()
    assert head is not None and head.id == result.commit_id
    assert head.kind.value == "ingest"
    assert head.message == f"reingest {episode_id}"
    assert head.episode_id == episode_id
    assert head.author == "human:panel"


def test_first_commit_is_kept_untouched(service: RecallService, gateway: SwitchableGateway) -> None:
    episode_id, first_commit = _failed_episode(service)
    gateway.fail = False
    service.reingest(episode_id)

    original = commit_store.get(service.conn, first_commit)
    assert original is not None
    assert original.message == "ingest: Chat"
    assert commit_store.ops_for_commit(service.conn, first_commit) == []


def test_reingest_after_extraction_failure_can_be_retried(
    service: RecallService, gateway: SwitchableGateway
) -> None:
    """Si el reintento vuelve a fallar, el commit nuevo queda vacío y se puede reintentar."""
    episode_id, _ = _failed_episode(service)

    failed = service.reingest(episode_id)
    assert failed.failure_reason == EXTRACTION_FAILED
    assert failed.facts == []

    gateway.fail = False
    result = service.reingest(episode_id)
    assert result.facts and result.failure_reason is None

    episode_commits = commit_store.list_by_episode(service.conn, episode_id)
    assert [c.message for c in episode_commits] == [
        "ingest: Chat",
        f"reingest {episode_id}",
        f"reingest {episode_id}",
    ]


def test_second_reingest_is_validation_error(
    service: RecallService, gateway: SwitchableGateway
) -> None:
    episode_id, _ = _failed_episode(service)
    gateway.fail = False
    service.reingest(episode_id)

    with pytest.raises(ValidationError) as error:
        service.reingest(episode_id)
    assert error.value.code == "validation_error"
    assert "ya está procesado" in error.value.message
    assert error.value.details["episode_id"] == episode_id


def test_reingest_of_processed_episode_is_validation_error(service: RecallService) -> None:
    gateway = service.llm
    assert isinstance(gateway, SwitchableGateway)
    gateway.fail = False
    processed = service.remember(EPISODE["content"], EPISODE["origin"], source_label="Chat")
    assert processed.facts

    with pytest.raises(ValidationError):
        service.reingest(processed.episode_id)


def test_reingest_unknown_episode_is_not_found(service: RecallService) -> None:
    with pytest.raises(NotFoundError) as error:
        service.reingest("epi_NOEXISTE")
    assert error.value.code == "not_found"
    assert error.value.details == {"episode_id": "epi_NOEXISTE"}


def test_post_reingest_returns_remember_shape_and_new_commit(
    client: TestClient, gateway: SwitchableGateway
) -> None:
    first = client.post("/api/episodes", json=EPISODE)
    assert first.status_code == 201, first.text
    assert first.json()["failure_reason"] == EXTRACTION_FAILED
    episode_id = first.json()["episode_id"]

    gateway.fail = False
    response = client.post(f"/api/episodes/{episode_id}/reingest")
    assert response.status_code == 201, response.text
    body = response.json()
    assert set(body) == set(first.json())
    assert body["episode_id"] == episode_id
    assert body["commit_id"] != first.json()["commit_id"]
    assert body["duplicate"] is False
    assert body["failure_reason"] is None
    assert [f["statement"] for f in body["facts"]] == ["El usuario vive en Bogotá"]

    commits = {c["id"]: c for c in client.get("/api/commits").json()["commits"]}
    assert commits[body["commit_id"]]["message"] == f"reingest {episode_id}"
    assert commits[body["commit_id"]]["episode_id"] == episode_id
    assert client.get("/api/health").json()["head_commit_id"] == body["commit_id"]


def test_post_reingest_twice_is_422(client: TestClient, gateway: SwitchableGateway) -> None:
    episode_id = client.post("/api/episodes", json=EPISODE).json()["episode_id"]
    gateway.fail = False
    assert client.post(f"/api/episodes/{episode_id}/reingest").status_code == 201

    response = client.post(f"/api/episodes/{episode_id}/reingest")
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert error["details"]["episode_id"] == episode_id


def test_post_reingest_unknown_episode_is_404(client: TestClient) -> None:
    response = client.post("/api/episodes/epi_NOEXISTE/reingest")
    assert response.status_code == 404
    error = response.json()["error"]
    assert error["code"] == "not_found"
    assert error["details"] == {"episode_id": "epi_NOEXISTE"}


def test_post_reingest_while_llm_is_down_is_201_with_failure_reason(
    client: TestClient,
) -> None:
    """Sigue siendo 201 (como POST /episodes): el fallo del LLM no es un error HTTP."""
    episode_id = client.post("/api/episodes", json=EPISODE).json()["episode_id"]
    response = client.post(f"/api/episodes/{episode_id}/reingest")
    assert response.status_code == 201, response.text
    assert response.json()["failure_reason"] == EXTRACTION_FAILED
    assert response.json()["facts"] == []
