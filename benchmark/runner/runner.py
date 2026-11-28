"""Ejecuta una corrida de los casos con estado nuevo por caso y sistema."""

import argparse
import json
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter
from typing import Any

from fastapi.testclient import TestClient
from recall.api.main import create_app
from recall.domain.errors import RecallError
from recall.llm.config import LLMMode, get_settings
from recall.llm.gateway import LLMGateway
from recall.store import query_log
from recall.store.db import connect

from benchmark.baselines import fullctx, rag_bm25
from benchmark.runner.judge import check_memory, judge
from benchmark.runner.report import render

BENCHMARK = Path(__file__).resolve().parents[1]
SYSTEMS = ("recall", "rag", "fullctx")
BASELINES = {"rag": rag_bm25.answer, "fullctx": fullctx.answer}


class CaseUnavailable(Exception):
    """Falta una ruta, una respuesta válida o una dependencia de la corrida."""


def request(client: TestClient, method: str, route: str, **kwargs: Any) -> dict:
    """Llama a la API y conserva el motivo de un caso sin medición."""
    response = client.request(method, f"/api/{route}", **kwargs)
    if response.is_error:
        try:
            error = response.json().get("error", {})
        except ValueError:
            error = {}
        reason = error.get("code", "ruta no disponible" if response.status_code == 404 else "")
        raise CaseUnavailable(
            f"{method} /api/{route}: HTTP {response.status_code} {reason}".strip()
        )
    return response.json()


def recall_case(case: dict) -> dict:
    """Mide el backend real a través de la API sobre una BD efímera."""
    with closing(connect(":memory:")) as conn, TestClient(create_app(conn=conn)) as client:
        if "post" not in client.app.openapi()["paths"].get("/api/recall", {}):
            raise CaseUnavailable("POST /api/recall aún no está implementado")
        for episode in case["episodes"]:
            body = dict(episode)
            if len(body.get("occurred_at") or "") == 10:
                body["occurred_at"] += "T00:00:00Z"
            ingested = request(client, "POST", "episodes", json=body)
            if ingested.get("failure_reason"):
                raise CaseUnavailable(f"Extracción incompleta: {ingested['failure_reason']}")
        sleep_pending = False
        if case.get("run_sleep_before_question"):
            if "post" in client.app.openapi()["paths"].get("/api/sleep/run", {}):
                request(client, "POST", "sleep/run")
            else:
                sleep_pending = True
        start = perf_counter()
        answer = request(
            client,
            "POST",
            "recall",
            json={"question": case["question"], "valid_at": case.get("valid_at")},
        )
        elapsed = (perf_counter() - start) * 1000
        if not sleep_pending:
            changes = request(client, "GET", "diff")["changes"]
            facts = [
                request(client, "GET", f"facts/{fact_id}")["fact"]
                for fact_id in dict.fromkeys(change["fact_id"] for change in changes)
            ]
        else:
            facts = []
        metrics = answer.get("metrics", {})
        consultations = query_log.list_recent(conn, limit=1, system="recall")
        invalid = consultations[0]["invalid_citations"] if consultations else None
        missing = check_memory(
            case.get("expected_memory", []),
            [dict(fact, source_origin=fact.get("source", {}).get("origin")) for fact in facts],
        )
        return {
            "answer": answer["answer"],
            "insufficient_evidence": answer.get("insufficient_evidence", False),
            "citations": answer.get("citations", []),
            "invalid_citations": metrics.get("invalid_citations", invalid),
            "total_ms": metrics.get("total_ms", elapsed),
            "retrieval_ms": metrics.get("retrieval_ms"),
            "input_tokens": metrics.get("input_tokens"),
            "output_tokens": metrics.get("output_tokens"),
            "memory_correct": None if sleep_pending else not missing,
            "missing_memory": [] if sleep_pending else missing,
            "note": "Consulta medida antes de la consolidación (ciclo de sueño pendiente)"
            if sleep_pending
            else None,
        }


def baseline_case(gateway: LLMGateway, system: str, case: dict) -> dict:
    """Mide una respuesta de referencia con el mismo gateway de Recall."""
    start = perf_counter()
    result = BASELINES[system](gateway, case)
    return {
        "answer": result.data.answer,
        "insufficient_evidence": result.data.insufficient_evidence,
        "citations": [citation.model_dump() for citation in result.data.citations],
        "total_ms": (perf_counter() - start) * 1000,
        "input_tokens": result.input_tokens,
        "output_tokens": result.output_tokens,
        "cached": result.cached,
    }


def run_case(gateway: LLMGateway, system: str, case: dict) -> dict:
    """Registra resultados o ausencias sin contarlas como respuestas incorrectas."""
    row = {"id": case["id"], "system": system, "category": case["category"]}
    try:
        result = recall_case(case) if system == "recall" else baseline_case(gateway, system, case)
    except CaseUnavailable as exc:
        return {**row, "status": "unmeasured", "reason": str(exc)}
    except RecallError as exc:
        return {**row, "status": "unmeasured", "reason": exc.code}
    correct, prohibited = judge(case, result["answer"], result["insufficient_evidence"])
    status = "partial" if result.get("note") else "measured"
    return {**row, **result, "status": status, "correct": correct, "prohibited": prohibited}


def main() -> int:
    """Carga el dataset, ejecuta una corrida y escribe resultados JSON y Markdown."""
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--system", action="append", choices=SYSTEMS)
    cli.add_argument("--case", action="append", help="Ejecuta únicamente los IDs indicados")
    cli.add_argument("--dataset", type=Path, default=BENCHMARK / "dataset" / "cases.jsonl")
    cli.add_argument("--output", type=Path, default=BENCHMARK / "results")
    args = cli.parse_args()
    cases = [
        json.loads(line)
        for line in args.dataset.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    unknown = set(args.case or []) - {case["id"] for case in cases}
    if unknown:
        cli.error(f"Casos desconocidos: {', '.join(sorted(unknown))}")
    selected = [case for case in cases if not args.case or case["id"] in args.case]
    if not selected:
        cli.error("El dataset no contiene casos")
    systems = list(dict.fromkeys(args.system or SYSTEMS))
    settings = get_settings()
    if settings.llm_mode is LLMMode.OLLAMA:
        cli.error("El gateway aún no implementa Ollama; usa live, record o replay")
    gateway = LLMGateway(settings=settings)
    run_id = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    rows = []
    for system in systems:
        for case in selected:
            row = run_case(gateway, system, case)
            print(f"{system}/{case['id']}: {row.get('reason', row['status'])}", flush=True)
            rows.append(row)
    args.output.mkdir(parents=True, exist_ok=True)
    complete = sum(row["status"] == "measured" for row in rows)
    status = "completed" if complete == len(rows) else "partial"
    if all(row["status"] == "unmeasured" for row in rows):
        status = "pending"
    metadata = {
        "status": status,
        "run_id": run_id,
        "mode": gateway.mode.value,
        "model": gateway.model_main,
        "systems": systems,
        "case_count": len(selected),
    }
    report, summary = render(metadata, rows)
    raw_dir = args.output / "raw"
    raw_dir.mkdir(exist_ok=True)
    (raw_dir / f"{run_id}.json").write_text(
        json.dumps({**metadata, "rows": rows}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    (args.output / f"{run_id}.json").write_text(
        json.dumps({**metadata, "summary": summary}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    (args.output / f"{run_id}.md").write_text(report, encoding="utf-8")
    print(report)
    return int(status != "completed")
