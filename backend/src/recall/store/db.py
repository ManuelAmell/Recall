"""Conexión a SQLite, migraciones y transacciones.

La conexión se abre en modo autocommit (``isolation_level=None``): cada sentencia
suelta se confirma sola y las escrituras compuestas se agrupan con ``transaction``.
"""

from __future__ import annotations

import os
import re
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

DEFAULT_DB_PATH = "./data/recall.db"
MIGRATIONS_DIR = Path(__file__).parent / "migrations"
_PRAGMA_RE = re.compile(r"^\s*PRAGMA\b[^;]*;\s*$", re.MULTILINE | re.IGNORECASE)


def default_db_path() -> Path:
    """Ruta de la BD según ``RECALL_DB_PATH`` (por defecto ``./data/recall.db``)."""
    return Path(os.environ.get("RECALL_DB_PATH", DEFAULT_DB_PATH))


def connect(path: str | Path | None = None) -> sqlite3.Connection:
    """Abre una conexión configurada (Row, foreign keys y WAL si es archivo).

    ``path=None`` usa ``default_db_path()``. ``":memory:"`` crea una BD en memoria.
    """
    target = default_db_path() if path is None else path
    in_memory = str(target) == ":memory:"
    if not in_memory:
        Path(target).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), check_same_thread=False, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    if not in_memory:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA busy_timeout = 5000")
    return conn


class ThreadLocalConnection:
    """Conexión SQLite por hilo para servidores con threadpool (API, MCP).

    El módulo ``sqlite3`` no admite el uso concurrente de una misma conexión: con una
    sola compartida, las lecturas en paralelo fallan (``InterfaceError``) o devuelven
    filas mezcladas. Esta envoltura delega por ``__getattr__`` en una conexión propia
    de cada hilo, abierta perezosamente con ``connect(path)`` (WAL + busy_timeout).
    Con ``":memory:"`` cada conexión sería una BD distinta, así que se usa una única
    conexión compartida (solo tests). Las escrituras siguen serializadas por
    ``RecallService._write_lock``.
    """

    def __init__(self, path: str | Path | None = None) -> None:
        target = default_db_path() if path is None else path
        self._path = target
        self._lock = threading.Lock()
        self._shared = connect(target) if str(target) == ":memory:" else None
        self._by_thread: dict[int, sqlite3.Connection] = {}
        self._closed = False

    @property
    def raw(self) -> sqlite3.Connection:
        """La ``sqlite3.Connection`` real del hilo actual (para ``backup`` y similares)."""
        if self._shared is not None:
            return self._shared
        ident = threading.get_ident()
        with self._lock:
            if self._closed:
                raise sqlite3.ProgrammingError("Cannot operate on a closed database.")
            conn = self._by_thread.get(ident)
            if conn is None:
                conn = connect(self._path)
                self._by_thread[ident] = conn
            return conn

    def __getattr__(self, name: str) -> Any:
        if name.startswith("_"):
            raise AttributeError(name)
        return getattr(self.raw, name)

    def close(self) -> None:
        """Cierra todas las conexiones abiertas (de cualquier hilo)."""
        with self._lock:
            self._closed = True
            conns = list(self._by_thread.values())
            self._by_thread = {}
        if self._shared is not None:
            self._shared.close()
        for conn in conns:
            conn.close()


def raw_connection(conn: sqlite3.Connection | ThreadLocalConnection) -> sqlite3.Connection:
    """Devuelve la ``sqlite3.Connection`` real (las APIs en C como ``backup`` la exigen)."""
    return conn.raw if isinstance(conn, ThreadLocalConnection) else conn


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """Agrupa escrituras en una transacción (BEGIN/COMMIT, ROLLBACK si falla).

    Es reentrante: si ya hay una transacción abierta, se une a ella sin confirmar.
    """
    if conn.in_transaction:
        yield conn
        return
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")


def _migration_files() -> list[tuple[int, Path]]:
    files: list[tuple[int, Path]] = []
    for sql_file in sorted(MIGRATIONS_DIR.glob("*.sql")):
        version = int(sql_file.name.split("_", 1)[0])
        files.append((version, sql_file))
    return files


def applied_versions(conn: sqlite3.Connection) -> set[int]:
    """Versiones de migración ya aplicadas."""
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_version ("
        " version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)"
    )
    rows = conn.execute("SELECT version FROM schema_version").fetchall()
    return {int(row["version"]) for row in rows}


def migrate(conn: sqlite3.Connection) -> list[int]:
    """Aplica las migraciones pendientes (idempotente). Devuelve las aplicadas ahora."""
    done = applied_versions(conn)
    applied: list[int] = []
    for version, sql_file in _migration_files():
        if version in done:
            continue
        # Los PRAGMA los fija connect(): journal_mode no se puede cambiar dentro de BEGIN.
        body = _PRAGMA_RE.sub("", sql_file.read_text(encoding="utf-8"))
        try:
            conn.executescript(f"BEGIN;\n{body}")
            conn.execute(
                "INSERT INTO schema_version (version, applied_at) VALUES (?, ?)",
                (version, datetime.now(UTC).isoformat()),
            )
            conn.execute("COMMIT")
        except sqlite3.Error:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        applied.append(version)
    return applied
