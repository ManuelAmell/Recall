"""Transporte Gemini sin internet: `httpx.post` sustituido por respuestas falsas."""

import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from recall.llm.config import LLMProvider, Settings
from recall.llm.errors import LLMUnavailableError
from recall.llm.gateway import LLMGateway
from recall.llm.gemini import generate_json
from recall.llm.schemas import ExtractionResult, SleepResult

FIXTURE = Path(__file__).resolve().parents[2] / "fixtures" / "llm" / "extract_facts_simple.json"
KEY = "clave-de-prueba"
MESSAGES = [{"role": "user", "content": "hola"}]


def _ok(url: str, text: str = '{"a": 1}') -> httpx.Response:
    return httpx.Response(
        200,
        request=httpx.Request("POST", url),
        json={"candidates": [{"content": {"parts": [{"text": text}]}}]},
    )


def _status(url: str, code: int, google_status: str) -> httpx.Response:
    body = {"error": {"code": code, "status": google_status, "message": "detalle-privado"}}
    return httpx.Response(code, request=httpx.Request("POST", url), json=body)


class _Script:
    """Sustituto de `httpx.post` que responde en orden y guarda las llamadas."""

    def __init__(self, *answers: Any) -> None:
        self.answers = list(answers)
        self.calls: list[dict[str, Any]] = []

    def __call__(self, url: str, **kwargs: Any) -> httpx.Response:
        self.calls.append({"url": url, **kwargs})
        answer = self.answers[len(self.calls) - 1]
        if isinstance(answer, Exception):
            raise answer
        return answer(url)


def _call(**kwargs: Any) -> tuple[str, str, int, int]:
    waits: list[float] = kwargs.pop("waits", [])
    return generate_json(
        api_key=KEY,
        model="gemini-x",
        system="sys",
        messages=MESSAGES,
        schema=SleepResult,
        max_tokens=100,
        sleep=waits.append,
        **kwargs,
    )


def test_thinking_level_is_sent_only_when_set(monkeypatch: pytest.MonkeyPatch) -> None:
    script = _Script(_ok, _ok)
    monkeypatch.setattr(httpx, "post", script)
    _call(thinking_level="low")
    _call(thinking_level=None)
    configs = [call["json"]["generationConfig"] for call in script.calls]
    assert configs[0]["thinkingConfig"] == {"thinkingLevel": "low"}
    assert "thinkingConfig" not in configs[1]
    assert script.calls[0]["timeout"] == 60.0
    assert KEY not in script.calls[0]["url"]


def test_overloaded_model_is_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    waits: list[float] = []
    script = _Script(lambda u: _status(u, 503, "UNAVAILABLE"), _ok)
    monkeypatch.setattr(httpx, "post", script)
    text, *_ = _call(waits=waits)
    assert text == '{"a": 1}'
    assert waits == [2.0]


def test_quota_is_retried_then_reports_google_status(monkeypatch: pytest.MonkeyPatch) -> None:
    waits: list[float] = []
    script = _Script(*([lambda u: _status(u, 429, "RESOURCE_EXHAUSTED")] * 4))
    monkeypatch.setattr(httpx, "post", script)
    with pytest.raises(LLMUnavailableError) as info:
        _call(waits=waits)
    assert len(script.calls) == 4
    assert waits == [15.0, 30.0, 60.0]
    assert "RESOURCE_EXHAUSTED" in info.value.message
    assert "detalle-privado" not in str(info.value)
    assert isinstance(info.value.__cause__, httpx.HTTPStatusError)


def test_quota_is_retried_until_success(monkeypatch: pytest.MonkeyPatch) -> None:
    waits: list[float] = []
    script = _Script(lambda u: _status(u, 429, "RESOURCE_EXHAUSTED"), _ok)
    monkeypatch.setattr(httpx, "post", script)
    text, *_ = _call(waits=waits)
    assert text == '{"a": 1}'
    assert waits == [15.0]
    assert len(script.calls) == 2


def test_retries_exhausted_raise_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    busy = lambda u: _status(u, 503, "UNAVAILABLE")  # noqa: E731
    monkeypatch.setattr(httpx, "post", _Script(busy, busy, busy))
    with pytest.raises(LLMUnavailableError, match="503"):
        _call()


@pytest.mark.parametrize(
    "error", [httpx.ReadTimeout("lento"), httpx.ConnectError("sin red")], ids=["timeout", "red"]
)
def test_network_errors_keep_cause(monkeypatch: pytest.MonkeyPatch, error: Exception) -> None:
    monkeypatch.setattr(httpx, "post", _Script(error))
    with pytest.raises(LLMUnavailableError) as info:
        _call()
    assert info.value.__cause__ is error


def test_anthropic_model_names_do_not_leak_into_gemini(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    settings = Settings(
        RECALL_LLM_PROVIDER="gemini",
        GEMINI_API_KEY=KEY,
        RECALL_MODEL_MAIN="claude-sonnet-5-5",
        RECALL_MODEL_FAST="claude-haiku-5-5",
        RECALL_GEMINI_MODEL_MAIN="gemini-main",
        RECALL_GEMINI_MODEL_FAST="gemini-fast",
        RECALL_REPLAY_DIR=tmp_path,
        _env_file=None,
    )
    gateway = LLMGateway(settings)
    assert (gateway.model_main, gateway.model_fast) == ("gemini-main", "gemini-fast")
    script = _Script(lambda u: _ok(u, json.dumps(fixture["response"])))
    monkeypatch.setattr(httpx, "post", script)
    gateway.complete_json("extract_facts", fixture["variables"], ExtractionResult)
    assert script.calls[0]["url"].endswith("/gemini-main:generateContent")


def test_gemini_settings_defaults() -> None:
    settings = Settings(_env_file=None)
    assert settings.llm_provider is LLMProvider.ANTHROPIC
    assert settings.gemini_thinking_level == "low"
    assert Settings(RECALL_GEMINI_THINKING_LEVEL="", _env_file=None).gemini_thinking_level is None
