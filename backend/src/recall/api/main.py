"""App FastAPI de Recall. Entrypoint `recall-api` → `run()`."""

import asyncio
import logging
import sqlite3
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from typing import cast

import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from recall.api.errors import register_error_handlers
from recall.api.panel_routes import panel_router
from recall.api.routes import router
from recall.api.routes_recall import router as recall_router
from recall.api.routes_reingest import router as reingest_router
from recall.api.routes_sleep import router as sleep_router
from recall.api.security import RateLimiter
from recall.api.settings import ApiSettings, get_api_settings
from recall.demo_data import seed_demo
from recall.domain.ids import DETERMINISTIC_MODES, configure_deterministic_ids
from recall.llm.gateway import LLMGateway
from recall.pipeline import ingest
from recall.service import RecallService
from recall.sleep.config import get_sleep_settings
from recall.store.db import ThreadLocalConnection, migrate

logger = logging.getLogger("recall.api")


def build_service(conn: sqlite3.Connection, settings: ApiSettings) -> RecallService:
    """Crea el servicio con su gateway LLM (el modo sale de `RECALL_LLM_MODE`) y el
    pipeline de ingesta real."""
    gateway = LLMGateway()
    # El modo determina si los ids son reproducibles. `domain/` no lee la config:
    # la decisión se toma aquí, que es común a la API, el MCP y el seed.
    configure_deterministic_ids(gateway.mode.value in DETERMINISTIC_MODES)
    return RecallService(
        conn, gateway, ingest_pipeline=ingest, mcp_max_trust=settings.mcp_max_trust
    )


def seed_empty_database(
    conn: sqlite3.Connection, service: RecallService, settings: ApiSettings
) -> None:
    """Con `RECALL_SEED_ON_START=1`, siembra la BD solo si no tiene ningún commit.

    Es lo mismo que `recall-seed demo`, pero sobre la conexión ya abierta: el disco
    persistente del contenedor arranca vacío y el panel necesita el estado inicial.
    Una BD con commits no se toca nunca.
    """
    if not settings.seed_on_start or service.head() is not None:
        return
    logger.info("BD sin commits: sembrando el estado inicial de la demo")
    commit = seed_demo(conn)
    logger.info("BD sembrada (commit %s)", commit.id)


async def _sleep_tick(service: RecallService) -> None:
    """Una pasada del sueño en un hilo aparte. Un fallo se registra y el bucle sigue."""
    try:
        await asyncio.to_thread(service.sleep)
    except Exception:
        logger.exception("fallo en el ciclo de sueño periódico")


async def _sleep_loop(service: RecallService, interval_seconds: int) -> None:
    """Espera `interval_seconds` y ejecuta un tick, hasta que la cancelen."""
    while True:
        await asyncio.sleep(interval_seconds)
        await _sleep_tick(service)


def _start_sleep_task(service: RecallService, interval_seconds: int) -> asyncio.Task[None] | None:
    """Lanza la tarea periódica; con intervalo 0 o ausente no hay tarea."""
    if interval_seconds <= 0:
        return None
    logger.info("ciclo de sueño periódico cada %s s", interval_seconds)
    return asyncio.create_task(_sleep_loop(service, interval_seconds), name="recall-sleep")


async def _stop_sleep_task(task: asyncio.Task[None] | None) -> None:
    """Cancela la tarea periódica y espera a que termine."""
    if task is None:
        return
    task.cancel()
    with suppress(asyncio.CancelledError):
        await task


def create_app(
    conn: sqlite3.Connection | None = None, settings: ApiSettings | None = None
) -> FastAPI:
    """Factory testeable. Con `conn` usa esa conexión (ya migrada aquí); si no, abre
    `RECALL_DB_PATH` y migra en el lifespan, y cierra la conexión al apagar."""
    cfg = settings or get_api_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        own: ThreadLocalConnection | None = None
        if conn is None:
            # Una conexión por hilo del threadpool: sqlite3 no admite una compartida.
            own = ThreadLocalConnection(cfg.db_path)
            applied = migrate(cast(sqlite3.Connection, own))
            logger.info("BD %s lista (migraciones aplicadas: %s)", cfg.db_path, applied)
            app.state.service = build_service(cast(sqlite3.Connection, own), cfg)
            seed_empty_database(cast(sqlite3.Connection, own), app.state.service, cfg)
        app.state.sleep_task = _start_sleep_task(
            app.state.service, get_sleep_settings().sleep_interval_seconds
        )
        try:
            yield
        finally:
            await _stop_sleep_task(app.state.sleep_task)
            if own is not None:
                own.close()

    app = FastAPI(title="Recall API", version="0.1.0", lifespan=lifespan)
    if conn is not None:
        migrate(conn)
        app.state.service = build_service(conn, cfg)
        seed_empty_database(conn, app.state.service, cfg)
    app.state.api_settings = cfg
    app.state.rate_limiter = RateLimiter(cfg.rate_limit_per_min)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origin_list,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH"],
        allow_headers=["Content-Type", "Authorization"],
    )
    register_error_handlers(app)
    app.include_router(router)
    app.include_router(panel_router)
    app.include_router(recall_router)
    app.include_router(sleep_router)
    app.include_router(reingest_router)
    return app


def run() -> None:
    """Arranca uvicorn en `RECALL_API_HOST` y `PORT` (si existe) o `RECALL_API_PORT`."""
    logging.basicConfig(level=logging.INFO)
    cfg = get_api_settings()
    uvicorn.run(create_app(settings=cfg), host=cfg.api_host, port=cfg.effective_port)
