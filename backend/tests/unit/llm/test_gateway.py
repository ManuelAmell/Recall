"""Gateway LLM sin internet: replay con fixture, record con cliente fake y reintento."""

import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import anthropic
import httpx
import pytest

from recall.llm.config import LLMMode, Settings
from recall.llm.errors import LLMOutputError, LLMUnavailableError, ReplayMissError
from recall.llm.gateway import LLMGateway, cache_key, extract_json
from recall.llm.prompts import load_prompt
from recall.llm.schemas import ExtractionResult, SleepResult

FIXTURE = Path(__file__).resolve().parents[2] / "fixtures" / "llm" / "extract_facts_simple.json"


@dataclass(frozen=True)
class _Block:
    text: str
    type: str = "text"


@dataclass(frozen=True)
class _Usage:
    input_tokens: int
    output_tokens: int


@dataclass(frozen=True)
class _Response:
    content: list[Any]
    usage: _Usage
    model: str
    stop_reason: str = "end_turn"


@dataclass
class _FakeMessages:
    replies: list[str]
    calls: list[dict[str, Any]] = field(default_factory=list)

    def create(self, **kwargs: Any) -> _Response:
        self.calls.append(kwargs)
        text = self.replies[len(self.calls) - 1]
        thinking = _Block(text="", type="thinking")
        return _Response([thinking, _Block(text)], _Usage(100, 20), kwargs["model"])


@dataclass
class _FakeClient:
    messages: _FakeMessages


def _settings(tmp_path: Path) -> Settings:
    return Settings(
        ANTHROPIC_API_KEY=None,
        RECALL_LLM_MODE="live",
        RECALL_REPLAY_DIR=str(tmp_path),
        _env_file=None,
    )


def _fixture() -> dict[str, Any]:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def _fake(replies: list[str]) -> _FakeClient:
    return _FakeClient(_FakeMessages(replies))


def test_settings_defaults_and_replay_dir_resolution(tmp_path: Path) -> None:
    settings = Settings(RECALL_REPLAY_DIR="../demo/fixtures/llm-cache", _env_file=None)
    assert settings.model_main == "claude-sonnet-5-5"
    assert settings.model_fast == "claude-haiku-5-5"
    assert settings.replay_dir.is_absolute()
    assert settings.replay_dir.parts[-3:] == ("demo", "fixtures", "llm-cache")
    assert (settings.replay_dir.parents[2] / "AGENTS.md").is_file()


def test_replay_reads_hand_recorded_fixture(tmp_path: Path) -> None:
    fixture = _fixture()
    gateway = LLMGateway(_settings(tmp_path), mode=LLMMode.REPLAY)
    prompt = load_prompt("extract_facts")
    key = cache_key(fixture["model"], prompt.system, prompt.render_user(**fixture["variables"]))
    shutil.copy(FIXTURE, tmp_path / f"{key}.json")

    result = gateway.complete_json("extract_facts", fixture["variables"], ExtractionResult)

    assert result.cached is True
    assert result.model == "claude-sonnet-5-5"
    assert result.input_tokens == 812
    assert result.data.facts[0].object == "Bogotá"
    assert result.data.facts[0].valid_from == "2026-06-02"


def test_replay_missing_key_raises_clear_error(tmp_path: Path) -> None:
    gateway = LLMGateway(_settings(tmp_path), mode=LLMMode.REPLAY)
    with pytest.raises(ReplayMissError) as info:
        gateway.complete_json("extract_facts", _fixture()["variables"], ExtractionResult)
    assert info.value.details["key"] in info.value.message
    assert isinstance(info.value, LLMUnavailableError)


def test_record_calls_client_and_writes_cache_file(tmp_path: Path) -> None:
    fixture = _fixture()
    reply = "```json\n" + json.dumps(fixture["response"], ensure_ascii=False) + "\n```"
    client = _fake([reply])
    gateway = LLMGateway(_settings(tmp_path), client=client, mode=LLMMode.RECORD)

    result = gateway.complete_json("extract_facts", fixture["variables"], ExtractionResult)

    assert result.cached is False
    assert result.data.facts[0].predicate == "lives_in"
    call = client.messages.calls[0]
    assert call["model"] == "claude-sonnet-5-5"
    assert "temperature" not in call
    files = list(tmp_path.glob("*.json"))
    assert len(files) == 1
    record = json.loads(files[0].read_text(encoding="utf-8"))
    assert files[0].stem == record["key"]
    assert record["response"] == fixture["response"]

    replayed = LLMGateway(_settings(tmp_path), mode=LLMMode.REPLAY).complete_json(
        "extract_facts", fixture["variables"], ExtractionResult
    )
    assert replayed.cached is True
    assert replayed.data == result.data


