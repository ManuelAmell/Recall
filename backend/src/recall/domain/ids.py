"""Generación de identificadores con prefijo y marcas de tiempo UTC."""

from datetime import UTC, datetime

from ulid import ULID

ID_PREFIXES: frozenset[str] = frozenset({"fct_", "ent_", "src_", "epi_", "cmt_", "sum_"})


def new_id(prefix: str) -> str:
    """Devuelve un id nuevo `prefijo + ULID`, p. ej. `fct_01J...`.

    Acepta el prefijo con o sin guion bajo final (`"fct"` o `"fct_"`).
    """
    if not prefix:
        raise ValueError("el prefijo del id no puede estar vacío")
    normalized = prefix if prefix.endswith("_") else f"{prefix}_"
    return f"{normalized}{ULID()}"


def utc_now_iso() -> str:
    """Fecha y hora actual en ISO 8601 UTC (formato `TEXT` de la BD)."""
    return datetime.now(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")
