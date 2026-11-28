"""Rutas REST bajo `/api`. Solo traducen HTTP ⇄ `RecallService`; no contienen lógica."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from recall.api.schemas import (
    ChangeOut,
    CommitOut,
    CommitsOut,
    DiffOut,
    EpisodeIn,
    FactBrief,
    FactDetailOut,
    FactOut,
    HealthOut,
    OpOut,
    RememberOut,
    RevertOut,
    SourceOut,
)
from recall.api.security import AdminDep, RateLimitDep
from recall.domain.models import CommitOp, Source
from recall.service import FactDetail, FactView, RecallService

router = APIRouter(prefix="/api")


def get_service(request: Request) -> RecallService:
    """Dependencia: el `RecallService` de la app (creado en `create_app` o en el lifespan)."""
    service: RecallService = request.app.state.service
    return service


ServiceDep = Annotated[RecallService, Depends(get_service)]


@router.get("/health", response_model=HealthOut)
def health(service: ServiceDep) -> HealthOut:
    """Estado del servicio y HEAD actual."""
    head = service.head()
    mode = service.llm.mode.value if service.llm is not None else "disabled"
    return HealthOut(status="ok", head_commit_id=head.id if head else None, llm_mode=mode)


@router.post("/episodes", response_model=RememberOut, status_code=201)
def post_episode(body: EpisodeIn, service: ServiceDep, _: RateLimitDep) -> RememberOut:
    """Guarda un episodio (= `remember`). REST acepta también `origin: system`."""
    result = service.remember(
        content=body.content,
        origin=body.origin,
        source_label=body.source_label,
        source_uri=body.source_uri,
        occurred_at=body.occurred_at.isoformat() if body.occurred_at else None,
        via_mcp=False,
    )
    return RememberOut(
        commit_id=result.commit_id,
        episode_id=result.episode_id,
        injection_suspected=result.injection_suspected,
        duplicate=result.duplicate,
        facts=[
            FactBrief(
                id=f.id,
                statement=f.statement,
                status=f.status,
                confidence=f.confidence,
                valid_to=f.valid_to,
                superseded_by=f.superseded_by,
            )
            for f in result.facts
        ],
        failure_reason=result.failure_reason,
    )


@router.get("/commits", response_model=CommitsOut)
def get_commits(
    service: ServiceDep,
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
    before: Annotated[str | None, Query(max_length=64)] = None,
) -> CommitsOut:
    """Historial de commits (para el deslizador)."""
    return CommitsOut(
        commits=[
            CommitOut.model_validate(c.model_dump()) for c in service.list_commits(limit, before)
        ]
    )


@router.get("/diff", response_model=DiffOut, response_model_by_alias=True)
def get_diff(
    service: ServiceDep,
    from_commit: Annotated[str | None, Query(alias="from", max_length=64)] = None,
    to_commit: Annotated[str | None, Query(alias="to", max_length=64)] = None,
) -> DiffOut:
    """Cambios netos en (from, to]. Sin `to` se usa HEAD; sin `from`, desde el inicio."""
    resolved_from, resolved_to, entries = service.get_diff(from_commit, to_commit)
    return DiffOut(
        from_commit=resolved_from,
        to_commit=resolved_to,
        changes=[
            ChangeOut(
                fact_id=e.fact_id,
                op=e.op,
                statement=e.statement,
                before=e.before,
                after=e.after,
            )
            for e in entries
        ],
    )


@router.post("/commits/{commit_id}/revert", response_model=RevertOut)
def post_revert(commit_id: str, service: ServiceDep, _: AdminDep) -> RevertOut:
    """Revierte un commit (solo humanos: no existe en el MCP; con token, exige admin)."""
    reverted, ops = service.revert(commit_id)
    return RevertOut(
        commit_id=reverted.id,
        kind=reverted.kind,
        reverts_commit_id=reverted.reverts_commit_id or commit_id,
        changes=[_op_change(op) for op in ops],
    )


@router.get("/facts/{fact_id}", response_model=FactDetailOut)
def get_fact(fact_id: str, service: ServiceDep) -> FactDetailOut:
    """Hecho, sus fuentes y sus ops."""
    return _fact_detail_out(service.get_fact(fact_id))


def _op_change(op: CommitOp) -> ChangeOut:
    return ChangeOut(fact_id=op.fact_id, op=op.op, before=op.before, after=op.after)


def _source_out(source: Source) -> SourceOut:
    return SourceOut(
        id=source.id,
        origin=source.origin,
        label=source.label,
        trust=source.trust,
        uri=source.uri,
    )


def to_fact_out(view: FactView) -> FactOut:
    """`FactView` del servicio → `Fact` de docs/03 §3. Para lotes usa
    `service.describe_facts(facts)` (precarga entidades y fuentes) y mapea cada vista."""
    fact = view.fact
    return FactOut(
        id=fact.id,
        subject=view.subject_name,
        predicate=fact.predicate,
        object=fact.object_value,
        statement=fact.statement,
        evidence_quote=fact.evidence_quote,
        valid_from=fact.valid_from,
        valid_to=fact.valid_to,
        recorded_at=fact.recorded_at,
        status=fact.status,
        status_reason=fact.status_reason,
        confidence=fact.confidence,
        llm_confidence=fact.llm_confidence,
        source=_source_out(view.source),
        superseded_by=fact.superseded_by,
        conflicts_with=fact.conflicts_with,
        created_commit_id=fact.created_commit_id,
    )


def _fact_detail_out(detail: FactDetail) -> FactDetailOut:
    return FactDetailOut(
        fact=to_fact_out(detail.view),
        sources=[_source_out(s) for s in detail.sources],
        ops=[
            OpOut(commit_id=op.commit_id, seq=op.seq, op=op.op, before=op.before, after=op.after)
            for op in detail.ops
        ],
    )
