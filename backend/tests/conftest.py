"""Fixtures compartidos por toda la suite."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator

import pytest

from recall.llm import config as llm_config
from recall.llm.config import get_settings
from recall.store.db import connect, migrate

# Los valores por defecto del código ganan a la `.env` real: los tests no dependen de ella.
_HERMETIC_LLM_ENV = {
    "RECALL_LLM_PROVIDER": "anthropic",
    "RECALL_LLM_MODE": "live",
    "ANTHROPIC_API_KEY": "",
    "GEMINI_API_KEY": "",
    "RECALL_MODEL_MAIN": llm_config.DEFAULT_MODEL_MAIN,
    "RECALL_MODEL_FAST": llm_config.DEFAULT_MODEL_FAST,
    "RECALL_GEMINI_MODEL_MAIN": llm_config.DEFAULT_GEMINI_MODEL_MAIN,
    "RECALL_GEMINI_MODEL_FAST": llm_config.DEFAULT_GEMINI_MODEL_FAST,
    "RECALL_GEMINI_THINKING_LEVEL": "low",
}


@pytest.fixture(autouse=True)
def _hermetic_llm_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Fija proveedor, modo y claves del LLM para que la `.env` local no influya."""
    for name, value in _HERMETIC_LLM_ENV.items():
        monkeypatch.setenv(name, value)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def db() -> Iterator[sqlite3.Connection]:
    """BD SQLite en memoria, ya migrada y con el vocabulario inicial de predicados."""
    conn = connect(":memory:")
    migrate(conn)
    try:
        yield conn
    finally:
        conn.close()
