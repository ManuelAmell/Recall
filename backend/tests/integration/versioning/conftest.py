"""Fixtures de versionado: BD en memoria migrada y datos mínimos (fuente, episodio, entidad)."""

import sqlite3
from collections.abc import Callable, Iterator

import pytest

from recall.domain.ids import new_id, utc_now_iso
from recall.domain.models import Episode, Fact, FactStatus, Origin
from recall.store import db as store_db
from recall.store import entities, episodes, sources

FactFactory = Callable[..., Fact]


@pytest.fixture
def db() -> Iterator[sqlite3.Connection]:
    conn = store_db.connect(":memory:")
    store_db.migrate(conn)
    yield conn
    conn.close()


@pytest.fixture
def make_fact(db: sqlite3.Connection) -> FactFactory:
    """Construye (sin insertar) un hecho `usuario lives_in <objeto>`."""
    source = sources.get_or_create(db, Origin.USER_SAID, None, "Usuario (chat)", 0.9)
    episode = episodes.insert(
        db,
        Episode(
            id=new_id("epi"),
            source_id=source.id,
            content="Vivo en Medellín",
            content_hash=new_id("hash"),
            received_at=utc_now_iso(),
        ),
    )
    user = entities.get_or_create(db, "usuario", "person")

    def _make(object_value: str, **overrides: object) -> Fact:
        data: dict[str, object] = {
            "id": new_id("fct"),
            "subject_id": user.id,
            "predicate": "lives_in",
            "object_value": object_value,
            "statement": f"El usuario vive en {object_value}",
            "evidence_quote": f"vivo en {object_value}",
            "recorded_at": utc_now_iso(),
            "source_id": source.id,
            "episode_id": episode.id,
            "llm_confidence": 0.95,
            "created_commit_id": "pendiente",
            "status": FactStatus.ACTIVE,
            "confidence": 0.855,
        }
        data.update(overrides)
        return Fact.model_validate(data)

    return _make
