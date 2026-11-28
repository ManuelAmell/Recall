"""Entrypoint `recall-mcp` → `run()`: servidor MCP de Recall por stdio.

Usa la misma BD (`RECALL_DB_PATH`) y el mismo `build_service` que la API, así el panel ve
en vivo lo que escribe el agente. Por stdio, stdout es el canal del protocolo: nada de
`print`; los logs van a stderr.
"""

import logging
import sqlite3
import sys
from typing import cast

from mcp.server.mcpserver import MCPServer

from recall.api.main import build_service
from recall.api.settings import ApiSettings, get_api_settings
from recall.mcp.tools import create_server
from recall.store.db import ThreadLocalConnection, migrate

logger = logging.getLogger("recall.mcp")


def build_server(settings: ApiSettings | None = None) -> tuple[MCPServer, sqlite3.Connection]:
    """Abre y migra la BD, crea el servicio (gateway y pipeline reales) y el servidor."""
    cfg = settings or get_api_settings()
    # Una conexión por hilo: las herramientas síncronas corren en el threadpool.
    conn = cast(sqlite3.Connection, ThreadLocalConnection(cfg.db_path))
    applied = migrate(conn)
    logger.info("BD %s lista (migraciones aplicadas: %s)", cfg.db_path, applied)
    return create_server(build_service(conn, cfg)), conn


def run() -> None:
    """Arranca el servidor MCP por stdio."""
    logging.basicConfig(level=logging.INFO, stream=sys.stderr)
    server, conn = build_server()
    try:
        server.run("stdio")
    finally:
        conn.close()