def test_invalid_json_retries_once_with_error(tmp_path: Path) -> None:
    fixture = _fixture()
    client = _fake(["no es json", json.dumps(fixture["response"])])
    gateway = LLMGateway(_settings(tmp_path), client=client)

    result = gateway.complete_json("extract_facts", fixture["variables"], ExtractionResult)

    assert len(client.messages.calls) == 2
    retry_messages = client.messages.calls[1]["messages"]
    assert [m["role"] for m in retry_messages] == ["user", "assistant", "user"]
    assert "Error de validación" in retry_messages[2]["content"]
    assert result.input_tokens == 200
    assert list(tmp_path.iterdir()) == []  # live no escribe caché


def test_invalid_twice_raises_output_error(tmp_path: Path) -> None:
    client = _fake(['{"facts": "mal"}', '{"facts": [{"subject": 1}]}'])
    gateway = LLMGateway(_settings(tmp_path), client=client)
    with pytest.raises(LLMOutputError):
        gateway.complete_json("extract_facts", _fixture()["variables"], ExtractionResult)
    assert len(client.messages.calls) == 2


def test_sleep_cycle_uses_fast_model_by_default(tmp_path: Path) -> None:
    client = _fake(['{"merges": [], "rejected_merges": [], "summaries": []}'])
    gateway = LLMGateway(_settings(tmp_path), client=client)
    result = gateway.complete_json(
        "sleep_cycle", {"clusters_json": "[]", "entities_json": "[]"}, SleepResult
    )
    assert result.model == "claude-haiku-5-5"


def test_api_errors_become_llm_unavailable(tmp_path: Path) -> None:
    class _Failing:
        def create(self, **_: Any) -> Any:
            request = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
            raise anthropic.APIConnectionError(request=request)

    gateway = LLMGateway(_settings(tmp_path), client=_FakeClient(_Failing()))  # type: ignore[arg-type]
    with pytest.raises(LLMUnavailableError):
        gateway.complete_json("extract_facts", _fixture()["variables"], ExtractionResult)


def test_ollama_mode_not_implemented(tmp_path: Path) -> None:
    gateway = LLMGateway(_settings(tmp_path), mode=LLMMode.OLLAMA)
    with pytest.raises(NotImplementedError):
        gateway.complete_json("extract_facts", _fixture()["variables"], ExtractionResult)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ('{"a": 1}', {"a": 1}),
        ('```json\n{"a": 1}\n```', {"a": 1}),
        ('Aquí está:\n{"a": {"b": 2}}\nListo.', {"a": {"b": 2}}),
    ],
)
def test_extract_json_variants(text: str, expected: dict[str, Any]) -> None:
    assert extract_json(text) == expected


def test_schema_accepts_null_as_string() -> None:
    data = _fixture()["response"]
    data["facts"][0]["object_type"] = "null"
    data["injection_evidence"] = "null"
    result = ExtractionResult.model_validate(data)
    assert result.facts[0].object_type is None
    assert result.injection_evidence is None


@pytest.mark.parametrize("mode", [LLMMode.LIVE, LLMMode.RECORD])
def test_missing_api_key_raises_unavailable_before_sdk(
    tmp_path: Path, mode: LLMMode, monkeypatch: pytest.MonkeyPatch
) -> None:
    def _sdk_must_not_be_called(**_: Any) -> Any:
        raise AssertionError("no debe crearse el cliente del SDK sin API key")

    monkeypatch.setattr(anthropic, "Anthropic", _sdk_must_not_be_called)
    gateway = LLMGateway(_settings(tmp_path), mode=mode)
    with pytest.raises(LLMUnavailableError, match="ANTHROPIC_API_KEY no configurada"):
        gateway.complete_json("extract_facts", _fixture()["variables"], ExtractionResult)


