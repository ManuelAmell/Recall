"""Paso 2 del sueño: olvido gradual (determinista, sin LLM)."""

import math
from datetime import UTC, datetime

FORGET_THRESHOLD = 0.15
"""Se archiva si `decay_score × confidence` queda por debajo."""

DECAY_EPSILON = 0.01
"""Cambios de `decay_score` menores que esto no generan op (evita commits ruidosos)."""


def decay_score(days: float, half_life_days: float) -> float:
    """`exp(−ln2 / vida_media · días)`; días negativos cuentan como 0."""
    if half_life_days <= 0:
        raise ValueError("la vida media debe ser positiva")
    return math.exp(-math.log(2) / half_life_days * max(days, 0.0))


def parse_utc(value: str) -> datetime:
    """ISO 8601 (fecha o fecha-hora, con o sin zona) → datetime con zona UTC."""
    moment = datetime.fromisoformat(value)
    if moment.tzinfo is None:
        return moment.replace(tzinfo=UTC)
    return moment.astimezone(UTC)


def days_between(earlier: str, now: datetime) -> float:
    """Días (con decimales) desde `earlier` hasta `now`."""
    return (now - parse_utc(earlier)).total_seconds() / 86_400


def should_forget(score: float, confidence: float, protected: bool) -> bool:
    """¿Se archiva? Nunca el hecho vigente de un predicado `one` (`protected`)."""
    return not protected and score * confidence < FORGET_THRESHOLD
