"""Fixtures del ciclo de sueño: hechos versionados con fuente, confianza y fecha a medida."""

import hashlib
import sqlite3
from collections.abc import Callable
from typing import Any

import pytest

from recall.domain.ids import new_id, utc_now_iso
from recall.domain.models import CommitKind, Episode, Fact, FactSource, FactStatus, Origin
from recall.store import entities, episodes, fact_sources, sources
from recall.versioning import FactChange
from recall.versioning import commit as create_commit

NOW = "2026-11-28T12:00:00.000000Z"

FactFactory = Callable[..., Fact]


def add_source(conn: sqlite3.Connection, origin: Origin, uri: str, trust: float) -> tuple[str, str]:
    """Crea una fuente y un episodio suyo. Devuelve (source_id, episode_id)."""
    source = sources.get_or_create(conn, origin, uri, uri, trust)
    content = f"{uri} {new_id('x')}"
    episode = episodes.insert(
        conn,
        Episode(
            id=new_id("epi"),
            source_id=source.id,
            content=content,
            content_hash=hashlib.sha256(content.encode()).hexdigest(),
            received_at=utc_now_iso(),
        ),
    )
    return source.id, episode.id


def corroborate(conn: sqlite3.Connection, fact_id: str, origin: Origin, uri: str, trust: float):
    """Añade una corroboración en `fact_sources` desde una fuente nueva."""
    source_id, episode_id = add_source(conn, origin, uri, trust)
    fact_sources.add(
        conn,
        FactSource(
            fact_id=fact_id, source_id=source_id, episode_id=episode_id, added_at=utc_now_iso()
        ),
    )


@pytest.fixture
def make_fact(db: sqlite3.Connection) -> FactFactory:
    """Inserta (con un commit `ingest`) un hecho del sujeto `usuario`."""
    user = entities.get_or_create(db, "usuario", "person")

    def _make(
        predicate: str,
        object_value: str,
        *,
        confidence: float = 0.855,
        status: FactStatus = FactStatus.ACTIVE,
        origin: Origin = Origin.USER_SAID,
        uri: str | None = None,
        trust: float = 0.9,
        recorded_at: str = NOW,
        **overrides: Any,
    ) -> Fact:
        source_id, episode_id = add_source(db, origin, uri or f"src-{new_id('u')}", trust)
        data: dict[str, Any] = {
            "id": new_id("fct"),
            "subject_id": user.id,
            "predicate": predicate,
            "object_value": object_value,
            "statement": f"usuario {predicate} {object_value}",
            "evidence_quote": object_value,
            "recorded_at": recorded_at,
            "source_id": source_id,
            "episode_id": episode_id,
            "llm_confidence": 0.95,
            "created_commit_id": "pendiente",
            "status": status,
            "confidence": confidence,
        }
        data.update(overrides)
        fact = Fact.model_validate(data)
        create_commit(
            db,
            kind=CommitKind.INGEST,
            message="test",
            author="agent:test",
            changes=[FactChange.create(fact)],
            episode_id=episode_id,
        )
        return fact

    return _make
