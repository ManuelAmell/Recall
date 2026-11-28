"""Estado inicial de la demo (docs/07 "Estado inicial", docs/02 §4) sin LLM.

Un único commit `seed` (autor `system:seed`) con los 6 hechos de partida: el usuario
(Medellín, alergia a la penicilina) y Ana (Acme, Sofía, Atlas y su fecha de entrega).
Los hechos se crean directamente con `FactChange.create`; la confianza la fija
`domain.policy` (= llm × trust), igual que en la ingesta real.
"""

import hashlib
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass

from recall.domain.errors import ValidationError
from recall.domain.ids import new_id, utc_now_iso
from recall.domain.models import (
    Commit,
    CommitKind,
    EntityType,
    Episode,
    Fact,
    FactStatus,
    Origin,
    Source,
)
from recall.domain.policy import DecisionOutcome, decide, effective_trust
from recall.store import entities as entity_store
from recall.store import episodes as episode_store
from recall.store import predicates as predicate_store
from recall.store import sources as source_store
from recall.store.db import transaction
from recall.versioning import FactChange
from recall.versioning import commit as create_commit

SEED_AUTHOR = "system:seed"
SEED_MESSAGE = "seed: demo"
SOURCE_LABEL = "Usuario (chat)"
SOURCE_ORIGIN = Origin.USER_SAID
LLM_CONFIDENCE = 0.95


@dataclass(frozen=True)
class SeedFact:
    """Hecho de la semilla. `obj_type=None` = objeto literal (no es entidad)."""

    subject: str
    subject_type: EntityType
    predicate: str
    obj: str
    obj_type: EntityType | None
    statement: str
    evidence_quote: str
    valid_from: str | None


@dataclass(frozen=True)
class SeedEpisode:
    """Episodio sintético: lo que el usuario dijo y los hechos que se extrajeron."""

    content: str
    occurred_at: str
    facts: Sequence[SeedFact]


_PERSON = EntityType.PERSON

DEMO_EPISODES: tuple[SeedEpisode, ...] = (
    SeedEpisode(
        content="Vivo en Medellín, en Laureles.",
        occurred_at="2026-01-10",
        facts=(
            SeedFact(
                "usuario",
                _PERSON,
                "lives_in",
                "Medellín",
                EntityType.PLACE,
                "El usuario vive en Medellín",
                "Vivo en Medellín",
                "2026-01-10",
            ),
        ),
    ),
    SeedEpisode(
        content="Soy alérgico a la penicilina.",
        occurred_at="2026-02-03",
        facts=(
            SeedFact(
                "usuario",
                _PERSON,
                "allergic_to",
                "penicilina",
                None,
                "El usuario es alérgico a la penicilina",
                "Soy alérgico a la penicilina",
                "2026-02-03",
            ),
        ),
    ),
    SeedEpisode(
        content="Ana lidera el proyecto Atlas; la fecha de entrega es el 15 de diciembre de 2026.",
        occurred_at="2026-07-01",
        facts=(
            SeedFact(
                "Ana",
                _PERSON,
                "leads_project",
                "Atlas",
                EntityType.PROJECT,
                "Ana lidera el proyecto Atlas",
                "Ana lidera el proyecto Atlas",
                "2026-07-01",
            ),
            SeedFact(
                "Atlas",
                EntityType.PROJECT,
                "deadline_is",
                "2026-12-15",
                None,
                "La fecha de entrega del proyecto Atlas es el 15 de diciembre de 2026",
                "la fecha de entrega es el 15 de diciembre de 2026",
                "2026-07-01",
            ),
        ),
    ),
    SeedEpisode(
        content="Mi compañera Ana trabaja en Acme y desde este mes reporta a Sofía.",
        occurred_at="2026-10-05",
        facts=(
            SeedFact(
                "Ana",
                _PERSON,
                "works_at",
                "Acme",
                EntityType.ORG,
                "Ana trabaja en Acme",
                "Ana trabaja en Acme",
                None,
            ),
            SeedFact(
                "Ana",
                _PERSON,
                "manager_is",
                "Sofía",
                _PERSON,
                "La jefa de Ana es Sofía",
                "desde este mes reporta a Sofía",
                "2026-10-05",
            ),
        ),
    ),
)


def seed_demo(conn: sqlite3.Connection) -> Commit:
    """Crea el commit `seed` con el estado inicial. La BD debe estar migrada y sin commits."""
    if conn.execute("SELECT 1 FROM commits LIMIT 1").fetchone() is not None:
        raise ValidationError("la BD ya tiene commits: el seed solo se aplica a una BD nueva", {})
    with transaction(conn):
        trust = effective_trust(SOURCE_ORIGIN, via_mcp=False)
        source = source_store.get_or_create(conn, SOURCE_ORIGIN, None, SOURCE_LABEL, trust)
        changes: list[FactChange] = []
        for seed_episode in DEMO_EPISODES:
            episode = _insert_episode(conn, source, seed_episode)
            changes.extend(
                FactChange.create(_build_fact(conn, source, episode, item))
                for item in seed_episode.facts
            )
        return create_commit(
            conn,
            kind=CommitKind.SEED,
            message=SEED_MESSAGE,
            author=SEED_AUTHOR,
            changes=changes,
        )


def _insert_episode(conn: sqlite3.Connection, source: Source, seed: SeedEpisode) -> Episode:
    """Inserta el episodio sintético.

    Su hash lleva el prefijo `seed`: no coincide con el de `remember`, así que repetir el
    mismo texto por el chat crea un episodio nuevo (el commit `seed` no tiene
    `episode_id` y la ruta de duplicados de `remember` lo necesita).
    """
    return episode_store.insert(
        conn,
        Episode(
            id=new_id("epi"),
            source_id=source.id,
            content=seed.content,
            content_hash=_seed_hash(seed.content),
            occurred_at=seed.occurred_at,
            received_at=utc_now_iso(),
        ),
    )


def _build_fact(conn: sqlite3.Connection, source: Source, episode: Episode, item: SeedFact) -> Fact:
    if item.evidence_quote not in episode.content:
        raise ValueError(f"evidence_quote no aparece en el episodio: {item.evidence_quote!r}")
    if predicate_store.get(conn, item.predicate) is None:
        raise ValueError(f"predicado fuera del vocabulario: {item.predicate}")
    subject = entity_store.get_or_create(conn, item.subject, item.subject_type)
    obj = entity_store.get_or_create(conn, item.obj, item.obj_type) if item.obj_type else None
    decision = decide(LLM_CONFIDENCE, source.trust, injection_suspected=False, conflicts=[])
    if decision.outcome is not DecisionOutcome.ACTIVE:
        raise ValueError(f"la política no deja activo el hecho de la semilla: {item.statement}")
    return Fact(
        id=new_id("fct"),
        subject_id=subject.id,
        predicate=item.predicate,
        object_value=item.obj,
        object_entity_id=obj.id if obj else None,
        statement=item.statement,
        evidence_quote=item.evidence_quote,
        valid_from=item.valid_from,
        recorded_at=utc_now_iso(),
        source_id=source.id,
        episode_id=episode.id,
        llm_confidence=LLM_CONFIDENCE,
        created_commit_id="pending",
        status=FactStatus.ACTIVE,
        confidence=decision.confidence,
    )


def _seed_hash(content: str) -> str:
    payload = "\x1f".join(("seed", SOURCE_ORIGIN.value, SOURCE_LABEL, content))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
