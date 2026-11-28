"""Modelos de request/response de las rutas del panel (docs/03 §2 y §3)."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from recall.api.schemas import ChangeOut, CommitOut, FactOut
from recall.domain.models import CommitKind, EntityType, FactStatus
from recall.panel.disputes import ResolveAction

_OUT = ConfigDict(frozen=True)
_IN = ConfigDict(frozen=True, extra="forbid")


class NodeOut(BaseModel):
    """Nodo del grafo (entidad)."""

    model_config = _OUT

    id: str
    label: str
    type: EntityType


class EdgeOut(BaseModel):
    """Arista del grafo (hecho con objeto-entidad)."""

    model_config = _OUT

    id: str
    source: str
    target: str
    predicate: str
    status: FactStatus
    confidence: float


class LiteralOut(BaseModel):
    """Literal del grafo (hecho con objeto-valor)."""

    model_config = _OUT

    fact_id: str
    entity_id: str
    predicate: str
    value: str
    status: FactStatus


class GraphOut(BaseModel):
    """Salida de `GET /graph`."""

    model_config = _OUT

    as_of_commit: str | None
    nodes: list[NodeOut]
    edges: list[EdgeOut]
    literals: list[LiteralOut]


class DisputeOut(BaseModel):
    """`Dispute` de docs/03 §3."""

    model_config = _OUT

    disputed: FactOut
    current: FactOut | None
    reason: Literal["conflicts_with_trusted", "low_confidence"]
    corroborations: int


class DisputesOut(BaseModel):
    """Salida de `GET /disputes` (= `list_disputes`)."""

    model_config = _OUT

    disputes: list[DisputeOut]


class ResolveIn(BaseModel):
    """Entrada de `POST /disputes/{fact_id}/resolve`."""

    model_config = _IN

    action: ResolveAction
    note: str | None = Field(default=None, max_length=500)


class ResolveOut(BaseModel):
    """Salida de `POST /disputes/{fact_id}/resolve`: el commit `resolve` y sus cambios."""

    model_config = _OUT

    commit_id: str
    kind: CommitKind
    fact_id: str
    action: ResolveAction
    changes: list[ChangeOut]


class SourceTrustIn(BaseModel):
    """Entrada de `PATCH /sources/{id}`."""

    model_config = _IN

    trust: float = Field(ge=0.0, le=1.0)


class EventsOut(BaseModel):
    """Salida de `GET /events`: commits en orden cronológico y HEAD."""

    model_config = _OUT

    commits: list[CommitOut]
    head: str | None


class LiveMetricsOut(BaseModel):
    """Agregados de `query_log` (null = no medido)."""

    model_config = _OUT

    queries: int
    retrieval_ms_p50: float | None
    total_ms_p50: float | None
    total_ms_p95: float | None
    avg_input_tokens: float | None
    avg_fullctx_tokens: float | None


class MetricsOut(BaseModel):
    """Salida de `GET /metrics`."""

    model_config = _OUT

    live: LiveMetricsOut
    benchmark: dict[str, Any]


class DemoResetOut(BaseModel):
    """Salida de `POST /demo/reset`."""

    model_config = _OUT

    reset: bool
    head: str | None
