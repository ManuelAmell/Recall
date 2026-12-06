"""Fecha `now` de los prompts: fija en `record`/`replay` para que la caché no caduque."""

import pytest
from pydantic import ValidationError

from recall.llm import config
from recall.llm.config import DEMO_CACHE_DATE, LLMMode, Settings
from recall.llm.gateway import LLMGateway

REAL_NOW = "2030-01-01T12:00:00.000000Z"


@pytest.fixture(autouse=True)
def clock(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("RECALL_FIXED_DATE", raising=False)
    monkeypatch.setattr(config, "utc_now_iso", lambda: REAL_NOW)


def _today(mode: LLMMode, **env: str) -> str:
    return LLMGateway(settings=Settings(_env_file=None, **env), mode=mode).today()


@pytest.mark.parametrize("mode", [LLMMode.LIVE, LLMMode.OLLAMA])
def test_live_modes_use_the_real_date(mode: LLMMode) -> None:
    assert _today(mode) == "2030-01-01"


@pytest.mark.parametrize("mode", [LLMMode.RECORD, LLMMode.REPLAY])
def test_cached_modes_default_to_the_demo_cache_date(mode: LLMMode) -> None:
    assert DEMO_CACHE_DATE.isoformat() == "2026-11-28"
    assert _today(mode) == "2026-11-28"


@pytest.mark.parametrize("mode", list(LLMMode))
def test_fixed_date_wins_in_every_mode(mode: LLMMode) -> None:
    assert _today(mode, RECALL_FIXED_DATE="2027-03-04") == "2027-03-04"


def test_empty_fixed_date_counts_as_unset() -> None:
    assert _today(LLMMode.LIVE, RECALL_FIXED_DATE="") == "2030-01-01"


def test_invalid_fixed_date_is_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, RECALL_FIXED_DATE="ayer")
