"""Reinicio de la demo (solo humano, solo con `RECALL_DEMO=1`).

Restaura el contenido de `demo/fixtures/demo.db` sobre la BD abierta con la API de
backup de SQLite: no se borran ni se sustituyen archivos, se copian páginas dentro de la
misma conexión. Es una restauración completa de la BD (como volver a la copia de la
demo), no un `DELETE` sobre tablas versionadas.
"""

import sqlite3
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from recall.llm.config import BACKEND_DIR, REPO_ROOT
from recall.store.db import connect, migrate, raw_connection

DEMO_DB_PATH: Path = REPO_ROOT / "demo" / "fixtures" / "demo.db"


class PanelSettings(BaseSettings):
    """Ajustes de las operaciones de panel."""

    model_config = SettingsConfigDict(
        env_file=(REPO_ROOT / ".env", BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        frozen=True,
    )

    demo: bool = Field(default=False, alias="RECALL_DEMO")
    demo_db_path: Path = DEMO_DB_PATH


def restore_fixture(conn: sqlite3.Connection, demo_db: Path) -> bool:
    """Copia `demo_db` sobre `conn` (backup API). Devuelve False si el fixture no existe."""
    if not demo_db.is_file():
        return False
    source = sqlite3.connect(f"{demo_db.resolve().as_uri()}?mode=ro", uri=True)
    try:
        source.backup(raw_connection(conn))
    finally:
        source.close()
    migrate(conn)
    return True


def restore_empty(conn: sqlite3.Connection) -> None:
    """Deja `conn` como una BD recién migrada (base para volver a ejecutar el seed)."""
    fresh = connect(":memory:")
    try:
        migrate(fresh)
        fresh.backup(raw_connection(conn))
    finally:
        fresh.close()


def database_file(conn: sqlite3.Connection) -> str | None:
    """Ruta del archivo de la BD principal, o None si está en memoria."""
    for row in conn.execute("PRAGMA database_list").fetchall():
        if row[1] == "main":
            return str(row[2]) or None
    return None
