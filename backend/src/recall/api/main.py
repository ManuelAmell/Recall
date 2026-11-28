"""App FastAPI de Recall. Entrypoint `recall-api` → `run()`."""

import logging
import sqlite3
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from recall.api.errors import register_error_handlers
from recall.api.panel_routes import panel_router
from recall.api.routes import router
from recall.api.routes_recall import router as recall_router
from recall.api.routes_reingest import router as reingest_router
from recall.api.routes_sleep import router as sleep_router
from recall.api.settings import ApiSettings, get_api_settings
from recall.llm.gateway import LLMGateway
from recall.pipeline import ingest
from recall.service import RecallService
from recall.store.db import connect, migrate

logger = logging.getLogger("recall.api")


def build_service(conn: sqlite3.Connection, settings: ApiSettings) -> RecallService:
    """Crea el servicio con su gateway LLM (el modo sale de `RECALL_LLM_MODE`) y el
    pipeline de ingesta real."""
    return RecallService(
        conn, LLMGateway(), ingest_pipeline=ingest, mcp_max_trust=settings.mcp_max_trust
    )


def create_app(
    conn: sqlite3.Connection | None = None, settings: ApiSettings | None = None
) -> FastAPI:
    """Factory testeable. Con `conn` usa esa conexión (ya migrada aquí); si no, abre
    `RECALL_DB_PATH` y migra en el lifespan, y cierra la conexión al apagar."""
    cfg = settings or get_api_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if conn is not None:
            yield
            return
        own = connect(cfg.db_path)
        try:
            applied = migrate(own)
            logger.info("BD %s lista (migraciones aplicadas: %s)", cfg.db_path, applied)
            app.state.service = build_service(own, cfg)
            yield
        finally:
            own.close()

    app = FastAPI(title="Recall API", version="0.1.0", lifespan=lifespan)
    if conn is not None:
        migrate(conn)
        app.state.service = build_service(conn, cfg)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origin_list,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH"],
        allow_headers=["Content-Type"],
    )
    register_error_handlers(app)
    app.include_router(router)
    app.include_router(panel_router)
    app.include_router(recall_router)
    app.include_router(sleep_router)
    app.include_router(reingest_router)
    return app


def run() -> None:
    """Arranca uvicorn en `RECALL_API_HOST:RECALL_API_PORT` (127.0.0.1:8000 por defecto)."""
    logging.basicConfig(level=logging.INFO)
    cfg = get_api_settings()
    uvicorn.run(create_app(settings=cfg), host=cfg.api_host, port=cfg.api_port)
