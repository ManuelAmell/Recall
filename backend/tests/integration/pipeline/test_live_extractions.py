"""Salidas reales de Gemini (`gemini-3.5-flash-lite`) que rompían el benchmark en vivo.

Los fixtures `C02-gemini.json` y `C10-gemini.json` son la extracción observada el
2026-11-28 con el runner en modo `record` (sin la clave). Los de `C02.json`/`C10.json`
son la salida ideal escrita a mano.
"""

import sqlite3

from recall.domain.models import FactStatus
from recall.store import commits as commit_store

from .fakes import FakeGateway
from .test_benchmark_cases import facts_by, only, run_case
from .test_ingest_behaviour import extraction, fact, service_with


def test_c02_city_and_neighbourhood_of_same_episode_stay_active(db: sqlite3.Connection) -> None:
    """ "Ya me mudé a Bogotá, desde hoy vivo en Chapinero": Gemini da dos `lives_in` con
    la misma vigencia. Los dice el mismo emisor a la vez: se complementan, no se
    reemplazan (antes Chapinero supersedía a Bogotá y la pregunta de C01 fallaba)."""
    run_case(db, "C02-gemini")
    facts = facts_by(db, "lives_in")
    medellin, bogota = only(facts, "Medellín"), only(facts, "Bogotá")
    chapinero = only(facts, "Chapinero")

    assert medellin.status is FactStatus.SUPERSEDED
    assert medellin.valid_to == "2026-06-02"
    assert bogota.status is FactStatus.ACTIVE
    assert bogota.valid_to is None
    assert chapinero.status is FactStatus.ACTIVE


def test_later_move_closes_both_values_of_the_previous_episode(db: sqlite3.Connection) -> None:
    """Si Bogotá y Chapinero quedaron activos a la vez, la siguiente mudanza cierra los dos
    (si no, Chapinero seguiría vigente junto a la ciudad nueva)."""
    gateway = FakeGateway(
        extractions={
            "a": extraction(
                fact("Bogotá", valid_from="2026-06-02"), fact("Chapinero", valid_from="2026-06-02")
            ),
            "b": extraction(fact("Cali", valid_from="2026-09-01")),
        }
    )
    service = service_with(db, gateway)
    service.remember("a", "user_said")
    result = service.remember("b", "user_said")
    facts = facts_by(db, "lives_in")
    cali = only(facts, "Cali")

    for old in (only(facts, "Bogotá"), only(facts, "Chapinero")):
        assert old.status is FactStatus.SUPERSEDED
        assert old.superseded_by == cali.id
        assert old.valid_to == "2026-09-01"
    assert cali.status is FactStatus.ACTIVE
    ops = commit_store.ops_for_commit(db, result.commit_id)
    assert [op.op.value for op in ops] == ["create", "supersede", "supersede"]


def test_c10_spanish_dates_are_normalized_to_month_day(db: sqlite3.Connection) -> None:
    """Gemini escribe el objeto como "21 de mayo"; el vocabulario pide `05-21`. Sin
    normalizar, "21 de mayo" y "05-21" no se reconocerían como el mismo valor."""
    run_case(db, "C10-gemini")
    facts = facts_by(db, "birthday_is")
    old, new = only(facts, "05-21"), only(facts, "05-12")
    assert old.status is FactStatus.SUPERSEDED
    assert old.superseded_by == new.id
    assert new.status is FactStatus.ACTIVE
    assert new.statement == "El cumpleaños del usuario es el 12 de mayo."


def test_spanish_date_object_matches_existing_iso_value(db: sqlite3.Connection) -> None:
    gateway = FakeGateway(
        extractions={
            "a": extraction(fact("2026-12-15", "deadline_is", subject="Atlas")),
            "b": extraction(fact("15 de diciembre de 2026", "deadline_is", subject="Atlas")),
        }
    )
    service = service_with(db, gateway)
    service.remember("a", "user_said")
    second = service.remember("b", "document", source_label="acta")
    (stored,) = facts_by(db, "deadline_is")
    assert stored.object_value == "2026-12-15"
    assert stored.status is FactStatus.ACTIVE
    assert second.facts == []