def test_non_anthropic_client_errors_become_llm_unavailable_with_cause(tmp_path: Path) -> None:
    original = TypeError("Could not resolve authentication method")

    class _Broken:
        def create(self, **_: Any) -> Any:
            raise original

    gateway = LLMGateway(_settings(tmp_path), client=_FakeClient(_Broken()))  # type: ignore[arg-type]
    with pytest.raises(LLMUnavailableError) as info:
        gateway.complete_json("extract_facts", _fixture()["variables"], ExtractionResult)
    assert info.value.__cause__ is original
    assert "TypeError" in str(info.value)


def test_gemini_record_and_replay(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    fixture = _fixture()
    settings = Settings(
        RECALL_LLM_PROVIDER="gemini",
        GEMINI_API_KEY="test-gemini-key",
        RECALL_REPLAY_DIR=tmp_path,
        _env_file=None,
    )
    assert LLMGateway(settings).model_main == "gemini-3.5-flash-lite"

    def post(url: str, **kwargs: Any) -> httpx.Response:
        assert url.endswith("/gemini-3.5-flash-lite:generateContent")
        assert kwargs["headers"] == {"x-goog-api-key": "test-gemini-key"}
        assert kwargs["json"]["generationConfig"]["responseJsonSchema"] == (
            ExtractionResult.model_json_schema()
        )
        request = httpx.Request("POST", url)
        return httpx.Response(
            200,
            request=request,
            json={
                "candidates": [{"content": {"parts": [{"text": json.dumps(fixture["response"])}]}}],
                "usageMetadata": {
                    "promptTokenCount": 90,
                    "candidatesTokenCount": 15,
                    "thoughtsTokenCount": 5,
                },
            },
        )

    monkeypatch.setattr(httpx, "post", post)
    recorded = LLMGateway(settings, mode=LLMMode.RECORD).complete_json(
        "extract_facts", fixture["variables"], ExtractionResult
    )
    assert recorded.data.facts[0].object == "Bogotá"
    assert (recorded.input_tokens, recorded.output_tokens, recorded.cached) == (90, 20, False)

    def unexpected_post(*args: Any, **kwargs: Any) -> httpx.Response:
        pytest.fail("replay no debe hacer peticiones de red")

    monkeypatch.setattr(httpx, "post", unexpected_post)
    replayed = LLMGateway(settings, mode=LLMMode.REPLAY).complete_json(
        "extract_facts", fixture["variables"], ExtractionResult
    )
    assert replayed.cached and replayed.data == recorded.data


def test_gemini_does_not_expose_auth_error_body(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = Settings(RECALL_LLM_PROVIDER="gemini", GEMINI_API_KEY="test-key", _env_file=None)

    def post(url: str, **kwargs: Any) -> httpx.Response:
        return httpx.Response(403, request=httpx.Request("POST", url), text="private-error")

    monkeypatch.setattr(httpx, "post", post)
    with pytest.raises(LLMUnavailableError) as error:
        LLMGateway(settings).complete_json(
            "extract_facts", _fixture()["variables"], ExtractionResult
        )
    assert error.value.details["status_code"] == 403
    assert "private-error" not in str(error.value)


def test_anthropic_key_never_appears_in_repr_or_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    """M3: la clave de Anthropic es `SecretStr`; `repr`/`str`/dump no la exponen."""
    secret = "sk-ant-super-secreta-0123456789"
    settings = Settings(ANTHROPIC_API_KEY=secret, _env_file=None)

    assert secret not in repr(settings)
    assert secret not in str(settings)
    assert secret not in str(settings.model_dump())
    assert settings.anthropic_api_key is not None
    assert settings.anthropic_api_key.get_secret_value() == secret

    gateway = LLMGateway(settings, mode=LLMMode.LIVE)

    def _no_network(**_: Any) -> Any:
        raise AssertionError("no debe llamarse a la red")

    monkeypatch.setattr(anthropic, "Anthropic", _no_network)
    with pytest.raises(AssertionError, match="no debe llamarse a la red") as info:
        gateway.complete_json("extract_facts", _fixture()["variables"], ExtractionResult)
    assert secret not in str(info.value)
