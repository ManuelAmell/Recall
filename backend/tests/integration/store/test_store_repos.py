"""Repositorios: fuentes, episodios, entidades, predicados, hechos y resúmenes."""

from __future__ import annotations

import sqlite3

import pytest

from recall.domain.errors import NotFoundError
from recall.domain.ids import new_id, utc_now_iso
from recall.domain.models import Cardinality, Episode, FactSource, FactStatus, Origin
from recall.store import (
    entities,
    episodes,
    fact_sources,
    facts,
    predicates,
    query_log,
    sources,
    summaries,
)

from .helpers import make_episode, make_fact, make_source


def test_canonicalize() -> None:
    assert entities.canonicalize("  Medellín ") == "medellin"
    assert entities.canonicalize("Ana   María\tPÉREZ") == "ana maria perez"


def test_entity_get_or_create_dedupes_by_canonical(db: sqlite3.Connection) -> None:
    first = entities.get_or_create(db, "Medellín", "place")
    second = entities.get_or_create(db, "  medellin ", "place")
    assert first.id == second.id
    assert first.id.startswith("ent_")
    assert entities.find_by_canonical(db, "MEDELLÍN") == first
    assert entities.get(db, first.id) == first
    assert [e.id for e in entities.list_all(db)] == [first.id]


def test_source_get_or_create_and_trust(db: sqlite3.Connection) -> None:
    source = sources.get_or_create(db, Origin.WEB, "https://x.example", "x", 0.4)
    again = sources.get_or_create(db, "web", "https://x.example", "otra", 0.9)
    assert again.id == source.id and again.trust == 0.4
    no_uri = sources.get_or_create(db, Origin.USER_SAID, None, "Usuario", 0.9)
    assert sources.get_or_create(db, Origin.USER_SAID, None, "Usuario", 0.9).id == no_uri.id
    assert sources.update_trust(db, source.id, 0.1).trust == 0.1
    with pytest.raises(ValueError):
        sources.update_trust(db, source.id, 1.5)
    with pytest.raises(NotFoundError):
        sources.update_trust(db, "src_missing", 0.5)


def test_episode_content_hash_is_unique(db: sqlite3.Connection) -> None:
    source = make_source(db)
    episode = make_episode(db, source, "Vivo en Medellín")
    assert episodes.get(db, episode.id) == episode
    assert episodes.get_by_hash(db, episode.content_hash) == episode
    duplicate = Episode(
        id=new_id("epi"),
        source_id=source.id,
        content="Vivo en Medellín",
        content_hash=episode.content_hash,
        received_at=utc_now_iso(),
    )
    with pytest.raises(sqlite3.IntegrityError):
        episodes.insert(db, duplicate)


def test_predicates_ensure(db: sqlite3.Connection) -> None:
    assert len(predicates.list_all(db)) == 10
    auto = predicates.ensure(db, "plays_sport", Cardinality.MANY)
    assert auto.description == "auto" and auto.cardinality == Cardinality.MANY
    kept = predicates.ensure(db, "lives_in", "many")
    assert kept.cardinality == Cardinality.ONE
    assert predicates.get(db, "missing") is None


def test_fact_insert_get_and_fts_without_accents(db: sqlite3.Connection) -> None:
    fact, subject, _ = make_fact(db)
    assert facts.get(db, fact.id) == fact
    found = facts.search_fts(db, "medellin")
    assert [f.id for f in found] == [fact.id]
    assert facts.search_fts(db, 'MEDELLÍN" OR *') == found
    assert facts.search_fts(db, "medellin", statuses=[FactStatus.REJECTED]) == []
    assert facts.search_fts(db, "  ¿? ") == []
    active = facts.list_active_by_subject_predicate(db, subject.id, "lives_in")
    assert [f.id for f in active] == [fact.id]


def test_update_lifecycle_rejects_content_fields(db: sqlite3.Connection) -> None:
    fact, _, _ = make_fact(db)
    with pytest.raises(ValueError):
        facts.update_lifecycle(db, fact.id, {"statement": "otra cosa"})
    with pytest.raises(ValueError):
        facts.update_lifecycle(db, fact.id, {"status": "superseded", "object_value": "x"})
    assert facts.get(db, fact.id) == fact


def test_update_lifecycle_changes_status(db: sqlite3.Connection) -> None:
    fact, subject, _ = make_fact(db)
    updated = facts.update_lifecycle(
        db, fact.id, {"status": FactStatus.SUPERSEDED, "valid_to": "2026-06-02"}
    )
    assert updated.status == FactStatus.SUPERSEDED and updated.valid_to == "2026-06-02"
    assert facts.list_active_by_subject_predicate(db, subject.id, "lives_in") == []
    assert [f.id for f in facts.list_by_status(db, ["superseded"])] == [fact.id]
    with pytest.raises(NotFoundError):
        facts.update_lifecycle(db, "fct_missing", {"status": "rejected"})


def test_touch_updates_telemetry(db: sqlite3.Connection) -> None:
    fact, _, _ = make_fact(db)
    assert facts.touch(db, [fact.id]) == 1
    touched = facts.get(db, fact.id)
    assert touched is not None
    assert touched.access_count == 1 and touched.last_accessed_at is not None
    assert facts.touch(db, []) == 0


def test_fact_sources_corroboration(db: sqlite3.Connection) -> None:
    fact, _, _ = make_fact(db)
    link = FactSource(
        fact_id=fact.id, source_id=fact.source_id, episode_id=fact.episode_id, added_at="t"
    )
    assert fact_sources.add(db, link) is True
    assert fact_sources.add(db, link) is False
    assert fact_sources.list_for_fact(db, fact.id) == [link]


def test_summaries_and_fts(db: sqlite3.Connection) -> None:
    fact, subject, commit = make_fact(db)
    summary = summaries.insert(db, subject.id, "Vive en Bogotá desde junio", [fact.id], commit.id)
    assert summary["fact_ids"] == [fact.id] and summary["stale"] is False
    assert [s["id"] for s in summaries.search_fts(db, "bogota")] == [summary["id"]]
    assert summaries.mark_stale(db, subject.id) == 1
    assert summaries.latest_for_entity(db, subject.id) is None
    assert summaries.latest_for_entity(db, subject.id, include_stale=True) is not None


def test_query_log(db: sqlite3.Connection) -> None:
    log_id = query_log.insert(
        db,
        question="¿Dónde vivo?",
        retrieval_ms=5,
        total_ms=100,
        input_tokens=200,
        output_tokens=30,
        fact_ids=["fct_1"],
    )
    assert log_id == 1
    recent = query_log.list_recent(db)
    assert recent[0]["fact_ids"] == ["fct_1"]
    assert query_log.stats(db)["queries"] == 1


def test_search_fts_filters_by_subject(db: sqlite3.Connection) -> None:
    mine, user, _ = make_fact(db)
    other, ana, _ = make_fact(db, "Ana vive en Medellín", subject_name="Ana")
    both = {f.id for f in facts.search_fts(db, "medellin")}
    assert both == {mine.id, other.id}
    assert [f.id for f in facts.search_fts(db, "medellin", subject_id=ana.id)] == [other.id]
    ranked = facts.search_fts_ranked(db, "medellin", ["active"], 10, subject_id=user.id)
    assert [f.id for f, _ in ranked] == [mine.id]
    assert facts.search_fts(db, "medellin", subject_id="ent_missing") == []
