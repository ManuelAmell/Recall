"""Generación de identificadores con prefijo y marcas de tiempo UTC."""

import os
import threading
from datetime import UTC, datetime

from ulid import ULID

ID_PREFIXES: frozenset[str] = frozenset({"fct_", "ent_", "src_", "epi_", "cmt_", "sum_"})

# En los modos `record` y `replay` el guion de la demo vuelve a ingerir los mismos
# episodios sobre una copia limpia de `demo.db`; si los ULID dependieran del reloj, los
# hechos nuevos tendrían ids distintos en cada corrida y la clave de la caché de
# `answer_with_citations` (que incluye los ids de los hechos) no coincidiría. Para que
# replay reproduzca exactamente la grabación, los ids se generan de forma determinista
# (contador + timestamp fijo) en esos dos modos.
_DETERMINISTIC_MODES = frozenset({"record", "replay"})
_counter = 0
_counter_lock = threading.Lock()


def _deterministic_ulid() -> ULID:
    global _counter
    with _counter_lock:
        _counter += 1
        value = _counter
    return ULID.from_bytes(value.to_bytes(16, "big"))


def reset_deterministic_ids() -> None:
    """Reinicia el contador determinista (útil tras `/api/demo/reset` en `replay`)."""
    global _counter
    with _counter_lock:
        _counter = 0


def _is_deterministic_mode() -> bool:
    mode = os.environ.get("RECALL_LLM_MODE")
    if mode is None:
        from recall.llm.config import get_settings

        mode = get_settings().llm_mode.value
    return mode in _DETERMINISTIC_MODES


def new_id(prefix: str) -> str:
    """Devuelve un id nuevo `prefijo + ULID`, p. ej. `fct_01J...`.

    Acepta el prefijo con o sin guion bajo final (`"fct"` o `"fct_"`).
    """
    if not prefix:
        raise ValueError("el prefijo del id no puede estar vacío")
    normalized = prefix if prefix.endswith("_") else f"{prefix}_"
    if _is_deterministic_mode():
        return f"{normalized}{_deterministic_ulid()}"
    return f"{normalized}{ULID()}"


def utc_now_iso() -> str:
    """Fecha y hora actual en ISO 8601 UTC (formato `TEXT` de la BD)."""
    return datetime.now(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")
