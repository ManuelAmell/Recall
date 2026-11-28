"""Excepciones propias del dominio. Los errores esperados usan estas clases."""

from typing import Any


class RecallError(Exception):
    """Error base de Recall, con un `code` estable y `details` serializables."""

    code: str = "recall_error"

    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details: dict[str, Any] = dict(details or {})

    def to_dict(self) -> dict[str, Any]:
        """Representación para respuestas de API/MCP."""
        return {"code": self.code, "message": self.message, "details": self.details}


class NotFoundError(RecallError):
    """El recurso pedido no existe."""

    code = "not_found"


class ValidationError(RecallError):
    """Entrada inválida para una operación del dominio."""

    code = "validation_error"


class RevertConflictError(RecallError):
    """No se puede revertir un commit porque commits posteriores tocan los mismos hechos."""

    code = "revert_conflict"

    def __init__(
        self,
        message: str,
        blocking_commits: list[str],
        details: dict[str, Any] | None = None,
    ) -> None:
        self.blocking_commits: list[str] = list(blocking_commits)
        merged = {**(details or {}), "blocking_commits": self.blocking_commits}
        super().__init__(message, merged)


class LLMUnavailableError(RecallError):
    """El LLM no está disponible (sin red, sin clave o sin fixture de replay)."""

    code = "llm_unavailable"
