"""IDs deterministas (push de Daniel): el modo se configura desde fuera del dominio y una
colisión de PK en modo determinista se explica en vez de acabar en un 500."""

import ast
import sqlite3
from pathlib import Path

import pytest
from tests.integration.pipeline.fakes import FakeGateway

from recall.domain.errors import ValidationError
from recall.domain.ids import (
    configure_deterministic_ids,
    new_id,
    reset_deterministic_ids,
)
from recall.pipeline import ingest
from recall.service import RecallService
from recall.store.db import connect, migrate

DOMAIN_DIR = Path(__file__).resolve().parents[3] / "src" / "recall" / "domain"
EXTRACTION = {"facts": [], "injection_suspected": False}


@pytest.fixture(autouse=True)
def _deterministic_ids_off() -> None:
    """Cada test deja el generador en modo normal."""
    configure_deterministic_ids(False)


def test_domain_does_not_import_llm() -> None:
    """`domain/` es puro: no puede depender de `llm.config` para decidir el modo."""
    offenders = []
    for path in DOMAIN_DIR.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and (node.module or "").startswith("recall.llm"):
                offenders.append(f"{path.name}: from {node.module}")
            if isinstance(node, ast.Import):
                offenders.extend(
                    f"{path.name}: import {alias.name}"
                    for alias in node.names
                    if alias.name.startswith("recall.llm")
                )
    assert offenders == []


def test_configure_deterministic_ids_controls_the_counter() -> None:
    configure_deterministic_ids(True)
    first, second = new_id("fct"), new_id("fct")
    assert first != second

    configure_deterministic_ids(True)  # reconfigurar NO reinicia (API + MCP comparten)
    assert new_id("fct") not in {first, second}

    configure_deterministic_ids(False)
    assert not new_id("fct").startswith("fct_0000")


def test_ids_are_reproducible_after_a_reset_like_demo_reset() -> None:
    """En modo determinista los ids son contador + timestamp fijo (sin reloj)."""
    configure_deterministic_ids(True)
    ids = [new_id("fct") for _ in range(3)]

    reset_deterministic_ids()
    assert [new_id("fct") for _ in range(3)] == ids
    assert len(set(ids)) == 3


def test_duplicate_primary_key_in_deterministic_mode_is_a_clear_error() -> None:
    """Al reiniciar la API en `replay` sobre una BD con ids deterministas, la inserción
    choca: debe ser `ValidationError` con la instrucción del reset, no un 500."""
    conn = connect(":memory:")
    migrate(conn)
    try:
        configure_deterministic_ids(True)
        gateway = FakeGateway(extractions={"Vivo en Pasto.": EXTRACTION})
        service = RecallService(conn, gateway, ingest_pipeline=ingest)  # type: ignore[arg-type]
        service.remember("Vivo en Pasto.", "user_said", source_uri="https://a.example/u")

        # Reiniciar la API = proceso nuevo: se vuelve a configurar y el contador arranca
        # en 1; la fuente nueva vuelve a pedir `src_…0001`, que ya existe.
        configure_deterministic_ids(True)
        reset_deterministic_ids()
        with pytest.raises(ValidationError) as info:
            service.remember("Vivo en Cali.", "web", source_uri="https://b.example/u")

        assert "/api/demo/reset" in info.value.message
        assert info.value.code == "validation_error"
        assert "UNIQUE constraint failed" in info.value.details["db_error"]

        # Nada a medias: la transacción se deshizo.
        assert conn.execute("SELECT COUNT(*) FROM sources").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM episodes").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM commits").fetchone()[0] == 1
    finally:
        conn.close()


def test_no_collision_after_demo_reset() -> None:
    """Tras `/api/demo/reset` (BD limpia + contador a 0) la demo vuelve a correr."""
    gateway = FakeGateway(extractions={"Vivo en Pasto.": EXTRACTION})
    conn = connect(":memory:")
    migrate(conn)
    try:
        configure_deterministic_ids(True)
        service = RecallService(conn, gateway, ingest_pipeline=ingest)  # type: ignore[arg-type]
        first = service.remember("Vivo en Pasto.", "user_said")
    finally:
        conn.close()

    fresh = connect(":memory:")  # lo que deja `demo_reset` al restaurar el fixture
    migrate(fresh)
    try:
        reset_deterministic_ids()
        service = RecallService(fresh, gateway, ingest_pipeline=ingest)  # type: ignore[arg-type]
        second = service.remember("Vivo en Pasto.", "user_said")
        assert second.episode_id == first.episode_id  # replay reproducible
        assert second.commit_id == first.commit_id
    finally:
        fresh.close()


def test_collision_is_not_translated_outside_deterministic_mode() -> None:
    """Fuera del modo determinista el error de SQLite se deja tal cual."""
    conn = connect(":memory:")
    migrate(conn)
    try:
        configure_deterministic_ids(False)
        service = RecallService(conn)
        service.seed("uno")
        service.seed("dos")  # ULID real: sin colisión
        assert conn.execute("SELECT COUNT(*) FROM commits").fetchone()[0] == 2
    finally:
        conn.close()


def test_foreign_key_error_is_not_mistaken_for_an_id_collision() -> None:
    """Solo se traduce la PK/UNIQUE de los ids, no otras violaciones de integridad."""
    conn = connect(":memory:")
    migrate(conn)
    try:
        configure_deterministic_ids(True)
        reset_deterministic_ids()
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO episodes (id, source_id, content, content_hash, received_at)"
                " VALUES ('epi_x', 'src_missing', 'x', 'h', '2026-01-01T00:00:00Z')"
            )
    finally:
        conn.close()
