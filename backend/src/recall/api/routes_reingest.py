"""`POST /api/episodes/{id}/reingest`: reintenta la extracción de un episodio fallido.

Con la clave gratuita de Gemini abundan los 503/429: el episodio se guarda con
`failure_reason='extraction_failed'` y reenviarlo por `POST /api/episodes` no reextrae
(`remember` es idempotente por `content_hash`). Esta ruta reejecuta el pipeline sobre el
mismo episodio y crea un commit `ingest` nuevo.

Solo humano/panel: no se expone por MCP (invariante 4). Solo traduce HTTP ⇄
`RecallService.reingest`; la lógica (404/422, lock y transacción) vive en el servicio.
"""

from fastapi import APIRouter

from recall.api.routes import ServiceDep
from recall.api.schemas import FactBrief, RememberOut
from recall.api.security import AdminDep

router = APIRouter(prefix="/api")


@router.post("/episodes/{episode_id}/reingest", response_model=RememberOut, status_code=201)
def post_episode_reingest(episode_id: str, service: ServiceDep, _: AdminDep) -> RememberOut:
    """Reintenta un episodio sin hechos. 404 si no existe, 422 si ya está procesado."""
    result = service.reingest(episode_id)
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
