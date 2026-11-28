"""`occurred_at` por MCP debe normalizarse igual que por REST.

Si MCP y REST no coinciden, el prompt de `extract_facts` cambia y la clave de la caché
de replay no encaja: `remember` por MCP devuelve `extraction_failed` con la misma
semilla y el mismo episodio que por REST sí extrae hechos.
"""

from datetime import UTC

import pytest

from recall.api.schemas import EpisodeIn
from recall.mcp.schemas import _occurred_at


def rest_value(raw: str | None) -> str | None:
    """Lo que `POST /api/episodes` pone en el prompt."""
    parsed = EpisodeIn(content="x", origin="user_said", occurred_at=raw).occurred_at
    return parsed.isoformat() if parsed is not None else None


@pytest.mark.parametrize(
    "raw",
    ["2026-06-02", "2026-06-02T10:30:00", "2026-06-02T10:30:00+00:00", "2026-06-02T05:30:00-05:00"],
)
def test_mcp_occurred_at_matches_rest(raw: str) -> None:
    """La misma entrada da el mismo valor en ambas superficies."""
    assert _occurred_at(raw) == rest_value(raw)


def test_mcp_date_only_becomes_utc_midnight() -> None:
    """Una fecha sin hora significa medianoche UTC, como en la API."""
    assert _occurred_at("2026-06-02") == "2026-06-02T00:00:00+00:00"


def test_mcp_occurred_at_handles_none() -> None:
    assert _occurred_at(None) is None


def test_naive_datetime_is_utc() -> None:
    """Sin zona se asume UTC (no hora local)."""
    assert _occurred_at("2026-06-02T10:30:00") == "2026-06-02T10:30:00+00:00"
    assert UTC is not None


def test_mcp_rejects_invalid_date() -> None:
    with pytest.raises(ValueError, match="occurred_at"):
        _occurred_at("ayer")
