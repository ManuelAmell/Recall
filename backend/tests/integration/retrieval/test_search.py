"""Tests de `retrieval.search`: filtros de estado, tiempo del mundo y del sistema."""

import sqlite3

import pytest

from recall.domain.errors import ValidationError
from recall.retrieval.search import in_valid_window, mentioned_entities, retrieve, search_facts
from recall.store import facts as fact_store

from .conftest import Scenario


def _ids(facts: list) -> list[str]:
    return [f.id for f in facts]


def test_present_returns_bogota_not_medellin(db: sqlite3.Connection, scenario: Scenario) -> None:
    result = retrieve(db, "¿Dónde vive el usuario?")
    assert scenario.bogota in _ids(result.facts)
    assert scenario.medellin not in _ids(result.facts)
    assert result.retrieval_ms >= 0


def test_valid_at_past_returns_medellin_not_bogota(
    db: sqlite3.Connection, scenario: Scenario
) -> None:
    result = retrieve(db, "¿Dónde vivía el usuario en marzo?", valid_at="2026-03-15")
    ids = _ids(result.facts)
    assert scenario.medellin in ids
    assert scenario.bogota not in ids


def test_valid_at_after_move_returns_bogota(db: sqlite3.Connection, scenario: Scenario) -> None:
    result = retrieve(db, "¿Dónde vive el usuario?", valid_at="2026-07-01T10:00:00Z")
    assert scenario.bogota in _ids(result.facts)
    assert scenario.medellin not in _ids(result.facts)


def test_disputed_goes_apart_not_in_facts(db: sqlite3.Connection, scenario: Scenario) -> None:
    result = retrieve(db, "¿A qué medicamento es alérgico el usuario?")
    assert scenario.allergy in _ids(result.facts)
    assert scenario.not_allergic not in _ids(result.facts)
    assert _ids(result.disputed) == [scenario.not_allergic]
    assert result.scores[scenario.allergy] > 0


def test_never_rejected_nor_archived(db: sqlite3.Connection, scenario: Scenario) -> None:
    result = retrieve(db, "Marte jazz usuario vive", max_facts=50)
    every = _ids(result.facts) + _ids(result.disputed)
    assert scenario.rejected not in every
    assert scenario.archived not in every


def test_as_of_commit_rebuilds_old_state(db: sqlite3.Connection, scenario: Scenario) -> None:
    result = retrieve(db, "¿Dónde vive el usuario?", as_of_commit=scenario.c1)
    ids = _ids(result.facts)
    assert ids == [scenario.medellin]
    assert result.facts[0].status == "active"


def test_fts_escapes_user_quotes_and_operators(db: sqlite3.Connection, scenario: Scenario) -> None:
    question = 'el "usuario" vive OR NOT NEAR( en "Bogotá* ) AND'
    result = retrieve(db, question)
    assert scenario.bogota in _ids(result.facts)
    found = search_facts(db, '"Bogotá" OR "')
    assert _ids(found) == [scenario.bogota]


def test_question_without_matches_is_empty(db: sqlite3.Connection, scenario: Scenario) -> None:
    result = retrieve(db, "¿Color favorito?")
    assert result.facts == [] and result.disputed == []


def test_max_facts_out_of_range(db: sqlite3.Connection) -> None:
    with pytest.raises(ValidationError):
        retrieve(db, "hola", max_facts=0)
    with pytest.raises(ValidationError):
        retrieve(db, "hola", max_facts=51)


def test_mentioned_entities_ignores_accents_and_case(
    db: sqlite3.Connection, scenario: Scenario
) -> None:
    names = [e.canonical_name for e in mentioned_entities(db, "¿Qué sabes del USUARIO?")]
    assert names == ["usuario"]
    assert mentioned_entities(db, "¿?") == []
    assert mentioned_entities(db, "usuarios") == []


def test_entity_only_match_without_fts_terms(db: sqlite3.Connection, scenario: Scenario) -> None:
    fact_store.touch(db, [scenario.bogota])
    result = retrieve(db, "usuario", max_facts=1)
    assert len(result.facts) == 1


def test_in_valid_window_mixes_dates_and_datetimes(
    db: sqlite3.Connection, scenario: Scenario
) -> None:
    med = fact_store.get(db, scenario.medellin)
    assert med is not None
    assert in_valid_window(med, "2026-01-10")
    assert in_valid_window(med, "2026-06-01T23:59:59+00:00")
    assert not in_valid_window(med, "2026-06-02T00:00:00Z")
    assert not in_valid_window(med, "2026-01-09")


def test_search_facts_defaults_to_active(db: sqlite3.Connection, scenario: Scenario) -> None:
    found = _ids(search_facts(db, "penicilina"))
    assert found == [scenario.allergy]
    both = _ids(search_facts(db, "penicilina", status=["active", "disputed"]))
    assert set(both) == {scenario.allergy, scenario.not_allergic}


def test_search_facts_entity_filter(db: sqlite3.Connection, scenario: Scenario) -> None:
    assert search_facts(db, "penicilina", entity="nadie") == []
    by_entity = _ids(search_facts(db, "", entity="Usuario"))
    assert set(by_entity) == {scenario.bogota, scenario.allergy}
    with_query = _ids(search_facts(db, "Bogotá", entity="usuario"))
    assert with_query == [scenario.bogota]


def test_search_facts_without_terms_lists_by_status(
    db: sqlite3.Connection, scenario: Scenario
) -> None:
    found = _ids(search_facts(db, "  ", status=["rejected"]))
    assert found == [scenario.rejected]


def test_search_facts_rejects_bad_input(db: sqlite3.Connection) -> None:
    with pytest.raises(ValidationError):
        search_facts(db, "x", status=["borrado"])
    with pytest.raises(ValidationError):
        search_facts(db, "x", limit=0)
