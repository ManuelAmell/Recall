"""Tarea periódica del ciclo de sueño en el lifespan de la API."""

import logging
import sqlite3
import threading
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from recall.api.main import _sleep_tick, create_app
from recall.api.settings import ApiSettings
from recall.sleep.config import get_sleep_settings

SETTINGS = ApiSettings(RECALL_DB_PATH=":memory:", _env_file=None)


@pytest.fixture(autouse=True)
def _hermetic_sleep_interval(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Aísla la `.env` local: intervalo 0 salvo que el test fije otro."""
    monkeypatch.setenv("RECALL_SLEEP_INTERVAL_SECONDS", "0")
    get_sleep_settings.cache_clear()
    yield
    get_sleep_settings.cache_clear()


class _FakeService:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.calls = 0
        self.threads: list[str] = []

    def sleep(self) -> None:
        self.calls += 1
        self.threads.append(threading.current_thread().name)
        if self.error is not None:
            raise self.error


def test_zero_interval_starts_no_task(db: sqlite3.Connection) -> None:
    app = create_app(conn=db, settings=SETTINGS)

    with TestClient(app):
        assert app.state.sleep_task is None


def test_positive_interval_starts_and_cancels_task(
    db: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("RECALL_SLEEP_INTERVAL_SECONDS", "60")
    get_sleep_settings.cache_clear()
    app = create_app(conn=db, settings=SETTINGS)

    with TestClient(app):
        task = app.state.sleep_task
        assert task is not None
        assert not task.done()

    assert task.cancelled()


async def test_tick_calls_sleep_once_in_a_worker_thread() -> None:
    service = _FakeService()

    await _sleep_tick(service)  # type: ignore[arg-type]

    assert service.calls == 1
    assert service.threads != [threading.current_thread().name]


async def test_tick_logs_errors_instead_of_silencing_them(
    caplog: pytest.LogCaptureFixture,
) -> None:
    service = _FakeService(error=RuntimeError("boom"))

    with caplog.at_level(logging.ERROR, logger="recall.api"):
        await _sleep_tick(service)  # type: ignore[arg-type]

    assert service.calls == 1
    assert any("sueño" in record.getMessage() for record in caplog.records)
