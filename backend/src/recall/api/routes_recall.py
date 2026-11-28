"""Rutas de recuperación: `POST /api/recall` y `GET /api/facts` (docs/03 §1 y §2).

Solo traducen HTTP ⇄ `RecallService`; la lógica vive en `recall.retrieval`.
"""

from datetime import UTC, date, datetime
from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field, field_validator

from recall.api.routes import ServiceDep, to_fact_out
from recall.api.schemas import FactOut
from recall.api.security import RateLimitDep
from recall.retrieval.search import MAX_FACTS_LIMIT

router = APIRouter(prefix="/api")

MAX_QUESTION_CHARS = 2_000
_OUT = ConfigDict(frozen=True)


class RecallIn(BaseModel):
    """Entrada de `POST /api/recall`."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    question: str = Field(min_length=1, max_length=MAX_QUESTION_CHARS)
    valid_at: str | None = Field(default=None, max_length=40)
    as_of_commit: str | None = Field(default=None, max_length=64)
    max_facts: int = Field(default=20, ge=1, le=MAX_FACTS_LIMIT)

    @field_validator("valid_at", mode="after")
    @classmethod
    def _iso_8601(cls, value: str | None) -> str | None:
        """Acepta fecha (`2026-03-15`) o fecha-hora ISO 8601; las zonas se pasan a UTC."""
        if value is None:
            return None
        text = value.strip()
        try:
            if len(text) == 10:
                return date.fromisoformat(text).isoformat()
            moment = datetime.fromisoformat(text)
        except ValueError as exc:
            raise ValueError("valid_at debe ser una fecha ISO 8601") from exc
        if moment.tzinfo is None:
            return moment.isoformat()
        return moment.astimezone(UTC).replace(tzinfo=None).isoformat()


class CitationOut(BaseModel):
    """Cita validada de un hecho entregado."""

    model_config = _OUT

    fact_id: str
    supports: str


class RecallMetricsOut(BaseModel):
    """Métricas de la consulta."""

    model_config = _OUT

    retrieval_ms: int
    total_ms: int
    input_tokens: int
    output_tokens: int


class RecallOut(BaseModel):
    """Salida de `POST /api/recall` (= MCP `recall`)."""

    model_config = _OUT

    answer: str
    citations: list[CitationOut]
    disputed_mentioned: list[str]
    insufficient_evidence: bool
    metrics: RecallMetricsOut


class FactsOut(BaseModel):
    """Salida de `GET /api/facts` (= MCP `search_facts`)."""

    model_config = _OUT

    facts: list[FactOut]


@router.post("/recall", response_model=RecallOut)
def post_recall(body: RecallIn, service: ServiceDep, _: RateLimitDep) -> RecallOut:
    """Responde una pregunta usando solo la memoria, con citas validadas."""
    result = service.recall(
        body.question,
        valid_at=body.valid_at,
        as_of_commit=body.as_of_commit,
        max_facts=body.max_facts,
    )
    return RecallOut(
        answer=result.answer,
        citations=[CitationOut(fact_id=c.fact_id, supports=c.supports) for c in result.citations],
        disputed_mentioned=result.disputed_mentioned,
        insufficient_evidence=result.insufficient_evidence,
        metrics=RecallMetricsOut.model_validate(result.metrics.model_dump()),
    )


@router.get("/facts", response_model=FactsOut)
def get_facts(
    service: ServiceDep,
    query: Annotated[str, Query(max_length=MAX_QUESTION_CHARS)] = "",
    entity: Annotated[str | None, Query(max_length=200)] = None,
    status: Annotated[list[str] | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 20,
) -> FactsOut:
    """Búsqueda sin LLM. `status` admite repetirse o ir separado por comas."""
    statuses = [s.strip() for raw in status or [] for s in raw.split(",") if s.strip()]
    found = service.search_facts(query, entity=entity, status=statuses or None, limit=limit)
    return FactsOut(facts=[to_fact_out(view) for view in service.describe_facts(found)])
