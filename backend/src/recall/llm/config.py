"""Configuración del gateway LLM. Único lugar donde aparecen los nombres de modelo."""

from enum import StrEnum
from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT: Path = Path(__file__).resolve().parents[4]
BACKEND_DIR: Path = REPO_ROOT / "backend"
DEFAULT_REPLAY_DIR: Path = REPO_ROOT / "demo" / "fixtures" / "llm-cache"

DEFAULT_MODEL_MAIN = "claude-sonnet-5-5"
DEFAULT_MODEL_FAST = "claude-haiku-5-5"
# Gemini: flash-lite porque en el plan gratuito gemini-3.8-flash solo admite 20 peticiones
# al día (no da para grabar el guion) y los Pro tienen cuota 0. Con plan de pago, sube
# RECALL_GEMINI_MODEL_MAIN a gemini-3.8-flash.
DEFAULT_GEMINI_MODEL_MAIN = "gemini-3.5-flash-lite"
DEFAULT_GEMINI_MODEL_FAST = "gemini-3.5-flash-lite"


class LLMProvider(StrEnum):
    """Proveedor de las llamadas live y record."""

    ANTHROPIC = "anthropic"
    GEMINI = "gemini"


class LLMMode(StrEnum):
    """Modos de funcionamiento del gateway."""

    LIVE = "live"
    RECORD = "record"
    REPLAY = "replay"
    OLLAMA = "ollama"


class Settings(BaseSettings):
    """Ajustes del LLM leídos del entorno y de `.env` (raíz del repo y `backend/`)."""

    model_config = SettingsConfigDict(
        env_file=(REPO_ROOT / ".env", BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        frozen=True,
    )

    anthropic_api_key: SecretStr | None = Field(default=None, alias="ANTHROPIC_API_KEY")
    gemini_api_key: SecretStr | None = Field(default=None, alias="GEMINI_API_KEY")
    llm_provider: LLMProvider = Field(default=LLMProvider.ANTHROPIC, alias="RECALL_LLM_PROVIDER")
    llm_mode: LLMMode = Field(default=LLMMode.LIVE, alias="RECALL_LLM_MODE")
    # RECALL_MODEL_* solo aplican a Anthropic; Gemini tiene los suyos para que una `.env`
    # con nombres `claude-*` no se envíe a Google al cambiar de proveedor.
    model_main: str = Field(default=DEFAULT_MODEL_MAIN, alias="RECALL_MODEL_MAIN")
    model_fast: str = Field(default=DEFAULT_MODEL_FAST, alias="RECALL_MODEL_FAST")
    gemini_model_main: str = Field(
        default=DEFAULT_GEMINI_MODEL_MAIN, alias="RECALL_GEMINI_MODEL_MAIN"
    )
    gemini_model_fast: str = Field(
        default=DEFAULT_GEMINI_MODEL_FAST, alias="RECALL_GEMINI_MODEL_FAST"
    )
    # Gemini 3 razona en "high" por defecto (decenas de segundos); "low" basta para
    # clasificar y extraer. Vacío = no se envía thinkingConfig.
    gemini_thinking_level: str | None = Field(default="low", alias="RECALL_GEMINI_THINKING_LEVEL")
    replay_dir: Path = Field(default=DEFAULT_REPLAY_DIR, alias="RECALL_REPLAY_DIR")
    llm_effort: str = Field(default="medium", alias="RECALL_LLM_EFFORT")
    max_tokens: int = Field(default=8000, alias="RECALL_LLM_MAX_TOKENS")
    ollama_url: str = Field(default="http://localhost:11434", alias="RECALL_OLLAMA_URL")
    ollama_model: str = Field(default="llama3.1:8b", alias="RECALL_OLLAMA_MODEL")

    @field_validator("anthropic_api_key", "gemini_api_key", "gemini_thinking_level", mode="before")
    @classmethod
    def _empty_key_is_none(cls, value: object) -> object:
        """Un valor vacío en `.env` equivale a no tenerlo."""
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("replay_dir", mode="after")
    @classmethod
    def _resolve_replay_dir(cls, value: Path) -> Path:
        """Rutas relativas: desde `backend/` (como en `.env.example`), no desde el cwd."""
        if value.is_absolute():
            return value
        return (BACKEND_DIR / value).resolve()


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Devuelve los ajustes cacheados del proceso."""
    return Settings()
