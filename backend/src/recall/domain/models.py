"""Modelos del dominio (Pydantic v2, inmutables) que reflejan 1:1 las tablas de docs/02 §2.

Para "cambiar" un modelo se crea uno nuevo con `model_copy(update=...)`.
"""

from enum import StrEnum
from typing import Any

from pydantic import AliasChoices, BaseModel, ConfigDict, Field


class Origin(StrEnum):
    """Origen de una fuente; determina la confianza base (ver `policy.ORIGIN_TRUST`)."""

    SYSTEM = "system"
    USER_SAID = "user_said"
    AGENT_INFERENCE = "agent_inference"
    DOCUMENT = "document"
    TOOL_OUTPUT = "tool_output"
    WEB = "web"
    UNKNOWN = "unknown"


class EntityType(StrEnum):
    """Tipo de entidad (nodo del grafo)."""

    PERSON = "person"
    ORG = "org"
    PLACE = "place"
    PROJECT = "project"
    THING = "thing"
    CONCEPT = "concept"


class Cardinality(StrEnum):
    """Cardinalidad de un predicado: `one` admite un único valor activo."""

    ONE = "one"
    MANY = "many"


class FactStatus(StrEnum):
    """Estado del ciclo de vida de un hecho."""

    ACTIVE = "active"
    SUPERSEDED = "superseded"
    DISPUTED = "disputed"
    REJECTED = "rejected"
    ARCHIVED = "archived"


class CommitKind(StrEnum):
    """Tipo de commit."""

    SEED = "seed"
    INGEST = "ingest"
    SLEEP = "sleep"
    REVERT = "revert"
    RESOLVE = "resolve"


class OpKind(StrEnum):
    """Operación registrada en `commit_ops`."""

    CREATE = "create"
    SUPERSEDE = "supersede"
    DISPUTE = "dispute"
    REJECT = "reject"
    PROMOTE = "promote"
    MERGE = "merge"
    ARCHIVE = "archive"
    RESTORE = "restore"
    RESOLVE = "resolve"


LIFECYCLE_FIELDS: frozenset[str] = frozenset(
    {
        "status",
        "status_reason",
        "valid_to",
        "superseded_by",
        "conflicts_with",
        "merged_into",
        "confidence",
        "decay_score",
    }
)
"""Campos de un hecho que pueden cambiar (siempre vía commit_ops). El resto es inmutable."""

_FROZEN = ConfigDict(frozen=True, populate_by_name=True)


class Source(BaseModel):
    """Fila de `sources`: quién dijo algo y cuánto confiamos en ese origen."""

    model_config = _FROZEN

    id: str
    origin: Origin
    uri: str | None = None
    label: str
    trust: float = Field(ge=0.0, le=1.0)
    created_at: str
    via_mcp: bool = False
    """La fuente entró (o se reutilizó) por MCP: no cuenta como corroboración en el sueño."""


class Episode(BaseModel):
    """Fila de `episodes`: texto crudo recibido (inmutable)."""

    model_config = _FROZEN

    id: str
    source_id: str
    content: str
    content_hash: str
    occurred_at: str | None = None
    received_at: str
    namespace: str = "default"


class Entity(BaseModel):
    """Fila de `entities`: nodo del grafo."""

    model_config = _FROZEN

    id: str
    name: str
    canonical_name: str
    type: EntityType
    merged_into: str | None = None
    created_at: str


class Predicate(BaseModel):
    """Fila de `predicates`: vocabulario y cardinalidad."""

    model_config = _FROZEN

    name: str
    cardinality: Cardinality
    description: str


class Fact(BaseModel):
    """Fila de `facts`: arista temporal sujeto–predicado–objeto."""

    model_config = _FROZEN

    id: str
    # contenido (inmutable)
    subject_id: str
    predicate: str
    object_value: str
    object_entity_id: str | None = None
    statement: str
    evidence_quote: str
    valid_from: str | None = None
    recorded_at: str
    source_id: str
    episode_id: str
    llm_confidence: float = Field(ge=0.0, le=1.0)
    created_commit_id: str
    # ciclo de vida (mutable solo vía commit_ops)
    valid_to: str | None = None
    status: FactStatus
    status_reason: str | None = None
    confidence: float = Field(ge=0.0, le=1.0)
    superseded_by: str | None = None
    conflicts_with: str | None = None
    merged_into: str | None = None
    decay_score: float = 1.0
    # telemetría de acceso (no versionada)
    last_accessed_at: str | None = None
    access_count: int = 0

    def lifecycle(self) -> dict[str, Any]:
        """Instantánea de los campos de ciclo de vida (para before/after de commit_ops)."""
        return self.model_dump(mode="json", include=set(LIFECYCLE_FIELDS))


class Commit(BaseModel):
    """Fila de `commits`."""

    model_config = _FROZEN

    id: str
    parent_id: str | None = None
    branch: str = "main"
    kind: CommitKind
    message: str
    author: str
    episode_id: str | None = None
    reverts_commit_id: str | None = None
    created_at: str


class CommitOp(BaseModel):
    """Fila de `commit_ops`. `before_json`/`after_json` ya deserializados como dict.

    Acepta también `before`/`after` al construir y los expone como propiedades.
    """

    model_config = _FROZEN

    id: int | None = None
    commit_id: str
    seq: int
    op: OpKind
    fact_id: str
    before_json: dict[str, Any] | None = Field(
        default=None, validation_alias=AliasChoices("before_json", "before")
    )
    after_json: dict[str, Any] | None = Field(
        default=None, validation_alias=AliasChoices("after_json", "after")
    )

    @property
    def before(self) -> dict[str, Any] | None:
        """Estado de ciclo de vida previo (None en `create`)."""
        return self.before_json

    @property
    def after(self) -> dict[str, Any] | None:
        """Estado de ciclo de vida posterior."""
        return self.after_json


class FactSource(BaseModel):
    """Fila de `fact_sources`: corroboración de un hecho por otro episodio."""

    model_config = _FROZEN

    fact_id: str
    source_id: str
    episode_id: str
    added_at: str
