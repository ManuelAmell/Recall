"""Métricas del panel: agregados de `query_log` y último resultado del benchmark.

`null` significa "todavía no medido": nunca se rellenan cifras.
"""

import json
import logging
import math
import sqlite3
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict

from recall.llm.config import REPO_ROOT
from recall.store import query_log

BENCHMARK_RESULTS_DIR: Path = REPO_ROOT / "benchmark" / "results"
logger = logging.getLogger("recall.panel.metrics")


class LiveMetrics(BaseModel):
    """Agregados de las consultas reales de `recall`."""

    model_config = ConfigDict(frozen=True)

    queries: int
    retrieval_ms_p50: float | None
    total_ms_p50: float | None
    total_ms_p95: float | None
    avg_input_tokens: float | None
    avg_fullctx_tokens: float | None


class Metrics(BaseModel):
    """Salida de `GET /metrics`."""

    model_config = ConfigDict(frozen=True)

    live: LiveMetrics
    benchmark: dict[str, Any]


def percentile(values: Sequence[float], pct: float) -> float | None:
    """Percentil por rango más cercano (None si no hay valores)."""
    if not values:
        return None
    ordered = sorted(values)
    rank = max(1, math.ceil(pct / 100 * len(ordered)))
    return float(ordered[rank - 1])


def _mean(values: Sequence[float]) -> float | None:
    return round(sum(values) / len(values), 2) if values else None


def live_metrics(conn: sqlite3.Connection, system: str = "recall") -> LiveMetrics:
    """Agregados de `query_log` para `system`."""
    rows = query_log.measurements(conn, system)
    total = [r["total_ms"] for r in rows]
    fullctx = [r["fullctx_tokens"] for r in rows if r["fullctx_tokens"] is not None]
    return LiveMetrics(
        queries=len(rows),
        retrieval_ms_p50=percentile([r["retrieval_ms"] for r in rows], 50),
        total_ms_p50=percentile(total, 50),
        total_ms_p95=percentile(total, 95),
        avg_input_tokens=_mean([r["input_tokens"] for r in rows]),
        avg_fullctx_tokens=_mean(fullctx),
    )


def latest_benchmark(results_dir: Path = BENCHMARK_RESULTS_DIR) -> dict[str, Any]:
    """Último `*.json` de `results_dir` (por nombre: `YYYYMMDD-HHMM.json`).

    Sin resultados: `{"run_id": None, "status": "not_run"}`. Si el JSON está roto se
    devuelve `status: "invalid"` con el error (no se oculta).
    """
    files = sorted(results_dir.glob("*.json")) if results_dir.is_dir() else []
    if not files:
        return {"run_id": None, "status": "not_run"}
    latest = files[-1]
    try:
        data = json.loads(latest.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning("resultado de benchmark ilegible %s: %s", latest, exc)
        return {"run_id": latest.stem, "status": "invalid", "file": latest.name, "error": str(exc)}
    if not isinstance(data, dict):
        return {
            "run_id": latest.stem,
            "status": "invalid",
            "file": latest.name,
            "error": "el JSON no es un objeto",
        }
    return {
        **data,
        "run_id": data.get("run_id") or latest.stem,
        "status": data.get("status") or "completed",
        "file": latest.name,
    }


def metrics(conn: sqlite3.Connection, results_dir: Path = BENCHMARK_RESULTS_DIR) -> Metrics:
    """Métricas en vivo y del benchmark."""
    return Metrics(live=live_metrics(conn), benchmark=latest_benchmark(results_dir))
