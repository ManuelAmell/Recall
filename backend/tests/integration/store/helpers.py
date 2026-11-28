"""Constructores de filas mínimas para los tests del store."""

from __future__ import annotations

import hashlib
import sqlite3

from recall.domain.ids import new_id, utc_now_iso
from recall.domain.models import (
    Commit,
    CommitKind,
    Entity,
    Episode,
    Fact,
    FactStatus,
    Origin,
    Source,
)
from recall.store import commits, entities, episodes, facts, sources


def make_source(conn: sqlite3.Connection, uri: str | None = None) -> Source:
    return sources.get_or_create(conn, Origin.USER_SAID, uri, "Usuario (chat)", 0.9)


def make_episode(conn: sqlite3.Connection, source: Source, content: str) -> Episode:
    episode = Episode(
        id=new_id("epi"),
        source_id=source.id,
        content=content,
        content_hash=hashlib.sha256(content.encode()).hexdigest(),
        received_at=utc_now_iso(),
    )
    return episodes.insert(conn, episode)


def make_commit(
    conn: sqlite3.Connection, parent_id: str | None = None, episode_id: str | None = None
) -> Commit:
    commit = Commit(
        id=new_id("cmt"),
        parent_id=parent_id,
        kind=CommitKind.INGEST,
        message="test",
        author="agent:test",
        episode_id=episode_id,
        created_at=utc_now_iso(),
    )
    return commits.insert(conn, commit)


def make_fact(
    conn: sqlite3.Connection,
    statement: str = "El usuario vive en Medellín",
    object_value: str = "Medellín",
    predicate: str = "lives_in",
    subject_name: str = "usuario",
) -> tuple[Fact, Entity, Commit]:
    source = make_source(conn)
    episode = make_episode(conn, source, statement + new_id("x"))
    commit = make_commit(conn, episode_id=episode.id)
    subject = entities.get_or_create(conn, subject_name, "person")
    fact = Fact(
        id=new_id("fct"),
        subject_id=subject.id,
        predicate=predicate,
        object_value=object_value,
        statement=statement,
        evidence_quote=statement,
        recorded_at=utc_now_iso(),
        source_id=source.id,
        episode_id=episode.id,
        llm_confidence=0.95,
        created_commit_id=commit.id,
        status=FactStatus.ACTIVE,
        confidence=0.855,
    )
    return facts.insert(conn, fact), subject, commit
