"""Ajustes de la API leídos del entorno y de `.env` (raíz del repo y `backend/`)."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from recall.domain.policy import MCP_MAX_TRUST_DEFAULT
from recall.llm.config import BACKEND_DIR, REPO_ROOT


class ApiSettings(BaseSettings):
    """Configuración de la API REST."""

    model_config = SettingsConfigDict(
        env_file=(REPO_ROOT / ".env", BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        frozen=True,
    )

    db_path: str = Field(default="./data/recall.db", alias="RECALL_DB_PATH")
    api_host: str = Field(default="127.0.0.1", alias="RECALL_API_HOST")
    api_port: int = Field(default=8000, alias="RECALL_API_PORT")
    cors_origins: str = Field(
        default="http://localhost:5173,http://127.0.0.1:5173", alias="RECALL_CORS_ORIGINS"
    )
    mcp_max_trust: float = Field(
        default=MCP_MAX_TRUST_DEFAULT, ge=0.0, le=1.0, alias="RECALL_MCP_MAX_TRUST"
    )

    @field_validator("db_path", mode="after")
    @classmethod
    def _resolve_db_path(cls, value: str) -> str:
        """Rutas relativas: desde `backend/` (como en `.env.example`), no desde el cwd."""
        if value == ":memory:" or Path(value).is_absolute():
            return value
        return str((BACKEND_DIR / value).resolve())

    @property
    def cors_origin_list(self) -> list[str]:
        """Orígenes CORS permitidos (separados por comas)."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache(maxsize=1)
def get_api_settings() -> ApiSettings:
    """Ajustes cacheados del proceso."""
    return ApiSettings()
