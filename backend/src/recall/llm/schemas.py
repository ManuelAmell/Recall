"""Esquemas Pydantic de salida de los prompts (`prompts/*.md`, sección "Esquema de salida").

Si cambias el esquema JSON de un prompt, actualiza aquí el modelo, los fixtures de replay
y `docs/04-prompts.md` en el mismo cambio.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

EntityType = Literal["person", "org", "place", "project", "thing", "concept"]


class _Frozen(BaseModel):
    """Base inmutable que ignora campos extra que añada el modelo."""

    model_config = ConfigDict(frozen=True, extra="ignore")


def _null_string_to_none(value: object) -> object:
    """El modelo a veces escribe `"null"` como texto en campos anulables."""
    if isinstance(value, str) and value.strip().lower() in {"null", "none", ""}:
        return None
    return value


# --- extract_facts.md ---


class ExtractedFact(_Frozen):
    """Un hecho atómico extraído de un episodio."""

    subject: str
    subject_type: EntityType
    predicate: str
    cardinality: Literal["one", "many"]
    object: str
    object_is_entity: bool
    object_type: EntityType | None = None
    negated: bool = False
    statement: str
    evidence_quote: str
    valid_from: str | None = None
    valid_to: str | None = None
    confidence: float = Field(ge=0.0, le=1.0)
    is_correction: bool = False

    _nullables = field_validator("object_type", "valid_from", "valid_to", mode="before")(
        _null_string_to_none
    )


class ExtractionResult(_Frozen):
    """Salida de `extract_facts`."""

    facts: list[ExtractedFact] = Field(default_factory=list)
    injection_suspected: bool = False
    injection_evidence: str | None = None
    sensitive_omitted: list[str] = Field(default_factory=list)

    _nullables = field_validator("injection_evidence", mode="before")(_null_string_to_none)


# --- detect_contradiction.md ---


class FactComparison(_Frozen):
    """Relación entre el hecho nuevo y uno existente."""

    existing_fact_id: str
    relation: Literal["contradicts", "duplicate", "refines", "compatible"]
    contradiction_kind: Literal["temporal_update", "conflicting_claim"] | None = None
    explanation: str

    _nullables = field_validator("contradiction_kind", mode="before")(_null_string_to_none)


class ContradictionResult(_Frozen):
    """Salida de `detect_contradiction`."""

    comparisons: list[FactComparison] = Field(default_factory=list)


# --- answer_with_citations.md ---


class Citation(_Frozen):
    """Cita de un hecho (o `chunk_N` en los baselines) que respalda la respuesta."""

    fact_id: str
    supports: str


class AnswerResult(_Frozen):
    """Salida de `answer_with_citations`."""

    answer: str
    citations: list[Citation] = Field(default_factory=list)
    disputed_mentioned: list[str] = Field(default_factory=list)
    insufficient_evidence: bool = False
    confidence: Literal["high", "medium", "low"]


# --- sleep_cycle.md ---


class MergeDecision(_Frozen):
    """Fusión confirmada de un clúster de duplicados."""

    cluster_id: str
    keep_fact_id: str
    merge_fact_ids: list[str]
    reason: str


class RejectedMerge(_Frozen):
    """Clúster que NO se fusiona."""

    cluster_id: str
    fact_ids: list[str]
    reason: str


class EntitySummary(_Frozen):
    """Resumen de una entidad con los hechos que cubre."""

    entity_id: str
    summary: str
    fact_ids: list[str]


class SleepResult(_Frozen):
    """Salida de `sleep_cycle`."""

    merges: list[MergeDecision] = Field(default_factory=list)
    rejected_merges: list[RejectedMerge] = Field(default_factory=list)
    summaries: list[EntitySummary] = Field(default_factory=list)
