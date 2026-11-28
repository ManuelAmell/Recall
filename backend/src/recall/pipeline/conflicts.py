"""Detección de conflictos de un hecho nuevo frente a los hechos activos del mismo
sujeto y predicado.

Primero la regla determinista (sin LLM); solo los casos ambiguos (predicado `auto` o
`many` con objeto distinto) se clasifican con `detect_contradiction`. Aquí solo se
CLASIFICA: quién gana lo decide `domain/policy.py`.

Negación: la tabla `facts` no tiene columna `negated`. Se usa el `negated` del hecho
extraído en el momento de decidir. Los hechos ya guardados se asumen afirmativos; los
creados antes en el mismo episodio conservan su `negated` en memoria (`Candidate`).
"""

import json
import logging
from collections.abc import Sequence
from dataclasses import dataclass

from recall.domain.errors import LLMUnavailableError
from recall.domain.models import Cardinality, Fact, Predicate
from recall.llm.errors import LLMOutputError
from recall.llm.gateway import LLMGateway
from recall.llm.schemas import ContradictionResult, ExtractedFact
from recall.store.entities import canonicalize
from recall.store.predicates import AUTO_DESCRIPTION

logger = logging.getLogger("recall.pipeline")

CONTRADICTION_PROMPT = "detect_contradiction"


@dataclass(frozen=True)
class Candidate:
    """Hecho activo con el que comparar el nuevo. `pending`: creado en este episodio."""

    fact: Fact
    negated: bool = False
    pending: bool = False


@dataclass(frozen=True)
class Classification:
    """Resultado: duplicado (no se crea hecho nuevo) o lista de hechos en conflicto."""

    duplicate_of: Candidate | None = None
    conflicts: tuple[Candidate, ...] = ()


@dataclass(frozen=True)
class _Partial:
    duplicate_of: Candidate | None
    conflicts: tuple[Candidate, ...]
    ambiguous: tuple[Candidate, ...]


def is_auto(predicate: Predicate) -> bool:
    """Predicado creado por el extractor (su cardinalidad es solo una propuesta)."""
    return predicate.description == AUTO_DESCRIPTION


def classify_deterministic(
    new: ExtractedFact, predicate: Predicate, candidates: Sequence[Candidate]
) -> _Partial:
    """Regla determinista: mismo objeto canónico → duplicado o (negación opuesta)
    conflicto; `one` con objeto distinto → conflicto; `many` → ambiguo.

    La cardinalidad `one` se comprueba ANTES que `is_auto`: un predicado creado por el
    extractor (p. ej. `client_of`) también admite un único valor vigente, así que un
    objeto distinto es conflicto sin depender del clasificador (M1). Cuando el predicado
    además es `auto`, el candidato se manda al LLM solo para que pueda confirmar un
    `duplicate` (dos formas de escribir el mismo objeto); su conflicto no se pierde ni
    aunque el LLM diga "compatible" o no responda.
    """
    new_object = canonicalize(new.object)
    conflicts: list[Candidate] = []
    ambiguous: list[Candidate] = []
    for cand in candidates:
        same_object = canonicalize(cand.fact.object_value) == new_object
        if same_object and cand.negated == new.negated:
            return _Partial(duplicate_of=cand, conflicts=(), ambiguous=())
        if same_object:
            conflicts.append(cand)
        elif new.negated or cand.negated:
            continue  # negar X no choca con afirmar Y
        elif predicate.cardinality is Cardinality.ONE:
            conflicts.append(cand)
            if is_auto(predicate):
                ambiguous.append(cand)
        else:
            ambiguous.append(cand)

    prior = [c for c in candidates if not c.pending and not c.negated]
    if new.is_correction and prior:
        # Una corrección ("en realidad", "me equivoqué") contradice el valor vigente del
        # mismo sujeto/predicado aunque el predicado sea `many` (p. ej. la web que dice que
        # la alergia "real" es otra). Se resuelve aquí, sin depender del LLM. Solo cuenta
        # lo que ya estaba guardado: los hechos de este mismo episodio (p. ej. su propia
        # negación) no son el valor que se corrige.
        extra = [c for c in prior if c not in conflicts]
        return _Partial(duplicate_of=None, conflicts=(*conflicts, *extra), ambiguous=())
    return _Partial(duplicate_of=None, conflicts=tuple(conflicts), ambiguous=tuple(ambiguous))


