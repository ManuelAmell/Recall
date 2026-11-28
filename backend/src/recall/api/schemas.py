"""Modelos Pydantic de request/response de la API REST (fieles a docs/03-api-mcp.md)."""

from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from recall.domain.models import CommitKind, FactStatus, OpKind, Origin

MAX_CONTENT_CHARS = 20_000

_OUT = ConfigDict(frozen=True)


class ErrorBody(BaseModel):
    """Cuerpo de error común a REST y MCP."""

    model_config = _OUT

    code: str
    message: str
    details: dict[str, Any] = Field(default_factory=dict)


class ErrorOut(BaseModel):
    """Respuesta de error: `{"error": {...}}`."""

    model_config = _OUT

    error: ErrorBody


class HealthOut(BaseModel):
    """Estado del servicio."""

    model_config = _OUT

    status: str
    head_commit_id: str | None
    llm_mode: str


class EpisodeIn(BaseModel):
    """Entrada de `POST /episodes` (= `remember`; REST acepta además `origin: system`)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    content: str = Field(min_length=1, max_length=MAX_CONTENT_CHARS)
    origin: Origin
    source_label: str | None = Field(default=None, max_length=200)
    source_uri: str | None = Field(default=None, max_length=2000)
    occurred_at: datetime | None = None

    @field_validator("occurred_at", mode="after")
    @classmethod
    def _to_utc(cls, value: datetime | None) -> datetime | None:
        """Las fechas sin zona se interpretan como UTC."""
        if value is None:
            return None
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


class FactBrief(BaseModel):
    """Hecho resumido en la salida de `remember`."""

    model_config = _OUT

    id: str
    statement: str
    status: FactStatus
    confidence: float
    valid_to: str | None = None
    superseded_by: str | None = None


class RememberOut(BaseModel):
    """Salida de `POST /episodes`."""

    model_config = _OUT

    commit_id: str
    episode_id: str
    injection_suspected: bool
    duplicate: bool
    facts: list[FactBrief]
    failure_reason: str | None = None


class CommitOut(BaseModel):
    """Commit (docs/03 §3)."""

    model_config = _OUT

    id: str
    parent_id: str | None
    branch: str
    kind: CommitKind
    message: str
    author: str
    created_at: str
    ops_count: int
    episode_id: str | None = None
    reverts_commit_id: str | None = None


class CommitsOut(BaseModel):
    """Salida de `GET /commits`."""

    model_config = _OUT

    commits: list[CommitOut]


class ChangeOut(BaseModel):
    """Cambio de un hecho dentro de un diff o un revert."""

    model_config = _OUT

    fact_id: str
    op: OpKind
    statement: str | None = None
    before: dict[str, Any] | None = None
    after: dict[str, Any] | None = None


class DiffOut(BaseModel):
    """Salida de `GET /diff` (= `memory_diff`)."""

    model_config = ConfigDict(frozen=True, populate_by_name=True)

    from_commit: str | None = Field(serialization_alias="from")
    to_commit: str | None = Field(serialization_alias="to")
    changes: list[ChangeOut]


class RevertOut(BaseModel):
    """Salida de `POST /commits/{id}/revert`."""

    model_config = _OUT

    commit_id: str
    kind: CommitKind
    reverts_commit_id: str
    changes: list[ChangeOut]


class SourceOut(BaseModel):
    """Fuente de un hecho."""

    model_config = _OUT

    id: str
    origin: Origin
    label: str
    trust: float
    uri: str | None = None


class FactOut(BaseModel):
    """Hecho (docs/03 §3)."""

    model_config = _OUT

    id: str
    subject: str
    predicate: str
    object: str
    statement: str
    evidence_quote: str
    valid_from: str | None
    valid_to: str | None
    recorded_at: str
    status: FactStatus
    status_reason: str | None
    confidence: float
    llm_confidence: float
    source: SourceOut
    superseded_by: str | None
    conflicts_with: str | None
    created_commit_id: str


class OpOut(BaseModel):
    """Op del historial de un hecho."""

    model_config = _OUT

    commit_id: str
    seq: int
    op: OpKind
    before: dict[str, Any] | None
    after: dict[str, Any] | None


class FactDetailOut(BaseModel):
    """Salida de `GET /facts/{id}`: hecho, sus fuentes y sus ops."""

    model_config = _OUT

    fact: FactOut
    sources: list[SourceOut]
    ops: list[OpOut]
