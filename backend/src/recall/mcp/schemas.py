"""Tipos de entrada y salida propios del servidor MCP (docs/03 §1).

Las salidas comunes con la API REST (`RememberOut`, `RecallOut`, `FactsOut`,
`DisputesOut`) se reutilizan de `recall.api`: el contrato es el mismo en ambas superficies.
"""

from datetime import UTC, date, datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from recall.api.schemas import ChangeOut

McpOrigin = Literal["user_said", "agent_inference", "document", "tool_output", "web", "unknown"]
"""Orígenes que acepta `remember` por MCP. `system` NO está: solo existe por REST."""

MAX_LABEL_CHARS = 200
MAX_URI_CHARS = 2_000
MAX_ID_CHARS = 64
MAX_NAME_CHARS = 200
MAX_QUERY_CHARS = 2_000
MAX_SEARCH_LIMIT = 100


def _parse_iso(value: str, field: str) -> date | datetime:
    text = value.strip()
    try:
        if len(text) == 10:
            return date.fromisoformat(text)
        return datetime.fromisoformat(text)
    except ValueError as exc:
        raise ValueError(f"{field} debe ser una fecha ISO 8601") from exc


def _occurred_at(value: str | None) -> str | None:
    """Normaliza a fecha-hora UTC con zona, igual que `POST /api/episodes`.

    Una fecha sin hora es medianoche UTC. Debe coincidir exactamente con REST porque el
    valor entra en el prompt de `extract_facts` y, por tanto, en la clave de la caché de
    replay: si difiere, `remember` por MCP falla con `extraction_failed` donde REST acierta.
    """
    if value is None:
        return None
    parsed = _parse_iso(value, "occurred_at")
    if isinstance(parsed, datetime):
        aware = parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)
    else:
        aware = datetime(parsed.year, parsed.month, parsed.day, tzinfo=UTC)
    return aware.isoformat()


def _valid_at(value: str | None) -> str | None:
    """Fecha tal cual; fecha-hora a UTC sin zona (igual que `POST /api/recall`)."""
    if value is None:
        return None
    parsed = _parse_iso(value, "valid_at")
    if not isinstance(parsed, datetime) or parsed.tzinfo is None:
        return parsed.isoformat()
    return parsed.astimezone(UTC).replace(tzinfo=None).isoformat()


OccurredAt = Annotated[str | None, AfterValidator(_occurred_at)]
ValidAt = Annotated[str | None, AfterValidator(_valid_at)]


class TimelineEntry(BaseModel):
    """Un hecho en la línea de vida de `fact_history`."""

    model_config = ConfigDict(frozen=True)

    fact_id: str
    predicate: str
    object: str
    statement: str
    valid_from: str | None
    valid_to: str | None
    status: str
    source: str
    commit_id: str


class HistoryOut(BaseModel):
    """Salida de `fact_history`."""

    model_config = ConfigDict(frozen=True)

    timeline: list[TimelineEntry]


class McpDiffOut(BaseModel):
    """Salida de `memory_diff`: `{"from", "to", "changes"}` (como `GET /api/diff`).

    A diferencia de `api.schemas.DiffOut`, el alias vale también para el esquema de salida
    que el cliente MCP valida (`from`/`to`, no `from_commit`/`to_commit`).
    """

    model_config = ConfigDict(frozen=True, populate_by_name=True)

    from_commit: str | None = Field(alias="from")
    to_commit: str | None = Field(alias="to")
    changes: list[ChangeOut]
