"""Gateway LLM de Recall (live / record / replay / ollama) y esquemas de salida."""

from recall.llm.config import LLMMode, Settings, get_settings
from recall.llm.errors import LLMOutputError, LLMUnavailableError, ReplayMissError
from recall.llm.gateway import LLMGateway, LLMResult

__all__ = [
    "LLMGateway",
    "LLMMode",
    "LLMOutputError",
    "LLMResult",
    "LLMUnavailableError",
    "ReplayMissError",
    "Settings",
    "get_settings",
]
