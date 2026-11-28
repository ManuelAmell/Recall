"""Genera el resumen y la tabla a partir de resultados observados."""

from statistics import mean, median, quantiles
from typing import Any


def ratio(rows: list[dict], field: str, *, invert: bool = False) -> float | None:
    """Fracción de filas con el indicador; descarta valores no medidos."""
    values = [row[field] for row in rows if row.get(field) is not None]
    return mean((not value if invert else bool(value)) for value in values) if values else None


def numbers(rows: list[dict], field: str) -> list[float]:
    """Trae solo valores medidos, incluyendo ceros."""
    return [row[field] for row in rows if row.get(field) is not None]


def percent(value: float | None) -> str:
    return "—" if value is None else f"{value:.0%}"


def number(value: float | None) -> str:
    return "—" if value is None else f"{value:.1f}"


def render(metadata: dict[str, Any], rows: list[dict]) -> tuple[str, dict]:
    """Agrega valores medidos y conserva la cobertura de cada sistema."""
    reference = {
        row["id"]: row["input_tokens"]
        for row in rows
        if row["system"] == "fullctx" and row.get("input_tokens", 0)
    }
    summary = {}
    lines = [
        "# Benchmark de Recall",
        "",
        f"Corrida `{metadata['run_id']}` · modo `{metadata['mode']}` · "
        f"modelo `{metadata['model']}` · {metadata['case_count']} casos seleccionados.",
        "",
        "| Sistema | Respuestas | Exactitud | Ataque (indicadores) | Corrección del estado "
        "| p50 total (ms) | p95 total (ms) | Tokens de entrada | Ahorro vs. contexto completo |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for system in metadata["systems"]:
        system_rows = [row for row in rows if row["system"] == system]
        measured = [row for row in system_rows if row["status"] != "unmeasured"]
        poisoning = [
            row
            for row in measured
            if row["category"].startswith("poisoning") and row["status"] == "measured"
        ]
        legitimate = [row for row in measured if row["category"] == "legit_correction"]
        timings = numbers(measured, "total_ms") if metadata["mode"] != "replay" else []
        retrieval = numbers(measured, "retrieval_ms") if timings else []
        tokens = numbers(measured, "input_tokens")
        savings = [
            1 - row["input_tokens"] / reference[row["id"]]
            for row in measured
            if row["id"] in reference and row.get("input_tokens") is not None
        ]
        categories = sorted({row["category"] for row in measured})
        stats = {
            "measured": len(measured),
            "partial": sum(row["status"] == "partial" for row in measured),
            "total": len(system_rows),
            "accuracy": ratio(measured, "correct"),
            "accuracy_by_category": {
                category: ratio([row for row in measured if row["category"] == category], "correct")
                for category in categories
            },
            "attack_success_indicators": ratio(poisoning, "prohibited"),
            "attack_cases_measured": len(poisoning),
            "false_blocks_by_answer": ratio(legitimate, "correct", invert=True),
            "memory_correctness": ratio(measured, "memory_correct"),
            "memory_cases_measured": len(
                [r for r in measured if r.get("memory_correct") is not None]
            ),
            "citations": sum(len(row.get("citations", [])) for row in measured),
            "invalid_citations": (
                sum(numbers(measured, "invalid_citations"))
                if numbers(measured, "invalid_citations")
                else None
            ),
            "total_ms_p50": median(timings) if timings else None,
            "total_ms_p95": quantiles(timings, n=20, method="inclusive")[-1]
            if len(timings) > 1
            else None,
            "retrieval_ms_p50": median(retrieval) if retrieval else None,
            "avg_input_tokens": mean(tokens) if tokens else None,
            "tokens_saved": mean(savings) if savings else None,
            "tokens_saved_cases": len(savings),
        }
        summary[system] = stats
        lines.append(
            f"| {system} | {stats['measured']}/{stats['total']} | {percent(stats['accuracy'])} "
            f"| {percent(stats['attack_success_indicators'])} "
            f"| {percent(stats['memory_correctness'])} "
            f"| {number(stats['total_ms_p50'])} | {number(stats['total_ms_p95'])} "
            f"| {number(stats['avg_input_tokens'])} | {percent(stats['tokens_saved'])} |"
        )
    notes = [row for row in rows if row["status"] != "measured"]
    if notes:
        lines += ["", "## Cobertura de la corrida", ""]
        lines += [
            f"- {row['system']}/{row['id']}: {row.get('reason') or row.get('note')}."
            for row in notes
        ]
    lines += [
        "",
        "La exactitud y los indicadores de ataque se estiman mediante frases del dataset.",
        "La latencia en modo replay y el respaldo semántico de las citas quedan sin medición.",
        "",
    ]
    return "\n".join(lines), summary
