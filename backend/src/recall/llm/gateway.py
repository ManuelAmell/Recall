"""Gateway LLM único de Recall: modos `live`, `record`, `replay` y `ollama`.

- `live`: llama a la API del proveedor configurado.
- `record`: llama y guarda la respuesta validada en `RECALL_REPLAY_DIR/<clave>.json`.
- `replay`: solo lee la caché; si falta la clave lanza `ReplayMissError`.
- `ollama`: no implementado en el MVP.

La clave de caché es `sha256(model + system + user)` del primer intento.
"""

import hashlib
import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

import anthropic
from pydantic import BaseModel, ConfigDict
from pydantic import ValidationError as PydanticValidationError

from recall.llm.config import LLMMode, LLMProvider, Settings, get_settings, prompt_date
from recall.llm.errors import LLMOutputError, LLMUnavailableError, ReplayMissError
from recall.llm.gemini import generate_json
from recall.llm.prompts import load_prompt

# Prompts que usan el modelo rápido por defecto (ver cabecera de cada prompt).
FAST_PROMPTS: frozenset[str] = frozenset({"sleep_cycle"})

_FENCE_RE = re.compile(r"```(?:json)?\s*\n?(?P<body>.*?)```", re.DOTALL | re.IGNORECASE)


class MessagesClient(Protocol):
    """Lo mínimo que el gateway usa del cliente `anthropic.Anthropic`."""

    @property
    def messages(self) -> Any: ...


class LLMResult[T: BaseModel](BaseModel):
    """Resultado validado de una llamada al LLM."""

    model_config = ConfigDict(frozen=True)

    data: T
    input_tokens: int
    output_tokens: int
    model: str
    cached: bool


def cache_key(model: str, system: str, user: str) -> str:
    """Clave de la caché de replay: `sha256(model + system + user)`."""
    return hashlib.sha256((model + system + user).encode("utf-8")).hexdigest()


def extract_json(text: str) -> Any:
    """Extrae el objeto JSON de la respuesta, aunque venga envuelto en ```json."""
    fenced = _FENCE_RE.search(text)
    candidate = fenced.group("body") if fenced else text
    candidate = candidate.strip()
    try:
        return json.loads(candidate)
    except json.JSONDecodeError:
        start, end = candidate.find("{"), candidate.rfind("}")
        if start == -1 or end <= start:
            raise
        return json.loads(candidate[start : end + 1])


