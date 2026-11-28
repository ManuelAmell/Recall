"""Política de confianza anti-envenenamiento (ARCHITECTURE.md §5).

Funciones puras, sin I/O. El LLM solo clasifica; aquí se decide.
"""

from collections.abc import Mapping, Sequence
from enum import StrEnum
from math import prod
from types import MappingProxyType

from pydantic import BaseModel, ConfigDict, Field

from recall.domain.errors import ValidationError
from recall.domain.models import Origin

ORIGIN_TRUST: Mapping[Origin, float] = MappingProxyType(
    {
        Origin.SYSTEM: 1.0,
        Origin.USER_SAID: 0.9,
        Origin.AGENT_INFERENCE: 0.7,
        Origin.DOCUMENT: 0.6,
        Origin.TOOL_OUTPUT: 0.5,
        Origin.WEB: 0.4,
        Origin.UNKNOWN: 0.2,
    }
)
"""Confianza base por origen."""

MCP_MAX_TRUST_DEFAULT = 0.9
"""Tope de confianza para todo lo que entra por MCP (`RECALL_MCP_MAX_TRUST`)."""

ACTIVE_MIN = 0.35
"""Confianza efectiva mínima para que un hecho sin conflicto quede activo."""

SUPERSEDE_MIN = 0.60
"""Confianza efectiva mínima para reemplazar a un hecho activo en conflicto."""

SUPERSEDE_MARGIN = 0.10
"""Margen: el nuevo puede reemplazar a F si `eff ≥ F.confidence − SUPERSEDE_MARGIN`."""

PROMOTE_MIN_TRUST = 0.5
"""Trust mínimo de una fuente para contar como corroboración (regla 4)."""

PROMOTE_MIN_SOURCES = 2
"""Número mínimo de fuentes distintas de confianza que deben corroborar (regla 4)."""

REASON_INJECTION = "injection_suspected"
REASON_LOW_CONFIDENCE = "low_confidence"
REASON_CONFLICT = "conflicts_with_trusted"

_EPSILON = 1e-9
"""Tolerancia para que los umbrales exactos no fallen por redondeo de coma flotante."""


class DecisionOutcome(StrEnum):
    """Resultado de aplicar la política a un hecho nuevo."""

    ACTIVE = "active"
    SUPERSEDE = "supersede"
    DISPUTED = "disputed"
    REJECTED = "rejected"


class ConflictCandidate(BaseModel):
    """Hecho activo con el que choca el nuevo hecho."""

    model_config = ConfigDict(frozen=True)

    fact_id: str
    confidence: float = Field(ge=0.0, le=1.0)


class Decision(BaseModel):
    """Decisión de la política para un hecho nuevo."""

    model_config = ConfigDict(frozen=True)

    outcome: DecisionOutcome
    target_fact_id: str | None = None
    status_reason: str | None = None
    confidence: float = Field(ge=0.0, le=1.0)


def _check_unit(name: str, value: float) -> None:
    if not 0.0 <= value <= 1.0:
        raise ValidationError(f"{name} debe estar entre 0 y 1", {"field": name, "value": value})


def _gte(value: float, threshold: float) -> bool:
    return value + _EPSILON >= threshold


def effective_trust(
    origin: Origin, via_mcp: bool, mcp_max_trust: float = MCP_MAX_TRUST_DEFAULT
) -> float:
    """Trust del origen, capado a `mcp_max_trust` si el hecho llega por MCP."""
    _check_unit("mcp_max_trust", mcp_max_trust)
    try:
        base = ORIGIN_TRUST[Origin(origin)]
    except ValueError as exc:
        raise ValidationError("origen desconocido", {"origin": str(origin)}) from exc
    return min(base, mcp_max_trust) if via_mcp else base


def effective_confidence(llm_confidence: float, trust: float) -> float:
    """Confianza efectiva: `llm_confidence × trust`."""
    _check_unit("llm_confidence", llm_confidence)
    _check_unit("trust", trust)
    return llm_confidence * trust


def decide(
    llm_confidence: float,
    trust: float,
    injection_suspected: bool,
    conflicts: Sequence[ConflictCandidate],
) -> Decision:
    """Aplica las reglas 1–3 de §5, en orden, y devuelve la decisión."""
    eff = effective_confidence(llm_confidence, trust)

    if injection_suspected:
        return Decision(
            outcome=DecisionOutcome.REJECTED, status_reason=REASON_INJECTION, confidence=eff
        )

    if not conflicts:
        if _gte(eff, ACTIVE_MIN):
            return Decision(outcome=DecisionOutcome.ACTIVE, confidence=eff)
        return Decision(
            outcome=DecisionOutcome.DISPUTED, status_reason=REASON_LOW_CONFIDENCE, confidence=eff
        )

    strongest = max(conflicts, key=lambda c: c.confidence)
    if _gte(eff, SUPERSEDE_MIN) and _gte(eff, strongest.confidence - SUPERSEDE_MARGIN):
        return Decision(
            outcome=DecisionOutcome.SUPERSEDE, target_fact_id=strongest.fact_id, confidence=eff
        )
    return Decision(
        outcome=DecisionOutcome.DISPUTED,
        target_fact_id=strongest.fact_id,
        status_reason=REASON_CONFLICT,
        confidence=eff,
    )


def combined_confidence(confidences: Sequence[float]) -> float:
    """Confianza combinada de evidencias independientes: `1 − Π(1 − c)`."""
    for c in confidences:
        _check_unit("confidence", c)
    return 1.0 - prod(1.0 - c for c in confidences)


def should_promote(
    disputed_conf: float, corroborating_trusts: Sequence[float], current_conf: float
) -> bool:
    """Regla 4: ¿se promueve un hecho en disputa a activo?

    `corroborating_trusts` tiene un trust por fuente distinta que corrobora. Solo cuentan
    las de trust ≥ 0.5; hacen falta al menos 2 y que la confianza combinada (incluida la
    del hecho en disputa) supere estrictamente a `current_conf`.
    """
    _check_unit("disputed_conf", disputed_conf)
    _check_unit("current_conf", current_conf)
    trusted = [t for t in corroborating_trusts if _gte(t, PROMOTE_MIN_TRUST)]
    if len(trusted) < PROMOTE_MIN_SOURCES:
        return False
    return combined_confidence([disputed_conf, *trusted]) > current_conf