def with_inherited(
    classification: Classification, inherited: Sequence[Candidate]
) -> Classification:
    """Añade los conflictos heredados de un hermano del mismo episodio.

    Un duplicado no crea hecho nuevo, así que no hereda nada. Los candidatos ya
    presentes no se repiten.
    """
    if classification.duplicate_of is not None or not inherited:
        return classification
    known = [c.fact.id for c in classification.conflicts]
    extra = [c for c in inherited if c.fact.id not in known]
    if not extra:
        return classification
    return Classification(conflicts=(*classification.conflicts, *extra))


def classify(
    new: ExtractedFact,
    predicate: Predicate,
    candidates: Sequence[Candidate],
    llm: LLMGateway | None,
    source_origin: str,
) -> Classification:
    """Clasifica el hecho nuevo frente a los candidatos (determinista + LLM si hace falta).

    Los conflictos deterministas (`one` con objeto distinto, negación opuesta) se conservan
    siempre: el LLM solo puede añadir conflictos, confirmar un duplicado o marcar como
    compatible lo ambiguo de `many`. Si no responde, se falla cerrado para `one`.
    """
    partial = classify_deterministic(new, predicate, candidates)
    if partial.duplicate_of is not None:
        return Classification(duplicate_of=partial.duplicate_of)
    if not partial.ambiguous:
        return Classification(conflicts=partial.conflicts)
    llm_result = _ask_llm(new, partial.ambiguous, llm, source_origin)
    if llm_result is None:
        return Classification(conflicts=partial.conflicts)
    by_id = {c.fact.id: c for c in partial.ambiguous}
    conflicts = list(partial.conflicts)
    for comparison in llm_result.comparisons:
        cand = by_id.get(comparison.existing_fact_id)
        if cand is None:
            logger.warning(
                "detect_contradiction citó un hecho no enviado: %s", comparison.existing_fact_id
            )
            continue
        if comparison.relation == "duplicate":
            return Classification(duplicate_of=cand)
        if comparison.relation == "contradicts" and cand not in conflicts:
            conflicts.append(cand)
    return Classification(conflicts=tuple(conflicts))


def _ask_llm(
    new: ExtractedFact,
    ambiguous: Sequence[Candidate],
    llm: LLMGateway | None,
    source_origin: str,
) -> ContradictionResult | None:
    if llm is None:
        logger.warning(
            "sin gateway LLM: %d candidato(s) ambiguo(s) se tratan como compatibles",
            len(ambiguous),
        )
        return None
    variables = {
        "new_fact_json": json.dumps(_new_fact_payload(new, source_origin), ensure_ascii=False),
        "existing_facts_json": json.dumps(
            [_existing_payload(c) for c in ambiguous], ensure_ascii=False
        ),
    }
    try:
        return llm.complete_json(CONTRADICTION_PROMPT, variables, ContradictionResult).data
    except (LLMUnavailableError, LLMOutputError) as exc:
        logger.warning(
            "detect_contradiction falló (%s); los ambiguos de `one` cuentan como conflicto "
            "y los de `many` como compatibles: %s",
            type(exc).__name__,
            exc,
        )
        return None


def _new_fact_payload(new: ExtractedFact, source_origin: str) -> dict[str, object]:
    return {
        "subject": new.subject,
        "predicate": new.predicate,
        "object": new.object,
        "negated": new.negated,
        "statement": new.statement,
        "valid_from": new.valid_from,
        "is_correction": new.is_correction,
        "source_origin": source_origin,
    }


def _existing_payload(cand: Candidate) -> dict[str, object]:
    return {
        "id": cand.fact.id,
        "predicate": cand.fact.predicate,
        "object": cand.fact.object_value,
        "negated": cand.negated,
        "statement": cand.fact.statement,
        "valid_from": cand.fact.valid_from,
        "recorded_at": cand.fact.recorded_at,
    }
