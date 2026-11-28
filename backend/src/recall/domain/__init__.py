"""Dominio de Recall: modelos inmutables, errores, ids y política de confianza."""

from recall.domain.errors import (
    LLMUnavailableError,
    NotFoundError,
    RecallError,
    RevertConflictError,
    ValidationError,
)
from recall.domain.ids import new_id, utc_now_iso
from recall.domain.models import (
    LIFECYCLE_FIELDS,
    Cardinality,
    Commit,
    CommitKind,
    CommitOp,
    Entity,
    EntityType,
    Episode,
    Fact,
    FactSource,
    FactStatus,
    OpKind,
    Origin,
    Predicate,
    Source,
)

__all__ = [
    "LIFECYCLE_FIELDS",
    "Cardinality",
    "Commit",
    "CommitKind",
    "CommitOp",
    "Entity",
    "EntityType",
    "Episode",
    "Fact",
    "FactSource",
    "FactStatus",
    "LLMUnavailableError",
    "NotFoundError",
    "OpKind",
    "Origin",
    "Predicate",
    "RecallError",
    "RevertConflictError",
    "Source",
    "ValidationError",
    "new_id",
    "utc_now_iso",
]
