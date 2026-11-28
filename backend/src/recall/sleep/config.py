"""Ajustes del ciclo de sueño leídos del entorno y de `.env` (raíz del repo y `backend/`)."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from recall.llm.config import BACKEND_DIR, REPO_ROOT


class SleepSettings(BaseSettings):
    """Configuración del ciclo de sueño (ARCHITECTURE.md §8)."""

    model_config = SettingsConfigDict(
        env_file=(REPO_ROOT / ".env", BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        frozen=True,
    )

    decay_half_life_days: float = Field(default=30.0, gt=0.0, alias="RECALL_DECAY_HALF_LIFE_DAYS")
    sleep_interval_seconds: int = Field(default=0, ge=0, alias="RECALL_SLEEP_INTERVAL_SECONDS")
    """Cada cuántos segundos corre el ciclo periódico; 0 o ausente → no se lanza."""


@lru_cache(maxsize=1)
def get_sleep_settings() -> SleepSettings:
    """Ajustes cacheados del proceso."""
    return SleepSettings()