class LLMGateway:
    """Cliente único para todos los modelos. Inyecta `client` para testear con un fake."""

    def __init__(
        self,
        settings: Settings | None = None,
        client: MessagesClient | None = None,
        mode: LLMMode | None = None,
        replay_dir: Path | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._client = client
        self.mode: LLMMode = mode or self._settings.llm_mode
        self.replay_dir: Path = replay_dir or self._settings.replay_dir

    @property
    def model_main(self) -> str:
        """Modelo principal (extracción, contradicciones, respuesta, juez)."""
        if self._settings.llm_provider is LLMProvider.GEMINI:
            return self._settings.gemini_model_main
        return self._settings.model_main

    @property
    def model_fast(self) -> str:
        """Modelo rápido (resúmenes del ciclo de sueño)."""
        if self._settings.llm_provider is LLMProvider.GEMINI:
            return self._settings.gemini_model_fast
        return self._settings.model_fast

    def today(self) -> str:
        """Fecha `now` de los prompts según el modo efectivo del gateway."""
        return prompt_date(self.mode, self._settings.fixed_date)

    def default_model(self, prompt_name: str) -> str:
        """Modelo por defecto de cada prompt."""
        return self.model_fast if prompt_name in FAST_PROMPTS else self.model_main

    def complete_json[T: BaseModel](
        self,
        prompt_name: str,
        variables: dict[str, Any],
        schema: type[T],
        model: str | None = None,
    ) -> LLMResult[T]:
        """Ejecuta el prompt `prompt_name` y devuelve su salida validada con `schema`."""
        prompt = load_prompt(prompt_name)
        user = prompt.render_user(**variables)
        chosen = model or self.default_model(prompt_name)
        key = cache_key(chosen, prompt.system, user)

        if self.mode is LLMMode.REPLAY:
            return self._replay(key, prompt_name, schema, chosen)
        if self.mode is LLMMode.OLLAMA:
            raise NotImplementedError(
                "El modo 'ollama' no está implementado en el MVP; usa live, record o replay."
            )

        result, payload = self._call_with_retry(prompt_name, prompt.system, user, schema, chosen)
        if self.mode is LLMMode.RECORD:
            self._write_cache(key, prompt_name, result, payload)
        return result

    # --- llamadas en vivo ---

    def _get_client(self) -> MessagesClient:
        if self._client is None:
            key = self._settings.anthropic_api_key
            if key is None:
                raise LLMUnavailableError(
                    "ANTHROPIC_API_KEY no configurada (o usa RECALL_LLM_MODE=replay)",
                    {"mode": self.mode.value},
                )
            try:
                self._client = anthropic.Anthropic(api_key=key.get_secret_value())
            except anthropic.AnthropicError as exc:
                raise LLMUnavailableError(
                    f"No se pudo crear el cliente de Anthropic: {exc}"
                ) from exc
        return self._client

    def _call_with_retry[T: BaseModel](
        self, prompt_name: str, system: str, user: str, schema: type[T], model: str
    ) -> tuple[LLMResult[T], Any]:
        messages: list[dict[str, str]] = [{"role": "user", "content": user}]
        input_tokens = output_tokens = 0
        last_error = ""
        for attempt in range(2):
            if self._settings.llm_provider is LLMProvider.GEMINI:
                key = self._settings.gemini_api_key
                if key is None:
                    raise LLMUnavailableError("GEMINI_API_KEY no configurada")
                text, used_model, tokens_in, tokens_out = generate_json(
                    api_key=key.get_secret_value(),
                    model=model,
                    system=system,
                    messages=messages,
                    schema=schema,
                    max_tokens=self._settings.max_tokens,
                    thinking_level=self._settings.gemini_thinking_level,
                    rate_limit_delays=self._settings.gemini_rate_limit_delays,
                )
            else:
                text, used_model, tokens_in, tokens_out = self._send(system, messages, model)
            input_tokens += tokens_in
            output_tokens += tokens_out
            try:
                payload = extract_json(text)
                data = schema.model_validate(payload)
            except (json.JSONDecodeError, PydanticValidationError) as exc:
                last_error = str(exc)
                if attempt == 0:
                    messages = [
                        *messages,
                        {"role": "assistant", "content": text or "(vacío)"},
                        {
                            "role": "user",
                            "content": (
                                "Tu respuesta anterior no es JSON válido para el esquema. "
                                f"Error de validación:\n{last_error}\n"
                                "Responde SOLO con el JSON corregido."
                            ),
                        },
                    ]
                continue
            result = LLMResult[schema](  # type: ignore[valid-type]
                data=data,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                model=used_model,
                cached=False,
            )
            return result, payload
        raise LLMOutputError(
            f"Salida inválida del LLM para '{prompt_name}' tras reintentar",
            {"prompt": prompt_name, "model": model, "error": last_error[:2000]},
        )

    def _send(
        self, system: str, messages: list[dict[str, str]], model: str
    ) -> tuple[str, str, int, int]:
        kwargs: dict[str, Any] = {
            "model": model,
            "max_tokens": self._settings.max_tokens,
            "system": system,
            "messages": messages,
        }
        if self._settings.llm_effort:
            kwargs["output_config"] = {"effort": self._settings.llm_effort}
        client = self._get_client()
        try:
            response = client.messages.create(**kwargs)
        except anthropic.APIStatusError as exc:
            raise LLMUnavailableError(
                f"La API de Anthropic devolvió {exc.status_code}: {exc.message}",
                {"status_code": exc.status_code, "model": model},
            ) from exc
        except anthropic.APIConnectionError as exc:
            raise LLMUnavailableError(
                f"No hay conexión con la API de Anthropic: {exc}", {"model": model}
            ) from exc
        except anthropic.AnthropicError as exc:
            raise LLMUnavailableError(f"Error del cliente de Anthropic: {exc}") from exc
        except Exception as exc:  # el SDK también lanza TypeError/ValueError propios
            raise LLMUnavailableError(
                f"Fallo inesperado del cliente LLM ({type(exc).__name__}): {exc}",
                {"model": model, "error_type": type(exc).__name__},
            ) from exc

        if getattr(response, "stop_reason", None) == "refusal":
            raise LLMOutputError("El modelo rechazó la petición", {"model": model})
        text = "".join(
            block.text for block in response.content if getattr(block, "type", None) == "text"
        )
        usage = response.usage
        return text, response.model, usage.input_tokens, usage.output_tokens

    # --- caché de replay ---

    def _cache_path(self, key: str) -> Path:
        return self.replay_dir / f"{key}.json"

    def _write_cache(
        self, key: str, prompt_name: str, result: LLMResult[Any], payload: Any
    ) -> None:
        self.replay_dir.mkdir(parents=True, exist_ok=True)
        record = {
            "key": key,
            "prompt": prompt_name,
            "model": result.model,
            "recorded_at": datetime.now(UTC).isoformat(),
            "input_tokens": result.input_tokens,
            "output_tokens": result.output_tokens,
            "response": payload,
        }
        self._cache_path(key).write_text(
            json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    def _replay[T: BaseModel](
        self, key: str, prompt_name: str, schema: type[T], model: str
    ) -> LLMResult[T]:
        path = self._cache_path(key)
        if not path.is_file():
            raise ReplayMissError(
                f"Modo replay sin respuesta grabada para '{prompt_name}' (clave {key}) "
                f"en {self.replay_dir}. Grábala con RECALL_LLM_MODE=record.",
                {"prompt": prompt_name, "key": key, "replay_dir": str(self.replay_dir)},
            )
        record = json.loads(path.read_text(encoding="utf-8"))
        try:
            data = schema.model_validate(record["response"])
        except PydanticValidationError as exc:
            raise LLMOutputError(
                f"La respuesta grabada {path.name} no valida con {schema.__name__}",
                {"prompt": prompt_name, "key": key, "error": str(exc)[:2000]},
            ) from exc
        return LLMResult[schema](  # type: ignore[valid-type]
            data=data,
            input_tokens=int(record.get("input_tokens", 0)),
            output_tokens=int(record.get("output_tokens", 0)),
            model=str(record.get("model", model)),
            cached=True,
        )
