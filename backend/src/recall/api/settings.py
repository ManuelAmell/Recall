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
    # Render/Railway inyectan PORT; tiene prioridad sobre RECALL_API_PORT.
    port: int | None = Field(default=None, alias="PORT")
    cors_origins: str = Field(
        default="http://localhost:5173,http://127.0.0.1:5173", alias="RECALL_CORS_ORIGINS"
    )
    mcp_max_trust: float = Field(
        default=MCP_MAX_TRUST_DEFAULT, ge=0.0, le=1.0, alias="RECALL_MCP_MAX_TRUST"
    )
    # Sin token la API queda abierta (uso local). Con token, las operaciones de humano
    # exigen `Authorization: Bearer <token>` (ver `api/security.py`).
    admin_token: str | None = Field(default=None, alias="RECALL_ADMIN_TOKEN")
    rate_limit_per_min: int = Field(default=0, ge=0, alias="RECALL_RATE_LIMIT_PER_MIN")
    trust_proxy: bool = Field(default=False, alias="RECALL_TRUST_PROXY")
    seed_on_start: bool = Field(default=False, alias="RECALL_SEED_ON_START")

    @field_validator("db_path", mode="after")
    @classmethod
    def _resolve_db_path(cls, value: str) -> str:
        """Rutas relativas: desde `backend/` (como en `.env.example`), no desde el cwd."""
        if value == ":memory:" or Path(value).is_absolute():
            return value
        return str((BACKEND_DIR / value).resolve())

    @field_validator("admin_token", mode="before")
    @classmethod
    def _empty_token_is_none(cls, value: object) -> object:
        """Un token vacío en `.env` equivale a no tenerlo (API abierta en local)."""
        if isinstance(value, str):
            return value.strip() or None
        return value

    @property
    def cors_origin_list(self) -> list[str]:
        """Orígenes CORS permitidos (separados por comas)."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def effective_port(self) -> int:
        """Puerto de escucha: `PORT` de la plataforma si existe, si no `RECALL_API_PORT`."""
        return self.port if self.port is not None else self.api_port


@lru_cache(maxsize=1)
def get_api_settings() -> ApiSettings:
    """Ajustes cacheados del proceso."""
    return ApiSettings()
