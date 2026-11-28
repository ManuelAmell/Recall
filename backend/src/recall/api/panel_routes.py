"""Rutas REST del panel bajo `/api` (docs/03 §2). Solo traducen HTTP ⇄ `RecallService`.

Las marcadas "solo humano: no exponer por MCP" modifican la memoria o la confianza y no
deben existir nunca en el servidor MCP (invariante 4). El revert vive en `routes.py` y
tiene la misma restricción.
"""

from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse

from recall.api.errors import error_response
from recall.api.panel_schemas import (
    DemoResetOut,
    DisputeOut,
    DisputesOut,
    EventsOut,
    GraphOut,
    MetricsOut,
    ResolveIn,
    ResolveOut,
    SourceTrustIn,
)
from recall.api.routes import ServiceDep, to_fact_out
from recall.api.schemas import ChangeOut, CommitOut, SourceOut
from recall.api.security import AdminDep
from recall.panel.demo import PanelSettings
from recall.panel.graph import normalize_valid_at, parse_include
from recall.panel.metrics import BENCHMARK_RESULTS_DIR

panel_router = APIRouter(prefix="/api")


def get_panel_settings() -> PanelSettings:
    """Dependencia: ajustes del panel (`RECALL_DEMO`, ruta del fixture). Sobrescribible."""
    return PanelSettings()


def get_benchmark_results_dir() -> Path:
    """Dependencia: carpeta de resultados del benchmark (raíz del repo). Sobrescribible."""
    return BENCHMARK_RESULTS_DIR


PanelSettingsDep = Annotated[PanelSettings, Depends(get_panel_settings)]
ResultsDirDep = Annotated[Path, Depends(get_benchmark_results_dir)]


@panel_router.get("/graph", response_model=GraphOut)
def get_graph(
    service: ServiceDep,
    as_of_commit: Annotated[str | None, Query(max_length=64)] = None,
    valid_at: Annotated[str | None, Query(max_length=40)] = None,
    include: Annotated[str | None, Query(max_length=64)] = None,
) -> GraphOut:
    """Nodos, aristas y literales. Por defecto oculta `archived` y `rejected`."""
    graph = service.graph(
        as_of_commit=as_of_commit,
        valid_at=normalize_valid_at(valid_at),
        include=parse_include(include),
    )
    return GraphOut.model_validate(graph.model_dump())


@panel_router.get("/disputes", response_model=DisputesOut)
def get_disputes(service: ServiceDep) -> DisputesOut:
    """Hechos en disputa (= `list_disputes`, solo lectura)."""
    disputes = service.list_disputes()
    facts = [d.disputed for d in disputes] + [d.current for d in disputes if d.current]
    views = {v.fact.id: to_fact_out(v) for v in service.describe_facts(facts)}
    return DisputesOut(
        disputes=[
            DisputeOut(
                disputed=views[d.disputed.id],
                current=views[d.current.id] if d.current else None,
                reason=d.reason,
                corroborations=d.corroborations,
            )
            for d in disputes
        ]
    )


@panel_router.post("/disputes/{fact_id}/resolve", response_model=ResolveOut)
def post_resolve(fact_id: str, body: ResolveIn, service: ServiceDep, _: AdminDep) -> ResolveOut:
    """Resuelve una disputa con un commit `resolve`. Solo humano: no exponer por MCP."""
    resolved, ops = service.resolve_dispute(fact_id, body.action, body.note)
    return ResolveOut(
        commit_id=resolved.id,
        kind=resolved.kind,
        fact_id=fact_id,
        action=body.action,
        changes=[
            ChangeOut(fact_id=op.fact_id, op=op.op, before=op.before, after=op.after) for op in ops
        ],
    )


@panel_router.patch("/sources/{source_id}", response_model=SourceOut)
def patch_source(
    source_id: str, body: SourceTrustIn, service: ServiceDep, _: AdminDep
) -> SourceOut:
    """Cambia la confianza de una fuente. Solo humano: no exponer por MCP.

    No crea commit: los commits versionan hechos y `trust` es de la fuente (ver
    `RecallService.set_source_trust`).
    """
    source = service.set_source_trust(source_id, body.trust)
    return SourceOut(
        id=source.id, origin=source.origin, label=source.label, trust=source.trust, uri=source.uri
    )


@panel_router.get("/events", response_model=EventsOut)
def get_events(
    service: ServiceDep, since: Annotated[str | None, Query(max_length=64)] = None
) -> EventsOut:
    """Commits posteriores a `since` (cronológico); sin `since`, los últimos 20."""
    events = service.events(since)
    return EventsOut(
        commits=[CommitOut.model_validate(c.model_dump()) for c in events.commits],
        head=events.head,
    )


@panel_router.get("/metrics", response_model=MetricsOut)
def get_metrics(service: ServiceDep, results_dir: ResultsDirDep) -> MetricsOut:
    """Agregados de `query_log` y último resultado del benchmark (null = no medido)."""
    return MetricsOut.model_validate(service.metrics(results_dir).model_dump())


@panel_router.post("/demo/reset", response_model=DemoResetOut)
def post_demo_reset(
    service: ServiceDep, settings: PanelSettingsDep, _: AdminDep
) -> DemoResetOut | JSONResponse:
    """Restaura la BD de la demo. Solo humano: no exponer por MCP. Requiere `RECALL_DEMO=1`."""
    if not settings.demo:
        return error_response(
            403, "forbidden", "demo/reset solo está disponible con RECALL_DEMO=1", {}
        )
    head = service.demo_reset(settings.demo_db_path)
    return DemoResetOut(reset=True, head=head.id if head else None)
