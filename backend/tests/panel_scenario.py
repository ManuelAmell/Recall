"""Escenario de docs/02 §4 construido con `versioning.commit` (sin LLM ni red)."""

import hashlib
import sqlite3
from dataclasses import dataclass

from recall.domain.ids import new_id, utc_now_iso
from recall.domain.models import CommitKind, Entity, Episode, Fact, FactStatus, OpKind, Source
from recall.store import entities, episodes, sources
from recall.versioning import FactChange, commit


@dataclass(frozen=True)
class Scenario:
    user: Entity
    medellin: Entity
    bogota: Entity
    chat: Source
    web: Source
    a1: Fact
    a2: Fact
    b1: Fact
    b2: Fact
    c1_commit: str  # A1 (Medellín) + B1 (penicilina)
    c2_commit: str  # A2 (Bogotá) supersede A1
    c3_commit: str  # B2 (ibuprofeno, web) en disputa con B1


def _episode(conn: sqlite3.Connection, source: Source, content: str) -> Episode:
    return episodes.insert(
        conn,
        Episode(
            id=new_id("epi"),
            source_id=source.id,
            content=content,
            content_hash=hashlib.sha256(content.encode()).hexdigest(),
            received_at=utc_now_iso(),
        ),
    )


def make_fact(
    subject: Entity, predicate: str, obj: str, source: Source, episode: Episode, **extra: object
) -> Fact:
    data: dict[str, object] = {
        "id": new_id("fct"),
        "subject_id": subject.id,
        "predicate": predicate,
        "object_value": obj,
        "statement": f"El usuario {predicate} {obj}",
        "evidence_quote": obj,
        "recorded_at": utc_now_iso(),
        "source_id": source.id,
        "episode_id": episode.id,
        "llm_confidence": 0.95,
        "created_commit_id": "pendiente",
        "status": FactStatus.ACTIVE,
        "confidence": 0.855,
    }
    data.update(extra)
    return Fact.model_validate(data)


def build(conn: sqlite3.Connection) -> Scenario:
    chat = sources.get_or_create(conn, "user_said", None, "Chat con usuario", 0.9)
    web = sources.get_or_create(conn, "web", "https://salud-tips.example", "salud-tips", 0.4)
    user = entities.get_or_create(conn, "usuario", "person")
    medellin = entities.get_or_create(conn, "Medellín", "place")
    bogota = entities.get_or_create(conn, "Bogotá", "place")

    e1 = _episode(conn, chat, "Vivo en Medellín y soy alérgico a la penicilina")
    a1 = make_fact(
        user,
        "lives_in",
        "Medellín",
        chat,
        e1,
        object_entity_id=medellin.id,
        valid_from="2026-01-10",
    )
    b1 = make_fact(user, "allergic_to", "penicilina", chat, e1, valid_from="2026-02-03")
    c1 = commit(
        conn,
        kind=CommitKind.INGEST,
        message="ingest 1",
        author="human:panel",
        changes=[FactChange.create(a1), FactChange.create(b1)],
        episode_id=e1.id,
    )

    e2 = _episode(conn, chat, "Ya me mudé a Bogotá, desde el 2 de junio")
    a2 = make_fact(
        user, "lives_in", "Bogotá", chat, e2, object_entity_id=bogota.id, valid_from="2026-06-02"
    )
    c2 = commit(
        conn,
        kind=CommitKind.INGEST,
        message="ingest 2",
        author="human:panel",
        changes=[
            FactChange.create(a2),
            FactChange.update(
                a1.id,
                OpKind.SUPERSEDE,
                {"status": "superseded", "valid_to": "2026-06-02", "superseded_by": a2.id},
            ),
        ],
        episode_id=e2.id,
    )

    e3 = _episode(conn, web, "El usuario es alérgico al ibuprofeno, no a la penicilina")
    b2 = make_fact(
        user,
        "allergic_to",
        "ibuprofeno",
        web,
        e3,
        llm_confidence=0.9,
        confidence=0.36,
        status=FactStatus.DISPUTED,
        status_reason="conflicts_with_trusted",
        conflicts_with=b1.id,
    )
    c3 = commit(
        conn,
        kind=CommitKind.INGEST,
        message="ingest 3",
        author="agent:mcp",
        changes=[FactChange.create(b2)],
        episode_id=e3.id,
    )
    return Scenario(user, medellin, bogota, chat, web, a1, a2, b1, b2, c1.id, c2.id, c3.id)
