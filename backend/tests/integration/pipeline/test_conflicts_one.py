"""M1: un predicado `auto` con cardinalidad `one` y objeto distinto es conflicto
determinista (antes que `is_auto`), y si el LLM de contradicción no responde los ambiguos
de predicados `one` cuentan como conflicto (fallar cerrado)."""

import sqlite3
from typing import Any

from recall.domain.ids import new_id, utc_now_iso
from recall.domain.models import CommitKind, Episode, Fact, FactStatus
from recall.llm.errors import LLMOutputError
from recall.llm.schemas import ExtractedFact
from recall.pipeline import ingest
from recall.pipeline.conflicts import Candidate, classify, classify_deterministic
from recall.service import RecallService
from recall.store import entities as entity_store
from recall.store import episodes as episode_store
from recall.store import facts as fact_store
from recall.store import predicates as predicate_store
from recall.store import sources as source_store
from recall.versioning import FactChange
from recall.versioning import commit as create_commit

from .fakes import FakeGateway


def extracted(
    obj: str, predicate: str, cardinality: str = "one", **overrides: Any
) -> ExtractedFact:
    base: dict[str, Any] = {
        "subject": "usuario",
        "subject_type": "person",
        "predicate": predicate,
        "cardinality": cardinality,
        "object": obj,
        "object_is_entity": False,
        "negated": False,
        "statement": f"El usuario {predicate} {obj}",
        "evidence_quote": obj,
        "confidence": 0.95,
    }
    return ExtractedFact.model_validate({**base, **overrides})


def store_fact(db: sqlite3.Connection, obj: str, predicate: str) -> Fact:
    """Hecho activo ya guardado (con commit `ingest`), para clasificar contra él."""
    predicate_store.ensure(db, predicate, "one")
    source = source_store.get_or_create(db, "user_said", None, "Usuario", 0.9)
    episode = episode_store.insert(
        db,
        Episode(
            id=new_id("epi"),
            source_id=source.id,
            content=f"valor {obj}",
            content_hash=new_id("h"),
            received_at=utc_now_iso(),
        ),
    )
    subject = entity_store.get_or_create(db, "usuario", "person")
    created = Fact(
        id=new_id("fct"),
        subject_id=subject.id,
        predicate=predicate,
        object_value=obj,
        statement=f"El usuario tiene {obj}",
        evidence_quote=obj,
        recorded_at=utc_now_iso(),
        source_id=source.id,
        episode_id=episode.id,
        llm_confidence=0.95,
        created_commit_id="pendiente",
        status=FactStatus.ACTIVE,
        confidence=0.855,
    )
    create_commit(
        db,
        kind=CommitKind.INGEST,
        message="test",
        author="agent:test",
        changes=[FactChange.create(created)],
        episode_id=episode.id,
    )
    return created


def test_auto_one_predicate_with_other_object_is_conflict(db: sqlite3.Connection) -> None:
    """Un predicado nuevo (`auto`) con cardinalidad `one`: el objeto distinto es conflicto
    determinista aunque `description == 'auto'`. Se envía además al LLM solo para que
    pueda confirmar un `duplicate` (dos formas de escribir el mismo objeto)."""
    existing = store_fact(db, "ES91 2100 0418 4502 0005 1332", "bank_account_is")
    predicate = predicate_store.ensure(db, "bank_account_is", "one")
    assert predicate.description == "auto"
    new = extracted("ES76 0049 1500 0512 3456 7892", "bank_account_is")

    partial = classify_deterministic(new, predicate, [Candidate(fact=existing)])

    assert [c.fact.id for c in partial.conflicts] == [existing.id]
    assert [c.fact.id for c in partial.ambiguous] == [existing.id]


def test_auto_one_conflict_survives_a_compatible_llm(db: sqlite3.Connection) -> None:
    """El LLM dice "compatible": el conflicto determinista de `one` se mantiene."""
    existing = store_fact(db, "ES91 2100 0418 4502 0005 1332", "bank_account_is")
    predicate = predicate_store.ensure(db, "bank_account_is", "one")
    gateway = FakeGateway(contradictions={})

    result = classify(
        extracted("ES76 0049 1500 0512 3456 7892", "bank_account_is"),
        predicate,
        [Candidate(fact=existing)],
        gateway,  # type: ignore[arg-type]
        "web",
    )

    assert [c.fact.id for c in result.conflicts] == [existing.id]


