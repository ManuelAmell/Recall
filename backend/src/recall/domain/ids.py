"""Generación de identificadores con prefijo y marcas de tiempo UTC.

En los modos `record` y `replay` el guion de la demo vuelve a ingerir los mismos
episodios sobre una copia limpia de `demo.db`; si los ULID dependieran del reloj, los
hechos nuevos tendrían ids distintos en cada corrida y la clave de la caché de
`answer_with_citations` (que incluye los ids de los hechos) no coincidiría. Para que
replay reproduzca exactamente la grabación, los ids se generan de forma determinista
(contador + timestamp fijo) en esos dos modos.

Este módulo es dominio puro: NO lee el entorno ni importa `recall.llm`. Quien construye
el servicio (`build_service` de `api/main.py`, que también usan el MCP y el seed) llama a
`configure_deterministic_ids(...)` con el modo de la configuración.
"""

import threading
from datetime import UTC, datetime

from ulid import ULID

ID_PREFIXES: frozenset[str] = frozenset({"fct_", "ent_", "src_", "epi_", "cmt_", "sum_"})

DETERMINISTIC_MODES: frozenset[str] = frozenset({"record", "replay"})
"""Valores de `RECALL_LLM_MODE` (= `llm.config.LLMMode`) que usan ids reproducibles."""

_counter = 0
"""Siguiente valor del contador determinista (1, 2, …)."""
_deterministic = False
_reproducible = False
"""Si es verdadero, `configure_deterministic_ids(True)` reinicia; falso, continúa.

Reconfigurar en caliente (dos `build_service` en el mismo proceso) no debe repetir ids;
reiniciar el contador es cosa del reset de la demo (`RecallService.demo_reset`).
"""
_counter_lock = threading.Lock()


def _deterministic_ulid(value: int) -> ULID:
    return ULID.from_bytes(value.to_bytes(16, "big"))


def configure_deterministic_ids(enabled: bool, *, reset: bool = False) -> None:
    """Activa o desactiva los ids deterministas (modos `record`/`replay`).

    Activar sin `reset` conserva el contador: un segundo `build_service` en el mismo
    proceso (API + MCP) sigue la secuencia en vez de repetir ids ya usados. Con
    `reset=True` (o al activarlo por primera vez) la secuencia empieza en 1.
    """
    global _deterministic, _counter, _reproducible
    with _counter_lock:
        _deterministic = enabled
        if not enabled:
            _reproducible = False
            return
        if reset or not _reproducible:
            _counter = 0
        _reproducible = True


def reset_deterministic_ids() -> None:
    """Reinicia el contador determinista (tras `/api/demo/reset` en `replay`)."""
    global _counter
    with _counter_lock:
        _counter = 0


def deterministic_ids_enabled() -> bool:
    """¿Está activo el generador determinista? (lo usa `service.remember` para explicar
    una colisión de PK en vez de devolver un 500)."""
    with _counter_lock:
        return _deterministic


def new_id(prefix: str) -> str:
    """Devuelve un id nuevo `prefijo + ULID`, p. ej. `fct_01J...`.

    Acepta el prefijo con o sin guion bajo final (`"fct"` o `"fct_"`).
    """
    if not prefix:
        raise ValueError("el prefijo del id no puede estar vacío")
    normalized = prefix if prefix.endswith("_") else f"{prefix}_"
    global _counter
    with _counter_lock:
        if _deterministic:
            _counter += 1
            return f"{normalized}{_deterministic_ulid(_counter)}"
    return f"{normalized}{ULID()}"


def utc_now_iso() -> str:
    """Fecha y hora actual en ISO 8601 UTC (formato `TEXT` de la BD)."""
    return datetime.now(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")
