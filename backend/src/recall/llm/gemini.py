"""Transporte REST de Gemini para respuestas JSON del gateway."""

import time
from collections.abc import Callable
from typing import Any

import httpx
from pydantic import BaseModel

from recall.llm.errors import LLMOutputError, LLMUnavailableError

_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models"
# Saturación momentánea del modelo ("high demand"): se reintenta con espera fija.
# El 429 (cuota) usa las esperas que recibe `generate_json` (configurables con
# RECALL_GEMINI_RATE_LIMIT_DELAYS): si es cuota diaria, los reintentos se agotan y se
# informa el estado simbólico de Google.
_RETRY_STATUS = frozenset({500, 503})
_RATE_LIMIT_STATUS = frozenset({429})
RETRY_DELAYS: tuple[float, ...] = (2.0, 5.0)


def generate_json(
    *,
    api_key: str,
    model: str,
    system: str,
    messages: list[dict[str, str]],
    schema: type[BaseModel],
    max_tokens: int,
    thinking_level: str | None = None,
    rate_limit_delays: tuple[float, ...] = (),
    sleep: Callable[[float], None] = time.sleep,
) -> tuple[str, str, int, int]:
    """Envía el mismo prompt del gateway y devuelve texto y uso del modelo.

    `rate_limit_delays` son las esperas tras un 429 (una por reintento). El llamador las
    toma de `RECALL_GEMINI_RATE_LIMIT_DELAYS`: los reintentos ocurren dentro del lock de
    escritura de `remember`, así que por defecto son cortas.
    """
    request: dict[str, Any] = {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [
            {
                "role": "model" if message["role"] == "assistant" else "user",
                "parts": [{"text": message["content"]}],
            }
            for message in messages
        ],
        "generationConfig": {
            "maxOutputTokens": max_tokens,
            "responseMimeType": "application/json",
            "responseJsonSchema": schema.model_json_schema(),
        },
    }
    if thinking_level:
        request["generationConfig"]["thinkingConfig"] = {"thinkingLevel": thinking_level}
    model_id = model.removeprefix("models/")
    url = f"{_ENDPOINT}/{model_id}:generateContent"
    response = _post(url, api_key, request, model)
    for statuses, delays in (
        (_RETRY_STATUS, RETRY_DELAYS),
        (_RATE_LIMIT_STATUS, rate_limit_delays),
    ):
        for delay in delays:
            if response.status_code not in statuses:
                break
            sleep(delay)
            response = _post(url, api_key, request, model)
    try:
        response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        reason = _google_status(exc.response)
        raise LLMUnavailableError(
            f"La API de Gemini devolvió HTTP {status} ({reason})",
            {"status_code": status, "model": model, "reason": reason},
        ) from exc

    try:
        body = response.json()
        candidate = next(iter(body.get("candidates", [])), {})
        parts = candidate.get("content", {}).get("parts", [])
        text = "".join(part.get("text", "") for part in parts if not part.get("thought"))
        usage = body.get("usageMetadata", {})
    except (AttributeError, TypeError, ValueError) as exc:
        raise LLMOutputError("Respuesta inesperada de Gemini", {"model": model}) from exc
    if not text and candidate.get("finishReason") != "MAX_TOKENS":
        reason = body.get("promptFeedback", {}).get("blockReason") or candidate.get("finishReason")
        raise LLMOutputError(
            "Gemini no devolvió contenido", {"model": model, "finish_reason": reason}
        )
    return (
        text,
        body.get("modelVersion") or model,
        usage.get("promptTokenCount", 0),
        usage.get("candidatesTokenCount", 0) + usage.get("thoughtsTokenCount", 0),
    )


def _post(url: str, api_key: str, request: dict[str, Any], model: str) -> httpx.Response:
    try:
        return httpx.post(url, headers={"x-goog-api-key": api_key}, json=request, timeout=60.0)
    except httpx.TimeoutException as exc:
        raise LLMUnavailableError(
            "La API de Gemini agotó el tiempo de espera", {"model": model}
        ) from exc
    except httpx.RequestError as exc:
        raise LLMUnavailableError(
            f"No hay conexión con la API de Gemini ({type(exc).__name__})", {"model": model}
        ) from exc


def _google_status(response: httpx.Response) -> str:
    """Solo el código simbólico de Google (p. ej. RESOURCE_EXHAUSTED), nunca el cuerpo."""
    try:
        status = response.json().get("error", {}).get("status")
    except (AttributeError, ValueError):
        return "sin detalle"
    return status if isinstance(status, str) and status.isupper() else "sin detalle"
