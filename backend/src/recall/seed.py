"""CLI `recall-seed`: prepara la BD. De momento `demo` solo migra y crea un commit `seed`."""

import argparse
import logging
import sys

from recall.api.settings import get_api_settings
from recall.service import RecallService
from recall.store.db import connect, migrate

logger = logging.getLogger("recall.seed")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="recall-seed", description="Carga datos en Recall.")
    parser.add_argument("dataset", choices=["demo"], help="conjunto de datos a cargar")
    parser.add_argument("--db", default=None, help="ruta de la BD (por defecto RECALL_DB_PATH)")
    return parser


def main(argv: list[str] | None = None) -> int:
    """Migra la BD y crea un commit `seed` vacío. Imprime el id del commit."""
    logging.basicConfig(level=logging.INFO)
    args = _parser().parse_args(argv)
    db_path = args.db or get_api_settings().db_path
    conn = connect(db_path)
    try:
        applied = migrate(conn)
        logger.info("BD %s migrada (aplicadas: %s)", db_path, applied)
        seed_commit = RecallService(conn).seed(message=f"seed: {args.dataset}")
    finally:
        conn.close()
    print(seed_commit.id)
    return 0


if __name__ == "__main__":
    sys.exit(main())
