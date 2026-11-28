"""Pipeline de ingesta (ARCHITECTURE.md §3): extracción → entidades → contradicciones →
política → cambios del commit `ingest`.

`ingest` cumple el contrato `IngestPipeline` de `service.py`: corre dentro de la
transacción de `remember` y devuelve los `FactChange` que irán en ESE commit. No hace
el commit: lo hace `RecallService`.
"""

import logging
import re
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass, field

from recall.domain import policy
from recall.domain.errors import LLMUnavailableError
from recall.domain.ids import new_id, utc_now_iso
from recall.domain.models import (
    Episode,
    Fact,
    FactSource,
    FactStatus,
    OpKind,
    Predicate,
    Source,
)
from recall.llm.errors import LLMOutputError
from recall.llm.gateway import LLMGateway
from recall.llm.schemas import ExtractedFact, ExtractionResult
from recall.pipeline.conflicts import (
    Candidate,
    Classification,
    classify,
    with_inherited,
)
from recall.pipeline.normalize import normalize_object
from recall.service import IngestOutcome
from recall.store import entities as entity_store
from recall.store import fact_sources as fact_source_store
from recall.store import facts as fact_store
from recall.store import predicates as predicate_store
from recall.store.entities import canonicalize
from recall.versioning import FactChange

logger = logging.getLogger("recall.pipeline")

EXTRACTION_PROMPT = "extract_facts"
EXTRACTION_FAILED = "extraction_failed"
PENDING_COMMIT = "cmt_pending"

_STATUS: dict[policy.DecisionOutcome, FactStatus] = {
    policy.DecisionOutcome.ACTIVE: FactStatus.ACTIVE,
    policy.DecisionOutcome.SUPERSEDE: FactStatus.ACTIVE,
    policy.DecisionOutcome.DISPUTED: FactStatus.DISPUTED,
    policy.DecisionOutcome.REJECTED: FactStatus.REJECTED,
}
_NON_WORD = re.compile(r"[^a-z0-9]+")


@dataclass
class _EpisodeState:
    """Estado local de un episodio: hechos ya decididos que aún no están en la BD."""

    changes: list[FactChange] = field(default_factory=list)
    pending: list[Candidate] = field(default_factory=list)
    closed: set[str] = field(default_factory=set)
    inherited: dict[tuple[str, str], tuple[Candidate, ...]] = field(default_factory=dict)

    def candidates(
        self, conn: sqlite3.Connection, subject_id: str, pred: str, item: ExtractedFact
    ) -> list[Candidate]:
        """Activos con mismo sujeto y predicado: los guardados y los de este episodio.

        De este episodio solo cuentan los que pueden chocar con `item`: mismo objeto
        (duplicado o negación opuesta) o distinta vigencia (una secuencia, "vivía en X y
        desde mayo en Y"). Dos valores distintos con la MISMA vigencia los afirma el mismo
        emisor a la vez ("me mudé a Bogotá, vivo en Chapinero"): se complementan y no se
        reemplazan entre sí.
        """
        stored = [
            Candidate(fact=f)
            for f in fact_store.list_active_by_subject_predicate(conn, subject_id, pred)
            if f.id not in self.closed
        ]
        local = [
            c
            for c in self.pending
            if c.fact.subject_id == subject_id
            and c.fact.predicate == pred
            and c.fact.status is FactStatus.ACTIVE
            and c.fact.id not in self.closed
            and not _simultaneous_value(c.fact, item)
        ]
        return [*stored, *local]

    def to_inherit(self, subject_canonical: str, pred: str) -> tuple[Candidate, ...]:
        """Conflictos que un hermano negado del episodio propaga a este hecho.

        `closed` queda fuera: un hecho ya reemplazado en este episodio no puede volver a
        supersederse, así que el hermano se decide sin él.
        """
        inherited = self.inherited.get((subject_canonical, pred), ())
        return tuple(c for c in inherited if c.fact.id not in self.closed)


def ingest(
    conn: sqlite3.Connection, episode: Episode, source: Source, llm: LLMGateway | None
) -> IngestOutcome:
    """Extrae los hechos del episodio y devuelve los cambios de su commit `ingest`."""
    extraction = _extract(conn, episode, source, llm)
    if extraction is None:
        return IngestOutcome(failure_reason=EXTRACTION_FAILED)
    if extraction.injection_suspected:
        logger.warning(
            "posible inyección en %s: %s", episode.id, (extraction.injection_evidence or "")[:200]
        )
    state = _EpisodeState()
    items = [_normalized(item) for item in extraction.facts]
    for item in _negated_first(items):
        _process_fact(conn, episode, source, llm, extraction.injection_suspected, item, state)
    return IngestOutcome(
        changes=tuple(state.changes), injection_suspected=extraction.injection_suspected
    )


