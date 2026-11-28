"""CLI `recall-seed`: crea la BD de la demo con su estado inicial (sin LLM).

    recall-seed demo [--db PATH] [--force]

Migra la BD y aplica UN commit `seed` (ver `recall.demo_data`). Si la BD ya tiene
commits, falla salvo `--force`, que borra el archivo (y sus -wal/-shm) y lo recrea.
Cuando el archivo es nuevo, lo deja autocontenido (checkpoint + `journal_mode=DELETE`)
para poder versionarlo y copiarlo, p. ej. `demo/fixtures/demo.db`.
"""

import argparse
import logging
import sqlite3
import sys
from pathlib import Path

from recall.api.settings import get_api_settings
from recall.demo_data import seed_demo
from recall.domain.ids import DETERMINISTIC_MODES, configure_deterministic_ids
from recall.llm.config import get_settings
from recall.store.db import connect, migrate

logger = logging.getLogger("recall.seed")

EXIT_OK = 0
EXIT_ALREADY_SEEDED = 1
_SIDECARS = ("-wal", "-shm", "-journal")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="recall-seed", description="Carga datos en Recall.")
    parser.add_argument("dataset", choices=["demo"], help="conjunto de datos a cargar")
    parser.add_argument("--db", default=None, help="ruta de la BD (por defecto RECALL_DB_PATH)")
    parser.add_argument(
        "--force", action="store_true", help="borra la BD existente y la crea de nuevo"
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """Crea el estado inicial de la demo. Imprime el id del commit `seed`."""
    logging.basicConfig(level=logging.INFO)
    args = _parser().parse_args(argv)
    db_path = Path(args.db) if args.db else Path(get_api_settings().db_path)
    # El seed también genera ids: en `record`/`replay` deben ser reproducibles.
    configure_deterministic_ids(get_settings().llm_mode.value in DETERMINISTIC_MODES)
    if args.force:
        _remove_database(db_path)
    if _has_commits(db_path):
        print(
            f"recall-seed: la BD {db_path} ya tiene commits; usa --force para recrearla",
            file=sys.stderr,
        )
        return EXIT_ALREADY_SEEDED
    fresh = not db_path.exists()
    conn = connect(db_path)
    try:
        applied = migrate(conn)
        logger.info("BD %s migrada (aplicadas: %s)", db_path, applied)
        seed_commit = seed_demo(conn)
        if fresh:
            _make_portable(conn)
    finally:
        conn.close()
    print(seed_commit.id)
    return EXIT_OK


def _has_commits(db_path: Path) -> bool:
    """¿La BD ya tiene commits? Se mira en solo lectura para no tocar el archivo
    (`connect` lo pasaría a WAL) cuando el seed se va a rechazar."""
    if not db_path.is_file():
        return False
    ro = sqlite3.connect(f"{db_path.resolve().as_uri()}?mode=ro", uri=True)
    try:
        table = ro.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'commits'"
        ).fetchone()
        return (
            table is not None and ro.execute("SELECT 1 FROM commits LIMIT 1").fetchone() is not None
        )
    finally:
        ro.close()


def _remove_database(db_path: Path) -> None:
    """Borra el archivo de la BD y sus archivos auxiliares (solo con `--force`)."""
    for path in (db_path, *(Path(f"{db_path}{suffix}") for suffix in _SIDECARS)):
        if path.exists():
            path.unlink()
            logger.info("borrado %s", path)


def _make_portable(conn: sqlite3.Connection) -> None:
    """Vuelca el WAL al archivo principal y sale de WAL: no quedan -wal ni -shm."""
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    conn.execute("PRAGMA journal_mode = DELETE")


if __name__ == "__main__":
    sys.exit(main())
