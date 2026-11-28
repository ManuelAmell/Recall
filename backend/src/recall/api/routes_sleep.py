"""`POST /api/sleep/run`: ejecuta un ciclo de sueño ahora (docs/03 §2, botón del panel).

Solo traduce HTTP ⇄ `RecallService.sleep`; la lógica vive en `recall.sleep`.
"""

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict

from recall.api.routes import ServiceDep
from recall.api.security import AdminDep

router = APIRouter(prefix="/api")


class SleepOut(BaseModel):
    """Respuesta de `POST /api/sleep/run` (forma exacta de docs/03)."""

    model_config = ConfigDict(frozen=True)

    commit_id: str | None
    merged: int
    archived: int
    promoted: int
    summaries: int
    duration_ms: int


@router.post("/sleep/run", response_model=SleepOut)
def post_sleep_run(service: ServiceDep, _: AdminDep) -> SleepOut:
    """Una pasada: duplicados, promoción de disputas, olvido y resúmenes."""
    report = service.sleep()
    return SleepOut(
        commit_id=report.commit_id,
        merged=report.merged,
        archived=report.archived,
        promoted=report.promoted,
        summaries=report.summaries,
        duration_ms=report.duration_ms,
    )