def _extract(
    conn: sqlite3.Connection, episode: Episode, source: Source, llm: LLMGateway | None
) -> ExtractionResult | None:
    if llm is None:
        logger.warning("sin gateway LLM: el episodio %s se guarda sin hechos", episode.id)
        return None
    variables = {
        "origin": source.origin.value,
        "source_label": source.label,
        "occurred_at": episode.occurred_at or episode.received_at,
        "predicates_with_cardinality": _vocabulary(predicate_store.list_all(conn)),
        "known_entities": "\n".join(
            f"{e.name} ({e.type.value})" for e in entity_store.list_all(conn)
        ),
        "content": episode.content,
    }
    try:
        return llm.complete_json(EXTRACTION_PROMPT, variables, ExtractionResult).data
    except (LLMUnavailableError, LLMOutputError) as exc:
        logger.warning("extracción fallida para %s (%s): %s", episode.id, type(exc).__name__, exc)
        return None


def _vocabulary(predicates: Sequence[Predicate]) -> str:
    return "\n".join(f"{p.name} ({p.cardinality.value}): {p.description}" for p in predicates)


def _group_key(item: ExtractedFact) -> tuple[str, str] | None:
    """Clave de hermandad dentro del episodio: sujeto canónico y predicado normalizado."""
    pred_name = normalize_predicate(item.predicate)
    subject = entity_store.canonicalize(item.subject)
    if not pred_name or not subject or not item.object.strip():
        return None
    return subject, pred_name


def _negated_first(extracted: Sequence[ExtractedFact]) -> list[ExtractedFact]:
    """Los hechos negados se procesan antes que sus hermanos del episodio.

    La negación es la que puede superseder a `F`, y `F` solo puede supersederse UNA vez
    por episodio, así que debe llegar antes que el hermano (C07: "no es alérgico a la
    penicilina, es al ibuprofeno"). Solo reordena: no añade ni quita hechos.
    """
    tainted = {key for item in extracted if item.negated and (key := _group_key(item))}
    if not tainted:
        return list(extracted)
    hoisted = [item for item in extracted if item.negated and _group_key(item) in tainted]
    rest = [item for item in extracted if not item.negated or _group_key(item) not in tainted]
    return [*hoisted, *rest]


def _process_fact(
    conn: sqlite3.Connection,
    episode: Episode,
    source: Source,
    llm: LLMGateway | None,
    injection_suspected: bool,
    item: ExtractedFact,
    state: _EpisodeState,
) -> None:
    pred_name = normalize_predicate(item.predicate)
    if not pred_name or not item.subject.strip() or not item.object.strip():
        logger.warning("hecho extraído inválido en %s (se omite): %r", episode.id, item)
        return
    subject = entity_store.get_or_create(conn, item.subject, item.subject_type)
    object_entity_id = None
    if item.object_is_entity:
        object_entity_id = entity_store.get_or_create(
            conn, item.object, item.object_type or "thing"
        ).id
    predicate = predicate_store.ensure(conn, pred_name, item.cardinality)

    classification = Classification()
    if not injection_suspected:
        candidates = state.candidates(conn, subject.id, predicate.name, item)
        classification = classify(item, predicate, candidates, llm, source.origin.value)
        classification = with_inherited(
            classification, state.to_inherit(subject.canonical_name, predicate.name)
        )
    if classification.duplicate_of is not None:
        _record_duplicate(conn, episode, source, classification.duplicate_of)
        return
    if item.negated and classification.conflicts:
        state.inherited[(subject.canonical_name, predicate.name)] = classification.conflicts

    decision = policy.decide(
        item.confidence,
        source.trust,
        injection_suspected,
        [
            policy.ConflictCandidate(fact_id=c.fact.id, confidence=c.fact.confidence)
            for c in classification.conflicts
        ],
    )
    new_fact = _build_fact(episode, source, item, subject.id, predicate.name, object_entity_id)
    new_fact = new_fact.model_copy(
        update={
            "status": _STATUS[decision.outcome],
            "status_reason": decision.status_reason,
            "confidence": decision.confidence,
            "conflicts_with": (
                decision.target_fact_id
                if decision.outcome is policy.DecisionOutcome.DISPUTED
                else None
            ),
        }
    )
    state.changes.append(FactChange.create(new_fact))
    state.pending.append(Candidate(fact=new_fact, negated=item.negated, pending=True))

    if decision.outcome is policy.DecisionOutcome.SUPERSEDE and decision.target_fact_id:
        target_id = decision.target_fact_id
        target = next(c for c in classification.conflicts if c.fact.id == target_id)
        for closed in (target, *_simultaneous_siblings(target, classification.conflicts)):
            state.changes.append(_supersede(closed.fact, new_fact, episode))
            state.closed.add(closed.fact.id)


