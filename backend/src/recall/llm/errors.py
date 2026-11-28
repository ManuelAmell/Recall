"""Errores propios del gateway LLM (extienden los de `recall.domain.errors`)."""

from recall.domain.errors import LLMUnavailableError, RecallError

__all__ = ["LLMOutputError", "LLMUnavailableError", "ReplayMissError"]


class LLMOutputError(RecallError):
    """El LLM respondió, pero su salida no es JSON válido para el esquema (tras reintentar)."""

    code = "llm_invalid_output"


class ReplayMissError(LLMUnavailableError):
    """Modo replay sin respuesta grabada para la clave pedida."""

    code = "llm_replay_miss"