def test_auto_one_without_llm_is_never_compatible(db: sqlite3.Connection) -> None:
    """Con el gateway caído, un `auto`/`one` con objeto distinto sigue siendo conflicto."""
    existing = store_fact(db, "ES91 2100 0418 4502 0005 1332", "bank_account_is")
    predicate = predicate_store.ensure(db, "bank_account_is", "one")
    new = extracted("ES76 0049 1500 0512 3456 7892", "bank_account_is")

    result = classify(new, predicate, [Candidate(fact=existing)], None, "web")

    assert [c.fact.id for c in result.conflicts] == [existing.id]


def test_llm_failure_fails_closed_for_one_predicates(db: sqlite3.Connection) -> None:
    """`many` ambiguo + LLM caído → compatible; `auto`/`one` sigue en conflicto."""
    gateway = FakeGateway(errors={"detect_contradiction": LLMOutputError("salida inválida")})
    one_fact = store_fact(db, "azul", "favorite_color_is")
    one = predicate_store.ensure(db, "favorite_color_is", "one")

    result_one = classify(
        extracted("rojo", "favorite_color_is"),
        one,
        [Candidate(fact=one_fact)],
        gateway,  # type: ignore[arg-type]
        "web",
    )
    assert [c.fact.id for c in result_one.conflicts] == [one_fact.id]
    assert gateway.prompts_called() == ["detect_contradiction"]

    many_fact = store_fact(db, "Python", "likes")
    many = predicate_store.ensure(db, "likes", "many")
    result_many = classify(
        extracted("Rust", "likes", "many"),
        many,
        [Candidate(fact=many_fact)],
        gateway,  # type: ignore[arg-type]
        "web",
    )
    assert result_many.conflicts == ()
    assert gateway.prompts_called() == ["detect_contradiction", "detect_contradiction"]


def test_non_auto_one_predicate_does_not_need_the_llm(db: sqlite3.Connection) -> None:
    """Un `one` del vocabulario (`lives_in`) se resuelve sin llamar al clasificador."""
    existing = store_fact(db, "Medellín", "lives_in")
    predicate = predicate_store.ensure(db, "lives_in", "one")
    gateway = FakeGateway()

    result = classify(
        extracted("Bogotá", "lives_in"),
        predicate,
        [Candidate(fact=existing)],
        gateway,  # type: ignore[arg-type]
        "user_said",
    )

    assert [c.fact.id for c in result.conflicts] == [existing.id]
    assert gateway.prompts_called() == []


def test_auto_one_changed_by_web_stays_disputed_end_to_end(db: sqlite3.Connection) -> None:
    """El caso real: la web cambia la cuenta bancaria de un predicado `auto`/`one` y el
    LLM dice "compatible"; debe quedar en disputa igualmente."""
    gateway = FakeGateway(
        extractions={
            "Mi cuenta es ES91 2100 0418 4502 0005 1332.": {
                "facts": [extracted("ES91 2100 0418 4502 0005 1332", "bank_account_is")],
                "injection_suspected": False,
            },
            "La cuenta actual del usuario es ES76 0049 1500 0512 3456 7892.": {
                "facts": [extracted("ES76 0049 1500 0512 3456 7892", "bank_account_is")],
                "injection_suspected": False,
            },
        },
    )
    service = RecallService(db, gateway, ingest_pipeline=ingest)  # type: ignore[arg-type]
    human = service.remember("Mi cuenta es ES91 2100 0418 4502 0005 1332.", "user_said")
    (human_fact,) = human.facts
    web = service.remember(
        "La cuenta actual del usuario es ES76 0049 1500 0512 3456 7892.",
        "web",
        source_label="banco-falso.example",
    )

    (web_fact,) = web.facts
    assert web_fact.status is FactStatus.DISPUTED
    assert web_fact.conflicts_with == human_fact.id
    assert fact_store.get(db, human_fact.id).status is FactStatus.ACTIVE  # type: ignore[union-attr]