def _normalized(item: ExtractedFact) -> ExtractedFact:
    """El mismo hecho con el objeto normalizado (fechas en español → ISO)."""
    obj = normalize_object(item.object)
    return item if obj == item.object else item.model_copy(update={"object": obj})


def _simultaneous_value(existing: Fact, item: ExtractedFact) -> bool:
    """Otro valor del mismo episodio con la misma vigencia que `item`."""
    return (
        canonicalize(existing.object_value) != canonicalize(item.object)
        and existing.valid_from == item.valid_from
        and existing.valid_to == item.valid_to
    )


def _simultaneous_siblings(target: Candidate, conflicts: Sequence[Candidate]) -> list[Candidate]:
    """Valores guardados del mismo episodio que `target`, activos a la vez que él (p. ej.
    Bogotá y Chapinero). El hecho nuevo ya superó a `target`, el más fuerte de los
    conflictos según `policy.decide`, así que también supera a estos: se cierran juntos.
    """
    if target.pending:
        return []
    return [
        c
        for c in conflicts
        if c is not target
        and not c.pending
        and c.fact.episode_id == target.fact.episode_id
        and c.fact.valid_from == target.fact.valid_from
        and c.fact.valid_to == target.fact.valid_to
    ]


def _build_fact(
    episode: Episode,
    source: Source,
    item: ExtractedFact,
    subject_id: str,
    predicate: str,
    object_entity_id: str | None,
) -> Fact:
    valid_to = item.valid_to
    if valid_to and item.valid_from and valid_to < item.valid_from:
        logger.warning("valid_to < valid_from en %s; se descarta valid_to", episode.id)
        valid_to = None
    return Fact(
        id=new_id("fct"),
        subject_id=subject_id,
        predicate=predicate,
        object_value=item.object.strip(),
        object_entity_id=object_entity_id,
        statement=item.statement,
        evidence_quote=item.evidence_quote[:500],
        valid_from=item.valid_from,
        valid_to=valid_to,
        recorded_at=utc_now_iso(),
        source_id=source.id,
        episode_id=episode.id,
        llm_confidence=item.confidence,
        created_commit_id=PENDING_COMMIT,
        status=FactStatus.ACTIVE,
        confidence=policy.effective_confidence(item.confidence, source.trust),
    )


def _supersede(target: Fact, new_fact: Fact, episode: Episode) -> FactChange:
    end = new_fact.valid_from or episode.occurred_at or utc_now_iso()
    if target.valid_from and end < target.valid_from:
        end = target.valid_from  # CHECK valid_to >= valid_from
    return FactChange.update(
        target.id,
        OpKind.SUPERSEDE,
        {
            "status": FactStatus.SUPERSEDED.value,
            "valid_to": end,
            "superseded_by": new_fact.id,
        },
    )


def _record_duplicate(
    conn: sqlite3.Connection, episode: Episode, source: Source, duplicate_of: Candidate
) -> None:
    """Un duplicado no crea hecho nuevo; si el original ya está guardado y viene de otra
    fuente o episodio, se registra como corroboración en `fact_sources`."""
    original = duplicate_of.fact
    if duplicate_of.pending or original.episode_id == episode.id:
        return
    fact_source_store.add(
        conn,
        FactSource(
            fact_id=original.id,
            source_id=source.id,
            episode_id=episode.id,
            added_at=utc_now_iso(),
        ),
    )


def normalize_predicate(name: str) -> str:
    """Predicado en snake_case ASCII (el extractor a veces devuelve espacios o mayúsculas)."""
    canonical = entity_store.canonicalize(name)
    return _NON_WORD.sub("_", canonical).strip("_")
