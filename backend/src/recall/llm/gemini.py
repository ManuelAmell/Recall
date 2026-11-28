"""Transporte REST de Gemini para respuestas JSON del gateway."""

from typing import Any

import httpx
from pydantic import BaseModel

from recall.llm.errors import LLMOutputError, LLMUnavailableError

_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models"


def generate_json(
    *,
    api_key: str,
    model: str,
    system: str,
    messages: list[dict[str, str]],
    schema: type[BaseModel],
    max_tokens: int,
) -> tuple[str, str, int, int]:
    """Envía el mismo prompt del gateway y devuelve texto y uso del modelo."""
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
    model_id = model.removeprefix("models/")
    try:
        response = httpx.post(
            f"{_ENDPOINT}/{model_id}:generateContent",
            headers={"x-goog-api-key": api_key},
            json=request,
            timeout=60.0,
        )
        response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        raise LLMUnavailableError(
            f"La API de Gemini devolvió HTTP {status}",
            {"status_code": status, "model": model},
        ) from None
    except httpx.TimeoutException:
        raise LLMUnavailableError(
            "La API de Gemini agotó el tiempo de espera", {"model": model}
        ) from None
    except httpx.RequestError:
        raise LLMUnavailableError(
            "No hay conexión con la API de Gemini", {"model": model}
        ) from None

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
